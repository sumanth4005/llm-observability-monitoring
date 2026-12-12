# LLM Observability and Release Monitoring

Tracing, metrics and a release regression gate for an LLM feature: every call is logged with latency, tokens, cost, errors and a quality score, then two prompt/model versions are compared before shipping.

![Dashboard](results/dashboard.png)

## Components

| File | Purpose |
|---|---|
| `tracer.py` | `Tracer.call()` wraps any `prompt -> str` function and logs app, prompt version, model, latency, input/output tokens, estimated cost, error and quality score to SQLite. Errors are logged, never raised to the user |
| `monitor.py` | Replays traffic through both versions, computes p50/p95 latency, error rate, tokens, cost per 1k requests and quality pass rate, and runs the release gate |
| `demo_app.py` | Demo feature (drafting support replies) with prompt v1 (short instruction, small model) and v2 (policy grounding + few-shot examples, large model), and a rule-based quality evaluator |
| `test_monitoring.py` | 6 unit tests |

**Release gate** for the candidate version:
- quality must not be lower than the baseline (bootstrap 95% CI of the difference must not be below 0)
- p95 latency ≤ 2,000 ms
- cost ≤ $1.00 per 1k requests
- error rate ≤ 3%

```bash
pip install -r requirements.txt
python monitor.py         # writes traces.db, results/report.md, results/dashboard.png
python -m unittest -v
```

## Results (240 replayed requests per version, `results/report.md`)

| Version | Model | p95 latency | Cost / 1k requests | Error rate | Quality pass |
|---|---|---|---|---|---|
| v1 | small | 628 ms | $0.015 | 1.2% | 16.9% |
| v2 | large | 1,486 ms | $0.756 | 1.2% | **91.6%** |

**Gate decision: SHIP v2.** Quality improved (CI of the difference +0.68 to +0.81) within the latency, cost and error budgets. The trade-off is clear in the data: v2 costs about 50x more per request and is 2.4x slower at p95, because the grounded prompt is ~10x longer.

**What monitoring caught:** per-intent quality shows v2 still fails every "arrived damaged" message. The word "arrived" routes it to the shipping policy instead of the damaged-item policy, so the fix is in routing, not the model.

## Honest scope

`SimulatedLLM` stands in for a provider API so the demo is reproducible offline: replies come from the policy text in the prompt, and latency and errors are drawn per model. Token counts are estimates and the prices in `tracer.py` are example values. With a real API, only the model call changes; tracing, evaluation and the gate stay the same.

## Next steps

- Replace the rule-based evaluator with an LLM-as-a-judge and check its agreement with human labels.
- Add alerting on rolling windows (for example, p95 latency or error rate over the last hour).
- Export traces in OpenTelemetry format.
