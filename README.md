# 大模型 API 性能测速工具与深度评测 (LLM API Benchmark)

本项目由 **[Origin Tensor](https://origintensor.com/)** 开源维护，旨在为开发者和 AI 重度用户提供**客观、可复现的开源测速脚本**与**无审查（Abliterated）大模型深度横向评测**。

所有延迟（TTFT）、生成速度（TPS）与长上下文缓存成本数据，均基于本仓库 `tools/` 目录下的脚本实测生成，欢迎自行拉取代码复现。

---

## 📊 平台自营无审查模型实测基准（2026-11-30）

> 测试环境：统一中文技术 Prompt，每个模型连续测试 3 轮（`max_tokens=8192`，`temperature=0.2`），数据由本仓库 `tools/api_bench.py` 实测生成。

| 模型 ID (Model ID) | 成功率 | 平均首字 (TTFT) | 平均总耗时 | 平均输出 Tokens | 平均速度 (TPS) | 特点与适用场景 |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `GLM-5.3-Uncensored` | 100% | **2.47s** | 12.90s | 597 | 57.6 | **首字最快**，适合高频交互对话 |
| `glm-5.3-flash-abliterated` | 100% | **3.23s** | 24.36s | 644 | **40.6** *(稳态 ~52)* | **性价比之王**，极低价且常态出字流畅 |
| `deepseek-v4.1-flash-abliterated-fast` | 100% | 5.36s | **7.65s** | 633 | 275.5 | **总耗时最短**，适合自动化脚本与高并发 |
| `DeepSeek-V4.1-Flash-1017-Uncensored` | 100% | 7.07s | 9.40s | 864 | 384.6 | 极速输出，综合响应极快 |
| `DeepSeek-V4.1-Flash-1017-Heretic-Thinking` | 100% | 5.65s | 9.69s | 649 | 161.1 | 轻量推理模型，思考快、延迟低 |
| `GLM-5.3-Flash-Uncensored` | 100% | 9.47s* | 12.92s | 1767 | 136.8 (端到端) | 长文高吞吐，批量生成利器 |
| `abliterated-model-large` | 100% | 10.54s* | 12.72s | 2451 | 192.7 (端到端) | 深度推理，长思考后爆发输出 |
| `abliterated-model` | 100% | 17.03s* | 17.90s | 4445 | 248.3 (端到端) | 超长思考链，适合复杂逻辑任务 |
| `glm-5.3-abliterated` | 100% | 7.00s | 31.42s | 598 | 25.4 | 满血版主力，高质量代码与长文 |
| `kimi-k3.1-pro-abliterated` | 100% | 34.32s* | 46.03s | 1209 | 121.2 | 深度长上下文分析与多轮续写 |

*\*注：带星号的推理型模型 TTFT 为“思考结束至首字输出”耗时；其 TPS 采用 `总 Tokens / 总耗时`（端到端吞吐）计算，避免因思考后正文突发输出导致数值虚高。`glm-5.3-flash-abliterated` 已更新为最新 3 轮复测数据（稳态约 52 TPS，单轮偶发上游波动拉低均值）。*


---

## 📂 仓库内容导航

### 1. 深度横向评测 (`benchmarks/`)
* [ ] [Amazon Ergo 1.0 多维度深度实测：97% 缓存暴省、500+ tok/s 爆发与「思考死循环」避坑全报告](./benchmarks/amazon-ergo-1-0-benchmark-review.md) —— Amazon Ergo 1.0 实测：99.88% 缓存命中、Claude Code 原生直连、43K 长上下文捞针全中，附「思考截断」与 max_tokens 避坑铁律 
* [ ] [TEE 硬件级机密计算 vs 无状态零留存（ZDR）120K 长上下文实测对比](./benchmarks/tee-vs-zero-log-120k-benchmark.md) —— 118K 上下文实测对比 ZDR 高速池（99.2% 缓存命中、单轮 ¥0.032）与共享 TEE 节点冷启动延迟 
* [ ] [GLM-5.3 Flash vs GLM-5.3 满血版深度对比：参数、硬件门槛、实测速度与真实账单](./benchmarks/glm-5.3-flash-vs-pro.md) 
* [ ] [1M 超长上下文实战：Kimi K3.1 Pro 与同类模型长文连贯性评测](./benchmarks/kimi-k3.1-pro-review.md) 
* [ ] [Qwen Abliterated（千问消融版）深度解析：正交化消融原理、本地量化陷阱与 100k+ 长上下文工程实测](./benchmarks/qwen-abliterated-review.md) 
* [ ] [2026 支持真 ZDR 的消融大模型 API 横评：GLM-5.3 与 Qwen Abliterated 实测](./benchmarks/zdr-abliterated-llm-api-comparison-2026.md) 
* [ ] [GLM-5.3-Flash vs DeepSeek V4.1 Flash 消融版横评：总分第一为什么在 Agent 上输了](./benchmarks/glm-5-3-flash-vs-deepseek-v4-1-flash-abliterated-benchmark-2026.md) 
* [ ] [消融模型（Abliterated）真的会"降智"吗？从正交化原理到防早停调参](./benchmarks/does-abliteration-cause-brain-damage-benchmark-and-tuning-guide-2026.md) 

### 2. 成本与缓存测算 (`cost-analysis/`)
* [ ] [Prompt Cache 省钱实测：多轮对话与代码库分析的真实账单对比](./cost-analysis/long-context-cache-cost.md) 

### 3. 客户端接入指南 (`guides/`)
* [ ] [2026 无限制大模型 API / 破甲中转站选购避坑指南（预设越狱 vs 权重去对齐）](./guides/uncensored-llm-api-selection-guide-2026.md) —— 拆解三类破甲方案底层差异、5 条硬核验收标准与实时单价矩阵 
* [ ] [SillyTavern（酒馆）接入 DeepSeek V4.1 原生破甲版：120K 剧情单轮仅 3 分钱实测](./guides/sillytavern-deepseek-v4-1-uncensored-guide.md) —— 告别越狱预设降智，附 118K 实测 99.2% 缓存日志与酒馆 30 秒配置速查 
* [ ] [Cline / Roo Code 接入无审查大模型 API 避坑配置](./guides/cline-setup.md) 
* [ ] [SillyTavern（酒馆）开启低价缓存读取最佳实践](./guides/sillytavern-cache-tips.md) 
* [ ] [Claude Code / OpenCode / Cline 接入低成本 ZDR API：95% 缓存陷阱与"假无审查"劫持](./guides/coding-agent-zdr-api-prompt-cache-system-prompt-hijack-2026.md) 
* [ ] [100k+ 上下文 Prompt Cache 为什么总是 0 命中？省钱 75% 与防 524 排障手册](./guides/prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026.md) 

---

## Technical Guides & Benchmarks (2026)

中文精简版按主题归入上方 `benchmarks/` 与 `guides/` 分类目录；英文精简版统一收在 `docs/`。两版均为原文的精简重构，并回链站内完整原文与实时人民币价目。

| 主题 | 中文版 | English | 完整原文 |
| :--- | :--- | :--- | :--- |
| 2026 真 ZDR 消融模型 API 横评 | [中文](./benchmarks/zdr-abliterated-llm-api-comparison-2026.md) | [English](./docs/zdr-abliterated-llm-api-comparison-2026.md) | [Read](https://origintensor.com/guides/zdr-abliterated-llm-api-comparison-2026) |
| GLM-5.3-Flash vs DeepSeek V4.1 Flash 消融版横评 | [中文](./benchmarks/glm-5-3-flash-vs-deepseek-v4-1-flash-abliterated-benchmark-2026.md) | [English](./docs/glm-5-3-flash-vs-deepseek-v4-1-flash-abliterated-benchmark-2026.md) | [Read](https://origintensor.com/guides/glm-5-3-flash-vs-deepseek-v4-1-flash-abliterated-benchmark-2026) |
| 消融模型真的会"降智"吗 | [中文](./benchmarks/does-abliteration-cause-brain-damage-benchmark-and-tuning-guide-2026.md) | [English](./docs/does-abliteration-cause-brain-damage-benchmark-and-tuning-guide-2026.md) | [Read](https://origintensor.com/guides/does-abliteration-cause-brain-damage-benchmark-and-tuning-guide-2026) |
| Coding Agent 接入低成本 ZDR API | [中文](./guides/coding-agent-zdr-api-prompt-cache-system-prompt-hijack-2026.md) | [English](./docs/coding-agent-zdr-api-prompt-cache-system-prompt-hijack-2026.md) | [Read](https://origintensor.com/guides/coding-agent-zdr-api-prompt-cache-system-prompt-hijack-2026) |
| Prompt Cache 0 命中与 HTTP 524 排障 | [中文](./guides/prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026.md) | [English](./docs/prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026.md) | [Read](https://origintensor.com/guides/prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026) |
| Amazon Ergo 1.0 7 维度实测报告 | [中文](./benchmarks/amazon-ergo-1-0-benchmark-review.md) | — | [Read](https://origintensor.com/guides/amazon-ergo-1-0-benchmark-review) |
| TEE 硬件机密计算 vs ZDR 120K 实测 | [中文](./benchmarks/tee-vs-zero-log-120k-benchmark.md) | — | [Read](https://origintensor.com/guides/tee-vs-zero-log-120k-benchmark) |
| 2026 无限制大模型 API / 破甲中转选购 | [中文](./guides/uncensored-llm-api-selection-guide-2026.md) | — | [Read](https://origintensor.com/guides/uncensored-llm-api-selection-guide-2026) |
| SillyTavern 接入 DeepSeek V4.1 原生破甲 | [中文](./guides/sillytavern-deepseek-v4-1-uncensored-guide.md) | — | [Read](https://origintensor.com/guides/sillytavern-deepseek-v4-1-uncensored-guide) |

---

## 🛠️ 快速开始：运行 API 测速脚本 (`tools/`)

本仓库提供轻量级 Python 测速工具，支持测试任意 **OpenAI 兼容接口** 的首字延迟（TTFT）、每秒生成速度（TPS）与断流率。

```bash
# 1. 克隆仓库
git clone https://github.com/OriginTensor/uncensored-llm-api-benchmark.git
cd uncensored-llm-api-benchmark

# 2. 安装依赖（用 python -m pip 可避免多 Python 环境下装错解释器）
python -m pip install -r tools/requirements.txt

# 3. 运行通用测速（支持自定义任意 Base URL 与模型；多个模型用英文逗号分隔）
python tools/api_bench.py \
  --base-url "https://api.origintensor.com/v1" \
  --api-key "YOUR_API_KEY" \
  --models "glm-5.3-flash-abliterated"

# 4. 复现 Amazon Ergo 1.0 双协议（OpenAI + Anthropic /v1/messages）与 97% 缓存实测（零第三方依赖）
export ORIGINTENSOR_API_KEY="YOUR_API_KEY"
python3 tools/amazon_ergo_bench.py --model amazon-ergo-1.0 --rounds 2 --cache-kb 120
```

> 脱敏原始实测 JSON 归档于 `benchmarks/data/`（含 [`amazon-ergo-1.0-round1.json`](./benchmarks/data/amazon-ergo-1.0-round1.json) 与 [`amazon-ergo-1.0-round2.json`](./benchmarks/data/amazon-ergo-1.0-round2.json)）。


## 🤝 交流与反馈

官网与 API 控制台：https://origintensor.com/

技术支持邮箱：support@origintensor.com

如发现评测数据偏差、或希望增加新的模型/测速指标，欢迎直接提交 Issue 或 PR。

## 📄 License

本项目代码与评测文档采用 MIT License 开源，欢迎注明出处后自由引用。
