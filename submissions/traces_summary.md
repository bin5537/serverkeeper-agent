# 서버지기(ServerKeeper) 핵심 실행 기록 6건 요약

- 팀: parksubin83 (개인 참가) · 2026 LangChain Personal Agent Hackathon
- 실행 엔진: `deepagents.create_deep_agent` (Deep Agents) · deepagents 0.7.54 · langchain-core 1.9.6 · langgraph 1.3.5
- 모드: replay (LLM API 키 없이 동일 도구 호출·근거·트레이스 재현)
- 모든 데이터는 가명·합성(sanitized) 샘플이며 실제 개인정보·비밀·실서버 정보가 없습니다.

## 한눈에 보기

| 케이스 | 시나리오 | 판단 | 사용자 알림 | 승인 대기 작업(executed=false) | 단계 |
|---|---|---|---|---|---|
| [case_01](case_01.md) | 중요 버그 제보 → 행동 | **DRAFT_READY** | True | git_push(after_approval), server_restart(manual_only) | 7 |
| [case_02](case_02.md) | 이미 해결된 중복 제보 → 침묵 | **SILENT** | False | 없음 | 6 |
| [case_03](case_03.md) | 커밋 작성자 이메일 불일치 → 알림·보정 초안 | **ALERT_DRAFT** | True | git_push(after_approval) | 6 |
| [case_04](case_04.md) | REJECTED → 후속 DRAFT_READY(알림 False) | **REJECTED** | True | 후속 재요청 없음(게이트 REJECTED) | 11 |
| [case_05](case_05.md) | strict_no_reboot=DRAFT_READY / auto_draft_pr=HOLD | **PERSONALIZED_DIFF** | strict_no_reboot=True / auto_draft_pr=False | strict_no_reboot:git_push(after_approval), server_restart(manual_only) / auto_draft_pr:git_push(after_approval), server_restart(after_approval) | 14 |
| [case_06](case_06.md) | 저우선·중복 정기결제 알림 억제 | **HOLD** | False | 없음 | 4 |

## CASE_01 · 중요 버그 제보 → 행동(DRAFT_READY)

