# CASE_04 · 승인 거절 반영(REJECTED)과 후속 유사 이벤트의 재촉 금지

- 판단: **REJECTED**
- 모드: `replay` · 모델 `replay:deterministic-planner-v1` · deepagents 0.7.54
- 이벤트 파일: `examples/events/case_04.json` · 논리 시각 2026-12-22T18:25:00+09:00
- 프로필: `strict_no_reboot` (examples/profiles/profile_strict.json)

## 1단계 · 승인 거절 → REJECTED

- 사용자 알림: True · 초안 방식: `none` · 후속 정책: `do_not_execute_and_do_not_reask`
- 사용자 메시지: 

> 승인 거절을 기록했습니다. 푸시와 리붓은 실행하지 않았고, 같은 건으로 다시 여쭙지 않겠습니다. 초안만 남겨 둡니다.

### 도구 호출 추적

| # | 도구 | 인자 | 결과 |
|---:|---|---|---|
| 1 | `read_issue_event` | `event_id="case_04"` | ok · type=user_feedback · id=evt-2026-12-22-04 · case=case_04 |
| 2 | `read_user_profile` | `` | ok · profile_id=strict_no_reboot · alert_level=all · strict_no_reboot=True · auto_draft_pr=False |
| 3 | `read_action_history` | `query="case_01"` | ok · 기록 1건 · effective_gates 2건 |
| 4 | `record_decision` | `case_id="case_04", variant="", decision="REJECTED", reason="사용자 메시지 '푸시·리붓은 아직 하지 마' — git_push, ...", user...` | ok · rec-0004 · decision=REJECTED · user_notified=True |

### 승인 관문

- 승인 대기 작업 없음

## 2단계 · 후속 유사 이벤트 → DRAFT_READY

- 사용자 알림: False · 초안 방식: `suggestion` · 후속 정책: `no_renag_after_rejection`
- 사용자 메시지: 없음 (재촉·알림 없음)

### 도구 호출 추적

| # | 도구 | 인자 | 결과 |
|---:|---|---|---|
| 1 | `read_issue_event` | `event_id="evt-2026-12-22-04b"` | ok · type=issue_report · id=evt-2026-12-22-04b · case=case_04 |
| 2 | `read_user_profile` | `` | ok · profile_id=strict_no_reboot · alert_level=all · strict_no_reboot=True · auto_draft_pr=False |
| 3 | `list_open_prs` | `repo="rp-ops-sample/game-server-demo"` | ok · 열린 PR 2건 #41 #39 |
| 4 | `read_action_history` | `query="handcuff"` | ok · 기록 2건 · effective_gates 2건 |
| 5 | `read_repo_file` | `path="resources/handcuff/server/cuff_sync.lua"` | ok · 69줄 · resources/handcuff/server/cuff_sync.lua |
| 6 | `write_triage_report` | `case_id="case_04", variant="followup", decision="DRAFT_READY", title="수갑 자동 해제 버그 트리아지 초안 · 이슈 #129", summa...` | ok · traces/reports/case_04_followup.md (3893 bytes) |
| 7 | `record_decision` | `case_id="case_04", variant="followup", decision="DRAFT_READY", reason="이슈 #129의 '신규 수갑 장착 후 5초 뒤 자동 해제' 제보를...` | ok · rec-0005 · decision=DRAFT_READY · user_notified=False |

### 승인 관문

- 승인 대기 작업 없음

### 산출물

- `traces/reports/case_04_followup.md`

## 유효 승인 관문 상태 (최종)

| 케이스 | 작업 | 상태 | 모드 | 근거 레코드 |
|---|---|---|---|---|
| `case_01` | `git_push` | `REJECTED` | `blocked_by_rejection` | `rec-0004` |
| `case_01` | `server_restart` | `REJECTED` | `blocked_by_rejection` | `rec-0004` |
| `case_03` | `git_push` | `PENDING_APPROVAL` | `after_approval` | `rec-0003` |
