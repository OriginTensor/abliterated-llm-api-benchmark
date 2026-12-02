# Why 100k+ Context Prompt Cache Always Misses: SillyTavern & Agent Cost and 524 Timeout Troubleshooting

> 📖 **Full Chinese Guide & Live Pricing**: This is a condensed English technical summary. Read the complete in-depth analysis and real-time RMB pricing at [OriginTensor Guides](https://origintensor.com/guides/prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026) | [Live Pricing](https://origintensor.com/pricing).

## TL;DR

- Input tokens are **95%+** of the bill at 100k+ context. Two details decide whether it doubles or drops 75%: **prefix hash continuity** and **edge-gateway timeout policy**.
- vLLM APC and SGLang RadixAttention hash **block by block, chained to every preceding token**. One changed character at token 10 — a `{{random}}` macro, a timestamp, world-info injected near the top, or head truncation once context fills — invalidates the next 100,000 tokens. Multi-hop routing and non-passthrough relays also yield 0.
- A real production log at ~115k tokens: **¥0.144956** uncached versus **¥0.035284** with 109k cached — **-75.6% per turn**.
- `HTTP 524` on non-streaming requests: the server returns nothing until the last token, so prefill plus output exceeds the **100–125 s** hard proxy read timeout. Fix both ends — `read_timeout 0` at the edge, 300 s client timeout.

## 中文摘要

- **机制**：逐块链式前缀哈希，靠前位置 1 个 Token 变动即让其后 10 万 Token 缓存全废；TTL 约 5 分钟，超时按 LRU 驱逐。
- **省钱**：11 万 Token 未命中 ¥0.144956，命中 109,696 后 ¥0.035284，直降 75.6%。
- **524**：非流请求等全部生成完才回首字节，100k+ 耗时 100–125 秒，撞 CDN 硬性读超时；需双端打通。

## 1. Mechanism

**Chained block hashing** — the prompt is split into fixed-size blocks, each keyed by `hash(all preceding prefix tokens + current block tokens)`. Reuse extends only contiguously from token 1; a single differing token near the front forces full-price re-prefill of everything after it. **LRU + TTL** — idle KV nodes are evicted least-recently-used first, with an effective cloud TTL of ~**5 minutes**.

| Request profile (`glm-5.3-flash-abliterated`) | Input tokens | Cached | Output | Charge (RMB) | Delta |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Long-context chat (cache miss) | `115,526` | `0` | `1,207` | **¥0.144956** | Baseline |
| Follow-up / regenerate (cache hit) | `112,487` | `109,696` | `888` | **¥0.035284** | **-75.6%** |

*List price ~¥1.20 input / ¥5.00 output per million tokens, ~¥0.25 cached. Check live pricing.*

Coding agents run **93%–96%** reusable prefix; SillyTavern 100k+ roleplay exceeds **95%**. A hit cuts the turn by three quarters and substantially reduces TTFT.

## 2. Six Root Causes of a 0% Hit Rate

| # | Root cause | Scenario | What breaks | Fix |
| :--- | :--- | :--- | :--- | :--- |
| **1** | **Dynamic macros or second-level timestamps in the head** | SillyTavern / custom agents | `{{random}}`, `{{roll}}`, `{{time}}`, or `Current time: 14:32:05` written each turn | Remove head macros and precise timestamps; use `YYYY-MM-DD` only, or move the date to the latest user message |
| **2** | **World info / RAG / summary injected near the top** | SillyTavern | World Info, Chat Vectorization and Summarize rewrite the front half | Move dynamic injections to **In-Chat depth 0–4** so the first 90% stays byte-identical |
| **3** | **Sliding-window head truncation** | SillyTavern / agents | At 115k/128k each new turn evicts the oldest message, voiding the whole cache | **Never run to the limit**; `/compact` at 75%–80% to keep a 20k+ buffer |
| **4** | **Gap exceeding the ~5-minute TTL** | Long-form reading, slow dev | Reading 2,000 words then thinking 8 minutes lets LRU evict the cache | Keep long-context sessions within 3–5 minute windows; a full-price turn after a long gap is normal |
| **5** | **Editing old messages or mutating tools / MCP** | Agents, roleplay re-edits | Editing a turn 30 back, or toggling MCP so the head `tools` array changes | Avoid editing ancient turns; freeze tool declarations per session |
| **6** | **Multi-hop routing drift / fake cache relays** | Aggregators, cheap relays | Consecutive requests hit different clusters (cache is not shared), or the relay swallows the discount and may rewrite the system prompt | Switch to a **single-hop ZDR gateway with demonstrated passthrough**; verify `cached_tokens` below |

## 3. Preventing HTTP 524

At 115,000 uncached input tokens the cluster must finish full prefill then decode 1,200+ tokens. Non-streaming means **no response body until the last token**, so total wait reaches **100–125 s** — the fixed Proxy Read Timeout on Cloudflare free/Pro/Business (100 s, or 125 s on Pingora; only Enterprise can raise it). The edge kills the connection and returns `Error 524`, usually after the origin already finished, so you pay for tokens you never receive.

| Layer | Bottleneck | Correct configuration |
| :--- | :--- | :--- |
| **Server-side edge proxy (critical)** | Standard CDN proxy with a hard 100–125 s cutoff | Provider whose direct edge explicitly sets **`read_timeout 0`** |
| **Client timeout** | SDK / browser / client defaults too short (some 60 s) | **300 s or more**, covering cold prefill plus long output |
| **Speed multiplier** | Long cold prefill inflates timeout probability | Fix the cache hit rate — a 109k hit skips most prefill and can halve latency |

## 4. 30-Second Diagnostic Script

```python
import time
from openai import OpenAI

client = OpenAI(
    api_key="YOUR_API_KEY",
    base_url="https://api.origintensor.com/v1",  # replace with the platform under test
    timeout=300.0,  # 300s client timeout, paired with edge read_timeout 0 to avoid 524
)

# Fixed static prefix above 2,048 tokens (crosses the minimum cache trigger threshold)
STATIC_PREFIX = (
    "[System spec and long-context baseline] In sparse MoE long-context inference, "
    "prompt cache relies on chained block prefix hashing. Any dynamic content at the head "
    "breaks KV cache reuse."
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
        stream=False,  # explicitly test the non-streaming path
    )
    elapsed = time.perf_counter() - t0
    usage = resp.usage
    details = getattr(usage, "prompt_tokens_details", None)
    cached = getattr(details, "cached_tokens", 0) if details else 0
    print(
        f"[{round_name}] elapsed: {elapsed:.2f}s | input: {usage.prompt_tokens} | "
        f"cached: {cached} | hit rate: {(cached / max(usage.prompt_tokens, 1)) * 100:.1f}%"
    )

run_probe("Round 1 (cold write)", "Summarize the direct cause of prefix hash invalidation in one sentence.")
time.sleep(2)
run_probe("Round 2 (warm cache check)", "What happens if a timestamp is placed in the system prompt? One sentence.")
```

**Reading it** — healthy: Round 2 reports **85%–98%** cached tokens and finishes faster. Unhealthy: identical prefix 2 seconds apart but `cached_tokens = 0` (or missing) means no passthrough, cross-node drift, or a server-injected dynamic system prompt.

## 5. Optimization Checklists

**SillyTavern**

1. Remove head-level `{{random}}`, `{{roll}}`, `{{time}}` from Main Prompt, Character Description and Author's Note.
2. Use **In-Chat `Depth 2–4`** for world info and vector retrieval instead of "Before/After Char Defs".
3. Never fill a 128k window; summarize and branch before the client truncates the head.
4. Raise the client timeout when streaming is off, and confirm the platform has no 100–125 s cutoff.
5. Keep `temperature=0.75–0.85`, `top_p=0.95`, `repetition_penalty=1.0–1.05` against early stopping.

**Coding agents (Claude Code / OpenCode / Cline)**

1. Freeze `CLAUDE.md`, `AGENTS.md` and the MCP tool list; no live seconds or session UUIDs.
2. Prefer manual `/compact` over automatic head trimming at **75%–80%** usage.
3. Set `"timeoutMs": 300000` so cold prefill does not trip a client retry (a retry costs a full-price turn).
4. Use strict ZDR with native abliterated weights to avoid system-prompt-hijacking relays.

## FAQ

- **Why does the hit rate collapse around 100k characters?** Head truncation plus dynamic world info, vector memory or auto-summary near the front. Reserve ~15% headroom and push injections to `Depth 2–4`.
- **The platform claims cache but `cached_tokens` is always 0?** The test prefix may be under the 1,024–2,048 token minimum, requests may cross nodes, or the relay does not pass the discount through.
- **Why does non-streaming 100k always return 524?** It is a proxy origin-read timeout; prefill plus long output exceeds 100–125 s on non-enterprise CDN plans.
- **How much does a hit save?** **¥0.144956 → ¥0.035284** at ~110k tokens, **-75.6%** per turn.

## References

- **vLLM**: [*Automatic Prefix Caching (APC) design and mechanism*](https://docs.vllm.ai/en/latest/features/automatic_prefix_caching/)
- **arXiv**: Lianmin Zheng et al. — [*SGLang: Efficient Execution of Structured Language Model Programs* (2312.07104)](https://arxiv.org/abs/2312.07104)
- **Cloudflare**: [*Error 524: A Timeout Occurred (Proxy Read Timeout)*](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/cloudflare-5xx-errors/error-524/)
- **SillyTavern**: [*Chat Vectorization and prompt caching compatibility*](https://docs.sillytavern.app/extensions/chat-vectorization/)
- **On-site**: [Qwen Abliterated guide](https://origintensor.com/guides/qwen-abliterated-guide) · [Live pricing](https://origintensor.com/pricing)

> 📖 **Full Chinese Guide & Live Pricing**: This is a condensed English technical summary. Read the complete in-depth analysis and real-time RMB pricing at [OriginTensor Guides](https://origintensor.com/guides/prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026) | [Live Pricing](https://origintensor.com/pricing).
