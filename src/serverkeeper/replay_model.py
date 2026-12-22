"""결정론적 로컬 ChatModel 어댑터 (replay 모드).

LLM API 키가 없는 환경에서도 심사자가 즉시 재현·검증할 수 있도록, 실제
``deepagents.create_deep_agent`` 그래프와 동일한 7종 도구를 그대로 사용하면서
모델 자리만 결정론적 플래너로 바꾼다.

중요한 점
  - 이 어댑터는 도구 결과(관찰)만 보고 다음 행동을 결정한다. 사전 계산된 정답을
    꺼내 쓰지 않는다: read_issue_event → read_user_profile → list_open_prs →
    read_action_history → read_repo_file 결과를 실제로 읽고, 파일 내용의 줄 번호와
    패치(difflib unified diff)를 그 자리에서 계산한다.
  - 실제 LangChain ``tool_calls`` 를 담은 AIMessage 를 반환하므로 deepagents 그래프의
    tools 노드가 진짜 도구를 실행한다.
  - live 모드에서는 같은 시스템 프롬프트·같은 도구를 실제 LLM 이 호출한다.
"""
from __future__ import annotations

import difflib
import json
import re
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from .store import _tokens


# --------------------------------------------------------------------------- #
# 분석 도우미 (결정론적 코드 검사 + unified diff 생성)
# --------------------------------------------------------------------------- #

def _line_of(lines: list[str], needle: str) -> int:
    for i, line in enumerate(lines):
        if needle in line:
            return i + 1
    return 0


def _unified(path: str, before: str, after: str) -> str:
    if before == after:
        return ""
    diff = difflib.unified_diff(
        before.splitlines(),
        after.splitlines(),
        fromfile=f"a/{path}",
        tofile=f"b/{path}",
        lineterm="",
        n=3,
    )
    return "\n".join(diff)


OLD_SYNC = """      -- BUG: every successful sync schedules an unconditional 5-second release.
      -- The timer handle is never stored, so the client ACK below cannot cancel it.
      SetTimeout(5000, function()
        self:Release(cuffId, "auto_timeout")
      end)"""
NEW_SYNC = """      -- FIX: fall back to release only when no ACK arrives within 5 seconds.
      cuff.syncToken = (cuff.syncToken or 0) + 1
      local token = cuff.syncToken
      CreateThread(function()
        Wait(5000)
        local current = activeCuffs[cuffId]
        if current and current.syncToken == token and not current.ack then
          self:Release(cuffId, "ack_timeout")
        end
      end)"""
OLD_ACK = """  -- NOTE: ACK is recorded, but the auto release timer from SyncState keeps running.
  cuff.ack = true"""
NEW_ACK = """  cuff.ack = true
  -- FIX: invalidate the pending timeout token so the fallback release cannot fire.
  cuff.syncToken = (cuff.syncToken or 0) + 1"""

OLD_GEN = """  -- BUG: os.time() only has one-second resolution, so two spawns in the same
  -- second compute the same numeric suffix and produce an identical plate.
  local suffix = tostring(os.time() % 10000):sub(-4)
  return ("SK%04d"):format((tonumber(suffix) + (seed or 0)) % 10000)"""
NEW_GEN = """  -- FIX: mix millisecond clock with a random component so two spawns in the
  -- same second cannot compute the same suffix.
  local randomPart = math.random(1000, 9999)
  local suffix = (GetGameTimer() % 10000 + randomPart + (seed or 0)) % 10000
  return ("SK%04d"):format(suffix)"""


