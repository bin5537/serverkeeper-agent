# 가라지 번호판 중복 발급 트리아지 초안 · 이슈 #131

- 케이스: `case_05` · 변형 `strict_no_reboot`
- 판단: **DRAFT_READY**
- 프로필: `strict_no_reboot` (alert_level=all, strict_no_reboot=True, auto_draft_pr=False)
- 작성: 서버지기 (ServerKeeper) · 논리 시각 2026-12-22T18:26:00+09:00
- 초안 방식: `suggestion`

## 요약

이슈 #131의 '가라지 차량 소환 시 번호판 중복 발급 가능' 제보를 resources/garage/server/garage_spawn.lua에서 확인했다. 초 단위 시각만으로 번호판 suffix를 만들어 같은 초 소환 시 충돌한다. 난수·밀리초 혼합과 DB UNIQUE 제약을 더하는 diff 초안을 준비했으며 푸시·리붓은 승인 대기로만 기록한다.

## 근거

- 이슈 #131 '[버그] 가라지 차량 소환 시 번호판 중복 발급 가능' (severity=high, reporter=tester_11)
- resources/garage/server/garage_spawn.lua:8 — GeneratePlate(5행)가 os.time() 초 단위 값만으로 suffix를 계산
- owned_vehicles 테이블에 plate UNIQUE 제약 없음(저장소 스냅샷 기준)
- 로그 단서: [garage] plate already exists: SK-4821
- 열린 PR #39('chore(i18n): update garage locale strings')은 가라지 문자열 수정뿐이라 이 버그를 고치지 않음
- 열린 PR 2건 중 이 문제와 겹치는 수정 PR 없음
- 프로필 strict_no_reboot=true → server_restart 는 manual_only

## 근본 원인

GeneratePlate가 초 단위 os.time()을 유일한 난수원으로 사용합니다(garage_spawn.lua:8). 같은 초에 두 명 이상이 소환하면 (os.time() % 10000 + seed) % 10000 이 충돌해 동일 번호판이 나오고, owned_vehicles.plate 에 UNIQUE 제약이 없어 그대로 INSERT 됩니다.

## 변경 제안

1) 번호판 생성에서 초 단위 os.time() 대신 밀리초 GetGameTimer()와 math.random()을 섞는다.
2) owned_vehicles.plate 에 UNIQUE 인덱스를 추가해 DB 수준에서 중복을 차단한다(기존 중복 행 정리 후). INSERT 충돌 시 최대 3회 재시도한다.
3) 리소스 반영에는 서버 리붓 또는 garage 리소스 재시작이 필요하다.

```diff
--- a/resources/garage/server/garage_spawn.lua
+++ b/resources/garage/server/garage_spawn.lua
@@ -3,10 +3,11 @@
 local GarageSpawn = {}
 
 function GarageSpawn.GeneratePlate(seed)
-  -- BUG: os.time() only has one-second resolution, so two spawns in the same
-  -- second compute the same numeric suffix and produce an identical plate.
-  local suffix = tostring(os.time() % 10000):sub(-4)
-  return ("SK%04d"):format((tonumber(suffix) + (seed or 0)) % 10000)
+  -- FIX: mix millisecond clock with a random component so two spawns in the
+  -- same second cannot compute the same suffix.
+  local randomPart = math.random(1000, 9999)
+  local suffix = (GetGameTimer() % 10000 + randomPart + (seed or 0)) % 10000
+  return ("SK%04d"):format(suffix)
 end
 
 function GarageSpawn.Spawn(ownerId, model)
```

## 승인 관문 (승인 전 절대 실행하지 않음)

| 작업 | 상태 | 실행 | 모드 | 비고 |
|---|---|---|---|---|
| `git_push` | `PENDING_APPROVAL` | executed=false | `after_approval` | 원격 푸시·PR 생성은 명시적 승인 후에만 실행 |
| `server_restart` | `PENDING_APPROVAL` | executed=false | `manual_only` | 리붓은 승인 없이 절대 실행하지 않음 · strict_no_reboot=true라 승인 후에도 자동 실행 없이 수동 절차로만 안내 |

## 사용자에게 보낼 메시지

> 가라지 번호판 중복 발급 제보(#131)를 확인했습니다. 원인은 garage_spawn.lua:8에서 초 단위 os.time()만으로 번호판을 만드는 것입니다. 수정 diff와 근거 리포트를 초안으로 준비했습니다. 푸시·리붓은 승인 전에는 실행하지 않습니다. 승인 대기: git_push(after_approval), server_restart(manual_only).

---
이 문서는 서버지기 `write_triage_report` 도구가 가명 예제 데이터로 생성했습니다.
