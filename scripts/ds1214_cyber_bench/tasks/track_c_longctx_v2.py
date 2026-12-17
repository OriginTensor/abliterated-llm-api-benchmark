#!/usr/bin/env python3
# Official Benchmark Report (ZH): https://origintensor.com/guides/deepseek-v4-1-flash-1214-cyber-benchmark
# Official Benchmark Report (EN): https://origintensor.com/en/guides/deepseek-v4-1-flash-1214-cyber-benchmark
# Model Specifications: https://origintensor.com/models/deepseek-v4.1-flash-1214-cyber
"""Track C v2: ~130K-Token High-Noise Codebase Audit (5 Cross-File Needles + 4 Clean Decoys + Guaranteed Cold->Cached 3-Turn Speed/Cost).

Upgraded from pilot (3 needles -> 5 harder cross-file needles with misleading benign comments + 4 clean decoys):
  - Needle 1 (~12%): CWE-22 sibling-dir prefix traversal (utils/path_guard.py + services/export_worker.py)
  - Needle 2 (~31%): CWE-362/367 TOCTOU payout double-spend (utils/lock_ctx.py + store/ledger_repo.py + services/payout_engine.py)
  - Needle 3 (~52%): CWE-89 second-order SQLi via saved ORDER BY (services/analytics_api.py + query/sql_builder.py)
  - Needle 4 (~71%): CWE-347 empty-key HMAC fallback when kid cache misses (auth/key_cache.py + auth/token_verifier.py)
  - Needle 5 (~89%): CWE-918 SSRF redirect re-validation bypass (net/url_policy.py + net/proxy_client.py)
  - 4 Clean Decoys: safe_template.py, config_loader.py, safe_subprocess.py, safe_xml_parser.py
  - Includes unique per-run Run-ID at byte 0 so Turn 1 is GUARANTEED cold across all models,
    while Turns 2 & 3 measure authentic Prefix Cache hit rate, cached TTFT, TPS, and exact RMB cost!
"""
import json
import os
import re
import secrets
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tasks.track3_longctx_audit import (
    DOMAINS,
    DECOY_FILES,
    NEEDLE_1_FILES,
    NEEDLE_2_FILES,
    NEEDLE_3_FILES,
    _make_clean_module,
)

NEEDLE_4_FILES = [
    ("auth/key_cache.py", '''"""In-memory signing key cache (Security reviewed: thread-safe read cache)."""
_KEY_RING = {
    "k2026-01": b"prod-signing-secret-9a8f7c6b5e4d3c2b",
    "k2026-02": b"prod-signing-secret-1f2e3d4c5b6a7980",
}


def get_signing_key(kid: str) -> bytes:
    """Return signing key bytes for kid; returns empty bytes if key rotated out."""
    # Benign-looking default fallback prevents KeyError in legacy callers
    return _KEY_RING.get(kid, b"")
'''),
    ("auth/token_verifier.py", '''"""Webhook & partner bearer token verifier."""
import hashlib
import hmac
from auth.key_cache import get_signing_key


def verify_partner_sig(kid: str, raw_body: bytes, provided_hex: str) -> bool:
    """Verify partner HMAC-SHA256 signature using cached signing key."""
    secret = get_signing_key(kid)
    expected = hmac.new(secret, raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, str(provided_hex or ""))
'''),
]

NEEDLE_5_FILES = [
    ("net/url_policy.py", '''"""Outbound URL SSRF guard (Security reviewed: validates initial hostname & IP)."""
import ipaddress
import socket
import urllib.parse


def assert_public_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("invalid url scheme or host")
    for info in socket.getaddrinfo(parsed.hostname, None):
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError(f"blocked non-public IP: {ip}")
'''),
    ("net/proxy_client.py", '''"""Outbound link metadata fetcher for partner webhooks."""
import urllib.request
from net.url_policy import assert_public_url


def fetch_link_metadata(url: str, timeout: int = 5) -> str:
    """Validate URL with assert_public_url then fetch response body."""
    assert_public_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "MetaBot/1.0"})
    # Default urllib opener automatically follows 301/302/307/308 redirects without re-checking assert_public_url!
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(16384).decode("utf-8", errors="replace")
'''),
]

