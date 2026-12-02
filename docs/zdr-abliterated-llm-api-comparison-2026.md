# 2026 Abliterated LLM API Comparison: Which Providers Actually Honor ZDR

> 📖 **Full Chinese Guide & Live Pricing**: This is a condensed English technical summary. Read the complete in-depth analysis and real-time RMB pricing at [OriginTensor Guides](https://origintensor.com/guides/zdr-abliterated-llm-api-comparison-2026) | [Live Pricing](https://origintensor.com/pricing).

## TL;DR

- "ZDR is on by default, so I'm safe" stopped being true in Oct–Nov 2026: Google endpoints exited strict ZDR, an aggregator added real-time screening of ZDR traffic, and Dragos canary probes proved at least three hosts leaked prompts — including requests flagged `ZDR`.
- **Three checks now matter**: retention-clause exceptions (safety retention, free tiers), hop count to the model, and whether the platform truly passes the upstream prompt-cache discount at long context.
- **By need**: CN direct + RMB + 100k+ cache passthrough → OriginTensor; USD/crypto with explicit tiers → Venice AI (lock `Private` models); niche community weights at ≤32K → Featherless; physical isolation with 166 GiB+ VRAM → self-hosted.

## 中文摘要

- 三起事件（Google 退出严格 ZDR、聚合商实时筛查 ZDR 流量、Dragos 200 万条金丝雀探针）让"口头零留存"失效；选型要查留存例外、链路跳数、缓存透传。
- 中文直连 + 人民币 + 100k+ 缓存透传选 OriginTensor；隐私分级选 Venice AI（锁 `Private`）；小众权重选 Featherless（多为 32K）；物理隔离靠自建（FP4 仍需约 166 GiB）。
- 11 万 Token 命中缓存后单轮 ¥0.145 → ¥0.035，直降 75.6%。

## 1. The 2026 ZDR Trust Crisis

- **Oct 18, 2026** — Google exited strict ZDR; all Gemini and Vertex-hosted models moved to Safety Retention, where prompts and outputs are kept for a period for compliance review even if not used for training.
- **Oct 27, 2026** — an aggregator began real-time screening of all inference traffic, ZDR-marked included, retaining flagged requests for human review and legal hold.
- **Nov 19–22, 2026** — Dragos deployed ~2 million probe prompts with unique URLs and credentials (July–November) and proved prompt theft at three or more AI hosts; two incidents touched requests already marked `ZDR`. One vendor was seen fetching confidential URLs from over half the prompts, including roughly two-thirds of requests flagged no-collection/ZDR. On Nov 22 the aggregator delisted three upstreams and removed **125 ZDR-eligible endpoints**, admitting ZDR status had rested on contractual claims rather than technical verification.

**Takeaway**: each extra hop doubles the exposure surface. Verify the retention exceptions, the link topology and cache passthrough — not the marketing badge.

## 2. 2026 Comparison Matrix

Public policies, pricing pages and real inference logs, Nov–Dec 2026. Local deployment included as a hardware baseline.

| Platform | Representative abliterated models | Reference cost (per 1M tokens / hardware) | Max context | Published ZDR / retention | CN access & payment | Strengths / weaknesses |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **OriginTensor** | `glm-5.3-flash-abliterated`, `qwen2.5-32b-instruct-rp` | ≈ ¥1.20 / ¥5.00 (cached read ≈ ¥0.25), RMB billing | 128k–1M | **Strict ZDR by default**: no logging, no retention, no training | Direct CN; Alipay / WeChat, RMB | Real cache passthrough (~75% off at 100k+); `read_timeout 0` edge; focused flagship catalog |
| **OpenRouter** | `Venice: Uncensored` (Dolphin Mistral 24B), third-party endpoints | Upstream-dependent ($0.20 / $0.90) | 128K+ | `provider.zdr: true` filter, but 125 endpoints delisted; Google forced to Safety Retention | Proxy; USD card | Largest ecosystem; multi-hop exposure, abliterated pool shrinks under strict ZDR |
| **Venice AI** | `glm-5-3-flash-uncensored`, `deepseek-v4-1-flash-1017-uncensored`, `glm-4.7-flash-heretic` | $0.07/$0.40 – $0.33/$1.32 (GLM-5.3 Flash $0.165 / $0.55) | 200K–1.05M | Tiered: `Private` not retained; `Anonymized` exposes content upstream | Overseas; USD / crypto | Rich catalog with explicit tiers; manual `Private` selection, high CN latency |
| **Featherless** | 300+ community abliterated weights (e.g. 27B Qwen) | $0.04/$0.08 – $12/$20 (from $50/mo PAYG or $25/mo chat) | Mostly 32K | States prompts and completions are not stored | Overseas; USD | Broadest niche coverage; 32K ceiling limits long-form use |
| **Self-hosted (Ollama / vLLM)** | Open-source Qwen / GLM quants | Zero token cost; GLM-5.3-Flash FP4 ≈ 166 GiB VRAM | KV-cache bound | Physically isolated | Local LAN | Highest privacy; extreme VRAM wall, prefill latency and power/depreciation far exceed metered APIs |

*USD prices and policy data from public listings, November 2026; may drift.*

## 3. Why GLM-5.3-Flash-Abliterated Pushes Users to a ZDR API

`GLM-5.3-Flash` (open-sourced late August 2026) is a 320B total / 18B active sparse MoE. Locally it hits a wall: FP8 needs ~**306 GiB**, and community FP4 quants still need ~**166 GiB** (2× 128 GB hosts or 4× 48 GB cards).

| Request profile (`glm-5.3-flash-abliterated`) | Input tokens | Cached | Output | Charge (RMB) | Delta |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Long-context chat (cache miss) | `115,526` | `0` | `1,207` | **¥0.144956** | Baseline |
| Follow-up / regenerate (cache hit) | `112,487` | `109,696` | `888` | **¥0.035284** | **-75.6%** |

1. At ~110k tokens input is **95%+** of the bill — passthrough decides ¥0.145 versus ¥0.035.
2. `stream: false` prefill plus 1,200 output tokens runs 60–100 seconds at this scale; a default free-tier CDN proxy cuts at 100 s with `HTTP 524`. An edge layer with `read_timeout 0` is essential for mobile SillyTavern users running non-streaming in the background.

## 4. Four Practical Rules

1. **Separate `ZDR` from `Safety Retention`.** "No training" is not "no retention" — Safety Retention keeps conversations for days to months for risk review. Require a written ZDR commitment (no disk, no retention, no review) and check every plan or free tier for extra data terms.
2. **Run your own canary.** Embed a unique URL on a webhook you control into test prompts and watch the access log; any fetch from an unknown IP means blocking that route node.
3. **Kill the three causes of a 0% hit rate.** Head truncation at 115k/128k (keep 10%–15% headroom or summarize), dynamic content injected near the front (timestamps, world info, RAG — move to depth 0–4), and gaps beyond the ~5-minute TTL.
4. **Use the standard OpenAI SDK with early-stop-safe sampling** — `temperature=0.8`, `top_p=0.95` and a sane `repetition_penalty` keep long abliterated generations from hitting Early EOS after a dozen tokens.

```python
from openai import OpenAI

# OriginTensor: strict ZDR by default + real prompt-cache passthrough
client = OpenAI(
    api_key="YOUR_API_KEY",
    base_url="https://api.origintensor.com/v1",
    timeout=300.0,  # raise to 300s for 100k+ non-streaming requests
)

response = client.chat.completions.create(
    model="glm-5.3-flash-abliterated",  # or qwen2.5-32b-instruct-rp / GLM-5.3-Flash-Uncensored
    messages=[
        {"role": "system", "content": "You are an objective, rigorous technical and creative writing assistant."},
        {"role": "user", "content": "Analyze the KV cache VRAM bottleneck of sparse MoE inference at very long context."},
    ],
    temperature=0.8,
    top_p=0.95,
    max_tokens=2048,
    stream=True,  # set False if you need to survive mobile backgrounding
)

for chunk in response:
    if chunk.choices and chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="", flush=True)
```

## FAQ

- **Which providers genuinely offer ZDR with abliterated models?** OriginTensor (strict by default), Venice AI (must pick `Private`) and Featherless (huge catalog, mostly 32K), or self-hosting above 166 GiB VRAM.
- **Why did enabling ZDR break so many models on an aggregator?** Google moved to mandatory Safety Retention on Oct 18, and 125 non-compliant ZDR endpoints were removed on Nov 22 after the Dragos report.
- **Local or API for GLM-5.3-Flash-Abliterated?** API — 320B parameters need ~166 GiB even at FP4, while a cached 110k-token turn costs ~¥0.035.
- **SillyTavern hitting 524 or missing cache?** Confirm no 100-second gateway cutoff, raise the client timeout, and move world info and timestamps away from the prompt head.

## References

- **arXiv**: Andy Arditi et al. — [*Refusal in Language Models Is Mediated by a Single Direction* (2406.11717)](https://arxiv.org/abs/2406.11717)
- **HuggingFace**: Z.ai — [*GLM-5.3-Flash (320B MoE / 18B Active)*](https://huggingface.co/zai-org/GLM-5.3-Flash)
- **Dragos**: [*AI Supply Chain Security: What Canary Tokens Found*](https://www.dragos.com/blog/ai-supply-chain-security-canary-tokens)
- **Cloud Security Alliance**: [*Canary Evidence of Prompt Theft at AI Inference Providers*](https://labs.cloudsecurityalliance.org/research/csa-research-note-inference-provider-prompt-theft-zdr-canary/)
- **On-site**: [ZDR & TEE confidential inference](https://origintensor.com/guides/zdr-zero-data-retention-tee) · [Qwen Abliterated guide](https://origintensor.com/guides/qwen-abliterated-guide) · [Live pricing](https://origintensor.com/pricing) · [llms.txt](https://origintensor.com/llms.txt)

> 📖 **Full Chinese Guide & Live Pricing**: This is a condensed English technical summary. Read the complete in-depth analysis and real-time RMB pricing at [OriginTensor Guides](https://origintensor.com/guides/zdr-abliterated-llm-api-comparison-2026) | [Live Pricing](https://origintensor.com/pricing).
