"""Replay traffic through two prompt/model versions, then report per-version metrics and run a
release regression check.

Metrics per version: requests, error rate, p50/p95 latency, avg tokens, cost per 1k requests,
quality pass rate (with a bootstrap 95% CI for the difference vs baseline).

Release gates for the candidate:
  - quality must not be lower than baseline (CI of the difference must not be below 0)
  - p95 latency <= LATENCY_BUDGET_MS
  - cost per 1k requests <= COST_BUDGET
  - error rate <= ERROR_BUDGET

Run: python monitor.py  -> results/report.md, results/dashboard.png, traces.db
"""
from __future__ import annotations

import json
import os
import sqlite3

import numpy as np
import pandas as pd

from demo_app import GOLD, SimulatedLLM, build_prompt, evaluate_reply
from tracer import Tracer

LATENCY_BUDGET_MS = 2000
COST_BUDGET = 1.00   # USD per 1k requests
ERROR_BUDGET = 0.03
VERSIONS = {"v1": "small-model", "v2": "large-model"}


def replay(db: str, repeats: int = 10) -> None:
    if os.path.exists(db):
        os.remove(db)
    tr = Tracer(db)
    data = json.load(open("messages.json"))
    GOLD.update({d["message"]: d["intent"] for d in data if d["intent"]})
    msgs = [d["message"] for d in data]
    for v, model in VERSIONS.items():
        llm = SimulatedLLM(model, seed=42)
        for r in range(repeats):
            for m in msgs:
                prompt = build_prompt(v, m)
                out = None
                try:
                    out = llm(prompt)
                    fn = lambda p, o=out: o
                except Exception as e:
                    err = e
                    def fn(p, e=err):
                        raise e
                tr.call(fn, prompt, app="support-replies", prompt_version=v, model=model,
                        user_input=m, evaluator=evaluate_reply, latency_ms=llm.last_latency_ms)


def metrics(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (v, model), g in df.groupby(["prompt_version", "model"]):
        ok = g[g.error.isna()]
        rows.append({"version": v, "model": model, "requests": len(g),
                     "error_rate": round(g.error.notna().mean(), 3),
                     "p50_ms": round(ok.latency_ms.quantile(0.5)), "p95_ms": round(ok.latency_ms.quantile(0.95)),
                     "avg_in_tokens": round(g.input_tokens.mean()), "avg_out_tokens": round(ok.output_tokens.mean()),
                     "cost_per_1k_usd": round(g.cost_usd.mean() * 1000, 3),
                     "quality_pass": round(ok.quality.mean(), 3)})
    return pd.DataFrame(rows)


def bootstrap_diff(a: np.ndarray, b: np.ndarray, n=5000, seed=0):
    rng = np.random.default_rng(seed)
    d = rng.choice(b, (n, len(b))).mean(1) - rng.choice(a, (n, len(a))).mean(1)
    return float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def gate(base: pd.Series, cand: pd.Series, ci: tuple[float, float]) -> list[tuple[str, bool, str]]:
    return [
        ("quality not worse than baseline", ci[0] >= 0, f"diff 95% CI [{ci[0]:+.2f}, {ci[1]:+.2f}]"),
        ("p95 latency within budget", bool(cand.p95_ms <= LATENCY_BUDGET_MS), f"{cand.p95_ms} ms (budget {LATENCY_BUDGET_MS})"),
        ("cost within budget", bool(cand.cost_per_1k_usd <= COST_BUDGET), f"${cand.cost_per_1k_usd}/1k (budget ${COST_BUDGET})"),
        ("error rate within budget", bool(cand.error_rate <= ERROR_BUDGET), f"{cand.error_rate:.1%} (budget {ERROR_BUDGET:.0%})"),
    ]


def dashboard(df: pd.DataFrame, m: pd.DataFrame, path: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 3, figsize=(10, 3))
    for v, g in df[df.error.isna()].groupby("prompt_version"):
        ax[0].hist(g.latency_ms, bins=30, alpha=0.6, label=v)
    ax[0].set_title("Latency (ms)"); ax[0].legend(frameon=False)
    ax[1].bar(m.version, m.cost_per_1k_usd, color=["#8da0cb", "#fc8d62"]); ax[1].set_title("Cost per 1k requests (USD)")
    ax[2].bar(m.version, m.quality_pass, color=["#8da0cb", "#fc8d62"]); ax[2].set_ylim(0, 1); ax[2].set_title("Quality pass rate")
    for a in ax:
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(path, dpi=150); plt.close(fig)


def main(db: str = "traces.db") -> bool:
    os.makedirs("results", exist_ok=True)
    replay(db)
    df = pd.read_sql("SELECT * FROM calls", sqlite3.connect(db))
    m = metrics(df)
    base, cand = m.set_index("version").loc["v1"], m.set_index("version").loc["v2"]
    qa = df[(df.prompt_version == "v1") & df.error.isna()].quality.to_numpy()
    qb = df[(df.prompt_version == "v2") & df.error.isna()].quality.to_numpy()
    ci = bootstrap_diff(qa, qb)
    checks = gate(base, cand, ci)
    passed = all(ok for _, ok, _ in checks)

    df["intent"] = df["input"].map(GOLD).fillna("out of scope")
    by_intent = df[df.error.isna()].pivot_table(index="intent", columns="prompt_version", values="quality", aggfunc="mean").round(2)
    cand_fail = (df[(df.prompt_version == "v2") & (df.quality == 0)].groupby(["input", "output"]).size()
                 .rename("failures").reset_index())
    dashboard(df, m, "results/dashboard.png")
    with open("results/report.md", "w") as f:
        f.write("# Monitoring report: support-replies\n\n![dashboard](dashboard.png)\n\n## Metrics by version\n\n")
        f.write(m.to_markdown(index=False) + "\n\n## Release gate: v2 vs v1\n\n| Check | Result | Detail |\n|---|---|---|\n")
        for name, ok, detail in checks:
            f.write(f"| {name} | {'PASS' if ok else 'FAIL'} | {detail} |\n")
        f.write(f"\n**Decision: {'SHIP v2' if passed else 'DO NOT SHIP v2'}**\n\n")
        f.write("## Quality by intent\n\n" + by_intent.to_markdown() + "\n\n")
        f.write("## Candidate (v2) failures to fix before or after release\n\n" + cand_fail.to_markdown(index=False) + "\n")
    print(m.to_string(index=False))
    for c in checks:
        print(c)
    print("SHIP" if passed else "DO NOT SHIP")
    return passed


if __name__ == "__main__":
    main()
