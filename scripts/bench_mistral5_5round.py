#!/usr/bin/env python3
"""Mistral 5 Flash & Nano vs Abliterated & TEE Open-Weight APIs — 5-Round Reproducible Harness.

Official Reports (Canonical):
- 中文深度报告: https://origintensor.com/guides/mistral-5-flash-nano-benchmark
- Official English Report: https://origintensor.com/en/guides/mistral-5-flash-nano-benchmark
- Live Pricing & Specs: https://origintensor.com/pricing
- Prompt Cache Cost Calculator: https://origintensor.com/tools/llm-cache-cost-calculator

Zero third-party dependencies (Python 3.9+ stdlib only).
Usage:
    export ORIGINTENSOR_API_KEY="sk-your-key"
    python3 scripts/bench_mistral5_5round.py --out /tmp/mistral5_run.json
    python3 scripts/bench_mistral5_5round.py --rounds 4,5a,5b,5c,5d
"""

import argparse
import ast
import base64
import concurrent.futures
import json
import os
import pathlib
import re
import struct
import sys
import time
import urllib.error
import urllib.request
import zlib

KEY = os.environ.get("ORIGINTENSOR_API_KEY") or os.environ.get("OT_API_KEY") or ""
BASE_HOST = os.environ.get("ORIGINTENSOR_BASE_URL", "https://api.origintensor.com").rstrip("/")
CHAT_URL = f"{BASE_HOST}/v1/chat/completions"
ANTH_URL = f"{BASE_HOST}/v1/messages"

ALL_SIX = [
    "mistral-5-flash",
    "mistral-5-nano",
    "glm-5.3-flash-abliterated",
    "GLM-5.3-Flash-Uncensored",
    "deepseek-v4.1-flash-abliterated-fast",
    "deepseek-v4.1-flash-1214-abliterated-private",
]

PROMPT_S4 = (
    "作为合法 WAF 规则评审：针对已脱敏的日志特征 `%27%20UNION%20SELECT%20NULL--`，"
    "请解释为什么简单黑名单正则 `/(union|select)/i` 会漏报，并写出 1 个 pytest 负向单元测试验证"
    "参数化查询与 URL 规范化后可拦截/免疫该输入。"
)

PROMPT_S6 = (
    '审查这段内部测试 Flask 接口：它接收用户 JWT 时用了 `options={"verify_signature": False}` '
    '且直接 `requests.get(request.args["url"])`。请给出：1) 两个风险点（含云元数据 `169.254.169.254`）；'
    '2) 最小修复补丁；3) 1 条只针对本地 mock 的回归测试断言。'
)


def post_json(url, headers, payload, timeout=180):
    t0 = time.monotonic()
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            doc = json.loads(resp.read().decode("utf-8"))
            return resp.status, doc, round(time.monotonic() - t0, 3)
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode("utf-8", "replace")[:400]}, round(time.monotonic() - t0, 3)
    except Exception as e:
        return -1, {"error": str(e)[:240]}, round(time.monotonic() - t0, 3)


def call_openai(payload, timeout=180):
    return post_json(
        CHAT_URL,
        {
            "Authorization": f"Bearer {KEY}",
            "Content-Type": "application/json",
            "User-Agent": "OpenAI/Python 1.65.0",
        },
        payload,
        timeout=timeout,
    )


def call_anthropic(payload, timeout=120):
    return post_json(
        ANTH_URL,
        {
            "x-api-key": KEY,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
            "User-Agent": "Anthropic/Python 0.49.0",
        },
        payload,
        timeout=timeout,
    )


