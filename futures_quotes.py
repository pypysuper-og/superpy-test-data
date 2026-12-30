"""Replay a normalized TXF subscription. No SDK, login, network or orders."""
import argparse
import re

from replay import load, replay


def summarize(events):
    """Track one subscription. Match its product while preserving the dated tick symbol."""
    phase = "idle"
    key = contract = last = None
    accepted = ignored = volume = 0
    changes = []
    previous_ms = -1
    for event in events:
        kind, ms = event["type"], event["ms"]
        if type(ms) is not int or ms < 0 or ms < previous_ms:
            raise ValueError("Invalid receive clock")
        previous_ms = ms
        if phase == "idle" and event == {"type": "subscribe", "ms": 0, "symbol": "TXF"}:
            phase = "pending"
        elif phase == "pending" and event == {
                "type": "subscribed", "ms": ms, "label": "qtTickv0.TWFuture.TXF"}:
            key = event["label"]
            phase = "active"
        elif phase == "active" and kind == "tick":
            if set(event) != {"type", "ms", "source_ms", "symbol", "close", "volume", "total_volume"}:
                raise ValueError("Unexpected tick fields")
            symbol = event["symbol"]
            if not (isinstance(symbol, str) and re.fullmatch(r"[A-Z0-9]+", symbol)
                    and type(event["source_ms"]) is int and event["source_ms"] <= ms
                    and isinstance(event["close"], str) and re.fullmatch(r"[1-9][0-9]*", event["close"])
                    and type(event["volume"]) is int and type(event["total_volume"]) is int
                    and 0 < event["volume"] <= event["total_volume"]):
                raise ValueError("Invalid futures tick")
            # This fixture covers the dated TXF callback, not raw or other product feeds.
            if not re.fullmatch(r"TXF[A-L][0-9]", symbol):
                ignored += 1
                continue
            if contract is None:
                contract = symbol
            if symbol != contract:
                if symbol not in changes:
                    changes.append(symbol)
                continue
            accepted += 1
            volume += event["volume"]
            last = event["close"]
        elif phase == "active" and event == {"type": "unsubscribe", "ms": ms, "label": key}:
            phase = "stopped"
        else:
            raise ValueError(f"Invalid subscription event {kind} in {phase}")
    if phase != "stopped" or contract is None:
        raise ValueError("Missing matched tick or unsubscribe")
    return dict(contract=contract, accepted=accepted, ignored=ignored, contract_changes=changes,
                last=last, volume=volume, active=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", nargs="?", default="fut-txf-tick")
    doc = load(parser.parse_args().case)
    if doc["market"] != "FUT":
        parser.error("Select a futures case with replay.py list --market fut")
    actual = summarize(replay(doc))
    if actual != doc["expected"]:
        raise SystemExit(f"Mismatch: {actual}")
    print(f"PASS {doc['id']} | {doc['symbol']} -> {actual['contract']} | "
          f"accepted={actual['accepted']} ignored={actual['ignored']} "
          f"changes={actual['contract_changes']} last={actual['last']} "
          f"volume={actual['volume']} active={actual['active']}")
