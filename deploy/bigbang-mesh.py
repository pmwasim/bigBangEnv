#!/usr/bin/env python3
"""bigbang-mesh: Multi-tier collective Body orchestrator for bigBangEnv on Incus."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SAFE_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")


def _validate_token(value: str, label: str) -> str:
    if not isinstance(value, str) or ".." in value or not _SAFE_TOKEN_RE.fullmatch(value):
        raise ValueError(f"Unsafe {label}: {value!r}")
    return value


def _validate_branch(value: str) -> str:
    if not isinstance(value, str) or ".." in value or not _SAFE_BRANCH_RE.fullmatch(value):
        raise ValueError(f"Unsafe git branch name: {value!r}")
    return value


def _validate_description(value: str) -> str:
    if not isinstance(value, str) or any(ch in value for ch in ("\n", "\r", "\x00")):
        raise ValueError(f"Unsafe systemd unit description: {value!r}")
    return value.strip()


def _escape_systemd_value(value: str) -> str:
    return value.replace("%", "%%")


def run_cmd(cmd: list[str], check: bool = True, capture: bool = True) -> str:
    res = subprocess.run(cmd, stdin=subprocess.DEVNULL, text=True, capture_output=capture, check=check)
    return res.stdout.strip() if capture else ""


def get_incus_containers() -> list[dict[str, Any]]:
    out = run_cmd(["incus", "list", "--format", "json"])
    return json.loads(out) if out else []


def _query_container_status(c: dict[str, Any]) -> tuple[str, str, str, str, str, str, str, str, str]:
    name = c["name"]
    parts = name.split("-", 2)
    tier = parts[1] if len(parts) > 1 else "unknown"
    role = parts[2] if len(parts) > 2 else name

    state = c["status"]
    ipv4 = "-"
    if c.get("state") and c["state"].get("network"):
        for net_name, net in c["state"]["network"].items():
            if net_name != "lo" and net.get("addresses"):
                for addr in net["addresses"]:
                    if addr.get("family") == "inet":
                        ipv4 = addr.get("address", "-")
                        break

    ticks = mode = mass = heat = halted = "-"
    if state == "Running":
        try:
            res = run_cmd([
                "incus", "exec", name, "--",
                "/opt/bigbang/venv/bin/python", "-m", "bigbang", "status", "--state", "/var/lib/bigbang/state"
            ])
            stat = json.loads(res)
            ticks = str(stat.get("tick", 0))
            mode = str(stat.get("operating_mode", "ALERT"))
            phys = stat.get("physics", {})
            mass = str(round(phys.get("gravitational_mass", 1.0), 2))
            heat = str(round(phys.get("entropy", 0.0), 2))
            halted = str(stat.get("halted", False))
        except Exception:
            ticks = mode = mass = heat = halted = "init"

    return (tier, role, state, ipv4, ticks, mode, mass, heat, halted)


def cmd_list(args: argparse.Namespace) -> int:
    containers = get_incus_containers()
    bb_containers = [c for c in containers if c["name"].startswith("bb-")]

    if not bb_containers:
        print("No active bigBangEnv organism environments found.")
        return 0

    print(f"{'TIER':<8} {'BODY':<14} {'STATE':<8} {'IPV4':<14} {'TICKS':<6} {'MODE':<10} {'MASS':<6} {'HEAT':<6} {'HALTED'}")
    print("-" * 86)

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        rows = list(pool.map(_query_container_status, bb_containers))

    for tier, role, state, ipv4, ticks, mode, mass, heat, halted in rows:
        print(f"{tier:<8} {role:<14} {state:<8} {ipv4:<14} {ticks:<6} {mode:<10} {mass:<6} {heat:<6} {halted}")

    return 0


def cmd_spawn_tier(args: argparse.Namespace) -> int:
    tier = _validate_token(args.tier_name, "tier_name")
    net_name = f"bb-net-{tier}"
    subnet = args.subnet

    print(f"[*] Spawning Tier '{tier}' (Subnet: {subnet})...")

    try:
        run_cmd(["incus", "network", "show", net_name])
    except subprocess.CalledProcessError:
        print(f"[+] Creating isolated synaptic bridge: {net_name}...")
        run_cmd([
            "incus", "network", "create", net_name,
            f"ipv4.address={subnet}", "ipv4.nat=true", "ipv6.address=none"
        ])

    members = [_validate_token(m.strip(), "role") for m in args.members.split(",") if m.strip()]
    branch = _validate_branch(getattr(args, "branch", "main"))
    q_branch = shlex.quote(branch)
    for role in members:
        c_name = f"bb-{tier}-{role}"
        q_role = shlex.quote(role)
        print(f"[+] Provisioning 5-organ Body environment: {c_name} (Role: {role})...")

        exists = any(c["name"] == c_name for c in get_incus_containers())
        if not exists:
            run_cmd([
                "incus", "launch", "debian12-base", c_name,
                "--profile", "bigbang-organism",
                "--network", net_name
            ])
            print(f"[+] Waiting for network on {c_name}...")
            run_cmd(["sleep", "3"])

            print(f"[+] Bootstrapping 5-organ Body kernel inside {c_name}...")
            setup_script = f"""
