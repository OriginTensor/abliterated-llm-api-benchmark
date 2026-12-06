# 100k+ 上下文 Prompt Cache 为什么总是 0 命中？省钱 75% 与防 524 排障手册

> 📖 **完整中文原文与实时定价**：本文为仓库精简版。完整深度分析与人民币实时价目见 [OriginTensor 指南](https://origintensor.com/guides/prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026) ｜ [实时价格](https://origintensor.com/pricing)。

## 核心结论

- 100k+ 对话与多步 Agent 里，**输入费用占账单 95% 以上**。决定账单翻倍还是直降的只有两件事：**前缀哈希连续性**与**边缘网关超时策略**。
- vLLM APC 与 SGLang RadixAttention 都是**逐块链式前缀哈希**：靠前第 10 个 Token 变 1 个字符（`{{random}}`、时间戳、插在前面的世界书/RAG、或满窗后的头部截断），后面 10 万 Token 的 KV Cache **瞬间全废**。多跳路由跨节点分发、中转站不透传同样导致 0 命中。
- 生产日志：11 万 Token 未命中 **¥0.144956**，命中 109,696 Token 后 **¥0.035284**，**单轮 -75.6%**。
- 非流请求 `HTTP 524`：服务端要等最后一个 Token 才回首字节，耗时撞上 CDN 代理 **100–125 秒**的硬性读超时。解法是服务端 `read_timeout 0` + 客户端 300 秒。

## 一、机制

**链式块哈希**——提示词按固定大小切块，每块的键是 `hash(前面所有前缀 Token + 当前块 Token)`，复用只能从第 1 个 Token 起连续向右延伸。靠前位置出现 1 个 Token 差异，其后的块哪怕文本一字不差也要全价重算 Prefill。**LRU 与 TTL**——显存有限，空闲 KV 节点按最近最少使用驱逐，云端有效存活窗口通常约 **5 分钟**。

| 请求特征（`glm-5.3-flash-abliterated`） | 输入 Token | 缓存命中 | 输出 Token | 实付（RMB） | 变化 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 常规长上下文对话（未命中） | `115,526` | `0` | `1,207` | **¥0.144956** | 基准全价 |
| 连续追问 / 重生成（命中） | `112,487` | `109,696` | `888` | **¥0.035284** | **-75.6%** |

*参考单价约 ¥1.20 输入 / ¥5.00 输出每百万 Token，缓存读约 ¥0.25，以站内实时价目为准。*

Coding Agent 实测 **93%–96%** 输入属可复用前缀，SillyTavern 100k+ 长剧情同样超过 **95%**。命中缓存不仅砍掉四分之三费用，还显著缩短首字延迟。

## 二、0 命中的六大元凶

| # | 元凶 | 高发场景 | 破坏机制 | 根治方案 |
| :--- | :--- | :--- | :--- | :--- |
| **1** | **头部注入动态宏或秒级时间戳** | SillyTavern / 自研 Agent | 头部用了 `{{random}}`、`{{roll}}`、`{{time}}`，或每轮写入 `Current time: 14:32:05` | 删掉头部随机宏与精确时间戳；只留日期用 `YYYY-MM-DD`，或移到最新一条用户消息末尾 |
| **2** | **世界书 / RAG / 摘要插在靠前位置** | SillyTavern | 世界书、Chat Vectorization、自动摘要改写前半段结构 | 统一改为 **In-Chat 靠后深度（Depth 0–4）**，保证前 90% 历史纹丝不动 |
| **3** | **满窗滑动截断** | SillyTavern / Agent | 上下文顶满 115k/128k 后，每轮把最老的对话挤出头部，前缀一变全盘作废 | **别跑满上限**；75%–80% 时做阶段性摘要或 `/compact`，留 20k+ 缓冲 |
| **4** | **交互间隔超过 5 分钟 TTL** | 长文阅读 / 慢节奏开发 | 读完 2000 字再想 8 分钟，KV Cache 已被 LRU 回收 | 连续任务保持 3–5 分钟窗口；超长间隔后首轮全价属正常 |
| **5** | **热修改历史或动态变动 Tools / MCP** | Agent / SillyTavern 重编辑 | 改了 30 轮前的旧回复，或会话中途开关 MCP 导致头部 `tools` 变化 | 别编辑远古楼层；会话内冻结工具声明与 Schema |
| **6** | **多跳路由漂移 / 假缓存中转** | 聚合平台、低价中转 | 连续两轮落到不同上游集群（缓存不共享），或中转不透传折扣、甚至暗改 System Prompt | 换**单跳直连、实测可验证透传**的 ZDR 网关，并用下方脚本验 `cached_tokens` |

## 三、防 HTTP 524

11.5 万 Token 未命中时，推理集群要先跑完全量 Prefill 再逐字解码 1200+ Token。非流请求在最后一个 Token 前**不吐任何响应体**，总等待轻松触及 **100–125 秒**——这正是 Cloudflare 免费/Pro/Business 的 Proxy Read Timeout 硬上限（传统 100 秒，Pingora 架构 125 秒，仅 Enterprise 可调高）。边缘节点直接掐断并返回 `Error 524`，而此时源站往往已经跑完推理，**回复没拿到，Token 费照扣**。

| 链路层级 | 常见瓶颈 | 正确配置 |
| :--- | :--- | :--- |
| **服务端边缘代理（核心）** | 套默认 CDN 代理，100–125 秒强制断连 | 选边缘前置层显式配置 **`read_timeout 0`** 的接口 |
| **客户端超时** | SDK / 浏览器 / SillyTavern 默认偏短（部分仅 60s） | 统一调到 **300 秒以上**，覆盖冷 Prefill + 长输出 |
| **省时加速器** | 冷 Prefill 过长放大超时概率 | 优化缓存命中率，命中 109k 后可跳过绝大部分 Prefill |

## 四、30 秒诊断脚本

```python
import time
from openai import OpenAI

client = OpenAI(
    api_key="YOUR_API_KEY",
    base_url="https://api.origintensor.com/v1",  # 换成待测平台
    timeout=300.0,  # 300 秒，配合边缘 read_timeout 0 防 524
)

# 构造 >2,048 Token 的固定长前缀（跨过主流引擎的最低缓存触发门槛）
STATIC_PREFIX = (
    "【系统规范与长背景基准测试段】在稀疏 MoE 架构超长上下文推理中，"
    "Prompt Cache 依赖逐块前缀哈希匹配。任何头部动态内容都会破坏 KV Cache 复用。"
) * 180

def run_probe(round_name: str, question: str):
    t0 = time.perf_counter()
    resp = client.chat.completions.create(
        model="glm-5.3-flash-abliterated",
        messages=[
            {"role": "system", "content": STATIC_PREFIX},
            {"role": "user", "content": question},
        ],
        temperature=0.2,
        max_tokens=128,
        stream=False,  # 显式测试非流链路
    )
    elapsed = time.perf_counter() - t0
    usage = resp.usage
    details = getattr(usage, "prompt_tokens_details", None)
    cached = getattr(details, "cached_tokens", 0) if details else 0
    print(
        f"[{round_name}] 耗时: {elapsed:.2f}s | 输入: {usage.prompt_tokens} | "
        f"缓存命中: {cached} | 命中率: {(cached / max(usage.prompt_tokens, 1)) * 100:.1f}%"
    )

run_probe("Round 1 (冷启动写入)", "请用一句话概括前缀哈希失效的直接原因。")
time.sleep(2)
run_probe("Round 2 (热缓存验证)", "如果把时间戳放进 System Prompt 会发生什么？一句话回答。")
```

**判读**——健康：Round 2 命中 **85%–98%** 且明显更快。异常：前缀完全一致、间隔仅 2 秒，`cached_tokens` 仍为 `0` 或字段缺失，说明未透传、跨节点漂移，或服务端在暗中注入动态 System Prompt。

## 五、实操清单

**SillyTavern 必改 5 项**

1. 删掉主提示词、角色描述、作者注释里靠前的 `{{random}}`、`{{roll}}`、`{{time}}`。
2. 世界书与向量检索统一改到 **In-Chat `Depth 2–4`**，别用"Before/After Char Defs"。
3. 128k 窗口别硬塞满；快触顶前做总结开新分支。
4. 关流式时调高客户端超时，并确认平台没有 100–125 秒断连。
5. 稳住采样防早停：`temperature=0.75–0.85`、`top_p=0.95`、`repetition_penalty=1.0–1.05`。

**Coding Agent 必改 4 项**

1. 冻结 `CLAUDE.md`、`AGENTS.md` 与 MCP 工具列表，禁止注入实时秒钟或 Session UUID。
2. 75%–80% 时手动 `/compact`，别让客户端自动裁头部。
3. 配置 `"timeoutMs": 300000`，避免冷 Prefill 被客户端掐断重试（重试等于白付一轮全价）。
4. 选严格 ZDR + 原生消融权重，避开劫持 System Prompt 的中转。

## FAQ

- **为什么聊到 10 万字命中率突然掉 0%？** 触顶滑动截断 + 靠前插入动态内容。预留 15% 余量，动态注入下沉到 `Depth 2–4`。
- **平台说支持缓存但 `cached_tokens` 一直 0？** 测试前缀可能不足 1,024–2,048 Token、请求跨了节点，或中转没透传折扣。
- **非流 100k 为什么总报 524？** 代理源站读超时，非企业套餐 100–125 秒就被掐断。
- **命中缓存到底省多少？** 11 万 Token 从 **¥0.144956** 降到 **¥0.035284**，**-75.6%**。

## 参考

- **vLLM**：[*Automatic Prefix Caching (APC) 设计与机制*](https://docs.vllm.ai/en/latest/features/automatic_prefix_caching/)
- **arXiv**：Lianmin Zheng et al. — [*SGLang: Efficient Execution of Structured Language Model Programs*（2312.07104）](https://arxiv.org/abs/2312.07104)
- **Cloudflare**：[*Error 524: A Timeout Occurred（Proxy Read Timeout）*](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/cloudflare-5xx-errors/error-524/)
- **SillyTavern**：[*Chat Vectorization 与 Prompt Caching 兼容性*](https://docs.sillytavern.app/extensions/chat-vectorization/)
- **站内**：[Qwen Abliterated 完整指南](https://origintensor.com/guides/qwen-abliterated-guide) ｜ [实时价目](https://origintensor.com/pricing)

> 📖 **完整中文原文与实时定价**：本文为仓库精简版。完整深度分析与人民币实时价目见 [OriginTensor 指南](https://origintensor.com/guides/prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026) ｜ [实时价格](https://origintensor.com/pricing)。
