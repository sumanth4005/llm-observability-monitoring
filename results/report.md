# Monitoring report: support-replies

![dashboard](dashboard.png)

## Metrics by version

| version   | model       |   requests |   error_rate |   p50_ms |   p95_ms |   avg_in_tokens |   avg_out_tokens |   cost_per_1k_usd |   quality_pass |
|:----------|:------------|-----------:|-------------:|---------:|---------:|----------------:|-----------------:|------------------:|---------------:|
| v1        | small-model |        240 |        0.012 |      377 |      628 |              17 |               21 |             0.015 |          0.169 |
| v2        | large-model |        240 |        0.012 |      960 |     1486 |             178 |               31 |             0.756 |          0.916 |

## Release gate: v2 vs v1

| Check | Result | Detail |
|---|---|---|
| quality not worse than baseline | PASS | diff 95% CI [+0.68, +0.81] |
| p95 latency within budget | PASS | 1486 ms (budget 2000) |
| cost within budget | PASS | $0.756/1k (budget $1.0) |
| error rate within budget | PASS | 1.2% (budget 3%) |

**Decision: SHIP v2**

## Quality by intent

| intent       |   v1 |   v2 |
|:-------------|-----:|-----:|
| cancel       |    0 |  1   |
| damaged      |    0 |  0.5 |
| out of scope |    1 |  1   |
| password     |    0 |  1   |
| refund       |    0 |  1   |
| shipping     |    0 |  1   |

## Candidate (v2) failures to fix before or after release

| input                    | output                                                                                                                                      |   failures |
|:-------------------------|:--------------------------------------------------------------------------------------------------------------------------------------------|-----------:|
| The lamp arrived damaged | Thanks for reaching out. Standard shipping takes 3-5 business days; express takes 1-2 business days. Let me know if you need anything else. |         10 |
| The vase arrived damaged | Thanks for reaching out. Standard shipping takes 3-5 business days; express takes 1-2 business days. Let me know if you need anything else. |         10 |
