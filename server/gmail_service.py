"""
gmail_service.py
-----------------
Thin wrapper around the Gmail API. Handles OAuth token loading/refresh
and exposes simple Python functions that the MCP server's tools call into.

Why a separate file?
The MCP server (server.py) should only know about "MCP tools".
This file should only know about "Gmail". Keeping them apart means you
could swap Gmail for Outlook/IMAP later by rewriting only this file.
"""

import base64
import os
from email.mime.text import MIMEText
from typing import Any

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

# Gmail API scopes we need.
# gmail.readonly  -> list/read/search messages
# gmail.send      -> send mail
# gmail.compose   -> create drafts
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.compose",
]

# Paths are resolved relative to this file so it works regardless of
# the working directory the server is launched from.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CREDENTIALS_PATH = os.path.join(BASE_DIR, "credentials.json")
TOKEN_PATH = os.path.join(BASE_DIR, "token.json")


def get_gmail_service():
    """
    Returns an authenticated Gmail API client ("service" object).

    Flow:
    1. If token.json exists (we've authed before), load it.
    2. If the token is expired but has a refresh_token, refresh silently.
    3. If there's no valid token at all, run the interactive OAuth
       browser flow once (only needed the FIRST time, locally).
    4. Save/refresh token.json so future runs don't need the browser.

    In production (Render), step 3 should never trigger because you
    generate token.json locally once and deploy it as a secret file /
    environment variable (see README "Deploying" section).
    """
    creds: Credentials | None = None

    if os.path.exists(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CREDENTIALS_PATH):
                raise FileNotFoundError(
                    f"Missing {CREDENTIALS_PATH}. Download OAuth client "
                    "credentials from Google Cloud Console (Desktop app type) "
                    "and save as server/credentials.json. See README step 2."
                )
            flow = InstalledAppFlow.from_client_secrets_file(
                CREDENTIALS_PATH, SCOPES
            )
            # run_local_server pops a browser window for the Google consent
            # screen. This only happens once, locally, ever.
            creds = flow.run_local_server(port=0)

        with open(TOKEN_PATH, "w") as token_file:
            token_file.write(creds.to_json())

    return build("gmail", "v1", credentials=creds)


def _get_header(headers: list[dict], name: str) -> str:
    for h in headers:
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


def list_messages(max_results: int = 10, query: str = "") -> list[dict[str, Any]]:
    """
    List recent messages, optionally filtered by a Gmail search query
    (e.g. 'is:unread', 'from:boss@company.com', 'subject:invoice').
    Returns lightweight summaries (id, subject, sender, snippet, date).
    """
    service = get_gmail_service()
    response = (
        service.users()
        .messages()
        .list(userId="me", maxResults=max_results, q=query)
        .execute()
    )
    message_refs = response.get("messages", [])

    summaries = []
    for ref in message_refs:
        msg = (
            service.users()
            .messages()
            .get(
                userId="me",
                id=ref["id"],
                format="metadata",
                metadataHeaders=["From", "Subject", "Date"],
            )
            .execute()
        )
        headers = msg.get("payload", {}).get("headers", [])
        summaries.append(
            {
                "id": msg["id"],
                "thread_id": msg.get("threadId"),
                "from": _get_header(headers, "From"),
                "subject": _get_header(headers, "Subject"),
                "date": _get_header(headers, "Date"),
                "snippet": msg.get("snippet", ""),
                "labels": msg.get("labelIds", []),
            }
        )
    return summaries


def _extract_body(payload: dict) -> str:
    """Recursively walk the MIME payload tree to find a text/plain part."""
    if payload.get("mimeType") == "text/plain" and "data" in payload.get("body", {}):
        data = payload["body"]["data"]
        return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")

    for part in payload.get("parts", []):
        result = _extract_body(part)
        if result:
            return result
    return ""


def read_message(message_id: str) -> dict[str, Any]:
    """Fetch the full content (headers + plain-text body) of one email."""
    service = get_gmail_service()
    msg = (
        service.users()
        .messages()
        .get(userId="me", id=message_id, format="full")
        .execute()
    )
    headers = msg.get("payload", {}).get("headers", [])
    body = _extract_body(msg.get("payload", {}))

    return {
        "id": msg["id"],
        "thread_id": msg.get("threadId"),
        "from": _get_header(headers, "From"),
        "to": _get_header(headers, "To"),
        "subject": _get_header(headers, "Subject"),
        "date": _get_header(headers, "Date"),
        "body": body,
        "snippet": msg.get("snippet", ""),
    }


def _build_mime_message(to: str, subject: str, body: str, thread_id: str | None = None):
    message = MIMEText(body)
    message["to"] = to
    message["subject"] = subject
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
    payload = {"raw": raw}
    if thread_id:
        payload["threadId"] = thread_id
    return payload


def send_message(to: str, subject: str, body: str, thread_id: str | None = None) -> dict[str, Any]:
    """Send an email immediately. Use thread_id to reply within a thread."""
    service = get_gmail_service()
    payload = _build_mime_message(to, subject, body, thread_id)
    sent = service.users().messages().send(userId="me", body=payload).execute()
    return {"id": sent["id"], "thread_id": sent.get("threadId"), "status": "sent"}


def create_draft(to: str, subject: str, body: str, thread_id: str | None = None) -> dict[str, Any]:
    """Create a draft instead of sending — safer default for an autonomous agent."""
    service = get_gmail_service()
    payload = _build_mime_message(to, subject, body, thread_id)
    draft = (
        service.users()
        .drafts()
        .create(userId="me", body={"message": payload})
        .execute()
    )
    return {"draft_id": draft["id"], "status": "draft_created"}
