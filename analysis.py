"""
Pure personal-finance analysis logic.

No MCP / LLM dependency: plain functions over lists of transaction dicts, so the
whole thing is unit-testable in isolation. server.py is a thin MCP wrapper that
loads a CSV once and exposes these functions as tools.

Transaction shape:  {"date": "YYYY-MM-DD", "description": str, "amount": float}
Convention:         amount < 0  -> money out (spending)
                    amount > 0  -> money in  (income / refunds)
"""

from __future__ import annotations

import csv
import io
import re
import statistics
from collections import defaultdict
from datetime import date, datetime

# ---------------------------------------------------------------------------
# Categorization rules: category -> keywords found in the description
# ---------------------------------------------------------------------------

CATEGORY_RULES: dict[str, list[str]] = {
    "Income": ["payroll", "salary", "direct deposit", "deposit", "interest earned",
               "refund", "reimburse"],
    "Rent & Housing": ["rent", "landlord", "mortgage", "property mgmt", "hoa"],
    "Groceries": ["safeway", "whole foods", "trader joe", "kroger", "aldi",
                  "costco", "grocery", "supermarket", "wegmans", "publix"],
    "Dining": ["restaurant", "cafe", "coffee", "starbucks", "mcdonald",
               "chipotle", "doordash", "ubereats", "uber eats", "grubhub",
               "pizza", "grill", "taqueria", "bar &", "diner"],
    "Transport": ["uber", "lyft", "shell", "chevron", "exxon", "bp ", "gas ",
                  "gasoline", "transit", "bart", "parking", "toll", "76 "],
    "Subscriptions": ["netflix", "spotify", "hulu", "disney", "youtube premium",
                      "hbo", "patreon", "prime video", "icloud", "adobe",
                      "notion", "github"],
    "Utilities": ["pg&e", "electric", "water dept", "comcast", "xfinity",
                  "at&t", "verizon", "t-mobile", "internet", "utility"],
    "Shopping": ["amazon", "target", "best buy", "ebay", "etsy", "apple store",
                 "walmart", "ikea"],
    "Health & Fitness": ["cvs", "walgreens", "pharmacy", "clinic", "dental",
                         "gym", "fitness", "planet fit", "equinox"],
    "Fees": ["overdraft", "service fee", "atm fee", "interest charged",
             "late fee", "foreign transaction"],
    "Transfers": ["transfer", "zelle", "venmo", "paypal", "withdrawal", "atm "],
}

DEFAULT_CATEGORY = "Uncategorized"


