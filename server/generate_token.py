"""
generate_token.py
-------------------
Run this ONCE, locally, after placing server/credentials.json (downloaded
from Google Cloud Console). It pops a browser window for you to log in
and approve Gmail access, then saves server/token.json.

Usage:
    cd server
    python generate_token.py

After this succeeds, server/token.json exists and every future run
(local or, once you copy its contents into Render's GOOGLE_TOKEN_JSON
env var, deployed) reuses it silently — no browser needed again, since
it auto-refreshes.
"""

from gmail_service import get_gmail_service

if __name__ == "__main__":
    service = get_gmail_service()
    profile = service.users().getProfile(userId="me").execute()
    print(f"Success! Authenticated as: {profile.get('emailAddress')}")
    print("server/token.json has been created.")
    print(
        "\nFor deployment: open server/token.json, copy its full content, "
        "and paste it as the GOOGLE_TOKEN_JSON env var on Render."
    )
