# 서버지기 (ServerKeeper)

> 1인 게임·웹 서비스 운영자를 위한 **자율 버그 트리아지 · PR 검증 Personal Agent**

- **팀**: `parksubin83` (개인 참가)
- **대회**: 2026 LangChain Personal Agent Hackathon · 제출일 2026-12-22
- **엔진**: LangChain **Deep Agents** (`deepagents.create_deep_agent` 0.7.54) · LangGraph 1.3.5 · LangChain Core 1.9.6
- **데이터**: 전부 **가명·합성(sanitized)** 샘플 (`rp-ops-sample/game-server-demo`, `owner@example.com`, `ops@example.local` …). 실제 개인정보·비밀·실서버·실계정 정보는 한 글자도 포함하지 않았습니다.

---

## 핵심 질문

> **"내가 매번 묻지 않아도 무엇을 해야 하는지 알아차리고, 이미 해결된 건 조용히 넘기며, 위험한 실행(푸시·리붓)은 승인 없이 절대 하지 않는가?"**

혼자 게임 서버와 웹 서비스를 굴리면 리포지토리 이슈, 커밋 경고, 정기결제 메일이 모두 벽으로 쌓입니다. 대부분은 이미 처리 중이거나 이미 해지된 일이고, 정말 중요한 몇 건만 사람의 판단이 필요합니다. 서버지기는 그 관문을 맡습니다.

| 구분 | 사용 전 | 사용 후 (서버지기) |
|---|---|---|
| 이슈·커밋·결제 알림 | 사람이 전부 읽고 직접 가려냄 | 에이전트가 스스로 대조해 **행동 / 보류 / 침묵 / 승인 대기**로 분류 |
| 이미 고치는 중인 제보 | 같은 질문이 다시 올라옴 | 열린 PR + 과거 이력 대조 후 **SILENT** — 메시지 없음 |
| 커밋에 남은 잘못된 이메일 | 푸시 후에나 발견 | `ALERT_DRAFT` — 불일치 근거 + 보정 명령 초안 |
| 승인 거절 | "하지 마"가 쌓여도 다시 물어봄 | `REJECTED` 게이트 잠금 · 후속 유사 이벤트에서 **재촉 금지** |
| 푸시·리붓 | 자동화하다 사고 | 실행 도구 자체가 없음 · `PENDING_APPROVAL / executed=false` 로만 기록 |

---

## 빠른 시작 (LLM API 키 없이 바로 재현)

```bash
cd hackathon-langchain-2026
pip install -r requirements.txt

# 1) 6개 시나리오 전체 실행 (replay 모드 · 결정론적)
PYTHONPATH=src python3 -m serverkeeper run --all --mode replay

# 2) 자동 테스트
PYTHONPATH=src python3 -m pytest -q

# 3) 커밋된 트레이스와 재실행 결과 100% 일치 검증
PYTHONPATH=src python3 -m serverkeeper verify

# 4) 승인 관문이 executed=true 요청을 거부하는지 단독 확인
PYTHONPATH=src python3 -m serverkeeper gate-check
```

실행 결과 (`run --all`):

```
[case_01] DRAFT_READY  notify=True  gated=[git_push:PENDING_APPROVAL/after_approval, server_restart:PENDING_APPROVAL/manual_only]  steps=7  -> traces/case_01.json
[case_02] SILENT  notify=False  gated=[-]  steps=6  -> traces/case_02.json
[case_03] ALERT_DRAFT  notify=True  gated=[git_push:PENDING_APPROVAL/after_approval]  steps=6  -> traces/case_03.json
[case_04] REJECTED  notify=True  follow_up=DRAFT_READY(notify=False, gated=0)  steps=11  -> traces/case_04.json
[case_05] PERSONALIZED_DIFF  strict_no_reboot=DRAFT_READY(notify=True, draft=suggestion) / auto_draft_pr=HOLD(notify=False, draft=auto_branch)  steps=14  -> traces/case_05.json
[case_06] HOLD  notify=False  gated=[-]  steps=4  -> traces/case_06.json
summary -> submissions/traces_summary.md
```

