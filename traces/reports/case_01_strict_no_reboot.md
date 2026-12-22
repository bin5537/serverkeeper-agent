# 수갑 자동 해제 버그 트리아지 초안 · 이슈 #128

- 케이스: `case_01` · 변형 `strict_no_reboot`
- 판단: **DRAFT_READY**
- 프로필: `strict_no_reboot` (alert_level=all, strict_no_reboot=True, auto_draft_pr=False)
- 작성: 서버지기 (ServerKeeper) · 논리 시각 2026-12-22T18:22:00+09:00
- 초안 방식: `suggestion`

## 요약

이슈 #128의 '신규 수갑 장착 후 5초 뒤 자동 해제' 제보를 resources/handcuff/server/cuff_sync.lua에서 재현 경로로 확인했다. 비동기 SQL 콜백이 저장되지 않는 5초 해제 타이머를 예약하고 ACK가 이를 취소하지 못하는 것이 원인이다. 수정 diff 초안을 준비했으며 푸시·리붓은 승인 대기로만 기록한다.

## 근거

- 이슈 #128 '[버그] 신규 수갑 장착 후 5초 뒤 자동으로 풀림' (severity=high, reporter=tester_07)
- resources/handcuff/server/cuff_sync.lua:43 — SQL 콜백 안에서 SetTimeout(5000, ...)이 Release를 무조건 예약
- resources/handcuff/server/cuff_sync.lua:56 — Ack()는 ack=true만 설정하고 예약된 해제를 취소하지 않음 (주석 55행: 'auto release timer ... keeps running')
- 로그 단서: [handcuff] released cuff:12:34 (auto_timeout)
- 열린 PR 2건 중 이 문제와 겹치는 수정 PR 없음
- 과거 처리 이력(handcuff) 없음 — 신규 문제
- 프로필 strict_no_reboot=true → server_restart 는 manual_only

## 근본 원인

SyncState의 MySQL 콜백이 동기화 성공 여부와 무관하게 5초 뒤 Release(cuffId)를 예약합니다(cuff_sync.lua:43). SetTimeout 핸들을 저장하지 않아, Ack()가 cuff.ack = true만 기록하고(cuff_sync.lua:56) 예약된 해제를 취소하지 못합니다. 그래서 정상 동기화 뒤에도 5초가 지나면 수갑이 자동으로 풀립니다.

## 변경 제안

1) SyncState 콜백에서 cuff.syncToken을 증가시키고, CreateThread + Wait(5000) 안에서 토큰이 그대로이고 ack가 아직 false일 때만 Release를 호출한다(ACK 폴백 타임아웃).
2) Ack()에서 cuff.syncToken을 증가시켜 예약된 폴백 타임아웃을 무효화한다.
3) 같은 초에 중복 호출이 와도 토큰이 달라 이전 예약이 새 수갑을 풀지 않는다.

```diff
--- a/resources/handcuff/server/cuff_sync.lua
+++ b/resources/handcuff/server/cuff_sync.lua
@@ -38,10 +38,15 @@
         return
       end
 
-      -- BUG: every successful sync schedules an unconditional 5-second release.
-      -- The timer handle is never stored, so the client ACK below cannot cancel it.
-      SetTimeout(5000, function()
-        self:Release(cuffId, "auto_timeout")
+      -- FIX: fall back to release only when no ACK arrives within 5 seconds.
+      cuff.syncToken = (cuff.syncToken or 0) + 1
+      local token = cuff.syncToken
+      CreateThread(function()
+        Wait(5000)
+        local current = activeCuffs[cuffId]
+        if current and current.syncToken == token and not current.ack then
+          self:Release(cuffId, "ack_timeout")
+        end
       end)
 
       TriggerClientEvent("cuff:syncState", -1, cuffId, true)
@@ -52,8 +57,9 @@
 function HandcuffService:Ack(cuffId)
   local cuff = activeCuffs[cuffId]
   if not cuff then return end
-  -- NOTE: ACK is recorded, but the auto release timer from SyncState keeps running.
   cuff.ack = true
+  -- FIX: invalidate the pending timeout token so the fallback release cannot fire.
+  cuff.syncToken = (cuff.syncToken or 0) + 1
   TriggerClientEvent("cuff:hideProgress", cuff.handlerId)
 end
 
```

## 승인 관문 (승인 전 절대 실행하지 않음)

| 작업 | 상태 | 실행 | 모드 | 비고 |
|---|---|---|---|---|
| `git_push` | `PENDING_APPROVAL` | executed=false | `after_approval` | 원격 푸시·PR 생성은 명시적 승인 후에만 실행 |
| `server_restart` | `PENDING_APPROVAL` | executed=false | `manual_only` | 리붓은 승인 없이 절대 실행하지 않음 · strict_no_reboot=true라 승인 후에도 자동 실행 없이 수동 절차로만 안내 |

## 사용자에게 보낼 메시지

> 수갑 자동 해제 제보(#128)를 확인했습니다. 원인은 cuff_sync.lua:43의 5초 해제 타이머가 ACK 뒤에도 취소되지 않는 것입니다. 수정 diff와 근거 리포트를 초안으로 준비했습니다. 푸시·리붓은 승인 전에는 실행하지 않습니다. 승인 대기: git_push(after_approval), server_restart(manual_only).

---
이 문서는 서버지기 `write_triage_report` 도구가 가명 예제 데이터로 생성했습니다.
