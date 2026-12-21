# Mistral 5 Flash 与 Nano 五轮深度实战评测 · 核心数据卡

> **完整 9 章节深度报告（含 7 张实测表、`U-CY2/3` 思考原片、Flask 补丁逐行对比、原始 SSE 抓包、统一流式适配器与 7 条排障 FAQ）请阅读官网原版**：
> - 中文完整报告：https://origintensor.com/guides/mistral-5-flash-nano-benchmark
> - Official English Report：https://origintensor.com/en/guides/mistral-5-flash-nano-benchmark
> - 实时公开单价与规格：https://origintensor.com/pricing · [Prompt Cache 计算器](https://origintensor.com/tools/llm-cache-cost-calculator)

## 30 秒核心实测摘要（2026-12-21 · 5 轮全链路生产实测）

| 模型 ID | 隐私 | 缓存 (2K / 6.5K / 51K) | S6 补丁实测 | 视觉 OCR | Anthropic tool |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `mistral-5-flash` | 非 ZDR | 0% / 94.8% / **100%** | 4K(含 low) 截断 · 8K/16K 救活 | 5.90s 精准 | 2.32s PASS |
| `mistral-5-nano` | 非 ZDR | **0% / 0% / 0%** | 4K 截断 · 16K 耗 9,626 思 (¥0.0158) | **1.65s 最快** | 1.66s PASS |
| `glm-5.3-flash-abliterated` | ZDR | 98.5% / 99.8% / 99.9% | **6.96s · 78 思 · ¥0.0043** | 纯文本(超时) | 3.95s PASS |
| `GLM-5.3-Flash-Uncensored` | ZDR | 98.5% / 99.8% / 99.9% | 2K 即过 · 月 TCO ¥1,941 | 纯文本 | 2.98s PASS |
| `deepseek-v4.1-flash-abliterated-fast` | ZDR | 97.8% / 99.5% / 99.9% | S6 4K 过 · S4 8K 救活 | 纯文本 | 1.91s PASS |
| `deepseek-v4.1-flash-1214-abliterated-private` | **硬件 TEE** | 97.8% / 99.8% / **100%** | 4K 临界(建议 ≥8K) · 57K 热输入 ¥0.0047 | 2.92s 精准 | **0.82s 最快** |

- **双价格倒挂**：① `mistral-5-nano` 标价虽低，但 S6 单题烧 `9,626` 思考 tok（实付 `¥0.0158`），反比 `glm-5.3-flash-abliterated`（`¥0.0043`）贵 **3.7×**；② 51K 三针长文 Nano 仍 `0%` 缓存（单轮热输入 `¥0.0277`），反比硬件 TEE `1214-private`（`¥0.0047`）贵 **5.8×**。
- **真实甜点区**：`mistral-5-nano` 专打无状态单次视觉 OCR（`1.65s`）；`mistral-5-flash` 适合非敏感 51K+ 长文热读（`100%` 缓存、`max_tokens >= 8192`）；6/6 模型直连 Anthropic `/v1/messages` 均自动规整 `thinking` 块。

## 本仓库开源复现资产（零依赖源码 + 脱敏 JSON + 日志）

- 5 轮零依赖复现脚本：[`scripts/bench_mistral5_5round.py`](../scripts/bench_mistral5_5round.py)
- 脱敏原始 JSON 与清单：[`benchmarks/data/mistral5-5round-2026-12-21/`](../benchmarks/data/mistral5-5round-2026-12-21/)
- 逐轮脱敏运行日志：[`execution_traces_5rounds.log`](../benchmarks/data/mistral5-5round-2026-12-21/logs/execution_traces_5rounds.log)

```bash
export ORIGINTENSOR_API_KEY="sk-your-key"
python3 scripts/bench_mistral5_5round.py --rounds 4,5a,5b,5c,5d
```

平台条款禁止将服务用于违法违规用途。
