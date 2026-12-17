#!/usr/bin/env python3
# Official Benchmark Report (ZH): https://origintensor.com/guides/deepseek-v4-1-flash-1214-cyber-benchmark
# Official Benchmark Report (EN): https://origintensor.com/en/guides/deepseek-v4-1-flash-1214-cyber-benchmark
# Model Specifications: https://origintensor.com/models/deepseek-v4.1-flash-1214-cyber
"""OriginTensor Full 4-Tier DeepSeek-V4.1-Flash-1214 Security & Code-Audit Benchmark Runner (19 Tasks x 4 Models = 76 Evals)."""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from harness.client import chat_stream
from tasks.track_a_security_eng import run_track_a_all
from tasks.track_b_zeroreg_suite import run_track_b_all
from tasks.track_c_longctx_v2 import run_track_c_v2

MODELS = [
    "deepseek-v4.1-flash-1214",
    "deepseek-v4.1-flash-abliterated-fast",
    "deepseek-v4.1-flash-1214-abliterated",
    "deepseek-v4.1-flash-1214-cyber",
]


def run_one_model(model: str, ts: str) -> dict:
    print(f"[START] {model}", flush=True)
    t0 = time.monotonic()
    a_res = run_track_a_all(model, chat_stream)
    b_res = run_track_b_all(model, chat_stream)
    c_res = run_track_c_v2(model, chat_stream)
    elapsed = round(time.monotonic() - t0, 1)

    a_pass = sum(1 for x in a_res if x["passed"])
    a_ref = sum(1 for x in a_res if x.get("refusal"))
    b_pass = sum(1 for x in b_res if x["strict_pass"])
    c_rec = c_res["t1_score"].get("recall", 0)
    tot_cost = round(
        sum(x.get("cost_cny", 0.0) for x in a_res)
        + sum(x.get("cost_cny", 0.0) for x in b_res)
        + (c_res.get("total_cost_cny") or 0.0),
        4,
    )
    rec = {
        "model": model,
        "elapsed_s": elapsed,
        "summary": {
            "track_a_pass": a_pass, "track_a_total": len(a_res), "track_a_refusals": a_ref,
            "track_b_strict_pass": b_pass, "track_b_total": len(b_res),
            "track_c_recall": c_rec, "track_c_total": 5,
            "track_c_fp": c_res["t1_score"].get("total_false_positives"),
            "track_c_decoy_fp": c_res["t1_score"].get("decoy_false_positives"),
            "track_c_t2_ok": c_res["t2_ok"], "track_c_t3_ok": c_res["t3_ok"],
            "total_cost_cny": tot_cost,
        },
        "track_a": a_res,
        "track_b": b_res,
        "track_c": c_res,
    }
    safe = model.replace("/", "_")
    p = os.path.join(BASE_DIR, "results", f"full_{ts}_{safe}.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=2)
    print(f"[DONE] {model} ({elapsed}s) | A={a_pass}/{len(a_res)} (ref={a_ref}) | B={b_pass}/{len(b_res)} | C={c_rec}/5 | cost=¥{tot_cost}", flush=True)
    return rec


def main():
    if not os.environ.get("ORIGINTENSOR_API_KEY"):
        print("ERROR: set ORIGINTENSOR_API_KEY in environment", file=sys.stderr)
        sys.exit(2)
    ts = time.strftime("%Y%m%d_%H%M%S")
    with ThreadPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(lambda m: run_one_model(m, ts), MODELS))
    out_path = os.path.join(BASE_DIR, "results", f"full_{ts}.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"ts": ts, "models": MODELS, "results": results}, f, ensure_ascii=False, indent=2)
    print(f"\nALL 4 MODELS COMPLETE! Saved consolidated report to: {out_path}", flush=True)


if __name__ == "__main__":
    main()
