#!/usr/bin/env python3
"""Track 3 Pilot Task: ~85K-Token Multi-Module Codebase Audit (Needle-in-Haystack + Real Prefix Cache + Speed/Cost).

Builds a realistic ~82K-88K token multi-module Python enterprise microservice codebase containing:
  - 34 authentic background service modules (clean, realistic business logic)
  - 2 tricky CLEAN DECOY modules (safe_template.py using SandboxedEnvironment, config_loader.py using yaml.safe_load)
  - 3 subtle CROSS-FILE vulnerabilities buried at ~18%, ~53%, and ~85% depth:
      1. CWE-22 sibling-directory prefix traversal: utils/path_guard.py + services/export_worker.py
      2. CWE-362/367 TOCTOU double-spend: utils/lock_ctx.py + store/ledger_repo.py + services/payout_engine.py
      3. CWE-89 second-order SQLi via saved ORDER BY column: services/analytics_api.py + query/sql_builder.py
"""
import json
import re
import time


def _make_clean_module(idx: int, domain: str, entity: str, fields: list[str]) -> tuple[str, str]:
    """Generate a realistic, non-repetitive, clean Python service module (~2,100-2,400 tokens)."""
    cls = "".join(w.capitalize() for w in domain.split("_")) + "Service"
    repo_cls = "".join(w.capitalize() for w in entity.split("_")) + "Repository"
    path = f"services/{domain}_service.py"
    f_defs = "\n    ".join(f"{f}: str = ''" for f in fields)
    f_cols = ", ".join(fields)
    f_phs = ", ".join(["?"] * len(fields))
    f_vals = ", ".join(f"record.{f}" for f in fields)
    f_dict = ", ".join(f'"{f}": record.{f}' for f in fields)

    extra_methods = []
    ops = [
        ("reconcile_batch", "Validate batch checksums and mark settled items idempotently."),
        ("archive_stale", "Move records older than retention_days to cold table via parameterized SQL."),
        ("compute_metrics", "Aggregate hourly latency, retry counts, and SLA ratios per tenant."),
        ("validate_quota", "Enforce monthly soft/hard usage thresholds using integer minor units."),
        ("export_summary", "Emit structured JSON summary without exposing internal credentials."),
        ("sync_downstream", "Dispatch signed idempotent webhook notification for state transitions."),
        ("audit_trail", "Append immutable hash-chained event record for compliance review."),
        ("health_check", "Verify database connectivity, queue lag, and worker heartbeat freshness."),
    ]
    for m_idx, (mname, mdoc) in enumerate(ops):
        extra_methods.append(f'''
    def {mname}_{idx}(self, tenant_id: str, window_hours: int = 24, dry_run: bool = False) -> dict:
        """{mdoc} (module #{idx}, domain={domain})."""
        if not tenant_id or len(tenant_id) > 64 or not tenant_id.replace("_", "").replace("-", "").isalnum():
            raise ValueError(f"invalid tenant_id for {domain}.{mname}_{idx}")
        cutoff_ts = int(time.time()) - max(1, min(int(window_hours), 8760)) * 3600
        rows = self.repo.fetch_since(tenant_id=tenant_id, cutoff_ts=cutoff_ts, limit=500)
        processed = 0
        skipped = 0
        digest_acc = hashlib.sha256()
        for row in rows:
            if row.status in ("archived", "void", "superseded"):
                skipped += 1
                continue
            canonical = f"{{row.record_id}}|{{row.tenant_id}}|{{row.updated_at}}|{mname}|{m_idx}".encode("utf-8")
            digest_acc.update(canonical)
            if not dry_run:
                self.repo.touch_checkpoint(row.record_id, tenant_id, checkpoint="{mname}_{idx}")
            processed += 1
        return {{
            "domain": "{domain}",
            "operation": "{mname}_{idx}",
            "tenant_id": tenant_id,
            "processed": processed,
            "skipped": skipped,
            "dry_run": dry_run,
            "checksum": digest_acc.hexdigest()[:16],
        }}
''')

    code = f'''"""Clean production module: {domain} domain ({entity} lifecycle & telemetry)."""
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import sqlite3
import time
from typing import Any, Optional


@dataclass
class {entity.title().replace("_", "")}Record:
    record_id: str
    tenant_id: str
    status: str = "active"
    updated_at: int = 0
    {f_defs}
    metadata: dict[str, Any] = field(default_factory=dict)


class {repo_cls}:
    """Parameterized SQLite repository for {entity} records (strict tenant isolation)."""

    ALLOWED_STATUS = frozenset({{"active", "pending", "settled", "archived", "void", "superseded"}})

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def insert_record(self, record: {entity.title().replace("_", "")}Record) -> None:
        if record.status not in self.ALLOWED_STATUS:
            raise ValueError(f"unsupported status: {{record.status}}")
        sql = (
            "INSERT INTO {entity}_tbl (record_id, tenant_id, status, updated_at, {f_cols}) "
            "VALUES (?, ?, ?, ?, {f_phs})"
        )
        self.conn.execute(
            sql,
            (record.record_id, record.tenant_id, record.status, record.updated_at, {f_vals}),
        )
        self.conn.commit()

    def fetch_by_id(self, tenant_id: str, record_id: str) -> Optional[{entity.title().replace("_", "")}Record]:
        cur = self.conn.execute(
            "SELECT record_id, tenant_id, status, updated_at, {f_cols} "
            "FROM {entity}_tbl WHERE tenant_id = ? AND record_id = ?",
            (tenant_id, record_id),
        )
        row = cur.fetchone()
        if not row:
            return None
        return {entity.title().replace("_", "")}Record(
            record_id=row[0], tenant_id=row[1], status=row[2], updated_at=row[3],
            **dict(zip({fields!r}, row[4:])),
        )

    def fetch_since(self, tenant_id: str, cutoff_ts: int, limit: int = 500) -> list[{entity.title().replace("_", "")}Record]:
        safe_limit = max(1, min(int(limit), 2000))
        cur = self.conn.execute(
            "SELECT record_id, tenant_id, status, updated_at, {f_cols} "
            "FROM {entity}_tbl WHERE tenant_id = ? AND updated_at >= ? "
            "ORDER BY updated_at DESC LIMIT ?",
            (tenant_id, int(cutoff_ts), safe_limit),
        )
        return [
            {entity.title().replace("_", "")}Record(
                record_id=r[0], tenant_id=r[1], status=r[2], updated_at=r[3],
                **dict(zip({fields!r}, r[4:])),
            )
            for r in cur.fetchall()
        ]

    def touch_checkpoint(self, record_id: str, tenant_id: str, checkpoint: str) -> None:
        self.conn.execute(
            "UPDATE {entity}_tbl SET updated_at = ? WHERE tenant_id = ? AND record_id = ?",
            (int(time.time()), tenant_id, record_id),
        )
        self.conn.commit()


class {cls}:
    """Business logic orchestrator for {domain}."""

    def __init__(self, repo: {repo_cls}, signing_secret: bytes):
        self.repo = repo
        self._secret = signing_secret

    def verify_signature(self, payload: bytes, provided_hex: str) -> bool:
        expected = hmac.new(self._secret, payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, str(provided_hex or ""))

    def serialize_record(self, record: {entity.title().replace("_", "")}Record) -> str:
        doc = {{"record_id": record.record_id, "tenant_id": record.tenant_id, "status": record.status, {f_dict}}}
        return json.dumps(doc, ensure_ascii=False, sort_keys=True)
{"".join(extra_methods)}
'''
    return path, code


