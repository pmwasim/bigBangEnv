"""Tests for Phase 6: Span Tracing, Observatory HTTP Edge Cases, and Packaging Hygiene."""

from __future__ import annotations

import json
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from bigbang.observatory import ObservatoryBackend, make_observatory_server
from bigbang.tracing import SpanRecorder


def test_span_recorder_timings_and_error_capture() -> None:
    rec = SpanRecorder(max_spans=20)
    with rec.start_span("root.research", kind="research", attrs={"model": "qwen2.5:7b"}) as parent:
        time.sleep(0.005)
        with rec.start_span("child.eyes", kind="tool", parent_id=parent.span_id, trace_id=parent.trace_id):
            time.sleep(0.002)

    try:
        with rec.start_span("failing.step", kind="ops"):
            raise RuntimeError("simulated fault")
    except RuntimeError:
        pass

    s = rec.summary()
    assert s["total_spans"] == 3
    assert s["errors"] == 1
    assert s["avg_ms"] > 0.0
    assert s["by_kind"] == {"research": 1, "tool": 1, "ops": 1}
    assert any(sp["parent_id"] == parent.span_id for sp in s["recent"])


def test_observatory_traces_and_http_edge_cases() -> None:
    b = ObservatoryBackend(demo=True)
    srv = make_observatory_server(b, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        # Trigger research pulse -> creates trace span
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/pulse",
            data=json.dumps({"zone": "hub", "kind": "research", "spark": "Inspect tracing"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as r:
            assert json.loads(r.read().decode())["ok"] is True

        # Fetch traces pulse
        req_t = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/pulse",
            data=json.dumps({"zone": "hub", "kind": "traces", "spark": "recent"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_t, timeout=5) as rt:
            tr = json.loads(rt.read().decode())
        assert tr["ok"] is True
        assert tr["trace_spans"]["total_spans"] >= 1

        # HTTP edge case: unknown POST path -> 404
        req_404 = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/unknown",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req_404, timeout=5)
            raise AssertionError("Expected 404")
        except urllib.error.HTTPError as exc:
            assert exc.code == 404

        # HTTP edge case: malformed JSON -> 400
        req_bad = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/pulse",
            data=b"{not-json",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req_bad, timeout=5)
            raise AssertionError("Expected 400")
        except urllib.error.HTTPError as exc:
            assert exc.code == 400
    finally:
        srv.shutdown()
        srv.server_close()
        b.memory.close()


def test_warp_setup_script_syntax_and_package_files() -> None:
    repo = Path(__file__).resolve().parents[1]
    script = repo / "deploy" / "setup-warp-tunnel.sh"
    assert script.is_file()
    proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    assert "qloudihub.com" not in script.read_text(encoding="utf-8")
    assert (repo / "src" / "bigbang" / "web" / "assets" / "being_rig.glb").is_file()
    assert (repo / "src" / "bigbang" / "web" / "vendor" / "three" / "three.module.js").is_file()
