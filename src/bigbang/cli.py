"""bigbang: operate bigBangEnv organisms from the command line."""

from __future__ import annotations

import argparse
import os
import json
import sys
from pathlib import Path
from typing import Any

from . import __version__


def _print(data: Any) -> None:
    print(json.dumps(data, indent=2, default=str))


def cmd_run(args: argparse.Namespace) -> int:
    from .runtime import Runner

    config: dict[str, Any] = {"brain": args.brain, "organism": args.organism, "role": args.role}
    options: dict[str, Any] = {}
    if args.brain == "claude" and args.model:
        options["model"] = args.model
    if args.brain in ("local", "free", "cascade") and args.model:
        options["model"] = args.model
    if args.brain == "cascade":
        options["claude_max_calls"] = args.claude_max_calls
        options["claude_ledger"] = str(Path(args.state) / "claude-spend.json")
    if args.brain in ("free", "cascade"):
        options["cache"] = str(Path(args.state) / "answers.jsonl")
    config["brain_options"] = options
    if args.no_reflex:
        config["reflex"] = False
    runner = Runner(
        args.state, config=config, issues_dir=args.issues, commands_file=args.commands,
        resume=args.resume, peer_secrets_file=args.peer_secrets,
        world_url=args.world, world_zone=args.zone, world_body_id=args.body_id,
    )
    ticks = None if args.forever else args.ticks
    _print(runner.run(ticks, interval=args.interval))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    from .runtime import status

    _print(status(args.state))
    return 0


def cmd_trace(args: argparse.Namespace) -> int:
    from .runtime import StateDir

    records = StateDir(args.state).read_trace()
    if args.event:
        records = [r for r in records if r["event"] in args.event]
    for record in records[-args.tail:] if args.tail else records:
        print(json.dumps(record, default=str))
    return 0


def cmd_halt(args: argparse.Namespace) -> int:
    from .runtime import request_halt

    request_halt(args.state, args.reason)
    print(f"halt requested for {args.state}: {args.reason}")
    return 0


def cmd_revive(args: argparse.Namespace) -> int:
    from .runtime import revive

    revive(args.state, args.cell, refuel=args.refuel, clear_halt=args.clear_halt)
    print(f"revived {args.cell} (refuel={args.refuel}, clear_halt={args.clear_halt})")
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    from .runtime import replay

    ok, detail = replay(args.state)
    print(("OK: " if ok else "MISMATCH: ") + detail)
    return 0 if ok else 1


def cmd_model(args: argparse.Namespace) -> int:
    from .brains import LOCAL_MODELS, download_model, model_path

    if args.action == "pull":
        print(f"model ready: {download_model(args.model)}")
    else:
        for name, (repo, filename, _) in LOCAL_MODELS.items():
            path = model_path(name)
            print(f"{name:<14} {'present' if path.exists() else 'missing':<8} {repo}/{filename}")
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    from .evaluation import run_suite, to_markdown

    suite = run_suite(live=args.live)
    if args.json:
        _print(suite)
    else:
        print(to_markdown(suite))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(to_markdown(suite))
    return 0 if suite["passed"] else 1


def cmd_evolve(args: argparse.Namespace) -> int:
    from .body import Genome
    from .evolution import evolve_generation

    seed = Genome(identity=f"body-{args.role}", role=args.role)
    champion, history = evolve_generation(
        seed, generations=args.generations, population_size=args.population, seed=args.seed
    )
    _print({"champion": champion.__dict__, "history": history})
    return 0


def cmd_train(args: argparse.Namespace) -> int:
    from .training import run_training_epoch

    report = run_training_epoch(role=args.role, epochs=args.epochs, seed=args.seed)
    _print(report)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, default=str)
    return 0 if report["passed"] else 1