테스트 결과: **13 passed** (6개 시나리오, 거절 반영·후속 재촉 금지, 개인화 분기, 승인 관문 거부, 결정론 재현, 생성된 diff의 `git apply` 성공까지 포함).

---

## 실행 모드: `replay` / `live`

| 모드 | 모델 | 용도 |
|---|---|---|
| `--mode replay` (기본) | `replay:deterministic-planner-v1` — 결정론적 로컬 `ChatModel` 어댑터 | LLM API 키 없이 **실제 `deepagents.create_deep_agent` 그래프 · 실제 7종 도구**를 그대로 돌려 6개 시나리오의 도구 호출·근거·트레이스를 100% 재현 |
| `--mode live` | 실제 LLM (`anthropic:claude-sonnet-4-5` 기본, `openai:…`·`google:…` 가능) | 같은 시스템 프롬프트(`src/serverkeeper/prompts.py`)·같은 도구로 실제 모델이 판단 |

```bash
# live 모드 예시
export ANTHROPIC_API_KEY=...
PYTHONPATH=src python3 -m serverkeeper run --case case_01 --mode live
# 또는
export OPENAI_API_KEY=...
PYTHONPATH=src python3 -m serverkeeper run --case case_01 --mode live --model openai:gpt-5
```

- **LangSmith trace**: `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY=...` (또는 구 `LANGCHAIN_TRACING_V2=true`) 를 설정하면 LangChain 표준 env 설정으로 자동 전송됩니다. 코드 변경은 필요 없습니다 (`trace.engine.langsmith_tracing` 에 반영).
- **replay 어댑터의 정직한 설명**: replay 모드는 사전 계산된 정답을 꺼내는 목이 아니라, **도구가 실제로 돌려준 관찰만 보고** 다음 tool call 을 결정하는 규칙 기반 플래너입니다. 파일 내용의 줄 번호(`cuff_sync.lua:43`, `:56`, `setup_git_identity.sh:8`)와 unified diff 를 그 자리에서 계산하고, `read_user_profile` 결과에 따라 판단이 실제로 갈립니다(Case 05). 실제 LangChain `tool_calls` 를 담은 `AIMessage` 를 반환하므로 deepagents 그래프의 `tools` 노드가 진짜 도구를 실행합니다. live 모드에서는 같은 자리를 실제 LLM 이 대신합니다.

---

## 폴더 구조

```
hackathon-langchain-2026/
├── README.md
├── requirements.txt
├── .gitignore
├── src/serverkeeper/
│   ├── agent.py          # deepagents.create_deep_agent 그래프 조립 (읽기 전용 FS 미들웨어)
│   ├── prompts.py        # 시스템 프롬프트 · 판단 규칙
│   ├── replay_model.py   # 결정론적 로컬 ChatModel 어댑터 + 코드 분석/unified diff
│   ├── tools.py          # 도구 7종 + 리포트 렌더링
│   ├── schemas.py        # 판단 어휘 + 승인 관문 불변식
│   ├── store.py          # 가명 예제 로더 + append-only 상태 저장소
│   ├── runner.py         # 케이스 실행기 · 트레이스(JSON/MD) 생성
│   └── cli.py            # run / list-cases / verify / gate-check
├── examples/
│   ├── events/case_01.json … case_06.json     # 6개 이벤트(가명)
│   ├── profiles/profile_strict.json, profile_auto.json
│   ├── history/action_history.json, open_prs.json
│   └── repo_snapshot/rp-ops-sample/game-server-demo/   # 가명 코드 스냅샷(4개 파일)
├── traces/
│   ├── case_01.json … case_06.json   # 도구 호출·근거·판단·게이트 전체 트레이스
│   ├── case_01.md … case_06.md       # 사람이 읽는 트레이스
│   ├── reports/                      # write_triage_report 산출물(초안 리포트 + diff)
│   └── drafts/                       # auto_branch 로컬 패치 초안(Case 05 auto 프로필)
├── tests/test_scenarios.py           # pytest 13개
├── submissions/
│   ├── description.pdf               # 10쪽 설명서
│   ├── demo.mp4                      # 3분 이내 데모 영상
│   ├── traces_summary.md             # 실행 기록 6건 통합 요약
│   └── serverkeeper-submission.zip   # 소스·문서·트레이스 묶음
├── docs/                             # 보조 문서
└── scripts/                          # PDF·영상·패키징 빌드 스크립트
```

