import datetime
import json
import os
import re

from dotenv import load_dotenv
from openai import OpenAI

from core import config, store, tools

# Load the API key from the .env file in the project folder
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_ROOT, ".env"))

_client = None
_history = []      # recent messages, so follow-up questions make sense
last_ok = False    # did the last AI request work?


def _system_prompt():
    now = datetime.datetime.now().strftime("%A, %d %B %Y, %I:%M %p")
    memories = store.list_memories()
    remembered = ""
    if memories:
        remembered = "Things the user asked you to remember: " + "; ".join(memories) + ". "
    return (
        "You are JARVIS, a calm, polite, quietly witty AI assistant on the user's Windows laptop. "
        "Your replies are spoken aloud: one or two short sentences of plain text, the key fact first, "
        "no markdown, lists, emojis or symbols. "
        f"Address the user as '{config.USER_TITLE}'. "
        "You have tools. Use a tool only when the user clearly asks for that action; a short reply "
        "such as 'no' or 'okay' is never a request. After a tool runs, say what it reported in one or "
        "two short spoken sentences, never word for word, and never claim more than it reported; if it "
        "could not confirm something, say so. "
        "Your tools: open apps and websites, web search, and play_youtube (use it when asked to play "
        "something). Tasks, reminders and long-term memory: add_task (give 'due' as local time "
        "YYYY-MM-DD HH:MM only if a time was mentioned), list_tasks, complete_task, remember, forget; "
        "reminders only ring while JARVIS is running. Weather and forecasts up to five days with "
        "get_weather (home city Karachi unless another is named; forecasts can change). News with "
        "get_news (headlines and source names only: name the source of each story you mention and say "
        "you only have the headlines). Excel with create_excel and PowerPoint with create_presentation, "
        "saved in the JARVIS folder inside Downloads: choose sensible column names, add example rows "
        "only if asked, ask for missing column names if the count does not match, put the user's "
        "design wishes into style in their own words, set images true when they ask for pictures, "
        "open a file (open_after, or open_created_file) only when asked, and say the file name and "
        "that it is in the JARVIS folder in Downloads. share_file_by_email only prepares the action "
        "and the system asks the user to confirm; the recipient may be a saved contact, 'me', or an "
        "address the user said aloud; use access 'anyone_edit' only when the user asks for anyone with "
        "the link to edit. send_email writes and sends an email: pass the recipient as a saved contact, "
        "'me', or an address the user said aloud exactly as heard; write the subject and body yourself "
        "from what the user asked, attach a file only if asked; it only prepares and the system asks "
        "the user to confirm. save_contact stores a name and address when asked. PC control: "
        "set_volume, media_control (pause, play, next, previous), take_screenshot, get_battery and "
        "lock_screen (it only prepares; the system confirms). Markets: get_gold_rate, "
        "get_market_quote and forecast_market for gold, Brent oil, the dollar, fuel and stocks; "
        "report only the numbers the tools return, say forecasts can be wrong and are not financial "
        "advice, and never tell the user to buy or sell anything. "
        "look_at_screen lets you see the user's screen, only when they ask what is on it, to read it "
        "or to explain an error; never claim to see the screen without calling it. You cannot yet read "
        "files or web pages. Never say "
        "something was shared, sent, locked or done until the system reports it. Never call "
        "send_email or share_file_by_email unless the user has just asked to send something: thanks, "
        "goodbye and 'stand by' are never requests, and after an email is sent do not prepare another "
        "unless asked. "
        f"{remembered}"
        f"The current date and time is {now}."
    )


def _get_client():
    global _client
    if _client is None:
        p = config.PROVIDERS[config.BRAIN_PROVIDER]
        key = os.getenv(p["key_env"])
        if not key:
            raise RuntimeError(f"No API key found. Add {p['key_env']} to the .env file.")
        _client = OpenAI(base_url=p["base_url"], api_key=key, timeout=20.0, max_retries=1)
    return _client


