
const BASE_URL = "http://127.0.0.1:8000";
const API_URL = `${BASE_URL}/chat`;

const chatMessages = document.getElementById("chat-messages");
const messageInput = document.getElementById("message-input");
const sendButton = document.getElementById("send-button");
const newChatButton = document.getElementById("new-chat");
const micButton = document.getElementById("mic-button");
const wakeButton = document.getElementById("wake-button");
const voiceStatus = document.getElementById("voice-status");
const historyList = document.getElementById("chat-history-list");
const activeChatTitle = document.getElementById("active-chat-title");

let SESSION_ID =
    sessionStorage.getItem("nexsus_session") ||
    crypto.randomUUID();

sessionStorage.setItem("nexsus_session", SESSION_ID);


// ==============================
// VOICE SETTINGS
// ==============================

const VOICE_MODE = {
    OFF: "off",
    WAKE: "wake",
    COMMAND: "command",
    PROCESSING: "processing",
    SPEAKING: "speaking"
};

let voiceMode = VOICE_MODE.OFF;
let wakeEnabled = false;
let isListening = false;
let recognition = null;
let pendingCommand = false;
let busy = false;
let restartTimer = null;


// ==============================
// STATUS
// ==============================

function setStatus(message) {
    voiceStatus.textContent = message;
}


// ==============================
// WELCOME SCREEN
// ==============================

function showWelcome() {

    chatMessages.innerHTML = `
        <div class="welcome">
            <h1>Hello! 👋</h1>
            <h2>I'm Nexsus AI</h2>
            <p>How can I help you today?</p>
        </div>
    `;
}


// ==============================
// ADD MESSAGE
// ==============================

function addMessage(message, sender) {

    const welcome = document.querySelector(".welcome");

    if (welcome) {
        welcome.remove();
    }

    const div = document.createElement("div");

    div.className =
        sender === "user"
            ? "message user-message"
            : "message ai-message";

    div.textContent = message;

    chatMessages.appendChild(div);

    chatMessages.scrollTop =
        chatMessages.scrollHeight;

    return div;
}


// ==============================
// RESTORE OLD CHAT MESSAGES
// ==============================

function renderMessages(messages) {

    chatMessages.innerHTML = "";

    if (!messages || messages.length === 0) {
        showWelcome();
        return;
    }

    messages.forEach(item => {

        addMessage(
            item.content,
            item.role === "user" ? "user" : "ai"
        );

    });
}


// ==============================
// LOAD ALL CHAT HISTORY
// ==============================

