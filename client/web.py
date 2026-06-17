"""
web.py — HTTP WRAPPER FOR DEPLOYMENT
--------------------------------------
Render (and most free PaaS providers) expect a long-running HTTP server
bound to $PORT. The MCP client itself isn't a web server, so this file
wraps EmailAgent in a minimal FastAPI app:

  POST /ask  { "instruction": "summarize my unread emails" }
      -> runs the full MCP agent loop, returns Claude's final answer

  GET  /health
      -> trivial liveness check so Render knows the service is up

This is the ONLY new piece needed to go from "works on my laptop" to
"public URL I can put in an interview". Nothing about agent.py or
server.py changes for deployment.

One important detail: the MCP server subprocess is spawned per-request
in this simple version's startup (kept alive for the app's lifetime) —
see the lifespan handler below. For a production system serving many
users you'd pool sessions per-user; for an interview demo, one shared
session is fine and far simpler to reason about.
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from dotenv import load_dotenv

from agent import EmailAgent
from write_secrets_from_env import materialize_gmail_secrets

load_dotenv()
materialize_gmail_secrets()  # no-op locally if env vars aren't set

agent_holder: dict[str, EmailAgent] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: connect the MCP client to the MCP server once.
    server_path = os.path.join(os.path.dirname(__file__), "..", "server", "server.py")
    agent = EmailAgent(server_script_path=os.path.abspath(server_path))
    await agent.connect()
    agent_holder["agent"] = agent
    yield
    # Shutdown: cleanly close the subprocess + session.
    await agent.close()


app = FastAPI(title="Email MCP Agent", lifespan=lifespan)


class AskRequest(BaseModel):
    instruction: str


class AskResponse(BaseModel):
    answer: str


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
async def ask(req: AskRequest):
    agent = agent_holder.get("agent")
    if agent is None:
        raise HTTPException(status_code=503, detail="Agent not ready")
    try:
        answer = await agent.run(req.instruction)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    return AskResponse(answer=answer)


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("web:app", host="0.0.0.0", port=port)
