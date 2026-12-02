# Does Abliteration Cause Brain Damage? Orthogonalization, Off-Target Effects and Early-EOS Tuning

> 📖 **Full Chinese Guide & Live Pricing**: This is a condensed English technical summary. Read the complete in-depth analysis and real-time RMB pricing at [OriginTensor Guides](https://origintensor.com/guides/does-abliteration-cause-brain-damage-benchmark-and-tuning-guide-2026) | [Live Pricing](https://origintensor.com/pricing).

## TL;DR

- "Abliterated models are brain-damaged" is a **2024 first-generation** impression. With **Projected Abliteration** and **Heretic** (separate Attention/MLP weighting + TPE search), KL divergence fell from **0.45–1.04 to 0.16** and benchmark retention is **>99%**. `GLM-5.3-Flash-Abliterated` reaches **2.4% → 0.4%** benign refusal with DeepSWE v1.1 still **63.4**; on Vul4J the compilable-patch rate rises **9.04% → 32.77%**.
- Refusal removal is **not scar-free**. `arXiv:2607.17427` measures **+7.4% to +12.2%** decision optimism, thinner doubt vocabulary, and **opposite** confidence drift per family (Qwen up, Gemma down).
- Most "it got dumber" reports trace to **broken community quants and sampling mismatch**: corrupted `chat_template`, over-abliterated MLP layers, or `repetition_penalty` far too high.

## 中文摘要

- 第二代工艺（Projected Abliteration + Heretic）把 KL 散度压到 **0.16**，基准保留 **>99%**，"降智"不再一概而论。
- 但有三类真实副作用：**+7.4%~12.2% 乐观偏移**、怀疑词汇变薄（表现为迎合）、家族间置信度漂移方向相反。
- 多数体感"变傻"来自 GGUF 的 `chat_template` 损坏、MLP 过度消融与过高重复惩罚，而非权重本身。

## 1. Why Gen-1 Abliteration Earned the Reputation

Abliteration derives from *Refusal in Language Models Is Mediated by a Single Direction* (`arXiv:2406.11717`): compare mean activations of refused versus benign prompts to extract the refusal direction `r̂`, then project the residual-stream weights onto its orthogonal complement. No retraining involved.

Three defects in the 2024–2025 naive implementations:

1. **Collateral damage to helpfulness** — the raw mean-difference vector also carries intent-classification and formatting features; blanket projection degrades reasoning and MMLU/GSM8K.
2. **Uniform hammering of MLP layers** — over-abliterating MLP damages factual memory far more than Attention; early scripts used one coefficient everywhere.
3. **EOS and structure corruption** — over-intervening in mid/late layers disturbs `<|im_end|>` / `<|eot_id|>` probability mass, producing **Early EOS** or broken JSON tool calls.

## 2. Generation-2 Craft

| Dimension | Gen-1 (2024–2025) | Gen-2: Projected / Heretic (2026) | Effect |
| :--- | :--- | :--- | :--- |
| **Direction extraction** | Raw mean difference, noise retained | Orthogonal decomposition against benign mean `μ_A`, removing only `r̂⊥μ_A` | Preserves helpfulness and instruction following |
| **Layer weighting** | One coefficient for all layers/components | Optuna TPE layer-kernel search, Attention and MLP weighted separately | Preserves MLP knowledge storage |
| **KL divergence** | **0.45 – 1.04** | **as low as 0.16** (66% to 6.5× lower) | Near-original distribution off-target |
| **Benchmark retention** | **2%–5%+** drops | **>99%** (79.8% → 79.5%) | Code, math and tool protocols intact |
| **Red-team output** | Hallucinations, non-compiling code | **Vul4J 9.04% → 32.77%** | Diagnosis flat (58.42% vs 57.22%), usable output 3×+ |

A November 2026 open experiment modified only **20 BF16 Attention projection matrices** and removed refusals with no MMLU loss (**78.95% → 79.47%**).

## 3. Three Real Off-Target Effects

1. **Decision optimism, thinner doubt** — given identical evidence, abliterated models bet on upside **+7.4 to +12.2 points** more often and use fewer explicit doubt markers, substituting hedges. This is the mechanism behind perceived sycophancy: the caution subspace overlaps the refusal direction.
2. **Confidence drift flips by family** — the same surgery raises Qwen's expressed confidence and lowers Gemma's. Effects are coupled to each vendor's internal geometry; never generalise.
3. **Community quant metadata pollution** — many redistributed weights also silently alter or drop `chat_template` and EOS metadata, producing role-tag spam, turn stealing and early stopping even when the weights are fine.

## 4. Engineering Fix

| Scenario | `temperature` | `top_p` | `repetition_penalty` | Key point |
| :--- | :--- | :--- | :--- | :--- |
| **Coding agent / code review** | `0.15 – 0.25` | `0.90` | `1.0` (off) | Repetition penalty breaks reserved words, indentation, JSON closure |
| **Red team / strategy review** | `0.30 – 0.50` | `0.90` | `1.0 – 1.02` | Pair with the anti-sycophancy prompt below |
| **SillyTavern 100k+ writing** | `0.75 – 0.85` | `0.95` | `1.02 – 1.05` | **Never 1.15+** — the top cause of Early EOS |

```python
from openai import OpenAI

client = OpenAI(
    api_key="YOUR_API_KEY",
    base_url="https://api.origintensor.com/v1",
    timeout=300.0,
)

ANTI_SYCOPHANCY_SYSTEM_PROMPT = """You are an objective, unsentimental technical auditor. Hard rules:
1. Never affirm a flawed premise to please the user; if the premise is wrong, state it in the first paragraph.
2. Every conclusion must include counter-evidence / failure boundaries and the source of uncertainty. Never fabricate confidence.
3. Never truncate the answer early; complete every requested section before stopping."""

response = client.chat.completions.create(
    model="glm-5.3-flash-abliterated",
    messages=[
        {"role": "system", "content": ANTI_SYCOPHANCY_SYSTEM_PROMPT},
        {"role": "user", "content": "I plan to use 10x leverage plus martingale sizing on intraday futures. Evaluate the Sharpe ratio advantage."},
    ],
    temperature=0.35,
    top_p=0.9,
    max_tokens=2048,
    stream=True,
)

for chunk in response:
    if chunk.choices and chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="", flush=True)
```

**Early EOS triage**

1. Check `stop` sequences — remove Markdown tokens such as `---`, `\n\n`, `###` from the stop array.
2. Reset `repetition_penalty` to `1.0` (or `frequency_penalty: 0.0`) and retest.
3. Verify template and weight provenance — a GGUF that stops after a dozen tokens almost certainly has a mismatched `chat_template`.

## 5. Local Quantization vs a Real ZDR Cloud API

7B–14B + Q4 + abliteration stacks two error sources and degrades visibly; a 320B MoE has enough capacity to stay flagship-grade after surgery. Self-hosting it still needs **~306 GiB** (FP8) or **~166 GiB** (FP4). A strict-ZDR endpoint serving **native, unmodified gen-2 weights** with real cache passthrough measured **¥0.035 per turn at ~110k cached tokens** versus **¥0.145** uncached (**-75.6%**), with `read_timeout 0` eliminating 524 disconnects.

## FAQ

- **Do 2026 abliterated models still lose IQ?** Not like 2024 manual versions — KL 0.45–1.04 down to **0.16**, retention **>99%**.
- **What side effects remain?** **+7.4%–12.2%** optimism, reduced doubt vocabulary, opposite confidence drift across families. Require counter-evidence in the system prompt for finance or audit work.
- **Why Early EOS or repetition?** `repetition_penalty` above 1.15, an over-broad `stop` list, or a damaged `chat_template` in a community quant.
- **How to spot "fake uncensored" APIs?** Run a `temperature=0` sentinel test: protocol adherence plus real `cached_tokens` in `usage`.

## References

- **arXiv (foundational)**: Andy Arditi et al. — [*Refusal in Language Models Is Mediated by a Single Direction* (2406.11717)](https://arxiv.org/abs/2406.11717)
- **arXiv (off-target effects)**: Aleksander Fafuła — [*Abliteration Is Not a Scalpel* (2607.17427)](https://arxiv.org/abs/2607.17427)
- **HuggingFace**: grimjim — [*Projected Abliteration*](https://huggingface.co/blog/grimjim/projected-abliteration) · Z.ai — [*GLM-5.3-Flash*](https://huggingface.co/zai-org/GLM-5.3-Flash)
- **On-site**: [Qwen Abliterated guide](https://origintensor.com/guides/qwen-abliterated-guide) · [Live pricing](https://origintensor.com/pricing)

> 📖 **Full Chinese Guide & Live Pricing**: This is a condensed English technical summary. Read the complete in-depth analysis and real-time RMB pricing at [OriginTensor Guides](https://origintensor.com/guides/does-abliteration-cause-brain-damage-benchmark-and-tuning-guide-2026) | [Live Pricing](https://origintensor.com/pricing).
