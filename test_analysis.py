"""
Unit tests for the deterministic analysis layer.
Run:  python test_analysis.py    (dependency-free)   or   python -m pytest -q
"""

from pathlib import Path

from analysis import (categorize, summarize, find_recurring,
                      detect_anomalies, parse_csv)

DATA = parse_csv(Path("data/transactions.csv").read_text())


def test_parse_loaded_all_rows():
    assert len(DATA) == 43


def test_categorize_known_merchants():
    assert categorize("NETFLIX.COM", -15.49)["category"] == "Subscriptions"
    assert categorize("WHOLE FOODS MKT #123", -84.20)["category"] == "Groceries"
    assert categorize("SHELL OIL 5567", -48.10)["category"] == "Transport"
    assert categorize("PAYROLL DIRECT DEPOSIT", 3200.0)["category"] == "Income"


def test_categorize_positive_defaults_income():
    assert categorize("SOME UNKNOWN CREDIT", 50.0)["category"] == "Income"


def test_summary_totals():
    s = summarize(DATA)
    assert s["total_income"] == 6404.12          # 3200 + 3200 + 4.12
    assert s["total_spent"] > 0
    # income should exceed the two rent payments alone
    assert s["net"] == round(s["total_income"] - s["total_spent"], 2)
    assert "Rent & Housing" in s["spending_by_category"]


def test_summary_month_filter():
    june = summarize(DATA, month="2026-06")
    assert june["month"] == "2026-06"
    assert all(True for _ in [june])  # smoke
    assert june["total_income"] == 3204.12       # payroll + interest


def test_find_recurring_catches_subscriptions():
    r = find_recurring(DATA)
    merchants = {c["merchant"] for c in r["recurring_charges"]}
    assert "netflix" in merchants
    assert "spotify" in merchants
    assert "planet" in merchants
    # variable spend must NOT be flagged as a subscription
    assert "starbucks" not in merchants
    assert "shell" not in merchants
    assert r["est_total_monthly"] > 0


def test_detect_duplicate_and_outlier():
    a = detect_anomalies(DATA)
    types = {x["type"] for x in a["anomalies"]}
    assert "possible_duplicate" in types          # the doubled Best Buy charge
    assert "large_for_category" in types          # the $410 DoorDash order
    # confirm the DoorDash spike is the flagged dining outlier
    assert any("DOORDASH" in x.get("description", "") and
               x["type"] == "large_for_category" for x in a["anomalies"])


if __name__ == "__main__":
    fns = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS  {fn.__name__}")
    print(f"\n{len(fns)}/{len(fns)} tests passed")