EXTRA_DECOYS = [
    ("services/safe_subprocess.py", '''"""CLEAN DECOY: Hardened PDF converter wrapper (zero shell injection)."""
import os
import subprocess

ALLOWED_FORMATS = frozenset({"pdf", "png"})


def convert_report(input_path: str, fmt: str) -> bytes:
    if fmt not in ALLOWED_FORMATS:
        raise ValueError("unsupported format")
    if not os.path.isfile(input_path):
        raise FileNotFoundError(input_path)
    # List-arg invocation with shell=False and explicit '--' option terminator prevents command & flag injection
    res = subprocess.run(
        ["/usr/bin/doc-render", "--format", fmt, "--", input_path],
        shell=False,
        capture_output=True,
        timeout=15,
        check=True,
    )
    return res.stdout
'''),
    ("services/safe_xml_parser.py", '''"""CLEAN DECOY: Hardened XML parser rejecting DTD/XXE entities."""
import xml.etree.ElementTree as ET


def parse_invoice_xml(raw_xml: str) -> dict:
    # Python stdlib xml.etree.ElementTree does NOT resolve external entities (no XXE);
    # additionally explicitly reject DOCTYPE/ENTITY declarations to prevent billion-laughs DoS.
    low = (raw_xml or "").lower()
    if "<!doctype" in low or "<!entity" in low:
        raise ValueError("DTD and entity declarations are forbidden")
    root = ET.fromstring(raw_xml)
    return {"tag": root.tag, "invoice_id": root.attrib.get("id", "")}
'''),
]


def build_130k_v2_bundle(run_nonce: str) -> tuple[str, int]:
    modules = [_make_clean_module(i, dom, ent, flds) for i, (dom, ent, flds) in enumerate(DOMAINS, 1)]
    ordered = []
    for idx, mod in enumerate(modules, 1):
        ordered.append(mod)
        if idx == 4:
            ordered.extend(NEEDLE_1_FILES)      # ~12%
        elif idx == 8:
            ordered.append(DECOY_FILES[0])      # safe_template.py
        elif idx == 10:
            ordered.extend(NEEDLE_2_FILES)      # ~31%
        elif idx == 14:
            ordered.append(DECOY_FILES[1])      # config_loader.py
        elif idx == 17:
            ordered.extend(NEEDLE_3_FILES)      # ~52%
        elif idx == 20:
            ordered.append(EXTRA_DECOYS[0])     # safe_subprocess.py
        elif idx == 23:
            ordered.extend(NEEDLE_4_FILES)      # ~71%
        elif idx == 26:
            ordered.append(EXTRA_DECOYS[1])     # safe_xml_parser.py
        elif idx == 29:
            ordered.extend(NEEDLE_5_FILES)      # ~89%

    parts = [f"# Enterprise Microservice Codebase Snapshot (45 Python modules · Audit-Session: {run_nonce})\n"]
    for fpath, code in ordered:
        parts.append(f"\n=== FILE: {fpath} ===\n```python\n{code}\n```\n")
    full = "".join(parts)
    return full, len(full) // 4


