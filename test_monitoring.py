import os
import sqlite3
import tempfile
import unittest

import numpy as np
import pandas as pd

from demo_app import GOLD, evaluate_reply
from monitor import bootstrap_diff, gate
from tracer import Tracer, count_tokens


class TestTracer(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "t.db")

    def test_logs_success_and_cost(self):
        tr = Tracer(self.path)
        tr.call(lambda p: "hello world", "say hi", app="a", prompt_version="v1", model="large-model")
        row = pd.read_sql("SELECT * FROM calls", sqlite3.connect(self.path)).iloc[0]
        self.assertEqual(row.output_tokens, 2)
        self.assertGreater(row.cost_usd, 0)

    def test_logs_errors_without_raising(self):
        def boom(p):
            raise TimeoutError("slow")
        out = Tracer(self.path).call(boom, "x", app="a", prompt_version="v1", model="small-model")
        self.assertIsNone(out)
        err = pd.read_sql("SELECT error FROM calls", sqlite3.connect(self.path)).iloc[0, 0]
        self.assertIn("TimeoutError", err)

    def test_token_count(self):
        self.assertEqual(count_tokens("Hi, there!"), 4)


class TestGate(unittest.TestCase):
    def test_blocks_quality_regression(self):
        lo, hi = bootstrap_diff(np.ones(100), np.r_[np.ones(70), np.zeros(30)])
        self.assertLess(hi, 0)
        cand = pd.Series({"p95_ms": 500, "cost_per_1k_usd": 0.1, "error_rate": 0.0})
        self.assertFalse(all(ok for _, ok, _ in gate(cand, cand, (lo, hi))))

    def test_blocks_latency_over_budget(self):
        cand = pd.Series({"p95_ms": 5000, "cost_per_1k_usd": 0.1, "error_rate": 0.0})
        checks = dict((n, ok) for n, ok, _ in gate(cand, cand, (0.0, 0.1)))
        self.assertFalse(checks["p95 latency within budget"])


class TestEvaluator(unittest.TestCase):
    def test_requires_key_fact(self):
        GOLD["I forgot my password"] = "password"
        self.assertEqual(evaluate_reply("I forgot my password", "Use the link; it is valid for 30 minutes."), 1.0)
        self.assertEqual(evaluate_reply("I forgot my password", "Sorry about that!"), 0.0)


if __name__ == "__main__":
    unittest.main()
