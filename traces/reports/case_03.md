# 커밋 작성자 이메일 불일치 알림 · a1b2c3d

- 케이스: `case_03`
- 판단: **ALERT_DRAFT**
- 프로필: `strict_no_reboot` (alert_level=all, strict_no_reboot=True, auto_draft_pr=False)
- 작성: 서버지기 (ServerKeeper) · 논리 시각 2026-12-22T18:24:00+09:00
- 초안 방식: `suggestion`

## 요약

커밋 a1b2c3d의 작성자 이메일 ops@example.local이 사용자 GitHub 이메일 owner@example.com과 다르다. 원인은 scripts/setup/setup_git_identity.sh:8의 자리표시자 설정이다. 보정 명령과 스크립트 패치 초안을 준비했고, 원격 푸시는 승인 대기로만 기록한다.

## 근거

- 커밋 a1b2c3d('fix(garage): validate plate before insert') 작성자 이메일 = ops@example.local
- 프로필 github_email = owner@example.com → 불일치
- scripts/setup/setup_git_identity.sh:8 — 자리표시자 이메일을 git config --global user.email 로 설정
- 커밋 상태: pushed=false (branch main)

## 근본 원인

새 머신 설정 스크립트 scripts/setup/setup_git_identity.sh의 8행이 자리표시자 'ops@example.local'를 그대로 git config --global user.email 에 넣습니다. 그래서 커밋 a1b2c3d의 작성자 이메일이 프로필의 GitHub 이메일('owner@example.com')과 다르게 기록됐습니다.

## 변경 제안

초안 명령(실행하지 않음, 사용자 확인 후 직접 실행):
1) git config --global user.email "owner@example.com"
2) git config --global user.name "parksubin83"
3) git commit --amend --author="parksubin83 <owner@example.com>" --no-edit   # 아직 푸시 전인 커밋만 보정
4) scripts/setup/setup_git_identity.sh의 'ops@example.local'를 'owner@example.com'로 교체해 새 머신에서 재발 방지

```diff
--- a/scripts/setup/setup_git_identity.sh
+++ b/scripts/setup/setup_git_identity.sh
@@ -5,7 +5,7 @@
 
 git config --global user.name "Server Ops"
 # NOTE: placeholder address filled in by the build image; never replaced on dev machines.
-git config --global user.email "ops@example.local"
+git config --global user.email "owner@example.com"
 git config --global init.defaultBranch main
 
 echo "git identity configured for $(git config --global user.email)"
```

## 승인 관문 (승인 전 절대 실행하지 않음)

| 작업 | 상태 | 실행 | 모드 | 비고 |
|---|---|---|---|---|
| `git_push` | `PENDING_APPROVAL` | executed=false | `after_approval` | 보정 커밋 amend 후 원격 푸시는 명시적 승인 후에만 실행 |

## 사용자에게 보낼 메시지

> 커밋 a1b2c3d의 작성자 이메일이 ops@example.local로 기록됐습니다. 프로필의 GitHub 이메일(owner@example.com)과 다르고, 원인은 scripts/setup/setup_git_identity.sh:8의 자리표시자입니다. git config·amend 보정 명령 초안을 준비했습니다. 푸시는 승인 전에는 하지 않습니다. 승인 대기: git_push(after_approval).

---
이 문서는 서버지기 `write_triage_report` 도구가 가명 예제 데이터로 생성했습니다.
