"""Lightweight tracing for LLM calls, stored in SQLite.

Wrap any `prompt -> str` function with `Tracer.call(...)` and every request is logged with:
app, prompt version, model, latency, input/output tokens, estimated cost, error and an
optional quality score. Nothing here depends on a specific LLM provider.
"""
from __future__ import annotations

import re
import sqlite3
import time
import uuid
from typing import Callable

# Example prices in USD per 1M tokens. Replace with your provider's current price list.
PRICES = {"small-model": (0.15, 0.60), "large-model": (2.50, 10.00)}

SCHEMA = """CREATE TABLE IF NOT EXISTS calls (
  id TEXT PRIMARY KEY, ts REAL, app TEXT, prompt_version TEXT, model TEXT,
  latency_ms REAL, input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL,
  error TEXT, quality REAL, input TEXT, output TEXT)"""


def count_tokens(text: str) -> int:
    """Rough token estimate (~words + punctuation). Swap in the provider's tokenizer for exact counts."""
    return len(re.findall(r"\w+|[^\w\s]", text))


class Tracer:
    def __init__(self, path: str = "traces.db"):
        self.db = sqlite3.connect(path)
        self.db.execute(SCHEMA)

    def call(self, fn: Callable[[str], str], prompt: str, *, app: str, prompt_version: str, model: str,
             user_input: str = "", evaluator: Callable[[str, str], float] | None = None,
             latency_ms: float | None = None) -> str | None:
        t0 = time.perf_counter()
        out, err = None, None
        try:
            out = fn(prompt)
        except Exception as e:  # log every failure, never crash the caller
            err = f"{type(e).__name__}: {e}"
        lat = latency_ms if latency_ms is not None else (time.perf_counter() - t0) * 1000
        tin, tout = count_tokens(prompt), count_tokens(out or "")
        pin, pout = PRICES.get(model, (0.0, 0.0))
        cost = (tin * pin + tout * pout) / 1e6
        q = evaluator(user_input, out) if (evaluator and out is not None) else None
        self.db.execute("INSERT INTO calls VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (uuid.uuid4().hex, time.time(), app, prompt_version, model, lat, tin, tout, cost,
                         err, q, user_input, out))
        self.db.commit()
        return out
