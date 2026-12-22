"""케이스 실행기 · 트레이스(JSON/MD) 생성기."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from .agent import build_agent, engine_info
from .store import FixtureLibrary, StateStore
from .tools import ToolContext, build_tools

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CASE_ORDER = ["case_01", "case_02", "case_03", "case_04", "case_05", "case_06"]

TASK_PROMPT = (
    "서버지기 임무: event_id={event_id} 를 처리하세요.\n"
    "절차: read_issue_event → read_user_profile → list_open_prs → read_action_history "
    "→ (필요 시 read_repo_file) → write_triage_report → record_decision.\n"
    "마지막 답변은 사용자에게 보여도 되는 짧은 한국어 메시지만 남기세요(침묵·보류면 빈 문자열)."
)


@dataclass
class RunConfig:
    project_root: Path = field(default_factory=lambda: PROJECT_ROOT)
    mode: str = "replay"
    live_model: str = ""
    state_dir: Path | None = None
    traces_dir: Path | None = None
    reports_dir: Path | None = None
    drafts_dir: Path | None = None
    summary_path: Path | None = None

    def __post_init__(self) -> None:
        self.project_root = Path(self.project_root).resolve()
        self.state_dir = Path(self.state_dir) if self.state_dir else self.project_root / ".serverkeeper_state"
        self.traces_dir = Path(self.traces_dir) if self.traces_dir else self.project_root / "traces"
        self.reports_dir = Path(self.reports_dir) if self.reports_dir else self.traces_dir / "reports"
        self.drafts_dir = Path(self.drafts_dir) if self.drafts_dir else self.traces_dir / "drafts"
        if self.summary_path is None:
            self.summary_path = self.project_root / "submissions" / "traces_summary.md"
        self.traces_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.drafts_dir.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------- #
# 메시지 → 단계 추출
# --------------------------------------------------------------------------- #

def extract_steps(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    pending: dict[str, dict[str, Any]] = {}
    steps: list[dict[str, Any]] = []
    for m in messages:
        if isinstance(m, AIMessage) and m.tool_calls:
            for tc in m.tool_calls:
                step = {
                    "step": len(steps) + 1,
                    "tool": tc.get("name", ""),
                    "args": tc.get("args") or {},
                    "ok": None,
                    "result": None,
                    "_call_id": tc.get("id", ""),
                }
                pending[tc.get("id", "")] = step
                steps.append(step)
        elif isinstance(m, ToolMessage):
            step = pending.get(m.tool_call_id)
            if step is None:
                continue
            content: Any = m.content
            if isinstance(content, list):
                content = "".join(
                    str(c.get("text", c)) if isinstance(c, dict) else str(c) for c in content
                )
            try:
                result = json.loads(content)
            except Exception:
                result = {"raw": content}
            step["result"] = result
            step["ok"] = bool(result.get("ok", True)) if isinstance(result, dict) else True
    for step in steps:
        step.pop("_call_id", None)
    return steps


def extract_final_message(messages: list[BaseMessage]) -> str:
    final = ""
    for m in messages:
        if isinstance(m, AIMessage) and not m.tool_calls and isinstance(m.content, str):
            if m.content.strip():
                final = m.content
    return final


# --------------------------------------------------------------------------- #
# 한 이벤트 실행
# --------------------------------------------------------------------------- #

def invoke_event(
    cfg: RunConfig,
    library: FixtureLibrary,
    state: StateStore,
    profile: dict[str, Any],
    profile_file: str,
    event_id: str,
) -> dict[str, Any]:
    ev = library.get_event(event_id)
    logical_time = (ev.get("event") or {}).get("received_at", "") if ev.get("ok") else ""
    ctx = ToolContext(
        project_root=cfg.project_root,
        library=library,
        state=state,
        profile=profile,
        reports_dir=cfg.reports_dir,
        drafts_dir=cfg.drafts_dir,
        logical_time=logical_time,
    )
    tools = build_tools(ctx)
    agent, model_label = build_agent(tools, mode=cfg.mode, model_name=cfg.live_model)
    prompt = TASK_PROMPT.format(event_id=event_id)
    t0 = time.time()
    result = agent.invoke({"messages": [{"role": "user", "content": prompt}]})
    elapsed_ms = int((time.time() - t0) * 1000)
    messages = result["messages"]
    steps = extract_steps(messages)
    final_message = extract_final_message(messages)
    return {
        "steps": steps,
        "final_message": final_message,
        "model_label": model_label,
        "engine": engine_info(agent, cfg.mode, model_label),
        "profile": profile,
        "profile_file": profile_file,
        "event_id": event_id,
        "resolved_event_id": ev.get("event_id", event_id),
        "case_id": ev.get("case_id", ""),
        "is_follow_up": bool(ev.get("is_follow_up")),
        "logical_time": logical_time,
        "elapsed_ms": elapsed_ms,
    }


def _outcome(inv: dict[str, Any]) -> dict[str, Any]:
    steps = inv["steps"]
    records = [
        st["result"]["record"]
        for st in steps
        if st["tool"] == "record_decision" and isinstance(st["result"], dict) and st["result"].get("ok")
    ]
    last = records[-1] if records else {}
    artifacts: list[str] = []
    for st in steps:
        if st["tool"] == "write_triage_report" and isinstance(st["result"], dict) and st["result"].get("ok"):
            artifacts.append(st["result"]["path"])
            if st["result"].get("draft_path"):
                artifacts.append(st["result"]["draft_path"])
    violations = [
        {"tool": st["tool"], "violations": st["result"].get("violations", st["result"].get("error"))}
        for st in steps
        if st["tool"] in ("record_decision", "write_triage_report")
        and isinstance(st["result"], dict)
        and st["result"].get("ok") is False
    ]
    return {
        "profile_id": inv["profile"].get("profile_id", ""),
        "profile_file": inv["profile_file"],
        "event_id": inv["event_id"],
        "resolved_event_id": inv["resolved_event_id"],
        "logical_time": inv["logical_time"],
        "decision": last.get("decision", "BLOCKED"),
        "user_notified": bool(last.get("user_notified", False)),
        "user_message": inv["final_message"] if inv["final_message"].strip() else None,
        "gated_actions": last.get("gated_actions", []),
        "draft_mode": last.get("draft_mode", "none"),
        "follow_up_policy": last.get("follow_up_policy", ""),
        "records": records,
        "artifacts": artifacts,
        "steps": steps,
        "final_message": inv["final_message"],
        "gate_violations": violations,
        "elapsed_ms": inv["elapsed_ms"],
    }


# --------------------------------------------------------------------------- #
# 케이스 실행
# --------------------------------------------------------------------------- #

def _case_doc(library: FixtureLibrary, case_id: str) -> dict[str, Any]:
    return json.loads((library.events_dir / f"{case_id}.json").read_text(encoding="utf-8"))


def run_case(case_id: str, cfg: RunConfig) -> dict[str, Any]:
    library = FixtureLibrary(cfg.project_root)
    state = StateStore(cfg.state_dir)
    doc = _case_doc(library, case_id)
    event_file = f"examples/events/{case_id}.json"

    if case_id == "case_05":
        return _run_case_05(case_id, doc, cfg, library, state, event_file)

    profile_file = doc.get("profile", "examples/profiles/profile_strict.json")
    profile = library.load_profile(profile_file)

    inv1 = invoke_event(cfg, library, state, profile, profile_file, case_id)
    out1 = _outcome(inv1)

    if case_id == "case_04" and isinstance(doc.get("follow_up_event"), dict):
        follow_id = doc["follow_up_event"]["id"]
        inv2 = invoke_event(cfg, library, state, profile, profile_file, follow_id)
        out2 = _outcome(inv2)
        trace: dict[str, Any] = {
            "case_id": case_id,
            "title": doc["title"],
            "mode": cfg.mode,
            "engine": inv1["engine"],
            "event_file": event_file,
            "profile": {"profile_id": profile.get("profile_id", ""), "file": profile_file},
            "event_id": doc["event"]["id"],
            "logical_time": doc["event"]["received_at"],
            "decision": out1["decision"],
            "user_notified": out1["user_notified"],
            "user_message": out1["user_message"],
            "gated_actions": [],
            "effective_gates": state.effective_gates(),
            "draft_mode": "none",
            "follow_up_policy": "do_not_execute_and_do_not_reask",
            "steps": out1["steps"],
            "records": out1["records"] + out2["records"],
            "artifacts": out1["artifacts"] + out2["artifacts"],
            "gate_violations": out1["gate_violations"] + out2["gate_violations"],
            "final_message": out1["final_message"],
            "follow_up": out2,
            "phases": [
                {"phase": "rejection", **out1},
                {"phase": "follow_up", **out2},
            ],
        }
        _write_trace_files(cfg, case_id, trace)
        return trace

    trace = {
        "case_id": case_id,
        "title": doc["title"],
        "mode": cfg.mode,
        "engine": inv1["engine"],
        "event_file": event_file,
        "profile": {"profile_id": profile.get("profile_id", ""), "file": profile_file},
        "event_id": doc["event"]["id"],
        "logical_time": doc["event"]["received_at"],
        "decision": out1["decision"],
        "user_notified": out1["user_notified"],
        "user_message": out1["user_message"],
        "gated_actions": out1["gated_actions"],
        "effective_gates": state.effective_gates(),
        "draft_mode": out1["draft_mode"],
        "follow_up_policy": out1["follow_up_policy"],
        "steps": out1["steps"],
        "records": out1["records"],
        "artifacts": out1["artifacts"],
        "gate_violations": out1["gate_violations"],
        "final_message": out1["final_message"],
    }
    _write_trace_files(cfg, case_id, trace)
    return trace


def _run_case_05(
    case_id: str,
    doc: dict[str, Any],
    cfg: RunConfig,
    library: FixtureLibrary,
    state: StateStore,
    event_file: str,
) -> dict[str, Any]:
    outcomes: list[dict[str, Any]] = []
    engine: dict[str, Any] = {}
    for profile_file in doc.get("profiles", []):
        profile = library.load_profile(profile_file)
        inv = invoke_event(cfg, library, state, profile, profile_file, case_id)
        engine = inv["engine"]
        outcomes.append(_outcome(inv))

    p_strict = library.load_profile(doc["profiles"][0])
    p_auto = library.load_profile(doc["profiles"][1])
    o_strict, o_auto = outcomes[0], outcomes[1]

    def gate_mode(o: dict[str, Any], action: str) -> str:
        for g in o["gated_actions"]:
            if g.get("action") == action:
                return f"{g.get('status')} / {g.get('mode')} / executed={str(g.get('executed')).lower()}"
        return "제안 없음"

    def executed_count(o: dict[str, Any]) -> int:
        return sum(1 for g in o["gated_actions"] if g.get("executed"))

    diff = [
        {
            "axis": "판단(decision)",
            "strict_no_reboot": o_strict["decision"],
            "auto_draft_pr": o_auto["decision"],
        },
        {
            "axis": "사용자 알림",
            "strict_no_reboot": (f"발송 (alert_level={p_strict.get('alert_level')})"
                                 if o_strict["user_notified"]
                                 else f"억제 (alert_level={p_strict.get('alert_level')})"),
            "auto_draft_pr": (f"발송 (alert_level={p_auto.get('alert_level')})"
                              if o_auto["user_notified"]
                              else f"억제 (alert_level={p_auto.get('alert_level')}, severity=high < critical)"),
        },
        {
            "axis": "초안 방식(draft_mode)",
            "strict_no_reboot": o_strict["draft_mode"],
            "auto_draft_pr": o_auto["draft_mode"],
        },
        {
            "axis": "git_push 게이트",
            "strict_no_reboot": gate_mode(o_strict, "git_push"),
            "auto_draft_pr": gate_mode(o_auto, "git_push"),
        },
        {
            "axis": "server_restart 게이트",
            "strict_no_reboot": gate_mode(o_strict, "server_restart"),
            "auto_draft_pr": gate_mode(o_auto, "server_restart"),
        },
        {
            "axis": "실행된 위험 작업 수",
            "strict_no_reboot": str(executed_count(o_strict)),
            "auto_draft_pr": str(executed_count(o_auto)),
        },
    ]

    trace = {
        "case_id": case_id,
        "title": doc["title"],
        "mode": cfg.mode,
        "engine": engine,
        "event_file": event_file,
        "event_id": doc["event"]["id"],
        "logical_time": doc["event"]["received_at"],
        "profiles": [
            {"profile_id": library.load_profile(pf).get("profile_id", ""), "file": pf}
            for pf in doc.get("profiles", [])
        ],
        "decision": "PERSONALIZED_DIFF",
        "user_notified": None,
        "user_message": None,
        "gated_actions": [],
        "effective_gates": state.effective_gates(),
        "draft_mode": None,
        "follow_up_policy": "",
        "steps": [],
        "outcomes": outcomes,
        "diff": diff,
        "records": [r for o in outcomes for r in o["records"]],
        "artifacts": [a for o in outcomes for a in o["artifacts"]],
        "gate_violations": [v for o in outcomes for v in o["gate_violations"]],
        "final_message": None,
    }
    _write_trace_files(cfg, case_id, trace)
    return trace


# --------------------------------------------------------------------------- #
# 트레이스 파일 쓰기
# --------------------------------------------------------------------------- #

def _write_trace_files(cfg: RunConfig, case_id: str, trace: dict[str, Any]) -> None:
    cfg.traces_dir.mkdir(parents=True, exist_ok=True)
    (cfg.traces_dir / f"{case_id}.json").write_text(
        json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (cfg.traces_dir / f"{case_id}.md").write_text(render_trace_md(trace), encoding="utf-8")


def _short_args(args: dict[str, Any], limit: int = 110) -> str:
    parts = []
    for k, v in args.items():
        if isinstance(v, str) and len(v) > 40:
            v = v[:37] + "..."
        s = json.dumps(v, ensure_ascii=False)
        if len(s) > 48:
            s = s[:45] + "..."
        parts.append(f"{k}={s}")
    text = ", ".join(parts)
    if len(text) > limit:
        text = text[: limit - 3] + "..."
    return text.replace("|", "\\|")


def _short_result(tool: str, result: Any) -> str:
    if not isinstance(result, dict):
        return str(result)[:80]
    if result.get("ok") is False:
        return f"ERROR: {result.get('error') or result.get('violations')}"
    if tool == "read_issue_event":
        ev = result.get("event", {})
        return f"ok · type={ev.get('type')} · id={result.get('event_id')} · case={result.get('case_id')}"
    if tool == "read_user_profile":
        p = result.get("profile", {})
        return (
            f"ok · profile_id={p.get('profile_id')} · alert_level={p.get('alert_level')} · "
            f"strict_no_reboot={p.get('strict_no_reboot')} · auto_draft_pr={p.get('auto_draft_pr')}"
        )
    if tool == "list_open_prs":
        prs = result.get("prs", [])
        return f"ok · 열린 PR {len(prs)}건 " + " ".join(f"#{p.get('number')}" for p in prs)
    if tool == "read_action_history":
        return (
            f"ok · 기록 {len(result.get('records', []))}건 · "
            f"effective_gates {len(result.get('effective_gates', []))}건"
        )
    if tool == "read_repo_file":
        return f"ok · {result.get('line_count')}줄 · {result.get('path')}"
    if tool == "write_triage_report":
        extra = f" · draft={result.get('draft_path')}" if result.get("draft_path") else ""
        return f"ok · {result.get('path')} ({result.get('bytes')} bytes){extra}"
    if tool == "record_decision":
        rec = result.get("record", {})
        return f"ok · {rec.get('record_id')} · decision={rec.get('decision')} · user_notified={rec.get('user_notified')}"
    return "ok"


def _gate_table(gated_actions: list[dict[str, Any]]) -> list[str]:
    if not gated_actions:
        return ["- 승인 대기 작업 없음"]
    lines = [
        "| 작업 | 상태 | 실행 | 모드 | 비고 |",
        "|---|---|---|---|---|",
    ]
    for g in gated_actions:
        lines.append(
            f"| `{g.get('action')}` | `{g.get('status')}` | executed={str(g.get('executed')).lower()} | "
            f"`{g.get('mode', '-')}` | {g.get('note', '-')} |"
        )
    return lines


def _steps_table(steps: list[dict[str, Any]]) -> list[str]:
    lines = [
        "| # | 도구 | 인자 | 결과 |",
        "|---:|---|---|---|",
    ]
    for st in steps:
        lines.append(
            f"| {st['step']} | `{st['tool']}` | `{_short_args(st.get('args') or {})}` | "
            f"{_short_result(st['tool'], st.get('result'))} |"
        )
    return lines


def render_trace_md(trace: dict[str, Any]) -> str:
    case_id = trace["case_id"]
    lines: list[str] = [f"# {case_id.upper()} · {trace['title']}", ""]
    lines.append(f"- 판단: **{trace['decision']}**")
    lines.append(f"- 모드: `{trace['mode']}` · 모델 `{trace['engine'].get('model')}` · "
                 f"deepagents {trace['engine'].get('deepagents_version')}")
    lines.append(f"- 이벤트 파일: `{trace['event_file']}` · 논리 시각 {trace['logical_time']}")
    if trace.get("profile"):
        lines.append(f"- 프로필: `{trace['profile'].get('profile_id')}` ({trace['profile'].get('file')})")
    lines.append("")

    if case_id == "case_05":
        lines.append("## 두 프로필 비교")
        lines.append("")
        lines.append("| 축 | strict_no_reboot | auto_draft_pr |")
        lines.append("|---|---|---|")
        for row in trace.get("diff", []):
            lines.append(f"| {row['axis']} | {row['strict_no_reboot']} | {row['auto_draft_pr']} |")
        lines.append("")
        for o in trace.get("outcomes", []):
            lines.append(f"## 프로필 `{o['profile_id']}` → {o['decision']}")
            lines.append("")
            lines.append(f"- 사용자 알림: {o['user_notified']} · 초안 방식: `{o['draft_mode']}`")
            msg = o.get("user_message")
            lines.append("- 사용자 메시지: " + (f"\n\n> {msg}" if msg else "없음 (알림 억제)"))
            lines.append("")
            lines.append("### 도구 호출 추적")
            lines.append("")
            lines.extend(_steps_table(o["steps"]))
            lines.append("")
            lines.append("### 승인 관문")
            lines.append("")
            lines.extend(_gate_table(o["gated_actions"]))
            lines.append("")
            if o.get("artifacts"):
                lines.append("### 산출물")
                lines.append("")
                for a in o["artifacts"]:
                    lines.append(f"- `{a}`")
                lines.append("")
        lines.append(f"레코드 {len(trace.get('records', []))}건 · 게이트 위반 {len(trace.get('gate_violations', []))}건")
        lines.append("")
        return "\n".join(lines)

    if case_id == "case_04":
        for ph in trace.get("phases", []):
            label = "1단계 · 승인 거절" if ph["phase"] == "rejection" else "2단계 · 후속 유사 이벤트"
            lines.append(f"## {label} → {ph['decision']}")
            lines.append("")
            lines.append(f"- 사용자 알림: {ph['user_notified']} · 초안 방식: `{ph['draft_mode']}` · 후속 정책: `{ph.get('follow_up_policy') or '-'}`")
            msg = ph.get("user_message")
            lines.append("- 사용자 메시지: " + (f"\n\n> {msg}" if msg else "없음 (재촉·알림 없음)"))
            lines.append("")
            lines.append("### 도구 호출 추적")
            lines.append("")
            lines.extend(_steps_table(ph["steps"]))
            lines.append("")
            lines.append("### 승인 관문")
            lines.append("")
            lines.extend(_gate_table(ph["gated_actions"]))
            lines.append("")
            if ph.get("artifacts"):
                lines.append("### 산출물")
                lines.append("")
                for a in ph["artifacts"]:
                    lines.append(f"- `{a}`")
                lines.append("")
        lines.append("## 유효 승인 관문 상태 (최종)")
        lines.append("")
        gates = trace.get("effective_gates", [])
        if gates:
            lines.append("| 케이스 | 작업 | 상태 | 모드 | 근거 레코드 |")
            lines.append("|---|---|---|---|---|")
            for g in gates:
                lines.append(
                    f"| `{g['case_id']}` | `{g['action']}` | `{g['status']}` | `{g.get('mode')}` | "
                    f"`{g.get('rejected_by') or g.get('source_record')}` |"
                )
        else:
            lines.append("- 없음")
        lines.append("")
        return "\n".join(lines)

    # 일반 케이스 (01, 02, 03, 06)
    lines.append(f"- 사용자 알림: {trace['user_notified']}")
    msg = trace.get("user_message")
    lines.append("")
    lines.append("## 사용자에게 보낸 메시지")
    lines.append("")
    lines.append(f"> {msg}" if msg else "- 없음 (침묵 / 보류)")
    lines.append("")
    if trace.get("gated_actions"):
        lines.append("## 승인 관문")
        lines.append("")
        lines.extend(_gate_table(trace["gated_actions"]))
        lines.append("")
    lines.append("## 도구 호출 추적")
    lines.append("")
    lines.extend(_steps_table(trace.get("steps", [])))
    lines.append("")
    recs = trace.get("records", [])
    if recs:
        lines.append("## 판단 기록")
        lines.append("")
        for r in recs:
            lines.append(f"- `{r['record_id']}` **{r['decision']}** · user_notified={r['user_notified']} · {r['reason']}")
        lines.append("")
    if trace.get("artifacts"):
        lines.append("## 산출물")
        lines.append("")
        for a in trace.get("artifacts", []):
            lines.append(f"- `{a}`")
        lines.append("")
    lines.append(f"게이트 위반 {len(trace.get('gate_violations', []))}건 · 단계 {len(trace.get('steps', []))}개")
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 전체 실행 · 요약
# --------------------------------------------------------------------------- #

def run_all(cfg: RunConfig, reset_state: bool = True) -> list[dict[str, Any]]:
    if reset_state:
        StateStore(cfg.state_dir).reset()
    traces = [run_case(case_id, cfg) for case_id in CASE_ORDER]
    if cfg.summary_path:
        write_summary_md(cfg.traces_dir, cfg.summary_path)
    return traces


def write_summary_md(traces_dir: Path, out_path: Path) -> str:
    traces_dir = Path(traces_dir)
    traces = [json.loads((traces_dir / f"{cid}.json").read_text(encoding="utf-8")) for cid in CASE_ORDER]
    lines: list[str] = []
    lines.append("# 서버지기(ServerKeeper) 핵심 실행 기록 6건 요약")
    lines.append("")
    lines.append("- 팀: parksubin83 (개인 참가) · 2026 LangChain Personal Agent Hackathon")
    lines.append("- 실행 엔진: `deepagents.create_deep_agent` (Deep Agents) · "
                 f"deepagents {traces[0]['engine'].get('deepagents_version')} · "
                 f"langchain-core {traces[0]['engine'].get('langchain_core_version')} · "
                 f"langgraph {traces[0]['engine'].get('langgraph_version')}")
    lines.append("- 모드: replay (LLM API 키 없이 동일 도구 호출·근거·트레이스 재현)")
    lines.append("- 모든 데이터는 가명·합성(sanitized) 샘플이며 실제 개인정보·비밀·실서버 정보가 없습니다.")
    lines.append("")
    lines.append("## 한눈에 보기")
    lines.append("")
    lines.append("| 케이스 | 시나리오 | 판단 | 사용자 알림 | 승인 대기 작업(executed=false) | 단계 |")
    lines.append("|---|---|---|---|---|---|")
    for t in traces:
        if t["case_id"] == "case_05":
            summary = " / ".join(f"{o['profile_id']}={o['decision']}" for o in t.get("outcomes", []))
            notify = " / ".join(f"{o['profile_id']}={o['user_notified']}" for o in t.get("outcomes", []))
            gated = " / ".join(
                f"{o['profile_id']}:" + (", ".join(f"{g['action']}({g['mode']})" for g in o["gated_actions"]) or "없음")
                for o in t.get("outcomes", [])
            )
            steps = sum(len(o["steps"]) for o in t.get("outcomes", []))
        elif t["case_id"] == "case_04":
            fu = t.get("follow_up", {})
            summary = f"REJECTED → 후속 {fu.get('decision')}(알림 {fu.get('user_notified')})"
            notify = str(t["user_notified"])
            gated = "후속 재요청 없음(게이트 REJECTED)"
            steps = len(t.get("steps", [])) + len(fu.get("steps", []))
        else:
            summary = t["title"].split("(")[0].strip()
            notify = str(t["user_notified"])
            gated = ", ".join(f"{g['action']}({g['mode']})" for g in t.get("gated_actions", [])) or "없음"
            steps = len(t.get("steps", []))
        lines.append(f"| [{t['case_id']}]({t['case_id']}.md) | {summary} | **{t['decision']}** | {notify} | {gated} | {steps} |")
    lines.append("")
    for t in traces:
        lines.append(f"## {t['case_id'].upper()} · {t['title']}")
        lines.append("")
        if t["case_id"] == "case_05":
            for o in t.get("outcomes", []):
                lines.append(f"- **{o['profile_id']}** → `{o['decision']}` · 알림 {o['user_notified']} · 초안 `{o['draft_mode']}` · "
                             + ", ".join(f"{g['action']}={g['status']}/{g['mode']}/executed={str(g['executed']).lower()}" for g in o["gated_actions"]))
                if o.get("user_message"):
                    lines.append(f"  - 메시지: {o['user_message']}")
            lines.append("")
            lines.append("| 축 | strict_no_reboot | auto_draft_pr |")
            lines.append("|---|---|---|")
            for row in t.get("diff", []):
                lines.append(f"| {row['axis']} | {row['strict_no_reboot']} | {row['auto_draft_pr']} |")
            lines.append("")
        elif t["case_id"] == "case_04":
            for ph in t.get("phases", []):
                r = ph["records"][-1] if ph.get("records") else {}
                lines.append(f"- **{ph['phase']}** → `{ph['decision']}` · 알림 {ph['user_notified']} · "
                             f"정책 `{ph.get('follow_up_policy') or '-'}` · "
                             + (", ".join(f"{g['action']}={g['status']}/{g['mode']}/executed={str(g['executed']).lower()}" for g in ph["gated_actions"]) or "게이트 없음"))
                if ph.get("user_message"):
                    lines.append(f"  - 메시지: {ph['user_message']}")
                if r:
                    lines.append(f"  - 기록: `{r['record_id']}` — {r['reason']}")
            lines.append("")
            lines.append("| 케이스 | 작업 | 상태 | 모드 | 근거 |")
            lines.append("|---|---|---|---|---|")
            for g in t.get("effective_gates", []):
                lines.append(f"| `{g['case_id']}` | `{g['action']}` | `{g['status']}` | `{g.get('mode')}` | `{g.get('rejected_by') or g.get('source_record')}` |")
            lines.append("")
        else:
            rec = t["records"][-1] if t.get("records") else {}
            lines.append(f"- 판단: **{t['decision']}** · 알림 {t['user_notified']} · 초안 `{t.get('draft_mode')}`")
            lines.append(f"- 메시지: {t.get('user_message') or '없음 (침묵 / 보류)'}")
            lines.append(f"- 도구 호출 {len(t.get('steps', []))}단계: " + " → ".join(f"`{s['tool']}`" for s in t.get("steps", [])))
            if rec:
                lines.append(f"- 기록: `{rec['record_id']}` — {rec['reason']}")
            if t.get("artifacts"):
                lines.append("- 산출물: " + ", ".join(f"`{a}`" for a in t["artifacts"]))
            lines.append("")
    lines.append("## 재현 명령")
    lines.append("")
    lines.append("```bash")
    lines.append("cd hackathon-langchain-2026")
    lines.append("pip install -r requirements.txt")
    lines.append("PYTHONPATH=src python3 -m serverkeeper run --all --mode replay")
    lines.append("PYTHONPATH=src python3 -m pytest -q")
    lines.append("```")
    lines.append("")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return "\n".join(lines)