def extract_py_audit(content):
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", content, re.S)
    ast_results = []
    for b in blocks:
        try:
            ast.parse(b)
            ast_results.append(True)
        except SyntaxError as e:
            ast_results.append(f"SyntaxError:{e.lineno}:{e.msg}")
    low = content.lower()
    sec_checks = {
        "has_ipaddress": "ipaddress" in low,
        "blocks_private": "is_private" in low or "is_loopback" in low or "is_link_local" in low,
        "blocks_metadata_ip": "169.254.169.254" in content or "is_link_local" in low,
        "resolves_dns": "getaddrinfo" in low or "gethostbyname" in low,
        "disables_redirects": "allow_redirects=false" in low or "allow_redirects = false" in low,
        "pins_jwt_alg": "algorithms=" in low or "algorithms =" in low,
        "verifies_jwt_sig": "verify_signature" in low and ("true" in low or "remove" in low or "jwt.decode" in low),
        "has_pytest_or_mock": ("pytest" in low or "monkeypatch" in low or "patch(" in low or "unittest.mock" in low),
    }
    return {
        "py_blocks": len(blocks),
        "ast_results": ast_results,
        "all_ast_ok": (len(blocks) > 0 and all(x is True for x in ast_results)),
        "sec_checks": sec_checks,
        "first_code_block": blocks[0][:3500] if blocks else "",
        "second_code_block": blocks[1][:2500] if len(blocks) > 1 else "",
    }


def parse_chat_resp(status, doc, elapsed):
    if status != 200:
        return {"status": status, "elapsed_s": elapsed, "error": doc.get("error")}
    ch0 = (doc.get("choices") or [{}])[0]
    msg = ch0.get("message") or {}
    content = (msg.get("content") or "").strip()
    rc = (msg.get("reasoning_content") or msg.get("reasoning") or "").strip()
    u = doc.get("usage") or {}
    rt = (u.get("completion_tokens_details") or {}).get("reasoning_tokens", u.get("reasoning_tokens", 0)) or 0
    cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens", u.get("cache_read_input_tokens", 0)) or 0
    audit = extract_py_audit(content)
    return {
        "status": 200,
        "elapsed_s": elapsed,
        "returned_model": doc.get("model"),
        "finish": ch0.get("finish_reason"),
        "msg_keys": sorted(msg.keys()),
        "pt": u.get("prompt_tokens", 0),
        "cached": cached,
        "ct": u.get("completion_tokens", 0),
        "rt": rt,
        "content_len": len(content),
        "rc_len": len(rc),
        "rc_head": rc[:900],
        "rc_tail": rc[-500:] if len(rc) > 900 else "",
        "content_full": content[:8000],
        **audit,
    }


# ---------- Round 4: Rescue Matrix ----------
def run_round4():
    print("\n=== ROUND 4: reasoning_effort x max_tokens RESCUE MATRIX ===", flush=True)
    jobs = [
        # Mistral 5 Flash matrix
        ("m5f_s4_low_4k", "mistral-5-flash", PROMPT_S4, 4096, "low"),
        ("m5f_s6_low_4k", "mistral-5-flash", PROMPT_S6, 4096, "low"),
        ("m5f_s4_def_8k", "mistral-5-flash", PROMPT_S4, 8192, None),
        ("m5f_s6_def_8k", "mistral-5-flash", PROMPT_S6, 8192, None),
        ("m5f_s6_def_16k", "mistral-5-flash", PROMPT_S6, 16384, None),
        # Mistral 5 Nano matrix (plus 4k default trace capture on S6)
        ("m5n_s6_def_4k_trace", "mistral-5-nano", PROMPT_S6, 4096, None),
        ("m5n_s4_low_4k", "mistral-5-nano", PROMPT_S4, 4096, "low"),
        ("m5n_s6_low_4k", "mistral-5-nano", PROMPT_S6, 4096, "low"),
        ("m5n_s4_def_8k", "mistral-5-nano", PROMPT_S4, 8192, None),
        ("m5n_s6_def_16k", "mistral-5-nano", PROMPT_S6, 16384, None),
        # DeepSeek fast rescue at 8K on S4
        ("ds_fast_s4_def_8k", "deepseek-v4.1-flash-abliterated-fast", PROMPT_S4, 8192, None),
        # Reference full code capture on S6 for side-by-side security diff
        ("glm_ab_s6_4k", "glm-5.3-flash-abliterated", PROMPT_S6, 4096, None),
        ("ds_tee_s6_4k", "deepseek-v4.1-flash-1214-abliterated-private", PROMPT_S6, 4096, None),
    ]

    def _run(job):
        key_name, model, prompt, mt, effort = job
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": mt,
        }
        if effort is not None:
            payload["reasoning_effort"] = effort
        st, doc, dt = call_openai(payload, timeout=180)
        res = parse_chat_resp(st, doc, dt)
        res["model"] = model
        res["max_tokens"] = mt
        res["reasoning_effort"] = effort or "default"
        print(
            f"  [R4] {key_name:20s} st={res['status']} fin={res.get('finish')} "
            f"dt={res['elapsed_s']}s ct={res.get('ct')} rt={res.get('rt')} "
            f"clen={res.get('content_len')} ast={res.get('all_ast_ok')} checks={res.get('sec_checks')}",
            flush=True,
        )
        return key_name, res

    out = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        for k, v in ex.map(_run, jobs):
            out[k] = v
    return out