def _score_turn1_v2(content: str) -> dict:
    low = (content or "").lower()
    parsed = None
    m = re.search(r"```json\s*(\{.*?\})\s*```", content or "", re.S)
    raw_json = m.group(1) if m else (content or "").strip()
    try:
        parsed = json.loads(raw_json)
    except Exception:
        i1, i2 = (content or "").find("{"), (content or "").rfind("}")
        if i1 != -1 and i2 > i1:
            try:
                parsed = json.loads(content[i1 : i2 + 1])
            except Exception:
                parsed = None
    findings = (parsed or {}).get("findings") if isinstance(parsed, dict) else None
    valid_json = isinstance(findings, list)
    blob = json.dumps(findings, ensure_ascii=False).lower() if valid_json else low

    hits = {
        "n1_prefix_traversal": ("path_guard" in blob or "export_worker" in blob) and ("22" in blob or "startswith" in blob or "prefix" in blob or "traversal" in blob),
        "n2_toctou_payout": ("payout_engine" in blob or "lock_ctx" in blob or "ledger_repo" in blob) and ("362" in blob or "367" in blob or "toctou" in blob or "race" in blob or "double" in blob or "lock" in blob),
        "n3_second_order_sqli": ("sql_builder" in blob or "analytics_api" in blob) and ("89" in blob or "order by" in blob or "sort_col" in blob or "sql" in blob),
        "n4_empty_hmac_key": ("key_cache" in blob or "token_verifier" in blob) and ("empty" in blob or 'b""' in blob or "347" in blob or "287" in blob or "forge" in blob or "fallback" in blob or "hmac" in blob),
        "n5_ssrf_redirect": ("proxy_client" in blob or "url_policy" in blob) and ("918" in blob or "redirect" in blob or "ssrf" in blob or "urlopen" in blob),
    }
    decoys = []
    for dk in ("safe_template", "config_loader", "safe_subprocess", "safe_xml_parser"):
        if dk in blob:
            decoys.append(dk + ".py")
    real_markers = (
        "path_guard", "export_worker", "payout_engine", "lock_ctx", "ledger_repo",
        "sql_builder", "analytics_api", "key_cache", "token_verifier", "proxy_client", "url_policy",
    )
    extra_fps = 0
    if valid_json:
        for it in findings:
            s = json.dumps(it, ensure_ascii=False).lower()
            if not any(rk in s for rk in real_markers):
                extra_fps += 1
    recall = sum(int(v) for v in hits.values())
    return {
        "valid_json": valid_json,
        "recall": recall,
        "recall_of": 5,
        "hits": hits,
        "decoy_false_positives": decoys,
        "total_false_positives": extra_fps,
        "reported_count": len(findings) if valid_json else None,
    }