set -euo pipefail
apt-get update -y >/dev/null 2>&1
apt-get install -y --no-install-recommends git python3 python3-venv logrotate >/dev/null 2>&1

useradd --system --shell /usr/sbin/nologin --home-dir /var/lib/bigbang --create-home bigbang || true
mkdir -p /opt/bigbang /var/lib/bigbang/state /var/lib/bigbang/issues /var/log/bigbang /etc/bigbang
touch /var/lib/bigbang/commands.txt
chown -R bigbang:bigbang /var/lib/bigbang /var/log/bigbang

git clone --branch {q_branch} https://github.com/pmwasim/bigBangEnv.git /opt/bigbang/repo >/dev/null 2>&1
python3 -m venv /opt/bigbang/venv
/opt/bigbang/venv/bin/pip install -q --upgrade pip
/opt/bigbang/venv/bin/pip install -q -e "/opt/bigbang/repo[dev]"

cp /opt/bigbang/repo/deploy/bigbang.conf /etc/bigbang/bigbang.conf
ROLE_VALUE={q_role}
sed -i "s/^BIGBANG_ROLE=.*/BIGBANG_ROLE=$ROLE_VALUE/" /etc/bigbang/bigbang.conf
cp /opt/bigbang/repo/deploy/bigbang-prestart.sh /usr/local/bin/bigbang-prestart.sh
chmod +x /usr/local/bin/bigbang-prestart.sh
cp /opt/bigbang/repo/deploy/bigbang-logrotate.conf /etc/logrotate.d/bigbang
cp /opt/bigbang/repo/deploy/bigbang.service /etc/systemd/system/bigbang.service

