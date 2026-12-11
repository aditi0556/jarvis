# J.A.R.V.I.S.

A personal voice and text assistant for Linux. It runs on free APIs only:

| Part | Service | Cost |
|---|---|---|
| Brain | Groq (`openai/gpt-oss-120b`) or Google Gemini (`gemini-2.5-flash`) | free tier |
| Ears | Groq Whisper (`whisper-large-v3-turbo`) | free tier |
| Voice | Microsoft Edge neural voices (`edge-tts`) | free, no key |
| Web, news | DuckDuckGo | free, no key |
| Weather | Open-Meteo | free, no key |

## Setup (5 minutes)

1. Get a free Groq key at <https://console.groq.com/keys> (sign in with Google, no card needed).
2. Create your settings file:
   ```bash
   cp .env.example .env
   ```
   Open `.env` and fill in `GROQ_API_KEY`, `USER_NAME` and `HOME_CITY` (a town or city name, e.g. `Surathkal`).
3. Run it:
   ```bash
   ./jarvis --dashboard   # holographic web dashboard (recommended)
   ./jarvis               # terminal: type, or press Enter on an empty line to speak
   ./jarvis --handsfree   # always listening: "Jarvis, what's the weather?"
   ./jarvis --quiet       # text replies only
   ```

If you're setting up on a new machine, create the environment first:
`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`

### The dashboard
`./jarvis --dashboard` opens <http://127.0.0.1:8765> in your browser:
- **Arc reactor:** click it (or press Ctrl+Space) to speak. Its colour shows what Jarvis is doing: cyan means standing by, green means listening, amber means thinking.
- Live system vitals, weather, reminder countdowns, tasks you can add and tick off, and memory you can prune, all inside the nodes.
- **Floating nodes** (You, System, Weather, Web, Email, Memory, Reminders, Tasks, PC Control) linked to the core. Data packets flow along the links whenever Jarvis uses one. Click a node for its full details.
- Jarvis's latest reply appears under the core, and a live data stream logs each tool call.
- **Approvals** pop up as an "AUTHORISATION REQUIRED" panel. Esc denies.

Only this computer can reach it: it listens on 127.0.0.1 and needs a secret token that changes on
every start. Change the port with `DASHBOARD_PORT` in `.env`.

### Email (optional)
For Gmail, turn on 2-Step Verification, then create an **App Password** at
<https://myaccount.google.com/apppasswords>. Put it in `.env` as `EMAIL_APP_PASSWORD`,
not your normal password. Other providers work too: change `IMAP_HOST` and `SMTP_HOST`.

### Google Calendar (optional, about 10 minutes, one time)
Google makes every app that uses Calendar register first. It's free, and you register your own copy:

1. Open <https://console.cloud.google.com/>, then create a project (top bar → *New project* → name it `Jarvis`).
2. Turn on the Calendar API: <https://console.cloud.google.com/apis/library/calendar-json.googleapis.com> → **Enable**.
3. Go to **Google Auth Platform** (<https://console.cloud.google.com/auth/overview>) → *Get started*:
   app name `Jarvis`, your Gmail as support email, audience **External**, then finish.
4. Under **Audience**, click **Publish app** (→ *In production*). If you skip this, Google signs Jarvis out
   every 7 days. You don't need Google's verification for personal use.
5. Under **Clients** → *Create client* → type **Desktop app** → *Create* → **Download JSON**.
   Save it in this folder as `credentials.json`.
6. Run `./jarvis --connect-calendar`. A browser tab opens: pick your account. At "Google hasn't verified
   this app", click *Advanced* → *Go to Jarvis* (it's your own app), then allow calendar access.

Jarvis only gets access to calendar events, not your other Google data. The sign-in is saved in
`data/google_token.json`. Keep that file and `credentials.json` private, like `.env`. To revoke
access at any time, go to <https://myaccount.google.com/connections>.

## What it can do

- **PC:** open apps and websites, play on YouTube, set the volume, take screenshots, lock the screen, report system status, run shell commands
- **Web:** search, news, weather, read web pages
- **Memory:** remembers facts about you between sessions (`data/memory.json`)
- **Reminders:** timers, reminders (spoken out loud plus a desktop notification), and a to-do list
- **Email:** read, search, summarise and prioritise your inbox; send, reply, mark as read and trash, but only when you ask
- **Calendar:** see your schedule, find free time, add events; moving or deleting an event needs your approval

Example things to say:
- "Summarise my unread emails and tell me which ones need a reply."
- "Remind me to call mom in 20 minutes."
- "Open VS Code and set the volume to 40."
- "What's the news in AI today?"
- "Remember that my exam is on 15 January."
- "Put a project meeting with Rahul in my calendar tomorrow at 3pm."
- "Am I free on Friday afternoon?"

## Safety

Some actions **always ask you to type `y` in the terminal first**: running shell commands, and
sending, replying to, marking or deleting email, and changing or deleting calendar events. This check is in the code (`tools/registry.py`),
not just in the prompt, so the AI cannot skip it. Reading email never marks anything as read.

## Adding your own abilities

Add a function anywhere in `tools/` with the `@tool` decorator:

```python
@tool("flip_coin", "Flip a coin.")
def flip_coin():
    import random
    return random.choice(["heads", "tails"])
```

If you create a new file, import it at the top of `main.py`. That's all you need.

## Switching the brain

Set `LLM_PROVIDER` in `.env` to `groq` (the default) or `gemini`:
- **Groq:** set `GROQ_API_KEY`. The default model is `openai/gpt-oss-120b`.
- **Gemini:** set `GEMINI_API_KEY` (free at <https://aistudio.google.com/apikey>). The default model is `gemini-2.5-flash`.
  Keep `GROQ_API_KEY` too, because voice input always uses Groq's Whisper.

Free model lineups change. If a model is retired, Jarvis switches to the best one your key can
still use and tells you. To choose a model yourself, set `LLM_MODEL` in `.env`.

## Files

```
main.py          terminal loop, voice/text modes, approval prompts
dashboard.py     local web server behind the dashboard
dashboard/       the dashboard page (index.html)
brain.py         LLM chat with the tool-calling loop and Jarvis's personality
voice.py         mic recording (pw-record), Whisper speech-to-text, edge-tts voice
config.py        reads .env
tools/           everything Jarvis can do (pc, web, memory, reminders, email_tools, calendar_tools)
data/            your memory, reminders, to-dos and Google sign-in token (created at first run)
```
