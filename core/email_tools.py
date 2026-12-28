import base64
import mimetypes
import os
import time
from email.message import EmailMessage

from core import addresses, confirm, contacts, google_auth
from core.sharing_tools import _my_email, _pick_file

MAX_PER_HOUR = 10          # a safety brake in case a misheard command repeats
MAX_ATTACH_MB = 18         # Gmail's limit is 25 MB for the whole message
_sent = []                 # times of emails sent in this session


def _recent():
    cutoff = time.time() - 3600
    _sent[:] = [t for t in _sent if t > cutoff]
    return len(_sent)


def _resolve(recipient):
    """Returns (email, label, spoken, error)."""
    name = str(recipient or "").strip()
    if not name:
        return None, None, False, "No recipient was named."
    if name.lower() in ("me", "myself", "my email", "my own email", "mine"):
        return None, "you", False, "ME"
    spoken = addresses.parse(name)
    if spoken:
        return spoken, spoken, True, None
    found = contacts.find(name)
    if not found:
        return None, None, False, (f"I do not have a saved contact called '{name}' and I did not hear an "
                                   "email address. Ask the user to say the address, like abc at gmail dot com.")
    if len(found) > 1:
        return None, None, False, ("More than one saved contact matches '" + name + "': "
                                   + ", ".join(k for k, _ in found) + ". Ask the user which one.")
    return found[0][1], found[0][0].title(), False, None


def _do_send(creds, email, label, subject, body, item):
    """The real work. This only runs after the user has said yes."""
    from googleapiclient.discovery import build

    if _recent() >= MAX_PER_HOUR:
        return "I have already sent ten emails this hour, so I stopped. Nothing was sent."
    msg = EmailMessage()
    msg["To"] = email
    msg["Subject"] = subject
    msg.set_content(f"{body}\n\n--\nSent with my JARVIS assistant.")
    if item:
        ctype = mimetypes.guess_type(item["path"])[0] or "application/octet-stream"
        main, sub = ctype.split("/", 1)
        with open(item["path"], "rb") as f:
            msg.add_attachment(f.read(), maintype=main, subtype=sub, filename=item["name"])
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    try:
        gmail = build("gmail", "v1", credentials=creds, cache_discovery=False)
        sent = gmail.users().messages().send(userId="me", body={"raw": raw}).execute()
    except Exception as e:
        return f"The email was not sent: {str(e)[:150]}"
    if not sent.get("id"):
        return "I could not confirm that Gmail accepted the email."
    _sent.append(time.time())
    extra = f" with {item['name']} attached" if item else ""
    return (f"Done. Gmail accepted your email to {label}{extra}. I cannot see whether it was delivered "
            "or read." + (" If you want this address saved as a contact, tell me the name." if label == email else ""))


def send_email(recipient="", subject="", body="", attachment=""):
    """Prepare an email and ask for confirmation. Nothing is sent yet."""
    try:
        creds = google_auth.get_credentials(interactive=False)
    except Exception as e:
        return f"I cannot do that yet: {e}"

    email, label, spoken, err = _resolve(recipient)
    if err == "ME":
        try:
            email, label = _my_email(creds), "you"
        except Exception as e:
            return f"I could not look up your own address: {str(e)[:150]}"
    elif err:
        return err

    subject = " ".join(str(subject or "").split())[:150]
    body = str(body or "").strip()
    if not subject:
        return "There is no subject yet. Ask the user what the subject should be."
    if not body and not attachment:
        return "There is nothing to send yet. Ask the user what the email should say."
    if _recent() >= MAX_PER_HOUR:
        return "I have already sent ten emails this hour, so I will not send more."

    item = None
    if attachment:
        item = _pick_file(attachment)
        if item is None:
            return "I could not find a file I created with that name to attach."
        if os.path.getsize(item["path"]) > MAX_ATTACH_MB * 1024 * 1024:
            return f"That file is bigger than {MAX_ATTACH_MB} megabytes, so it cannot be attached."

    where = addresses.spell(email) if spoken else f"{label} at {addresses.spell(email)}"
    snippet = " ".join(body.split()[:8]) + ("..." if len(body.split()) > 8 else "")
    description = (f"email {where}, subject {subject}"
                   + (f", with {item['name']} attached" if item else "")
                   + (f", starting {snippet}" if body else ""))
    print(f"[email draft] To: {email}\nSubject: {subject}\nAttachment: {item['name'] if item else 'none'}\n\n{body}\n",
          flush=True)
    confirm.request(description, lambda: _do_send(creds, email, label, subject, body, item))
    return "Nothing has been sent yet. The system will now ask the user to confirm."


def save_contact(name="", email=""):
    """Save a name and address so it can be used later by name."""
    addr = addresses.parse(email)
    if not name.strip() or not addr:
        return "I need both a name and a valid email address to save a contact."
    try:
        contacts.add(name, addr)
    except ValueError as e:
        return str(e)
    return f"Saved {name.strip().title()} as {addresses.spell(addr)}."


SCHEMAS = [
    {"type": "function", "function": {
        "name": "send_email",
        "description": (
            "Write and send a plain email, optionally with a file JARVIS created attached. The recipient "
            "can be a saved contact, 'me', or an email address the user said aloud (pass it exactly as "
            "heard, like 'abc at gmail dot com'). Write the body yourself in the user's voice from what "
            "they asked for. This only PREPARES the email; the user must then say yes."),
        "parameters": {"type": "object", "properties": {
            "recipient": {"type": "string", "description": "Saved contact name, 'me', or a spoken address"},
            "subject": {"type": "string", "description": "The subject line"},
            "body": {"type": "string", "description": "The email text, written in full"},
            "attachment": {"type": "string", "description": "Optional: 'last' or part of a created file's name"},
        }, "required": ["recipient", "subject"]}}},
    {"type": "function", "function": {
        "name": "save_contact",
        "description": "Save a person's name and email address so they can be emailed by name later.",
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string"}, "email": {"type": "string"}}, "required": ["name", "email"]}}},
]

FUNCS = {"send_email": send_email, "save_contact": save_contact}


if __name__ == "__main__":
    print(send_email("me", "JARVIS test", "This is a test email from my assistant."))
    print(confirm.prompt())
    if input("Type yes to send it: ").strip().lower() == "yes":
        print(confirm.resolve("yes")[1])