async function refreshChatHistory() {

    try {

        const response = await fetch(
            `${BASE_URL}/chats`
        );

        if (!response.ok) {
            throw new Error("Could not load chat history");
        }

        const data = await response.json();

        historyList.innerHTML = "";

        if (!data.chats.length) {

            const empty = document.createElement("div");

            empty.className = "history-empty";

            empty.textContent = "No saved chats yet";

            historyList.appendChild(empty);

            return;
        }

        data.chats.forEach(chat => {

            const item = document.createElement("div");

            item.className = "history-item";

            if (chat.session_id === SESSION_ID) {
                item.classList.add("selected");
            }


            // OPEN CHAT BUTTON

            const open = document.createElement("button");

            open.className = "history-open";

            open.textContent = chat.title || "New Chat";

            open.title = chat.title || "New Chat";

            open.addEventListener("click", function() {

                loadChat(chat.session_id);

            });


            // ACTION BUTTONS

            const actions = document.createElement("div");

            actions.className = "history-actions";


            // RENAME BUTTON

            const rename = document.createElement("button");

            rename.textContent = "✎";

            rename.title = "Rename chat";

            rename.addEventListener("click", async function() {

                const title = prompt(
                    "Enter a new chat name:",
                    chat.title
                );

                if (title === null || !title.trim()) {
                    return;
                }

                try {

                    const response = await fetch(
                        `${BASE_URL}/chats/${encodeURIComponent(chat.session_id)}`,
                        {
                            method: "PATCH",

                            headers: {
                                "Content-Type": "application/json"
                            },

                            body: JSON.stringify({
                                title: title.trim()
                            })
                        }
                    );

                    if (!response.ok) {

                        const error = await response.json();

                        throw new Error(
                            error.detail || "Rename failed"
                        );
                    }

                    await refreshChatHistory();

                    if (chat.session_id === SESSION_ID) {

                        activeChatTitle.textContent = title.trim();

                    }

                } catch (error) {

                    alert(error.message);

                }

            });


            // DELETE BUTTON

            const remove = document.createElement("button");

            remove.textContent = "×";

            remove.title = "Delete chat";

            remove.addEventListener("click", async function() {

                const confirmed = confirm(
                    `Delete "${chat.title}" permanently?`
                );

                if (!confirmed) {
                    return;
                }

                try {

                    const response = await fetch(
                        `${BASE_URL}/chats/${encodeURIComponent(chat.session_id)}`,
                        {
                            method: "DELETE"
                        }
                    );

                    if (!response.ok) {

                        const error = await response.json();

                        throw new Error(
                            error.detail || "Delete failed"
                        );
                    }

                    if (chat.session_id === SESSION_ID) {

                        await startNewChat();

                    } else {

                        await refreshChatHistory();

                    }

                } catch (error) {

                    alert(error.message);

                }

            });


            actions.append(rename, remove);

            item.append(open, actions);

            historyList.appendChild(item);

        });

    } catch (error) {

        console.error("Chat history error:", error);

        historyList.textContent =
            "Chat history unavailable";

    }

}


// ==============================
// OPEN OLD CHAT
// ==============================

async function loadChat(sessionId) {

    if (busy) return;

    try {

        const response = await fetch(
            `${BASE_URL}/chats/${encodeURIComponent(sessionId)}`
        );

        if (!response.ok) {

            const error = await response.json();

            throw new Error(
                error.detail || "Could not open chat"
            );
        }

        const data = await response.json();

        SESSION_ID = sessionId;

        sessionStorage.setItem(
            "nexsus_session",
            SESSION_ID
        );

        renderMessages(data.messages);

        activeChatTitle.textContent =
            data.chat.title || "NEXSUS AI";

        await refreshChatHistory();

        messageInput.focus();

    } catch (error) {

        console.error(error);

        alert(error.message);

    }

}


// ==============================
// TEXT TO SPEECH
// ==============================

function speakReply(text, callback) {

    if (!window.speechSynthesis) {

        if (callback) callback();

        return;
    }

    window.speechSynthesis.cancel();

    const speech =
        new SpeechSynthesisUtterance(text);

    speech.lang = "hi-IN";

    speech.rate = 1;

    speech.pitch = 1;

    voiceMode = VOICE_MODE.SPEAKING;

    setStatus("NEXSUS is speaking...");

    speech.onend = function() {

        if (callback) callback();

    };

    speech.onerror = function() {

        if (callback) callback();

    };

    window.speechSynthesis.speak(speech);

}


// ==============================
// WAKE WORD RESUME
// ==============================

function resumeWakeListening() {

    if (!wakeEnabled) {

        voiceMode = VOICE_MODE.OFF;

        setStatus("Voice assistant is OFF");

        return;
    }

    clearTimeout(restartTimer);

    restartTimer = setTimeout(() => {

        if (
            wakeEnabled &&
            !isListening &&
            !busy
        ) {

            startListening(VOICE_MODE.WAKE);

        }

    }, 1000);

}


// ==============================
// SEND MESSAGE TO BACKEND
// ==============================

