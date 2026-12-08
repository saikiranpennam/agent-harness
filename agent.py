import json
import os
from dotenv import load_dotenv
from openai import OpenAI
from pathlib import Path
from prompt_toolkit import PromptSession

PROJECT_DIR = Path(__file__).resolve().parent
SKILL_FILE = PROJECT_DIR / "agent_skills" / "socratic-tutor" / "SKILL.md"
SESSION_FILE = PROJECT_DIR / "data"/ "sessions" / ".tutor_session.json"
MODEL = "z-ai/glm-5.3-flash"
MAX_READ_BYTES = 100_000

load_dotenv()

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ["OPENROUTER_API_KEY"],
)

# File permissions apply only to this run. They aren't saved with the lesson.
allowed_files: set[Path] = set()

# helpers
def trace(sender: str, receiver: str, text: str):
    print(f"    [{sender} -> {receiver}] {text}")


def read_files(path: Path) -> str:
    target = Path(path).expanduser().resolve()

    if target not in allowed_files:
        raise ValueError("File not approved. Use /attach <path> first")

    if not target.is_file():
        raise ValueError("The required path is not a regular file.")

    with target.open("rb") as file:
        content = file.read(MAX_READ_BYTES + 1)
    
    if len(content) > MAX_READ_BYTES:
        raise ValueError("The file exceeds the read limit.")
    
    return content.decode("utf-8")


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_files",
            "description": "Read a text file that the user has approved with /attach",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
]

TOOL_FUNCTIONS = {
    "read_files": read_files,
}


def ask_model(messages):
    trace("harness", "model", f"sending {len(messages)} messages(s)")
    
    response = client.chat.completions.create(
        model=MODEL,
        messages=messages,
        tools=TOOLS,
        reasoning_effort="low", # depending on the model, pass the parameter
    )
    
    reply = response.choices[0].message
    messages.append(reply)

    for call in reply.tool_calls or []:
        trace(
            "model",
            "harness",
            f"please run {call.function.name}{call.function.arguments}",
        )

    if reply.content:
        trace("model", "harness", f"text reply ({len(reply.content)}) characters")

    return reply


def run_tools(call) -> str:
    """Run the tool the model asked for and return its result."""
    name = call.function.name
    
    if not name in TOOL_FUNCTIONS:
        return f"Error: there's no tool called {name}"

    try:
        args = json.loads(call.function.arguments)
        trace("harness", "tool", f"{call.function.name}({args})")
        result = TOOL_FUNCTIONS[call.function.name](**args)
    except (ValueError, TypeError) as exc:
        return f"Error: {exc}"
    except (OSError, RuntimeError):
        return "Error: could not open the requested file."
    
    trace("tool", "harness", f"{len(result)} characters")
    
    return result


SYSTEM_PROMPT = (
    "You are a tutor. Follow the tutoring skill below for this conversation.\n\n"
    + SKILL_FILE.read_text(encoding="utf-8")
)

SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)

lesson_history = []
if SESSION_FILE.exists():
    lesson_history = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
    trace("memory", "harness", f"restored {len(lesson_history)} lesson messages")

lesson_messages = [
    {"role": "system", "content": SYSTEM_PROMPT},
    *lesson_history,
]

mode = "chat"
chat_messages = [
    {"role": "system", "content": "You are a helpful chat assistant."},
]
print("Starting in chat mode. Use /learn to resume tutoring or /chat to switch back.")

if __name__=="__main__":
    # Agent Loop
    prompt_session = PromptSession()
    while True:
        user_input = prompt_session.prompt(f"you [{mode}] -> harness: ").strip()
        
        if user_input.lower() in {"/q", "/quit", "/exit"}:
            print("Harness terminated by you.")
            break

        # Mode commands are hadnles locally, not sent to the model
        if user_input in {"/learn", "/chat"}:
            mode = "learn" if user_input == "/learn" else "chat"
            trace("harness", "mode", f"switched to {mode}")
            continue

        command, _, argument = user_input.partition(" ")
        
        if command == "/attach":
            if not argument.strip():
                print("Usage: /attach <path>")
                continue

            try:
                target = Path(argument.strip()).expanduser().resolve(strict=True)
                if not target.is_file():
                    print("Choose a regular file.")
                    continue
            except (OSError, ValueError, RuntimeError):
                print("Could not resolve that file.")
                continue

            allowed_files.add(target)
            trace("harness", "files", f"approved {target}")
            continue

        # Both modes use the same model/tool loop, but not the same history
        messages = lesson_messages if mode == "learn" else chat_messages
        user_message = {"role": "user", "content": user_input}
        messages.append(user_message)

        reply = ask_model(messages)

        while reply.tool_calls:
            for call in reply.tool_calls:
                result = run_tools(call)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": result,
                    },
                )

            reply = ask_model(messages)

        # Only completed, visible turns in learning mode go to disk
        if mode == "learn" and reply.content:
            lesson_history.extend([
                {"role": "assistant", "content": reply.content},
            ])

            temporary = SESSION_FILE.with_suffix(".tmp")
            temporary.write_text(
                json.dumps(lesson_history, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            temporary.replace(SESSION_FILE)
            trace("harness", "memory", f"saved {len(lesson_history)} lesson messages")

        print(f"harness -> you: {reply.content}")
