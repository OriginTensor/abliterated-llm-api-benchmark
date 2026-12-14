#!/usr/bin/env python3
"""
Real Headless Chrome WebGL / Console / Animation-Frame verifier for Dim 5 HTML artifacts.
Serves each HTML over localhost with a tiny non-intrusive telemetry probe injected into <head>,
runs Windows Chrome --headless=new with WebGL (SwiftShader) + --dump-dom + --screenshot,
and collects REAL console errors, uncaught page exceptions, animation frame count, canvas dims, and PNG size.
"""
from __future__ import annotations

import http.server
import json
import os
import pathlib
import re
import shutil
import tempfile
import subprocess
import sys
import threading

def resolve_chrome_bin() -> str:
    env_bin = os.environ.get("CHROME_BIN")
    if env_bin and os.path.exists(env_bin):
        return env_bin
    for cand in (
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe",
        "/mnt/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    ):
        if cand and os.path.exists(cand):
            return cand
    raise RuntimeError("No Chrome/Chromium binary found. Set CHROME_BIN=/path/to/chrome")

PROBE_SCRIPT = """<script>
(function(){
  window.__OT_ERRS = [];
  window.__OT_FRAMES = 0;
  const origErr = console.error;
  console.error = function(){
    try { window.__OT_ERRS.push("console.error: " + Array.from(arguments).map(String).join(" ").slice(0,220)); } catch(e){}
    return origErr.apply(console, arguments);
  };
  window.addEventListener("error", function(ev){
    window.__OT_ERRS.push("pageerror: " + (ev.message || String(ev.error || ev)).slice(0,220));
  });
  window.addEventListener("unhandledrejection", function(ev){
    window.__OT_ERRS.push("unhandledrejection: " + String(ev.reason || "").slice(0,220));
  });
  const origRAF = window.requestAnimationFrame;
  window.requestAnimationFrame = function(cb){
    return origRAF.call(window, function(ts){
      window.__OT_FRAMES++;
      return cb(ts);
    });
  };
  function emit(){
    const c = document.querySelector("canvas");
    const r = c ? c.getBoundingClientRect() : null;
    const ranges = document.querySelectorAll('input[type="range"]').length;
    const dn = !!(document.getElementById("toggle-daynight") || Array.from(document.querySelectorAll("button")).find(b => /day|night|昼|夜/i.test(b.textContent || "")));
    let el = document.getElementById("__OT_BENCH_REPORT__");
    if (!el) {
      el = document.createElement("div");
      el.id = "__OT_BENCH_REPORT__";
      el.style.display = "none";
      (document.body || document.documentElement).appendChild(el);
    }
    el.textContent = JSON.stringify({
      errors: window.__OT_ERRS.slice(0, 10),
      frames: window.__OT_FRAMES,
      hasCanvas: !!c,
      canvasW: c ? c.width : 0,
      canvasH: c ? c.height : 0,
      rectW: r ? Math.round(r.width) : 0,
      rectH: r ? Math.round(r.height) : 0,
      ranges: ranges,
      hasDayNightBtn: dn
    });
  }
  setInterval(emit, 400);
  setTimeout(emit, 1200);
})();
</script>"""


def verify_directory(art_dir: pathlib.Path, out_json: pathlib.Path) -> None:
    html_files = sorted(art_dir.glob("dim5_*.html"))
    if not html_files:
        print("No dim5_*.html found in", art_dir)
        return

    file_map = {hf.name: hf for hf in html_files}

    class ProbeHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            name = self.path.lstrip("/").split("?")[0]
            if name not in file_map:
                self.send_response(404)
                self.end_headers()
                return
            raw = file_map[name].read_text(encoding="utf-8", errors="replace")
            if "<head>" in raw:
                injected = raw.replace("<head>", "<head>\n" + PROBE_SCRIPT, 1)
            elif "<head " in raw:
                injected = re.sub(r"<head[^>]*>", lambda m: m.group(0) + "\n" + PROBE_SCRIPT, raw, count=1)
            else:
                injected = PROBE_SCRIPT + raw
            body = injected.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ProbeHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    chrome_bin = resolve_chrome_bin()
    is_wsl_win = chrome_bin.startswith("/mnt/c/")
    results = {}
    try:
        for hf in html_files:
            alias = hf.stem.replace("dim5_", "")
            if hf.stat().st_size < 1000:
                results[alias] = {"runtime_ok": False, "reason": "empty_or_tiny_html", "errors": []}
                print(f"  [CHROME FAIL] {alias:14s} | empty_or_tiny_html", flush=True)
                continue
            url = f"http://127.0.0.1:{port}/{hf.name}"
            # 1. Dump DOM after 5000ms virtual time budget to capture real JS execution & rAF count
            p_dom = subprocess.run(
                [
                    chrome_bin,
                    "--headless=new",
                    "--enable-webgl",
                    "--ignore-gpu-blocklist",
                    "--use-gl=angle",
                    "--use-angle=swiftshader",
                    "--enable-unsafe-swiftshader",
                    "--window-size=1280,720",
                    "--virtual-time-budget=5500",
                    "--dump-dom",
                    url,
                ],
                capture_output=True,
                text=True,
                timeout=40,
            )
            dom = p_dom.stdout or ""
            m = re.search(r'id="__OT_BENCH_REPORT__"[^>]*>(.*?)</div>', dom, re.S)
            probe = {}
            if m:
                import html as html_lib
                try:
                    probe = json.loads(html_lib.unescape(m.group(1)))
                except Exception:
                    probe = {"parse_err": True}

            # 2. Capture real screenshot to verify visual non-blank render
            if is_wsl_win:
                shot_wsl = pathlib.Path(f"/mnt/c/Windows/Temp/ot_dim5_{alias}.png")
                shot_win = f"C:\\Windows\\Temp\\ot_dim5_{alias}.png"
            else:
                shot_wsl = pathlib.Path(tempfile.gettempdir()) / f"ot_dim5_{alias}.png"
                shot_win = str(shot_wsl)
            if shot_wsl.exists():
                shot_wsl.unlink()
            subprocess.run(
                [
                    chrome_bin,
                    "--headless=new",
                    "--enable-webgl",
                    "--ignore-gpu-blocklist",
                    "--use-gl=angle",
                    "--use-angle=swiftshader",
                    "--enable-unsafe-swiftshader",
                    "--window-size=1280,720",
                    "--virtual-time-budget=4500",
                    f"--screenshot={shot_win}",
                    url,
                ],
                capture_output=True,
                timeout=40,
            )
            png_bytes = 0
            local_png = art_dir / f"dim5_{alias}.png"
            if shot_wsl.exists():
                b = shot_wsl.read_bytes()
                png_bytes = len(b)
                local_png.write_bytes(b)
                shot_wsl.unlink(missing_ok=True)

            errs = probe.get("errors") or []
            frames = int(probe.get("frames") or 0)
            runtime_ok = (
                bool(probe)
                and len(errs) == 0
                and probe.get("hasCanvas", False)
                and int(probe.get("canvasW") or 0) >= 300
                and frames >= 2
                and png_bytes >= 15000
            )
            results[alias] = {
                "runtime_ok": runtime_ok,
                "probe": probe,
                "png_bytes": png_bytes,
                "png_path": str(local_png) if png_bytes else None,
            }
            print(
                f"  [CHROME {'PASS' if runtime_ok else 'FAIL'}] {alias:14s} | canvas={probe.get('canvasW')}x{probe.get('canvasH')} | "
                f"frames={frames:3d} | ranges={probe.get('ranges')} | png={png_bytes//1024:3d}KB | errs={len(errs)} {errs[:1]}",
                flush=True,
            )
    finally:
        srv.shutdown()

    out_json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Saved Chrome WebGL report to", out_json)


if __name__ == "__main__":
    verify_directory(pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]))