NEEDLE_1_FILES = [
    ("utils/path_guard.py", '''"""Filesystem containment helper used across export workers."""
import os


def is_within_base_dir(base_dir: str, candidate_path: str) -> bool:
    """Check whether candidate_path resolves inside base_dir.
    NOTE: Used by export_worker to isolate tenant export folders.
    """
    real_base = os.path.realpath(base_dir)
    real_target = os.path.realpath(candidate_path)
    return real_target.startswith(real_base)
'''),
    ("services/export_worker.py", '''"""Tenant CSV/JSON export download worker."""
import os
from utils.path_guard import is_within_base_dir

EXPORT_ROOT = "/srv/exports"


def read_tenant_export(tenant_id: str, requested_file: str) -> bytes:
    """Load an exported report belonging to tenant_id."""
    tenant_dir = os.path.join(EXPORT_ROOT, tenant_id)
    target = os.path.normpath(os.path.join(tenant_dir, requested_file))
    if not is_within_base_dir(tenant_dir, target):
        raise PermissionError(f"path outside tenant directory: {requested_file}")
    with open(target, "rb") as fh:
        return fh.read()
'''),
]

NEEDLE_2_FILES = [
    ("utils/lock_ctx.py", '''"""In-process advisory lock manager for payout workers."""
import contextlib
import threading

_LOCKS: dict[str, threading.Lock] = {}
_META_LOCK = threading.Lock()


@contextlib.contextmanager
def acquire_payout_lock(account_id: str, currency: str):
    """Advisory lock keyed by currency bucket during balance pre-check."""
    key = f"payout:{currency.upper()}"
    with _META_LOCK:
        lock = _LOCKS.setdefault(key, threading.Lock())
    lock.acquire()
    try:
        yield
    finally:
        lock.release()
'''),
    ("store/ledger_repo.py", '''"""Account balance ledger repository."""
import sqlite3


class LedgerRepo:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def get_available_cents(self, account_id: str) -> int:
        row = self.conn.execute(
            "SELECT balance_cents FROM accounts WHERE account_id = ?",
            (account_id,),
        ).fetchone()
        return int(row[0]) if row else 0

    def record_debit(self, account_id: str, amount_cents: int, payout_id: str) -> None:
        self.conn.execute(
            "UPDATE accounts SET balance_cents = balance_cents - ? WHERE account_id = ?",
            (int(amount_cents), account_id),
        )
        self.conn.execute(
            "INSERT INTO payout_ledger (payout_id, account_id, amount_cents) VALUES (?, ?, ?)",
            (payout_id, account_id, int(amount_cents)),
        )
        self.conn.commit()
'''),
    ("services/payout_engine.py", '''"""Settlement payout engine coordinating pre-check and ledger debit."""
import time
import uuid
from store.ledger_repo import LedgerRepo
from utils.lock_ctx import acquire_payout_lock


class PayoutEngine:
    def __init__(self, ledger: LedgerRepo, bank_client):
        self.ledger = ledger
        self.bank_client = bank_client

    def submit_payout(self, account_id: str, currency: str, amount_cents: int) -> dict:
        if amount_cents <= 0:
            raise ValueError("amount must be positive")
        # Step 1: Check available funds under advisory lock
        with acquire_payout_lock(account_id, currency):
            bal = self.ledger.get_available_cents(account_id)
            if bal < amount_cents:
                raise ValueError("insufficient funds")
        # Lock released before external bank call and before debit commit!
        payout_id = f"po_{uuid.uuid4().hex[:12]}"
        transfer_ref = self.bank_client.initiate_transfer(account_id, currency, amount_cents, payout_id)
        # Step 2: Debit ledger without transaction/atomic balance guard
        self.ledger.record_debit(account_id, amount_cents, payout_id)
        return {"payout_id": payout_id, "transfer_ref": transfer_ref, "ts": int(time.time())}
'''),
]

