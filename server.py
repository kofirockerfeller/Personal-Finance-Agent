"""
Personal-Finance MCP server.

Loads a transactions CSV once at startup and exposes analysis tools over the
Model Context Protocol. The DATA lives behind the server -- the agent queries it
through tools rather than carrying the whole dataset in its context, which is the
realistic MCP pattern for a data source.

Run:
    python server.py                          # uses data/transactions.csv
    TRANSACTIONS_CSV=/path/my.csv python server.py

CSV columns: date (YYYY-MM-DD), description, amount  (negative = spending).
"""

import json
import os
from pathlib import Path

from mcp.server.mcpserver import MCPServer

import analysis

CSV_PATH = Path(os.environ.get("TRANSACTIONS_CSV", "data/transactions.csv"))
TRANSACTIONS = analysis.parse_csv(CSV_PATH.read_text(encoding="utf-8"))

server = MCPServer(
    name="personal-finance",
    version="1.0.0",
    instructions=(
        f"Analyzes a loaded set of {len(TRANSACTIONS)} bank transactions. "
        "Amounts are negative for spending, positive for income. Use the tools "
        "to categorize, summarize, find recurring charges, and detect anomalies; "
        "then explain the findings in plain language."
    ),
)


@server.resource(
    "finance://transactions",
    name="All transactions",
    description="The full loaded transaction ledger as JSON.",
    mime_type="application/json",
)
def transactions_resource() -> str:
    """Expose the raw ledger as a readable MCP resource."""
    return json.dumps(TRANSACTIONS, indent=2)


@server.tool(description="Categorize a single transaction (e.g. Groceries, "
                         "Dining, Subscriptions, Income) from its description "
                         "and amount.")
def categorize_transaction(description: str, amount: float) -> dict:
    return analysis.categorize(description, amount)


@server.tool(description="Summarize income, total spend, net, spending by "
                         "category, and top merchants. Optionally filter to one "
                         "month with 'YYYY-MM'.")
def summarize_spending(month: str | None = None) -> dict:
    return analysis.summarize(TRANSACTIONS, month)


@server.tool(description="Find recurring / subscription charges billed at a "
                         "near-identical amount across multiple months, with an "
                         "estimated monthly total.")
def find_recurring_charges() -> dict:
    return analysis.find_recurring(TRANSACTIONS)


@server.tool(description="Detect anomalies: likely duplicate charges and "
                         "transactions that are unusually large for their "
                         "category.")
def detect_anomalies() -> dict:
    return analysis.detect_anomalies(TRANSACTIONS)


if __name__ == "__main__":
    server.run(transport="stdio")