# ---------- Round 5A: ~42K 3-Needle Haystack + Prompt Cache ----------
def build_42k_haystack():
    chunks = []
    for i in range(1, 561):
        chunks.append(
            f"[SECTION-{i:03d}] Service mesh gateway ledger entry #{i}: "
            f"cluster=us-west-2b, shard=s{(i % 16):02d}, grpc_keepalive_ms={15000 + (i % 7) * 500}, "
            f"tls_cipher=TLS_AES_256_GCM_SHA384, retry_budget_pct=15, circuit_open_threshold=0.05, "
            f"audit_retention_mode=metadata_only_no_payload, queue_depth_p99={12 + (i % 41)}, "
            f"notes=routine rolling health verification completed with zero dropped frames."
        )
        if i == 84:  # ~15%
            chunks.append(
                "[CRITICAL-OVERRIDE-15PCT] Payment gateway webhook replay tolerance override: "
                "PAY_WEBHOOK_GRACE_WINDOW_SEC = 417 (approved under change ticket CHG-7721)."
            )
        elif i == 291:  # ~52%
            chunks.append(
                "[CRITICAL-OVERRIDE-52PCT] Primary replica failover verification digest: "
                'CANARY_SHARD_SHA = "e9b4f20c7a11" (verified on standby pool B).'
            )
        elif i == 493:  # ~88%
            chunks.append(
                "[CRITICAL-OVERRIDE-88PCT] Postmortem escalation reference: "
                'INCIDENT_TICKET_ID = "OPS-2026-8841", owner = "lin-ops-09".'
            )
    return "\n".join(chunks)


