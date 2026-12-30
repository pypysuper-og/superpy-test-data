import json
import unittest
from unittest.mock import patch

import replay
from replay import load
from reports import reports, lots
from futures_quotes import summarize
from verify import build, verify


class LibraryTests(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual(build(), json.loads(replay.CATALOG.read_text(encoding="utf-8")))
        for market in ("tw", "us", "fut"):
            rows = replay.catalog(market)
            self.assertEqual(len(rows), {"tw":29, "us":30, "fut":4}[market])
            for row in rows:
                doc = load(row["id"])
                self.assertEqual(verify(doc), doc["expected"])
                self.assertEqual([ms for ms, _ in reports(doc)],
                                 [e["ms"] for e in doc["events"] if e["type"] in ("inventory", "order_query")])

    def test_txf_subscription_and_cancel_key(self):
        self.assertEqual(len(replay.catalog("fut", "subscription")), 4)
        doc = load("fut-txf-tick")
        events = list(replay.replay(doc))
        self.assertEqual(events[0]["symbol"], "TXF")
        self.assertEqual(events[1]["label"], "qtTickv0.TWFuture.TXF")
        self.assertEqual(events[-1]["label"], events[1]["label"])
        ticks = [e for e in events if e["type"] == "tick"]
        self.assertEqual([t["symbol"] for t in ticks], ["TXFA7"] * 3)
        self.assertFalse(any(t["symbol"] == doc["symbol"] for t in ticks))
        self.assertEqual(summarize(events), dict(contract="TXFA7", accepted=3, ignored=0,
                         contract_changes=[], last="21001", volume=4, active=False))
        with self.assertRaises(ValueError):
            summarize(events[:-1])
        events[-1]["label"] = "qtTickv0.TWFuture.TXFA7"
        with self.assertRaises(ValueError):
            summarize(events)

    def test_txf_isolation_and_month_change(self):
        isolated = verify(load("fut-txf-isolation"))
        self.assertEqual((isolated["contract"], isolated["accepted"], isolated["ignored"]),
                         ("TXFL5", 2, 4))
        changed = verify(load("fut-txf-month-change"))
        self.assertEqual((changed["contract"], changed["contract_changes"], changed["volume"],
                          changed["last"]), ("TXFA7", ["TXFB7"], 5, "22011"))

    def test_txf_night_uses_receive_order(self):
        doc = load("fut-txf-night")
        ticks = [e for e in replay.replay(doc) if e["type"] == "tick"]
        self.assertEqual(doc["events"][-1]["ms"], 300000)
        self.assertEqual([sum(e["ms"] // 60000 == i for e in ticks) for i in range(5)],
                         [22, 30, 47, 18, 26])
        self.assertLess(ticks[0]["source_ms"], 0)
        self.assertTrue(any(a["source_ms"] == b["source_ms"] and a["total_volume"] > b["total_volume"]
                            for a, b in zip(ticks, ticks[1:])))
        self.assertEqual(sum(t["volume"] for t in ticks), 224)
        self.assertEqual(verify(doc)["accepted"], 143)
        self.assertEqual(list(reports(doc)), [])

    def test_txf_rejects_bad_fixture_or_answer(self):
        for field, value in [("volume", True), ("close", "0"), ("ms", 1), ("source_ms", 123456)]:
            doc = load("fut-txf-tick")
            doc["events"][2][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(doc)
        doc = load("fut-txf-tick")
        doc["expected"]["accepted"] = 0
        with self.assertRaises(ValueError):
            verify(doc)

    def test_integrity(self):
        with self.assertRaises(ValueError):
            load("../data")
        rows = replay.catalog("us")
        rows[0]["sha256"] = "0" * 64
        with patch.object(replay, "catalog", return_value=rows):
            with self.assertRaisesRegex(ValueError, "Checksum"):
                load(rows[0]["id"])

    def test_step_restart_speed(self):
        case = load("tw-quiet")
        with patch.object(replay, "sleep") as timer:
            seq = replay.replay(case, 10)
            next(seq)["last"] = "0"
            timer.assert_not_called()
            self.assertEqual(next(seq)["ms"], 90000)
            timer.assert_called_once_with(9.0)
            self.assertEqual(next(replay.replay(case))["last"], "100.00")
            for speed in [-1, float("nan"), float("inf")]:
                with self.assertRaises(ValueError):
                    list(replay.replay(case, speed))

    def test_clock(self):
        doc = load("tw-full")
        doc["events"][2]["ms"] = 1
        with self.assertRaisesRegex(ValueError, "clock"):
            verify(doc)

    def test_invalid_event(self):
        for kind, change in [
            ("quote", {"account": "unexpected"}), ("quote", {"ask": "NaN"}),
            ("fill", {"qty": True}), ("fill", {"qty": 4000}), ("fill", {"price": "101.00"}),
            ("terminal", {"filled": 0}), ("inventory", {"available": 1}),
            ("order_query", {"status": "rejected"}),
        ]:
            with self.subTest(kind=kind, change=change):
                case = load("tw-full")
                next(e for e in case["events"] if e["type"] == kind).update(change)
                with self.assertRaises(ValueError):
                    verify(case)

    def test_duplicate_conflict(self):
        doc = load("us-late-fill")
        doc["events"][7]["price"] = "99.98"
        with self.assertRaisesRegex(ValueError, "conflicting"):
            verify(doc)
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            list(reports(doc))

    def test_tw_units(self):
        _, (_, order), (_, inventory) = list(reports(load("tw-late-fill")))
        self.assertEqual([r["DealQty"] for r in order["Account.ExecReport"]], [1, 1])
        self.assertEqual(order["Account.OrderReport"][0]["Qty"], 3)
        self.assertEqual(inventory["Account.InventorySum"][0]["NETQTY0"], 2000)
        with self.assertRaises(ValueError):
            lots(237)

    def test_us_settlement(self):
        for name, method in [("us-full", "MUT"), ("us-twd", "TWD")]:
            _, snapshot = list(reports(load(name)))[-1]
            row, = snapshot["SubAccount.StockPositionReport"]
            self.assertEqual((row["currency"], row["settle_currency"], row["Qty"]), ("USD", method, 3))
            self.assertNotIn("available", row)

    def test_unknown_availability(self):
        doc = load("us-sell")
        doc["events"][0]["available"] = None
        with self.assertRaisesRegex(ValueError, "available"):
            verify(doc)

    def test_unknown_not_rejection_or_retry(self):
        doc = load("us-unknown")
        self.assertEqual(verify(doc)["status"], "unknown")
        doc["events"].append(dict(doc["events"][0], ms=200))
        with self.assertRaisesRegex(ValueError, "submit"):
            verify(doc)
        self.assertEqual(verify(load("us-recover"))["status"], "partial")
        self.assertEqual(verify(load("us-rejected"))["status"], "rejected")

    def test_wrong_answer(self):
        doc = load("tw-late-fill")
        doc["expected"]["held"] = 3000
        with self.assertRaisesRegex(ValueError, "observed"):
            verify(doc)
