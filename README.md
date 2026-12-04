# agent-harness

A lightweight, transparent AI agent harness built in Python. It provides a custom REPL loop around OpenRouter's chat-completion API, with manual tool orchestration, an "ontology" validation layer, and pluggable agent skills. A secondary experiment using `pydantic-ai` for structured tool calling is included for comparison.

## What's inside

- **`agent.py`** — the main harness. A hand-rolled agent loop with:
  - Direct OpenRouter client calls (`z-ai/glm-5.3-flash`)
  - OpenAI-style function calling for `list_files` and `read_files`
  - An explicit **ontology stage** that validates tool outputs before they are returned to the model (e.g., bounding file sizes, enforcing that directory listings contain only filenames)
  - **Agent skills** loaded from markdown (see `agent_skills/socratic-tutor/SKILL.md`)
  - Full trace logging showing every message pass: user → harness → model → harness → tool → ontology → harness

- **`src/agent_harness/`** — package stub for future library extraction.

- **`agent_skills/`** — skill definitions in Markdown. Currently contains **socratic-tutor**: a structured Socratic tutoring skill with diagnostics, skill maps (levels 0–5), spaced review, and strict mastery criteria.

## How it works

```
User → Harness → Model
              ← Model (tool_call)
         Harness → Tool
         Tool → Ontology (validation)
         Ontology → Harness → Model
         Model → Harness → User
```

The harness is intentionally manual: you manage the message list, dispatch tools by name, and run the ontology gate yourself. This makes every step inspectable.

## Setup

Requires Python 3.13+ and `uv`.

```bash
# Install dependencies
uv sync

# Set your API keys
cp .env .env.local
# edit .env.local
```

Required environment variables:
- `OPENROUTER_API_KEY` — for the main agent loop

## Running the harness

```bash
uv run python agent.py
```

You will see:
```
you -> harness: teach me about recursion
```

The model will load the **socratic-tutor** skill (if the trigger phrase matches) and run the full diagnostic → skill map → teaching loop.

### Supported tools

| Tool | Description |
|------|-------------|
| `list_files(folder)` | List files in a directory (returns filenames only) |
| `read_files(path)` | Read a text file (enforced 50 KB limit, regular files only) |

### User commands (inside socratic-tutor skill)

The skill defines inline commands the user can type anytime:
- `show progress` — render the ASCII skill map
- `harder` / `easier` — adjust difficulty
- `just tell me` — override Socratic mode for one question
- `save state` — emit a compact resume block
- `resume from:` — restore a saved session

## Design notes

- **Why manual?** The harness avoids opaque agent frameworks so you can see every message, tool call, and validation step. The ontology layer is a deliberate seam for enforcing domain constraints (file size limits, path sanitization) that are easy to miss when frameworks handle results automatically.
- **Why OpenRouter?** Provides access to frontier models with a single API key and OpenAI-compatible interface.
- **Skills as Markdown** — skills are plain text injected into the system prompt. This keeps prompts version-controlled and editable without touching code.

## Future hooks

- Expand tool registry beyond filesystem (e.g., code execution, web search)
- Persist message history and skill state across sessions
- Convert the ontology layer into configurable schema validators
- Extract `src/agent_harness` into a reusable harness library

## File map

```
agent-harness/
├── agent.py                          # Main REPL harness
├── pyproject.toml                    # uv project config
├── src/agent_harness/__init__.py     # Package stub
├── agent_skills/
│   └── socratic-tutor/SKILL.md       # Tutoring skill definition
└── README.md
```