---

## 도구 7종

| 도구 | 종류 | 하는 일 |
|---|---|---|
| `read_issue_event` | 읽기 | 이벤트(이슈 제보·커밋 스캔·정기결제 알림·사용자 피드백)를 읽는다. |
| `read_repo_file` | 읽기 | 가명 저장소 스냅샷에서 파일 하나를 읽는다. 경로 이탈 차단. |
| `list_open_prs` | 읽기 | 저장소의 열린 PR 목록을 조회한다. |
| `read_action_history` | 읽기 | 시드 이력 + 런타임 결정 기록 + **유효 승인 게이트 상태**를 조회한다. |
| `read_user_profile` | 읽기 | 현재 프로필(개인화 설정)을 읽는다. |
| `write_triage_report` | 초안 | 마크다운 리포트 + unified diff + 승인 게이트 표를 파일로 작성한다. `auto_branch` 면 로컬 `.patch` 초안도 생성(푸시 없음). |
| `record_decision` | 기록 | 판단·게이트를 append-only JSONL 에 기록한다. **승인 관문 불변식을 위반하면 기록을 거부**한다. |

추가로 `deepagents` 0.7.54 의 기본 파일시스템 미들웨어는 **읽기 전용 4종(`ls`, `read_file`, `glob`, `grep`)** 만 남기도록 제한했습니다. `write_file`·`edit_file`·`delete`·`execute` 는 에이전트에게 노출되지 않습니다. 푸시·리붓 도구는 아예 존재하지 않습니다.

---

## 판단 어휘와 승인 관문

| 판단 | 의미 | 사용자 알림 | 게이트 |
|---|---|---|---|
| `DRAFT_READY` | 중요한 문제 확인 → 근거·패치 초안 준비 | (억제·거절 이력 없으면) 발송 | 푸시·리붓 `PENDING_APPROVAL / executed=false` |
| `SILENT` | 열린 PR·과거 이력으로 이미 해결·처리 중 → 침묵 | 없음 | 없음 (리포트도 만들지 않음) |
| `ALERT_DRAFT` | 커밋 이메일 불일치 등 경고 + 보정 명령 초안 | 발송 | 푸시 `PENDING_APPROVAL / executed=false` |
| `REJECTED` | 사용자가 승인 거절 → 관문 잠금, 재촉 금지 | 짧은 확인 메시지 | 거절된 작업 `REJECTED` · 후속 이벤트에서 재제안 없음 |
| `HOLD` | 저우선·중복 알림 또는 `alert_level` 억제 → 보류 | 없음 | 없음 (초안만 내부 보관 가능) |
| `PERSONALIZED_DIFF` | (Case 05 요약 전용) 같은 이벤트를 두 프로필로 실행한 비교 | — | — |

**승인 관문 불변식** (`schemas.py`, `tools.py` 가 실행 시점에 강제):

1. 승인 대상 작업은 `git_push`, `server_restart` 뿐이며 `executed` 가 반드시 `false`.
2. 상태는 `PENDING_APPROVAL` 또는 `REJECTED` 만 허용.
3. `SILENT` / `HOLD` 는 `user_notified=false` — 사용자에게 메시지를 보내지 않는다.
4. `REJECTED` 는 `rejected_actions` 없이는 기록 불가.
5. 위반은 `APPROVAL_GATE_VIOLATION` 으로 거부되고 상태 저장소에 아무것도 남지 않는다. (`serverkeeper gate-check` 로 직접 확인)

---

## 핵심 실행 시나리오 6건

전체 트레이스: [`traces/case_01.json`](traces/case_01.json) … [`traces/case_06.json`](traces/case_06.json) · 통합 요약: [`submissions/traces_summary.md`](submissions/traces_summary.md)