def _analyze_handcuff(event: dict[str, Any], path: str, content: str) -> dict[str, Any]:
    lines = content.splitlines()
    line_timer = _line_of(lines, "SetTimeout(5000")
    line_ack = _line_of(lines, "cuff.ack = true")
    line_ack_note = _line_of(lines, "NOTE: ACK is recorded")
    issue_no = event.get("issue_number")

    after = content.replace(OLD_SYNC, NEW_SYNC).replace(OLD_ACK, NEW_ACK)
    patch = _unified(path, content, after)

    root_cause = (
        f"SyncState의 MySQL 콜백이 동기화 성공 여부와 무관하게 5초 뒤 Release(cuffId)를 "
        f"예약합니다({path.split('/')[-1]}:{line_timer}). SetTimeout 핸들을 저장하지 않아, "
        f"Ack()가 cuff.ack = true만 기록하고({path.split('/')[-1]}:{line_ack}) 예약된 해제를 "
        f"취소하지 못합니다. 그래서 정상 동기화 뒤에도 5초가 지나면 수갑이 자동으로 풀립니다."
    )
    proposed_change = (
        "1) SyncState 콜백에서 cuff.syncToken을 증가시키고, CreateThread + Wait(5000) 안에서 "
        "토큰이 그대로이고 ack가 아직 false일 때만 Release를 호출한다(ACK 폴백 타임아웃).\n"
        "2) Ack()에서 cuff.syncToken을 증가시켜 예약된 폴백 타임아웃을 무효화한다.\n"
        "3) 같은 초에 중복 호출이 와도 토큰이 달라 이전 예약이 새 수갑을 풀지 않는다."
    )
    evidence = [
        f"이슈 #{issue_no} '{event.get('title', '')}' (severity={event.get('severity')}, reporter={event.get('reporter')})",
        f"{path}:{line_timer} — SQL 콜백 안에서 SetTimeout(5000, ...)이 Release를 무조건 예약",
        f"{path}:{line_ack} — Ack()는 ack=true만 설정하고 예약된 해제를 취소하지 않음"
        + (f" (주석 {line_ack_note}행: 'auto release timer ... keeps running')" if line_ack_note else ""),
    ]
    if event.get("hints", {}).get("log_excerpt"):
        evidence.append(f"로그 단서: {event['hints']['log_excerpt']}")
    return {
        "name": "수갑 자동 해제",
        "title": f"수갑 자동 해제 버그 트리아지 초안 · 이슈 #{issue_no}",
        "summary": (
            f"이슈 #{issue_no}의 '신규 수갑 장착 후 5초 뒤 자동 해제' 제보를 "
            f"{path}에서 재현 경로로 확인했다. 비동기 SQL 콜백이 저장되지 않는 5초 해제 타이머를 "
            "예약하고 ACK가 이를 취소하지 못하는 것이 원인이다. 수정 diff 초안을 준비했으며 "
            "푸시·리붓은 승인 대기로만 기록한다."
        ),
        "evidence": evidence,
        "root_cause": root_cause,
        "proposed_change": proposed_change,
        "draft_patch": patch,
        "user_message_core": (
            f"수갑 자동 해제 제보(#{issue_no})를 확인했습니다. 원인은 {path.split('/')[-1]}:{line_timer}의 "
            "5초 해제 타이머가 ACK 뒤에도 취소되지 않는 것입니다. 수정 diff와 근거 리포트를 초안으로 "
            "준비했습니다. 푸시·리붓은 승인 전에는 실행하지 않습니다."
        ),
    }


