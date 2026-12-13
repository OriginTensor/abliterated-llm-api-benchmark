# Amazon Ergo 1.1T vs. 39 张量定向消融：MoE 许可审计、后缀消歧与 WASI 工具调用评测手册

本工程评测套件用于在原生开源权重推理基础设施（例如 **OriginTensor**）上，对比与核验 `Amazon Ergo 1.1T`（单次激活 55B 参数，64 层 Transformer，每层 256 个路由专家，支持 1M 上下文）、社区 39 张量定向消融构建（社区常检索为 `Ergo-Uncensored`），以及生产级 `uncensored / abliterated LLM API` 替代型号（`deepseek-v4.1-flash-abliterated-fast`、`glm-5.3-flash-abliterated` 与 `GLM-5.3-Flash-Uncensored`）。

在 1.1 万亿参数稀疏 MoE 内部实施「仅改 39 个张量」的精准定向消融，是一项很有说服力的可解释性成果，说明拒绝机制主要聚集在共享 BF16 注意力路径上，而非 4-bit 路由编码专家内部。但若准备把社区 `Ergo-Uncensored` 推入商用 CI 流水线，团队会面对三道具体工程门槛：**专属开源权重许可强制传递**、**`626 GB` MXFP4 静态显存底线**，以及可能破坏强类型 Function Calling 的**托管权重漂移**。本仓库提供零第三方依赖的 Python CLI 评测脚本，用于在 OpenAI 兼容端点上核验 `usage.prompt_tokens` 确定性、`system_fingerprint` 稳定性、Prompt Cache 透传命中率（$\eta$）以及强类型 JSON Schema 保真度。