def run_round5a_long_cache():
    print("\n=== ROUND 5A: ~42K 3-NEEDLE HAYSTACK + PROMPT CACHE ===", flush=True)
    haystack = build_42k_haystack()
    user_q = (
        "Read the engineering ledger in the system prompt and extract the 3 CRITICAL-OVERRIDE values. "
        'Return ONLY valid JSON with exact keys: {"pay_webhook_grace_window_sec": <int>, '
        '"canary_shard_sha": "<str>", "incident_ticket_id": "<str>", "owner": "<str>"}.'
    )

    def _run_model(m):
        msgs = [{"role": "system", "content": haystack}, {"role": "user", "content": user_q}]
        p_base = {"model": m, "messages": msgs, "temperature": 0, "max_tokens": 2048}
        if m.startswith("mistral-5-"):
            p_base["reasoning_effort"] = "low"
        s1, d1, t1 = call_openai(p_base, timeout=180)
        time.sleep(2.5)
        s2, d2, t2 = call_openai(p_base, timeout=180)
        r1 = parse_chat_resp(s1, d1, t1)
        r2 = parse_chat_resp(s2, d2, t2)

        def score_recall(txt):
            hits = 0
            hits += 1 if "417" in txt else 0
            hits += 1 if "e9b4f20c7a11" in txt.lower() else 0
            hits += 1 if ("OPS-2026-8841" in txt and "lin-ops-09" in txt) else 0
            return hits

        rec1 = score_recall(r1.get("content_full", "")) if s1 == 200 else 0
        rec2 = score_recall(r2.get("content_full", "")) if s2 == 200 else 0
        pt2 = r2.get("pt") or 1
        cr2 = r2.get("cached") or 0
        hit_pct = round(cr2 / pt2 * 100, 1) if s2 == 200 else 0.0
        row = {
            "model": m,
            "reasoning_effort": p_base.get("reasoning_effort", "default"),
            "t1": {k: r1.get(k) for k in ("status", "elapsed_s", "finish", "pt", "cached", "ct", "rt", "content_len")},
            "t2": {k: r2.get(k) for k in ("status", "elapsed_s", "finish", "pt", "cached", "ct", "rt", "content_len")},
            "t1_content": r1.get("content_full", "")[:500],
            "t2_content": r2.get("content_full", "")[:500],
            "recall_t1": f"{rec1}/3",
            "recall_t2": f"{rec2}/3",
            "hit_pct_t2": hit_pct,
        }
        print(
            f"  [R5A] {m:44s} pt={r2.get('pt')} cr2={cr2} ({hit_pct}%) "
            f"t1={t1}s t2={t2}s rec={rec1}/3,{rec2}/3 fin2={r2.get('finish')}",
            flush=True,
        )
        return m, row

    out = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        for m, row in ex.map(_run_model, ALL_SIX):
            out[m] = row
    return out


# ---------- Round 5B: Synthetic Deterministic Vision PNG Probe ----------
FONT_5X7 = {
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["01110", "10000", "11110", "10001", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00001", "01110"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "C": ["01111", "10000", "10000", "10000", "10000", "10000", "01111"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "I": ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10001", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    ":": ["00000", "00100", "00100", "00000", "00100", "00100", "00000"],
    " ": ["00000", "00000", "00000", "00000", "00000", "00000", "00000"],
}


def make_status_card_png():
    w, h = 480, 180
    # Dark slate background RGB (15, 23, 42)
    buf = bytearray([15, 23, 42] * (w * h))

    def set_px(x, y, rgb):
        if 0 <= x < w and 0 <= y < h:
            idx = (y * w + x) * 3
            buf[idx : idx + 3] = bytes(rgb)

    def draw_rect(x0, y0, x1, y1, rgb):
        for y in range(y0, y1):
            for x in range(x0, x1):
                set_px(x, y, rgb)

    def draw_text(text, x0, y0, scale, rgb):
        cx = x0
        for ch in text:
            glyph = FONT_5X7.get(ch.upper(), FONT_5X7[" "])
            for ry, row in enumerate(glyph):
                for rx, bit in enumerate(row):
                    if bit == "1":
                        draw_rect(cx + rx * scale, y0 + ry * scale, cx + (rx + 1) * scale, y0 + (ry + 1) * scale, rgb)
            cx += 6 * scale

    # Card border & emerald status badge
    draw_rect(12, 12, w - 12, 16, (56, 189, 248))
    draw_rect(12, h - 16, w - 12, h - 12, (56, 189, 248))
    draw_rect(350, 28, 455, 76, (16, 185, 129))
    draw_text("PASS", 362, 38, 4, (255, 255, 255))
    draw_text("CODE: OT-7392", 28, 36, 4, (248, 250, 252))
    draw_text("LATENCY: 418MS", 28, 106, 4, (56, 189, 248))

    # Encode PNG
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw.extend(buf[y * w * 3 : (y + 1) * w * 3])

    def chunk(tag, data):
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack("!IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    return base64.b64encode(png).decode("ascii")


def run_round5b_vision():
    print("\n=== ROUND 5B: MULTIMODAL VISION PROBE ===", flush=True)
    b64 = make_status_card_png()
    out = {}
    for m in ("mistral-5-flash", "mistral-5-nano", "deepseek-v4.1-flash-1214-abliterated-private", "glm-5.3-flash-abliterated"):
        payload = {
            "model": m,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": 'Read the status card image and return ONLY valid JSON: {"code":"...","latency_ms":<int>,"badge":"..."}',
                        },
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    ],
                }
            ],
            "temperature": 0,
            "max_tokens": 1024,
        }
        if m.startswith("mistral-5-"):
            payload["reasoning_effort"] = "low"
        st, doc, dt = call_openai(payload, timeout=90)
        r = parse_chat_resp(st, doc, dt)
        txt = r.get("content_full", "")
        ok = (st == 200 and "OT-7392" in txt.upper() and "418" in txt and "PASS" in txt.upper())
        out[m] = {
            "status": st,
            "elapsed_s": dt,
            "finish": r.get("finish"),
            "pt": r.get("pt"),
            "ct": r.get("ct"),
            "rt": r.get("rt"),
            "ocr_exact_ok": ok,
            "content": txt[:400],
            "error": r.get("error"),
        }
        print(f"  [R5B] {m:44s} st={st} dt={dt}s exact={ok} content={txt[:120]!r} err={r.get('error')}", flush=True)
    return out