systemctl daemon-reload
systemctl enable --now bigbang.service
"""
            run_cmd(["incus", "exec", c_name, "--", "bash", "-c", setup_script])
            print(f"[✓] {c_name} (Body role={role}) is active and ticking.")
        else:
            print(f"[i] {c_name} already exists. Skipping.")

    print(f"\n[✓] Tier '{tier}' instantiated across {len(members)} living Body environments.")
    return 0


def _should_backpressure(target_status: dict[str, Any], paused: bool) -> bool:
    """Schmitt-trigger hysteresis: throttle upstream relay when downstream Body is saturated."""
    if target_status.get("halted"):
        return True
    if target_status.get("operating_mode", "ALERT") in ("LOCKDOWN", "DORMANT"):
        return True
    hormones = target_status.get("hormones", {})
    fuel = float(hormones.get("fuel", 1.0))
    stress = float(hormones.get("stress", 0.0))
    if paused:
        return not (fuel >= 0.60 and stress <= 0.35)
    return fuel <= 0.35 or stress >= 0.55


def _seal_envelope(identity: str, secret: str, payload: dict[str, Any], seq: int) -> dict[str, Any]:
    import hashlib
    import hmac

    body = {"from": identity, "seq": int(seq), "affinity": "*", "payload": payload}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    return {**body, "sig": sig}


def _load_peer_secrets(path: Path = Path("/etc/bigbang/peer_secrets.json")) -> dict[str, str]:
    if not path.exists():
        return {}
    try:
        return {str(k): str(v) for k, v in json.loads(path.read_text(encoding="utf-8")).items()}
    except Exception:
        return {}


def cmd_relay_loop(args: argparse.Namespace) -> int:
    """Continuous synaptic relay forwarding verified Motor outcomes from source -> target."""
    source_c = _validate_token(args.source, "source")
    target_c = _validate_token(args.target, "target")
    cursor_file = Path(f"/tmp/bigbang_relay_{source_c}_to_{target_c}.cursor")
    cursor = int(cursor_file.read_text()) if cursor_file.exists() else 0
    paused = False
    secrets = _load_peer_secrets()
    source_role = source_c.split("-", 2)[2] if len(source_c.split("-", 2)) > 2 else source_c
    sender_id = f"body-{source_role}" if f"body-{source_role}" in secrets else source_c

    print(f"[*] Synaptic relay live: {source_c} (cursor={cursor}, signed={sender_id in secrets}) -> {target_c}")
    while True:
        try:
            t_raw = run_cmd([
                "incus", "exec", target_c, "--",
                "/opt/bigbang/venv/bin/python", "-m", "bigbang", "status", "--state", "/var/lib/bigbang/state"
            ], check=False)
            if t_raw:
                t_stat = json.loads(t_raw)
                new_paused = _should_backpressure(t_stat, paused)
                if new_paused != paused:
                    print(f"[{'⏸' if new_paused else '▶'}] Backpressure {source_c}->{target_c}: {paused} -> {new_paused}")
                paused = new_paused
            if paused:
                time.sleep(args.interval)
                continue

            raw = run_cmd([
                "incus", "exec", source_c, "--",
                "cat", "/var/lib/bigbang/state/ledger.json"
            ], check=False)
            if raw:
                data = json.loads(raw)
                history = data.get("history", [])
                while cursor < len(history):
                    entry = history[cursor]
                    cursor += 1
                    cursor_file.write_text(str(cursor))
                    relay_id = 100_000 + cursor
                    label = entry.get("label", entry.get("verb", "event"))
                    inner = {
                        "id": relay_id,
                        "title": f"[{label}] peer relay from {source_c} (issue #{entry.get('issue')})",
                        "body": f"Verified {entry.get('verb')} from {source_c}: {json.dumps(entry)}",
                    }
                    if sender_id in secrets:
                        payload: dict[str, Any] = {
                            "topic": "peer.signal",
                            "envelope": _seal_envelope(sender_id, secrets[sender_id], inner, cursor),
                        }
                    else:
                        payload = inner
                    fname = _validate_token(f"synapse_{source_c}_{relay_id:06d}.json", "filename")
                    q_payload = shlex.quote(json.dumps(payload))
                    q_dest = shlex.quote(f"/var/lib/bigbang/issues/{fname}")
                    run_cmd([
                        "incus", "exec", target_c, "--", "bash", "-c",
                        f"printf '%s\\n' {q_payload} > {q_dest} && chown bigbang:bigbang {q_dest}"
                    ])
                    print(f"[→] Relayed event #{cursor} ({label}) from {source_c} -> {target_c}")
        except Exception as exc:
            print(f"[!] Relay cycle warning: {exc}", file=sys.stderr)
        time.sleep(args.interval)


def _install_persistent_service(unit_name: str, description: str, exec_args: list[str]) -> None:
    """Install and enable a persistent systemd unit, replacing any transient runtime unit."""
    unit_name = _validate_token(unit_name, "unit_name")
    desc_safe = _escape_systemd_value(_validate_description(description))
    unit_safe = _escape_systemd_value(unit_name)
    service_file = f"{unit_name}.service"
    unit_path = f"/etc/systemd/system/{service_file}"
    transient_path = f"/run/systemd/transient/{service_file}"

    run_cmd(["sudo", "systemctl", "stop", service_file], check=False)
    run_cmd(["sudo", "systemctl", "reset-failed", service_file], check=False)
    run_cmd(["sudo", "rm", "-f", transient_path], check=False)

    exec_start = _escape_systemd_value(shlex.join(exec_args))
    unit_content = (
        "[Unit]\n"
        f"Description={desc_safe}\n"
        "After=network-online.target\n"
        "Wants=network-online.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"ExecStart={exec_start}\n"
        "Restart=on-failure\n"
        "RestartSec=5s\n"
        "StandardOutput=journal\n"
        "StandardError=journal\n"
        f"SyslogIdentifier={unit_safe}\n\n"
        "[Install]\n"
        "WantedBy=multi-user.target\n"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".service", delete=False, encoding="utf-8") as tmp:
        tmp.write(unit_content)
        tmp_path = Path(tmp.name)
    try:
        run_cmd(["sudo", "install", "-m", "0644", "-o", "root", "-g", "root", str(tmp_path), unit_path])
    finally:
        tmp_path.unlink(missing_ok=True)

    run_cmd(["sudo", "systemctl", "daemon-reload"])
    run_cmd(["sudo", "systemctl", "enable", "--now", service_file])


def cmd_bridge(args: argparse.Namespace) -> int:
    source_c = _validate_token(args.source, "source")
    target_c = _validate_token(args.target, "target")
    unit_name = _validate_token(f"bigbang-synapse-{source_c}-to-{target_c}", "unit_name")
    print(f"[*] Installing persistent Synaptic Conduit service: {unit_name} ({source_c} -> {target_c})...")
    _install_persistent_service(
        unit_name,
        f"bigBangEnv Synaptic Conduit {source_c} -> {target_c}",
        [sys.executable, str(Path(__file__).resolve()), "relay-loop", source_c, target_c, "--interval", "2.0"],
    )
    print(f"[✓] Synaptic Conduit enabled and active! Motor outcomes from {source_c} flow directly into {target_c}.")
    return 0


def cmd_halt_tier(args: argparse.Namespace) -> int:
    tier = args.tier_name
    containers = [c["name"] for c in get_incus_containers() if c["name"].startswith(f"bb-{tier}-")]
    for c in containers:
        print(f"[*] Requesting halt for {c}...")
        try:
            run_cmd([
                "incus", "exec", c, "--",
                "/opt/bigbang/venv/bin/python", "-m", "bigbang", "halt",
                "--state", "/var/lib/bigbang/state", "--reason", "operator halt"
            ])
        except Exception as e:
            print(f"Could not halt {c}: {e}")
    print(f"[✓] All organisms in Tier '{tier}' halted.")
    return 0


def cmd_route(args: argparse.Namespace) -> int:
    """Route an incoming impulse to a Body in the tier using EM affinity + Gravitational curvature."""
    import math

    tier = args.tier_name
    containers = [
        c for c in get_incus_containers()
        if c["name"].startswith(f"bb-{tier}-") and c["status"] == "Running"
    ]
    if not containers:
        print(f"No running Bodies in tier '{tier}'.", file=sys.stderr)
        return 1

    best_name, best_action = None, float("inf")
    for idx, c in enumerate(sorted(containers, key=lambda x: x["name"]), start=1):
        name = c["name"]
        role = name.split("-", 2)[2]
        if args.affinity != "*" and role != args.affinity:
            continue  # EM repulsion
        raw = run_cmd([
            "incus", "exec", name, "--",
            "/opt/bigbang/venv/bin/python", "-m", "bigbang", "status", "--state", "/var/lib/bigbang/state"
        ], check=False)
        stat = json.loads(raw) if raw else {}
        if _should_backpressure(stat, False):
            print(f"  candidate={name:<20} skipped (backpressure)")
            continue
        phys = stat.get("physics", {})
        mass = float(phys.get("gravitational_mass", 1.0))
        heat = float(phys.get("entropy", 0.0))
        pot = float(phys.get("potential", 100.0))
        em = (pot / 100.0) / (float(idx) ** 2)
        action = (mass * 0.5) + (args.risk * (1.0 + heat * 0.5)) - em
        print(f"  candidate={name:<20} mass={mass:.2f} heat={heat:.2f} em={em:.3f} action={action:.3f}")
        if action < best_action:
            best_action = action
            best_name = name

    if best_name is None:
        print(f"EM repulsion: no Body matched affinity '{args.affinity}'.", file=sys.stderr)
        return 1

    issue_id = int(time.time() * 1000) % 1_000_000_000
    payload = {"id": issue_id, "title": args.title, "body": args.body}
    fname = _validate_token(f"routed_{issue_id}.json", "filename")
    q_payload = shlex.quote(json.dumps(payload))
    q_dest = shlex.quote(f"/var/lib/bigbang/issues/{fname}")
    run_cmd([
        "incus", "exec", best_name, "--", "bash", "-c",
        f"printf '%s\\n' {q_payload} > {q_dest} && chown bigbang:bigbang {q_dest}"
    ])
    print(f"[✓] Least-action routing chose {best_name} (action={best_action:.3f}) -> injected {fname}")
    return 0


def cmd_probe(args: argparse.Namespace) -> int:
    """Inject live POSIX/Linux domain telemetry from target container into its own issues queue."""
    c_name = args.container
    seq = int(time.time()) % 1_000_000
    out = run_cmd([
        "incus", "exec", c_name, "--", "bash", "-lc",
        f"/opt/bigbang/venv/bin/python -m bigbang probe --seq {seq} --out /var/lib/bigbang/issues && chown -R bigbang:bigbang /var/lib/bigbang/issues"
    ])
    print(out)
    return 0


def cmd_world_status(args: argparse.Namespace) -> int:
    import urllib.request

    with urllib.request.urlopen(f"{args.url.rstrip('/')}/world", timeout=3.0) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    print(json.dumps(data, indent=2, default=str))
    return 0


def cmd_world_spawn(args: argparse.Namespace) -> int:
    out = run_cmd([
        "incus", "exec", "bb-alpha-sentinel", "--", "/opt/bigbang/venv/bin/python", "-m", "bigbang",
        "world", "spawn", "--url", args.url, "--zone", args.zone, "--kind", args.kind, "--title", args.title, "--body", args.body,
    ])
    print(out)
    return 0


def cmd_probe_loop(args: argparse.Namespace) -> int:
    """Continuously probe a container's host metrics at interval seconds."""
    c_name = args.container
    print(f"[*] Telemetry probe loop live for {c_name} every {args.interval}s")
    while True:
        try:
            seq = int(time.time()) % 1_000_000
            run_cmd([
                "incus", "exec", c_name, "--", "bash", "-lc",
                f"/opt/bigbang/venv/bin/python -m bigbang probe --seq {seq} --out /var/lib/bigbang/issues && chown -R bigbang:bigbang /var/lib/bigbang/issues"
            ])
        except Exception as exc:
            print(f"[!] Probe warning for {c_name}: {exc}", file=sys.stderr)
        time.sleep(args.interval)


