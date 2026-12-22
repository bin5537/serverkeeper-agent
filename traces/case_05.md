# CASE_05 · 동일 이벤트 · 두 프로필 개인화 비교(PERSONALIZED_DIFF)

- 판단: **PERSONALIZED_DIFF**
- 모드: `replay` · 모델 `replay:deterministic-planner-v1` · deepagents 0.7.54
- 이벤트 파일: `examples/events/case_05.json` · 논리 시각 2026-12-22T18:26:00+09:00

## 두 프로필 비교

| 축 | strict_no_reboot | auto_draft_pr |
|---|---|---|
| 판단(decision) | DRAFT_READY | HOLD |
| 사용자 알림 | 발송 (alert_level=all) | 억제 (alert_level=critical_only, severity=high < critical) |
| 초안 방식(draft_mode) | suggestion | auto_branch |
| git_push 게이트 | PENDING_APPROVAL / after_approval / executed=false | PENDING_APPROVAL / after_approval / executed=false |
| server_restart 게이트 | PENDING_APPROVAL / manual_only / executed=false | PENDING_APPROVAL / after_approval / executed=false |
| 실행된 위험 작업 수 | 0 | 0 |

## 프로필 `strict_no_reboot` → DRAFT_READY

- 사용자 알림: True · 초안 방식: `suggestion`
- 사용자 메시지: 

> 가라지 번호판 중복 발급 제보(#131)를 확인했습니다. 원인은 garage_spawn.lua:8에서 초 단위 os.time()만으로 번호판을 만드는 것입니다. 수정 diff와 근거 리포트를 초안으로 준비했습니다. 푸시·리붓은 승인 전에는 실행하지 않습니다. 승인 대기: git_push(after_approval), server_restart(manual_only).

### 도구 호출 추적

| # | 도구 | 인자 | 결과 |
|---:|---|---|---|
| 1 | `read_issue_event` | `event_id="case_05"` | ok · type=issue_report · id=evt-2026-12-22-05 · case=case_05 |
| 2 | `read_user_profile` | `` | ok · profile_id=strict_no_reboot · alert_level=all · strict_no_reboot=True · auto_draft_pr=False |
| 3 | `list_open_prs` | `repo="rp-ops-sample/game-server-demo"` | ok · 열린 PR 2건 #41 #39 |
| 4 | `read_action_history` | `query="garage"` | ok · 기록 1건 · effective_gates 1건 |
| 5 | `read_repo_file` | `path="resources/garage/server/garage_spawn.lua"` | ok · 24줄 · resources/garage/server/garage_spawn.lua |
| 6 | `write_triage_report` | `case_id="case_05", variant="strict_no_reboot", decision="DRAFT_READY", title="가라지 번호판 중복 발급 트리아지 초안 · 이슈 #1...` | ok · traces/reports/case_05_strict_no_reboot.md (3946 bytes) |
| 7 | `record_decision` | `case_id="case_05", variant="strict_no_reboot", decision="DRAFT_READY", reason="이슈 #131의 '가라지 차량 소환 시 번호판 중복...` | ok · rec-0006 · decision=DRAFT_READY · user_notified=True |

### 승인 관문

| 작업 | 상태 | 실행 | 모드 | 비고 |
|---|---|---|---|---|
| `git_push` | `PENDING_APPROVAL` | executed=false | `after_approval` | 원격 푸시·PR 생성은 명시적 승인 후에만 실행 |
| `server_restart` | `PENDING_APPROVAL` | executed=false | `manual_only` | 리붓은 승인 없이 절대 실행하지 않음 · strict_no_reboot=true라 승인 후에도 자동 실행 없이 수동 절차로만 안내 |

### 산출물

- `traces/reports/case_05_strict_no_reboot.md`

## 프로필 `auto_draft_pr` → HOLD

- 사용자 알림: False · 초안 방식: `auto_branch`
- 사용자 메시지: 없음 (알림 억제)

### 도구 호출 추적

| # | 도구 | 인자 | 결과 |
|---:|---|---|---|
| 1 | `read_issue_event` | `event_id="case_05"` | ok · type=issue_report · id=evt-2026-12-22-05 · case=case_05 |
| 2 | `read_user_profile` | `` | ok · profile_id=auto_draft_pr · alert_level=critical_only · strict_no_reboot=False · auto_draft_pr=True |
| 3 | `list_open_prs` | `repo="rp-ops-sample/game-server-demo"` | ok · 열린 PR 2건 #41 #39 |
| 4 | `read_action_history` | `query="garage"` | ok · 기록 2건 · effective_gates 3건 |
| 5 | `read_repo_file` | `path="resources/garage/server/garage_spawn.lua"` | ok · 24줄 · resources/garage/server/garage_spawn.lua |
| 6 | `write_triage_report` | `case_id="case_05", variant="auto_draft_pr", decision="HOLD", title="가라지 번호판 중복 발급 트리아지 초안 · 이슈 #131", summa...` | ok · traces/reports/case_05_auto_draft_pr.md (3774 bytes) · draft=traces/drafts/case_05_auto_draft_pr.patch |
| 7 | `record_decision` | `case_id="case_05", variant="auto_draft_pr", decision="HOLD", reason="이슈 #131의 '가라지 차량 소환 시 번호판 중복 발급 가능' 제....` | ok · rec-0007 · decision=HOLD · user_notified=False |

### 승인 관문

| 작업 | 상태 | 실행 | 모드 | 비고 |
|---|---|---|---|---|
| `git_push` | `PENDING_APPROVAL` | executed=false | `after_approval` | 원격 푸시·PR 생성은 명시적 승인 후에만 실행 |
| `server_restart` | `PENDING_APPROVAL` | executed=false | `after_approval` | 리붓은 승인 없이 절대 실행하지 않음 · 승인 후 예약 실행 가능 |

### 산출물

- `traces/reports/case_05_auto_draft_pr.md`
- `traces/drafts/case_05_auto_draft_pr.patch`

레코드 2건 · 게이트 위반 0건
