"""Replay one synthetic order. Compare independent fill accounting with the supplied answer."""
import argparse
from decimal import Decimal
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from replay import load, replay


def account(case):
    held = case["opening"]
    side = None
    seen = {}
    for event in replay(case):
        if event["type"] == "submit":
            side = event["side"]
        elif event["type"] == "fill":
            key = event["execution"]
            item = (event["qty"], Decimal(event["price"]))
            if key in seen:
                if seen[key] != item:
                    raise ValueError("Conflicting fill details")
                continue
            if side is None:
                raise ValueError("Missing order")
            seen[key] = item
            held += item[0] if side == "buy" else -item[0]
    return dict(held=held, filled=sum(n for n, _ in seen.values()),
                value=sum((n*p for n,p in seen.values()),Decimal("0.00")))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("case", nargs="?", default="tw-late-fill")
    doc = load(cli.parse_args().case)
    if doc["market"] == "FUT":
        cli.error("Quote-only case. Use python -B futures_quotes.py " + doc["id"])
    actual = account(doc)
    for field, value in actual.items():
        if value != Decimal(doc["expected"][field]):
            raise SystemExit(f"Mismatch: {field}")
    print(f"PASS {doc['id']} | filled={actual['filled']} held={actual['held']} "
          f"value={actual['value']} {doc['currency']}")