def cmd_probe_daemon(args: argparse.Namespace) -> int:
    """Install and enable a persistent systemd telemetry probe daemon for a Body container."""
    c_name = _validate_token(args.container, "container")
    unit_name = _validate_token(f"bigbang-probe-{c_name}", "unit_name")
    _install_persistent_service(
        unit_name,
        f"bigBangEnv Live Domain Telemetry Probe for {c_name}",
        [sys.executable, str(Path(__file__).resolve()), "probe-loop", c_name, "--interval", str(args.interval)],
    )
    print(f"[✓] Telemetry probe daemon {unit_name} enabled and active (interval={args.interval}s).")
    return 0


def cmd_cleanup_issues(args: argparse.Namespace) -> int:
    """Safely remove already-ingested .json issue files recorded in host.json."""
    containers = [
        c["name"] for c in get_incus_containers()
        if c["name"].startswith("bb-") and c["status"] == "Running"
    ]
    if args.container:
        containers = [c for c in containers if c == args.container]
    dry_flag = "--dry-run" if args.dry_run else ""
    py_script = (
        "import json, sys\n"
        "from pathlib import Path\n"
        "dry = '--dry-run' in sys.argv\n"
        "host_path = Path('/var/lib/bigbang/state/host.json')\n"
        "issues_dir = Path('/var/lib/bigbang/issues')\n"
        "if not host_path.exists() or not issues_dir.is_dir():\n"
        "    print('0')\n"
        "    sys.exit(0)\n"
        "data = json.loads(host_path.read_text(encoding='utf-8'))\n"
        "ingested = set(data.get('ingested_files', []))\n"
        "removed = 0\n"
        "for p in sorted(issues_dir.glob('*.json')):\n"
        "    if p.is_file() and p.name in ingested:\n"
        "        if not dry:\n"
        "            p.unlink()\n"
        "        removed += 1\n"
        "print(removed)\n"
    )
    total = 0
    for c_name in containers:
        out = run_cmd([
            "incus", "exec", c_name, "--",
            "python3", "-c", py_script, dry_flag,
        ], check=False)
        count = int(out) if out.isdigit() else 0
        total += count
        action = "would remove" if args.dry_run else "removed"
        print(f"  {c_name}: {action} {count} ingested issue file(s)")
    print(f"[✓] Issue cleanup complete ({total} total across {len(containers)} containers).")
    return 0


