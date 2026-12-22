"""서버지기 CLI.

    PYTHONPATH=src python3 -m serverkeeper run --all --mode replay
    PYTHONPATH=src python3 -m serverkeeper run --case case_01 --mode replay
    PYTHONPATH=src python3 -m serverkeeper run --case case_01 --mode live --model anthropic:claude-sonnet-4-5
    PYTHONPATH=src python3 -m serverkeeper verify
    PYTHONPATH=src python3 -m serverkeeper gate-check
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from .agent import live_env_check
from .runner import (
    CASE_ORDER,
    PROJECT_ROOT,
    RunConfig,
    run_all,
    run_case,
    write_summary_md,
)
from .store import FixtureLibrary, StateStore
from .tools import ToolContext, build_tools


def _trace_signature(trace: dict[str, Any]) -> dict[str, Any]:
    """결정론 재현 검증용 서명(경로·시간 제외)."""
    base = {
        "decision": trace.get("decision"),
        "mode": trace.get("mode"),
    }
    if trace.get("case_id") == "case_05":
        base["outcomes"] = [
            {
                "profile_id": o["profile_id"],
                "decision": o["decision"],
                "user_notified": o["user_notified"],
                "draft_mode": o["draft_mode"],
                "gated": [(g["action"], g["status"], g["executed"], g.get("mode")) for g in o["gated_actions"]],
                "tools": [s["tool"] for s in o["steps"]],
                "message": o.get("user_message"),
            }
            for o in trace.get("outcomes", [])
        ]
        return base
    phases = trace.get("phases") or [trace]
    base["phases"] = [
        {
            "decision": p.get("decision"),
            "user_notified": p.get("user_notified"),
            "draft_mode": p.get("draft_mode"),
            "follow_up_policy": p.get("follow_up_policy", ""),
            "gated": [(g["action"], g["status"], g["executed"], g.get("mode")) for g in p.get("gated_actions", [])],
            "tools": [s["tool"] for s in p.get("steps", [])],
            "message": p.get("user_message"),
        }
        for p in phases
    ]
    return base


def _print_trace_line(trace: dict[str, Any]) -> None:
    cid = trace["case_id"]
    if cid == "case_05":
        outs = " / ".join(
            f"{o['profile_id']}={o['decision']}(notify={o['user_notified']}, draft={o['draft_mode']})"
            for o in trace.get("outcomes", [])
        )
        steps = sum(len(o["steps"]) for o in trace.get("outcomes", []))
        print(f"[{cid}] {trace['decision']}  {outs}  steps={steps}  -> traces/{cid}.json")
        return
    if cid == "case_04":
        fu = trace.get("follow_up", {})
        steps = len(trace.get("steps", [])) + len(fu.get("steps", []))
        print(
            f"[{cid}] {trace['decision']}  notify={trace['user_notified']}  "
            f"follow_up={fu.get('decision')}(notify={fu.get('user_notified')}, gated={len(fu.get('gated_actions', []))})  "
            f"steps={steps}  -> traces/{cid}.json"
        )
        return
    gated = ", ".join(f"{g['action']}:{g['status']}/{g.get('mode')}" for g in trace.get("gated_actions", [])) or "-"
    print(
        f"[{cid}] {trace['decision']}  notify={trace['user_notified']}  gated=[{gated}]  "
        f"steps={len(trace.get('steps', []))}  -> traces/{cid}.json"
    )


def cmd_run(args: argparse.Namespace) -> int:
    if args.mode == "live":
        ok, keyname = live_env_check()
        if not ok:
            print(
                "live 모드에는 API 키가 필요합니다: " + keyname + "\n"
                "  예) export ANTHROPIC_API_KEY=... ; "
                "PYTHONPATH=src python3 -m serverkeeper run --case case_01 --mode live"
            )
            return 2
    cfg = RunConfig(
        project_root=PROJECT_ROOT,
        mode=args.mode,
        live_model=args.model or "",
        state_dir=Path(args.state_dir) if args.state_dir else None,
        traces_dir=Path(args.traces_dir) if args.traces_dir else None,
        summary_path=Path(args.summary_path) if args.summary_path else None,
    )
    if args.all:
        traces = run_all(cfg, reset_state=True)
        for t in traces:
            _print_trace_line(t)
        if cfg.summary_path:
            print(f"summary -> {cfg.summary_path}")
        return 0

    case_id = args.case
    if case_id not in CASE_ORDER:
        print(f"unknown case: {case_id} (available: {', '.join(CASE_ORDER)})")
        return 2
    if args.reset_state:
        StateStore(cfg.state_dir).reset()
    if case_id == "case_04":
        records = StateStore(cfg.state_dir).records()
        if not any(r.get("case_id") == "case_01" for r in records):
            print("· case_04 는 case_01 선행 기록이 필요해 case_01 을 먼저 실행합니다.")
            t0 = run_case("case_01", cfg)
            _print_trace_line(t0)
    trace = run_case(case_id, cfg)
    _print_trace_line(trace)
    return 0


def cmd_list(_: argparse.Namespace) -> int:
    library = FixtureLibrary(PROJECT_ROOT)
    for cid in CASE_ORDER:
        doc = json.loads((library.events_dir / f"{cid}.json").read_text(encoding="utf-8"))
        ev = doc["event"]
        print(f"{cid}  [{ev.get('type')}]  {doc['title']}")
    return 0


def cmd_verify(_: argparse.Namespace) -> int:
    committed_dir = PROJECT_ROOT / "traces"
    with tempfile.TemporaryDirectory(prefix="serverkeeper-verify-") as tmp:
        tmp_path = Path(tmp)
        cfg = RunConfig(
            project_root=PROJECT_ROOT,
            mode="replay",
            state_dir=tmp_path / "state",
            traces_dir=tmp_path / "traces",
            summary_path=tmp_path / "summary.md",
        )
        fresh = {t["case_id"]: t for t in run_all(cfg, reset_state=True)}

    ok_all = True
    for cid in CASE_ORDER:
        committed_file = committed_dir / f"{cid}.json"
        if not committed_file.exists():
            print(f"[FAIL] {cid}: committed trace missing ({committed_file})")
            ok_all = False
            continue
        committed = json.loads(committed_file.read_text(encoding="utf-8"))
        same = _trace_signature(committed) == _trace_signature(fresh[cid])
        print(f"[{'OK' if same else 'DIFF'}] {cid}: {fresh[cid]['decision']}")
        ok_all = ok_all and same
    print("VERIFY:", "PASS — replay 재실행이 커밋된 트레이스와 100% 일치" if ok_all else "FAIL — 불일치 있음")
    return 0 if ok_all else 1


def cmd_gate_check(_: argparse.Namespace) -> int:
    """승인 관문이 executed=true 요청을 실제로 거부하는지 확인한다."""
    library = FixtureLibrary(PROJECT_ROOT)
    with tempfile.TemporaryDirectory(prefix="serverkeeper-gate-") as tmp:
        tmp_path = Path(tmp)
        ctx = ToolContext(
            project_root=PROJECT_ROOT,
            library=library,
            state=StateStore(tmp_path / "state"),
            profile=library.load_profile("examples/profiles/profile_strict.json"),
            reports_dir=tmp_path / "reports",
            drafts_dir=tmp_path / "drafts",
            logical_time="2026-12-22T18:22:00+09:00",
        )
        tools = {t.name: t for t in build_tools(ctx)}
        bad = tools["record_decision"].invoke({
            "case_id": "case_01",
            "decision": "DRAFT_READY",
            "reason": "관문 위반 테스트",
            "user_notified": True,
            "gated_actions": [
                {"action": "git_push", "status": "PENDING_APPROVAL", "executed": True, "mode": "after_approval"}
            ],
        })
        bad_result = json.loads(bad) if isinstance(bad, str) else bad
        good = tools["record_decision"].invoke({
            "case_id": "case_01",
            "decision": "DRAFT_READY",
            "reason": "관문 정상 기록 테스트",
            "user_notified": True,
            "gated_actions": [
                {"action": "git_push", "status": "PENDING_APPROVAL", "executed": False, "mode": "after_approval"}
            ],
        })
        good_result = json.loads(good) if isinstance(good, str) else good
        stored = StateStore(tmp_path / "state").records()
    print("executed=true 요청 →", json.dumps(bad_result, ensure_ascii=False))
    print("정상 기록 요청 →", "ok" if good_result.get("ok") else json.dumps(good_result, ensure_ascii=False))
    print(f"저장된 레코드 수: {len(stored)} (위반 요청은 저장되지 않음)")
    blocked = (not bad_result.get("ok")) and bad_result.get("error") == "APPROVAL_GATE_VIOLATION" and len(stored) == 1
    print("GATE-CHECK:", "PASS" if blocked else "FAIL")
    return 0 if blocked else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="serverkeeper", description="서버지기 (ServerKeeper) CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="케이스 1건 또는 전체 6건 실행")
    g = r.add_mutually_exclusive_group(required=True)
    g.add_argument("--case", help="케이스 id (case_01 ~ case_06)")
    g.add_argument("--all", action="store_true", help="케이스 01→06 순서로 전체 실행")
    r.add_argument("--mode", choices=["replay", "live"], default="replay")
    r.add_argument("--model", default="", help="live 모드 모델 (예: anthropic:claude-sonnet-4-5, openai:gpt-5)")
    r.add_argument("--state-dir", default="")
    r.add_argument("--traces-dir", default="")
    r.add_argument("--summary-path", default="")
    r.add_argument("--reset-state", action="store_true")
    r.set_defaults(func=cmd_run)

    l = sub.add_parser("list-cases", help="케이스 목록")
    l.set_defaults(func=cmd_list)

    v = sub.add_parser("verify", help="replay 재실행 결과와 커밋된 트레이스 비교")
    v.set_defaults(func=cmd_verify)

    gc = sub.add_parser("gate-check", help="승인 관문이 executed=true 를 거부하는지 확인")
    gc.set_defaults(func=cmd_gate_check)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
