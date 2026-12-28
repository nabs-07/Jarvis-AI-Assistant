import base64
import os
from email.message import EmailMessage

from core import confirm, contacts, google_auth, office_tools, addresses

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
GOOGLE_TYPES = {
    "excel": ("application/vnd.google-apps.spreadsheet", XLSX),
    "powerpoint": ("application/vnd.google-apps.presentation", PPTX),
}
ACCESS_TEXT = {
    "recipient_edit": "so only the recipient can edit it",
    "anyone_edit": "so anyone with the link can edit it",
    "anyone_view": "so anyone with the link can view it",
}
ACCESS_LINE = {
    "recipient_edit": "Only you can edit this file.",
    "anyone_edit": "Anyone with this link can edit this file.",
    "anyone_view": "Anyone with this link can view this file.",
}


def _pick_file(name):
    items = [i for i in office_tools._load_registry()
             if os.path.exists(i["path"]) and office_tools._is_inside_output(i["path"])]
    if not items:
        return None
    q = str(name or "last").lower().strip()
    if q in ("", "last", "latest", "it", "that", "this", "file", "the file"):
        return items[-1]
    matches = [i for i in items if q in i["name"].lower() or q in i["kind"]]
    return matches[-1] if matches else None


def _my_email(creds):
    from googleapiclient.discovery import build
    drive = build("drive", "v3", credentials=creds, cache_discovery=False)
    return drive.about().get(fields="user(emailAddress)").execute()["user"]["emailAddress"]


def _do_share(creds, item, email, label, access, message):
    """The real work. This only runs after the user has said yes."""
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    gtype, filetype = GOOGLE_TYPES[item["kind"]]
    title = os.path.splitext(item["name"])[0]
    drive = build("drive", "v3", credentials=creds, cache_discovery=False)

    # 1. upload and convert to a Google Sheet / Slides file
    created = drive.files().create(
        body={"name": title, "mimeType": gtype},
        media_body=MediaFileUpload(item["path"], mimetype=filetype),
        fields="id,webViewLink",
    ).execute()
    file_id, link = created["id"], created["webViewLink"]

    # 2. set the sharing (the owner already has full access, so sharing with yourself needs no permission)
    owner = drive.about().get(fields="user(emailAddress)").execute()["user"]["emailAddress"]
    to_owner = (access == "recipient_edit" and email.strip().lower() == owner.strip().lower())

    if to_owner:
        want = ("user", "owner")
    elif access == "recipient_edit":
        drive.permissions().create(
            fileId=file_id, sendNotificationEmail=False, fields="id",
            body={"type": "user", "role": "writer", "emailAddress": email},
        ).execute()
        want = ("user", "writer")
    else:
        role = "writer" if access == "anyone_edit" else "reader"
        drive.permissions().create(
            fileId=file_id, fields="id", body={"type": "anyone", "role": role},
        ).execute()
        want = ("anyone", role)

    # 3. read the permissions back to verify them
    perms = drive.permissions().list(
        fileId=file_id, fields="permissions(type,role,emailAddress)"
    ).execute().get("permissions", [])
    ok = any(p.get("type") == want[0] and p.get("role") == want[1] for p in perms)
    if to_owner and not ok:
        # the owner entry can be reported differently; accept it only if it is the owner's address
        ok = any((p.get("emailAddress") or "").lower() == owner.lower() for p in perms)
    if not ok:
        return (f"I uploaded {title} to Drive but could not confirm the sharing settings, "
                "so I did not send any email.")

    # 4. send the link by email
    msg = EmailMessage()
    msg["To"] = email
    msg["Subject"] = f"{title} - shared with you"
    note = (message.strip() + "\n\n") if message and message.strip() else ""
    msg.set_content(f"{note}Here is the link: {link}\n\n{ACCESS_LINE[access]}\n\nSent by my JARVIS assistant.")
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    try:
        gmail = build("gmail", "v1", credentials=creds, cache_discovery=False)
        sent = gmail.users().messages().send(userId="me", body={"raw": raw}).execute()
    except Exception as e:
        return f"I uploaded and shared {title}, but sending the email failed: {str(e)[:150]}"
    if not sent.get("id"):
        return f"I shared {title}, but I could not confirm that Gmail accepted the email."
    return (f"Done. I shared {title} {ACCESS_TEXT[access]}, and Gmail accepted the email "
            f"to {label} at {email}. I cannot see whether it was delivered or opened.")


def share_file_by_email(recipient="", file="last", access="recipient_edit", message=""):
    """Prepare the action and ask for confirmation. Nothing is shared or sent yet."""
    try:
        creds = google_auth.get_credentials(interactive=False)
    except Exception as e:
        return f"I cannot do that yet: {e}"

    item = _pick_file(file)
    if item is None:
        return "I could not find a file I created to share. Create it first."
    if item["kind"] not in GOOGLE_TYPES:
        return "I can only share Excel and PowerPoint files."

    name = str(recipient or "").strip()
    if not name:
        return "No recipient was named."
    if name.lower() in ("me", "myself", "my email", "my own email"):
        try:
            email, label = _my_email(creds), "you"
        except Exception as e:
            return f"I could not look up your own address: {str(e)[:150]}"
    else:

        spoken = addresses.parse(name)
        if spoken:
            email, label = spoken, spoken
        else:
            found = contacts.find(name)
            if not found:
                return (f"I do not have a saved contact called '{name}' and I did not hear an email address. "
                        "Ask the user to say the address, like abc at gmail dot com.")
            if len(found) > 1:
                return ("More than one saved contact matches '" + name + "': "
                        + ", ".join(k for k, _ in found) + ". Ask the user which one.")
            label, email = found[0][0].title(), found[0][1]

    if access not in ACCESS_TEXT:
        access = "recipient_edit"
    title = os.path.splitext(item["name"])[0]
    description = f"share '{title}' {ACCESS_TEXT[access]}, and email the link to {label} at {email}"
    confirm.request(description, lambda: _do_share(creds, item, email, label, access, str(message or "")))
    return "Nothing has been shared or sent yet. The system will now ask the user to confirm."


SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "share_file_by_email",
            "description": (
                "Upload a file JARVIS created to Google Drive, set its sharing, and email the link "
                "to a saved contact. This only PREPARES the action; the user must then say yes. "
                "Use access 'anyone_edit' only if the user asked for anyone with the link to be able "
                "to edit; 'anyone_view' for view-only for anyone with the link; otherwise "
                "'recipient_edit'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "recipient": {"type": "string", "description": "Name of a saved contact, or 'me'"},
                    "file": {"type": "string", "description": "'last' or part of the file name"},
                    "access": {"type": "string", "enum": list(ACCESS_TEXT)},
                    "message": {"type": "string", "description": "Optional short note for the email"},
                },
                "required": ["recipient"],
            },
        },
    }
]

FUNCS = {"share_file_by_email": share_file_by_email}


if __name__ == "__main__":
    print(office_tools.create_excel("Share test", ["Name", "Score"], [["A", "1"], ["B", "2"]]))
    print(share_file_by_email("me", "last", "anyone_edit"))
    print(confirm.prompt())
    if input("Type yes to run it: ").strip().lower() == "yes":
        print(confirm.resolve("yes")[1])