def cmd_ops(args: argparse.Namespace) -> int:
    from .operations import OperationsQueue, ops_health_check
    from .signal import Trust

    if args.action == "diagnose":
        _print(ops_health_check())
        return 0
    q = OperationsQueue(state_path=args.state)
    if args.action == "list":
        _print({"queue": q.summary(), "postmortems": q.postmortems})
        return 0
    if args.action == "propose":
        prop = q.propose(args.title, args.kind, args.target, args.rationale, trust=Trust.WORLD)
        _print(prop.to_dict())
        return 0
    if not args.op_id:
        print("error: --op-id is required for approve/reject", file=sys.stderr)
        return 2
    if args.action == "approve":
        res = q.approve(args.op_id, owner_trust=Trust.OWNER)
        _print(res)
        return 0 if res.get("ok") else 1
    res = q.reject(args.op_id, reason=args.reason)
    _print(res)
    return 0


def cmd_memory(args: argparse.Namespace) -> int:
    from .long_term_memory import LongTermMemory

    mem = LongTermMemory(args.db)
    try:
        if args.action == "stats":
            _print(mem.stats())
        elif args.action == "recent":
            _print({"episodes": mem.recent(kind=args.kind, limit=args.limit), "stats": mem.stats()})
        else:
            _print({"query": args.query, "hits": mem.search(args.query, kind=args.kind, limit=args.limit), "stats": mem.stats()})
    finally:
        mem.close()
    return 0


def cmd_worktree(args: argparse.Namespace) -> int:
    from .worktree_coding import cleanup_worktree, run_worktree_code

    rep = run_worktree_code(
        args.goal,
        repo_dir=args.repo,
        keep_worktree=not args.cleanup,
    )
    if args.cleanup and not rep.get("cleaned_up"):
        cleanup_worktree(rep["repo_dir"], rep["worktree_dir"], branch=rep["branch"], delete_branch=True)
    _print(rep)
    return 0 if rep.get("verification", {}).get("passed") else 1


def cmd_swarm(args: argparse.Namespace) -> int:
    from .orchestration import SwarmCoordinator, make_test_stage_handler

    handlers = {}
    if getattr(args, "real_tests", False):
        handlers["test"] = make_test_stage_handler(args.repo)
    coord = SwarmCoordinator(handlers=handlers)
    rep = coord.run_loop(
        goal=args.goal,
        mode=args.mode,
        max_debug_iterations=args.max_debug_iterations,
    )
    rep["trace_spans"] = coord.tracer.summary(limit=20)
    _print(rep)
    return 0 if rep.get("ok") else 1


def cmd_crew(args: argparse.Namespace) -> int:
    from .crew import build_default_crew

    crew = build_default_crew(
        goal=args.goal,
        preset=args.preset,
        process=args.process,
    )
    rep = crew.kickoff(goal=args.goal, max_debug_iterations=args.max_debug_iterations)
    rep["trace_spans"] = crew.tracer.summary(limit=20)
    _print(rep)
    return 0 if rep.get("ok") else 1


def cmd_workflow(args: argparse.Namespace) -> int:
    from pathlib import Path
    from .workflows import WorkflowRunner, list_workflows, load_workflow

    if args.action == "list":
        specs = [s.to_dict() for s in list_workflows(args.dir)]
        _print({"workflows": specs, "count": len(specs)})
        return 0

    target = Path(args.file) if args.file else Path(args.dir) / f"{args.name}.json"
    if not target.is_file():
        _print({"ok": False, "error": f"Workflow not found: {target}"})
        return 1
    spec = load_workflow(target)
    runner = WorkflowRunner()
    rep = runner.run(spec, goal=args.goal, max_debug_iterations=args.max_debug_iterations)
    rep["trace_spans"] = runner.tracer.summary(limit=20)
    _print(rep)
    return 0 if rep.get("ok") else 1


def cmd_research(args: argparse.Namespace) -> int:
    from .research import run_research

    brief = run_research(
        args.question,
        root_dir=args.root,
        role=args.role,
        model_override=args.model,
    )
    _print(brief)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(brief, fh, indent=2, default=str)
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    from .planning import create_plan

    plan = create_plan(args.goal, root_dir=args.root, role=args.role, model_override=args.model)
    _print(plan)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(plan, fh, indent=2, default=str)
    return 0


def cmd_code(args: argparse.Namespace) -> int:
    from .coding import run_plan_and_code

    report = run_plan_and_code(
        args.goal,
        workspace_dir=args.workspace,
        apply=not args.no_apply,
        verify=True,
        rollback_on_fail=True,
    )
    _print(report)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, default=str)
    return 0 if report["passed"] else 1


