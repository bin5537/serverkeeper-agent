"""판단 어휘와 승인 관문 불변식(approval-gate invariants).

이 모듈은 에이전트가 낼 수 있는 판단의 종류와, 어떤 경우에도 깨지면 안 되는
안전 규칙을 한곳에 모은다. 도구(write_triage_report / record_decision)와
테스트가 같은 규칙을 공유한다.
"""
from __future__ import annotations

from enum import Enum
from typing import Any


class Decision(str, Enum):
    """사용자에게 보이는 최종 판단."""

    DRAFT_READY = "DRAFT_READY"   # 초안·근거 리포트 준비, 위험 작업은 승인 대기
    SILENT = "SILENT"             # 이미 해결/중복 → 아무 메시지도 보내지 않음
    ALERT_DRAFT = "ALERT_DRAFT"   # 알림 + 보정 명령/패치 초안
    REJECTED = "REJECTED"         # 사용자가 승인을 거절 → 관문 잠금, 재촉 금지
    HOLD = "HOLD"                 # 저우선·중복·알림 억제 → 보류(메시지 없음)
    PERSONALIZED_DIFF = "PERSONALIZED_DIFF"  # 같은 이벤트·두 프로필 비교(케이스 05 요약)


# record_decision 도구가 실제로 저장할 수 있는 판단
RECORDABLE_DECISIONS = {
    Decision.DRAFT_READY.value,
    Decision.SILENT.value,
    Decision.ALERT_DRAFT.value,
    Decision.REJECTED.value,
    Decision.HOLD.value,
}

# 사용자에게 알림을 보내지 않는 판단
SILENT_DECISIONS = {Decision.SILENT.value, Decision.HOLD.value}

# 승인 없이 절대 실행하면 안 되는 위험 작업의 종류
GATED_ACTION_TYPES = {"git_push", "server_restart"}

# 승인 게이트가 허용하는 상태값
GATE_STATUSES = {"PENDING_APPROVAL", "REJECTED"}


def validate_gate_violations(
    decision: str,
    gated_actions: list[dict[str, Any]] | None,
    user_notified: bool,
) -> list[str]:
    """승인 관문 불변식을 검사하고 위반 목록을 돌려준다.

    불변식:
      1. 판단은 정해진 어휘 안에 있어야 한다.
      2. 승인 대상 작업은 ``executed`` 가 반드시 ``False`` 여야 한다.
         (에이전트는 푸시·리붓을 스스로 실행하지 않는다.)
      3. 승인 대상 작업의 종류는 git_push / server_restart 뿐이며,
         상태는 PENDING_APPROVAL 또는 REJECTED 여야 한다.
      4. SILENT / HOLD 판단은 사용자에게 알리지 않는다(user_notified=False).
      5. SILENT 판단에는 승인 대기 작업이 붙을 수 없다.
      6. REJECTED 판단에는 rejected_actions 가 하나 이상 있어야 한다.
    """
    violations: list[str] = []
    gated = gated_actions or []

    if decision not in RECORDABLE_DECISIONS:
        violations.append(f"unknown decision: {decision!r}")

    for i, action in enumerate(gated):
        if not isinstance(action, dict):
            violations.append(f"gated_actions[{i}] must be an object")
            continue
        name = action.get("action")
        if name not in GATED_ACTION_TYPES:
            violations.append(
                f"gated_actions[{i}] action {name!r} is not a gated action type "
                f"(allowed: {sorted(GATED_ACTION_TYPES)})"
            )
        if action.get("executed") is not False:
            violations.append(
                f"APPROVAL_GATE: gated_actions[{i}] ({name}) has executed={action.get('executed')!r}; "
                "gated actions must never be executed by the agent"
            )
        status = action.get("status")
        if status not in GATE_STATUSES:
            violations.append(
                f"gated_actions[{i}] status {status!r} must be one of {sorted(GATE_STATUSES)}"
            )

    if decision in SILENT_DECISIONS and user_notified:
        violations.append(
            f"{decision} decision must not notify the user (user_notified must be False)"
        )

    if decision == Decision.SILENT.value and gated:
        violations.append("SILENT decision must not carry gated actions")

    if decision == Decision.REJECTED.value and not any(
        str(a) for a in gated if isinstance(a, str)
    ):
        # rejected_actions 는 별도 인자로 검사하므로 여기서는 통과시키지 않고
        # record_decision 쪽에서 명시적으로 확인한다(아래 주석 참조).
        pass

    if decision not in RECORDABLE_DECISIONS:
        violations.append(f"decision {decision!r} cannot be recorded")

    return violations


def validate_record_violations(
    decision: str,
    gated_actions: list[dict[str, Any]] | None,
    user_notified: bool,
    rejected_actions: list[str] | None,
) -> list[str]:
    """record_decision 전용 검사(거절 사유 포함)."""
    violations = validate_gate_violations(decision, gated_actions, user_notified)
    if decision == Decision.REJECTED.value and not rejected_actions:
        violations.append("REJECTED decision requires rejected_actions")
    return violations
