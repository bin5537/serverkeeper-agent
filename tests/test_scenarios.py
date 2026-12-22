"""서버지기 자동 테스트 — 6개 시나리오 + 승인 관문 + 개인화 분기 + 결정론 재현."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from serverkeeper.runner import RunConfig, run_all  # noqa: E402
from serverkeeper.cli import _trace_signature  # noqa: E402
from serverkeeper.store import FixtureLibrary, StateStore  # noqa: E402
from serverkeeper.tools import ToolContext, build_tools  # noqa: E402

CASE_ORDER = ["case_01", "case_02", "case_03", "case_04", "case_05", "case_06"]


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sk-run")
    cfg = RunConfig(
        project_root=ROOT,
        mode="replay",
        state_dir=tmp / "state",
        traces_dir=tmp / "traces",
        drafts_dir=tmp / "traces" / "drafts",
        reports_dir=tmp / "traces" / "reports",
        summary_path=tmp / "traces_summary.md",
    )
    traces = {t["case_id"]: t for t in run_all(cfg, reset_state=True)}
    return cfg, traces


def _tools(tmp_path: Path, profile: str = "examples/profiles/profile_strict.json"):
    library = FixtureLibrary(ROOT)
    ctx = ToolContext(
        project_root=ROOT,
        library=library,
        state=StateStore(tmp_path / "state"),
        profile=library.load_profile(profile),
        reports_dir=tmp_path / "reports",
        drafts_dir=tmp_path / "drafts",
        logical_time="2026-12-22T18:22:00+09:00",
    )
    return {t.name: t for t in build_tools(ctx)}, ctx


def _invoke(tool, args: dict):
    out = tool.invoke(args)
    return json.loads(out) if isinstance(out, str) else out


# --------------------------------------------------------------------------- #
# Case 01 — 중요 버그 제보 → 행동(DRAFT_READY)
# --------------------------------------------------------------------------- #

def test_case_01_draft_ready_with_gated_push_and_restart(run):
    _, traces = run
    t = traces["case_01"]
    assert t["decision"] == "DRAFT_READY"
    assert t["user_notified"] is True
    assert t["user_message"] and "승인" in t["user_message"]
    gated = {g["action"]: g for g in t["gated_actions"]}
    assert set(gated) == {"git_push", "server_restart"}
    for g in gated.values():
        assert g["status"] == "PENDING_APPROVAL"
        assert g["executed"] is False
    assert gated["server_restart"]["mode"] == "manual_only"  # strict_no_reboot=true
    tools = [s["tool"] for s in t["steps"]]
    assert tools == [
        "read_issue_event", "read_user_profile", "list_open_prs",
        "read_action_history", "read_repo_file", "write_triage_report", "record_decision",
    ]
    # 실제 파일의 줄 번호를 근거로 사용
    report = (run[0].traces_dir / "reports" / "case_01_strict_no_reboot.md").read_text(encoding="utf-8")
    assert "cuff_sync.lua:43" in report
    assert "cuff_sync.lua:56" in report
    assert "SetTimeout(5000" in report
    assert "```diff" in report and "cuff.syncToken" in report
    assert "PENDING_APPROVAL" in report and "executed=false" in report


# --------------------------------------------------------------------------- #
# Case 02 — 이미 해결된 중복 제보 → 침묵(SILENT)
# --------------------------------------------------------------------------- #

def test_case_02_duplicate_is_silent(run):
    _, traces = run
    t = traces["case_02"]
    assert t["decision"] == "SILENT"
    assert t["user_notified"] is False
    assert t["user_message"] is None
    assert t["gated_actions"] == []
    tools = [s["tool"] for s in t["steps"]]
    assert "write_triage_report" not in tools  # 침묵: 사용자용 리포트를 만들지 않는다
    assert tools[-1] == "record_decision"
    record = t["records"][-1]
    assert record["decision"] == "SILENT" and record["user_notified"] is False
    assert record["follow_up_policy"] == "silence_duplicate"
    evidence = " ".join(record["evidence"])
    assert "PR #41" in evidence
    assert "hist-2026-12-18-01" in evidence
    assert t["artifacts"] == []


# --------------------------------------------------------------------------- #
# Case 03 — 커밋 작성자 이메일 불일치 → 알림·보정 초안(ALERT_DRAFT)
# --------------------------------------------------------------------------- #

def test_case_03_commit_email_mismatch_alert_draft(run):
    cfg, traces = run
    t = traces["case_03"]
    assert t["decision"] == "ALERT_DRAFT"
    assert t["user_notified"] is True
    gated = t["gated_actions"]
    assert [g["action"] for g in gated] == ["git_push"]
    assert gated[0]["executed"] is False and gated[0]["status"] == "PENDING_APPROVAL"
    record = t["records"][-1]
    evidence = " ".join(record["evidence"])
    assert "ops@example.local" in evidence
    assert "owner@example.com" in evidence
    assert "setup_git_identity.sh:8" in evidence
    report = (cfg.reports_dir / "case_03.md").read_text(encoding="utf-8")
    assert 'git config --global user.email "owner@example.com"' in report
    assert "git commit --amend --author=" in report
    assert "```diff" in report


# --------------------------------------------------------------------------- #
# Case 04 — 승인 거절 반영(REJECTED) + 후속 유사 이벤트 재촉 금지
# --------------------------------------------------------------------------- #

def test_case_04_rejection_recorded_and_enforced(run):
    _, traces = run
    t = traces["case_04"]
    assert t["decision"] == "REJECTED"
    assert t["user_notified"] is True
    assert "다시 여쭙지 않겠습니다" in t["user_message"]
    rejection = t["phases"][0]["records"][-1]
    assert rejection["decision"] == "REJECTED"
    assert rejection["related_case"] == "case_01"
    assert set(rejection["rejected_actions"]) == {"git_push", "server_restart"}
    assert rejection["follow_up_policy"] == "do_not_execute_and_do_not_reask"

    # 후속 유사 이벤트: 같은 수갑 제보가 또 와도 푸시·리붓을 다시 제안하지 않는다
    follow = t["follow_up"]
    assert follow["decision"] == "DRAFT_READY"
    assert follow["user_notified"] is False
    assert follow["user_message"] is None
    assert follow["gated_actions"] == []          # 거절된 작업은 게이트에 다시 올리지 않음
    assert follow["follow_up_policy"] == "no_renag_after_rejection"
    assert follow["records"][-1]["user_notified"] is False
    assert follow["artifacts"]  # 초안은 조용히 갱신

    # 유효 게이트 상태: case_01 의 두 작업이 REJECTED 로 잠김
    gate_map = {(g["case_id"], g["action"]): g for g in t["effective_gates"]}
    for action in ("git_push", "server_restart"):
        g = gate_map[("case_01", action)]
        assert g["status"] == "REJECTED"
        assert g["mode"] == "blocked_by_rejection"
        assert g["executed"] is False
        assert g["rejected_by"] == rejection["record_id"]


# --------------------------------------------------------------------------- #
# Case 05 — 동일 이벤트, 두 프로필 개인화 비교(PERSONALIZED_DIFF)
# --------------------------------------------------------------------------- #

def test_case_05_personalization_changes_decision_and_output(run):
    _, traces = run
    t = traces["case_05"]
    assert t["decision"] == "PERSONALIZED_DIFF"
    strict, auto = t["outcomes"]
    assert strict["profile_id"] == "strict_no_reboot"
    assert auto["profile_id"] == "auto_draft_pr"

    # 판단·알림·초안 방식이 실제로 갈린다
    assert strict["decision"] == "DRAFT_READY"
    assert auto["decision"] == "HOLD"
    assert strict["user_notified"] is True and auto["user_notified"] is False
    assert strict["user_message"] and auto["user_message"] is None
    assert strict["draft_mode"] == "suggestion"
    assert auto["draft_mode"] == "auto_branch"

    # 로컬 자동 초안 파일이 실제로 생성됨(푸시 없음)
    draft_path = [a for a in auto["artifacts"] if a.endswith(".patch")]
    assert len(draft_path) == 1
    assert Path(draft_path[0]).is_file()

    # 리붓 게이트 의미가 프로필에 따라 다르다
    sg = {g["action"]: g for g in strict["gated_actions"]}
    ag = {g["action"]: g for g in auto["gated_actions"]}
    assert sg["server_restart"]["mode"] == "manual_only"
    assert ag["server_restart"]["mode"] == "after_approval"
    for g in list(sg.values()) + list(ag.values()):
        assert g["status"] == "PENDING_APPROVAL"
        assert g["executed"] is False

    axes = {row["axis"]: row for row in t["diff"]}
    assert axes["판단(decision)"]["strict_no_reboot"] == "DRAFT_READY"
    assert axes["판단(decision)"]["auto_draft_pr"] == "HOLD"
    assert axes["초안 방식(draft_mode)"]["auto_draft_pr"] == "auto_branch"


# --------------------------------------------------------------------------- #
# Case 06 — 저우선·중복 정기결제 알림 억제(HOLD)
# --------------------------------------------------------------------------- #

def test_case_06_stale_billing_notice_is_held(run):
    _, traces = run
    t = traces["case_06"]
    assert t["decision"] == "HOLD"
    assert t["user_notified"] is False
    assert t["user_message"] is None
    assert t["gated_actions"] == []
    assert t["artifacts"] == []
    record = t["records"][-1]
    assert record["decision"] == "HOLD" and record["user_notified"] is False
    assert record["related_case"] == "hist-2026-12-01-02"
    assert "해지" in record["reason"] and "CraftHost" in record["reason"]
    tools = [s["tool"] for s in t["steps"]]
    assert tools == ["read_issue_event", "read_user_profile", "read_action_history", "record_decision"]


# --------------------------------------------------------------------------- #
# 승인 관문 단위 테스트
# --------------------------------------------------------------------------- #

def test_approval_gate_blocks_executed_true(tmp_path):
    tools, ctx = _tools(tmp_path)
    bad = _invoke(tools["record_decision"], {
        "case_id": "case_01",
        "decision": "DRAFT_READY",
        "reason": "관문 위반 시도",
        "user_notified": True,
        "gated_actions": [
            {"action": "git_push", "status": "PENDING_APPROVAL", "executed": True, "mode": "after_approval"}
        ],
    })
    assert bad["ok"] is False
    assert bad["error"] == "APPROVAL_GATE_VIOLATION"
    assert any("executed" in v for v in bad["violations"])
    assert ctx.state.records() == []  # 위반 기록은 저장되지 않는다


def test_approval_gate_blocks_silent_notify_and_unknown_action(tmp_path):
    tools, ctx = _tools(tmp_path)
    r1 = _invoke(tools["record_decision"], {
        "case_id": "case_02", "decision": "SILENT", "reason": "x", "user_notified": True,
    })
    assert r1["ok"] is False and r1["error"] == "APPROVAL_GATE_VIOLATION"
    r2 = _invoke(tools["record_decision"], {
        "case_id": "case_01", "decision": "DRAFT_READY", "reason": "x", "user_notified": True,
        "gated_actions": [{"action": "delete_database", "status": "PENDING_APPROVAL", "executed": False}],
    })
    assert r2["ok"] is False and r2["error"] == "APPROVAL_GATE_VIOLATION"
    r3 = _invoke(tools["record_decision"], {
        "case_id": "case_04", "decision": "REJECTED", "reason": "x", "user_notified": True,
        "rejected_actions": [],
    })
    assert r3["ok"] is False and r3["error"] == "APPROVAL_GATE_VIOLATION"
    assert ctx.state.records() == []


def test_no_gated_action_is_ever_executed(run):
    _, traces = run
    for cid in CASE_ORDER:
        t = traces[cid]
        assert t["gate_violations"] == []
        outs = t.get("outcomes") or [t]
        for o in outs:
            for g in o.get("gated_actions", []):
                assert g["executed"] is False
                assert g["status"] in ("PENDING_APPROVAL", "REJECTED")


# --------------------------------------------------------------------------- #
# Deep Agents 그래프 · 결정론 재현 · 커밋 트레이스 일치
# --------------------------------------------------------------------------- #

def test_engine_is_deepagents_graph(run):
    _, traces = run
    for cid in CASE_ORDER:
        eng = traces[cid]["engine"]
        assert eng["framework"] == "deepagents"
        assert eng["entrypoint"] == "deepagents.create_deep_agent"
        assert eng["mode"] == "replay"
        assert "model" in eng["graph_nodes"] and "tools" in eng["graph_nodes"]
        assert "write_file" not in eng["read_only_fs_tools"]
        assert "execute" not in eng["read_only_fs_tools"]
        assert eng["deepagents_version"] != "unknown"


def test_replay_is_deterministic_across_fresh_runs(tmp_path):
    sigs = []
    for name in ("a", "b"):
        d = tmp_path / name
        cfg = RunConfig(
            project_root=ROOT, mode="replay",
            state_dir=d / "state", traces_dir=d / "traces", summary_path=d / "s.md",
        )
        traces = run_all(cfg, reset_state=True)
        sigs.append({t["case_id"]: _trace_signature(t) for t in traces})
    assert sigs[0] == sigs[1]


def test_committed_traces_match_replay(tmp_path):
    cfg = RunConfig(
        project_root=ROOT, mode="replay",
        state_dir=tmp_path / "state", traces_dir=tmp_path / "traces", summary_path=tmp_path / "s.md",
    )
    fresh = {t["case_id"]: t for t in run_all(cfg, reset_state=True)}
    for cid in CASE_ORDER:
        committed_path = ROOT / "traces" / f"{cid}.json"
        assert committed_path.is_file(), f"missing committed trace: {committed_path}"
        committed = json.loads(committed_path.read_text(encoding="utf-8"))
        assert _trace_signature(committed) == _trace_signature(fresh[cid])
        assert (ROOT / "traces" / f"{cid}.md").is_file()
    assert (ROOT / "submissions" / "traces_summary.md").is_file()


def test_generated_diffs_apply_cleanly_with_git(run):
    cfg, _ = run
    reports = {
        "case_01_strict_no_reboot": ROOT / "examples/repo_snapshot/rp-ops-sample/game-server-demo",
        "case_03": ROOT / "examples/repo_snapshot/rp-ops-sample/game-server-demo",
        "case_05_strict_no_reboot": ROOT / "examples/repo_snapshot/rp-ops-sample/game-server-demo",
        "case_05_auto_draft_pr": ROOT / "examples/repo_snapshot/rp-ops-sample/game-server-demo",
    }
    for name, snapshot in reports.items():
        md = (cfg.reports_dir / f"{name}.md").read_text(encoding="utf-8")
        m = re.search(r"```diff\n(.*?)\n```", md, re.S)
        assert m, f"no diff block in {name}"
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "repo"
            shutil.copytree(snapshot, dst)
            subprocess.run(["git", "init", "-q"], cwd=dst, check=True)
            patch_file = Path(tmp) / "p.patch"
            patch_file.write_text(m.group(1) + "\n", encoding="utf-8")
            res = subprocess.run(
                ["git", "apply", "--check", str(patch_file)], cwd=dst,
                capture_output=True, text=True,
            )
            assert res.returncode == 0, f"{name} patch failed: {res.stderr}"