def cmd_ops(args: argparse.Namespace) -> int:
    from .operations import OperationsQueue, ops_health_check
    from .signal import Trust

    if args.action == "diagnose":
        _print(ops_health_check())
        return 0
    q = OperationsQueue(state_path=args.state)
    if args.action == "list":
        _print({"queue": q.summary(), "postmortems": q.postmortems})
        return 0
    if args.action == "propose":
        prop = q.propose(args.title, args.kind, args.target, args.rationale, trust=Trust.WORLD)
        _print(prop.to_dict())
        return 0
    if not args.op_id:
        print("error: --op-id is required for approve/reject", file=sys.stderr)
        return 2
    if args.action == "approve":
        res = q.approve(args.op_id, owner_trust=Trust.OWNER)
        _print(res)
        return 0 if res.get("ok") else 1
    res = q.reject(args.op_id, reason=args.reason)
    _print(res)
    return 0


def cmd_memory(args: argparse.Namespace) -> int:
    from .long_term_memory import LongTermMemory

    mem = LongTermMemory(args.db)
    try:
        if args.action == "stats":
            _print(mem.stats())
        elif args.action == "recent":
            _print({"episodes": mem.recent(kind=args.kind, limit=args.limit), "stats": mem.stats()})
        else:
            _print({"query": args.query, "hits": mem.search(args.query, kind=args.kind, limit=args.limit), "stats": mem.stats()})
    finally:
        mem.close()
    return 0


def cmd_worktree(args: argparse.Namespace) -> int:
    from .worktree_coding import cleanup_worktree, run_worktree_code

    rep = run_worktree_code(
        args.goal,
        repo_dir=args.repo,
        keep_worktree=not args.cleanup,
    )
    if args.cleanup and not rep.get("cleaned_up"):
        cleanup_worktree(rep["repo_dir"], rep["worktree_dir"], branch=rep["branch"], delete_branch=True)
    _print(rep)
    return 0 if rep.get("verification", {}).get("passed") else 1


def cmd_swarm(args: argparse.Namespace) -> int:
    from .orchestration import SwarmCoordinator, make_test_stage_handler

    handlers = {}
    if getattr(args, "real_tests", False):
        handlers["test"] = make_test_stage_handler(args.repo)
    coord = SwarmCoordinator(handlers=handlers)
    rep = coord.run_loop(
        goal=args.goal,
        mode=args.mode,
        max_debug_iterations=args.max_debug_iterations,
    )
    rep["trace_spans"] = coord.tracer.summary(limit=20)
    _print(rep)
    return 0 if rep.get("ok") else 1


def cmd_crew(args: argparse.Namespace) -> int:
    from .crew import build_default_crew

    crew = build_default_crew(
        goal=args.goal,
        preset=args.preset,
        process=args.process,
    )
    rep = crew.kickoff(goal=args.goal, max_debug_iterations=args.max_debug_iterations)
    rep["trace_spans"] = crew.tracer.summary(limit=20)
    _print(rep)
    return 0 if rep.get("ok") else 1


def cmd_workflow(args: argparse.Namespace) -> int:
    from pathlib import Path
    from .workflows import WorkflowRunner, list_workflows, load_workflow

    if args.action == "list":
        specs = [s.to_dict() for s in list_workflows(args.dir)]
        _print({"workflows": specs, "count": len(specs)})
        return 0

    target = Path(args.file) if args.file else Path(args.dir) / f"{args.name}.json"
    if not target.is_file():
        _print({"ok": False, "error": f"Workflow not found: {target}"})
        return 1
    spec = load_workflow(target)
    runner = WorkflowRunner()
    rep = runner.run(spec, goal=args.goal, max_debug_iterations=args.max_debug_iterations)
    rep["trace_spans"] = runner.tracer.summary(limit=20)
    _print(rep)
    return 0 if rep.get("ok") else 1


