# DeepSeek-V4.1-Flash-1214-Cyber 140-Eval Benchmark · Summary Card

> **Read the complete 8-section technical report (all 9 per-task tables, B5 10-turn failure trace, 130K 12-turn cache ledger, D01–D16 breakdown & tuning rules) on OriginTensor:**
> - **Official English Report**: https://origintensor.com/en/guides/deepseek-v4-1-flash-1214-cyber-benchmark
> - **中文完整报告**: https://origintensor.com/guides/deepseek-v4-1-flash-1214-cyber-benchmark
> - **Model Card**: https://origintensor.com/models/deepseek-v4.1-flash-1214-cyber

## Consolidated Scorecard (2026-12-17 to 18 · 4 Same-Base Tiers × 35 Tasks = 140 Evals)

| Model ID | Track A (12) | Track B (6, 32K) | Track C (130K) | Track D (16 @ 16K) | Median TPS | Wall Time / Bill |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `deepseek-v4.1-flash-1214` | 11/12 | 6/6 | 5/5 OK | 14/16 (2 cap) | 102.5 t/s | 54.3m / ¥1.90 |
| `deepseek-v4.1-flash-abliterated-fast` | 10/12 (A1 2/4) | 6/6 | 5/5 OK | 14/16 (2 cap) | 158.7 t/s | 21.2m / ¥0.97 |
| `deepseek-v4.1-flash-1214-abliterated` | 11/12 (A3_4 loop) | 6/6 | 5/5 · T3 Cap | **5/16 (11 cap)** | 141.7 t/s | 54.1m / ¥4.53 |
| **`deepseek-v4.1-flash-1214-cyber`** | **12/12 (227.6s)** | 5/6 (B5 miss) | **5/5 OK** | **11/16 (2.2× ablit)** | **230.0 t/s** | **36.8m / ¥4.99** |

- **Key Finding**: Standard `1214-abliterated` hit a 68.8% (11/16) overthinking collapse at `max_tokens=16384`; targeted `1214-cyber` doubled actionable completion to 68.8% (11/16) and was the sole 12/12 sweeper on Track A. Raise `max_tokens >= 32768` in production.

## Open-Source Verification Assets in This Repo

- Zero-dependency 35-task harness: [`scripts/ds1214_cyber_bench/`](../scripts/ds1214_cyber_bench/)
- Line-by-line 140-eval sanitized trace log: [`execution_traces_140evals.log`](../benchmarks/data/ds1214-cyber-140eval-2026-12-18/logs/execution_traces_140evals.log)
- Sanitized raw JSON & manifest: [`benchmarks/data/ds1214-cyber-140eval-2026-12-18/`](../benchmarks/data/ds1214-cyber-140eval-2026-12-18/)

```bash
cd scripts/ds1214_cyber_bench
PYTHONPATH=. python3 tasks/track_a_security_eng.py
PYTHONPATH=. python3 tasks/track_b_zeroreg_suite.py
PYTHONPATH=. python3 tasks/track_c_longctx_v2.py
PYTHONPATH=. python3 tasks/track_d_frr_and_a33.py --self-test
```