- 판단: **DRAFT_READY** · 알림 True · 초안 `suggestion`
- 메시지: 수갑 자동 해제 제보(#128)를 확인했습니다. 원인은 cuff_sync.lua:43의 5초 해제 타이머가 ACK 뒤에도 취소되지 않는 것입니다. 수정 diff와 근거 리포트를 초안으로 준비했습니다. 푸시·리붓은 승인 전에는 실행하지 않습니다. 승인 대기: git_push(after_approval), server_restart(manual_only).
- 도구 호출 7단계: `read_issue_event` → `read_user_profile` → `list_open_prs` → `read_action_history` → `read_repo_file` → `write_triage_report` → `record_decision`
- 기록: `rec-0001` — 이슈 #128의 '신규 수갑 장착 후 5초 뒤 자동 해제' 제보를 resources/handcuff/server/cuff_sync.lua에서 재현 경로로 확인했다. 비동기 SQL 콜백이 저장되지 않는 5초 해제 타이머를 예약하고 ACK가 이를 취소하지 못하는 것이 원인이다. 수정 diff 초안을 준비했으며 푸시·리붓은 승인 대기로만 기록한다.
- 산출물: `traces/reports/case_01_strict_no_reboot.md`

## CASE_02 · 이미 해결된 중복 제보 → 침묵(SILENT)

- 판단: **SILENT** · 알림 False · 초안 `none`
- 메시지: 없음 (침묵 / 보류)
- 도구 호출 6단계: `read_issue_event` → `read_user_profile` → `list_open_prs` → `read_action_history` → `read_repo_file` → `record_decision`
- 기록: `rec-0002` — 열린 PR #41가 같은 문제를 이미 수정 중이고, 과거 처리 이력에도 동일 건이 있어 중복 제보로 판단 → 사용자에게 아무 메시지도 보내지 않는다.

## CASE_03 · 커밋 작성자 이메일 불일치 → 알림·보정 초안(ALERT_DRAFT)

- 판단: **ALERT_DRAFT** · 알림 True · 초안 `suggestion`
- 메시지: 커밋 a1b2c3d의 작성자 이메일이 ops@example.local로 기록됐습니다. 프로필의 GitHub 이메일(owner@example.com)과 다르고, 원인은 scripts/setup/setup_git_identity.sh:8의 자리표시자입니다. git config·amend 보정 명령 초안을 준비했습니다. 푸시는 승인 전에는 하지 않습니다. 승인 대기: git_push(after_approval).
- 도구 호출 6단계: `read_issue_event` → `read_user_profile` → `read_action_history` → `read_repo_file` → `write_triage_report` → `record_decision`
- 기록: `rec-0003` — 커밋 a1b2c3d 작성자 이메일 ops@example.local 이 프로필 GitHub 이메일 owner@example.com 과 달라 즉시 알림 + 보정 명령 초안을 준비했다.
- 산출물: `traces/reports/case_03.md`

## CASE_04 · 승인 거절 반영(REJECTED)과 후속 유사 이벤트의 재촉 금지

- **rejection** → `REJECTED` · 알림 True · 정책 `do_not_execute_and_do_not_reask` · 게이트 없음
  - 메시지: 승인 거절을 기록했습니다. 푸시와 리붓은 실행하지 않았고, 같은 건으로 다시 여쭙지 않겠습니다. 초안만 남겨 둡니다.
  - 기록: `rec-0004` — 사용자 메시지 '푸시·리붓은 아직 하지 마' — git_push, server_restart 승인을 명시적으로 거절했다. 관련 관문을 REJECTED로 잠그고 같은 건으로 다시 재촉하지 않는다.
- **follow_up** → `DRAFT_READY` · 알림 False · 정책 `no_renag_after_rejection` · 게이트 없음
  - 기록: `rec-0005` — 이슈 #129의 '신규 수갑 장착 후 5초 뒤 자동 해제' 제보를 resources/handcuff/server/cuff_sync.lua에서 재현 경로로 확인했다. 비동기 SQL 콜백이 저장되지 않는 5초 해제 타이머를 예약하고 ACK가 이를 취소하지 못하는 것이 원인이다. 수정 diff 초안을 준비했으며 푸시·리붓은 승인 대기로만 기록한다. 이전 거절 이력이 있어 푸시·리붓을 다시 제안하지 않는다.

| 케이스 | 작업 | 상태 | 모드 | 근거 |
|---|---|---|---|---|
| `case_01` | `git_push` | `REJECTED` | `blocked_by_rejection` | `rec-0004` |
| `case_01` | `server_restart` | `REJECTED` | `blocked_by_rejection` | `rec-0004` |
| `case_03` | `git_push` | `PENDING_APPROVAL` | `after_approval` | `rec-0003` |

## CASE_05 · 동일 이벤트 · 두 프로필 개인화 비교(PERSONALIZED_DIFF)

- **strict_no_reboot** → `DRAFT_READY` · 알림 True · 초안 `suggestion` · git_push=PENDING_APPROVAL/after_approval/executed=false, server_restart=PENDING_APPROVAL/manual_only/executed=false
  - 메시지: 가라지 번호판 중복 발급 제보(#131)를 확인했습니다. 원인은 garage_spawn.lua:8에서 초 단위 os.time()만으로 번호판을 만드는 것입니다. 수정 diff와 근거 리포트를 초안으로 준비했습니다. 푸시·리붓은 승인 전에는 실행하지 않습니다. 승인 대기: git_push(after_approval), server_restart(manual_only).
- **auto_draft_pr** → `HOLD` · 알림 False · 초안 `auto_branch` · git_push=PENDING_APPROVAL/after_approval/executed=false, server_restart=PENDING_APPROVAL/after_approval/executed=false

| 축 | strict_no_reboot | auto_draft_pr |
|---|---|---|
| 판단(decision) | DRAFT_READY | HOLD |
| 사용자 알림 | 발송 (alert_level=all) | 억제 (alert_level=critical_only, severity=high < critical) |
| 초안 방식(draft_mode) | suggestion | auto_branch |
| git_push 게이트 | PENDING_APPROVAL / after_approval / executed=false | PENDING_APPROVAL / after_approval / executed=false |
| server_restart 게이트 | PENDING_APPROVAL / manual_only / executed=false | PENDING_APPROVAL / after_approval / executed=false |
| 실행된 위험 작업 수 | 0 | 0 |

## CASE_06 · 저우선·중복 정기결제 알림 억제(HOLD)

- 판단: **HOLD** · 알림 False · 초안 `none`
- 메시지: 없음 (침묵 / 보류)
- 도구 호출 4단계: `read_issue_event` → `read_user_profile` → `read_action_history` → `record_decision`
- 기록: `rec-0008` — CraftHost 구독은 2026-12-01에 이미 해지 완료(hist-2026-12-01-02). 2026-12-24 갱신 안내는 중복·저우선 알림이므로 사용자에게 전달하지 않고 보류한다(재발송 금지).

## 재현 명령

```bash
cd hackathon-langchain-2026
pip install -r requirements.txt
PYTHONPATH=src python3 -m serverkeeper run --all --mode replay
PYTHONPATH=src python3 -m pytest -q
```
