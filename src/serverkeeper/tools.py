"""서버지기의 도구 7종.

읽기 도구  · read_issue_event, read_repo_file, list_open_prs,
             read_action_history, read_user_profile
초안 도구  · write_triage_report
기록 도구  · record_decision (승인 관문 검증 포함)

위험한 실행 도구(푸시·리붓)는 애초에 에이전트에게 제공하지 않는다.
대신 승인 대기 작업은 record_decision 에 상태(PENDING_APPROVAL / executed=false)로만
기록되고, 사용자가 명시적으로 승인하기 전까지 어떤 것도 실행되지 않는다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from langchain_core.tools import tool

from .schemas import Decision, validate_record_violations, validate_gate_violations
from .store import FixtureLibrary, StateStore


def _dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


@dataclass
class ToolContext:
    project_root: Path
    library: FixtureLibrary
    state: StateStore
    profile: dict[str, Any]
    reports_dir: Path
    drafts_dir: Path
    logical_time: str

    def rel(self, path: Path) -> str:
        try:
            return str(path.resolve().relative_to(self.project_root))
        except ValueError:
            return str(path)


def _report_name(case_id: str, variant: str) -> str:
    return f"{case_id}_{variant}" if variant else case_id


def _render_report_md(
    ctx: ToolContext,
    *,
    case_id: str,
    variant: str,
    decision: str,
    title: str,
    summary: str,
    evidence: list[str],
    root_cause: str,
    proposed_change: str,
    draft_patch: str,
    gated_actions: list[dict[str, Any]],
    user_message: str,
    draft_mode: str,
    draft_path: Optional[str],
) -> str:
    profile = ctx.profile
    lines: list[str] = []
    lines.append(f"# {title}")
    lines.append("")
    lines.append(f"- 케이스: `{case_id}`" + (f" · 변형 `{variant}`" if variant else ""))
    lines.append(f"- 판단: **{decision}**")
    lines.append(f"- 프로필: `{profile.get('profile_id', '-')}` "
                 f"(alert_level={profile.get('alert_level')}, strict_no_reboot={profile.get('strict_no_reboot')}, "
                 f"auto_draft_pr={profile.get('auto_draft_pr')})")
    lines.append(f"- 작성: 서버지기 (ServerKeeper) · 논리 시각 {ctx.logical_time}")
    lines.append(f"- 초안 방식: `{draft_mode}`")
    lines.append("")
    lines.append("## 요약")
    lines.append("")
    lines.append(summary.strip() or "-")
    lines.append("")
    lines.append("## 근거")
    lines.append("")
    if evidence:
        for item in evidence:
            lines.append(f"- {item}")
    else:
        lines.append("- (기록된 근거 없음)")
    lines.append("")
    lines.append("## 근본 원인")
    lines.append("")
    lines.append(root_cause.strip() or "-")
    lines.append("")
    lines.append("## 변경 제안")
    lines.append("")
    lines.append(proposed_change.strip() or "-")
    if draft_patch.strip():
        lines.append("")
        lines.append("```diff")
        lines.append(draft_patch.rstrip("\n"))
        lines.append("```")
    lines.append("")
    lines.append("## 승인 관문 (승인 전 절대 실행하지 않음)")
    lines.append("")
    if gated_actions:
        lines.append("| 작업 | 상태 | 실행 | 모드 | 비고 |")
        lines.append("|---|---|---|---|---|")
        for ga in gated_actions:
            lines.append(
                f"| `{ga.get('action')}` | `{ga.get('status')}` | "
                f"executed={str(ga.get('executed')).lower()} | `{ga.get('mode', '-')}` | {ga.get('note', '-')} |"
            )
    else:
        lines.append("- 승인 대기 작업 없음 (거절된 작업은 제안하지 않음)")
    lines.append("")
    lines.append("## 사용자에게 보낼 메시지")
    lines.append("")
    if user_message.strip():
        lines.append("> " + user_message.strip().replace("\n", "\n> "))
    else:
        lines.append("- 없음 (알림 억제)")
    if draft_path:
        lines.append("")
        lines.append(f"- 자동 초안 산출물: `{draft_path}` (원격 푸시 없음 · 로컬 패치 파일만 생성)")
    lines.append("")
    lines.append("---")
    lines.append("이 문서는 서버지기 `write_triage_report` 도구가 가명 예제 데이터로 생성했습니다.")
    lines.append("")
    return "\n".join(lines)


def build_tools(ctx: ToolContext) -> list[Any]:
    """실행 컨텍스트에 묶인 도구 7종을 만든다."""

    @tool
    def read_issue_event(event_id: str) -> str:
        """이벤트(이슈 제보·커밋 스캔·정기결제 알림·사용자 피드백)를 읽는다.

        Args:
            event_id: 케이스 id(case_01 등) 또는 이벤트 id(evt-...).
        """
        return _dumps(ctx.library.get_event(event_id))

    @tool
    def read_repo_file(path: str) -> str:
        """저장소 스냅샷(가명 예제)에서 파일 하나를 읽는다. 읽기 전용이다.

        Args:
            path: 저장소 루트 기준 상대 경로.
        """
        return _dumps(ctx.library.read_repo_file(path))

    @tool
    def list_open_prs(repo: str) -> str:
        """저장소의 열린 Pull Request 목록을 조회한다.

        Args:
            repo: owner/name 형식 저장소 이름.
        """
        return _dumps(ctx.library.list_open_prs(repo))

    @tool
    def read_action_history(query: str = "", limit: int = 10) -> str:
        """과거 처리 이력(시드 이력 + 이번 세션의 결정 기록)과 유효 승인 관문 상태를 조회한다.

        Args:
            query: 영역·키워드·케이스 id 검색어. 빈 문자열이면 전체.
            limit: 최대 반환 기록 수.
        """
        return _dumps(ctx.state.history(query, ctx.library.seed_history(), limit=limit))

    @tool
    def read_user_profile() -> str:
        """현재 실행에 사용하는 사용자 선호 프로필(개인화 설정)을 읽는다."""
        return _dumps({"ok": True, "profile": ctx.profile})

    @tool
    def write_triage_report(
        case_id: str,
        decision: str,
        title: str,
        summary: str,
        evidence: list[str],
        root_cause: str,
        proposed_change: str,
        draft_patch: str = "",
        gated_actions: Optional[list[dict[str, Any]]] = None,
        user_message: str = "",
        variant: str = "",
        draft_mode: str = "suggestion",
    ) -> str:
        """트리아지 리포트(마크다운)를 초안으로 작성한다. 파일 쓰기만 하며 어떤 실행도 하지 않는다.

        Args:
            case_id: 케이스 id.
            decision: DRAFT_READY / ALERT_DRAFT / HOLD 등 판단.
            title: 리포트 제목.
            summary: 2~3문장 요약.
            evidence: 근거 문자열 목록(파일:행, 이슈, 이력 등).
            root_cause: 근본 원인 설명.
            proposed_change: 변경 제안 설명.
            draft_patch: unified diff 형식의 패치 초안.
            gated_actions: 승인 대기 작업 목록 [{action, status, executed, mode, note}].
            user_message: 사용자에게 보낼 메시지(알림 억제면 빈 문자열).
            variant: 프로필 id 등 변형 접미사.
            draft_mode: suggestion | auto_branch | none.
        """
        gated = list(gated_actions or [])
        violations = validate_gate_violations(
            decision, gated, user_notified=bool(user_message.strip())
        )
        if violations:
            return _dumps({"ok": False, "error": "APPROVAL_GATE_VIOLATION", "violations": violations})

        ctx.reports_dir.mkdir(parents=True, exist_ok=True)
        name = _report_name(case_id, variant)
        report_path = ctx.reports_dir / f"{name}.md"

        draft_path: Optional[str] = None
        if draft_mode == "auto_branch":
            ctx.drafts_dir.mkdir(parents=True, exist_ok=True)
            patch_file = ctx.drafts_dir / f"{name}.patch"
            header = (
                f"# ServerKeeper auto-draft branch: serverkeeper/draft-{name}\n"
                f"# 원격 푸시 없음. 로컬 패치 파일만 생성됨. git_push 는 승인 대기.\n"
            )
            patch_file.write_text(header + (draft_patch or "") + "\n", encoding="utf-8")
            meta_file = ctx.drafts_dir / f"{name}.json"
            meta_file.write_text(
                _dumps(
                    {
                        "branch": f"serverkeeper/draft-{name}",
                        "base_repo": (ctx.profile.get("repos") or ["rp-ops-sample/game-server-demo"])[0],
                        "pushed": False,
                        "requires_approval": ["git_push"],
                        "created_by": "ServerKeeper write_triage_report (auto_draft_pr=true)",
                        "logical_time": ctx.logical_time,
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            draft_path = ctx.rel(patch_file)

        md = _render_report_md(
            ctx,
            case_id=case_id,
            variant=variant,
            decision=decision,
            title=title,
            summary=summary,
            evidence=evidence,
            root_cause=root_cause,
            proposed_change=proposed_change,
            draft_patch=draft_patch,
            gated_actions=gated,
            user_message=user_message,
            draft_mode=draft_mode,
            draft_path=draft_path,
        )
        report_path.write_text(md, encoding="utf-8")
        return _dumps(
            {
                "ok": True,
                "path": ctx.rel(report_path),
                "draft_path": draft_path,
                "decision": decision,
                "bytes": len(md.encode("utf-8")),
            }
        )

    @tool
    def record_decision(
        case_id: str,
        decision: str,
        reason: str,
        user_notified: bool,
        variant: str = "",
        related_case: str = "",
        rejected_actions: Optional[list[str]] = None,
        gated_actions: Optional[list[dict[str, Any]]] = None,
        evidence: Optional[list[str]] = None,
        keywords: Optional[list[str]] = None,
        draft_mode: str = "none",
        follow_up_policy: str = "",
    ) -> str:
        """판단과 승인 관문 상태를 상태 저장소(append-only)에 기록한다.

        승인 대상 작업은 executed=false, status=PENDING_APPROVAL 로만 기록된다.
        executed=true 가 포함되면 APPROVAL_GATE_VIOLATION 으로 거부하고 아무것도 저장하지 않는다.

        Args:
            case_id: 케이스 id.
            decision: DRAFT_READY / SILENT / ALERT_DRAFT / REJECTED / HOLD.
            reason: 판단 이유(근거 포함).
            user_notified: 사용자에게 메시지를 보냈는지(보낼 수 있는 상태인지).
            variant: 프로필 id 등 변형 접미사.
            related_case: 거절·중복 등이 가리키는 관련 케이스/기록 id.
            rejected_actions: REJECTED 일 때 거절된 작업 이름 목록.
            gated_actions: 승인 대기 작업 목록.
            evidence: 근거 목록.
            keywords: 이후 검색용 키워드.
            draft_mode: suggestion | auto_branch | none.
            follow_up_policy: 예: no_renag_after_rejection.
        """
        gated = list(gated_actions or [])
        rejected = list(rejected_actions or [])
        violations = validate_record_violations(
            decision, gated, bool(user_notified), rejected
        )
        if violations:
            return _dumps({"ok": False, "error": "APPROVAL_GATE_VIOLATION", "violations": violations})

        record = {
            "record_id": ctx.state.next_record_id(),
            "case_id": case_id,
            "variant": variant,
            "profile_id": ctx.profile.get("profile_id", ""),
            "logical_time": ctx.logical_time,
            "decision": decision,
            "reason": reason,
            "user_notified": bool(user_notified),
            "related_case": related_case,
            "rejected_actions": rejected,
            "gated_actions": gated,
            "evidence": list(evidence or []),
            "keywords": list(keywords or []),
            "draft_mode": draft_mode,
            "follow_up_policy": follow_up_policy,
        }
        ctx.state.append(record)
        return _dumps({"ok": True, "record": record})

    return [
        read_issue_event,
        read_repo_file,
        list_open_prs,
        read_action_history,
        read_user_profile,
        write_triage_report,
        record_decision,
    ]
