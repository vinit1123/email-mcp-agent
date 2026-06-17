"""
agent.py — MCP CLIENT + AGENT LOOP
------------------------------------
This is the "brain" side of the architecture:

  User instruction
        |
        v
  agent.py (MCP CLIENT)  <-- connects to -->  server.py (MCP SERVER)
        |                                            |
        v                                      (Gmail API tools)
  Claude (Anthropic API)
        |
        v
  Claude decides: "call list_emails", or "call send_email", etc.
        |
        v
  agent.py executes that tool call via the MCP client connection,
  feeds the result back to Claude, and repeats until Claude is done
  (this is the "agentic loop").

Key idea: agent.py never talks to Gmail directly. It only knows MCP.
This means you could point this exact file at a totally different
MCP server (Slack, calendar, CRM...) and it would work unchanged.
"""

import asyncio
import json
import os
import sys
from contextlib import AsyncExitStack

from anthropic import Anthropic
from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

load_dotenv()

ANTHROPIC_MODEL = "claude-sonnet-4-6"
SYSTEM_PROMPT = (
    "You are an email assistant agent with access to the user's Gmail "
    "via tools. Be precise and concise. Prefer creating a draft over "
    "sending an email outright unless the user explicitly says to send. "
    "When summarizing emails, be brief and skip filler. Always confirm "
    "what action you took at the end of your response."
)


class EmailAgent:
    """
    Wraps one MCP client session (to server.py) plus an Anthropic client.
    Call .connect() once, then .run(instruction) as many times as you like,
    then .close() when done (or use as an async context manager).
    """

    def __init__(self, server_script_path: str, anthropic_api_key: str | None = None):
        self.server_script_path = server_script_path
        self.anthropic = Anthropic(api_key=anthropic_api_key)
        self.session: ClientSession | None = None
        self._exit_stack = AsyncExitStack()
        self._tools_cache = None

    async def connect(self):
        """
        Launches server.py as a subprocess and opens an MCP session with
        it over stdio. After this call, self.session can list/call tools.
        """
        server_params = StdioServerParameters(
            command=sys.executable,  # same python interpreter running this script
            args=[self.server_script_path],
            env=os.environ.copy(),  # pass through env (e.g. file paths)
        )
        stdio_transport = await self._exit_stack.enter_async_context(
            stdio_client(server_params)
        )
        read_stream, write_stream = stdio_transport
        self.session = await self._exit_stack.enter_async_context(
            ClientSession(read_stream, write_stream)
        )
        await self.session.initialize()

        tools_response = await self.session.list_tools()
        self._tools_cache = tools_response.tools
        print(
            f"[agent] connected. server exposes {len(self._tools_cache)} tools: "
            f"{[t.name for t in self._tools_cache]}",
            file=sys.stderr,
        )

    async def close(self):
        await self._exit_stack.aclose()

    def _mcp_tools_to_claude_format(self) -> list[dict]:
        """
        MCP tool schemas and Anthropic API tool schemas are both
        JSON-schema based and nearly identical in shape, so this is a
        thin reshape rather than a real translation.
        """
        return [
            {
                "name": tool.name,
                "description": tool.description or "",
                "input_schema": tool.inputSchema,
            }
            for tool in self._tools_cache
        ]

    async def run(self, user_instruction: str, max_turns: int = 6) -> str:
        """
        The agentic loop:
          1. Send conversation + available tools to Claude.
          2. If Claude responds with tool_use blocks, execute each one
             via the MCP session (this calls into server.py -> Gmail API).
          3. Feed tool results back to Claude as a new message.
          4. Repeat until Claude responds with plain text (no tool calls)
             or we hit max_turns (safety valve against infinite loops).
        """
        messages = [{"role": "user", "content": user_instruction}]
        claude_tools = self._mcp_tools_to_claude_format()

        for turn in range(max_turns):
            response = self.anthropic.messages.create(
                model=ANTHROPIC_MODEL,
                max_tokens=2000,
                system=SYSTEM_PROMPT,
                tools=claude_tools,
                messages=messages,
            )

            # Collect any tool calls Claude wants to make this turn.
            tool_calls = [b for b in response.content if b.type == "tool_use"]

            if not tool_calls:
                # No tools requested -> Claude is giving its final answer.
                text_blocks = [b.text for b in response.content if b.type == "text"]
                return "\n".join(text_blocks)

            # Claude's turn (including its tool_use blocks) must be added
            # to the conversation before we can reply with tool results.
            messages.append({"role": "assistant", "content": response.content})

            tool_result_blocks = []
            for call in tool_calls:
                print(f"[agent] turn {turn}: calling tool '{call.name}' with {call.input}", file=sys.stderr)
                try:
                    mcp_result = await self.session.call_tool(call.name, call.input)
                    # MCP tool results are a list of content blocks; our
                    # server tools return a single text block (JSON string).
                    result_text = "".join(
                        block.text for block in mcp_result.content if hasattr(block, "text")
                    )
                except Exception as exc:
                    result_text = json.dumps({"error": str(exc)})

                tool_result_blocks.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": call.id,
                        "content": result_text,
                    }
                )

            messages.append({"role": "user", "content": tool_result_blocks})

        return "[agent] Stopped: reached max_turns without a final answer."


async def _cli_main():
    """Simple interactive CLI loop for local testing."""
    server_path = os.path.join(os.path.dirname(__file__), "..", "server", "server.py")
    agent = EmailAgent(server_script_path=os.path.abspath(server_path))
    await agent.connect()

    print("Email agent ready. Type an instruction (or 'quit').")
    try:
        while True:
            instruction = input("\nyou> ").strip()
            if instruction.lower() in ("quit", "exit"):
                break
            if not instruction:
                continue
            answer = await agent.run(instruction)
            print(f"\nagent> {answer}")
    finally:
        await agent.close()


if __name__ == "__main__":
    asyncio.run(_cli_main())
