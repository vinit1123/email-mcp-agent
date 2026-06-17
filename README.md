# Email MCP Agent

An autonomous email assistant built with the **Model Context Protocol (MCP)**.
Claude reads your instruction, decides which Gmail actions to take (list, read,
search, draft, send), calls them through an MCP server, and reports back —
looping until the task is done.

## Architecture

```
 You (HTTP request or CLI)
        |
        v
 +-------------------+        MCP (JSON-RPC over stdio)      +--------------------+
 |  client/agent.py  | <------------------------------------>|   server/server.py |
 |  (MCP CLIENT)      |                                       |   (MCP SERVER)      |
 |  - talks to Claude |                                       |   - exposes tools:  |
 |  - runs agent loop |                                       |     list_emails     |
 +---------+----------+                                       |     read_email      |
           |                                                   |     search_emails   |
           v                                                   |     send_email      |
   Anthropic API (Claude)                                      |     create_draft    |
   decides which tool(s)                                       +----------+----------+
   to call, with what args                                                |
                                                                            v
                                                                    Gmail API
                                                                 (gmail_service.py)
```

**Why this is "MCP client-server architecture":** `server.py` exposes
capabilities (tools) without knowing anything about Claude or LLMs.
`agent.py` is a generic MCP client that could connect to *any* MCP server.
Claude only sees tool names/descriptions/schemas — it never touches Gmail
directly. This separation is the entire point of MCP: tools and agents
are decoupled and swappable.

## Project structure

```
email-mcp-agent/
├── server/
│   ├── server.py              # MCP server: defines the 5 tools
│   ├── gmail_service.py        # Gmail API logic (OAuth, send, read, etc.)
│   ├── generate_token.py       # One-time script to do the OAuth login
│   ├── requirements.txt
│   ├── credentials.json        # (you create this - see Step 2)
│   └── token.json              # (auto-created by generate_token.py)
├── client/
│   ├── agent.py                # MCP client + Claude agent loop
│   ├── web.py                  # FastAPI wrapper (for deployment/public URL)
│   ├── write_secrets_from_env.py
│   └── requirements.txt
├── render.yaml                 # Render deployment config
├── .env.example
└── .gitignore
```

---

## Step 1 — Install dependencies

```bash
git clone <your-repo-url> email-mcp-agent
cd email-mcp-agent

python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r server/requirements.txt
pip install -r client/requirements.txt
```

## Step 2 — Get Gmail API credentials (one-time, ~5 minutes)

