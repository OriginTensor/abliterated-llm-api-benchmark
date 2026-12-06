# Claude Code / OpenCode / Cline on Low-Cost ZDR APIs: the 95% Cache Trap and "Fake Uncensored" System-Prompt Hijacking

> 📖 **Full Chinese Guide & Live Pricing**: This is a condensed English technical summary. Read the complete in-depth analysis and real-time RMB pricing at [OriginTensor Guides](https://origintensor.com/guides/coding-agent-zdr-api-prompt-cache-system-prompt-hijack-2026) | [Live Pricing](https://origintensor.com/pricing).

## TL;DR

- **ZDR became an enterprise feature.** Anthropic's EFS zero-retention beta (Nov 23, 2026) is enterprise-only and requires a customer-owned S3/GCS bucket; Google moved to Safety Retention on Oct 18, 2026; Dragos canary probes forced **125 ZDR endpoints** off an aggregator.
- **The 95% cache trap.** A coding agent re-sends full context every step, and **93%–96%** of input tokens are reusable cache reads. On 1,000 steps × 100k context, no cache passthrough bills **~$7.35** versus **~$2.63** — nearly **3×** for the same model.
- **Proxy relays that hijack the System Prompt** instead of hosting real abliterated weights, destroying `CLAUDE.md` / `AGENTS.md` and tool schemas, so agents corrupt calls or loop forever.
- A strict-ZDR endpoint with real passthrough costs **¥0.145 → ¥0.035 (-75.6%)** per 110k-token cached turn, at a **0.4%** benign refusal rate.

## 中文摘要

- **ZDR 真空期**：Anthropic EFS 仅限企业（需自备 S3/GCS），Google 已转 Safety Retention，Dragos 探针致聚合商清退 125 个 ZDR 端点。
- **95% 缓存陷阱**：93%–96% 输入属缓存读取；不透传缓存的平台在 1000 步 × 100k 任务上约 $7.35，真实透传仅 $2.63，差近 3 倍。
- **提示词劫持接口**：低价中转站在服务端注入冗长前置提示词而非部署消融权重，冲毁工具 Schema 与项目规范；哨兵探针 30 秒可测。

## 1. Why Small Teams Are in a ZDR Vacuum

Coding agents push the whole repo tree, business logic and private scripts into context every task, so any retention exposes core assets. As of December 2026 every mainstream channel tightened at once:

- **Anthropic EFS (Nov 23)** — enterprise compliance only, bring-your-own S3/GCS, and automated safety monitoring still inspects input and output streams.
- **Google (Oct 18)** — all Gemini endpoints exited strict ZDR into a safety-retention cycle.
- **Multi-hop aggregators (Nov 19–22)** — Dragos deployed 2 million canary probes documenting providers retaining and harvesting confidential URLs inside ZDR requests, forcing the removal of **125 ZDR-eligible endpoints**.

## 2. The 95% Cache Trap

A Cline or OpenCode loop — read file → edit → test → read errors → fix — runs 30 to 100+ steps, each re-sending the system prompt, tool definitions, project rules and full history. Measured in late November 2026, **93%–96% of input tokens are reusable prefix**; new uncached input is under 7%. What sets the bill is not list price but **whether the provider passes the upstream cache discount through**.

| Cost model (1,000 steps × 100k context) | Cache billing | Total | Multiple |
| :--- | :--- | :--- | :--- |
| **ZDR platform with real passthrough** | 93%–96% of prefix at cache rate (~20%–25% of list) | **~$2.63** | **1.0×** |
| **Relay without cache support** | Every prefix at 100% list price | **~$7.35** | **2.8×** |

| Request stage (`glm-5.3-flash-abliterated`) | Input tokens | Cached | Output | Charge (RMB) | Delta |
| :--- | :--- | :--- | :--- | :--- | :--- |
| First project load (cache miss) | `115,526` | `0` | `1,207` | **¥0.144956** | Baseline |
| Later agent step (cache hit) | `112,487` | `109,696` | `888` | **¥0.035284** | **-75.6%** |

*List price ~¥1.20 input / ¥5.00 output per million tokens, ~¥0.25 cached. Check live pricing.*

At 100k context input is **95%+** of each bill. A platform 20% cheaper on list price that silently disables cache costs 3× by the end of an afternoon.

## 3. How System-Prompt Hijacking APIs Break Agents

Real abliterated weights need weight surgery and are expensive to serve (320B MoE ≈ 166 GiB even at FP4). Some ultra-cheap relays proxy a safety-aligned model and **inject, truncate or prepend a long injected boilerplate system prompt at the gateway**:

- **Tool schema destruction** — the model forgets `read_file` / `execute_command` / `apply_diff` formats, prints patches as plain text, or invents terminal output.
- **Project rule dilution** — `CLAUDE.md`, `AGENTS.md` and `.clinerules` lose weight; code style drifts.
- **Cache destruction** — a random injected prefix changes the hash every turn, killing KV cache hits.

```python
import json
from openai import OpenAI

client = OpenAI(
    api_key="YOUR_API_KEY",
    base_url="https://api.origintensor.com/v1",  # replace with the gateway under test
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
    print("[PASS] System prompt intact, structured protocol normal.")
except Exception as e:
    print(f"[FAIL] System prompt may be rewritten server-side, or tool protocol damaged -> {e}")
```

**Pass/fail**: if `usage.prompt_tokens_details.cached_tokens` stays `0` across two identical long-prefix requests, the gateway does not pass cache through. If at `temperature=0.0` the sentinel is ignored, injected prompt boilerplate appears, or JSON breaks — stop using it.

## 4. 2026 Coding-Agent ZDR Options

| Option | Representative models | ZDR | Cache passthrough | Agent stability | CN access | Best for |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **[OriginTensor](https://origintensor.com)** | `glm-5.3-flash-abliterated`, Qwen Abliterated | **Strict by default** (no disk, no retention, no training) | **Real** (-75.6% at 100k+) | **Very high** (DeepSWE 63.4, zero crashes) | Direct CN, RMB billing, no 100s cutoff | Individuals, quant/red-team, small teams |
| **Anthropic official EFS** | Claude flagship | Enterprise tier only, BYO S3/GCS, safety scanning | Native | Benchmark-grade, over-refuses red-team work | Overseas, USD contract | Large enterprises |
| **OpenRouter** | Multi-upstream | ZDR filter, but 125 endpoints delisted; Google exited | Depends on node | Varies by routed upstream | Proxy, USD card | Constant model switching |
| **Venice AI** | `glm-5-3-flash-uncensored`, `deepseek-v4-1-flash-1017-uncensored` | Tiered, manual `Private` lock | Depends on endpoint | GLM stable; DeepSeek V4.1 corrupts tool format | Overseas, USD/crypto | Crypto-payment users |
| **Self-hosted (vLLM / Ollama)** | Open-source GLM / Qwen quants | **Physical isolation** | Native KV cache | Depends on VRAM and quant | LAN | Teams with 166 GiB+ VRAM |

## 5. Integration and Cache Keep-Alive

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

**Claude Code**: when routing through LiteLLM or a local Anthropic-to-OpenAI proxy, the proxy must pass `tools`, `tool_choice` and `cache_control` through untouched and never reorder historical `messages`.

**Four rules for 90%+ hit rate**

1. **Freeze the static prefix** — no timestamps or random IDs in the system prompt, tool definitions or `AGENTS.md`; one changed token at position 10 voids the next 100,000.
2. **Avoid sliding-window truncation** — run `/compact` or branch with a summary at **75%–80%** usage instead of letting the client drop head turns.
3. **Respect the ~5-minute TTL** — idle KV cache is evicted by LRU; batch work into continuous 3–5 minute windows.
4. **Pick a model that does not loop** — retry loops re-inject garbage errors and inflate every later turn.

## FAQ

- **Why is the cheaper API more expensive?** **93%–96%** of input is reusable prefix; without passthrough a 1,000-step × 100k task goes from ~$2.63 to ~$7.35.
- **How does an individual get real ZDR?** A strict-ZDR single-hop gateway, or self-hosting with 166 GiB+ VRAM. Anthropic EFS is enterprise-only.
- **How do I detect a system-prompt hijacking API?** Sentinel + strict-JSON probe at `temperature=0`, then check `usage.cached_tokens`.
- **Why `glm-5.3-flash-abliterated` for agents?** 0.4% benign refusal, DeepSWE 63.4, most completed multi-step tasks with zero crashes, ~¥0.035 per 110k cached turn.

## References

- **arXiv**: Andy Arditi et al. — [*Refusal in Language Models Is Mediated by a Single Direction* (2406.11717)](https://arxiv.org/abs/2406.11717)
- **HuggingFace**: Z.ai — [*GLM-5.3-Flash*](https://huggingface.co/zai-org/GLM-5.3-Flash)
- **Dragos**: [*AI Supply Chain Security: What Canary Tokens Found*](https://www.dragos.com/blog/ai-supply-chain-security-canary-tokens)
- **Cloud Security Alliance**: [*Canary Evidence of Prompt Theft at AI Inference Providers*](https://labs.cloudsecurityalliance.org/research/csa-research-note-inference-provider-prompt-theft-zdr-canary/)
- **On-site**: [Qwen Abliterated guide](https://origintensor.com/guides/qwen-abliterated-guide) · [Live pricing](https://origintensor.com/pricing)

> 📖 **Full Chinese Guide & Live Pricing**: This is a condensed English technical summary. Read the complete in-depth analysis and real-time RMB pricing at [OriginTensor Guides](https://origintensor.com/guides/coding-agent-zdr-api-prompt-cache-system-prompt-hijack-2026) | [Live Pricing](https://origintensor.com/pricing).
