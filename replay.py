"""Read-only replay for synthetic, single-order SuperPy teaching cases."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from time import sleep

ROOT = Path(__file__).resolve().parent
CATALOG = ROOT / "catalog.json"


def catalog(market=None, tag=None):
    rows = json.loads(CATALOG.read_text(encoding="utf-8"))["cases"]
    return [row for row in rows if (not market or row["market"] == market.upper())
            and (not tag or tag in row["tags"])]


def load(case_id):
    row = next((r for r in catalog() if r["id"] == case_id), None)
    if not row or not re.fullmatch(r"(tw|us|fut)-[a-z]+(?:-[a-z]+)*", case_id):
        raise ValueError(f"Unknown case: {case_id}")
    market = case_id.partition("-")[0]
    path = ROOT / "data" / market / (case_id + ".json")
    if row["market"] != market.upper() or row["path"] != path.relative_to(ROOT).as_posix():
        raise ValueError("Case path or market mismatch")
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != row["sha256"]:
        raise ValueError(f"Checksum mismatch: {case_id}")
    doc = json.loads(raw)
    if (doc["id"] != case_id or doc["market"] != row["market"]
            or doc["schema"] != 1 or doc["source"] != "synthetic"):
        raise ValueError("Unsupported case")
    return doc


def replay(doc, speed=0):
    """Yield one event per next(). Zero speed skips waiting. A new iterator restarts."""
    if not math.isfinite(speed) or speed < 0:
        raise ValueError("Speed must be finite and nonnegative")
    previous = 0
    for event in doc["events"]:
        delay = event["ms"] - previous
        if delay < 0:
            raise ValueError("Out-of-order replay clock")
        if speed and delay:
            sleep(delay / (1000 * speed))
        previous = event["ms"]
        yield event.copy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["list", "play", "check"])
    parser.add_argument("case", nargs="?")
    parser.add_argument("--market", type=str.upper, choices=["TW", "US", "FUT"])
    parser.add_argument("--tag")
    parser.add_argument("--speed", type=float, default=0)
    args = parser.parse_args()
    if args.action == "play" and not args.case:
        parser.error("play requires a case ID")
    rows = [r for r in catalog(args.market, args.tag) if not args.case or r["id"] == args.case]
    if not rows:
        parser.error("No matching cases")
    for row in rows:
        if args.action == "list":
            print(row["id"], row["title"], " ".join(row["tags"]))
        elif args.action == "play":
            doc = load(row["id"])
            print(json.dumps({k: v for k, v in doc.items() if k not in ("events", "expected")}))
            for event in replay(doc, args.speed):
                print(json.dumps(event), flush=True)
            print(json.dumps({"expected": doc["expected"]}))
        else:
            from verify import verify
            verify(load(row["id"]))
    if args.action == "check":
        print(f"PASS: {len(rows)} synthetic cases")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
