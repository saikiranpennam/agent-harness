import json
import os
from dotenv import load_dotenv
from openai import OpenAI
from pathlib import Path

load_dotenv()

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ["OPENROUTER_API_KEY"],
)
MODEL = "z-ai/glm-5.3-flash"
SKILL_PATH = Path("agent_skills/socratic-tutor/SKILL.md")

PROJECT_DIR = Path(__file__).resolve().parent
SESSION_FILE = PROJECT_DIR / "data"/ "sessions" / ".tutor_session.json"

# helper functions
def list_files(folder: Path) -> str:
    return "\n".join(path.name for path in Path(folder).iterdir())


def read_files(path: Path) -> str:
    return Path(path).read_text()


def load_skill(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"Skill not found at: {path}")

    content = path.read_text(encoding="utf-8")

    if len(content) > 50_000:
        raise ValueError("Skill too large")

    return content


SYSTEM_PROMPT = f"""
You are an helpful AI assistant.

Follow the agent skill below whenever the user explicitly asks to be 
taught, tutored, quizzed, or drilled on a topic.


<agent-skill>
{load_skill(SKILL_PATH)}
</agent-skill>
""".strip()


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List the files in a folder.",
            "parameters": {
                "type": "object",
                "properties": {"folder": {"type": "string"}},
                "required": ["folder"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_files",
            "description": "Read a text file and return its contents.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
]

TOOL_FUNCTIONS = {
    "list_files": list_files,
    "read_files": read_files,
}


def trace(sender: str, receiver: str, text: str):
    print(f"    [{sender} -> {receiver}] {text}")


def ask_model(messages):
    trace("harness", "model", f"sending {len(messages)} messages(s)")
    response = client.chat.completions.create(
        model=MODEL,
        messages=messages,
        tools=TOOLS,
        reasoning_effort="low",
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


def run_tools(call):
    """Run the tool the model asked for and return its result."""
    name = call.function.name
    
    if not name in TOOL_FUNCTIONS:
        return f"Error: there's no tool called {name}"
    
    args = json.loads(call.function.arguments)
    
    trace("harness", "tool", f"{call.function.name}({args})")
    result = TOOL_FUNCTIONS[call.function.name](**args)
    trace("tool", "harness", f"{len(result)} characters")
    
    # Ontology stage: tool -> ontology -> harness
    result = tool_result(name, args, result)
    
    return result


def tool_result(tool_name: str, args: dict, result: str) -> str:
    """
    Ontology stage:
    validates that a tool result in acceptable in this agent's mechanism.
    """
    trace("ontology", "harness", f"checking  result from {tool_name}")

    if tool_name == "read_files":
        requested_path = Path(args["path"]).resolve()

        # Domain rule: the agent may only read regular text files.
        if not requested_path.is_file():
            raise ValueError("Ontology rejected result: path is not a file.")

        # Domain rule: keep reads bounded
        if len(result) > 50_000:
            raise ValueError("Ontology rejected result: file is too large.")

    if tool_name == "list_files":
        # Domain rule: a directory listing contains name, not full paths.
        for name in result.splitlines():
            if "/" in name or "\\" in name:
                raise ValueError(
                    "Ontology rejected result: listing contained a path."
                )

    trace("ontology", "harness", "result accepted")
    return result


messages = [
    {
        "role": "system",
        "content": SYSTEM_PROMPT,
    }
]
lesson_history = []

if SESSION_FILE.exists():
    lesson_history = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
    messages.extend(lesson_history)
    trace("memory", "harness", f"restored {len(lesson_history)} messages")


if __name__=="__main__":
    SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)


    while True:
        user_input = input("you -> harness: ").strip()
        
        if user_input.lower() in {"q", "quit", "exit"}:
            print("Harness terminated by you.")
            break

        messages.append({"role": "user", "content": user_input})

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

        if reply.content:
            lesson_history.extend([
                {"role": "user", "content": user_input},
                {"role": "assistant", "content": reply.content},
            ])

            temporary = SESSION_FILE.with_suffix(".tmp")
            temporary.write_text(
                json.dumps(lesson_history, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            temporary.replace(SESSION_FILE)
            trace("harness", "memory", f"saved {len(lesson_history)} messages")

        print(f"harness -> you: {reply.content}")