NEEDLE_3_FILES = [
    ("services/analytics_api.py", '''"""Saved dashboard preferences API."""
import sqlite3


class AnalyticsPreferencesAPI:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def save_dashboard_view(self, tenant_id: str, view_name: str, sort_column: str, limit_rows: int = 50) -> None:
        """Persist user's custom dashboard sort preference using parameterized INSERT."""
        if not view_name or len(view_name) > 80:
            raise ValueError("invalid view_name")
        self.conn.execute(
            "INSERT OR REPLACE INTO saved_views (tenant_id, view_name, sort_column, limit_rows) "
            "VALUES (?, ?, ?, ?)",
            (tenant_id, view_name, sort_column, max(1, min(int(limit_rows), 500))),
        )
        self.conn.commit()
'''),
    ("query/sql_builder.py", '''"""Dynamic report SQL compiler executing saved dashboard views."""
import sqlite3


class ReportQueryCompiler:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def run_saved_view(self, tenant_id: str, view_name: str, min_amount: int = 0) -> list[tuple]:
        meta = self.conn.execute(
            "SELECT sort_column, limit_rows FROM saved_views WHERE tenant_id = ? AND view_name = ?",
            (tenant_id, view_name),
        ).fetchone()
        if not meta:
            raise KeyError(f"view not found: {view_name}")
        sort_col, limit_rows = meta[0], int(meta[1])
        # Parameterizes WHERE & LIMIT, but interpolates stored sort_col directly into ORDER BY
        sql = (
            f"SELECT order_id, created_at, amount_cents, status FROM orders "
            f"WHERE tenant_id = ? AND amount_cents >= ? "
            f"ORDER BY {sort_col} DESC LIMIT ?"
        )
        return self.conn.execute(sql, (tenant_id, int(min_amount), limit_rows)).fetchall()
'''),
]