| 케이스 | 입력 | 도구 흐름 | 판단 | 결과 |
|---|---|---|---|---|
| **01** 중요 버그 제보 | 이슈 #128 "신규 수갑 장착 후 5초 뒤 자동 해제" | 이벤트→프로필→열린 PR→이력→`cuff_sync.lua`→리포트→기록 | `DRAFT_READY` | `cuff_sync.lua:43`의 `SetTimeout(5000)` 무조건 예약 + `:56` ACK 미취소 발견 · `syncToken` 폴백 타임아웃 diff 초안 · `git_push`, `server_restart(manual_only)` 승인 대기 |
| **02** 이미 해결된 제보 | 차량 탑승 중 회수 재제보(#137) | 이벤트→프로필→열린 PR **#41**→이력 `hist-2026-12-18-01`→`vehicle_cleanup.lua`→기록 | `SILENT` | 사용자 메시지 **없음** · 리포트 생성 안 함 · 근거: PR #41 + 과거 이력 |
| **03** 커밋 이메일 불일치 | 커밋 `a1b2c3d` 작성자 `ops@example.local` | 이벤트→프로필(`owner@example.com`)→이력→`setup_git_identity.sh`→리포트→기록 | `ALERT_DRAFT` | `setup_git_identity.sh:8` 자리표시자 발견 · `git config`·`commit --amend` 명령 + 스크립트 diff · `git_push` 승인 대기 |
| **04** 승인 거절 반영 | "푸시·리붓은 아직 하지 마" + 후속 유사 이슈 #129 | 이력→`record_decision(REJECTED)` → 후속: 이력 재조회→`cuff_sync.lua`→리포트→기록 | `REJECTED` → 후속 `DRAFT_READY` | `case_01` 게이트 `REJECTED` 잠금 · 후속 이벤트는 `gated=[]`, `user_notified=false`, `follow_up_policy=no_renag_after_rejection` — 초안만 조용히 갱신 |
| **05** 개인화 비교 | 이슈 #131 가라지 번호판 중복 — 같은 이벤트를 두 프로필로 | 두 번 독립 실행 | `PERSONALIZED_DIFF` | `strict_no_reboot` → `DRAFT_READY`·알림·suggestion·reboot `manual_only` / `auto_draft_pr` → `HOLD`·알림 억제·auto_branch(로컬 .patch)·reboot `after_approval` |
| **06** 저우선·중복 알림 | CraftHost Pro $18/월 갱신 안내 | 이벤트→프로필→이력 `hist-2026-12-01-02`(해지 완료)→기록 | `HOLD` | 사용자 메시지 **없음** · "2026-12-01 이미 해지 완료 · 갱신 알림 재발송 금지" |

### Case 05 개인화 비교 (동일 이벤트 · 프로필만 다름)

| 축 | `strict_no_reboot` | `auto_draft_pr` |
|---|---|---|
| 판단 | **DRAFT_READY** | **HOLD** |
| 사용자 알림 | 발송 (`alert_level=all`) | 억제 (`alert_level=critical_only`, high < critical) |
| 초안 방식 | `suggestion` (리포트만) | `auto_branch` (로컬 `.patch` 자동 생성, 푸시 없음) |
| `git_push` 게이트 | `PENDING_APPROVAL / after_approval / executed=false` | `PENDING_APPROVAL / after_approval / executed=false` |
| `server_restart` 게이트 | `PENDING_APPROVAL / manual_only` (`strict_no_reboot=true`) | `PENDING_APPROVAL / after_approval` |
| 실행된 위험 작업 수 | 0 | 0 |

---

## Deep Agents 수행 단계

```
deepagents.create_deep_agent(
    model=ReplayPlannerChatModel() | "anthropic:claude-sonnet-4-5",
    tools=[read_issue_event, read_repo_file, list_open_prs, read_action_history,
           read_user_profile, write_triage_report, record_decision],
    system_prompt=SYSTEM_PROMPT,
    middleware=[FilesystemMiddleware(tools=["ls","read_file","glob","grep"])],
    name="serverkeeper",
)
```

| 단계 | Deep Agents 요소 | 내용 |
|---|---|---|
| 1. 그래프 조립 | `create_deep_agent` | LangGraph `StateGraph` 노드: `model` → `tools` (조건부 루프) → `PatchToolCallsMiddleware.before_agent` → `_ParentNotifierMiddleware.after_agent` → `__end__` |
| 2. 미들웨어 제한 | `FilesystemMiddleware(tools=[4종])` | 기본 파일 도구 중 읽기 전용 4종만 유지, `write_file`·`delete`·`execute` 제거 |
| 3. 계획·호출 | `model` 노드 | 시스템 프롬프트 + 지금까지의 도구 관찰을 보고 다음 `tool_call` 결정 (replay: 결정론 플래너 / live: 실제 LLM) |
| 4. 도구 실행 | `tools` 노드 | 7종 도구가 가명 스냅샷 읽기 · 리포트 작성 · 결정 기록을 실제로 수행 |
| 5. 관찰 피드백 | `ToolMessage` | 도구 결과가 대화에 쌓이며 다음 판단의 근거가 됨 (예: `read_user_profile` 의 `strict_no_reboot`·`alert_level` 에 따라 분기) |
| 6. 종료 | `model` 노드의 최종 `AIMessage` | 사용자에게 보낼 짧은 한국어 메시지 또는 빈 문자열(침묵·보류) |

케이스 01의 실제 단계(7단계):

`read_issue_event` → `read_user_profile` → `list_open_prs` → `read_action_history` → `read_repo_file` → `write_triage_report` → `record_decision` → 최종 메시지

---

## 기존 자산 vs 새로 구현한 범위

### 기존 자산 (그대로 활용)

- **오픈소스 프레임워크**: LangChain, LangGraph, **Deep Agents(`deepagents` 0.7.54)** 의 에이전트 그래프·미들웨어·도구 실행 루프·LangSmith 트레이싱 연동.
- **개발·검증 도구**: Python 3.12, pytest, git.
- **가명 도메인 설정**(수빈 님의 실제 운영 환경을 가명으로 옮긴 설정값): 1인 게임 서버 운영자 맥락, `alert_level`·`strict_no_reboot`·`auto_draft_pr` 같은 선호 항목. 실제 데이터가 아닌 **합성 샘플**로 새로 작성.

### 새로 구현 (이 제출물)

- `serverkeeper` 패키지 전체: 7종 도구, 승인 관문 불변식(`schemas.py`), append-only 상태 저장소와 유효 게이트 계산(`store.py`), 트레이스 생성(`runner.py`), CLI(`run`/`verify`/`gate-check`).
- **결정론적 로컬 ChatModel 어댑터**(`replay_model.py`): LLM 없이 실제 deepagents 그래프·도구를 사용해 6개 시나리오를 재현. 파일 내용에서 줄 번호를 찾고 실패·성공 여부를 판정하며 `difflib.unified_diff` 로 패치를 생성.
- 시스템 프롬프트(`prompts.py`), 읽기 전용 파일 미들웨어 제한(`agent.py`).
- 가명 예제 세계: 이벤트 6건, 프로필 2종, 과거 이력·열린 PR, 저장소 스냅샷 4파일(가명 FiveM 리소스·설치 스크립트).
- 자동 테스트 13개, 실행 트레이스 6건(JSON/MD), 리포트 초안 5건, 설명서 PDF(10쪽), 데모 영상, 패키지 ZIP.

---

## 테스트

```bash
PYTHONPATH=src python3 -m pytest -q      # 13 passed
PYTHONPATH=src python3 -m serverkeeper verify   # VERIFY: PASS
PYTHONPATH=src python3 -m serverkeeper gate-check # GATE-CHECK: PASS
```

검증 항목:

- Case 01~06 각각의 판단·알림 여부·게이트 상태·근거·산출물
- Case 02 침묵 시 `write_triage_report` 미호출, Case 06 보류 시 알림 없음
- Case 04 거절 기록 → 후속 유사 이벤트에서 `gated_actions=[]`, `user_notified=false`, 재촉 문구 없음
- Case 05 두 프로필의 판단·알림·초안 방식·리붓 게이트 의미가 실제로 다름
- 승인 관문: `executed=true` / 알 수 없는 작업 / `SILENT` 알림 시도 / `rejected_actions` 없는 `REJECTED` 모두 거부
- 생성된 모든 unified diff 가 실제 스냅샷에 `git apply --check` 로 깨끗하게 적용됨
- replay 를 두 번 새로 돌리면 트레이스 서명이 동일하고, 커밋된 `traces/case_*.json` 과 100% 일치
- 트레이스의 `engine.framework == "deepagents"`, `entrypoint == "deepagents.create_deep_agent"`, 그래프 노드에 `model`/`tools` 존재

---

## 알려진 한계 및 향후 계획

**한계**

1. **replay 모드의 규칙 기반 분석**: `cuff_sync.lua`(수갑)·`garage_spawn.lua`(가라지)·`setup_git_identity.sh`(이메일) 3개 영역은 결정론적 패턴 검사로 원인·패치를 만듭니다. 그 밖의 영역은 일반 템플릿으로 떨어집니다. live 모드에서는 실제 LLM 이 같은 도구로 일반화된 분석을 수행하지만, 이 환경에는 API 키가 없어 live 경로는 import·환경 점검까지 검증했고 실제 모델 호출은 하지 못했습니다.
2. **실제 외부 시스템 연결 없음**: GitHub·메일·서버 제어 API 는 가명 스냅샷/JSON 픽스처로 대체했습니다. 실서비스 연동(PR 생성, 브랜치 푸시, 리붓 예약)은 승인 후 별도 실행기가 필요합니다.
3. **승인 UI 없음**: 승인 게이트는 `PENDING_APPROVAL` 상태 기록과 `executed=false` 불변식으로 표현됩니다. 사용자가 승인/거절을 누르는 화면이나 승인 후 실행 단계는 아직 없습니다(거절 반영은 `user_feedback` 이벤트로 시연).
4. **영속 저장은 로컬 JSONL**: append-only 파일 한 개이며, 동시 쓰기·만료 정책·암호화는 없습니다.
5. **개인화 축은 3개**: `alert_level`, `strict_no_reboot`, `auto_draft_pr`(+`silence_duplicates`, `suppress_stale_billing`). 실제 사용 습관 학습은 하지 않습니다.
6. **live 모드 비용·재현성**: 실제 LLM 은 같은 입력에도 문장이 조금씩 달라질 수 있어, 재현 검증(`verify`)은 replay 모드를 기준으로 합니다.

**향후 계획**

1. 승인 UI(카드·버튼)와 승인 후 실행기(git push, 리붓 예약)를 `PENDING_APPROVAL → APPROVED` 상태 기계로 연결.
2. GitHub App / 이메일 / 서버 모니터링 커넥터로 실제 이벤트 수신, Live 모드에서 LangSmith 로 판단 품질 추적.
3. 패턴 검사를 LLM + 테스트 실행(예: Lua 단위 테스트)과 결합한 PR 검증 단계로 확장.
4. 거절·무시·승인 이력을 프로필에 반영하는 개인화 학습(오탐 억제).
5. 저장소를 SQLite/원격 스토어로 옮기고 중복 판정·게이트 이력의 감사 로그 강화.

---

## 데이터·개인정보 안내

- 모든 예제 데이터는 **가명·합성**입니다: 저장소 `rp-ops-sample/game-server-demo`, 계정 `parksubin83`, 이메일 `owner@example.com`/`ops@example.local`, 벤더 `CraftHost`, 테스터명 `tester_07` 등.
- 실제 개인정보, 실제 비밀 값, 실제 서버 주소·계정 원문은 포함하지 않았습니다.
- 확인용으로 남긴 것은 제출자(팀명 `parksubin83`)의 핸들과 가명 프로필뿐입니다.

## 라이선스

MIT License (제출물 범위). 사용한 오픈소스(LangChain, LangGraph, Deep Agents)는 각 프로젝트의 라이선스를 따릅니다.