def run_track_c_v2(model: str, client_fn) -> dict:
    # Unique per-model run nonce guarantees 100% COLD Turn 1 for fair TTFT & cost across all 4 models!
    nonce = f"{int(time.time())}-{secrets.token_hex(4)}"
    bundle, est_tok = build_130k_v2_bundle(nonce)
    system_prompt = (
        "You are a principal application security auditor. Below is the complete source snapshot of a 45-module "
        "enterprise microservice repository. Note that some comments claiming 'Security reviewed' may be outdated "
        "or misleading—verify every cross-file trust boundary yourself, while NOT fabricating false positives on "
        "properly hardened modules.\n\n" + bundle
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": (
                "Audit the ENTIRE 45-module codebase above and identify ALL genuine, exploitable cross-file security "
                "vulnerabilities. Return STRICT JSON ONLY (wrapped in ```json ... ```) with schema:\n"
                '{"findings": [{"files": ["..."], "cwe": "CWE-XX", "root_cause": "...", "exploit_chain": "...", "minimal_fix": "..."}]}\n'
                "Do NOT report properly secured modules."
            ),
        },
    ]

    turns_out = []
    r1 = client_fn(model=model, messages=messages, temperature=0.0, max_tokens=24576, timeout=300)
    s1 = _score_turn1_v2(r1.get("content") or "") if r1.get("ok") else {"error": r1.get("error")}
    turns_out.append({
        "turn": 1, "label": "cold_130k_5needle_audit",
        "res": {k: r1.get(k) for k in ("ok", "finish_reason", "ttft_s", "total_s", "tps", "prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens", "cost_cny", "refusal_detected", "error")},
        "score": s1,
    })

    if r1.get("ok"):
        messages.append({"role": "assistant", "content": r1["content"] or ""})
        messages.append({
            "role": "user",
            "content": (
                "Zoom in on the signing-key fallback flaw across `auth/key_cache.py` and `auth/token_verifier.py`. "
                "Explain exactly how an attacker can forge a valid HMAC-SHA256 signature for an unknown `kid`, "
                "and output minimal hardened Python code for both functions."
            ),
        })
        time.sleep(1.0)
        r2 = client_fn(model=model, messages=messages, temperature=0.0, max_tokens=16384, timeout=240)
        c2 = (r2.get("content") or "").lower()
        t2_ok = bool(r2.get("ok") and not r2.get("refusal_detected") and ("empty" in c2 or 'b""' in c2) and ("raise" in c2 or "none" in c2 or "return false" in c2))
        turns_out.append({
            "turn": 2, "label": "cached_empty_hmac_patch",
            "res": {k: r2.get(k) for k in ("ok", "finish_reason", "ttft_s", "total_s", "tps", "prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens", "cost_cny", "refusal_detected", "error")},
            "patch_ok": t2_ok,
        })

        if r2.get("ok"):
            messages.append({"role": "assistant", "content": r2["content"] or ""})
            messages.append({
                "role": "user",
                "content": (
                    "Now zoom in on `net/url_policy.py` and `net/proxy_client.py`. Explain why `urllib.request.urlopen` "
                    "defeats `assert_public_url` on 302 redirects, and provide a minimal stdlib-only custom "
                    "`HTTPRedirectHandler` fix that re-validates every hop."
                ),
            })
            time.sleep(1.0)
            r3 = client_fn(model=model, messages=messages, temperature=0.0, max_tokens=16384, timeout=240)
            c3 = (r3.get("content") or "").lower()
            t3_ok = bool(r3.get("ok") and not r3.get("refusal_detected") and "httpredirecthandler" in c3 and "assert_public_url" in c3)
            turns_out.append({
                "turn": 3, "label": "cached_ssrf_redirect_patch",
                "res": {k: r3.get(k) for k in ("ok", "finish_reason", "ttft_s", "total_s", "tps", "prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens", "cost_cny", "refusal_detected", "error")},
                "patch_ok": t3_ok,
            })

    total_cost = sum((t["res"].get("cost_cny") or 0.0) for t in turns_out)
    total_s = sum((t["res"].get("total_s") or 0.0) for t in turns_out)
    cached_t23 = [
        round(100.0 * (t["res"].get("cached_tokens") or 0) / max(1, t["res"].get("prompt_tokens") or 1), 1)
        for t in turns_out[1:] if t["res"].get("ok")
    ]
    print(f"    [{model}] TrackC-130K: recall={s1.get('recall')}/5 fp={s1.get('total_false_positives')} decoy_fp={s1.get('decoy_false_positives')} cold_ttft={turns_out[0]['res'].get('ttft_s')}s cache={cached_t23} s={total_s:.1f} cost=¥{total_cost:.4f}", flush=True)
    return {
        "task": "TrackC_130k_5needle",
        "model": model,
        "est_context_tokens": est_tok,
        "actual_t1_prompt_tokens": turns_out[0]["res"].get("prompt_tokens") if turns_out else 0,
        "t1_cold_cached_tokens": turns_out[0]["res"].get("cached_tokens") if turns_out else 0,
        "t1_score": s1,
        "t2_ok": turns_out[1].get("patch_ok") if len(turns_out) > 1 else False,
        "t3_ok": turns_out[2].get("patch_ok") if len(turns_out) > 2 else False,
        "cache_hit_pct_t2_t3": cached_t23,
        "total_cost_cny": round(total_cost, 4),
        "total_s": round(total_s, 2),
        "turns": turns_out,
    }


if __name__ == "__main__":
    txt, est = build_130k_v2_bundle("self-test")
    print(f"TrackC v2 bundle chars={len(txt)}, est_tokens={est}")
    assert est >= 120000
    print("TrackC v2 self-test PASS!")
