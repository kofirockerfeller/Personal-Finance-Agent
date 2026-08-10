"""
Personal-finance analysis agent.

Connects to the personal-finance MCP server and runs an agentic tool-use loop:
Claude decides which analysis tools to call to answer a question about the user's
transactions, then writes a plain-language review. The agent holds no finance
logic of its own -- every number comes from the MCP tools.

Usage:
    export ANTHROPIC_API_KEY=sk-ant-...
    python agent.py                                  # default monthly review
    python agent.py "How much am I spending on subscriptions?"
    python agent.py "Did I get charged twice for anything last month?"

Optional:
    export TRIAGE_MODEL=claude-sonnet-5              # any tool-use-capable model
    export TRANSACTIONS_CSV=/path/to/your.csv        # analyze your own data
"""

import asyncio
import json
import os
import sys

from anthropic import Anthropic
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

MODEL = os.environ.get("TRIAGE_MODEL", "claude-sonnet-5")
MAX_TURNS = 8

SYSTEM_PROMPT = """You are a personal-finance assistant analyzing a user's bank
transactions. You have tools to summarize spending, find recurring charges, detect
anomalies, and categorize individual transactions. All dollar figures MUST come
from the tools -- never estimate or invent numbers.

Investigate the user's question by calling the relevant tools, then answer in
clear plain language: lead with the direct answer, support it with the key
figures the tools returned, and end with one or two concrete, practical
suggestions. Be concise and specific."""

DEFAULT_QUESTION = ("Give me a monthly financial review: where my money went, "
                    "what subscriptions I'm paying for, and anything unusual I "
                    "should look at.")


def mcp_tools_to_anthropic(mcp_tools) -> list[dict]:
    """Translate MCP tool definitions into the Anthropic tool schema."""
    return [
        {"name": t.name, "description": t.description or "",
         "input_schema": t.input_schema}
        for t in mcp_tools
    ]


async def analyze(question: str) -> str:
    client = Anthropic()  # reads ANTHROPIC_API_KEY from the environment
    params = StdioServerParameters(command=sys.executable, args=["server.py"])

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = mcp_tools_to_anthropic((await session.list_tools()).tools)

            messages = [{"role": "user", "content": question}]

            for _ in range(MAX_TURNS):
                resp = client.messages.create(
                    model=MODEL,
                    max_tokens=1200,
                    system=SYSTEM_PROMPT,
                    tools=tools,
                    messages=messages,
                )
                messages.append({"role": "assistant", "content": resp.content})

                tool_calls = [b for b in resp.content if b.type == "tool_use"]
                if not tool_calls:
                    return "".join(
                        b.text for b in resp.content if b.type == "text").strip()

                results = []
                for call in tool_calls:
                    print(f"  [tool] {call.name}({json.dumps(call.input)})",
                          file=sys.stderr)
                    out = await session.call_tool(call.name, call.input)
                    payload = out.content[0].text if out.content else "{}"
                    results.append({"type": "tool_result",
                                    "tool_use_id": call.id, "content": payload})
                messages.append({"role": "user", "content": results})

    return "Reached the reasoning-turn limit without a final answer."


def main() -> None:
    question = " ".join(sys.argv[1:]).strip() or DEFAULT_QUESTION
    print(f"Q: {question}\n")
    print(asyncio.run(analyze(question)))


if __name__ == "__main__":
    main()
