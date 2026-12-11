"""J.A.R.V.I.S. - run with:  .venv/bin/python main.py   (or ./jarvis)

  Type a message, or just press Enter to speak.
  --dashboard   open the holographic web dashboard instead of the terminal.
  --handsfree   listen continuously; only respond when you say "Jarvis".
  --quiet       don't speak replies aloud.
"""
import argparse
import re
import sys
import threading

import config
from tools import registry
# importing these modules registers their tools
from tools import pc, web, memory, reminders, email_tools, calendar_tools  # noqa: F401
import voice
from brain import Brain

CYAN, YELLOW, DIM, RED, RESET = "\033[96m", "\033[93m", "\033[2m", "\033[91m", "\033[0m"
_print_lock = threading.Lock()
speak_enabled = True


def say(text):
    with _print_lock:
        print(f"{CYAN}Jarvis:{RESET} {text}\n")
    if speak_enabled:
        voice.speak(text)


def confirm(description):
    """Ask in the terminal before any risky action. Only 'y' or 'yes' approves."""
    with _print_lock:
        print(f"\n{YELLOW}⚠ Jarvis wants to:{RESET}\n{description}")
    if speak_enabled:
        voice.speak("I need your approval on screen before I do that.")
    try:
        answer = input(f"{YELLOW}Approve? [y/N]: {RESET}").strip().lower()
    except EOFError:
        answer = ""
    return answer in ("y", "yes")


def show_tool(name, args):
    with _print_lock:
        print(f"{DIM}  ↳ {name} {args or ''}{RESET}")


def handle(brain, text):
    print(f"{DIM}  thinking...{RESET}")
    say(brain.ask(text, on_tool=show_tool))


def text_mode(brain):
    global speak_enabled
    print(f"{DIM}Type a message, or press Enter on an empty line to speak. "
          f"Commands: /mute, /unmute, /quit{RESET}\n")
    while True:
        try:
            line = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if line in ("/quit", "/exit", "exit", "quit"):
            break
        if line == "/mute":
            speak_enabled = False
            print(f"{DIM}  voice replies off{RESET}")
            continue
        if line == "/unmute":
            speak_enabled = True
            print(f"{DIM}  voice replies on{RESET}")
            continue
        if not line:
            print(f"{DIM}  🎙  listening...{RESET}")
            try:
                line = voice.listen()
            except Exception as e:
                print(f"{RED}  voice input failed: {e}{RESET}")
                continue
            if not line:
                print(f"{DIM}  (didn't hear anything){RESET}")
                continue
            print(f"You (voice): {line}")
        handle(brain, line)
    say("Goodbye.")


WAKE = re.compile(r"\b(hey\s+)?jarvis\b[\s,.!?]*", re.I)


def handsfree_mode(brain):
    print(f"{DIM}Hands-free: say \"Jarvis, ...\" to talk. Ctrl+C to quit.{RESET}\n")
    try:
        while True:
            try:
                heard = voice.listen(max_wait=30)
            except Exception as e:
                print(f"{RED}  voice input failed: {e}{RESET}")
                continue
            m = WAKE.search(heard or "")
            if not m:
                continue
            command = heard[m.end():].strip()
            print(f"You (voice): {heard}")
            if not command:  # just "Jarvis" - wait for the actual request
                say("Yes?")
                command = voice.listen()
                if not command:
                    continue
                print(f"You (voice): {command}")
            handle(brain, command)
    except KeyboardInterrupt:
        say("Goodbye.")


def main():
    global speak_enabled
    ap = argparse.ArgumentParser(description="J.A.R.V.I.S. personal assistant")
    ap.add_argument("--connect-calendar", action="store_true", help="sign in to Google Calendar (one time)")
    ap.add_argument("--dashboard", action="store_true", help="open the web dashboard")
    ap.add_argument("--no-browser", action="store_true", help="with --dashboard: don't open a browser tab")
    ap.add_argument("--handsfree", action="store_true", help="always listen for 'Jarvis'")
    ap.add_argument("--quiet", action="store_true", help="don't speak replies")
    args = ap.parse_args()
    speak_enabled = not args.quiet

    if args.connect_calendar:
        calendar_tools.connect()
        events = calendar_tools.upcoming(days=7, limit=5)
        print(f"{CYAN}Calendar connected.{RESET} Next events:")
        for e in events:
            print(f"  {e['start']}  {e['title']}")
        if not events:
            print("  (nothing in the next 7 days)")
        return

    if not config.LLM_API_KEY:
        key = "GROQ_API_KEY" if config.LLM_PROVIDER == "groq" else "GEMINI_API_KEY"
        print(f"{RED}No {key} found in .env (LLM_PROVIDER={config.LLM_PROVIDER}). "
              f"See README.md for how to get a free key.{RESET}")
        sys.exit(1)

    if args.dashboard:
        import dashboard
        dashboard.run(speak=speak_enabled, open_browser=not args.no_browser)
        return

    registry.confirm_handler = confirm
    brain = Brain()
    reminders.start_scheduler(lambda text: say(f"⏰ {text}"))

    print(f"{CYAN}J.A.R.V.I.S. online{RESET} {DIM}(model: {config.LLM_MODEL}, "
          f"{len(registry.TOOLS)} tools){RESET}")
    say(f"Online and at your service{', ' + config.USER_NAME if config.USER_NAME else ''}.")
    handsfree_mode(brain) if args.handsfree else text_mode(brain)


if __name__ == "__main__":
    main()