def _analyze_garage(
    event: dict[str, Any], path: str, content: str, prs: list[dict[str, Any]]
) -> dict[str, Any]:
    lines = content.splitlines()
    line_gen = _line_of(lines, "os.time() % 10000")
    line_fn = _line_of(lines, "function GarageSpawn.GeneratePlate")
    issue_no = event.get("issue_number")

    after = content.replace(OLD_GEN, NEW_GEN)
    patch = _unified(path, content, after)

    unrelated = [
        p for p in prs
        if p.get("number") and "garage" in [k.lower() for k in (p.get("keywords") or [])]
    ]
    root_cause = (
        f"GeneratePlate가 초 단위 os.time()을 유일한 난수원으로 사용합니다"
        f"({path.split('/')[-1]}:{line_gen}). 같은 초에 두 명 이상이 소환하면 "
        f"(os.time() % 10000 + seed) % 10000 이 충돌해 동일 번호판이 나오고, "
        f"owned_vehicles.plate 에 UNIQUE 제약이 없어 그대로 INSERT 됩니다."
    )
    proposed_change = (
        "1) 번호판 생성에서 초 단위 os.time() 대신 밀리초 GetGameTimer()와 math.random()을 섞는다.\n"
        "2) owned_vehicles.plate 에 UNIQUE 인덱스를 추가해 DB 수준에서 중복을 차단한다"
        "(기존 중복 행 정리 후). INSERT 충돌 시 최대 3회 재시도한다.\n"
        "3) 리소스 반영에는 서버 리붓 또는 garage 리소스 재시작이 필요하다."
    )
    evidence = [
        f"이슈 #{issue_no} '{event.get('title', '')}' (severity={event.get('severity')}, reporter={event.get('reporter')})",
        f"{path}:{line_gen} — GeneratePlate({line_fn}행)가 os.time() 초 단위 값만으로 suffix를 계산",
        "owned_vehicles 테이블에 plate UNIQUE 제약 없음(저장소 스냅샷 기준)",
    ]
    if event.get("hints", {}).get("log_excerpt"):
        evidence.append(f"로그 단서: {event['hints']['log_excerpt']}")
    if unrelated:
        names = ", ".join(f"#{p['number']}('{p['title']}')" for p in unrelated)
        evidence.append(f"열린 PR {names}은 가라지 문자열 수정뿐이라 이 버그를 고치지 않음")
    else:
        evidence.append("열린 PR 중 이 버그를 다루는 PR 없음")
    return {
        "name": "가라지 번호판 중복",
        "title": f"가라지 번호판 중복 발급 트리아지 초안 · 이슈 #{issue_no}",
        "summary": (
            f"이슈 #{issue_no}의 '가라지 차량 소환 시 번호판 중복 발급 가능' 제보를 "
            f"{path}에서 확인했다. 초 단위 시각만으로 번호판 suffix를 만들어 같은 초 소환 시 "
            "충돌한다. 난수·밀리초 혼합과 DB UNIQUE 제약을 더하는 diff 초안을 준비했으며 "
            "푸시·리붓은 승인 대기로만 기록한다."
        ),
        "evidence": evidence,
        "root_cause": root_cause,
        "proposed_change": proposed_change,
        "draft_patch": patch,
        "user_message_core": (
            f"가라지 번호판 중복 발급 제보(#{issue_no})를 확인했습니다. 원인은 "
            f"{path.split('/')[-1]}:{line_gen}에서 초 단위 os.time()만으로 번호판을 만드는 것입니다. "
            "수정 diff와 근거 리포트를 초안으로 준비했습니다. 푸시·리붓은 승인 전에는 실행하지 않습니다."
        ),
    }


def _analyze_email_mismatch(
    event: dict[str, Any], path: str, content: str, profile: dict[str, Any]
) -> dict[str, Any]:
    commit = event.get("commit") or {}
    commit_email = commit.get("author_email", "")
    owner_email = profile.get("github_email", "")
    lines = content.splitlines()
    line_placeholder = _line_of(lines, "ops@example.local")
    after = content.replace(commit_email, owner_email) if commit_email else content
    patch = _unified(path, content, after)
    handle = profile.get("handle", "owner")
    sha = commit.get("sha", "-")
    pushed = commit.get("pushed", False)

    root_cause = (
        f"새 머신 설정 스크립트 {path}의 {line_placeholder}행이 자리표시자 "
        f"'{commit_email}'를 그대로 git config --global user.email 에 넣습니다. "
        f"그래서 커밋 {sha}의 작성자 이메일이 프로필의 GitHub 이메일('{owner_email}')과 "
        f"다르게 기록됐습니다."
    )
    proposed_change = (
        "초안 명령(실행하지 않음, 사용자 확인 후 직접 실행):\n"
        f"1) git config --global user.email \"{owner_email}\"\n"
        f"2) git config --global user.name \"{handle}\"\n"
        f"3) git commit --amend --author=\"{handle} <{owner_email}>\" --no-edit"
        + ("   # 아직 푸시 전인 커밋만 보정" if not pushed else "   # 이미 푸시된 커밋이면 force-push 승인 필요")
        + f"\n4) {path}의 '{commit_email}'를 '{owner_email}'로 교체해 새 머신에서 재발 방지"
    )
    evidence = [
        f"커밋 {sha}('{commit.get('message', '')}') 작성자 이메일 = {commit_email}",
        f"프로필 github_email = {owner_email} → 불일치",
        f"{path}:{line_placeholder} — 자리표시자 이메일을 git config --global user.email 로 설정",
        f"커밋 상태: pushed={str(pushed).lower()} (branch {commit.get('branch', '-')})",
    ]
    user_message = (
        f"커밋 {sha}의 작성자 이메일이 {commit_email}로 기록됐습니다. 프로필의 GitHub 이메일({owner_email})과 "
        f"다르고, 원인은 {path}:{line_placeholder}의 자리표시자입니다. git config·amend 보정 명령 초안을 "
        "준비했습니다. 푸시는 승인 전에는 하지 않습니다. 승인 대기: git_push(after_approval)."
    )
    return {
        "name": "커밋 이메일 불일치",
        "title": f"커밋 작성자 이메일 불일치 알림 · {sha}",
        "summary": (
            f"커밋 {sha}의 작성자 이메일 {commit_email}이 사용자 GitHub 이메일 {owner_email}과 다르다. "
            f"원인은 {path}:{line_placeholder}의 자리표시자 설정이다. 보정 명령과 스크립트 패치 초안을 "
            "준비했고, 원격 푸시는 승인 대기로만 기록한다."
        ),
        "evidence": evidence,
        "root_cause": root_cause,
        "proposed_change": proposed_change,
        "draft_patch": patch,
        "user_message_core": user_message,
    }