def _norm(desc: str) -> str:
    """Lowercase, letters/spaces only, collapsed -- for keyword matching."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]", " ", (desc or "").lower())).strip()


def merchant_key(desc: str) -> str:
    """Coarse, stable merchant identity: first normalized word of length >= 3.

    Bank descriptors trail random refs ('SPOTIFY P0ABC123', 'AMAZON.COM*AB12'),
    so the leading brand token groups far more reliably than any fuller string.
    'STARBUCKS #4471 SEATTLE' -> 'starbucks', 'PG&E ELECTRIC' -> 'electric'.
    """
    for w in _norm(desc).split():
        if len(w) >= 3:
            return w
    return ""


# ---------------------------------------------------------------------------
# CSV parsing
# ---------------------------------------------------------------------------

def parse_csv(text: str) -> list[dict]:
    """Parse CSV text with columns date, description, amount into transactions."""
    rows: list[dict] = []
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        try:
            rows.append({
                "date": row["date"].strip(),
                "description": row["description"].strip(),
                "amount": round(float(row["amount"]), 2),
            })
        except (KeyError, ValueError):
            continue  # skip malformed rows rather than crash
    return rows


def _parse_date(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


# ---------------------------------------------------------------------------
# Tool 1: categorize a single transaction
# ---------------------------------------------------------------------------

def categorize(description: str, amount: float) -> dict:
    """Assign a spending category from keyword rules."""
    text = " " + _norm(description) + " "
    # Income is sign-driven as well as keyword-driven.
    if amount > 0:
        for kw in CATEGORY_RULES["Income"]:
            if kw in text:
                return {"category": "Income", "matched_rule": kw, "confidence": 0.95}
    for category, keywords in CATEGORY_RULES.items():
        for kw in keywords:
            if kw.strip() and kw in text:
                return {"category": category, "matched_rule": kw.strip(),
                        "confidence": 0.9}
    if amount > 0:
        return {"category": "Income", "matched_rule": "positive amount",
                "confidence": 0.5}
    return {"category": DEFAULT_CATEGORY, "matched_rule": None, "confidence": 0.3}


def _category_of(t: dict) -> str:
    return categorize(t["description"], t["amount"])["category"]


# ---------------------------------------------------------------------------
# Tool 2: summarize spending (optionally for one month)
# ---------------------------------------------------------------------------

def summarize(transactions: list[dict], month: str | None = None) -> dict:
    """Totals by category, income vs. spend, and top merchants.

    month: optional 'YYYY-MM' filter.
    """
    txns = [t for t in transactions if not month or t["date"].startswith(month)]

    by_category: dict[str, float] = defaultdict(float)
    by_merchant: dict[str, float] = defaultdict(float)
    total_spent = 0.0
    total_income = 0.0

    for t in txns:
        cat = _category_of(t)
        amt = t["amount"]
        if amt < 0:
            by_category[cat] += -amt
            by_merchant[merchant_key(t["description"]) or "?"] += -amt
            total_spent += -amt
        else:
            total_income += amt

    top_merchants = sorted(by_merchant.items(), key=lambda kv: kv[1], reverse=True)[:5]

    return {
        "month": month or "all",
        "transaction_count": len(txns),
        "total_income": round(total_income, 2),
        "total_spent": round(total_spent, 2),
        "net": round(total_income - total_spent, 2),
        "spending_by_category": {k: round(v, 2) for k, v in
                                 sorted(by_category.items(),
                                        key=lambda kv: kv[1], reverse=True)},
        "top_merchants": [{"merchant": m, "spent": round(v, 2)}
                          for m, v in top_merchants],
    }


# ---------------------------------------------------------------------------
# Tool 3: find recurring / subscription charges
# ---------------------------------------------------------------------------

def find_recurring(transactions: list[dict]) -> dict:
    """Detect merchants billed repeatedly at a roughly monthly cadence."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for t in transactions:
        if t["amount"] < 0:
            groups[merchant_key(t["description"])].append(t)

    recurring = []
    for merchant, items in groups.items():
        if len(items) < 2 or not merchant:
            continue
        amounts = [-t["amount"] for t in items]
        med = statistics.median(amounts)
        # Subscriptions bill a near-identical amount each cycle. A tight 1.5%
        # band isolates fixed-price charges (Netflix, gym, rent) and excludes
        # variable spend like gas, groceries, or coffee that merely recurs.
        if med == 0 or any(abs(a - med) > 0.015 * med for a in amounts):
            continue
        months = {t["date"][:7] for t in items}
        if len(months) < 2:  # needs to span at least two distinct months
            continue
        recurring.append({
            "merchant": merchant,
            "occurrences": len(items),
            "typical_amount": round(med, 2),
            "months_seen": sorted(months),
            "est_monthly_cost": round(med, 2),
        })

    recurring.sort(key=lambda r: r["est_monthly_cost"], reverse=True)
    return {
        "recurring_count": len(recurring),
        "est_total_monthly": round(sum(r["est_monthly_cost"] for r in recurring), 2),
        "recurring_charges": recurring,
    }


# ---------------------------------------------------------------------------
# Tool 4: anomaly detection (duplicates + per-category outliers)
# ---------------------------------------------------------------------------

def detect_anomalies(transactions: list[dict]) -> dict:
    """Flag likely duplicate charges and unusually large per-category spends."""
    anomalies = []

    # --- duplicates: same merchant + same amount within 3 days ---
    expenses = [t for t in transactions if t["amount"] < 0]
    for i, a in enumerate(expenses):
        for b in expenses[i + 1:]:
            same_merchant = merchant_key(a["description"]) == merchant_key(b["description"])
            same_amount = abs(a["amount"] - b["amount"]) < 0.01
            if same_merchant and same_amount:
                gap = abs((_parse_date(a["date"]) - _parse_date(b["date"])).days)
                if gap <= 3:
                    anomalies.append({
                        "type": "possible_duplicate",
                        "description": a["description"],
                        "amount": a["amount"],
                        "dates": sorted([a["date"], b["date"]]),
                        "reason": f"Same merchant and amount {gap} day(s) apart",
                    })

    # --- per-category outliers: >= 3x the category median spend ---
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for t in expenses:
        by_cat[_category_of(t)].append(t)

    for cat, items in by_cat.items():
        if len(items) < 3:
            continue
        med = statistics.median(-t["amount"] for t in items)
        for t in items:
            amt = -t["amount"]
            if med > 0 and amt >= 3 * med and amt >= 50:
                anomalies.append({
                    "type": "large_for_category",
                    "category": cat,
                    "description": t["description"],
                    "amount": t["amount"],
                    "date": t["date"],
                    "reason": f"{amt:.2f} is {amt/med:.1f}x the {cat} median "
                              f"of {med:.2f}",
                })

    return {"anomaly_count": len(anomalies), "anomalies": anomalies}
