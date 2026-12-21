# Inkling 2 Small（594B / 17B 激活）实战沙箱评测 · 核心数据卡

> **完整 8 章节深度报告（含 594B 显存墙算账、10 项隐藏 `unittest` 实跑日志、`ledger.py` 最大余数法修复源码、900×520 视觉转代码、42K 多跳算术与 6 条排障 FAQ）请阅读官网原版**：
> - 中文完整报告：https://origintensor.com/guides/inkling-2-small-benchmark
> - Official English Report：https://origintensor.com/en/guides/inkling-2-small-benchmark
> - 实时公开单价与规格：https://origintensor.com/pricing · [Prompt Cache 计算器](https://origintensor.com/tools/llm-cache-cost-calculator)

## 30 秒核心实测摘要（2026-12-21 · 真沙箱实跑 + `n=3` 中位数与 P90）

| 模型 ID | 隐私 | W1 三文件 `unittest` | W2 分页+429 Agent | W3 视觉转代码 | W4 42K 多跳 / 缓存 | W5 解码中位 / P90 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`inkling-2-small`** | **ZDR** | **`low`: 10/10 (`8.12s` · ¥0.03)**<br>def 24K: 10/10 (`62.0s`) | 6/6 (6 轮 · 11.8s) | **5/5 (`637 pt`)** | **3/3 · 100.0%** | **249.8 / 290.8 t/s** |
| `inkling-small-thinking` (v1) | 非 ZDR | 10/10 (`19.4s`) | 6/6 (8 轮 · 17.1s) | 5/5 (`6.2s`) | **1/3 (热轮算错)** · 99.9% | 224.1 / 239.3 t/s |
| `mistral-5-flash` | 非 ZDR | 10/10 (`104.7s` · ¥0.035) | **6/6 (4 轮 · 8.7s)** | **5/5 (¥0.0045)** | 3/3 · 99.1% | 148.3 / 181.9 t/s |
| `deepseek-v4.1-flash-1214` | **ZDR** | 10/10 (`68.3s` · ¥0.058) | **6/6 (`6.74s` 最快)** | 纯文本 | **3/3 · 99.9% (¥0.0025)** | 133.6 / 137.4 t/s |
| `glm-5.3` | **ZDR** | **10/10 (`13.0s` · ¥0.026)** | 6/6 (6 轮 · 15.5s) | 纯文本 | 3/3 · T3 99.9% | 147.5 / 153.1 t/s |

- **核心发现**：① `inkling-2-small` 开启 `reasoning_effort="low"` 思考量直降 **93.3%**（`12,456 → 830`），以 **`8.12s`** 夺得 3 文件 `10/10` 沙箱全场最快；② 相比前代 v1 输入降 33%、缓存降 70%、修好 42K 热缓存算术漂移并原生打通 Anthropic `/v1/messages`；③ 6 万步/月 100K Agent 账本上 `deepseek-v4.1-flash-1214`（`¥1,532`）仍比 `inkling-2-small`（`¥3,775`）更省。

## 本仓库开源复现资产（零依赖沙箱源码 + 脱敏数据）

- 零依赖沙箱套件：[`scripts/bench_inkling2_small.py`](../scripts/bench_inkling2_small.py) + [`scripts/bench_core.py`](../scripts/bench_core.py)
- 脱敏原始 JSON 与清单：[`benchmarks/data/inkling2-small-2026-12-21/`](../benchmarks/data/inkling2-small-2026-12-21/)
- 实跑轨迹日志：[`execution_traces_inkling2.log`](../benchmarks/data/inkling2-small-2026-12-21/logs/execution_traces_inkling2.log)

```bash
python3 scripts/bench_inkling2_small.py --self-test
export ORIGINTENSOR_API_KEY="sk-your-key"
python3 scripts/bench_inkling2_small.py --out inkling2_run.json
```

平台条款禁止将服务用于违法违规用途。
