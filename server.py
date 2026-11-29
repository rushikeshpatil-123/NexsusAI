
import asyncio
import logging
import json
import re
import sqlite3
import uuid

from pathlib import Path
from datetime import datetime
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from automation import open_app, create_folder

# ==============================
# CONFIGURATION
# ==============================

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("nexsus")

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
MODEL = "llama3.2:3b"

MAX_HISTORY = 20
MAX_MEMORIES = 100

DB_PATH = Path(__file__).with_name("nexsus_memory.db")


# ==============================
# DATABASE
# ==============================

def now():
    return datetime.now().isoformat(timespec="seconds")


def get_db():
    db = sqlite3.connect(str(DB_PATH), timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_database():

    with get_db() as db:

        db.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_conversations
            ON conversations(session_id, id)
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS long_term_memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS chat_sessions (
                session_id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT 'New Chat',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        # Recover previous chats from existing database

        old_sessions = db.execute("""
            SELECT session_id,
                   MIN(created_at) AS first_at,
                   MAX(created_at) AS last_at
            FROM conversations
            GROUP BY session_id
        """).fetchall()

        for row in old_sessions:

            sid = row["session_id"]

            exists = db.execute("""
                SELECT 1 FROM chat_sessions
                WHERE session_id = ?
            """, (sid,)).fetchone()

            if not exists:

                first_user = db.execute("""
                    SELECT content FROM conversations
                    WHERE session_id = ?
                    AND role = 'user'
                    ORDER BY id ASC LIMIT 1
                """, (sid,)).fetchone()

                title = (
                    first_user["content"]
                    if first_user else "Previous Chat"
                )

                title = title.strip().replace("\n", " ")[:48]

                db.execute("""
                    INSERT INTO chat_sessions
                    (session_id, title, created_at, updated_at)
                    VALUES (?, ?, ?, ?)
                """, (
                    sid,
                    title or "Previous Chat",
                    row["first_at"],
                    row["last_at"]
                ))

        db.commit()

    logger.info("NEXSUS memory and chat database initialized.")


def ensure_session(session_id):

    with get_db() as db:

        db.execute("""
            INSERT OR IGNORE INTO chat_sessions
            (session_id, title, created_at, updated_at)
            VALUES (?, ?, ?, ?)
        """, (
            session_id,
            "New Chat",
            now(),
            now()
        ))

        db.commit()


def get_history(session_id, limit=None):

    with get_db() as db:

        if limit is None:

            rows = db.execute("""
                SELECT role, content, created_at
                FROM conversations
                WHERE session_id = ?
                ORDER BY id ASC
            """, (session_id,)).fetchall()

        else:

            rows = db.execute("""
                SELECT role, content, created_at
                FROM (
                    SELECT id, role, content, created_at
                    FROM conversations
                    WHERE session_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                )
                ORDER BY id ASC
            """, (session_id, limit)).fetchall()

    return [dict(row) for row in rows]


def save_history(session_id, user_message, assistant_reply):

    timestamp = now()

    ensure_session(session_id)

    with get_db() as db:

        db.executemany("""
            INSERT INTO conversations
            (session_id, role, content, created_at)
            VALUES (?, ?, ?, ?)
        """, [
            (session_id, "user", user_message, timestamp),
            (session_id, "assistant", assistant_reply, timestamp)
        ])

        session = db.execute("""
            SELECT title FROM chat_sessions
            WHERE session_id = ?
        """, (session_id,)).fetchone()

        if session and session["title"] == "New Chat":

            title = user_message.strip().replace("\n", " ")[:48]

        else:

            title = session["title"] if session else "New Chat"

        db.execute("""
            UPDATE chat_sessions
            SET title = ?, updated_at = ?
            WHERE session_id = ?
        """, (title or "New Chat", timestamp, session_id))

        db.commit()


def list_chats():

    with get_db() as db:

        rows = db.execute("""
            SELECT
                s.session_id,
                s.title,
                s.created_at,
                s.updated_at,
                (
                    SELECT COUNT(*)
                    FROM conversations c
                    WHERE c.session_id = s.session_id
                ) AS message_count
            FROM chat_sessions s
            ORDER BY s.updated_at DESC
        """).fetchall()

    return [dict(row) for row in rows]


# ==============================
# CHAT RENAME AND DELETE
# ==============================

def rename_chat(session_id, title):

    title = title.strip()

    if not title:
        raise HTTPException(
            status_code=400,
            detail="Chat title cannot be empty."
        )

    with get_db() as db:

        cursor = db.execute("""
            UPDATE chat_sessions
            SET title = ?, updated_at = ?
            WHERE session_id = ?
        """, (title[:80], now(), session_id))

        db.commit()

    if cursor.rowcount == 0:
        raise HTTPException(
            status_code=404,
            detail="Chat not found."
        )

    return {
        "status": "success",
        "title": title[:80]
    }


def delete_chat(session_id):

    with get_db() as db:

        db.execute("""
            DELETE FROM conversations
            WHERE session_id = ?
        """, (session_id,))

        cursor = db.execute("""
            DELETE FROM chat_sessions
            WHERE session_id = ?
        """, (session_id,))

        db.commit()

    if cursor.rowcount == 0:
        raise HTTPException(
            status_code=404,
            detail="Chat not found."
        )

    return {
        "status": "success",
        "message": "Chat deleted."
    }


# ==============================
# PERMANENT MEMORY
# ==============================

def save_memory(content):

    content = content.strip()

    if not content:
        return False

    with get_db() as db:

        existing = db.execute("""
            SELECT id FROM long_term_memory
            WHERE LOWER(content) = LOWER(?)
        """, (content,)).fetchone()

        if existing:
            return False

        db.execute("""
            INSERT INTO long_term_memory
            (content, created_at)
            VALUES (?, ?)
        """, (content, now()))

        db.commit()

    logger.info("New permanent memory saved.")

    return True


def get_memories():

    with get_db() as db:

        rows = db.execute("""
            SELECT id, content, created_at
            FROM long_term_memory
            ORDER BY id DESC
            LIMIT ?
        """, (MAX_MEMORIES,)).fetchall()

    return [dict(row) for row in rows]


def detect_memory_request(message):

    patterns = [
        r"^(?:please\s+)?remember\s+(?:that\s+)?(.+)",
        r"^yaad\s+rakhna\s+(?:ki\s+)?(.+)",
        r"^yaad\s+rakh\s+(?:ki\s+)?(.+)",
        r"^ise\s+yaad\s+rakhna\s+(?:ki\s+)?(.+)",
        r"^don't\s+forget\s+(?:that\s+)?(.+)",
        r"^never\s+forget\s+(?:that\s+)?(.+)"
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            message.strip(),
            re.IGNORECASE
        )

        if match:
            return match.group(1).strip()

    return None


# ==============================
# OLLAMA
# ==============================

def ollama_chat(messages):

    payload = {
        "model": MODEL,
        "messages": messages,
        "stream": False
    }

    data = json.dumps(payload).encode("utf-8")

    req = Request(
        OLLAMA_URL,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    with urlopen(req, timeout=180) as response:

        result = json.loads(
            response.read().decode("utf-8")
        )

    return result["message"]["content"]


# ==============================
# NEXSUS PERSONALITY
# ==============================

NEXSUS_INSTRUCTIONS = """
You are NEXSUS AI, an intelligent personal AI assistant.

PERSONALITY:
- Friendly, helpful and intelligent.
- Speak naturally.
- Your name is NEXSUS AI.
- Behave like a reliable personal assistant.

LANGUAGE:
- Understand Hindi, English and Hinglish.
- Reply in the language used by the user.
- Use simple Hindi when the user speaks Hindi.

INTELLIGENCE:
- Answer general knowledge questions.
- Help with coding, science, mathematics and technology.
- Explain difficult topics step by step.

MEMORY:
- You receive saved long-term memories.
- You also receive previous conversation history.
- Use them when relevant.
- Never invent memories.
- If information is unavailable, say so honestly.

IMPORTANT:
- Never simply repeat the user's question.
- Give natural responses to greetings.
- Never invent facts.
- Never claim to have performed an action you did not perform.

You are NEXSUS AI, the user's personal AI assistant.
"""


def build_messages(session_id, message):

    history = get_history(session_id, MAX_HISTORY)
    memories = get_memories()

    memory_text = "\n".join(
        f"- {item['content']}"
        for item in memories
    )

    system_prompt = NEXSUS_INSTRUCTIONS

    if memory_text:

        system_prompt += """

SAVED LONG-TERM MEMORIES:

""" + memory_text

    return [
        {
            "role": "system",
            "content": system_prompt
        }
    ] + [
        {
            "role": item["role"],
            "content": item["content"]
        }
        for item in history
    ] + [
        {
            "role": "user",
            "content": message
        }
    ]


# ==============================
# PC AUTOMATION
# ==============================

def detect_automation_command(message):

    msg = message.lower().strip()

    question_starters = (
        "how ", "how do ", "what ", "why ",
        "where ", "when ", "can you explain ",
        "kaise ", "kyun ", "kya hota ",
        "mujhe batao "
    )

    if msg.startswith(question_starters):
        return None

    apps = [
        ("visual studio code", "vscode"),
        ("google chrome", "chrome"),
        ("vs code", "vscode"),
        ("vscode", "vscode"),
        ("chrome", "chrome"),
        ("notepad", "notepad"),
        ("calculator", "calculator"),
        ("calc", "calculator")
    ]

    action_pattern = (
        r"\b(open|launch|start|run|khol|kholo|"
        r"kholna|chalao|shuru\s+karo)\b"
    )

    if re.search(action_pattern, msg):

        for app_name, app_key in apps:

            if re.search(
                r"\b" + re.escape(app_name) + r"\b",
                msg
            ):

                return {
                    "type": "open_app",
                    "name": app_key
                }

    folder_patterns = [
        r"(?:create|make)\s+(?:a\s+)?folder\s+(?:named|called)\s+(.+)",
        r"(?:create|make)\s+(?:a\s+)?folder\s+([a-zA-Z0-9 _-]+)",
        r"folder\s+banao\s+(.+)",
        r"([a-zA-Z0-9 _-]+)\s+naam\s+ka\s+folder\s+banao"
    ]

    for pattern in folder_patterns:

        match = re.search(pattern, msg)

        if match:

            folder_name = match.group(1).strip()

            folder_name = re.sub(
                r'[<>:"/\\|?*]',
                "",
                folder_name
            )

            folder_name = folder_name.strip(" .")

            if folder_name and len(folder_name) <= 60:

                return {
                    "type": "create_folder",
                    "name": folder_name
                }

    return None


async def execute_automation(command):

    if command["type"] == "open_app":

        return await asyncio.to_thread(
            open_app,
            command["name"]
        )

    if command["type"] == "create_folder":

        return await asyncio.to_thread(
            create_folder,
            command["name"]
        )

    return "Unsupported automation command."


# ==============================
# FASTAPI
# ==============================

app = FastAPI(title="NEXSUS AI")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"]
)


@app.on_event("startup")
def startup():
    init_database()


# ==============================
# REQUEST MODELS
# ==============================

class ChatRequest(BaseModel):

    message: str = Field(
        min_length=1,
        max_length=12000
    )

    session_id: str = Field(
        min_length=1,
        max_length=100
    )


class NewChatRequest(BaseModel):
    session_id: str | None = None


class RenameChatRequest(BaseModel):

    title: str = Field(
        min_length=1,
        max_length=80
    )


# ==============================
# HOME AND HEALTH
# ==============================

@app.get("/")
def home():

    return {
        "status": "online",
        "assistant": "NEXSUS AI",
        "brain": "Ollama Local AI",
        "model": MODEL,
        "automation": "enabled",
        "memory": "permanent SQLite memory"
    }


@app.get("/health")
def health():

    return {
        "status": "healthy",
        "brain": "Ollama",
        "memory": "SQLite",
        "automation": "enabled"
    }


# ==============================
# CHAT
# ==============================

@app.post("/chat")
async def chat(request: ChatRequest):

    message = request.message.strip()
    session_id = request.session_id.strip()

    if not message:
        raise HTTPException(
            status_code=400,
            detail="Please enter a message."
        )

    ensure_session(session_id)

    try:

        memory_content = detect_memory_request(message)

        if memory_content:

            was_saved = save_memory(memory_content)

            if was_saved:

                reply = (
                    "Bilkul! Maine ye baat apni permanent "
                    "memory mein save kar li hai. "
                    "Server restart hone ke baad bhi ye yaad rahegi."
                )

            else:

                reply = (
                    "Ye baat meri permanent memory mein "
                    "pehle se saved hai."
                )

            save_history(session_id, message, reply)

            return {
                "reply": reply,
                "assistant": "NEXSUS AI",
                "brain": "Ollama Local AI",
                "memory_saved": True
            }

        automation_command = detect_automation_command(message)

        if automation_command:

            reply = await execute_automation(
                automation_command
            )

            reply = str(reply).strip()

        else:

            messages = build_messages(
                session_id,
                message
            )

            reply = await asyncio.to_thread(
                ollama_chat,
                messages
            )

            reply = reply.strip()

        if not reply:
            raise RuntimeError("AI returned an empty response.")

        save_history(
            session_id,
            message,
            reply
        )

        return {
            "reply": reply,
            "assistant": "NEXSUS AI",
            "brain": "Ollama Local AI",
            "memory_loaded": True
        }

    except HTTPError as error:

        logger.exception("Ollama HTTP error")

        raise HTTPException(
            status_code=502,
            detail=f"Ollama HTTP error: {error.code}"
        )

    except URLError:

        logger.exception("Ollama connection error")

        raise HTTPException(
            status_code=503,
            detail="Ollama is not running. Start Ollama and try again."
        )

    except HTTPException:
        raise

    except Exception as error:

        logger.exception("NEXSUS error")

        raise HTTPException(
            status_code=502,
            detail=f"{type(error).__name__}: {str(error)}"
        )


# ==============================
# CHAT HISTORY API
# ==============================

@app.get("/chats")
def chats():

    return {
        "chats": list_chats()
    }


@app.get("/chats/{session_id}")
def chat_detail(session_id: str):

    with get_db() as db:

        session = db.execute("""
            SELECT session_id, title, created_at, updated_at
            FROM chat_sessions
            WHERE session_id = ?
        """, (session_id,)).fetchone()

    if not session:

        raise HTTPException(
            status_code=404,
            detail="Chat not found."
        )

    return {
        "chat": dict(session),
        "messages": get_history(session_id)
    }


@app.patch("/chats/{session_id}")
def update_chat(
    session_id: str,
    request: RenameChatRequest
):

    return rename_chat(
        session_id,
        request.title
    )


@app.delete("/chats/{session_id}")
def remove_chat(session_id: str):

    return delete_chat(session_id)


# ==============================
# NEW CHAT
# ==============================

@app.post("/new-chat")
def new_chat(request: NewChatRequest):

    new_session_id = str(uuid.uuid4())

    ensure_session(new_session_id)

    return {
        "status": "success",
        "message": "New conversation started.",
        "session_id": new_session_id
    }


# ==============================
# MEMORY API
# ==============================

@app.get("/memories")
def view_memories():

    memories = get_memories()

    return {
        "assistant": "NEXSUS AI",
        "total": len(memories),
        "memories": memories
    }


@app.delete("/memories/{memory_id}")
def delete_memory(memory_id: int):

    with get_db() as db:

        cursor = db.execute("""
            DELETE FROM long_term_memory
            WHERE id = ?
        """, (memory_id,))

        db.commit()

    if cursor.rowcount == 0:

        raise HTTPException(
            status_code=404,
            detail="Memory not found."
        )

    return {
        "status": "success",
        "message": "Memory deleted."
    }