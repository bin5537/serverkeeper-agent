# CASE_03 · 커밋 작성자 이메일 불일치 → 알림·보정 초안(ALERT_DRAFT)

- 판단: **ALERT_DRAFT**
- 모드: `replay` · 모델 `replay:deterministic-planner-v1` · deepagents 0.7.54
- 이벤트 파일: `examples/events/case_03.json` · 논리 시각 2026-12-22T18:24:00+09:00
- 프로필: `strict_no_reboot` (examples/profiles/profile_strict.json)

- 사용자 알림: True

## 사용자에게 보낸 메시지

> 커밋 a1b2c3d의 작성자 이메일이 ops@example.local로 기록됐습니다. 프로필의 GitHub 이메일(owner@example.com)과 다르고, 원인은 scripts/setup/setup_git_identity.sh:8의 자리표시자입니다. git config·amend 보정 명령 초안을 준비했습니다. 푸시는 승인 전에는 하지 않습니다. 승인 대기: git_push(after_approval).

## 승인 관문

| 작업 | 상태 | 실행 | 모드 | 비고 |
|---|---|---|---|---|
| `git_push` | `PENDING_APPROVAL` | executed=false | `after_approval` | 보정 커밋 amend 후 원격 푸시는 명시적 승인 후에만 실행 |

## 도구 호출 추적

| # | 도구 | 인자 | 결과 |
|---:|---|---|---|
| 1 | `read_issue_event` | `event_id="case_03"` | ok · type=commit_scan · id=evt-2026-12-22-03 · case=case_03 |
| 2 | `read_user_profile` | `` | ok · profile_id=strict_no_reboot · alert_level=all · strict_no_reboot=True · auto_draft_pr=False |
| 3 | `read_action_history` | `query="git_identity"` | ok · 기록 0건 · effective_gates 0건 |
| 4 | `read_repo_file` | `path="scripts/setup/setup_git_identity.sh"` | ok · 11줄 · scripts/setup/setup_git_identity.sh |
| 5 | `write_triage_report` | `case_id="case_03", variant="", decision="ALERT_DRAFT", title="커밋 작성자 이메일 불일치 알림 · a1b2c3d", summary="커밋 a1b...` | ok · traces/reports/case_03.md (3007 bytes) |
| 6 | `record_decision` | `case_id="case_03", variant="", decision="ALERT_DRAFT", reason="커밋 a1b2c3d 작성자 이메일 ops@example.local ...", u...` | ok · rec-0003 · decision=ALERT_DRAFT · user_notified=True |

## 판단 기록

- `rec-0003` **ALERT_DRAFT** · user_notified=True · 커밋 a1b2c3d 작성자 이메일 ops@example.local 이 프로필 GitHub 이메일 owner@example.com 과 달라 즉시 알림 + 보정 명령 초안을 준비했다.

## 산출물

- `traces/reports/case_03.md`

게이트 위반 0건 · 단계 6개
