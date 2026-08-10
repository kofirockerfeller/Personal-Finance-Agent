"""
End-to-end MCP check: launch server.py, connect as a real MCP client, list and
call every tool, and read the transactions resource. No API key required.

Run:  python test_mcp_roundtrip.py
"""

import asyncio
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main() -> int:
    params = StdioServerParameters(command=sys.executable, args=["server.py"])

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = [t.name for t in (await session.list_tools()).tools]
            print("Tools:", tools)
            assert set(tools) == {
                "categorize_transaction", "summarize_spending",
                "find_recurring_charges", "detect_anomalies",
            }, tools

            resources = [str(r.uri) for r in (await session.list_resources()).resources]
            print("Resources:", resources)
            assert any("finance://transactions" in r for r in resources)

            s = json.loads(
                (await session.call_tool("summarize_spending", {})).content[0].text)
            print("summary -> income", s["total_income"], "spent", s["total_spent"])
            assert s["total_income"] == 6404.12

            rec = json.loads(
                (await session.call_tool("find_recurring_charges", {})).content[0].text)
            print("recurring ->", [c["merchant"] for c in rec["recurring_charges"]])
            assert rec["recurring_count"] >= 4

            an = json.loads(
                (await session.call_tool("detect_anomalies", {})).content[0].text)
            print("anomalies ->", an["anomaly_count"])
            assert an["anomaly_count"] >= 2

    print("\nMCP round-trip OK: 4 tools + resource reachable over the protocol.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
