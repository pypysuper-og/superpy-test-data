"""Small synthetic report projections for the tested Demo readers, not a full SDK."""
import argparse
from datetime import datetime, timedelta
import json
from replay import load, replay

STATUS = {"working": "Submitted", "partial": "PartFilled", "filled": "Filled",
          "canceled": "Cancelled", "rejected": "Failed"}


def lots(qty):
    if type(qty) is not int or qty <= 0 or qty % 1000:
        raise ValueError("TW common-lot report requires whole lots")
    return qty // 1000


def reports(doc):
    """Yield only requested snapshots. Inventory and order queries are independent."""
    if doc["market"] == "FUT":
        return
    tw = doc["market"] == "TW"
    name = doc["symbol"]
    start = datetime.fromisoformat("2026-06-02T10:00:00" + ("+08:00" if tw else "-04:00"))
    deals = {}
    for event in replay(doc):
        kind, ms = event["type"], event["ms"]
        if kind == "inventory":
            held = event["held"]
            if tw:
                rows = [dict(Symbol=name, NETQTY0=held)] if held else []
                yield ms, {"Account.InventorySum": rows}
            else:
                rows = [dict(symbol=name, Qty=held, market="US", currency=doc["currency"],
                             settle_currency=doc["settlement"])] if held else []
                yield ms, {"SubAccount.StockPositionReport": rows}
        elif kind == "submit":
            order = event
        elif kind == "fill":
            key = event["execution"]
            if key in deals and (deals[key]["price"], deals[key]["qty"]) != (event["price"], event["qty"]):
                raise ValueError("Conflicting execution")
            deals.setdefault(key, event)
        elif kind == "order_query":
            status = STATUS[event["status"]]
            if status == "Cancelled" and deals:
                status = "PartFilled_Cancelled"
            if sum(d["qty"] for d in deals.values()) != event["filled"]:
                raise ValueError("Incomplete query")
            buy = order["side"] == "buy"
            oid = "" if status == "Failed" else "DEMO"
            ticket = dict(symbol=name, order_id=oid, action="Buy" if buy else "Sell",
                          quantity=lots(order["qty"]) if tw else order["qty"], price=order.get("limit", "0"))
            if tw:
                ticket.update(odd_lot="Common", order_cond="CASH")
                common = dict(OrderNo=oid, StockID=name, Side="B" if buy else "S",
                              TradeDate=start.strftime("%Y%m%d"), OrdLot="0", OrdClass="0")
                rows = [dict(common, OrderFunc="I", Qty=ticket["quantity"], Price=ticket["price"])]
                if order.get("price_type") == "market":
                    ticket["price_type"] = "MKT"
                    rows[0]["PriceFlagN"] = "1"
                fills = [dict(common, MarketNoN=k, DealQty=lots(d["qty"]), Price=d["price"])
                         for k, d in deals.items()]
                details = [dict(quantity=lots(d["qty"]), price=d["price"]) for d in deals.values()]
                trade = dict(order=ticket, order_status=dict(status=status, deals=details))
                yield ms, {"Account.OrderReport": rows, "Account.ExecReport": fills, "Order.get_trades": [trade]}
            else:
                ticket.update(org_seqnum="ORG1")
                details = [dict(quantity=d["qty"], price=d["price"],
                                ts=(start + timedelta(milliseconds=d["ms"])).isoformat()) for d in deals.values()]
                trade = dict(order=ticket, order_status=dict(status=status, deals=details))
                yield ms, {"SubOrder.get_trades": {"ORG1": trade}}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("case")
    snapshots = list(reports(load(cli.parse_args().case)))
    if not snapshots:
        cli.error("No inventory or order_query events in this case")
    for ms, payload in snapshots:
        print(json.dumps(dict(ms=ms, reports=payload)))
