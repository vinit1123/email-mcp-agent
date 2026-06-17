"""
write_secrets_from_env.py
---------------------------
Render's free-tier filesystem is ephemeral and you can't upload files
directly through the dashboard — only environment variables/secrets.
But our Gmail auth needs two JSON files: credentials.json and
token.json (see server/gmail_service.py).

The fix: store the *contents* of those files as environment variables
(GOOGLE_CREDENTIALS_JSON, GOOGLE_TOKEN_JSON) in Render's dashboard, and
write them out to disk at container startup, before the server starts.

This script is imported once at the top of client/web.py.
Locally, it's a no-op if the env vars aren't set (you'd just have the
real files sitting in server/ already, from running setup locally).
"""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.join(BASE_DIR, "..", "server")


def materialize_gmail_secrets():
    creds_json = os.environ.get("GOOGLE_CREDENTIALS_JSON")
    token_json = os.environ.get("GOOGLE_TOKEN_JSON")

    if creds_json:
        path = os.path.join(SERVER_DIR, "credentials.json")
        with open(path, "w") as f:
            f.write(creds_json)

    if token_json:
        path = os.path.join(SERVER_DIR, "token.json")
        with open(path, "w") as f:
            f.write(token_json)


if __name__ == "__main__":
    materialize_gmail_secrets()
    print("Gmail secret files materialized (if env vars were set).")