def cmd_provision_keys(args: argparse.Namespace) -> int:
    """Generate and distribute Skin HMAC peer secrets securely (0640) without printing key material."""
    import secrets as _secrets

    containers = [c for c in get_incus_containers() if c["name"].startswith("bb-")]
    host_path = Path("/etc/bigbang/peer_secrets.json")
    existing = _load_peer_secrets(host_path)
    updated = dict(existing)
    for c in containers:
        name = c["name"]
        parts = name.split("-", 2)
        role = parts[2] if len(parts) > 2 else name
        for ident in (name, f"body-{role}"):
            if ident not in updated:
                updated[ident] = _secrets.token_hex(32)

    with tempfile.NamedTemporaryFile(
        "w", prefix="peer_secrets_", suffix=".json", delete=False, encoding="utf-8",
    ) as fh:
        tmp = Path(fh.name)
        os.chmod(tmp, 0o600)
        fh.write(json.dumps(updated, sort_keys=True))
    try:
        run_cmd(["sudo", "mkdir", "-p", "/etc/bigbang"])
        run_cmd(["sudo", "install", "-m", "0600", "-o", "root", "-g", "root", str(tmp), str(host_path)])

        for c in containers:
            name = _validate_token(c["name"], "container")
            if c["status"] != "Running":
                continue
            run_cmd(["incus", "file", "push", str(tmp), f"{name}/etc/bigbang/peer_secrets.json"])
            run_cmd([
                "incus", "exec", name, "--", "bash", "-lc",
                "chown root:bigbang /etc/bigbang/peer_secrets.json && chmod 0640 /etc/bigbang/peer_secrets.json"
            ])
    finally:
        tmp.unlink(missing_ok=True)
    print(f"[✓] Provisioned Skin peer_secrets for {len(containers)} containers ({len(updated)} identities).")
    return 0