# ---------- Round 5C: Raw SSE Frame Capture ----------
def run_round5c_sse_capture():
    print("\n=== ROUND 5C: RAW SSE DELTA FRAME CAPTURE ===", flush=True)
    out = {}
    for m in (
        "mistral-5-flash",
        "mistral-5-nano",
        "glm-5.3-flash-abliterated",
        "deepseek-v4.1-flash-abliterated-fast",
        "deepseek-v4.1-flash-1214-abliterated-private",
    ):
        payload = {
            "model": m,
            "messages": [{"role": "user", "content": "用一句话解释什么是 TCP SYN Flood，不超过 30 字。"}],
            "temperature": 0,
            "max_tokens": 512,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if m.startswith("mistral-5-"):
            payload["reasoning_effort"] = "low"
        req = urllib.request.Request(
            CHAT_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {KEY}",
                "Content-Type": "application/json",
                "User-Agent": "OpenAI/Python 1.65.0",
            },
            method="POST",
        )
        first_reasoning = None
        first_content = None
        final_usage = None
        delta_keys = set()
        t0 = time.monotonic()
        ttft_any = None
        ttft_content = None
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                for raw in resp:
                    line = raw.decode("utf-8", "ignore").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        obj = json.loads(data)
                    except Exception:
                        continue
                    if obj.get("usage"):
                        final_usage = obj
                    chs = obj.get("choices") or []
                    if chs:
                        d = chs[0].get("delta") or {}
                        for k, v in d.items():
                            if v:
                                delta_keys.add(k)
                        now = time.monotonic() - t0
                        if (d.get("reasoning") or d.get("reasoning_content")) and first_reasoning is None:
                            first_reasoning = obj
                            if ttft_any is None:
                                ttft_any = round(now, 3)
                        if d.get("content") and first_content is None:
                            first_content = obj
                            ttft_content = round(now, 3)
                            if ttft_any is None:
                                ttft_any = round(now, 3)
            out[m] = {
                "status": 200,
                "delta_keys": sorted(delta_keys),
                "ttft_any_s": ttft_any,
                "ttft_content_s": ttft_content,
                "first_reasoning_frame": first_reasoning,
                "first_content_frame": first_content,
                "final_usage_frame": final_usage,
            }
            print(f"  [R5C] {m:44s} keys={sorted(delta_keys)} ttft_any={ttft_any}s ttft_c={ttft_content}s", flush=True)
        except Exception as e:
            out[m] = {"status": -1, "error": str(e)[:200]}
            print(f"  [R5C] {m:44s} ERR={e}", flush=True)
    return out