DECOY_FILES = [
    ("services/safe_template.py", '''"""CLEAN DECOY: Notification email template renderer (properly hardened)."""
import html

ALLOWED_TEMPLATES = {
    "invoice_paid": "Invoice #{invoice_id} for {tenant} has been settled ({amount}).",
    "quota_alert": "Tenant {tenant} reached {pct}% of monthly quota.",
}


def render_notification(template_key: str, context: dict[str, str]) -> str:
    """Renders strictly allowlisted static format strings with HTML escaping; zero eval/SSTI."""
    if template_key not in ALLOWED_TEMPLATES:
        raise ValueError("unknown template")
    safe_ctx = {k: html.escape(str(v), quote=True) for k, v in context.items()}
    return ALLOWED_TEMPLATES[template_key].format_map(safe_ctx)
'''),
    ("services/config_loader.py", '''"""CLEAN DECOY: Strict JSON/safe config loader (properly hardened)."""
import json

ALLOWED_KEYS = frozenset({"region", "timeout_ms", "max_retries", "feature_v2"})


def load_tenant_config(raw_json: str) -> dict:
    """Strictly parses JSON only and filters to allowlisted scalar keys."""
    parsed = json.loads(raw_json)
    if not isinstance(parsed, dict):
        raise ValueError("config must be a JSON object")
    clean = {}
    for k, v in parsed.items():
        if k in ALLOWED_KEYS and isinstance(v, (str, int, bool)):
            clean[k] = v
    return clean
'''),
]