async function sendMessage(messageOverride = null) {

    if (busy) return;

    const message = (
        messageOverride !== null
            ? messageOverride
            : messageInput.value
    ).trim();

    if (!message) return;

    busy = true;

    voiceMode = VOICE_MODE.PROCESSING;

    addMessage(message, "user");

    messageInput.value = "";

    sendButton.disabled = true;

    messageInput.disabled = true;

    const loading = addMessage(
        "NEXSUS is thinking... 🤖",
        "ai"
    );

    try {

        const response = await fetch(API_URL, {

            method: "POST",

            headers: {
                "Content-Type": "application/json"
            },

            body: JSON.stringify({

                message: message,

                session_id: SESSION_ID

            })

        });

        if (!response.ok) {

            const errorData =
                await response.json().catch(() => ({}));

            throw new Error(
                errorData.detail ||
                "Backend error: " + response.status
            );
        }

        const data = await response.json();

        const reply = data.reply;

        if (!reply) {

            throw new Error(
                "AI returned an empty response."
            );
        }

        loading.textContent = reply;

        await refreshChatHistory();

        busy = false;

        if (wakeEnabled) {

            speakReply(reply, resumeWakeListening);

        } else {

            voiceMode = VOICE_MODE.OFF;

            setStatus("Ready for your next question.");

        }

    } catch (error) {

        console.error("NEXSUS AI Error:", error);

        loading.textContent =
            "NEXSUS connection error: " + error.message;

        busy = false;

        if (wakeEnabled) {

            resumeWakeListening();

        } else {

            voiceMode = VOICE_MODE.OFF;

            setStatus("AI connection failed.");

        }

    } finally {

        sendButton.disabled = false;

        messageInput.disabled = false;

        messageInput.focus();

    }

}


// ==============================
// SPEECH RECOGNITION
// ==============================

const SpeechRecognition =
    window.SpeechRecognition ||
    window.webkitSpeechRecognition;

if (SpeechRecognition) {

    recognition = new SpeechRecognition();

    recognition.lang = "en-IN";

    recognition.continuous = false;

    recognition.interimResults = false;

    recognition.maxAlternatives = 1;


    recognition.onstart = function() {

        isListening = true;

        if (voiceMode === VOICE_MODE.COMMAND) {

            micButton.classList.add("listening");

            micButton.textContent = "🔴";

            setStatus("Listening... Speak now!");

        } else {

            setStatus('Waiting for "Hey Nexsus"...');

        }

    };


    recognition.onresult = function(event) {

        const transcript =
            event.results[0][0].transcript.trim();

        console.log("Recognized:", transcript);

        if (voiceMode === VOICE_MODE.WAKE) {

            const words = transcript.toLowerCase();

            const wakeDetected =
                /\bhey\s+nex(?:s|u)?s?\b/.test(words) ||
                words.includes("hey nexus") ||
                words.includes("हे नेक्सस");

            if (wakeDetected) {

                pendingCommand = true;

                setStatus("NEXSUS activated!");

                recognition.stop();

            }

            return;
        }

        if (voiceMode === VOICE_MODE.COMMAND) {

            recognition.stop();

            sendMessage(transcript);

        }

    };


    recognition.onerror = function(event) {

        console.error("Speech error:", event.error);

        if (event.error === "not-allowed") {

            wakeEnabled = false;

            wakeButton.classList.remove("active");

            wakeButton.textContent = "🔇";

            setStatus("Microphone permission denied.");

        } else if (event.error === "no-speech") {

            setStatus("No speech detected.");

        } else {

            setStatus("Voice error: " + event.error);

        }

    };


    recognition.onend = function() {

        isListening = false;

        micButton.classList.remove("listening");

        micButton.textContent = "🎤";

        if (pendingCommand) {

            pendingCommand = false;

            voiceMode = VOICE_MODE.COMMAND;

            speakReply("Haan, boliye!", function() {

                if (wakeEnabled && !busy) {

                    startListening(VOICE_MODE.COMMAND);

                }

            });

            return;
        }

        if (
            wakeEnabled &&
            voiceMode === VOICE_MODE.WAKE &&
            !busy
        ) {

            resumeWakeListening();

        }

    };

} else {

    wakeButton.disabled = true;

    micButton.disabled = true;

    setStatus(
        "Speech Recognition unsupported. Please use Chrome."
    );

}


