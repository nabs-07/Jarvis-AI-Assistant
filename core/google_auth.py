import os

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DATA = os.path.join(_ROOT, "data")
CREDENTIALS_FILE = os.path.join(_DATA, "credentials.json")
TOKEN_FILE = os.path.join(_DATA, "google_token.json")

SCOPES = [
    "https://www.googleapis.com/auth/drive.file",   # only files JARVIS itself creates
    "https://www.googleapis.com/auth/gmail.send",   # can send mail, cannot read it
]


def _save(creds):
    os.makedirs(_DATA, exist_ok=True)
    with open(TOKEN_FILE, "w", encoding="utf-8") as f:
        f.write(creds.to_json())


def get_credentials(interactive=True):
    """Return valid Google credentials. A browser sign-in is only started if interactive=True."""
    creds = None
    if os.path.exists(TOKEN_FILE):
        try:
            creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
        except Exception:
            creds = None
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            _save(creds)
            return creds
        except Exception:
            creds = None
    if not interactive:
        raise RuntimeError("Google sign-in is needed. Run: python -m core.google_auth")
    if not os.path.exists(CREDENTIALS_FILE):
        raise RuntimeError(f"The Google credentials file is missing: {CREDENTIALS_FILE}")
    flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
    creds = flow.run_local_server(port=0)
    _save(creds)
    return creds


if __name__ == "__main__":
    from googleapiclient.discovery import build

    creds = get_credentials()
    user = build("drive", "v3", credentials=creds).about().get(
        fields="user(displayName,emailAddress)"
    ).execute()["user"]
    print("Signed in as:", user.get("displayName"), user.get("emailAddress"))