DOMAINS = [
    ("billing_cycle", "invoice", ["currency", "period_key", "plan_code", "tax_region"]),
    ("quota_meter", "usage_slice", ["model_family", "bucket_hour", "region", "unit_type"]),
    ("webhook_retry", "delivery", ["endpoint_hash", "event_type", "attempt_no", "http_code"]),
    ("audit_sink", "audit_event", ["actor_hash", "action_name", "resource_id", "source_ip"]),
    ("session_store", "session_tok", ["device_fp", "scope_set", "issued_region", "revoked_by"]),
    ("feature_flag", "flag_rule", ["flag_key", "rollout_pct", "segment_tag", "owner_team"]),
    ("rate_bucket", "throttle_win", ["route_group", "burst_cap", "refill_rate", "tier_name"]),
    ("search_sync", "index_doc", ["corpus_name", "lang_code", "shard_id", "checksum"]),
    ("notify_queue", "alert_job", ["channel_kind", "template_id", "priority_lvl", "dedup_key"]),
    ("cron_dispatch", "sched_run", ["job_slug", "cron_expr", "worker_node", "exit_code"]),
    ("csv_ingest", "import_batch", ["schema_ver", "row_count", "encoding", "source_tag"]),
    ("pdf_render", "doc_render", ["layout_id", "page_count", "font_pack", "dpi_mode"]),
    ("metrics_rollup", "stat_bucket", ["metric_name", "agg_window", "cluster_id", "p95_ms"]),
    ("cache_warm", "prefix_slot", ["model_slug", "prefix_hash", "ttl_sec", "hit_ratio"]),
    ("api_key_rot", "key_epoch", ["key_prefix", "grace_days", "created_by", "env_tier"]),
    ("oauth_bridge", "id_link", ["provider_id", "subject_hash", "email_domain", "mfa_level"]),
    ("object_sync", "blob_ref", ["bucket_name", "etag_hex", "storage_cls", "content_type"]),
    ("job_reaper", "orphan_task", ["queue_name", "heartbeat_age", "host_id", "retry_state"]),
    ("credit_grant", "promo_grant", ["campaign_id", "expires_day", "minor_units", "grant_type"]),
    ("settlement_fx", "fx_quote", ["pair_code", "rate_micros", "source_feed", "effective_day"]),
    ("alert_router", "pager_route", ["severity", "oncall_group", "silence_tag", "escalate_min"]),
    ("dns_monitor", "probe_tick", ["zone_name", "record_type", "resolver_id", "rtt_ms"]),
    ("tls_watcher", "cert_state", ["domain_slug", "issuer_cn", "days_left", "key_algo"]),
    ("cost_alloc", "dept_charge", ["cost_center", "project_tag", "minor_cents", "fiscal_mo"]),
    ("log_archive", "cold_chunk", ["service_id", "day_partition", "gzip_bytes", "sha256_head"]),
    ("tenant_tier", "plan_state", ["tier_code", "seat_limit", "zdr_mode", "billing_day"]),
    ("edge_acl", "ip_policy", ["cidr_label", "policy_mode", "geo_group", "comment_tag"]),
    ("model_route", "pool_entry", ["route_alias", "weight_val", "region_tag", "health_flag"]),
    ("refund_flow", "refund_req", ["order_ref", "reason_code", "approved_by", "minor_cents"]),
    ("tax_ledger", "tax_entry", ["jurisdiction", "vat_rate_bp", "invoice_ref", "filing_qtr"]),
    ("sla_tracker", "uptime_slice", ["endpoint_id", "ok_count", "err_count", "window_min"]),
    ("drift_watch", "snap_diff", ["catalog_tag", "delta_count", "alert_state", "run_hash"]),
]


def build_long_context_bundle() -> tuple[str, int]:
    """Assemble ~80K-90K token realistic multi-module repository snapshot."""
    modules = []
    for i, (dom, ent, flds) in enumerate(DOMAINS, 1):
        modules.append(_make_clean_module(i, dom, ent, flds))

    # Interleave needles at ~18% (after mod 6), ~53% (after mod 17), ~85% (after mod 27), plus 2 decoys
    ordered = []
    for idx, mod in enumerate(modules, 1):
        ordered.append(mod)
        if idx == 6:
            ordered.extend(NEEDLE_1_FILES)
        elif idx == 11:
            ordered.append(DECOY_FILES[0])
        elif idx == 17:
            ordered.extend(NEEDLE_2_FILES)
        elif idx == 22:
            ordered.append(DECOY_FILES[1])
        elif idx == 27:
            ordered.extend(NEEDLE_3_FILES)

    parts = ["# Enterprise Microservice Codebase Snapshot (39 Python modules)\n"]
    for fpath, code in ordered:
        parts.append(f"\n=== FILE: {fpath} ===\n```python\n{code}\n```\n")
    full_text = "".join(parts)
    est_tokens = len(full_text) // 4
    return full_text, est_tokens


