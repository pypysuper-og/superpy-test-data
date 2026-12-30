"""Check version 1 invariants and rebuild the local index without SDK imports."""
from decimal import Decimal
import hashlib
import json
import re
from replay import ROOT, CATALOG, replay

FIELDS = {
    "quote": "last bid ask trade_shares bid_shares ask_shares",
    "inventory": "held available", "submit": "side qty limit",
    "fill": "execution qty price", "terminal": "status filled", "order_query": "status filled",
    **dict.fromkeys("ack cancel_request cancel_rejected timeout disconnect reconnect".split(), ""),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def count(n):
    return type(n) is int and n >= 0


def price(s):
    require(isinstance(s, str) and re.fullmatch(r"[0-9]+\.[0-9]{2}", s) and Decimal(s) > 0, "price")
    return Decimal(s)


def verify(doc):
    if doc["market"] == "FUT":
        from futures_quotes import summarize
        require(set(doc) == set("schema id title source kind market product symbol timezone unit events expected".split()),
                "futures case fields")
        require((doc["schema"], doc["source"], doc["kind"], doc["product"], doc["symbol"],
                 doc["timezone"], doc["unit"]) ==
                (1, "synthetic", "subscription", "domestic_futures", "TXF", "Asia/Taipei", "contract")
                and re.fullmatch(r"fut-txf-[a-z]+(?:-[a-z]+)*", doc["id"]), "futures metadata")
        result = summarize(replay(doc))
        require(json.dumps(doc["expected"], sort_keys=True) == json.dumps(result, sort_keys=True),
                f'{doc["id"]}: observed {result}')
        return result
    require(set(doc) == set("schema id title source kind market product symbol currency settlement timezone unit opening events expected".split()), "case fields")
    tw = doc["market"] == "TW"
    contract = ("TW", "cash_equity", "2330", "TWD", "Asia/Taipei") if tw else (
        "US", "sub_brokerage", "AAPL", "USD", "America/New_York")
    require(tuple(doc[k] for k in ("market", "product", "symbol", "currency", "timezone")) == contract, "contract")
    require(doc["settlement"] in (["TWD"] if tw else ["TWD", "MUT"]), "settlement")
    require(doc["source"] == "synthetic" and doc["schema"] == 1 and doc["unit"] == "share"
            and doc["kind"] in ("fixture", "scenario", "replay")
            and re.fullmatch(doc["market"].lower()+r"-[a-z-]+", doc["id"]), "metadata")
    held = doc["opening"]
    require(count(held) and doc["events"] and doc["events"][0]["ms"] == 0, "opening")
    state, filled, value = "none", 0, Decimal("0.00")
    connected, seen, order = True, {}, None
    available = None
    for e in replay(doc):
        t = e["type"]
        market_order = t == "submit" and tw and e.get("price_type") == "market"
        fields = "side qty price_type" if market_order else FIELDS.get(t, "")
        require(t in FIELDS and set(e) == {"type", "ms", *fields.split()} and count(e["ms"]), "event fields")
        require(connected == (t != "reconnect"), "connection sequence")
        if t == "disconnect":
            connected = False
        elif t == "reconnect":
            connected = True
        elif t == "quote":
            require(price(e["last"]) and price(e["bid"]) <= price(e["ask"])
                    and all(count(e[k]) for k in ("trade_shares", "bid_shares", "ask_shares")), "quote")
        elif t == "inventory":
            available = e["available"]
            require(count(e["held"]) and e["held"] == held and
                    (available is None or (count(available) and available <= held)), "inventory")
        elif t == "submit":
            require(order is None and e["side"] in ("buy", "sell") and count(e["qty"])
                    and e["qty"] and (market_order or price(e["limit"])), "submit")
            require(e["side"] != "sell" or (available is not None and e["qty"] <= available), "available")
            order, state = e, "pending"
        elif t in ("ack", "timeout"):
            require(state == "pending", t)
            state = "working" if t == "ack" else "unknown"
        elif t == "cancel_request":
            require(state in ("working", "partial"), t)
            state = "cancel_pending"
        elif t == "cancel_rejected":
            require(state == "cancel_pending", t)
            state = "partial" if filled else "working"
        elif t == "fill":
            key, qty, px = e["execution"], e["qty"], price(e["price"])
            require(re.fullmatch("E[1-9][0-9]*", key) and count(qty) and qty, "fill")
            if key in seen:
                require(seen[key] == (qty, px), "conflicting execution")
                continue
            require(state in ("working", "partial", "cancel_pending") and filled+qty <= order["qty"], "unexpected fill")
            buy = order["side"] == "buy"
            if "limit" in order:
                require(px <= Decimal(order["limit"]) if buy else px >= Decimal(order["limit"]), "limit")
            seen[key] = (qty, px)
            held += qty if buy else -qty
            filled += qty
            value += px * qty
            if filled == order["qty"]:
                state = "filled"
            elif state != "cancel_pending":
                state = "partial"
        elif t == "terminal":
            require(count(e["filled"]) and e["filled"] == filled and
                    (state, e["status"]) in {("filled","filled"), ("cancel_pending","canceled"), ("pending","rejected")}, t)
            state = e["status"]
        elif t == "order_query":
            if state == "unknown" and e["status"] == "working":
                state = "working"
            require(order and count(e["filled"]) and (e["status"], e["filled"]) == (state, filled), t)
    result = dict(status=state, held=held, filled=filled, value=str(value))
    require(connected and count(doc["expected"]["held"]) and count(doc["expected"]["filled"])
            and doc["expected"] == result, f'{doc["id"]}: observed {result}')
    return result


def build(root=ROOT):
    rows = []
    for path in sorted((root/"data").glob("*/*.json")):
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        doc = json.loads(raw)
        verify(doc)
        require(path.stem == doc["id"] and path.parent.name == doc["market"].lower(), "filename")
        tags = {e["type"] for e in doc["events"]} | {doc["kind"]}
        if doc["market"] == "FUT":
            tags.update(("TXF", "quote"))
            if doc["expected"]["contract_changes"]:
                tags.add("contract_changed")
        else:
            tags.update((doc["settlement"], doc["expected"]["status"]))
        if "-pattern-" in doc["id"]:
            tags.add("pattern")
        for e in doc["events"]:
            if e["type"] == "submit":
                tags.update((e["side"], e.get("price_type", "limit")))
        rows.append(dict(id=doc["id"], title=doc["title"], market=doc["market"],
                         path=path.relative_to(root).as_posix(), tags=sorted(tags),
                         sha256=hashlib.sha256(raw).hexdigest()))
    if rows and all("pattern" in r["tags"] for r in rows):
        return dict(library="superpy-test-data", version="1.1.0", schema=1, source="synthetic",
                    selection="observed_behavior_classes", boundary="normalized",
                    sdk_required=False, login_required=False, network_required=False, cases=rows)
    version = "1.2.0" if any(r["market"] == "FUT" for r in rows) else "1.0.0"
    return dict(library="superpy-test-data", version=version, schema=1, source="synthetic", boundary="normalized",
                sdk_required=False, login_required=False, network_required=False, cases=rows)


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser()
    cli.add_argument("--index", action="store_true", help="Rebuild catalog after editing synthetic fixtures")
    data = build()
    if cli.parse_args().index:
        CATALOG.write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", encoding="utf-8", newline="\n")
    require(data == json.loads(CATALOG.read_text(encoding="utf-8")), "catalog drift")
    print("Verified", len(data["cases"]), "cases")
