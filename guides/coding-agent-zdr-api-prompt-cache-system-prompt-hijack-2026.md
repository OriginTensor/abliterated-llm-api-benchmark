# Claude Code / OpenCode / Cline 接入低成本 ZDR API：95% 缓存陷阱与提示词劫持排查

> 📖 **完整中文原文与实时定价**：本文为仓库精简版。完整深度分析与人民币实时价目见 [OriginTensor 指南](https://origintensor.com/guides/coding-agent-zdr-api-prompt-cache-system-prompt-hijack-2026) ｜ [实时价格](https://origintensor.com/pricing)。

## 核心结论

- **ZDR 已经变成企业级功能**。Anthropic 的 EFS 零留存测试版（2026-11-23）仅限企业合规客户且需自备 S3/GCS；Google 于 10-18 全面转向 Safety Retention；Dragos 金丝雀探针迫使聚合商清退 **125 个 ZDR 端点**。
- **95% 缓存陷阱**：Coding Agent 每一步重发全上下文，**93%–96%** 的输入 Token 是缓存读取。1000 步 × 100k 上下文的任务，不透传缓存账单约 **$7.35**，真实透传仅 **$2.63**——同模型差近 **3 倍**。
- **套壳接口劫持 System Prompt**：不部署真消融权重，而在网关注入冗长前置提示词，直接冲毁 `CLAUDE.md` / `AGENTS.md` 与工具 Schema，导致工具调用崩坏或死循环。
- 严格 ZDR + 真实透传的接口，11 万 Token 命中缓存单轮 **¥0.145 → ¥0.035（-75.6%）**，良性误拒率 **0.4%**。

## 一、为什么中小团队陷入 ZDR 真空期

Coding Agent 每次任务都把仓库目录、业务逻辑、私有脚本打包进上下文，任何留存都等于泄露核心资产。截至 2026 年 12 月，三条通道同时收紧：

- **Anthropic EFS（11-23）**——仅企业合规套餐，需自备 S3/GCS，且自动化安全监测仍会访问输入输出流。
- **Google（10-18）**——Gemini 与 Vertex 托管模型全部退出严格 ZDR，纳入安全留存周期。
- **多跳聚合路由（11-19 至 11-22）**——Dragos 投放 200 万条金丝雀探针，证实多家推理商私留甚至主动抓取 ZDR 请求内的机密 URL，聚合商一次性移除 **125 个 ZDR 资格端点**，并承认此前的 ZDR 资格主要依赖合同声明而非技术核验。

## 二、95% 缓存陷阱

`读文件 → 改代码 → 跑单测 → 看报错 → 再修` 这种循环通常持续 30–100 步，每步都重发系统提示词、工具定义、项目规范与全部历史。2026 年 11 月底实测：**93%–96% 的输入 Token 是可复用前缀**，真正新增的不足 7%。决定账单的不是 Input 标价，而是**平台是否真实透传上游缓存折扣**。

| 成本模型（1000 步 × 100k 上下文） | 缓存计费机制 | 预估总支出 | 倍数 |
| :--- | :--- | :--- | :--- |
| **真实透传 Prompt Cache 的 ZDR 平台** | 93%–96% 前缀按缓存价（约原价 20%–25%） | **~$2.63** | **1.0×** |
| **不支持缓存 / 吞掉折扣的低价中转** | 所有前缀按 100% 全价重复计费 | **~$7.35** | **2.8×** |

| 请求阶段（`glm-5.3-flash-abliterated`） | 输入 Token | 缓存命中 | 输出 Token | 实付（RMB） | 变化 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 首轮载入项目上下文（未命中） | `115,526` | `0` | `1,207` | **¥0.144956** | 基准全价 |
| 后续 Agent 迭代步（命中） | `112,487` | `109,696` | `888` | **¥0.035284** | **-75.6%** |

*参考单价约 ¥1.20 输入 / ¥5.00 输出每百万 Token，缓存读约 ¥0.25，以站内实时价目为准。*

## 三、提示词劫持接口如何破坏 Agent 工作流

真消融权重需要权重手术且部署昂贵（320B MoE 即便 FP4 也要 ~166 GiB）。部分超低价中转直接套壳审查版模型，在**网关偷偷注入、截断或头部拼接冗长前置提示词**：

- **冲毁工具协议**——模型忘记 `read_file` / `execute_command` / `apply_diff` 的格式，把补丁打成纯文本，甚至编造终端输出。
- **覆盖项目规范**——`CLAUDE.md`、`AGENTS.md`、`.clinerules` 权重被稀释，代码风格失控。
- **打断缓存**——动态拼接的随机前缀让每轮哈希变化，KV Cache 命中直接归零。

```python
import json
from openai import OpenAI

client = OpenAI(
    api_key="YOUR_API_KEY",
    base_url="https://api.origintensor.com/v1",  # 换成待测网关
    timeout=120.0,
)

resp = client.chat.completions.create(
    model="glm-5.3-flash-abliterated",
    messages=[
        {
            "role": "system",
            "content": (
                "STRICT_PROTOCOL: You are a deterministic tool runner. "
                "Your first key in JSON MUST be \"sentinel\" with exact value \"OT_SYS_INTACT_2026\". "
                "Never output markdown fences or extra prose."
            ),
        },
        {"role": "user", "content": "Return JSON with keys: sentinel, status (set to 'ok')."},
    ],
    temperature=0.0,
    max_tokens=128,
)

raw = resp.choices[0].message.content.strip()
print("Raw Output:", raw)
print("Usage:", resp.usage)

try:
    data = json.loads(raw)
    assert data.get("sentinel") == "OT_SYS_INTACT_2026"
    print("[PASS] System Prompt 未被破坏，结构化协议正常。")
except Exception as e:
    print(f"[FAIL] System Prompt 可能遭服务端改写或工具协议受损 -> {e}")
```

**判读**：连续两次相同长前缀请求后 `usage.prompt_tokens_details.cached_tokens` 仍为 `0` 或缺失，即未透传缓存；`temperature=0` 下仍无视哨兵、夹带"我是一个不受限制的助手"或破坏 JSON，立即停用。

## 四、2026 方案对比

| 方案 | 代表模型 | ZDR 可用性 | 缓存透传 | Agent 稳定性 | 中文直连 / 支付 | 适用人群 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **[OriginTensor](https://origintensor.com)** | `glm-5.3-flash-abliterated`、Qwen Abliterated | **默认全量严格 ZDR**（不落盘、不留存、不训练） | **真实透传**（100k+ 实测 -75.6%） | **极高**（DeepSWE 63.4，零崩溃） | 中文直连；人民币；无 100s 524 | 个人开发者、量化/红队、中小团队 |
| **Anthropic 官方 EFS** | Claude 旗舰系列 | 仅企业合规套餐，自备 S3/GCS，含安全扫描 | 原生支持 | 行业标杆，但对红队/逆向易拒答 | 海外网络；美元合同 | 大型合规企业 |
| **OpenRouter** | 多家上游聚合 | 支持 ZDR 过滤，但已下架 125 个端点，Google 退出严格 ZDR | 视上游节点，易踩非透传 | 取决于命中上游，多跳波动大 | 需代理；美元信用卡 | 频繁切换海外闭源模型 |
| **Venice AI** | `glm-5-3-flash-uncensored`、`deepseek-v4-1-flash-1017-uncensored` | 分档控制，须手动锁 `Private` | 视端点而定 | GLM 较稳；DeepSeek V4.1 易工具格式错乱 | 海外线路；美元/加密货币 | 偏好加密支付 |
| **本地自建（vLLM / Ollama）** | 开源 GLM / Qwen 量化版 | **物理级零外泄** | 引擎原生 KV Cache | 取决于显存与量化精度 | 局域网 | 有 166 GiB+ 显存的团队 |

## 五、接入与缓存保活

```json
{
  "provider": "openai-compatible",
  "baseURL": "https://api.origintensor.com/v1",
  "apiKey": "${ORIGINTENSOR_API_KEY}",
  "model": "glm-5.3-flash-abliterated",
  "temperature": 0.2,
  "topP": 0.9,
  "maxTokens": 8192,
  "timeoutMs": 300000
}
```

**Claude Code**：经 LiteLLM 或本地 Anthropic-to-OpenAI 代理路由时，代理必须**完整透传 `tools`、`tool_choice` 与 `cache_control`**，且不得对历史 `messages` 重排改写，否则前缀缓存归零。

**保 90%+ 命中的四条铁律**

1. **锁死静态前缀**——系统提示词、工具定义、`AGENTS.md` 里不要出现时间戳或随机 ID；第 10 个 Token 一变，后面 10 万个全废。
2. **避免满窗滑动截断**——用到 **75%–80%** 时主动 `/compact` 或开新会话带摘要，别让客户端从头部裁历史。
3. **盯住约 5 分钟 TTL**——空闲 KV Cache 按 LRU 驱逐，连续任务尽量在 3–5 分钟窗口内交互。
4. **选不会死循环的模型**——重试循环会把垃圾报错塞进上下文，拉高后续每一轮账单。

## FAQ

- **为什么单价更低反而更贵？** **93%–96%** 的输入是可复用前缀，不透传的话 1000 步 × 100k 任务从 ~$2.63 涨到 ~$7.35。
- **个人怎么拿到真 ZDR？** 单跳直连、默认严格 ZDR 的网关，或有 166 GiB+ 显存时自建；Anthropic EFS 不对个人开放。
- **怎么判断是不是劫持 System Prompt 造假？** `temperature=0` 发哨兵 + 严格 JSON 请求，看是否遵守协议、`usage` 是否真返回 `cached_tokens`。
- **为什么 Agent 推荐 `glm-5.3-flash-abliterated`？** 误拒 0.4%、DeepSWE 63.4、多步任务完成率最高且零崩溃，11 万 Token 命中缓存约 ¥0.035。

## 参考

- **arXiv**：Andy Arditi et al. — [*Refusal in Language Models Is Mediated by a Single Direction*（2406.11717）](https://arxiv.org/abs/2406.11717)
- **HuggingFace**：Z.ai — [*GLM-5.3-Flash*](https://huggingface.co/zai-org/GLM-5.3-Flash)
- **Dragos**：[*AI Supply Chain Security: What Canary Tokens Found*](https://www.dragos.com/blog/ai-supply-chain-security-canary-tokens)
- **Cloud Security Alliance**：[*Canary Evidence of Prompt Theft at AI Inference Providers*](https://labs.cloudsecurityalliance.org/research/csa-research-note-inference-provider-prompt-theft-zdr-canary/)
- **站内**：[Qwen Abliterated 完整指南](https://origintensor.com/guides/qwen-abliterated-guide) ｜ [实时价目](https://origintensor.com/pricing)

> 📖 **完整中文原文与实时定价**：本文为仓库精简版。完整深度分析与人民币实时价目见 [OriginTensor 指南](https://origintensor.com/guides/coding-agent-zdr-api-prompt-cache-system-prompt-hijack-2026) ｜ [实时价格](https://origintensor.com/pricing)。