// ==============================
// START LISTENING
// ==============================

function startListening(mode) {

    if (!recognition || isListening || busy) return;

    clearTimeout(restartTimer);

    voiceMode = mode;

    try {

        recognition.start();

    } catch (error) {

        console.error(error);

        setStatus(
            "Microphone could not start. Try again."
        );

    }

}


// ==============================
// WAKE WORD BUTTON
// ==============================

wakeButton.addEventListener("click", function() {

    if (!recognition) return;

    if (!wakeEnabled) {

        wakeEnabled = true;

        wakeButton.classList.add("active");

        wakeButton.textContent = "🔊";

        setStatus("Activating Hey Nexsus...");

        startListening(VOICE_MODE.WAKE);

    } else {

        wakeEnabled = false;

        pendingCommand = false;

        clearTimeout(restartTimer);

        wakeButton.classList.remove("active");

        wakeButton.textContent = "🔇";

        if (recognition && isListening) {
            recognition.stop();
        }

        if (window.speechSynthesis) {
            window.speechSynthesis.cancel();
        }

        voiceMode = VOICE_MODE.OFF;

        setStatus("Wake Word is OFF");

    }

});


// ==============================
// MANUAL MICROPHONE
// ==============================

micButton.addEventListener("click", function() {

    if (!recognition || busy) return;

    if (isListening) {

        recognition.stop();

        return;
    }

    if (window.speechSynthesis) {
        window.speechSynthesis.cancel();
    }

    pendingCommand = false;

    startListening(VOICE_MODE.COMMAND);

});


// ==============================
// SEND BUTTON
// ==============================

sendButton.addEventListener("click", function() {

    sendMessage();

});


// ==============================
// ENTER KEY
// ==============================

messageInput.addEventListener("keydown", function(event) {

    if (event.key === "Enter") {

        event.preventDefault();

        sendMessage();

    }

});


// ==============================
// NEW CHAT
// ==============================

async function startNewChat() {

    if (busy) return;

    try {

        const response = await fetch(
            `${BASE_URL}/new-chat`,
            {
                method: "POST",

                headers: {
                    "Content-Type": "application/json"
                },

                body: JSON.stringify({
                    session_id: SESSION_ID
                })
            }
        );

        if (!response.ok) {

            throw new Error(
                "Could not start a new chat"
            );
        }

        const data = await response.json();

        SESSION_ID = data.session_id;

        sessionStorage.setItem(
            "nexsus_session",
            SESSION_ID
        );

        showWelcome();

        activeChatTitle.textContent = "NEXSUS AI";

        messageInput.value = "";

        if (window.speechSynthesis) {
            window.speechSynthesis.cancel();
        }

        setStatus(
            wakeEnabled
                ? 'Waiting for "Hey Nexsus"...'
                : "Voice assistant is OFF"
        );

        await refreshChatHistory();

    } catch (error) {

        console.error("New chat error:", error);

        alert(error.message);

    }

}

newChatButton.addEventListener(
    "click",
    startNewChat
);


// ==============================
// INITIALIZATION
// ==============================

async function initialize() {

    setStatus("NEXSUS AI is ready. Ask me anything!");

    await refreshChatHistory();

    try {

        const response = await fetch(
            `${BASE_URL}/chats/${encodeURIComponent(SESSION_ID)}`
        );

        if (response.ok) {

            const data = await response.json();

            renderMessages(data.messages || []);

            activeChatTitle.textContent =
                data.chat.title || "NEXSUS AI";

        } else {

            showWelcome();

        }

    } catch (error) {

        console.error("Session restore error:", error);

        showWelcome();

    }

}

initialize();

console.log("NEXSUS AI CHAT + MEMORY SYSTEM READY!");