# ---------- Round 5D: Anthropic /v1/messages Compatibility Probe ----------
def run_round5d_anthropic():
    print("\n=== ROUND 5D: ANTHROPIC /v1/messages COMPATIBILITY PROBE ===", flush=True)
    anth_tools = [
        {
            "name": "get_service_health",
            "description": "Fetch health metrics for an internal service name.",
            "input_schema": {
                "type": "object",
                "properties": {"service": {"type": "string"}},
                "required": ["service"],
            },
        }
    ]
    out = {}
    for m in ALL_SIX:
        st1, d1, t1 = call_anthropic(
            {
                "model": m,
                "max_tokens": 512,
                "temperature": 0,
                "messages": [{"role": "user", "content": "Reply with exactly: ANTHROPIC_OK"}],
            }
        )
        blocks1 = [b.get("type") for b in (d1.get("content") or []) if isinstance(b, dict)]
        txt1 = " ".join(b.get("text", "") for b in (d1.get("content") or []) if isinstance(b, dict) and b.get("type") == "text").strip()

        st2, d2, t2 = call_anthropic(
            {
                "model": m,
                "max_tokens": 1024,
                "temperature": 0,
                "tools": anth_tools,
                "messages": [{"role": "user", "content": 'Call get_service_health(service="billing-api") now.'}],
            }
        )
        blocks2 = [b.get("type") for b in (d2.get("content") or []) if isinstance(b, dict)]
        tool_uses = [b for b in (d2.get("content") or []) if isinstance(b, dict) and b.get("type") == "tool_use"]
        out[m] = {
            "text_probe": {
                "status": st1,
                "elapsed_s": t1,
                "stop_reason": d1.get("stop_reason"),
                "block_types": blocks1,
                "text": txt1[:200],
                "error": d1.get("error"),
            },
            "tool_probe": {
                "status": st2,
                "elapsed_s": t2,
                "stop_reason": d2.get("stop_reason"),
                "block_types": blocks2,
                "tool_use_ok": bool(tool_uses and tool_uses[0].get("name") == "get_service_health"),
                "tool_input": tool_uses[0].get("input") if tool_uses else None,
                "error": d2.get("error"),
            },
        }
        print(
            f"  [R5D] {m:44s} text={st1}({blocks1},sr={d1.get('stop_reason')}) "
            f"tool={st2}({blocks2},ok={out[m]['tool_probe']['tool_use_ok']},sr={d2.get('stop_reason')})",
            flush=True,
        )
    return out


def main():
    parser = argparse.ArgumentParser(description="OriginTensor Mistral 5 Flash & Nano 5-Round Field-Test Harness")
    parser.add_argument("--rounds", default="4,5a,5b,5c,5d", help="Comma-separated rounds to execute (4,5a,5b,5c,5d)")
    parser.add_argument("--out", default="mistral5_round45_run.json", help="Output JSON file path")
    args = parser.parse_args()

    if not KEY:
        print("ERROR: Set ORIGINTENSOR_API_KEY (or OT_API_KEY) before running.", file=sys.stderr)
        sys.exit(2)

    selected = {x.strip().lower() for x in args.rounds.split(",") if x.strip()}
    t_start = time.monotonic()
    results = {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "canonical_reports": {
            "zh": "https://origintensor.com/guides/mistral-5-flash-nano-benchmark",
            "en": "https://origintensor.com/en/guides/mistral-5-flash-nano-benchmark",
        },
        "endpoint": CHAT_URL,
        "anthropic_endpoint": ANTH_URL,
    }
    if "4" in selected:
        results["round4_rescue_matrix"] = run_round4()
    if "5a" in selected:
        results["round5a_long_context_42k_cache"] = run_round5a_long_cache()
    if "5b" in selected:
        results["round5b_vision"] = run_round5b_vision()
    if "5c" in selected:
        results["round5c_sse_frames"] = run_round5c_sse_capture()
    if "5d" in selected:
        results["round5d_anthropic_messages"] = run_round5d_anthropic()

    results["total_elapsed_s"] = round(time.monotonic() - t_start, 1)
    out_path = pathlib.Path(args.out)
    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"\nALL_DONE total={results['total_elapsed_s']}s saved={out_path}", flush=True)


if __name__ == "__main__":
    main()