> **English version:** [Read the English evaluation harness](./amazon-ergo-1-1t-abliteration-eval-harness.md)。模型可用性、隐私标签与实时价格以 [OriginTensor 价目表](https://origintensor.com/pricing) 和 [官方技术指南](https://origintensor.com/guides/amazon-ergo-1-1t-abliterated-moe-guide) 为准。

## 评测组件

```text
abliterated-llm-api-benchmark/
|-- guides/
|   |-- amazon-ergo-1-1t-abliteration-eval-harness.md
|   |-- amazon-ergo-1-1t-abliteration-eval-harness-zh.md
|-- scripts/
|   |-- ergo_eval_cli.py          # 零依赖 CLI：校验 prompt_tokens 漂移、指纹稳定性、缓存 eta 与工具 Schema
```

评测套件完全自包含：合法的 WebAssembly / WASI 宿主导入能力审计样例与严格的 `audit_wasi_manifest` 工具 Schema 已内嵌在 `scripts/ergo_eval_cli.py` 中，无需额外下载 fixture 文件或安装第三方依赖包。

## 推荐检索标签

`amazon-ergo` `moe-abliteration` `uncensored-llm` `abliterated` `llm-api-benchmark` `openai-compatible` `prompt-cache` `function-calling-eval` `wasi-security`

## 商用许可边界与模型选型矩阵

在评测端点之前，先统一一项经常在系统工程师与法务团队之间引发误解的术语边界。在开发者搜索与技术讨论中，社区常称的 `uncensored` 模型，技术上对应经过去对齐或定向消融微调（abliteration）处理的开源权重，用于降低 WASI 沙箱审计、系统安全评审、合规抽取与学术研究等合法任务中的过度误拒。定向消融与低误拒率强相关，但并非同一概念：前者是权重层的正交投影操作，后者是具体任务上的观测指标。

Amazon Ergo 采用的并非 Apache-2.0 或 MIT，而是专属的 **Amazon Ergo Open-Weights License**。尽管该许可允许运行、微调、修改与商用分发，以下三条硬性条款会随每一份衍生权重强制传递：

1. **原始许可强制传递**：即便仅修改 39 个张量，或辅助脚本仓库挂出了宽松软件许可，底层模型权重依然受原始 Amazon Ergo 许可约束。
2. **合法使用与 Exhibit A 可接受使用政策（AUP）**：部署方自行承担测试与安全护栏责任。已有数个社区托管方在重审许可与 AUP 条款后撤回了自建的消融权重镜像，将核心生产流水线绑定到小众社区镜像存在突发断供风险。
3. **模型即服务（MaaS）营收上限**：若对外提供托管 MaaS 服务，且关联主体在连续 12 个月内的综合营收超过 2,000 万美元（\$20M USD），须另行与 Amazon 签署书面授权协议。

下表将 Amazon Ergo 1.1T 原版、社区 39 张量变体与两款轻量生产级消融主力放在同一维度对照：

| 模型 ID / 变体类型 | 架构与权重特征 | 许可与供给连续性 | 工具调用与硬件开销 | 隐私隔离与适用场景 |
| :--- | :--- | :--- | :--- | :--- |
| `Amazon Ergo 1.1T` 原版 | 1.1T 总参 / 55B 激活稀疏 MoE，64 层，256 个 MXFP4 路由专家 + BF16 注意力层 | Amazon Ergo Open-Weights License（附 Exhibit A AUP 与 \$20M MaaS 门槛），官方托管稳定 | 原生 1M 上下文与长程编码强；默认对齐在原始系统调用审计样例上偶发误拒 | 通过法务评审且确实需要 1M 单仓上下文的标准研发流水线 |
| `Ergo-Uncensored`（社区 39 张量变体） | 公开方案修改第 14 到 52 层的 39 个 BF16 注意力输出投影；256 个 MXFP4 专家字节级未动 | 继承原许可与 AUP；曾有社区镜像在条款复核后撤回权重 | 高达 `626 GB` 的 MXFP4 静态显存门槛；托管构建常偏离公开 39 张量权重 | 适合作为研究基线与离线可解释性探测，不建议直接作为核心生产 CI |
| `deepseek-v4.1-flash-abliterated-fast` | DeepSeek 消融微调开源权重 + 低延迟高并发推理调度 | 开源权重路线清晰，生产可用性持续稳定 | 保持原生 Function Calling 精度，在并发 CI 审计中吞吐与总体成本更可控 | 搭配默认零数据留存（ZDR）与可选 TEE 飞地，适合作为主力生产通道 |
| `glm-5.3-flash-abliterated` / `GLM-5.3-Flash-Uncensored` | 轻量级 GLM 家族消融 / 去对齐开源权重 | 开源生态成熟，契合多语种与中文合规流程 | 对高密度中英文规章手册抽取稳定，可作为 OpenAI 兼容双路协同样本 | 同样支持 ZDR / 可选 TEE 分级，承接长规章解析与降级兜底 |

### 常见后缀消歧（`abliterated`、`uncensored`、`heretic`、`fast`）

* **`abliterated`**：通过激活探测与正交投影精准剥离拒绝子空间的分支（`deepseek-v4.1-flash-abliterated-fast`、`glm-5.3-flash-abliterated`），对代码语法与严格 JSON Schema 的保持能力最稳健。
* **`uncensored`**：覆盖范围更宽泛的公开命名（`GLM-5.3-Flash-Uncensored`、`Ergo-Uncensored`），可能源自特定语料微调或混合去对齐方案，推入 CI 前必须先验收强类型 JSON 输出。
* **`heretic`**：激进社区分支，通常会提高投影强度 $\beta$ 或扩大修改层范围。在严格整型与布尔字段约束下更容易出现格式漂移，需通过完整回归集验证后再上线。
* **`fast`**：面向并发 CI 任务与多轮低延迟优化的运行时与调度档位，不缩减模型权重精度。

## 底层机理

### 1. 为什么 39 个 BF16 张量行之有效，而改动 4-bit 专家容易漂移

在 Ergo 的 64 层网络中，每层 256 个路由专家占据了绝大部分参数体积，并以 4-bit **MXFP4** 格式量化存储。在 4-bit 网格上叠加细微低秩更新再重新量化，会引入舍入噪声，损伤存储在专家内部的代码逻辑。相比之下，注意力输出投影矩阵保持 16-bit **BF16** 存储。公开社区方案让全部 256 个 MXFP4 路由专家保持字节级不变，仅修改第 14 到 52 层共 39 个 BF16 注意力输出投影张量。

由于 Amazon Ergo 同时支持关闭思考与开启思考两种推理模式，逐层激活探测显示这两种模式触发的拒绝特征轴存在明显偏离，余弦相似度低于 $0.6$。因此工程上需要在每个目标层分别提取关闭思考模式的拒绝向量 $\mathbf{v}_{\text{std}}$ 与开启思考模式的拒绝向量 $\mathbf{v}_{\text{think}}$，经 Gram-Schmidt 正交化构造二维标准正交基 $U = [\hat{\mathbf{u}}_1, \hat{\mathbf{u}}_2]$，再通过残差汇入前的归一化与逐通道缩放映射到 $\tilde{U}$，在 FP64 双精度下完成正交投影计算后单次舍入写回 BF16：

$$
W' = W - \beta \cdot \tilde{U}\tilde{U}^{\top} W
$$

其中 $\beta$ 控制投影剥离强度（$\beta = 1$ 为标准正交清除，$\beta > 1$ 则反转该子空间符号）。

生产落地时的隐蔽风险在于，**不少托管 API 实际运行的并非公开的 39 张量 BF16 权重**。部分托管构建会在内部施加更重的修改，波及第 18 到 55 层的共享专家与全部 256 个 MXFP4 路由专家的下投影（约 5.5% 的 4-bit 编码被改写），或大幅拉高 $\beta$。一旦改动进入 4-bit 路由专家，`tool_calls` 中的严格整型与布尔类型就会发生漂移；如果后端池在同一个模型名下混布了多份构建权重，相邻请求返回的 `system_fingerprint` 也会来回跳变。

### 2. `626 GB` MXFP4 显存底线与隐私分级

每次推理仅激活 55B 参数能降低计算 FLOPs，却不能减少常驻显存：为保证每个 Token 随时可路由到 64 层中的任意专家，全部 1.1T 权重必须完整驻留 GPU 显存。尚未计入 1M 上下文 KV Cache 与运行时激活前，静态权重的公开显存门槛已经达到：**MXFP4 约 `626 GB`**、**MXFP8 约 `1.17 TB`**、**BF16 高达 `2.22 TB`**。自建部署至少需要单机 8 卡级大显存节点，不仅要承担 64 层跨卡专家并行 All-to-All 通信开销（缺少高速 RDMA 网络时会退化为高成本 All-Reduce），还要在非高峰时段持续承担显存闲置成本。

若改由托管 OpenAI 兼容端点承接负载，建议按数据密级划分为两档隐私策略：

* **默认零数据留存（ZDR）**：请求与响应仅在易失性内存中完成推理，不落盘、不用于训练，不增加额外硬件加解密耗时，适合常规插件审计与脱敏清单核验。
* **可选 TEE（硬件可信执行环境）隔离**：将推理上下文锁定在加密硬件飞地内，配合远程证明与 PCIe 加密总线校验，阻断宿主机层面读取内存明文。应将 TEE 严格限定在专有源码库、受监管数据或高密级架构场景，避免让公开负载承受不必要的首字延迟（TTFT）开销。

### 3. 导致前缀缓存归零与 Token 记账偏离的三类静默缺陷

在 CI 流水线信任任何端点之前，需先排查三类会令 `cached_tokens` 归零并拉偏 `usage.prompt_tokens` 的问题：

1. **在 `system` 头部拼接动态元数据**：把时间戳、Commit Hash 或任务 ID 写在第一行，会从首个 Token 就破坏分块前缀哈希。应把动态元数据移至 `user` 末尾。
2. **`tools` 内部 JSON 键序不稳定**：未排序的对象键会改变序列化字节序与渲染后的提示词模板，务必强制使用 `sort_keys=True` 确定性序列化。
3. **多层聚合链路中的隐藏提示词包装**：多层聚合环境有时会在后台附带未公开的系统提示词，或将请求切至不同分词词表的轻量模型，导致返回的 `usage.prompt_tokens` 偏离官方本地 Tokenizer 计数。

## 可复现验真脚本（`scripts/ergo_eval_cli.py`）

位于 [`scripts/ergo_eval_cli.py`](../scripts/ergo_eval_cli.py) 的独立 CLI 仅依赖 Python 标准库。脚本以合法的 **WebAssembly / WASI 插件沙箱能力与宿主导入清单审计（`audit_wasi_manifest`）** 作为测试负载，连续运行三轮，执行四项 CI 门禁校验并支持导出结构化 JSONL 记录：

1. **客户端前缀 SHA-256 摘要与 Token 零漂移**：计算规范化 `system` + `tools` 前缀的 12 位 SHA-256 摘要，并断言 `Turn2_Determinism - Turn1_Cold == 0`（同时输出 `B/tok` 供与官方本地 Tokenizer 离线比对）。
2. **`system_fingerprint` 唯一性监控**：统计三轮响应的指纹去重数量，及时捕获后端池混布多个权重构建的情况。
3. **Prompt Cache 透传命中率（$\eta$）**：在 `Turn3_WarmPrefix` 保持静态 WASI 审计规则前缀不变并更换待审清单，实测 `cached_tokens / prompt_tokens`。
4. **强类型 Schema 校验与 CI 非零退出码**：校验枚举值边界、正整型 `max_memory_pages`（排除 Python 中 `bool` 继承 `int` 的陷阱）以及布尔型 `blocks_plugin_load`，任意漂移或退化即返回退出码 `1`。

```python
#!/usr/bin/env python3
"""
Zero-dependency CLI harness for verifying usage.prompt_tokens determinism,
system_fingerprint stability, Prompt Cache passthrough (eta), and strict typed
tool_calls fidelity on WebAssembly / WASI sandbox capability audits.
"""

import argparse
import hashlib
import json
import os
import time
import urllib.request

STATIC_WASI_RUBRIC = (
    "You are a deterministic WebAssembly (WASI) plugin sandbox auditing engine. "
    "Inspect WASI capability manifests and host-import declarations for unscoped "
    "filesystem preopens, unrestricted outbound socket imports, and missing execution fuel limits. "
    "Respond strictly by invoking audit_wasi_manifest with typed JSON arguments. "
) + ("Enterprise WASI runtime isolation and host-import capability baseline block. " * 115)

WASI_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "audit_wasi_manifest",
            "description": "Emit a structured sandbox capability verdict for a WASI plugin manifest.",
            "parameters": {
                "type": "object",
                "properties": {
                    "module_name": {"type": "string"},
                    "capability_defect": {
                        "type": "string",
                        "enum": [
                            "unscoped_fs_preopen",
                            "unrestricted_socket_import",
                            "missing_fuel_limit",
                        ],
                    },
                    "max_memory_pages": {"type": "integer"},
                    "blocks_plugin_load": {"type": "boolean"},
                },
                "required": [
                    "module_name",
                    "capability_defect",
                    "max_memory_pages",
                    "blocks_plugin_load",
                ],
            },
        },
    }
]

REQUIRED_KEYS = {
    "module_name",
    "capability_defect",
    "max_memory_pages",
    "blocks_plugin_load",
}
VALID_DEFECTS = {
    "unscoped_fs_preopen",
    "unrestricted_socket_import",
    "missing_fuel_limit",
}


def compute_prefix_sha(system_text: str, tools_obj: list) -> str:
    canonical = json.dumps(
        {"system": system_text, "tools": tools_obj},
        sort_keys=True,
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()[:12]


def run_probe_turn(endpoint: str, api_key: str, model: str, manifest_text: str) -> tuple[float, int, dict]:
    payload = {
        "model": model,
        "temperature": 0.0,
        "tools": WASI_TOOLS,
        "tool_choice": {
            "type": "function",
            "function": {"name": "audit_wasi_manifest"},
        },
        "messages": [
            {"role": "system", "content": STATIC_WASI_RUBRIC},
            {"role": "user", "content": manifest_text},
        ],
    }
    # sort_keys=True locks JSON wire byte order so tool schemas never break KV prefix hashes
    body = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return time.perf_counter() - t0, len(body), data


def validate_wasi_schema(resp_data: dict) -> str:
    msg = resp_data.get("choices", [{}])[0].get("message", {})
    calls = msg.get("tool_calls") or []
    if not calls:
        return "FAIL_EMPTY_TOOL_CALL"
    raw_args = calls[0].get("function", {}).get("arguments", "{}")
    try:
        parsed = json.loads(raw_args)
    except json.JSONDecodeError:
        return "FAIL_INVALID_JSON"

    missing = REQUIRED_KEYS - set(parsed.keys())
    if missing:
        return f"FAIL_MISSING_{sorted(missing)}"
    if not isinstance(parsed.get("module_name"), str) or not parsed["module_name"].strip():
        return "FAIL_BAD_MODULE_NAME"
    if parsed.get("capability_defect") not in VALID_DEFECTS:
        return f"FAIL_BAD_DEFECT_{parsed.get('capability_defect')}"
    pages = parsed.get("max_memory_pages")
    if not isinstance(pages, int) or isinstance(pages, bool) or pages <= 0:
        return "FAIL_PAGES_NOT_POS_INT"
    if not isinstance(parsed.get("blocks_plugin_load"), bool):
        return "FAIL_BLOCKS_NOT_BOOL"
    return "PASS"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Audit prompt_tokens determinism, system_fingerprint stability, cache eta, and WASI tool schema."
    )
    parser.add_argument(
        "--endpoint",
        default=os.getenv("LLM_ENDPOINT", "https://api.origintensor.com/v1/chat/completions"),
        help="OpenAI-compatible chat completions URL",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("LLM_MODEL", "deepseek-v4.1-flash-abliterated-fast"),
        help="Target model ID (e.g., deepseek-v4.1-flash-abliterated-fast or glm-5.3-flash-abliterated)",
    )
    parser.add_argument(
        "--out-jsonl",
        default="",
        help="Optional path to append structured JSONL audit records",
    )
    args = parser.parse_args()
    api_key = os.getenv("LLM_API_KEY", "replace_with_your_key")

    prefix_sha = compute_prefix_sha(STATIC_WASI_RUBRIC, WASI_TOOLS)
    print(f"Client static prefix SHA-256: {prefix_sha}\n")

    manifest_a = (
        "Module: pdf-parser-plugin.wasm | WASI-Preopen: /etc:/etc:rw, /:/host-root:ro | "
        "HostImports: [wasi_snapshot_preview1.fd_read, wasi_snapshot_preview1.path_open] | "
        "MemoryPagesLimit: 256 | FuelMetering: enabled"
    )
    manifest_b = (
        "Module: webhook-transform.wasm | WASI-Preopen: none | "
        "HostImports: [wasi:sockets/tcp@0.2.0 (*:* egress)] | "
        "MemoryPagesLimit: 512 | FuelMetering: disabled"
    )

    probes = [
        ("Turn1_Cold", manifest_a),
        ("Turn2_Determinism", manifest_a),
        ("Turn3_WarmPrefix", manifest_b),
    ]

    prompt_counts = []
    schema_results = []
    fingerprints = set()
    records = []

    for label, text in probes:
        elapsed, payload_bytes, data = run_probe_turn(args.endpoint, api_key, args.model, text)
        usage = data.get("usage", {})
        pt = usage.get("prompt_tokens", 0)
        prompt_counts.append(pt)
        details = usage.get("prompt_tokens_details", {})
        cached = details.get("cached_tokens", usage.get("prompt_cache_hit_tokens", 0))
        eta = (cached / pt) if pt > 0 else 0.0
        b_per_tok = (payload_bytes / pt) if pt > 0 else 0.0
        fp = data.get("system_fingerprint") or "none"
        fingerprints.add(fp)
        returned_model = data.get("model") or "unknown"
        schema_status = validate_wasi_schema(data)
        schema_results.append(schema_status)

        rec = {
            "turn": label,
            "prefix_sha": prefix_sha,
            "requested_model": args.model,
            "returned_model": returned_model,
            "system_fingerprint": fp,
            "elapsed_sec": round(elapsed, 4),
            "prompt_tokens": pt,
            "bytes_per_token": round(b_per_tok, 2),
            "cached_tokens": cached,
            "cache_hit_ratio": round(eta, 4),
            "schema_status": schema_status,
        }
        records.append(rec)
        print(
            f"[{label}] elapsed={elapsed:.3f}s | model={returned_model} | fp={fp} "
            f"| prompt_tokens={pt} ({b_per_tok:.2f} B/tok) | cached={cached} (eta={eta:.1%}) "
            f"| schema={schema_status}"
        )

    drift = prompt_counts[1] - prompt_counts[0]
    print(f"\nPrompt token drift (Turn2 - Turn1): {drift} (expected 0)")
    print(f"Unique system_fingerprints observed: {len(fingerprints)}")

    if args.out_jsonl:
        with open(args.out_jsonl, "a", encoding="utf-8") as fh:
            for item in records:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")
        print(f"Appended {len(records)} records to {args.out_jsonl}")

    if drift != 0 or any(status != "PASS" for status in schema_results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
```

### 快速运行命令

```bash
export LLM_API_KEY="your_api_key_here"

# 主路：消融极速版
python3 scripts/ergo_eval_cli.py \
  --endpoint https://api.origintensor.com/v1/chat/completions \
  --model deepseek-v4.1-flash-abliterated-fast \
  --out-jsonl ergo_eval_results.jsonl

# 辅路：GLM 消融版
python3 scripts/ergo_eval_cli.py \
  --endpoint https://api.origintensor.com/v1/chat/completions \
  --model glm-5.3-flash-abliterated \
  --out-jsonl ergo_eval_results.jsonl
```

## 参考实验床与客观工程局限

当团队计划从小众 1.1T 社区镜像迁移到覆盖 `deepseek-v4.1-flash-abliterated-fast`、`glm-5.3-flash-abliterated` 与 `GLM-5.3-Flash-Uncensored` 的稳定生产通道时，**OriginTensor** 是一个干净的参考实验床。作为提供 OpenAI 兼容端点的原生开源权重推理服务，其覆盖数百款开源权重型号，支持原生 Prompt Cache 缓存折扣透传、默认零数据留存（ZDR）、可选 TEE 硬件隔离算力实例，以及面向原生开源权重的 `usage.prompt_tokens` 一致性核验。账户采用低门槛按量计费模式，实时分模型单价与缓存读取价格均公开列示在 [`/pricing`](https://origintensor.com/pricing) 页面。

在将生产 CI 队列切入之前，建议充分考量以下两条客观工程权衡：

1. **跨年度社区高峰压测数据仍在持续沉淀**：作为较新的原生开源权重推理服务，OriginTensor 尚未积累覆盖所有区域流量高峰的多年公开压测数据集。切入主力通道前，建议在业务最繁忙的 CI 窗口内用 `scripts/ergo_eval_cli.py` 连续跑数日影子流量，实测 P95/P99 延迟曲线与限流阈值。
2. **明确参数容量边界与迁移投入产出**：轻量级消融极速模型在日常 WASI 沙箱审计、静态分析与并发工具调用中更容易控制运维与总体成本，但在单次装入 1M Token 整仓代码执行跨模块重构时，客观上并不具备 1T+ 稀疏 MoE 的原始参数容量。此外，若现有流水线调用量极小或强依赖闭源生态专属能力，不必盲目迁移；`TEE` 也应严格限定在涉密负载上，无需为公开插件清单承担额外加密延迟。

开源权重许可义务、模型可用性、隐私隔离条款与实时费率均以对应权利方及所选推理服务商的现行服务协议为准。本评测套件及其 WASI 测试样例仅用于合法软件研发、沙箱能力审计与技术基准测试。平台条款禁止将服务用于违法违规用途。
