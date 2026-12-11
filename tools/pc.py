"""Control the computer (Ubuntu GNOME, PipeWire audio)."""
import configparser
import datetime
import shutil
import subprocess
from pathlib import Path

import psutil

from .registry import tool

APP_DIRS = [
    Path("/usr/share/applications"),
    Path.home() / ".local/share/applications",
    Path("/var/lib/snapd/desktop/applications"),
    Path("/var/lib/flatpak/exports/share/applications"),
    Path.home() / ".local/share/flatpak/exports/share/applications",
]


def _desktop_apps():
    """Return {display name: desktop file id} for installed apps."""
    apps = {}
    for d in APP_DIRS:
        if not d.is_dir():
            continue
        for f in d.glob("*.desktop"):
            cp = configparser.RawConfigParser(strict=False, interpolation=None)
            try:
                cp.read(f, encoding="utf-8")
                entry = cp["Desktop Entry"]
            except Exception:
                continue
            if entry.get("NoDisplay", "false").lower() == "true":
                continue
            name = entry.get("Name")
            if name:
                apps[name] = f.stem
    return apps


def _detach(cmd):
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


@tool("open_app", "Open an installed application by name, e.g. 'firefox', 'files', 'calculator', 'vs code'.",
      {"name": {"type": "string", "description": "Application name"}}, ["name"])
def open_app(name):
    q = name.lower().strip()
    apps = _desktop_apps()
    # exact name match, then partial match on name or file id
    match = next((i for n, i in apps.items() if n.lower() == q), None)
    if not match:
        match = next((i for n, i in apps.items() if q in n.lower() or q in i.lower()), None)
    if match:
        _detach(["gtk-launch", match])
        return f"Launched {match}."
    if shutil.which(q):
        _detach([q])
        return f"Launched {q}."
    return f"Couldn't find an app called '{name}'."


@tool("open_url", "Open a website or link in the default browser. For a web search, give a search URL.",
      {"url": {"type": "string"}}, ["url"])
def open_url(url):
    if "://" not in url:
        url = "https://" + url
    _detach(["xdg-open", url])
    return f"Opened {url}."


@tool("play_on_youtube", "Search YouTube for a song or video and open the results in the browser.",
      {"query": {"type": "string"}}, ["query"])
def play_on_youtube(query):
    from urllib.parse import quote_plus
    return open_url("https://www.youtube.com/results?search_query=" + quote_plus(query))


@tool("set_volume", "Set the speaker volume to a percentage, or mute/unmute.",
      {"percent": {"type": "integer", "description": "0-100"},
       "mute": {"type": "boolean", "description": "true to mute, false to unmute"}})
def set_volume(percent=None, mute=None):
    sink = "@DEFAULT_AUDIO_SINK@"
    if mute is not None:
        subprocess.run(["wpctl", "set-mute", sink, "1" if mute else "0"], check=True)
    if percent is not None:
        p = max(0, min(100, int(percent)))
        subprocess.run(["wpctl", "set-volume", sink, f"{p}%"], check=True)
    out = subprocess.run(["wpctl", "get-volume", sink], capture_output=True, text=True).stdout
    return f"Done. Now: {out.strip()}"


@tool("take_screenshot", "Take a screenshot of the screen and save it to ~/Pictures.")
def take_screenshot():
    folder = Path.home() / "Pictures"
    folder.mkdir(exist_ok=True)
    path = folder / f"jarvis-{datetime.datetime.now():%Y%m%d-%H%M%S}.png"
    for cmd in (["gnome-screenshot", "-f", str(path)], ["grim", str(path)], ["scrot", str(path)]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, timeout=20)
            if path.exists():
                return f"Screenshot saved to {path}."
    return "No screenshot tool found. Install one with: sudo apt install gnome-screenshot"


@tool("system_status", "Get battery, CPU, memory and disk usage of this computer.")
def system_status():
    info = {
        "cpu_percent": psutil.cpu_percent(interval=0.5),
        "memory_percent": psutil.virtual_memory().percent,
        "disk_percent": psutil.disk_usage("/").percent,
    }
    bat = psutil.sensors_battery()
    if bat:
        info["battery_percent"] = round(bat.percent)
        info["charging"] = bat.power_plugged
    return info


@tool("lock_screen", "Lock the computer screen.")
def lock_screen():
    subprocess.run(["loginctl", "lock-session"])
    return "Screen locked."


@tool("run_command",
      "Run a Linux shell command and return its output. Use only when no other tool fits. "
      "The user must approve each command.",
      {"command": {"type": "string"}}, ["command"],
      confirm=lambda a: f"Run shell command:  {a.get('command')}")
def run_command(command):
    p = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=60)
    out = (p.stdout + p.stderr).strip()
    return f"exit code {p.returncode}\n{out[-4000:]}" if out else f"exit code {p.returncode} (no output)"