1. Go to [Google Cloud Console](https://console.cloud.google.com/) → create a new project (or use an existing one).
2. Go to **APIs & Services → Library**, search "Gmail API", click **Enable**.
3. Go to **APIs & Services → OAuth consent screen**. Choose **External**, fill in app name/email, add your own Gmail address under **Test users** (this lets you use it without Google's full app review).
4. Go to **APIs & Services → Credentials → Create Credentials → OAuth client ID**. Choose **Application type: Desktop app**. Download the resulting JSON.
5. Save it as `server/credentials.json`.

## Step 3 — Get an Anthropic API key

1. Go to [console.anthropic.com](https://console.anthropic.com/settings/keys), create a key.
2. Copy `.env.example` to `.env` in the project root and paste it in:
   ```bash
   cp .env.example .env
   # then edit .env:
   # ANTHROPIC_API_KEY=sk-ant-...
   ```

## Step 4 — Run the one-time Gmail login

```bash
cd server
python generate_token.py
```

This opens your browser, you log into Gmail and approve the scopes, and
it saves `server/token.json`. You only do this once — future runs reuse
and auto-refresh the token.

## Step 5 — Run it locally (CLI mode)

```bash
cd client
python agent.py
```

```
Email agent ready. Type an instruction (or 'quit').

you> summarize my 5 most recent unread emails
[agent] connected. server exposes 5 tools: ['list_emails', 'read_email', 'search_emails', 'send_email', 'create_email_draft']
[agent] turn 0: calling tool 'list_emails' with {'max_results': 5, 'query': 'is:unread'}

agent> Here are your 5 most recent unread emails: ...
```

Try instructions like:
- `"draft a reply to the most recent email from my manager saying I'll review it today"`
- `"find any emails about invoices from the last week and summarize what's owed"`
- `"send an email to alice@example.com letting her know I'm running 10 minutes late"`

The agent defaults to **drafting** rather than sending unless you explicitly say "send".

## Step 6 — Run it locally (web mode, same thing over HTTP)

```bash
cd client
python web.py
```

```bash
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"instruction": "summarize my unread emails"}'
```

This is the exact same agent — `web.py` just wraps it in FastAPI so it's
reachable over HTTP, which is what makes the next step (public deployment)
possible.

---

## Step 7 — Deploy publicly (Render, free tier)

Render's free tier can't store files persistently between deploys, so we
pass the two Gmail secret files (`credentials.json`, `token.json`) as
environment variables instead, and `write_secrets_from_env.py` writes
them back to disk at container startup.

1. **Push this repo to GitHub** (make sure `.env`, `credentials.json`,
   `token.json` are excluded — `.gitignore` already handles this).

2. **Get the file contents you'll need as env vars:**
   ```bash
   cat server/credentials.json   # copy this whole output
   cat server/token.json         # copy this whole output
   ```

3. Go to [render.com](https://render.com) → **New → Web Service** → connect
   your GitHub repo. Render will detect `render.yaml` automatically and
   pre-fill the build/start commands. If it doesn't, set manually:
   - **Build command:** `pip install -r server/requirements.txt -r client/requirements.txt`
   - **Start command:** `cd client && python -m uvicorn web:app --host 0.0.0.0 --port $PORT`

4. Under **Environment**, add these three secrets:
   - `ANTHROPIC_API_KEY` → your Claude API key
   - `GOOGLE_CREDENTIALS_JSON` → paste the full content of `credentials.json`
   - `GOOGLE_TOKEN_JSON` → paste the full content of `token.json`

5. Click **Deploy**. Render builds and gives you a public URL like
   `https://email-mcp-agent.onrender.com`.

6. Test it:
   ```bash
   curl https://email-mcp-agent.onrender.com/health
   curl -X POST https://email-mcp-agent.onrender.com/ask \
     -H "Content-Type: application/json" \
     -d '{"instruction": "list my 3 most recent emails"}'
   ```

That public URL is what you put in your interview/portfolio — a real,
working agent reachable from anywhere, not just localhost.

### Notes on the free tier
- Render's free web services **spin down after ~15 minutes of inactivity**
  and take ~30-50s to wake on the next request. Mention this if showing
  it live — the first request after idle time will look "slow," that's normal.
- The refresh token in `GOOGLE_TOKEN_JSON` keeps working indefinitely as
  long as the app isn't revoked in your Google Account's connected-apps
  settings, since `gmail_service.py` auto-refreshes it.

---

## How to explain this in an interview

- **MCP fundamentals:** "MCP defines a standard protocol so any LLM client
  can discover and call tools exposed by any server, without bespoke
  integration code per tool. I built a server that exposes Gmail
  operations as MCP tools, and a client that connects to it."
- **Transport:** "Locally this uses the stdio transport — the client
  spawns the server as a subprocess and they exchange JSON-RPC over
  stdin/stdout. That's the same mechanism Claude Desktop uses for its
  MCP integrations."
- **Agent loop:** "The client sends the user's instruction plus the
  server's tool schemas to Claude. Claude returns either a final answer
  or one or more tool_use blocks. The client executes those via the MCP
  session, sends results back, and repeats — a standard ReAct-style
  agentic loop, capped with a max_turns safety valve."
- **Safety design choice:** "The agent defaults to creating a draft
  rather than sending, unless the user explicitly asks to send — that's
  enforced in the system prompt, a deliberate guardrail for an
  autonomous agent with real-world side effects."
- **Deployment tradeoff:** "Render's free tier has an ephemeral
  filesystem, so I externalized the OAuth credential files into
  environment variables and materialize them at startup, rather than
  committing secrets to the repo."

## Extending this

- Swap Gmail for Outlook/IMAP by rewriting only `gmail_service.py` — `server.py`'s
  tool interface and all of `agent.py`/`web.py` stay identical.
- Add more tools (`mark_as_read`, `delete_email`, `add_label`) by adding
  more `@mcp.tool()` functions in `server.py`.
- Swap stdio for the **streamable HTTP transport** if you want the MCP
  server itself to run as a separate deployed service rather than a
  subprocess of the client.
