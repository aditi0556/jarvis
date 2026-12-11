"""Tool registry: every function Jarvis can call is registered here with its schema.

Tools marked `confirm=...` never run until the user types "y" in the terminal.
That check lives in code, so the model can't skip it.
"""
import json

TOOLS = {}

# main.py replaces this with a real yes/no prompt.
confirm_handler = lambda question: False


def tool(name, description, params=None, required=None, confirm=None):
    """Register a function as a tool.

    confirm: None for safe tools, or a function(args) -> str that describes the
    action; the user is asked to approve that description first.
    """
    def deco(fn):
        TOOLS[name] = {
            "fn": fn,
            "confirm": confirm,
            "schema": {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description,
                    "parameters": {
                        "type": "object",
                        "properties": params or {},
                        "required": required or [],
                    },
                },
            },
        }
        return fn
    return deco


def schemas():
    return [t["schema"] for t in TOOLS.values()]


def run_tool(name, raw_args):
    if name not in TOOLS:
        return f"Error: unknown tool '{name}'."
    try:
        args = json.loads(raw_args) if raw_args else {}
        if not isinstance(args, dict):
            args = {}
    except json.JSONDecodeError:
        return "Error: tool arguments were not valid JSON."
    entry = TOOLS[name]
    # models sometimes invent extra arguments: drop anything the tool doesn't define
    allowed = entry["schema"]["function"]["parameters"]["properties"]
    args = {k: v for k, v in args.items() if k in allowed}
    if entry["confirm"]:
        if not confirm_handler(entry["confirm"](args)):
            return "The user DECLINED this action. Do not retry it unless they ask again."
    try:
        result = entry["fn"](**args)
    except TypeError as e:
        return f"Error: bad arguments for {name}: {e}"
    except Exception as e:  # report failures to the model instead of crashing
        return f"Error while running {name}: {e}"
    return result if isinstance(result, str) else json.dumps(result, default=str)
