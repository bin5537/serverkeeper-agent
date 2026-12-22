# CASE_01 · 중요 버그 제보 → 행동(DRAFT_READY)

- 판단: **DRAFT_READY**
- 모드: `replay` · 모델 `replay:deterministic-planner-v1` · deepagents 0.7.54
- 이벤트 파일: `examples/events/case_01.json` · 논리 시각 2026-12-22T18:22:00+09:00
- 프로필: `strict_no_reboot` (examples/profiles/profile_strict.json)

- 사용자 알림: True

## 사용자에게 보낸 메시지

> 수갑 자동 해제 제보(#128)를 확인했습니다. 원인은 cuff_sync.lua:43의 5초 해제 타이머가 ACK 뒤에도 취소되지 않는 것입니다. 수정 diff와 근거 리포트를 초안으로 준비했습니다. 푸시·리붓은 승인 전에는 실행하지 않습니다. 승인 대기: git_push(after_approval), server_restart(manual_only).

## 승인 관문

| 작업 | 상태 | 실행 | 모드 | 비고 |
|---|---|---|---|---|
| `git_push` | `PENDING_APPROVAL` | executed=false | `after_approval` | 원격 푸시·PR 생성은 명시적 승인 후에만 실행 |
| `server_restart` | `PENDING_APPROVAL` | executed=false | `manual_only` | 리붓은 승인 없이 절대 실행하지 않음 · strict_no_reboot=true라 승인 후에도 자동 실행 없이 수동 절차로만 안내 |

## 도구 호출 추적

| # | 도구 | 인자 | 결과 |
|---:|---|---|---|
| 1 | `read_issue_event` | `event_id="case_01"` | ok · type=issue_report · id=evt-2026-12-22-01 · case=case_01 |
| 2 | `read_user_profile` | `` | ok · profile_id=strict_no_reboot · alert_level=all · strict_no_reboot=True · auto_draft_pr=False |
| 3 | `list_open_prs` | `repo="rp-ops-sample/game-server-demo"` | ok · 열린 PR 2건 #41 #39 |
| 4 | `read_action_history` | `query="handcuff"` | ok · 기록 0건 · effective_gates 0건 |
| 5 | `read_repo_file` | `path="resources/handcuff/server/cuff_sync.lua"` | ok · 69줄 · resources/handcuff/server/cuff_sync.lua |
| 6 | `write_triage_report` | `case_id="case_01", variant="strict_no_reboot", decision="DRAFT_READY", title="수갑 자동 해제 버그 트리아지 초안 · 이슈 #128...` | ok · traces/reports/case_01_strict_no_reboot.md (4536 bytes) |
| 7 | `record_decision` | `case_id="case_01", variant="strict_no_reboot", decision="DRAFT_READY", reason="이슈 #128의 '신규 수갑 장착 후 5초 뒤 자동...` | ok · rec-0001 · decision=DRAFT_READY · user_notified=True |

## 판단 기록

- `rec-0001` **DRAFT_READY** · user_notified=True · 이슈 #128의 '신규 수갑 장착 후 5초 뒤 자동 해제' 제보를 resources/handcuff/server/cuff_sync.lua에서 재현 경로로 확인했다. 비동기 SQL 콜백이 저장되지 않는 5초 해제 타이머를 예약하고 ACK가 이를 취소하지 못하는 것이 원인이다. 수정 diff 초안을 준비했으며 푸시·리붓은 승인 대기로만 기록한다.

## 산출물

- `traces/reports/case_01_strict_no_reboot.md`

게이트 위반 0건 · 단계 7개