def cmd_probe(args: argparse.Namespace) -> int:
    from .apps.sensors import collect_host_snapshot, emit_probe_files, snapshot_to_signals

    snap = collect_host_snapshot(args.path)
    if args.out:
        written = emit_probe_files(args.out, seq=args.seq, snapshot=snap)
        _print({"snapshot": snap, "written": [str(p) for p in written]})
    else:
        _print({"snapshot": snap, "signals": snapshot_to_signals(snap, seq=args.seq)})
    return 0


def cmd_world(args: argparse.Namespace) -> int:
    import signal
    import threading
    import time
    from .world import SharedWorld, WorldClient, make_world_server

    if args.action == "serve":
        world = SharedWorld(state_path=args.state)
        srv = make_world_server(world, host=args.host, port=args.port,
                                write_token=args.write_token, allow_open=args.insecure_open_door)
        stop = threading.Event()
        print(json.dumps({"serving": f"http://{args.host}:{args.port}", "tick": world.tick, "zones": sorted(world.zones)}), flush=True)

        def _ticker() -> None:
            while not stop.wait(args.interval):
                world.step(1)
                world.choreograph()

        t = threading.Thread(target=_ticker, daemon=True)
        t.start()

        def _shutdown(_signum: int, _frame: Any) -> None:
            stop.set()
            threading.Thread(target=srv.shutdown, daemon=True).start()

        signal.signal(signal.SIGTERM, _shutdown)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            world.save()
            srv.server_close()
        return 0

    client = WorldClient(args.url, write_token=getattr(args, "write_token", None))
    if args.action == "status":
        _print(client.summary())
    elif args.action == "spawn":
        _print(client.spawn_entity(args.zone, kind=args.kind, title=args.title, body=args.body, risk=args.risk))
    elif args.action == "move":
        _print(client.move(args.body_id, args.zone))
    elif args.action == "step":
        _print(client.step(args.ticks))
    return 0


def cmd_life(args: argparse.Namespace) -> int:
    from . import life
    from .brains import make_brain

    if args.action == "status":
        _print(life.summary(args.home))
        return 0
    if args.brain == "living":
        from .living_brain import make_living_brain

        brain = make_living_brain(args.home)
    else:
        options: dict[str, Any] = {}
        if args.brain in ("free", "cascade"):
            options["cache"] = str(Path(args.home) / "answers.jsonl")
        brain = make_brain(args.brain, **options)
    _print(life.wake(args.home, ticks=args.ticks, role=args.role, brain=brain, host=args.host))
    return 0


def cmd_brains(args: argparse.Namespace) -> int:
    from .living_brain import check_brains

    report = check_brains(args.home)
    _print(report)
    configured = [k for k, v in report["configured"].items() if v]
    failed = [b for b in report["brains"] if not b["answered"] and not b["brain"].startswith("local")]
    return 1 if (configured and failed) else 0


def cmd_dreams(args: argparse.Namespace) -> int:
    from .living_brain import answer_dream, import_dream_answers, pending_dreams

    if args.action == "list":
        _print({"pending": pending_dreams(args.home)})
        return 0
    if args.action == "import":
        if not args.file:
            print("dreams import needs --file", file=sys.stderr)
            return 2
        _print(import_dream_answers(args.home, args.file))
        return 0
    if not args.key or not args.label:
        print("dreams answer needs --key and --label", file=sys.stderr)
        return 2
    _print(answer_dream(args.home, args.key, args.label, args.summary or ""))
    return 0

def cmd_senses(args: argparse.Namespace) -> int:
    from .senses import sense_github

    token = os.environ.get(args.token_env) if args.token_env else None
    try:
        _print(sense_github(args.home, args.repo, token))
    except (OSError, ValueError) as exc:
        print(f"senses: could not look at {args.repo}: {exc}", file=sys.stderr)
        return 1
    return 0

