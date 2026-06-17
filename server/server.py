"""
server.py — MCP SERVER
-----------------------
This process exposes a set of "tools" (functions) over the Model Context
Protocol (MCP). It knows NOTHING about Claude or any LLM — it is a pure
capability provider. Any MCP-compatible client (Claude Desktop, our own
agent.py, a future different LLM) can connect to this server and call
these tools the exact same way.

This is the core idea of MCP's client-server architecture:
  - Server  = exposes tools/resources (this file)
  - Client  = connects to one or more servers, gives an LLM access to
              their tools, and executes tool calls the LLM asks for
              (see client/agent.py)

Transport: this server runs over "stdio" — the client launches it as a
subprocess and talks to it over stdin/stdout using JSON-RPC messages.
That's the standard local-dev transport for MCP and exactly what Claude
Desktop / Claude Code use under the hood.
"""

import json
from mcp.server.fastmcp import FastMCP

import gmail_service

# Create the MCP server instance. The name shows up when clients
# introspect/list connected servers.
mcp = FastMCP("email-agent-server")


@mcp.tool()
def list_emails(max_results: int = 10, query: str = "") -> str:
    """
    List recent emails from the user's Gmail inbox.

    Args:
        max_results: Maximum number of emails to return (default 10).
        query: Optional Gmail search query, e.g. "is:unread",
               "from:someone@example.com", "subject:invoice after:2026/01/01".
               Leave empty to list the most recent emails regardless of status.

    Returns:
        JSON list of email summaries: id, from, subject, date, snippet, labels.
    """
    results = gmail_service.list_messages(max_results=max_results, query=query)
    return json.dumps(results, indent=2)


@mcp.tool()
def read_email(message_id: str) -> str:
    """
    Read the full content of a single email, including its plain-text body.

    Args:
        message_id: The Gmail message ID (obtained from list_emails or search_emails).

    Returns:
        JSON object with from, to, subject, date, body, snippet.
    """
    result = gmail_service.read_message(message_id)
    return json.dumps(result, indent=2)


@mcp.tool()
def search_emails(query: str, max_results: int = 10) -> str:
    """
    Search emails using Gmail's search syntax. This is the same syntax
    you'd type into the Gmail search bar.

    Args:
        query: Gmail search query, e.g. "from:alice@example.com is:unread",
               "subject:meeting newer_than:7d", "has:attachment".
        max_results: Maximum number of results to return.

    Returns:
        JSON list of matching email summaries.
    """
    results = gmail_service.list_messages(max_results=max_results, query=query)
    return json.dumps(results, indent=2)


@mcp.tool()
def send_email(to: str, subject: str, body: str, thread_id: str = "") -> str:
    """
    Send an email immediately on the user's behalf. Use this only when
    the user has clearly approved sending (not just drafting).

    Args:
        to: Recipient email address.
        subject: Email subject line.
        body: Plain-text email body.
        thread_id: Optional. If replying within an existing thread, pass
                   its thread_id so the reply threads correctly in Gmail.

    Returns:
        JSON object confirming the send with the new message id.
    """
    result = gmail_service.send_message(
        to=to, subject=subject, body=body, thread_id=thread_id or None
    )
    return json.dumps(result, indent=2)


@mcp.tool()
def create_email_draft(to: str, subject: str, body: str, thread_id: str = "") -> str:
    """
    Create a draft email WITHOUT sending it. This is the safer default
    action for an autonomous agent — prefer this over send_email unless
    the user explicitly says to send.

    Args:
        to: Recipient email address.
        subject: Email subject line.
        body: Plain-text email body.
        thread_id: Optional thread_id to draft a reply within a thread.

    Returns:
        JSON object confirming the draft was created, with its draft_id.
    """
    result = gmail_service.create_draft(
        to=to, subject=subject, body=body, thread_id=thread_id or None
    )
    return json.dumps(result, indent=2)


if __name__ == "__main__":
    # stdio transport: reads JSON-RPC requests from stdin, writes
    # responses to stdout. This is what makes "client launches server
    # as a subprocess" work.
    mcp.run(transport="stdio")
