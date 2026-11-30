# Prompt Cache 省钱实测：多轮对话与代码库分析的真实账单对比

> **发布日期**：2026 年 11 月 30 日  
> **数据来源**：[Origin Tensor](https://origintensor.com/) 透明费率表与 [`tools/last_benchmark.json`](../tools/last_benchmark.json) 实测响应日志

在使用 1M 长上下文大模型 API 时，很多开发者只看**标准输入（Input）单价**，结果在 Cline、Roo Code 或 SillyTavern（酒馆）里跑完一天，账单比预期贵出好几倍。

核心原因在于：**多轮对话和 Agent 编程中，85%~95% 的消耗都是重复发送的历史上下文。** 真正决定最终账单的不是标准输入价，而是 **Prompt Cache（提示词缓存）的读取单价与命中率**。

本文结合真实 API 返回的 `cached_tokens` 实测日志，拆解两大高频场景的真实账单，并给出避免缓存失效的实操配置建议。

---

## 🎯 核心结论速览

* **折扣力度极大**：以 Origin Tensor 平台自营通道为例，`glm-5.3-flash-abliterated` 缓存读取仅需 **¥0.25 / 百万 Tokens**（输入价的 20.8%）；`glm-5.3-abliterated`（满血版）缓存读取仅 **¥1.50 / 百万 Tokens**（输入价的 15.0%）。
* **50 轮长记忆对话（累计 2.225M 输入）**：开启缓存（按 90% 命中率计）后，满血版账单从 ¥22.93 降至 **¥5.93（省 74.2%）**；Flash 版更是压到 **¥0.94（不到 1 块钱）**。
* **30 轮大型代码库重构（累计 4.50M 输入）**：开启缓存（按 85% 命中率计）后，满血版单次深度重构从 ¥45.85 降至 **¥13.38（省 70.8%）**；Flash 版仅需 **¥1.99**。

---

## 1. 计费基线与缓存折扣率

以下为当前支持低价缓存读取的核心自营模型费率（单位：人民币 / 百万 Tokens，无汇率折算与隐藏倍率）：

| 模型 ID (Model ID) | 上下文窗口 | 标准输入 (Input) | 缓存读取 (Cache Read) | 输出 (Output) | 缓存读取折扣 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `glm-5.3-flash-abliterated` | 1M | ¥1.20 | **¥0.25** | ¥5.00 | **约 2.1 折**（省 79.2%） |
| `glm-5.3-abliterated` | 1M | ¥9.99 | **¥1.50** | ¥19.98 | **1.5 折**（省 85.0%） |
| `deepseek-v4.1-flash-abliterated-fast` | 长上下文 | ¥1.20 | **¥0.25** | 见官网实时价 | **约 2.1 折**（省 79.2%） |

---

## 2. 实测验证：API 响应中的 `cached_tokens` 命中证据

在 [`tools/last_benchmark.json`](../tools/last_benchmark.json) 的连续 3 轮压测原始记录中，上游接口已直接通过标准 OpenAI `usage.prompt_tokens_details.cached_tokens` 字段返回了真实的缓存命中数：

| 实测模型 | 单轮 Prompt Tokens | 实测 `cached_tokens` | 命中比例 |
| :--- | :---: | :---: | :---: |
| `DeepSeek-V4.1-Flash-1017-Heretic-Thinking` | 79 | **79** | **100.0%** |
| `GLM-5.3-Uncensored` | 62 | **56** | **90.3%** |

实际返回的 `usage` 字段结构如下（可直接用于客户端对账与监控）：

```json
"usage": {
  "prompt_tokens": 62,
  "completion_tokens": 591,
  "total_tokens": 653,
  "prompt_tokens_details": {
    "cached_tokens": 56,
    "audio_tokens": 0
  }
}
```

---

## 3. 场景一：SillyTavern（酒馆）50 轮长记忆对话账单对比

### 场景设定
* **固定前缀**：角色卡 + 系统预设 + 世界书（World Info）共 **20,000 Tokens**。
* **对话增长**：连续交互 **50 轮**，每轮新增约 1,000 Tokens（用户输入 300 + 模型回复 700）。
* **累计用量**：50 轮累计发送输入 **2.225M Tokens**，累计输出 **0.035M Tokens**。
* **缓存假设**：考虑中途偶发触发动态世界书，按保守的 **90% 综合缓存命中率** 计算（缓存读取 2.0025M + 新增未命中输入 0.2225M）。

### 真实账单对比

| 模型 | 无缓存总账单 | 开启缓存实付 | 实际省钱 | 省钱比例 | 折合每轮均价 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`glm-5.3-flash-abliterated`** | ¥2.85 | **¥0.94** | ¥1.91 | **66.9%** | **¥0.019 / 轮** |
| **`glm-5.3-abliterated`** | ¥22.93 | **¥5.93** | ¥17.00 | **74.2%** | **¥0.119 / 轮** |

> **体感换算**：命中缓存后，用满血版连续聊 50 轮长记忆剧本只要不到 6 块钱（约 1 毛 2 一轮）；用 Flash 版跑完 50 轮总计不到 1 块钱。

---

## 4. 场景二：Cline / Roo Code 大型代码库重构账单对比

### 场景设定
* **工作流**：AI 编程 Agent 挂载项目目录树、系统工具定义及核心源码文件，单轮平均上下文 **150K Tokens**。
* **交互轮数**：完成一次中等复杂度的多文件重构，共触发 **30 轮** 工具调用（读文件、改 Diff、跑单测、修报错），每轮平均输出 **1.5K Tokens**。
* **累计用量**：30 轮累计输入 **4.50M Tokens**，累计输出 **0.045M Tokens**。
* **缓存假设**：编程 Agent 会不断读取新文件，按 **85% 综合缓存命中率** 计算（缓存读取 3.825M + 新增未命中输入 0.675M）。

### 真实账单对比

| 模型 | 无缓存总账单 | 开启缓存实付 | 实际省钱 | 省钱比例 | 折合单步均价 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`glm-5.3-flash-abliterated`** | ¥5.63 | **¥1.99** | ¥3.64 | **64.6%** | **¥0.066 / 步** |
| **`glm-5.3-abliterated`** | ¥45.85 | **¥13.38** | ¥32.47 | **70.8%** | **¥0.446 / 步** |

> **工程建议**：在 Cline / Roo Code 中可以采用**混合策略**——前期检索、写测试和简单修改用 Flash（一次大重构不到 2 元），核心架构设计与疑难 Bug 排查切满血版（命中缓存后单次重构约 13 元，直接省下 32 元以上）。

---

## 5. 为什么你的缓存总是“没命中”？4 个高频避坑点

Prompt Cache 底层依赖**严格的前缀匹配（Prefix Matching）**——只要上下文最前面改了一个字符，后面的缓存就会全部失效。日常使用最容易踩这 4 个坑：

1. **System Prompt 里塞了动态时间**
   * ❌ 错误写法：`当前时间是 2026-11-30 14:32:15...` 放在 System Prompt 顶部。每一轮时间都在变，导致每轮 0% 命中。
   * ✅ 正确做法：把动态时间戳、当前状态放在**最后一条 User Message** 里，保持 System Prompt 绝对静止。
2. **世界书 / RAG 检索结果插在最前面**
   * 在 SillyTavern 中，如果动态触发的世界书条目被设置为插入在 Prompt 顶部，会直接冲掉整段历史对话缓存。
   * ✅ 正确做法：将静态设定放最前，动态触发的世界书或检索片段尽量放在**对话历史的尾部（Depth 较浅的位置）**。
3. **单次思考间隔过长触发缓存过期（TTL）**
   * 服务端 KV Cache 通常有数分钟至十余分钟的保活时间（TTL）。写代码或聊剧本时如果挂机半小时再发下一句，缓存会被回收重新计费。
   * ✅ 正确做法：重度长上下文任务尽量集中在一个时间段内连续推进。
4. **对话中途频繁修改历史消息或切换模型**
   * 编辑 10 轮之前的某句对话，会导致该节点之后的所有缓存全部失效；不同模型之间的 KV Cache 也无法共享。

---

## 🛠️ 附：15 行代码验证你的请求是否命中缓存

你可以直接运行以下 Python 代码，通过连续发送两次相同的长前缀，检查返回结果中的 `cached_tokens` 数值：

```python
import os
from openai import OpenAI

client = OpenAI(
    base_url="[https://api.origintensor.com/v1](https://api.origintensor.com/v1)",
    api_key=os.environ["OPENAI_API_KEY"],
)

long_system_prompt = "你是一个资深架构师。" + ("请严格遵循系统架构规范与代码审查清单。" * 200)

for i in range(1, 3):
    resp = client.chat.completions.create(
        model="glm-5.3-flash-abliterated",
        messages=[
            {"role": "system", "content": long_system_prompt},
            {"role": "user", "content": f"第 {i} 轮测试：用一句话总结 KV Cache 的作用。"},
        ],
        max_tokens=100,
    )
    details = getattr(resp.usage, "prompt_tokens_details", None)
    cached = getattr(details, "cached_tokens", 0) if details else 0
    print(f"Run {i} | prompt_tokens={resp.usage.prompt_tokens} | cached_tokens={cached}")
```
