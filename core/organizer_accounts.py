"""Explicit, session-only access to Google Calendar and Gmail metadata."""
from core import local_time
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

SCOPES = {
    "Calendar": "https://www.googleapis.com/auth/calendar.events.readonly",
    "Gmail": "https://www.googleapis.com/auth/gmail.metadata",
}


def authorize(service, client_file):
    from google_auth_oauthlib.flow import InstalledAppFlow
    config = json.loads(Path(client_file).read_text(encoding="utf-8"))
    client = config.get("installed", {})
    if (client.get("auth_uri") != "https://accounts.google.com/o/oauth2/auth"
            or client.get("token_uri") != "https://oauth2.googleapis.com/token"):
        raise ValueError("Choose an unmodified Google Desktop OAuth client file.")
    flow = InstalledAppFlow.from_client_config(config, scopes=[SCOPES[service]])
    flow.run_local_server(host="127.0.0.1", port=0, timeout_seconds=120,
                          authorization_prompt_message="", access_type="online", prompt="consent")
    return flow.credentials


def read(service, credentials):
    from googleapiclient.discovery import build
    if service == "Calendar":
        api = build("calendar", "v3", credentials=credentials, cache_discovery=False)
        now = datetime.now(timezone.utc)
        events = api.events().list(calendarId="primary", timeMin=now.isoformat(),
                                   timeMax=(now + timedelta(days=7)).isoformat(),
                                   singleEvents=True, orderBy="startTime", maxResults=50,
                                   fields="items(summary,start)").execute()
        lines = []
        for event in events.get("items", []):
            start = event["start"]
            when = start.get("date")
            if not when:
                when = local_time.stamp(datetime.fromisoformat(start["dateTime"].replace("Z", "+00:00")).astimezone(), "%a %d %b")
            lines.append(f"{when}  ·  {event.get('summary', 'Busy')}")
        return lines
    if service != "Gmail":
        raise ValueError("Unknown account service")
    messages = build("gmail", "v1", credentials=credentials, cache_discovery=False).users().messages()
    unread = messages.list(userId="me", labelIds=["INBOX", "UNREAD"], maxResults=10).execute()
    lines = []
    for item in unread.get("messages", []):
        message = messages.get(userId="me", id=item["id"], format="metadata",
                               metadataHeaders=["From", "Subject"], fields="payload(headers)").execute()
        headers = {h["name"].lower(): h["value"] for h in message["payload"]["headers"]}
        lines.append(f"{headers.get('from', 'Unknown')}  ·  {headers.get('subject', '(no subject)')}")
    return lines