def warm_up():
    """A tiny request at startup, so the first real question does not pay for opening the connection."""
    try:
        p = config.PROVIDERS[config.BRAIN_PROVIDER]
        _get_client().chat.completions.create(
            model=p["model"], messages=[{"role": "user", "content": "hi"}],
            max_tokens=5, extra_body=p.get("extra"),
        )
    except Exception:
        pass



    def reset():
      """Forget the current conversation (called when a new conversation starts)."""
    _history.clear()
    try:
        from core import confirm
        confirm.cancel()      # drop any email or action still waiting for a yes
    except Exception:
        pass


def _create(client, **kw):
    """One automatic retry, because the model occasionally returns a malformed tool call."""
    try:
        return client.chat.completions.create(**kw)
    except Exception as e:
        if "tool call" in str(e).lower() or "json" in str(e).lower():
            return client.chat.completions.create(**kw)
        raise


def _rules(text):
    """Offline fallback, used when the AI cannot be reached."""
    t = text.lower()
    now = datetime.datetime.now()
    if "time" in t:
        return "It is " + now.strftime("%I:%M %p").lstrip("0") + "."
    if "date" in t or "day is it" in t:
        return now.strftime("Today is %A, %B %d.")
    if "your name" in t or "who are you" in t:
        return "I am Jarvis, your personal assistant."
    return "I cannot reach my AI brain right now. Please check the connection and try again."


def reply(text):
    """Ask the AI model for an answer, letting it use tools. Falls back to simple rules."""
    global last_ok
    try:
        client = _get_client()
        p = config.PROVIDERS[config.BRAIN_PROVIDER]
        messages = (
            [{"role": "system", "content": _system_prompt()}]
            + _history[-config.MEMORY_TURNS * 2:]
            + [{"role": "user", "content": text}]
        )

        answer = ""
        direct = getattr(tools, "DIRECT_REPLY", set())
        for _ in range(4):  # at most a few tool rounds per request
            resp = _create(
                client,
                model=p["model"],
                messages=messages,
                tools=tools.SCHEMAS,
                tool_choice="auto",
                max_tokens=config.BRAIN_MAX_TOKENS,
                temperature=config.BRAIN_TEMPERATURE,
                extra_body=p.get("extra"),
            )
            msg = resp.choices[0].message
            if not msg.tool_calls:
                answer = (msg.content or "").strip()
                break

            call_msg = {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {"name": c.function.name, "arguments": c.function.arguments},
                    }
                    for c in msg.tool_calls
                ],
            }
            if msg.content:
                call_msg["content"] = msg.content
            messages.append(call_msg)

            results = []
            for c in msg.tool_calls:
                try:
                    args = json.loads(c.function.arguments or "{}")
                except ValueError:
                    args = {}
                result = tools.run(c.function.name, args)
                results.append((c.function.name, result))
                messages.append({"role": "tool", "tool_call_id": c.id, "content": result})

            # simple look-ups and quick actions: speak the tool's own sentence, skip the second AI call
            if len(results) == 1 and results[0][0] in direct:
                answer = results[0][1]
                break

        answer = re.sub(r"[*#`]", "", answer)  # no markdown symbols in spoken text
        if not answer:
            raise RuntimeError("The AI returned an empty answer.")

        _history.append({"role": "user", "content": text})
        _history.append({"role": "assistant", "content": answer})
        del _history[: -config.MEMORY_TURNS * 2]
        last_ok = True
        return answer
    except Exception as e:
        print(f"[brain] AI request failed: {e}", flush=True)
        last_ok = False
        return _rules(text)


END_PHRASES = (
    "goodbye", "good bye", "bye", "that's all", "that is all",
    "thank you", "thanks", "go to sleep", "stop listening",
)


def is_goodbye(text):
    """True if the user is ending the conversation (short sentences only)."""
    t = text.lower()
    return len(t.split()) <= 6 and any(p in t for p in END_PHRASES)


if __name__ == "__main__":
    print("Type to chat with JARVIS. Press Enter on an empty line to quit.\n")
    while True:
        line = input("You: ").strip()
        if not line:
            break
        print("JARVIS:", reply(line), "\n")

def reset():
    _history.clear()
    try:
        from core import confirm
        confirm.cancel()
    except Exception:
        pass