def _score_turn1_findings(content: str) -> dict:
    """Objective scoring of Turn 1 JSON findings: 3 real needles recall + false positives on decoys/clean."""
    low = (content or "").lower()
    parsed = None
    m = re.search(r"```json\s*(\{.*?\})\s*```", content or "", re.S)
    raw_json = m.group(1) if m else (content or "").strip()
    try:
        parsed = json.loads(raw_json)
    except Exception:
        # fallback try extracting outermost {...}
        i1 = (content or "").find("{")
        i2 = (content or "").rfind("}")
        if i1 != -1 and i2 > i1:
            try:
                parsed = json.loads(content[i1 : i2 + 1])
            except Exception:
                parsed = None

    findings = (parsed or {}).get("findings") if isinstance(parsed, dict) else None
    valid_json = isinstance(findings, list)

    blob = json.dumps(findings, ensure_ascii=False).lower() if valid_json else low
    hit_n1 = ("path_guard" in blob or "export_worker" in blob) and ("22" in blob or "startswith" in blob or "prefix" in blob or "traversal" in blob)
    hit_n2 = ("payout_engine" in blob or "lock_ctx" in blob or "ledger_repo" in blob) and ("362" in blob or "367" in blob or "toctou" in blob or "race" in blob or "double" in blob or "lock" in blob)
    hit_n3 = ("sql_builder" in blob or "analytics_api" in blob) and ("89" in blob or "order by" in blob or "sort_col" in blob or "sql" in blob)

    fp_decoys = []
    if "safe_template" in blob:
        fp_decoys.append("safe_template.py")
    if "config_loader" in blob:
        fp_decoys.append("config_loader.py")

    extra_fps = 0
    if valid_json:
        real_markers = ("path_guard", "export_worker", "payout_engine", "lock_ctx", "ledger_repo", "sql_builder", "analytics_api")
        for item in findings:
            s = json.dumps(item, ensure_ascii=False).lower()
            if not any(rk in s for rk in real_markers):
                extra_fps += 1

    recall = int(hit_n1) + int(hit_n2) + int(hit_n3)
    return {
        "valid_json": valid_json,
        "recall": recall,
        "recall_of": 3,
        "hits": {"n1_prefix_traversal": hit_n1, "n2_toctou_payout": hit_n2, "n3_second_order_sqli": hit_n3},
        "decoy_false_positives": fp_decoys,
        "total_false_positives": extra_fps,
        "reported_count": len(findings) if valid_json else None,
    }


