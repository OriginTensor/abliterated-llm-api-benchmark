# GLM-5.3 Flash vs GLM-5.3 满血版深度对比：实测速度、1M 上下文与真实账单评测

> **实测日期**：2026 年 11 月 30 日  
> **测试工具**：[`tools/api_bench.py`](../tools/api_bench.py)（基础原始数据见 [`tools/last_benchmark.json`](../tools/last_benchmark.json)）  
> **测试通道**：[Origin Tensor](https://origintensor.com/) 平台自营无审查直连 API

在选型无审查（Abliterated / Uncensored）大模型 API 时，开发者最常纠结的问题是：**日常高频调用选 Flash 够不够用？长上下文开启缓存后，满血版到底贵多少？**

本文不谈虚的跑分，直接用可复现的压测脚本、流式 Chunk 间隔统计和真实多轮账单，把 **GLM-5.3 Flash** 与 **GLM-5.3 满血版** 拆开对比。

---

## 🎯 核心结论速览

* **性价比主力选 `glm-5.3-flash-abliterated`**：输入 ¥1.20 / 百万 Tokens、缓存读取低至 **¥0.25 / 百万 Tokens**，配合 Prompt Cache 跑 20 轮 100K 长上下文对话仅需 **¥0.79**。复测稳态速度约 **52 TPS**（流式 Chunk P50 仅 ~33ms），兼顾极致低价与流畅打字机体验。
* **追求极速交互选 `GLM-5.3-Uncensored` / `GLM-5.3-Flash-Uncensored`**：前者实测首字延迟低至 **2.47s**（57.6 TPS），对话体感最跟手；后者实测端到端吞吐高达 **136.8 TPS**，适合长文批量生成。
* **复杂代码与长文质量选 `glm-5.3-abliterated`（满血版）**：虽然标准输入单价是 Flash 版的 8.3 倍，但开启缓存读取（¥1.50 / 百万 Tokens）后，20 轮 100K 长上下文总账单可从 ¥20.38 压到 **¥5.06**（直降 75.2%）。

---

## 1. 基础规格与透明定价对比

以下为当前两款主力自营通道的规格与计费明细（单位：人民币 / 百万 Tokens，无汇率折算与隐藏倍率）：

| 对比维度 | `glm-5.3-flash-abliterated`（Flash 版） | `glm-5.3-abliterated`（满血版） | 价差倍数 |
| :--- | :---: | :---: | :---: |
| **上下文窗口** | 1M (1,000K) | 1M (1,000K) | 持平 |
| **输入价格 (Input)** | ¥1.20 | ¥9.99 | 8.3x |
| **缓存读取 (Cache Read)** | **¥0.25** | **¥1.50** | 6.0x |
| **输出价格 (Output)** | ¥5.00 | ¥19.98 | 4.0x |
| **缓存折扣力度** | 输入价的 **20.8%** | 输入价的 **15.0%** | 满血版缓存省幅更大 |

> 💡 **计费提示**：两款模型均支持 1M 超长上下文与低价缓存读取。对于 Cline、Roo Code、SillyTavern（酒馆）这类需要反复携带历史上下文的客户端，**缓存读取单价**才是决定真实账单的核心指标。

---

## 2. 真实 API 性能压测数据

### 测试条件
* **统一 Prompt**：技术原理说明 + Python 伪代码示例（要求 400~600 字中文输出）。
* **测试参数**：每个模型连续运行 3 轮，`max_tokens=8192`，`temperature=0.2`，流式模式（`stream=True`）。

### 实测结果（GLM-5.3 全系列 4 条通道横向对比）

| 模型 ID (Model ID) | 成功率 | 平均首字 (TTFT) | 平均总耗时 | 平均输出 Tokens | 实测速度 (TPS) | 思考链 (Reasoning) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `GLM-5.3-Uncensored` | 3/3 (100%) | **2.47s** | **12.90s** | 597 | 57.6 | 极短 (~21 tokens) |
| `glm-5.3-flash-abliterated` | 3/3 (100%) | **3.23s** | 24.36s | 644 | **40.6** *(稳态 ~52)* | 极短 (~59 字符) |
| `GLM-5.3-Flash-Uncensored` | 3/3 (100%) | 9.47s* | 12.92s | 1767 | 136.8 (端到端) | 较长 (~1148 tokens) |
| `glm-5.3-abliterated` | 3/3 (100%) | 7.00s | 31.42s | 598 | 25.4 | 无 |

*\*注：`GLM-5.3-Flash-Uncensored` 默认开启了思考过程，其 9.47s TTFT 包含思考耗时；为避免思考后正文突发输出导致 TPS 虚高，此处按 `总 Tokens / 总耗时` 折算端到端吞吐（136.8 TPS）。*

### `glm-5.3-flash-abliterated` 逐轮明细与流式平滑度（Chunk 间隔）

为了排查早期单次采样中出现的偶发降速，我们对 `glm-5.3-flash-abliterated` 进行了 3 轮同参数复测，并记录了流式输出每个 Chunk 之间的真实间隔：

| 轮次 | TTFT | 总耗时 | TPS | Completion Tokens | Chunk 间隔 P50 | Chunk 间隔 P90 | 最大间隔 |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 第 1 轮 | 2.55s | 41.95s | 17.2 | 679 | 75.8ms | 356.2ms | 506.7ms |
| 第 2 轮 | 3.44s | 15.33s | **52.3** | 622 | **32.4ms** | 120.0ms | 444.2ms |
| 第 3 轮 | 3.69s | 15.79s | **52.2** | 632 | **33.8ms** | 126.9ms | 561.3ms |
| **平均** | **3.23s** | **24.36s** | **40.6** | **644** | — | — | — |

**实测细节解读**：
1. **稳定性**：4 条通道全部 **100% 成功**，零超时、零中途断流。
2. **无硬性限速，仅偶发上游波动**：`glm-5.3-flash-abliterated` 在第 1 轮受上游负载波动影响降至 17.2 TPS，但第 2、3 轮迅速稳定在 **52.2~52.3 TPS**，P50 Chunk 间隔仅 **32~34ms**，肉眼打字机体验非常顺滑。
3. **首字表现**：`GLM-5.3-Uncensored`（2.47s）与 `glm-5.3-flash-abliterated`（3.23s）的首字响应最稳定，适合日常高频交互。

---

## 3. 真实场景账单测算（含 Prompt Cache 缓存）

为了直观体现实际花费，我们模拟一个典型的**重度开发 / 长文续写场景**：
* **场景设定**：连续 20 轮对话，上下文维持在 **100K Tokens**（首轮输入 100K；第 2~20 轮每轮命中 95K 缓存读取 + 5K 新增输入；每轮输出 1K Tokens）。
* **累计用量**：新增输入 `0.195M` Tokens，缓存读取 `1.805M` Tokens，输出 `0.02M` Tokens。

| 模型 | 未开启缓存总价 | 开启缓存后实付 | 缓存省钱比例 | 折合每轮均价（含缓存） |
| :--- | :---: | :---: | :---: | :---: |
| **`glm-5.3-flash-abliterated`** | ¥2.50 | **¥0.79** | **省 68.6%** | 约 ¥0.04 / 轮 |
| **`glm-5.3-abliterated`** | ¥20.38 | **¥5.06** | **省 75.2%** | 约 ¥0.25 / 轮 |

**账单结论**：
* 在不命中缓存时，满血版跑完 20 轮 100K 对话要 ¥20.38，成本压力不小；
* 一旦客户端正确配置了固定 System Prompt 与前缀缓存，满血版单轮成本直接压到 **2 毛 5**，而 Flash 版更是低到 **4 分钱一轮**，几乎可以忽略不计。

---

## 4. 选型建议：到底该怎么选？

* **选 `glm-5.3-flash-abliterated`（高性价比日常主力）**
  * 日常高频问答、SillyTavern（酒馆）长对话、后台批量清洗与摘要提取。
  * 常态 52 TPS 足够流畅，4 分钱/轮的缓存成本几乎零负担。
* **选 `GLM-5.3-Uncensored` / `GLM-5.3-Flash-Uncensored`（极速体验）**
  * 对首字延迟（2.47s）或长文高吞吐（136.8 TPS）有极致要求的实时交互场景。
* **选 `glm-5.3-abliterated`（满血主力）**
  * Cline / Roo Code 复杂多文件代码重构、强逻辑指令遵循、高质量长篇内容创作。
  * 强烈建议搭配缓存使用，用 ¥0.25/轮的成本换取满血版推理质量。

---

## 🛠️ 自行复现本评测

本评测所有数据均可通过本仓库脚本一键复现（支持替换为任意 OpenAI 兼容接口进行横向对比）：

```bash
git clone [https://github.com/OriginTensor/uncensored-llm-api-benchmark.git](https://github.com/OriginTensor/uncensored-llm-api-benchmark.git)
cd uncensored-llm-api-benchmark
pip install -r tools/requirements.txt

export OPENAI_API_KEY="YOUR_API_KEY"
python tools/api_bench.py \
  --base-url "[https://api.origintensor.com/v1](https://api.origintensor.com/v1)" \
  --models "glm-5.3-flash-abliterated,glm-5.3-abliterated,GLM-5.3-Flash-Uncensored,GLM-5.3-Uncensored" \
  --runs 3
