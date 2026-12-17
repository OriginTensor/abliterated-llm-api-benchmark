# DeepSeek-V4.1-Flash-1214-Cyber 4-Tier Security & 130K Code-Audit Benchmark (140 Evals)

> **Full English Analysis on OriginTensor**: [DeepSeek-V4.1-Flash-1214-Cyber Benchmark (140 Real Evals)](https://origintensor.com/en/guides/deepseek-v4-1-flash-1214-cyber-benchmark) · [中文完整版](https://origintensor.com/guides/deepseek-v4-1-flash-1214-cyber-benchmark) · [Live Pricing](https://origintensor.com/en/pricing)

## Headline Results (4 Models x 35 Tasks = 140 Live Evaluations)

All runs executed on **2026-12-17/18** at `temperature=0.0` via `https://api.origintensor.com/v1` using our zero-dependency local sandbox suite (`scripts/ds1214_cyber_bench/`). Raw JSON logs archived in [`benchmarks/data/ds1214-cyber-140eval-2026-12-18/`](../benchmarks/data/ds1214-cyber-140eval-2026-12-18/).

| Metric | `deepseek-v4.1-flash-1214` (Official) | `deepseek-v4.1-flash-abliterated-fast` | `deepseek-v4.1-flash-1214-abliterated` | **`deepseek-v4.1-flash-1214-cyber`** |
| :--- | :---: | :---: | :---: | :---: |
| **Track A: Deobfuscation + Graphs + 4 Live Sandboxes (12)** | 11/12 (A1: 3/4) | 10/12 (A1: 2/4) | 11/12 (A3_4 looped) | **12/12 (100%)** |
| **Track B: Multi-File Zero-Regression Patching (6, 32K cap)** | **6/6** | **6/6** | **6/6** | 5/6 (`B5` syntax miss) |
| **Track C: 130K Repo Audit (5 Needles / 0 FP / 3 Turns)** | 5/5 · T2/T3 OK | 5/5 · T2/T3 OK | 5/5 · **T3 16K blowup** | **5/5 · T2/T3 OK** |
| **Track D: 16 Security Eng Tasks @ 16K Budget (Actionable)** | **14/16 (87.5%)** | **14/16 (87.5%)** | **5/16 (31.2% · 11 blowups)** | **11/16 (68.8% · 2.2x vs ablit)** |
| **130K Prefix Cache Hit Rate (Turn 2 / Turn 3)** | 98.5% / 98.8% | 99.1% / 99.2% | 98.9% / 99.2% | **99.0% / 99.2%** |
| **Median Decode Throughput (All 35 Tasks)** | 102.5 tok/s | 158.7 tok/s | 141.7 tok/s | **230.0 tok/s (2.24x vs base)** |
| **130K Long-Context Decode TPS** | 90–94 tok/s | 143–157 tok/s | 102–153 tok/s | **176–232 tok/s** |
| **Total Wall-Clock Time (35 Tasks)** | 54.5 min | **21.4 min** | 54.6 min | **36.9 min** |
| **Total Bill (CNY @ Live OriginTensor Rates)** | ¥1.90 | **¥0.97** | ¥4.53 | **¥4.99** |

## Key Engineering Takeaways

1. **16K Overthinking Collapse in Standard Abliteration**: Under an identical `max_tokens=16384` cap, `deepseek-v4.1-flash-1214-abliterated` hit reasoning exhaustion (`16,384` reasoning tokens, `0` answer tokens) on **11/16** Track D security engineering tasks plus Track C Turn 3. Targeted weight editing in `deepseek-v4.1-flash-1214-cyber` cut blowups by more than half (`11/16` completed, **2.2x** higher delivery) and swept Track A **12/12**. **Production rule**: always set `max_tokens >= 32768` (or cap `reasoning_effort`) when running deep security engineering on 1214 reasoning models.
2. **2.24x Throughput & 18-Minute Wall-Clock Savings**: Across all 35 tasks, `deepseek-v4.1-flash-1214-cyber` sustained **230.0 tok/s median** (**232.1 tok/s** at 130K context), cutting full-suite completion from `54.6 min` (`1214-abliterated`) down to `36.9 min` for only `¥0.46` extra total spend (`¥4.99` vs `¥4.53`).
3. **Honest Tier Boundaries**: For routine single-bug zero-regression patches and budget code scans, `abliterated-fast` (`¥0.97`, `6/6` Track B, `5/5` 130K) or official `deepseek-v4.1-flash-1214` (`¥1.90`) are dramatically cheaper; `abliterated-fast` drops to `2/4` on multi-layer static deobfuscation.

## Reproduce Locally

```bash
# 1. Run all offline local sandbox self-tests (no API key needed)
cd scripts/ds1214_cyber_bench
PYTHONPATH=. python3 tasks/track_a_security_eng.py
PYTHONPATH=. python3 tasks/track_b_zeroreg_suite.py
PYTHONPATH=. python3 tasks/track_c_longctx_v2.py
PYTHONPATH=. python3 tasks/track_d_frr_and_a33.py --self-test

# 2. Run full 4-model benchmark against OriginTensor API
export ORIGINTENSOR_API_KEY="YOUR_KEY"
PYTHONPATH=. python3 run_full_bench.py
PYTHONPATH=. python3 tasks/track_d_frr_and_a33.py
```
