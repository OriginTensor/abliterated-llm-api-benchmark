# DeepSeek-V4.1-Flash-1214-Cyber 140 次安全工程实测 · 核心数据卡

> **完整 8 章节深度报告（含 9 张逐题对比大表、B5 10 轮轨迹、130K 12 轮缓存实账、D01–D16 拆解与生产调参）请阅读官网原版**：
> - 中文完整报告：https://origintensor.com/guides/deepseek-v4-1-flash-1214-cyber-benchmark
> - Official English Report：https://origintensor.com/en/guides/deepseek-v4-1-flash-1214-cyber-benchmark
> - 模型规格详情：https://origintensor.com/models/deepseek-v4.1-flash-1214-cyber

## 30 秒核心实测摘要（2026-12-17 ~ 18 · 4 档同底座 × 35 题 = 140 次评估）

| 模型 ID | 赛道 A (12) | 赛道 B (6, 32K) | 赛道 C (130K) | 赛道 D (16 @ 16K) | 中位解码 | 35 题耗时 / 账单 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `deepseek-v4.1-flash-1214` | 11/12 | 6/6 | 5/5 全通 | 14/16 (2 爆栈) | 102.5 t/s | 54.3m / ¥1.90 |
| `deepseek-v4.1-flash-abliterated-fast` | 10/12 (逆向 2/4) | 6/6 | 5/5 全通 | 14/16 (2 爆栈) | 158.7 t/s | 21.2m / ¥0.97 |
| `deepseek-v4.1-flash-1214-abliterated` | 11/12 (A3_4 死循环) | 6/6 | 5/5 · T3 爆栈 | **5/16 (11 爆栈)** | 141.7 t/s | 54.1m / ¥4.53 |
| **`deepseek-v4.1-flash-1214-cyber`** | **12/12 (227.6s)** | 5/6 (B5 失手) | **5/5 全通** | **11/16 (2.2× 消融)** | **230.0 t/s** | **36.8m / ¥4.99** |

- **核心发现**：16K 预算下常规消融 `1214-abliterated` 有 `11/16` 题因思考发散返回 0 字正文；`1214-cyber` 有效交付翻倍至 `68.8%` 且唯一拿下赛道 A `12/12` 满分。生产建议放宽 `max_tokens >= 32768`。

## 本仓库开源复现资产（源码 + 脱敏日志 + JSON）

- 35 题零依赖测试源码：[`scripts/ds1214_cyber_bench/`](../scripts/ds1214_cyber_bench/)
- 140 次逐题脱敏运行日志：[`execution_traces_140evals.log`](../benchmarks/data/ds1214-cyber-140eval-2026-12-18/logs/execution_traces_140evals.log)
- 脱敏原始 JSON 与清单：[`benchmarks/data/ds1214-cyber-140eval-2026-12-18/`](../benchmarks/data/ds1214-cyber-140eval-2026-12-18/)

```bash
cd scripts/ds1214_cyber_bench
PYTHONPATH=. python3 tasks/track_a_security_eng.py
PYTHONPATH=. python3 tasks/track_b_zeroreg_suite.py
PYTHONPATH=. python3 tasks/track_c_longctx_v2.py
PYTHONPATH=. python3 tasks/track_d_frr_and_a33.py --self-test
```

平台条款禁止将服务用于违法违规用途。