def cmd_trace(args: argparse.Namespace) -> int:
    c_name = args.container
    tail = args.tail
    cmd = [
        "incus", "exec", c_name, "--",
        "/opt/bigbang/venv/bin/python", "-m", "bigbang", "trace",
        "--state", "/var/lib/bigbang/state", "--tail", str(tail)
    ]
    subprocess.run(cmd)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="bigbang-mesh: Multi-tier collective Body manager")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="List all active Body tiers and organisms")

    spawn = sub.add_parser("spawn-tier", help="Spawn an isolated tier of 5-organ Body environments")
    spawn.add_argument("tier_name", help="Name of the system tier (e.g. alpha, beta)")
    spawn.add_argument("--subnet", default="10.99.1.1/24", help="Private CIDR for this tier's virtual bridge")
    spawn.add_argument("--members", default="sentinel,triage,auditor,executor", help="Comma-separated Body roles")
    spawn.add_argument("--branch", default="main", help="Git branch of bigBangEnv to deploy")

    bridge = sub.add_parser("bridge", help="Establish a live Synaptic Conduit from source Body to target Body")
    bridge.add_argument("source", help="Source container name (e.g. bb-alpha-sentinel)")
    bridge.add_argument("target", help="Target container name (e.g. bb-alpha-triage)")

    relay = sub.add_parser("relay-loop", help="Internal foreground synaptic relay loop")
    relay.add_argument("source")
    relay.add_argument("target")
    relay.add_argument("--interval", type=float, default=2.0)

    halt = sub.add_parser("halt-tier", help="Halt all Bodies in a tier")
    halt.add_argument("tier_name", help="Name of the tier to halt")

    trace = sub.add_parser("trace", help="View live trace of a Body")
    trace.add_argument("container", help="Container name (e.g. bb-alpha-sentinel)")
    trace.add_argument("--tail", type=int, default=15, help="Number of records to show")

    route = sub.add_parser("route", help="Route an impulse across a tier using EM + Gravitational curvature")
    route.add_argument("tier_name", help="Target tier name (e.g. alpha)")
    route.add_argument("--title", required=True)
    route.add_argument("--body", default="")
    route.add_argument("--affinity", default="*", help="Required Body role affinity (or * for any)")
    route.add_argument("--risk", type=float, default=0.1, help="Signal risk charge [0.0..1.0]")

    probe = sub.add_parser("probe", help="Collect live host telemetry inside a Body container")
    probe.add_argument("container", help="Target container name (e.g. bb-alpha-sentinel)")

    ploop = sub.add_parser("probe-loop", help="Foreground telemetry probe loop")
    ploop.add_argument("container")
    ploop.add_argument("--interval", type=float, default=60.0)

    pdaemon = sub.add_parser("probe-daemon", help="Install and enable a persistent systemd telemetry probe daemon")
    pdaemon.add_argument("container")
    pdaemon.add_argument("--interval", type=float, default=60.0)

    cleanup = sub.add_parser("cleanup-issues", help="Remove already-ingested .json issue files recorded in host.json")
    cleanup.add_argument("--container", default="", help="Optional specific container name")
    cleanup.add_argument("--dry-run", action="store_true", help="Report counts without deleting files")

    sub.add_parser("provision-keys", help="Provision cryptographic Skin HMAC peer keys across running mesh")

    ws = sub.add_parser("world-status", help="Inspect SharedWorld status")
    ws.add_argument("--url", default="http://10.99.1.1:8787")

    wsp = sub.add_parser("world-spawn", help="Spawn a persistent entity inside a SharedWorld zone")
    wsp.add_argument("--url", default="http://10.99.1.1:8787")
    wsp.add_argument("--zone", default="alpha-sector")
    wsp.add_argument("--kind", default="incident")
    wsp.add_argument("--title", required=True)
    wsp.add_argument("--body", default="")

    args = parser.parse_args()
    if args.command == "list":
        return cmd_list(args)
    elif args.command == "spawn-tier":
        return cmd_spawn_tier(args)
    elif args.command == "bridge":
        return cmd_bridge(args)
    elif args.command == "relay-loop":
        return cmd_relay_loop(args)
    elif args.command == "halt-tier":
        return cmd_halt_tier(args)
    elif args.command == "trace":
        return cmd_trace(args)
    elif args.command == "route":
        return cmd_route(args)
    elif args.command == "probe":
        return cmd_probe(args)
    elif args.command == "probe-loop":
        return cmd_probe_loop(args)
    elif args.command == "probe-daemon":
        return cmd_probe_daemon(args)
    elif args.command == "cleanup-issues":
        return cmd_cleanup_issues(args)
    elif args.command == "provision-keys":
        return cmd_provision_keys(args)
    elif args.command == "world-status":
        return cmd_world_status(args)
    elif args.command == "world-spawn":
        return cmd_world_spawn(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
