# Personal-Finance MCP Server + Agent

A **Model Context Protocol (MCP)** server that loads a bank-transaction ledger
and exposes finance-analysis tools, plus an **LLM agent** that answers natural-
language questions about your money by calling those tools.

The design keeps two concerns cleanly apart:

- **Deterministic analysis** — pure-Python logic (categorization, spending
  summaries, recurring-charge detection, anomaly detection), exposed as MCP
  tools. No paid APIs, fully unit-tested.
- **Reasoning & explanation** — an LLM agent that decides which tools to call,
  reads the numbers, and writes a plain-language review. It contains *no* finance
  math of its own; every figure comes from the tools.

The transaction data lives **behind the server** — the agent queries it through
tools instead of carrying the whole ledger in its context. That's the realistic
MCP pattern for a data source, and it's why the same agent works on a 40-row
sample or a 40,000-row export without change.

## Architecture

```
   question ─────▶ agent.py (LLM agent, Claude tool-use loop)
                        │  MCP (stdio, JSON-RPC)
                        ▼
                   server.py (MCP server)
                    ├─ tools: categorize / summarize / recurring / anomalies
                    └─ resource: finance://transactions  (the ledger as JSON)
                        │  loads once at startup
                        ▼
                   analysis.py (pure logic)  ◀── unit-tested in isolation
                        │
                        ▼
                   data/transactions.csv
```

## Tools exposed over MCP

| Tool | What it does |
|---|---|
| `categorize_transaction` | Labels one transaction (Groceries, Dining, Subscriptions, Income, …) from its description and amount. |
| `summarize_spending` | Income, total spend, net, spending-by-category, and top merchants; optional `YYYY-MM` month filter. |
| `find_recurring_charges` | Detects subscriptions billed at a near-identical amount across months, with an estimated monthly total. |
| `detect_anomalies` | Flags likely duplicate charges and transactions that are unusually large for their category. |

Plus an MCP **resource**, `finance://transactions`, that serves the raw ledger as JSON.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Run

**1. Deterministic layer (no API key needed):**

```bash
python test_analysis.py          # unit tests for the analysis logic
python test_mcp_roundtrip.py     # launches the server, calls every tool + resource
```

**2. The full agent (needs an Anthropic API key):**

```bash
export ANTHROPIC_API_KEY=sk-ant-...
python agent.py                                    # default monthly review
python agent.py "How much am I spending on subscriptions?"
python agent.py "Did I get charged twice for anything?"
python agent.py "What did I spend on dining in July?"
```

**3. Analyze your own data** — point the server at any CSV with `date,description,amount`
columns (negative amounts = spending):

```bash
export TRANSACTIONS_CSV=/path/to/your_transactions.csv
python agent.py
```

**4. (Optional) Use it from Claude Desktop** by adding the server to your MCP config:

```json
{
  "mcpServers": {
    "personal-finance": {
      "command": "python",
      "args": ["/absolute/path/to/server.py"],
      "env": { "TRANSACTIONS_CSV": "/absolute/path/to/your.csv" }
    }
  }
}
```

## Files

| File | Role |
|---|---|
| `analysis.py` | Pure analysis logic (no MCP/LLM dependency). |
| `server.py` | MCP server: loads the CSV, exposes tools + a resource. |
| `agent.py` | LLM agent: MCP client + Claude tool-use loop. |
| `test_analysis.py` | Unit tests for the analysis functions. |
| `test_mcp_roundtrip.py` | End-to-end MCP client↔server test (no API key). |
| `data/transactions.csv` | Sample ledger (2 months; includes planted recurring charges and anomalies). |

## Notes on the sample data

The bundled ledger deliberately contains a **duplicate charge** (a doubled Best
Buy purchase) and a **category outlier** (a $410 DoorDash order against a normal
dining baseline) so `detect_anomalies` has something real to find, plus five
genuine subscriptions for `find_recurring_charges`.

## Possible extensions

- Add a `set_budget` / `check_budget` tool and have the agent flag overspending.
- Add month-over-month trend detection (spending up/down per category).
- Swap the keyword categorizer for a small trained classifier behind the same
  tool interface — the agent wouldn't change at all.
- Add human-in-the-loop confirmation before any write action (e.g. recategorize).
- Serve over streamable HTTP instead of stdio for a hosted deployment.