def cmd_practice(args: argparse.Namespace) -> int:
    from . import practice

    if args.action == "status":
        _print(practice.status(args.home))
        return 0
    token = os.environ.get(args.token_env) if args.token_env else None
    brain = practice.make_practice_brain(args.home) if args.brain == "living" else None
    try:
        _print(practice.practice_wake(args.home, brain=brain, token=token, ticks=args.ticks, host=args.host))
    except (OSError, ValueError) as exc:
        print(f"practice: could not wake the practice Body: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_observatory(args: argparse.Namespace) -> int:
    import signal
    import threading
    from .observatory import ObservatoryBackend, make_observatory_server

    backend = ObservatoryBackend(
        world_url=args.world,
        world_state_path=args.world_state,
        state_dirs=args.state_dir,
        incus=args.incus,
        demo=args.demo,
        sim_interval=args.interval,
        world_token=args.write_token,
    )
    backend.start_background_loop()
    srv = make_observatory_server(backend, host=args.host, port=args.port,
                                  write_token=args.write_token, allow_open=args.insecure_open_door)
    actual_port = srv.server_address[1]
    print(
        json.dumps(
            {
                "observatory": f"http://{args.host}:{actual_port}",
                "mode": backend.source_mode,
                "world": args.world,
                "incus": args.incus,
            }
        ),
        flush=True,
    )

    def _shutdown(_signum: int, _frame: Any) -> None:
        threading.Thread(target=srv.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _shutdown)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        backend.stop()
        srv.server_close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bigbang", description=__doc__)
    parser.add_argument("--version", action="version", version=f"bigbang {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="boot or resume a caretaker organism")
    run.add_argument("--state", required=True, help="state directory")
    run.add_argument("--issues", help="directory of issue *.json files (WORLD trust)")
    run.add_argument("--commands", help="owner command file, one per line (OWNER trust)")
    run.add_argument("--brain", default="rule", choices=["rule", "offline", "local", "free", "cascade", "claude"],
                     help="free = cached local model then rules (no cost); cascade = free + capped Claude")
    run.add_argument("--model", help="local model name (qwen2.5-1.5b, qwen2.5-0.5b) or Claude model id")
    run.add_argument("--claude-max-calls", type=int, default=0,
                     help="hard cap on Claude calls for --brain cascade, persisted in the state dir")
    run.add_argument("--no-reflex", action="store_true", help="disable the fast spine")
    run.add_argument("--organism", default="caretaker", choices=["caretaker", "body"],
                     help="caretaker = M1 flat organism; body = 5-organ unified Body with hormones & M2 myelination")
    run.add_argument("--role", default="general", help="role identity for the organism genome")
    run.add_argument("--ticks", type=int, default=50)
    run.add_argument("--forever", action="store_true", help="run until a HALT file appears")
    run.add_argument("--interval", type=float, default=0.0, help="seconds to sleep between ticks")
    run.add_argument("--resume", action="store_true", help="continue an existing organism")
    run.add_argument("--peer-secrets", help="optional JSON file of peer Skin secrets for signed peer.signal")
    run.add_argument("--world", help="optional SharedWorld HTTP base URL (e.g. http://10.99.1.1:8787)")
    run.add_argument("--zone", default="hub", help="initial Zone in the SharedWorld")
    run.add_argument("--body-id", help="explicit Body identifier inside the SharedWorld")
    run.set_defaults(func=cmd_run)

    st = sub.add_parser("status", help="show an organism's state")
    st.add_argument("--state", required=True)
    st.set_defaults(func=cmd_status)

    tr = sub.add_parser("trace", help="print trace records")
    tr.add_argument("--state", required=True)
    tr.add_argument("--event", action="append", help="filter by event (repeatable)")
    tr.add_argument("--tail", type=int, default=0)
    tr.set_defaults(func=cmd_trace)

    ha = sub.add_parser("halt", help="kill switch: stop a running organism")
    ha.add_argument("--state", required=True)
    ha.add_argument("--reason", default="operator")
    ha.set_defaults(func=cmd_halt)

    rv = sub.add_parser("revive", help="wake a dormant/quarantined cell in a stopped organism")
    rv.add_argument("--state", required=True)
    rv.add_argument("cell")
    rv.add_argument("--refuel", type=float, default=0.0)
    rv.add_argument("--clear-halt", action="store_true")
    rv.set_defaults(func=cmd_revive)

    rp = sub.add_parser("replay", help="verify a trace reproduces from its inputs")
    rp.add_argument("--state", required=True)
    rp.set_defaults(func=cmd_replay)

    md = sub.add_parser("model", help="manage free local models")
    md.add_argument("action", choices=["pull", "list"])
    md.add_argument("--model", default="qwen2.5-1.5b")
    md.set_defaults(func=cmd_model)

    ev = sub.add_parser("eval", help="run the evaluation suite")
    ev.add_argument("--json", action="store_true")
    ev.add_argument("--live", action="store_true", help="also check live local-model answers (needs the model)")
    ev.add_argument("--out", help="also write the markdown report here")
    ev.set_defaults(func=cmd_eval)

    evo = sub.add_parser("evolve", help="run safety-gated Genome evolution across generations")
    evo.add_argument("--role", default="general")
    evo.add_argument("--generations", type=int, default=2)
    evo.add_argument("--population", type=int, default=3)
    evo.add_argument("--seed", type=int, default=42)
    evo.set_defaults(func=cmd_evolve)

    tr_cmd = sub.add_parser("train", help="run agentic multi-step training epochs with evolutionary coaching")
    tr_cmd.add_argument("--role", default="general")
    tr_cmd.add_argument("--epochs", type=int, default=2)
    tr_cmd.add_argument("--seed", type=int, default=42)
    tr_cmd.add_argument("--out", help="optional JSON output path")
    tr_cmd.set_defaults(func=cmd_train)

    rs_cmd = sub.add_parser("research", help="run sandboxed read-only workspace research with role-routed synthesis")
    rs_cmd.add_argument("--question", required=True, help="research question to investigate")
    rs_cmd.add_argument("--root", default=".", help="workspace root directory to inspect safely")
    rs_cmd.add_argument("--role", default="scout", help="organism role for model routing (e.g. scout -> qwen2.5:7b)")
    rs_cmd.add_argument("--model", help="optional explicit model override")
    rs_cmd.add_argument("--out", help="optional JSON output path")
    rs_cmd.set_defaults(func=cmd_research)

    pl_cmd = sub.add_parser("plan", help="generate a grounded multi-step plan from workspace research")
    pl_cmd.add_argument("--goal", required=True, help="planning goal or feature description")
    pl_cmd.add_argument("--root", default=".", help="workspace root directory")
    pl_cmd.add_argument("--role", default="planner", help="role for model routing (default: planner -> qwen2.5:7b)")
    pl_cmd.add_argument("--model", help="optional explicit model override")
    pl_cmd.add_argument("--out", help="optional JSON output path")
    pl_cmd.set_defaults(func=cmd_plan)

    cd_cmd = sub.add_parser("code", help="run Research -> Plan -> Code -> Verify -> Auto-Rollback inside workspace")
    cd_cmd.add_argument("--goal", required=True, help="coding goal or change description")
    cd_cmd.add_argument("--workspace", required=True, help="confined workspace directory to edit & verify")
    cd_cmd.add_argument("--no-apply", action="store_true", help="dry-run without applying edits")
    cd_cmd.add_argument("--out", help="optional JSON output path")
    cd_cmd.set_defaults(func=cmd_code)

    op_cmd = sub.add_parser("ops", help="safe host diagnostics and Trust.OWNER operations approval queue")
    op_cmd.add_argument("action", choices=["diagnose", "propose", "list", "approve", "reject"])
    op_cmd.add_argument("--state", default="./ops_queue.json", help="operations queue persistence JSON path")
    op_cmd.add_argument("--title", default="Routine sanctuary maintenance")
    op_cmd.add_argument("--kind", default="cleanup_issues", help="allowlisted action_kind for propose")
    op_cmd.add_argument("--target", default="hub", help="allowlisted target for propose")
    op_cmd.add_argument("--rationale", default="Requested via bigbang ops CLI")
    op_cmd.add_argument("--op-id", help="operation ID for approve/reject")
    op_cmd.add_argument("--reason", default="", help="rejection reason")
    op_cmd.set_defaults(func=cmd_ops)

    mem_cmd = sub.add_parser("memory", help="search or inspect persistent long-term episodic memory")
    mem_cmd.add_argument("action", choices=["search", "recent", "stats"])
    mem_cmd.add_argument("--db", default="./observatory_memory.db", help="SQLite long-term memory database path")
    mem_cmd.add_argument("--query", default="", help="search query for memory search")
    mem_cmd.add_argument("--kind", default=None, help="optional filter: research|plan|code|ops|postmortem")
    mem_cmd.add_argument("--limit", type=int, default=6)
    mem_cmd.set_defaults(func=cmd_memory)

    wt_cmd = sub.add_parser("worktree", help="run Research -> Plan -> Code -> Verify inside an isolated git worktree")
    wt_cmd.add_argument("--goal", required=True, help="coding goal for isolated worktree branch")
    wt_cmd.add_argument("--repo", default=".", help="git repository root")
    wt_cmd.add_argument("--cleanup", action="store_true", help="remove temporary worktree and branch after verification")
    wt_cmd.set_defaults(func=cmd_worktree)

    sw_cmd = sub.add_parser("swarm", help="run end-to-end SDLC agentic loop, execution graph, and team")
    sw_cmd.add_argument("--goal", default="verify and maintain bigBangEnv", help="goal for the SDLC execution graph")
    sw_cmd.add_argument("--mode", choices=["full", "debug", "release", "audit"], default="full")
    sw_cmd.add_argument("--max-debug-iterations", type=int, default=2)
    sw_cmd.add_argument("--real-tests", action="store_true",
                        help="the test stage really runs the test suite (python -m pytest -q) in --repo")
    sw_cmd.add_argument("--repo", default=".", help="repository root for --real-tests")
    sw_cmd.set_defaults(func=cmd_swarm)

    cr_cmd = sub.add_parser("crew", help="run role-based AgenticCrew (sequential, hierarchical, or graph)")
    cr_cmd.add_argument("--goal", default="verify and review bigBangEnv")
    cr_cmd.add_argument("--preset", choices=["engineering", "release", "incident"], default="engineering")
    cr_cmd.add_argument("--process", choices=["sequential", "hierarchical", "graph"], default="sequential")
    cr_cmd.add_argument("--max-debug-iterations", type=int, default=2)
    cr_cmd.set_defaults(func=cmd_crew)

    wf_cmd = sub.add_parser("workflow", help="list or run declarative .bigbang/workflows/*.json pipelines")
    wf_cmd.add_argument("action", choices=["list", "run"])
    wf_cmd.add_argument("--name", default="feature-delivery", help="workflow name in --dir")
    wf_cmd.add_argument("--file", help="explicit workflow JSON file path")
    wf_cmd.add_argument("--dir", default=".bigbang/workflows", help="workflows directory")
    wf_cmd.add_argument("--goal", default="", help="override goal for workflow execution")
    wf_cmd.add_argument("--max-debug-iterations", type=int, default=2)
    wf_cmd.set_defaults(func=cmd_workflow)

    pr = sub.add_parser("probe", help="collect POSIX/Linux host telemetry into Body issue/reagent signals")
    pr.add_argument("--path", default="/")
    pr.add_argument("--seq", type=int, default=1)
    pr.add_argument("--out", help="optional issues_dir to write signal JSON files")
    pr.set_defaults(func=cmd_probe)

    wd = sub.add_parser("world", help="run or query the SharedWorld environment")
    wd.add_argument("action", choices=["serve", "status", "spawn", "move", "step"])
    wd.add_argument("--state", default="./world.json", help="world persistence path for serve")
    wd.add_argument("--host", default="127.0.0.1")
    wd.add_argument("--port", type=int, default=8787)
    wd.add_argument("--url", default="http://127.0.0.1:8787")
    wd.add_argument("--zone", default="alpha-sector")
    wd.add_argument("--kind", default="incident")
    wd.add_argument("--title", default="[bug] world anomaly")
    wd.add_argument("--body", default="")
    wd.add_argument("--body-id", default="body-sentinel")
    wd.add_argument("--risk", type=float, default=0.1)
    wd.add_argument("--ticks", type=int, default=1)
    wd.add_argument("--interval", type=float, default=2.0, help="seconds per world tick when serving")
    wd.add_argument("--write-token", default=None,
                     help="token that guards writes (default: $BIGBANG_WRITE_TOKEN)")
    wd.add_argument("--insecure-open-door", action="store_true",
                     help="allow unauthenticated writes on a non-loopback bind (trusted lab only)")
    wd.set_defaults(func=cmd_world)

    lf = sub.add_parser("life", help="wake a Body from its home, let it live a burst, save it (heartbeat)")
    lf.add_argument("action", choices=["wake", "status"])
    lf.add_argument("--home", default="./home", help="the organism's home directory (its Matter between wakes)")
    lf.add_argument("--ticks", type=int, default=60, help="ticks to live in this wake")
    lf.add_argument("--role", default="general", help="role at birth (ignored when the organism already exists)")
    lf.add_argument("--brain", default="rule", choices=["rule", "offline", "local", "free", "cascade", "living"],
                    help="brain for this wake (living: Workers AI, local model, capped Claude, dreams)")
    lf.add_argument("--host", default="local", help="name of the host this wake runs on (journal only)")
    lf.set_defaults(func=cmd_life)

    dr = sub.add_parser("dreams", help="list or answer the questions a Body could not settle on its own")
    dr.add_argument("action", choices=["list", "answer", "import"])
    dr.add_argument("--home", default="./home")
    dr.add_argument("--key", help="dream key (from dreams list)")
    dr.add_argument("--label", help="the answer: one of the dream's allowed labels")
    dr.add_argument("--summary", help="one short sentence of reasoning")
    dr.add_argument("--file", help="JSON lines of {key, label, summary} to import (dreams import)")
    dr.set_defaults(func=cmd_dreams)

    br = sub.add_parser("brains", help="ask each configured brain one small question (no secrets printed)")
    br.add_argument("action", choices=["check"])
    br.add_argument("--home", default="./home")
    br.set_defaults(func=cmd_brains)

    se = sub.add_parser("senses", help="let the world into a Body's home (read-only)")
    se.add_argument("source", choices=["github"])
    se.add_argument("--home", default="./home")
    se.add_argument("--repo", required=True, help="owner/name of the repository to look at")
    se.add_argument("--token-env", default="GITHUB_TOKEN",
                    help="environment variable holding a read-only token (optional)")
    se.set_defaults(func=cmd_senses)

    pc = sub.add_parser("practice", help="practice on a public project's already-sorted issues (read-only trial)")
    pc.add_argument("action", choices=["wake", "status"])
    pc.add_argument("--home", default="./practice-home", help="the practice Body's own home (never the real one)")
    pc.add_argument("--ticks", type=int, default=120)
    pc.add_argument("--brain", default="rule", choices=["rule", "living"],
                    help="living: the free brains only (Workers AI, local model, rules); never Claude")
    pc.add_argument("--host", default="local")
    pc.add_argument("--token-env", default="GITHUB_TOKEN", help="environment variable holding a read-only token")
    pc.set_defaults(func=cmd_practice)

    obs = sub.add_parser("observatory", help="serve the Living World Observatory web UI and API")
    obs.add_argument("--host", default="127.0.0.1", help="bind host (default: 127.0.0.1)")
    obs.add_argument("--port", type=int, default=8888, help="bind port (default: 8888)")
    obs.add_argument("--world", help="optional SharedWorld HTTP base URL (e.g. http://127.0.0.1:8787)")
    obs.add_argument("--world-state", help="optional local SharedWorld state JSON path")
    obs.add_argument("--state-dir", action="append", help="optional local organism state directory (repeatable)")
    obs.add_argument("--demo", action="store_true", help="run live simulated cosmos with multi-Body organisms")
    obs.add_argument("--incus", action="store_true", help="discover live bb-* Incus containers on this host")
    obs.add_argument("--interval", type=float, default=2.5, help="seconds between demo heartbeat ticks")
    obs.add_argument("--write-token", default=None,
                     help="token that guards writes (default: $BIGBANG_WRITE_TOKEN)")
    obs.add_argument("--insecure-open-door", action="store_true",
                     help="allow unauthenticated writes on a non-loopback bind (trusted lab only)")
    obs.set_defaults(func=cmd_observatory)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (FileExistsError, FileNotFoundError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
