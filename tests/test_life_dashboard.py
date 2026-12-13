"""The Cloudflare life dashboard Worker: OIDC-only ingest and escaped output (ADR-0037)."""

import shutil
import subprocess
from pathlib import Path

import pytest

TEST = Path(__file__).resolve().parents[1] / "deploy" / "cloudflare" / "life-dashboard" / "worker.test.mjs"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_life_dashboard_worker():
    out = subprocess.run(["node", str(TEST)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "ok" in out.stdout