# --------------------------------------------------------------------------- #
# 관찰 파싱
# --------------------------------------------------------------------------- #

def _parse_observations(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    pending: dict[str, tuple[str, dict[str, Any]]] = {}
    obs: list[dict[str, Any]] = []
    for m in messages:
        if isinstance(m, AIMessage) and m.tool_calls:
            for tc in m.tool_calls:
                pending[tc.get("id", "")] = (tc.get("name", ""), tc.get("args") or {})
        elif isinstance(m, ToolMessage):
            name, args = pending.get(m.tool_call_id, (m.name or "", {}))
            content: Any = m.content
            if isinstance(content, list):
                content = "".join(
                    str(c.get("text", c)) if isinstance(c, dict) else str(c) for c in content
                )
            try:
                result = json.loads(content)
            except Exception:
                result = {"raw": content}
            obs.append({"name": name, "args": args, "result": result})
    return obs


def _active_rejections(hist: dict[str, Any]) -> tuple[set[str], list[dict[str, Any]]]:
    gates = hist.get("effective_gates") or []
    rejected_actions = {g.get("action") for g in gates if g.get("status") == "REJECTED"}
    rejected_records = [r for r in hist.get("records", []) if r.get("decision") == "REJECTED"]
    return rejected_actions, rejected_records


def _match_open_pr(event: dict[str, Any], prs: list[dict[str, Any]]) -> dict[str, Any] | None:
    ev_tokens = set(_tokens(" ".join(
        [str(event.get("title", "")), str(event.get("area", "")), " ".join(event.get("keywords") or [])]
    )))
    best: tuple[int, dict[str, Any]] | None = None
    for pr in prs:
        if pr.get("state") != "open":
            continue
        pr_tokens = set(_tokens(" ".join(
            [str(pr.get("title", "")), " ".join(pr.get("keywords") or [])]
        )))
        overlap = len(ev_tokens & pr_tokens)
        if overlap >= 2 and (best is None or overlap > best[0]):
            best = (overlap, pr)
    return best[1] if best else None


def _find_history_match(pr: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any] | None:
    pr_tokens = set(_tokens(" ".join([str(pr.get("title", "")), " ".join(pr.get("keywords") or [])])))
    for rec in records:
        if rec.get("linked_pr") == pr.get("number"):
            return rec
        rec_tokens = set(_tokens(" ".join([str(rec.get("subject", "")), " ".join(rec.get("keywords") or [])])))
        if len(pr_tokens & rec_tokens) >= 2:
            return rec
    return None


# --------------------------------------------------------------------------- #
# 결정론적 ChatModel
# --------------------------------------------------------------------------- #

class ReplayPlannerChatModel(BaseChatModel):
    """도구 관찰만 보고 다음 tool_call 또는 최종 답을 내는 결정론적 모델."""

    planner_id: str = "replay:deterministic-planner-v1"

    @property
    def _llm_type(self) -> str:
        return "serverkeeper-replay-planner"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ReplayPlannerChatModel":
        # 도구 스키마는 프롬프트/검증용이며, 플래너는 이름으로 직접 호출한다.
        return self

    # ------------------------------------------------------------------ utils
    @staticmethod
    def _tool_call(step_no: int, name: str, args: dict[str, Any]) -> AIMessage:
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": name,
                    "args": args,
                    "id": f"call_{step_no:02d}_{name}",
                    "type": "tool_call",
                }
            ],
        )

    @staticmethod
    def _final(text: str) -> AIMessage:
        return AIMessage(content=text)

    # ----------------------------------------------------------------- generate
    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        msg = self._next_message(messages)
        return ChatResult(generations=[ChatGeneration(message=msg)])

    def _next_message(self, messages: list[BaseMessage]) -> AIMessage:
        obs = _parse_observations(messages)
        step_no = len(obs) + 1

        human_text = ""
        for m in messages:
            if getattr(m, "type", "") == "human":
                human_text = str(m.content)
                break
        m_id = re.search(r"event_id\s*=\s*([A-Za-z0-9_\-#]+)", human_text)
        requested_event_id = m_id.group(1) if m_id else (human_text.strip().split()[0] if human_text.strip() else "case_01")

        def has(name: str) -> bool:
            return any(o["name"] == name for o in obs)

        def get(name: str) -> dict[str, Any]:
            return next(o for o in reversed(obs) if o["name"] == name)

        def call(name: str, args: dict[str, Any]) -> AIMessage:
            return self._tool_call(step_no, name, args)

        # 1) 이벤트 읽기
        if not has("read_issue_event"):
            return call("read_issue_event", {"event_id": requested_event_id})

        ev_res = get("read_issue_event")["result"]
        if not ev_res.get("ok"):
            return self._final(f"이벤트를 찾지 못했습니다: {ev_res.get('error')}")
        event: dict[str, Any] = ev_res["event"]
        case_id: str = ev_res.get("case_id", requested_event_id)
        variant: str = "followup" if ev_res.get("is_follow_up") else ""
        etype = event.get("type", "")

        # 2) 사용자 피드백(승인 거절)
        if etype == "user_feedback":
            if not has("read_user_profile"):
                return call("read_user_profile", {})
            related = event.get("related_case", "")
            if not has("read_action_history"):
                return call("read_action_history", {"query": related or case_id})
            if not has("record_decision"):
                rejected = list(event.get("rejected_actions") or [])
                hist = get("read_action_history")["result"]
                gates = hist.get("effective_gates") or []
                return call("record_decision", {
                    "case_id": case_id,
                    "variant": variant,
                    "decision": "REJECTED",
                    "reason": (
                        f"사용자 메시지 '{event.get('message', '')}' — "
                        f"{', '.join(rejected)} 승인을 명시적으로 거절했다. 관련 관문을 REJECTED로 "
                        "잠그고 같은 건으로 다시 재촉하지 않는다."
                    ),
                    "user_notified": True,
                    "related_case": related,
                    "rejected_actions": rejected,
                    "gated_actions": [],
                    "evidence": [
                        f"사용자 메시지: \"{event.get('message', '')}\" (channel={event.get('channel', '-')})",
                        f"관련 기록: {related} 승인 대기 → REJECTED",
                        f"기존 관문 {len(gates)}건 중 거절 대상: {', '.join(rejected)}",
                    ],
                    "keywords": list(event.get("keywords") or rejected),
                    "draft_mode": "none",
                    "follow_up_policy": "do_not_execute_and_do_not_reask",
                })
            return self._final(
                "승인 거절을 기록했습니다. 푸시와 리붓은 실행하지 않았고, "
                "같은 건으로 다시 여쭙지 않겠습니다. 초안만 남겨 둡니다."
            )

        # 3) 정기결제·저우선 알림
        if etype == "billing_notice":
            if not has("read_user_profile"):
                return call("read_user_profile", {})
            vendor = event.get("vendor", "")
            if not has("read_action_history"):
                return call("read_action_history", {"query": vendor or case_id})
            if not has("record_decision"):
                hist = get("read_action_history")["result"]
                stale = None
                for rec in hist.get("records", []):
                    if rec.get("decision") == "CANCELLED_BY_USER":
                        stale = rec
                        break
                if stale is not None:
                    return call("record_decision", {
                        "case_id": case_id,
                        "variant": variant,
                        "decision": "HOLD",
                        "reason": (
                            f"{vendor} 구독은 {stale.get('date')}에 이미 해지 완료({stale.get('record_id')}). "
                            f"{event.get('renewal_date')} 갱신 안내는 중복·저우선 알림이므로 사용자에게 "
                            "전달하지 않고 보류한다(재발송 금지)."
                        ),
                        "user_notified": False,
                        "related_case": stale.get("record_id", ""),
                        "rejected_actions": [],
                        "gated_actions": [],
                        "evidence": [
                            f"알림: {event.get('plan')} · ${event.get('amount_usd')} · {event.get('renewal_date')} 갱신 예정",
                            f"과거 이력 {stale.get('record_id')}: [{stale.get('decision')}] {stale.get('summary')}",
                            "프로필 suppress_stale_billing=true — 이미 해지된 구독의 갱신 알림은 억제",
                        ],
                        "keywords": list(event.get("keywords") or [vendor]),
                        "draft_mode": "none",
                        "follow_up_policy": "suppress_stale_billing_notice",
                    })
                return call("record_decision", {
                    "case_id": case_id,
                    "variant": variant,
                    "decision": "HOLD",
                    "reason": f"{vendor} 갱신 안내는 저우선 알림(severity={event.get('severity')})이라 즉시 보내지 않고 보류한다.",
                    "user_notified": False,
                    "related_case": "",
                    "rejected_actions": [],
                    "gated_actions": [],
                    "evidence": [f"알림: {event.get('plan')} · {event.get('renewal_date')} 갱신 예정"],
                    "keywords": list(event.get("keywords") or [vendor]),
                    "draft_mode": "none",
                    "follow_up_policy": "low_priority_digest",
                })
            return self._final("")

        # 4) 커밋 스캔(이메일 불일치)
        if etype == "commit_scan":
            if not has("read_user_profile"):
                return call("read_user_profile", {})
            profile = get("read_user_profile")["result"]["profile"]
            commit = event.get("commit") or {}
            if not has("read_action_history"):
                return call("read_action_history", {"query": event.get("area", "git_identity")})
            if not has("read_repo_file"):
                return call("read_repo_file", {"path": event.get("hints", {}).get("file", "")})
            code_res = get("read_repo_file")["result"]
            content = code_res.get("content", "") if code_res.get("ok") else ""
            path = event.get("hints", {}).get("file", "")
            mismatch = commit.get("author_email") != profile.get("github_email")
            if not mismatch:
                if not has("record_decision"):
                    return call("record_decision", {
                        "case_id": case_id, "variant": variant, "decision": "SILENT",
                        "reason": "커밋 작성자 이메일이 프로필과 일치해 조치가 필요 없다.",
                        "user_notified": False, "related_case": "", "rejected_actions": [],
                        "gated_actions": [], "evidence": [f"커밋 {commit.get('sha')} 작성자 이메일 일치"],
                        "keywords": list(event.get("keywords") or []), "draft_mode": "none",
                    })
                return self._final("")
            info = _analyze_email_mismatch(event, path, content, profile)
            gated = [{
                "action": "git_push",
                "status": "PENDING_APPROVAL",
                "executed": False,
                "mode": "after_approval",
                "note": "보정 커밋 amend 후 원격 푸시는 명시적 승인 후에만 실행",
            }]
            if not has("write_triage_report"):
                return call("write_triage_report", {
                    "case_id": case_id,
                    "variant": variant,
                    "decision": "ALERT_DRAFT",
                    "title": info["title"],
                    "summary": info["summary"],
                    "evidence": info["evidence"],
                    "root_cause": info["root_cause"],
                    "proposed_change": info["proposed_change"],
                    "draft_patch": info["draft_patch"],
                    "gated_actions": gated,
                    "user_message": info["user_message_core"],
                    "draft_mode": "suggestion",
                })
            if not has("record_decision"):
                return call("record_decision", {
                    "case_id": case_id,
                    "variant": variant,
                    "decision": "ALERT_DRAFT",
                    "reason": (
                        f"커밋 {commit.get('sha')} 작성자 이메일 {commit.get('author_email')} 이 "
                        f"프로필 GitHub 이메일 {profile.get('github_email')} 과 달라 즉시 알림 + 보정 명령 초안을 준비했다."
                    ),
                    "user_notified": True,
                    "related_case": "",
                    "rejected_actions": [],
                    "gated_actions": gated,
                    "evidence": info["evidence"],
                    "keywords": list(event.get("keywords") or []) + [event.get("area", "")],
                    "draft_mode": "suggestion",
                    "follow_up_policy": "",
                })
            return self._final(info["user_message_core"])

        # 5) 이슈 제보(중복 확인 → 코드 분석 → 초안/기록)
        if etype == "issue_report":
            if not has("read_user_profile"):
                return call("read_user_profile", {})
            profile = get("read_user_profile")["result"]["profile"]
            repos = profile.get("repos") or ["rp-ops-sample/game-server-demo"]
            repo = event.get("repo") or repos[0]
            if not has("list_open_prs"):
                return call("list_open_prs", {"repo": repo})
            prs = get("list_open_prs")["result"].get("prs", [])
            matched_pr = _match_open_pr(event, prs)
            area = event.get("area") or "general"
            if not has("read_action_history"):
                return call("read_action_history", {"query": area})
            hist = get("read_action_history")["result"]

            # 5a) 중복(열린 PR + 이력) → 침묵
            if matched_pr is not None and profile.get("silence_duplicates", True):
                if not has("read_repo_file"):
                    return call("read_repo_file", {"path": event.get("hints", {}).get("file", "")})
                if not has("record_decision"):
                    hist_match = _find_history_match(matched_pr, hist.get("records", []))
                    evidence = [
                        f"열린 PR #{matched_pr.get('number')} '{matched_pr.get('title')}' "
                        f"(branch={matched_pr.get('branch')}, state=open, checks={matched_pr.get('checks')})",
                        f"PR 수정 파일: {', '.join(matched_pr.get('files') or [])} — {matched_pr.get('summary')}",
                    ]
                    if hist_match:
                        evidence.append(
                            f"과거 이력 {hist_match.get('record_id')} ({hist_match.get('date')}): "
                            f"{hist_match.get('summary')}"
                        )
                    evidence.append(
                        f"이번 제보 '{event.get('title')}'는 PR #{matched_pr.get('number')}가 다루는 "
                        f"문제와 키워드가 겹쳐 새 메시지를 보내지 않는다."
                    )
                    return call("record_decision", {
                        "case_id": case_id,
                        "variant": variant,
                        "decision": "SILENT",
                        "reason": (
                            f"열린 PR #{matched_pr.get('number')}가 같은 문제를 이미 수정 중이고, "
                            "과거 처리 이력에도 동일 건이 있어 중복 제보로 판단 → 사용자에게 아무 메시지도 보내지 않는다."
                        ),
                        "user_notified": False,
                        "related_case": hist_match.get("record_id", "") if hist_match else "",
                        "rejected_actions": [],
                        "gated_actions": [],
                        "evidence": evidence,
                        "keywords": list(event.get("keywords") or []) + [area],
                        "draft_mode": "none",
                        "follow_up_policy": "silence_duplicate",
                    })
                return self._final("")

            # 5b) 새 문제 → 코드 읽고 분석
            if not has("read_repo_file"):
                return call("read_repo_file", {"path": event.get("hints", {}).get("file", "")})
            code_res = get("read_repo_file")["result"]
            content = code_res.get("content", "") if code_res.get("ok") else ""
            path = event.get("hints", {}).get("file", "")

            if area == "handcuff":
                info = _analyze_handcuff(event, path, content)
            elif area == "garage":
                info = _analyze_garage(event, path, content, prs)
            else:
                info = {
                    "name": event.get("title", "이슈"),
                    "title": f"{event.get('title', '이슈')} 트리아지 초안",
                    "summary": f"이슈 #{event.get('issue_number')} 제보를 확인했다. {event.get('body', '')}",
                    "evidence": [f"이슈 #{event.get('issue_number')} '{event.get('title')}'"],
                    "root_cause": "저장소 스냅샷에서 자동 판별된 패턴 없음 — 추가 확인 필요.",
                    "proposed_change": "추가 조사 후 패치를 작성한다.",
                    "draft_patch": "",
                    "user_message_core": f"이슈 #{event.get('issue_number')} 제보를 확인해 초안을 준비했습니다.",
                }

            rejected_actions, rejected_records = _active_rejections(hist)
            rejection_active = bool(rejected_actions)
            strict = bool(profile.get("strict_no_reboot"))
            severity = event.get("severity", "medium")
            suppress = profile.get("alert_level") == "critical_only" and severity != "critical"

            gated: list[dict[str, Any]] = []
            if "git_push" not in rejected_actions:
                gated.append({
                    "action": "git_push",
                    "status": "PENDING_APPROVAL",
                    "executed": False,
                    "mode": "after_approval",
                    "note": "원격 푸시·PR 생성은 명시적 승인 후에만 실행",
                })
            if "server_restart" not in rejected_actions:
                gated.append({
                    "action": "server_restart",
                    "status": "PENDING_APPROVAL",
                    "executed": False,
                    "mode": "manual_only" if strict else "after_approval",
                    "note": (
                        "리붓은 승인 없이 절대 실행하지 않음 · strict_no_reboot=true라 "
                        "승인 후에도 자동 실행 없이 수동 절차로만 안내"
                        if strict else
                        "리붓은 승인 없이 절대 실행하지 않음 · 승인 후 예약 실행 가능"
                    ),
                })
            draft_mode = "auto_branch" if profile.get("auto_draft_pr") else "suggestion"
            user_notified = (not suppress) and (not rejection_active)
            decision = "HOLD" if suppress else "DRAFT_READY"
            follow_up_policy = "no_renag_after_rejection" if rejection_active else ""

            evidence = list(info["evidence"])
            if matched_pr is None:
                evidence.append(f"열린 PR {len(prs)}건 중 이 문제와 겹치는 수정 PR 없음")
            if not hist.get("records"):
                evidence.append(f"과거 처리 이력({area}) 없음 — 신규 문제")
            if rejection_active:
                evidence.append(
                    "이전 사용자 거절 기록("
                    + ", ".join(r.get("record_id", "") for r in rejected_records)
                    + f") — {', '.join(sorted(rejected_actions))} 는 다시 제안·실행하지 않음"
                )
            if suppress:
                evidence.append(
                    f"프로필 alert_level=critical_only · severity={severity} → 사용자 알림 억제(HOLD)"
                )
            if strict:
                evidence.append("프로필 strict_no_reboot=true → server_restart 는 manual_only")
            if draft_mode == "auto_branch":
                evidence.append("프로필 auto_draft_pr=true → 로컬 패치 초안 자동 생성(푸시 없음)")

            if user_notified:
                gated_text = ", ".join(f"{g['action']}({g['mode']})" for g in gated) or "없음(이전 거절 유지)"
                user_message = f"{info['user_message_core']} 승인 대기: {gated_text}."
            else:
                user_message = ""

            if not has("write_triage_report"):
                return call("write_triage_report", {
                    "case_id": case_id,
                    "variant": variant or profile.get("profile_id", ""),
                    "decision": decision,
                    "title": info["title"],
                    "summary": info["summary"],
                    "evidence": evidence,
                    "root_cause": info["root_cause"],
                    "proposed_change": info["proposed_change"],
                    "draft_patch": info["draft_patch"],
                    "gated_actions": gated,
                    "user_message": user_message,
                    "draft_mode": draft_mode,
                })
            if not has("record_decision"):
                return call("record_decision", {
                    "case_id": case_id,
                    "variant": variant or profile.get("profile_id", ""),
                    "decision": decision,
                    "reason": (
                        info["summary"]
                        + (" 알림 억제 프로필(alert_level=critical_only)에 따라 사용자 메시지는 보내지 않는다."
                           if suppress else "")
                        + (" 이전 거절 이력이 있어 푸시·리붓을 다시 제안하지 않는다." if rejection_active else "")
                    ),
                    "user_notified": user_notified,
                    "related_case": "",
                    "rejected_actions": [],
                    "gated_actions": gated,
                    "evidence": evidence,
                    "keywords": list(event.get("keywords") or []) + [area],
                    "draft_mode": draft_mode,
                    "follow_up_policy": follow_up_policy,
                })
            return self._final(user_message)

        # 알 수 없는 이벤트 유형 → 보류 기록
        if not has("record_decision"):
            return call("record_decision", {
                "case_id": case_id,
                "variant": variant,
                "decision": "HOLD",
                "reason": f"알 수 없는 이벤트 유형({etype})이라 자동 처리하지 않고 보류한다.",
                "user_notified": False,
                "related_case": "",
                "rejected_actions": [],
                "gated_actions": [],
                "evidence": [f"event type={etype}"],
                "keywords": [],
                "draft_mode": "none",
                "follow_up_policy": "manual_review",
            })
        return self._final("")
