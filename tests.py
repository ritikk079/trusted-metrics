"""Tests run on the synthetic sample and need no API key.  python tests.py"""
import io
import json
import sqlite3
import unittest
import urllib.error
from types import SimpleNamespace as NS

import abtest
import evaluate
from trusted import analyst, db, gemini, reference
from trusted.engine import Engine, Refused

SAMPLE = db.ROOT / "data" / "sample"
DEC = ("2020-12-01", "2020-12-31")


class FakeClient:
    """Stands in for the API: returns prepared responses in order."""
    def __init__(self, *responses):
        queue = list(responses)
        self.create = lambda **_: queue.pop(0)


def call(name, **args):
    return NS(stop_reason="tool_use",
              content=[NS(type="tool_use", id="t1", name=name, input=args)])


def say(text):
    return NS(stop_reason="end_turn", content=[NS(type="text", text=text)])


def query_args(**changes):
    args = dict(metric="conversion_rate", start_date=DEC[0], end_date=DEC[1],
                device="", country="", channel="", group_by="")
    return {**args, **changes}


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Engine(SAMPLE)
        cls.data = reference.load(SAMPLE)

    def test_checks_find_planted_errors(self):
        found = db.run_checks(self.engine.con)
        self.assertEqual(found["duplicate_sessions"], 40)
        self.assertEqual(found["duplicate_orders"], 6)
        self.assertEqual(found["orders_without_id"], 5)
        self.assertEqual(found["orders_bad_revenue"], 3)
        self.assertEqual(found["orders_without_session"], 0)

    def test_every_metric_matches_second_implementation(self):
        for metric in self.engine.metrics:
            for filters in ({}, {"device": "mobile"}, {"country": "India", "channel": "organic"}):
                with self.subTest(metric=metric, filters=filters):
                    got = self.engine.query(metric, *DEC, filters)["rows"][0]["value"]
                    self.assertAlmostEqual(got, reference.value(self.data, metric, *DEC, filters), 6)

    def test_groups_add_up(self):
        total = self.engine.query("revenue", *DEC)["rows"][0]["value"]
        parts = self.engine.query("revenue", *DEC, group_by="device")["rows"]
        self.assertAlmostEqual(sum(p["value"] for p in parts), total, 6)

    def test_refusals(self):
        bad = [("profit", *DEC), ("revenue", "2021-03-01", "2021-03-31"),
               ("revenue", DEC[1], DEC[0]), ("revenue", "December", DEC[1]),
               ("revenue", *DEC, {"country": "x' OR 1=1 --"}),
               ("revenue", *DEC, {"age": "30"}), ("revenue", *DEC, None, "1; DROP TABLE orders")]
        for args in bad:
            with self.subTest(args=args), self.assertRaises(Refused):
                self.engine.query(*args)

    def test_analyst_returns_engine_numbers(self):
        client = FakeClient(call("query_metric", **query_args()), say("The rate was 99%."))
        a = analyst.ask("conversion in December?", self.engine, client, log=False)
        self.assertEqual(a["status"], "answered")
        self.assertAlmostEqual(a["results"][0]["rows"][0]["value"],
                               reference.value(self.data, "conversion_rate", *DEC))

    def test_analyst_refuses(self):
        for responses in ([call("refuse", reason="no profit data")],
                          [say("I think it was about 5%.")],
                          [call("query_metric", **query_args(start_date="2019-01-01")), say("5%")],
                          [NS(stop_reason="refusal", content=[])]):
            a = analyst.ask("?", self.engine, FakeClient(*responses), log=False)
            self.assertEqual(a["status"], "refused")
            self.assertEqual(a["results"], [])

    def test_last_full_month(self):
        self.assertEqual(analyst.last_full_month("2021-01-31"), ("2021-01-01", "2021-01-31"))
        self.assertEqual(analyst.last_full_month("2021-01-30"), ("2020-12-01", "2020-12-31"))
        self.assertIn("2021-01-01 to 2021-01-31", analyst.system_prompt(self.engine))

    def test_gemini_round_trip(self):
        sent = []
        call_part = {"functionCall": {"id": "a1", "name": "query_metric", "args": query_args()},
                     "thoughtSignature": "sig"}
        replies = [{"candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [p]}}]}
                   for p in (call_part, {"text": "Done."})]

        def opener(request, timeout):
            sent.append(json.loads(request.data))
            return io.BytesIO(json.dumps(replies.pop(0)).encode())

        a = analyst.ask("?", self.engine, gemini.Client(key="test", opener=opener), log=False)
        self.assertEqual((a["status"], a["text"]), ("answered", "Done."))
        self.assertEqual(sent[1]["contents"][1]["parts"][0], call_part)  # returned unchanged
        reply = sent[1]["contents"][2]["parts"][0]["functionResponse"]
        self.assertEqual((reply["id"], reply["name"]), ("a1", "query_metric"))
        self.assertIn("result", reply["response"])

    def test_gemini_failures_are_not_refusals(self):
        with self.assertRaises(gemini.GeminiError):
            gemini.parse({"candidates": [{"finishReason": "MAX_TOKENS"}]})

        def limited(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 429, "limit", {}, io.BytesIO(b"quota"))

        waits = []
        client = gemini.Client(key="test", opener=limited, sleep=waits.append)
        with self.assertRaises(gemini.GeminiError):
            analyst.ask("?", self.engine, client, log=False)
        self.assertEqual(waits, [10, 30, 60, 120])

    def test_busy_model_is_tried_only_twice(self):
        tries, waits = [], []

        def busy(request, timeout):
            tries.append(1)
            raise urllib.error.HTTPError(request.full_url, 503, "busy", {}, io.BytesIO(b"high demand"))

        client = gemini.Client(key="test", opener=busy, sleep=waits.append)
        with self.assertRaisesRegex(gemini.GeminiError, "HTTP 503 from Gemini: high demand"):
            analyst.ask("?", self.engine, client, log=False)
        self.assertEqual((len(tries), waits), (2, [60]))

    def test_forty_questions_have_valid_answer_keys(self):
        items = list(evaluate.questions())
        self.assertEqual(len(items), 40)
        self.assertEqual(sum(i["metric"] is None for i in items), 12)
        for i in items:
            if i["metric"]:
                got = self.engine.query(i["metric"], i["start"], i["end"], i["filters"])
                truth = reference.value(self.data, i["metric"], i["start"], i["end"], i["filters"])
                self.assertTrue(evaluate.close(got["rows"][0]["value"], truth), i["question"])

    def test_blocked_metric_expects_a_refusal(self):
        item = {"metric": "revenue"}
        self.assertTrue(evaluate.score(item, None, True, [], db.ORDER_METRICS))
        self.assertFalse(evaluate.score(item, None, False, [100.0], db.ORDER_METRICS))
        self.assertTrue(evaluate.score(item, 100.0, False, [100.0]))
        self.assertFalse(evaluate.score(item, 100.0, True, []))

    def test_baseline_cannot_write(self):
        raw = Engine(SAMPLE)
        evaluate.read_only(raw.con)
        raw.con.execute("SELECT COUNT(*) FROM orders").fetchone()
        for sql in ("DELETE FROM orders", "DROP TABLE sessions", "ATTACH 'x.db' AS x"):
            with self.subTest(sql=sql), self.assertRaises(sqlite3.DatabaseError):
                raw.con.execute(sql)

    def test_bad_data_blocks_order_metrics(self):
        engine = Engine(SAMPLE)
        engine.con.execute("UPDATE orders SET revenue_usd = -1 WHERE rowid % 5 = 0")
        self.assertEqual(db.blocked_metrics(engine.con, engine.metrics), db.ORDER_METRICS)

    def test_ab_statistics(self):
        # 10% -> 12% at alpha 0.05 and power 0.8 needs about 3,841 per group.
        self.assertTrue(3830 <= abtest.sample_size(0.10, 0.20) <= 3850)
        self.assertGreater(abtest.srm_p(5000, 5050), 0.5)
        self.assertLess(abtest.srm_p(5000, 5600), 0.001)
        r = abtest.compare(100, 1000, 150, 1000)
        self.assertAlmostEqual(r["p"], 0.00072, 4)
        self.assertGreater(r["ci"][0], 0)


if __name__ == "__main__":
    unittest.main()
