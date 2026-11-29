
import ollama

print("=" * 40)
print("       NEXSUS AI")
print("  Your Personal AI Assistant")
print("=" * 40)

messages = [
    {
        "role": "system",
        "content": """
        Your name is Nexsus AI.
         You are an intelligent personal AI assistant.

        Always:
        - Reply in the same language as the user.
        - Understand Hindi, English and Hinglish. 
        - Give natural and meaningful answers.
        - Tell funny and original jokes when requested.
        - Avoid repeating previous answers unnecessarily.
        - Be friendly and intelligent.
        - Never introduce yourself as LLaMA.
        - If the user speaks Hinglish, reply in natural Hinglish using English letters.
        - If the user speaks Hindi, reply in natural Hindi.
        - Do not switch to Devanagari unless the user uses it.
        - Avoid awkward or meaningless jokes.
        """
    }
]

while True:
    user_input = input("\nYou: ")

    if user_input.lower() in ["exit", "quit", "bye"]:
        print("Nexsus: Goodbye, boss!")
        break

    messages.append({
        "role": "user",
        "content": user_input
    })

    try:
        response = ollama.chat(
            model="llama3.2:3b",
            messages=messages
        )

        reply = response["message"]["content"]
        print("\nNexsus:", reply)

        messages.append({
            "role": "assistant",
            "content": reply
        })

    except Exception as e:
        print("Error:", e)
