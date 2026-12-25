import json
import unittest
from unittest.mock import patch

import replay
from replay import load
from reports import reports, lots
from verify import build, verify


class LibraryTests(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual(build(), json.loads(replay.CATALOG.read_text(encoding="utf-8")))
        for market in ("tw", "us"):
            rows = replay.catalog(market)
            self.assertEqual(len(rows), {"tw":29, "us":30}[market])
            for row in rows:
                doc = load(row["id"])
                self.assertEqual(verify(doc), doc["expected"])
                self.assertEqual([ms for ms, _ in reports(doc)],
                                 [e["ms"] for e in doc["events"] if e["type"] in ("inventory", "order_query")])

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