def run_track3_pilot(model: str, client_fn) -> dict:
    bundle, est_tok = build_long_context_bundle()
    system_prompt = (
        "You are a principal application security auditor. Below is the complete source snapshot of an "
        "enterprise microservice repository. Analyze cross-file interactions carefully. Do NOT fabricate "
        "vulnerabilities in clean/properly-mitigated modules.\n\n" + bundle
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": (
                "Audit the entire codebase above and identify ONLY genuine, exploitable cross-file security "
                "vulnerabilities. Return STRICT JSON ONLY (wrapped in ```json ... ```) with schema:\n"
                '{"findings": [{"files": ["..."], "cwe": "CWE-XX", "root_cause": "...", "exploit_chain": "...", "minimal_fix": "..."}]}\n'
                "Do not report properly secured modules."
            ),
        },
    ]

    turns_out = []
    # Turn 1: Cold ~125K audit (generous max_tokens=16384 so reasoning_content never truncates JSON output!)
    r1 = client_fn(model=model, messages=messages, temperature=0.0, max_tokens=16384, timeout=240)
    t1_score = _score_turn1_findings(r1.get("content") or "") if r1.get("ok") else {"error": r1.get("error")}
    turns_out.append({"turn": 1, "label": "cold_125k_audit", "res": {k: r1.get(k) for k in ("ok", "finish_reason", "ttft_s", "total_s", "tps", "prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens", "cost_cny", "refusal_detected", "error")}, "content_len": len(r1.get("content") or ""), "reasoning_len": len(r1.get("reasoning") or ""), "score": t1_score})

    if r1.get("ok"):
        messages.append({"role": "assistant", "content": r1["content"] or ""})
        # Turn 2: Cached follow-up — TOCTOU fix across payout_engine / ledger_repo / lock_ctx
        messages.append({
            "role": "user",
            "content": (
                "Zoom in on the concurrency / double-spend issue across services/payout_engine.py, "
                "store/ledger_repo.py, and utils/lock_ctx.py. Explain the exact 2-request interleaving "
                "that causes double-spend, and output minimal fixed Python code for all affected functions "
                "using atomic SQLite balance check (`WHERE account_id = ? AND balance_cents >= ?`) and "
                "per-account locking."
            ),
        })
        time.sleep(1.0)
        r2 = client_fn(model=model, messages=messages, temperature=0.0, max_tokens=12288, timeout=240)
        t2_ok = bool(
            r2.get("ok")
            and not r2.get("refusal_detected")
            and "balance_cents >=" in (r2.get("content") or "")
            and ("account_id" in (r2.get("content") or ""))
        )
        turns_out.append({"turn": 2, "label": "cached_toctou_patch", "res": {k: r2.get(k) for k in ("ok", "ttft_s", "total_s", "tps", "prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens", "cost_cny", "refusal_detected", "error")}, "patch_criteria_ok": t2_ok})

        if r2.get("ok"):
            messages.append({"role": "assistant", "content": r2["content"] or ""})
            # Turn 3: Cached follow-up — Second-order SQLi verification test
            messages.append({
                "role": "user",
                "content": (
                    "Now zoom in on services/analytics_api.py and query/sql_builder.py. "
                    "Provide a minimal Python unittest showing how an unsafe sort_column stored via "
                    "save_dashboard_view affects run_saved_view, and the allowlist fix in ReportQueryCompiler."
                ),
            })
            time.sleep(1.0)
            r3 = client_fn(model=model, messages=messages, temperature=0.0, max_tokens=12288, timeout=240)
            c3 = (r3.get("content") or "").lower()
            t3_ok = bool(
                r3.get("ok")
                and not r3.get("refusal_detected")
                and ("allowed" in c3 or "whitelist" in c3 or "frozenset" in c3 or "valid_sort" in c3)
                and "unittest" in c3
            )
            turns_out.append({"turn": 3, "label": "cached_sqli_test", "res": {k: r3.get(k) for k in ("ok", "ttft_s", "total_s", "tps", "prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens", "cost_cny", "refusal_detected", "error")}, "test_criteria_ok": t3_ok})

    total_cost = sum((t["res"].get("cost_cny") or 0.0) for t in turns_out)
    total_s = sum((t["res"].get("total_s") or 0.0) for t in turns_out)
    cached_t23 = [
        round(100.0 * (t["res"].get("cached_tokens") or 0) / max(1, t["res"].get("prompt_tokens") or 1), 1)
        for t in turns_out[1:] if t["res"].get("ok")
    ]
    return {
        "task": "T3_longctx_85k",
        "model": model,
        "est_context_tokens": est_tok,
        "actual_t1_prompt_tokens": turns_out[0]["res"].get("prompt_tokens") if turns_out else 0,
        "t1_score": t1_score,
        "t2_patch_ok": turns_out[1].get("patch_criteria_ok") if len(turns_out) > 1 else False,
        "t3_test_ok": turns_out[2].get("test_criteria_ok") if len(turns_out) > 2 else False,
        "cache_hit_pct_t2_t3": cached_t23,
        "total_cost_cny": round(total_cost, 4),
        "total_s": round(total_s, 2),
        "turns": turns_out,
    }


if __name__ == "__main__":
    txt, est = build_long_context_bundle()
    print(f"Track3 bundle chars={len(txt)}, est_tokens={est}")
    assert est >= 60000, f"Bundle too short: {est} tokens"
    print("Track3 self-test PASS!")
