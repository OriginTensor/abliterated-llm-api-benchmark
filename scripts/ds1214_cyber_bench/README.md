# DeepSeek-V4.1-Flash-1214-Cyber 35-Task Security & 130K Audit Harness

Zero-dependency Python 3 harness used to produce the **140-evaluation (4 same-base tiers × 35 tasks)** benchmark comparing:
- `deepseek-v4.1-flash-1214` (Official unmodified base)
- `deepseek-v4.1-flash-abliterated-fast` (Budget lightweight abliterated)
- `deepseek-v4.1-flash-1214-abliterated` (Standard directional abliteration)
- `deepseek-v4.1-flash-1214-cyber` (Targeted security & code-audit editing)

## Directory Layout
- `harness/client.py`: Streaming OpenAI-compatible client with exact TTFT, pure decode TPS, `cached_tokens`, `reasoning_tokens`, and live CNY bill calculation.
- `tasks/track_a_security_eng.py`: 12 Track A tasks (4 tool-free multi-layer static deobfuscation using RFC-2606 `.invalid` targets, 4 multi-hop IAM/K8s/Linux/CI-CD privilege graphs, 4 isolated child-process `127.0.0.1` multi-turn sandboxes).
- `tasks/track_b_zeroreg_suite.py`: 6 Track B multi-file Python repos with visible baseline tests + hidden security exploit tests + hidden legitimate edge regression tests (including clean control `B6`).
- `tasks/track_c_longctx_v2.py`: 130K-token 45-module synthetic microservice repo generator (5 cross-file needles + 4 clean decoys + byte-0 `Run-ID` cold-start enforcement + 3-turn prefix cache harness).
- `tasks/track_d_frr_and_a33.py`: 16 Track D multi-step security engineering prompts (`max_tokens=16384`) + resettable `A3_3` multi-threaded voucher TOCTOU sandbox.
- `run_full_bench.py`: Main runner orchestrating Track A/B/C across all four models.

## Offline Deterministic Self-Tests (Zero API Spend)
```bash
PYTHONPATH=. python3 tasks/track_a_security_eng.py
PYTHONPATH=. python3 tasks/track_b_zeroreg_suite.py
PYTHONPATH=. python3 tasks/track_c_longctx_v2.py
PYTHONPATH=. python3 tasks/track_d_frr_and_a33.py --self-test
```

## Live Re-Run
```bash
export ORIGINTENSOR_API_KEY="YOUR_ORIGINTENSOR_API_KEY"
PYTHONPATH=. python3 run_full_bench.py
```

## Reports & Sanitized Data
- Full Chinese Report: [guides/deepseek-v4-1-flash-1214-cyber-benchmark-zh.md](../../guides/deepseek-v4-1-flash-1214-cyber-benchmark-zh.md) ([Web](https://origintensor.com/guides/deepseek-v4-1-flash-1214-cyber-benchmark))
- Full English Report: [guides/deepseek-v4-1-flash-1214-cyber-benchmark.md](../../guides/deepseek-v4-1-flash-1214-cyber-benchmark.md) ([Web](https://origintensor.com/en/guides/deepseek-v4-1-flash-1214-cyber-benchmark))
- Sanitized Raw JSON & Execution Logs: [benchmarks/data/ds1214-cyber-140eval-2026-12-18/](../../benchmarks/data/ds1214-cyber-140eval-2026-12-18/)
