# Jarvis

A personal voice and text assistant for Ubuntu (GNOME on Wayland, PipeWire audio), written in Python 3.12.
`README.md` is the user guide. This file covers how to work on the code.

# Rules
- Instead of hardcoding every workflow, try to orchestrate tasks. Have a brain/orchestrator which orchestrates tasks to diff speacialised agents which uses required tool calls to meet the needs.
- If it is a sensitive step then ask before performing it
-

# Project Requirements


## Hard constraints (the owner decided these)

- **Free hosted APIs only.** The brain is Groq (default `openai/gpt-oss-120b`) or Gemini, chosen by
  `LLM_PROVIDER` in `.env`. No paid APIs (including the Claude API) and no local models. Voice input
  is always Groq Whisper; voice output is edge-tts.
- **Direct behaviour.** Jarvis carries out tasks immediately and replies in 1–2 sentences. It asks one
  clarifying question only when something essential is missing. Keep `PERSONA` in `brain.py` that way.
- **Email and calendar changes need approval.** Reading is free. Send, reply, mark read, trash, and
  update or delete calendar events use `confirm=` in the `@tool` decorator, so `registry.run_tool`
  asks the user before running them. Never move this check into the prompt only.

## Layout

| File | Role |
|---|---|
| `main.py` | CLI entry point, terminal and hands-free modes, terminal approval prompt |
| `dashboard.py` | stdlib `ThreadingHTTPServer`. `Hub` holds the event log, status, approvals and a single worker thread that talks to the brain |
| `dashboard/index.html` | the whole dashboard (vanilla JS/CSS, no build). Floating node network around an arc-reactor core, with a canvas for links and data packets. Not a chat log |
| `brain.py` | OpenAI-compatible chat loop with tool calls; `PERSONA` system prompt; switches automatically if a model is retired |
| `voice.py` | `pw-record` → silence detection → Whisper; edge-tts → `pw-play` |
| `config.py` | reads `.env`; provider presets in `PROVIDERS` |
| `tools/registry.py` | `@tool(name, description, params, required, confirm=None)`; `run_tool` drops unknown args, enforces approvals, and turns exceptions into strings for the model |
| `tools/*.py` | pc, web (DDG + Open-Meteo), memory, reminders (+ todos + scheduler thread), email_tools (IMAP/SMTP app password), calendar_tools (Google Calendar REST) |
| `data/` | runtime JSON plus `google_token.json` (gitignored, private) |

## Adding a tool

1. Write a function in a `tools/` module and decorate it with `@tool(...)`. Return a str, or something JSON-serialisable.
2. A new module must be imported in **both** `main.py` and `dashboard.py`, or its tools won't register.
3. If it changes anything outside Jarvis (sends, deletes, edits), add `confirm=lambda a: "<what will happen>"`.
4. For dashboard animation, map the tool name to a node in `TOOL_NODE` in `dashboard/index.html`.

## Dashboard security (keep it)

The server binds to `127.0.0.1` only. It checks the `Host` header (blocks DNS rebinding) and requires
an `X-Jarvis-Token` header. A new token is made on every start and inserted into the page in place of
`__JARVIS_TOKEN__`. Every API route except `/` needs the token. Text from email and the web goes into
the DOM with `textContent`, never `innerHTML`.

## Testing

- Never test against the owner's real data. Point `config.DATA_DIR` and the module paths
  (`memory.PATH`, `reminders.REM_PATH`, `reminders.TODO_PATH`) at a temporary folder first.
- Replace `brain.Brain` with a fake (or set `b.client` to a fake) to test the tool loop without the API.
  Replace `calendar_tools._call` to simulate Google.
- To check the dashboard: run it on another port (e.g. 8799) with a fake brain, then
  `google-chrome --headless=new --window-size=1600,950 --virtual-time-budget=5000 --screenshot=...`.
  CSS transitions can show half-finished in those screenshots.
- Don't send email, delete events or change the volume while testing. The owner's Jarvis may already
  be running on port 8765, so leave it alone.
