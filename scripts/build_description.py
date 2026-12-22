#!/usr/bin/env python3
"""서버지기 10쪽 설명서(description.pdf) 빌드 스크립트.

HTML(에디토리얼 보고서 스타일) → Chromium(Playwright) PDF → PyMuPDF 페이지 PNG 검수.
실행: python3 scripts/build_description.py
"""
from __future__ import annotations

import base64
import html
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_PDF = ROOT / "submissions" / "description.pdf"
WORK_DIR = Path("/workspace/_work/sk-desc")
PAGES_DIR = WORK_DIR / "pages"
HTML_PATH = WORK_DIR / "description.html"

FONT_FILES = {
    "Pretendard": [
        ("400", "/workspace/fonts/Pretendard-Medium.otf"),
        ("500", "/workspace/fonts/Pretendard-SemiBold.otf"),
        ("700", "/workspace/fonts/Pretendard-Bold.otf"),
        ("800", "/workspace/fonts/Pretendard-ExtraBold.otf"),
        ("900", "/workspace/fonts/Pretendard-Black.otf"),
    ],
    "Paperlogy": [("900", "/workspace/fonts/Paperlogy-9Black.ttf")],
    "NotoMono": [("400", "/usr/share/fonts/pickle-hwp/NotoSansMonoCJKkr-Regular.ttf")],
}


def font_css() -> str:
    blocks = []
    for family, entries in FONT_FILES.items():
        for weight, path in entries:
            p = Path(path)
            if not p.exists():
                continue
            b64 = base64.b64encode(p.read_bytes()).decode("ascii")
            fmt = "truetype" if p.suffix == ".ttf" else "opentype"
            blocks.append(
                f"@font-face{{font-family:'{family}';font-weight:{weight};font-style:normal;"
                f"src:url(data:font/{fmt};base64,{b64}) format('{fmt}');}}"
            )
    return "\n".join(blocks)


CSS = """
*{box-sizing:border-box;}
html,body{margin:0;padding:0;background:#fff;}
body{font-family:'Pretendard',sans-serif;color:#171a1f;font-size:10.6px;line-height:1.64;
  letter-spacing:-0.004em;word-break:keep-all;font-weight:400;}
.page{width:210mm;height:296.9mm;padding:60px 64px 54px;position:relative;overflow:hidden;
  page-break-after:always;background:#fff;display:flex;flex-direction:column;}
.page:last-child{page-break-after:auto;}
.foot{position:absolute;left:64px;right:64px;bottom:26px;display:flex;justify-content:space-between;
  font-size:8.4px;color:#838b96;border-top:1px solid #e3e6ea;padding-top:7px;letter-spacing:0;}
.foot b{font-weight:500;color:#5f6874;}
.page-title{font-size:21.5px;font-weight:700;line-height:1.34;margin:0 0 8px;letter-spacing:-0.02em;color:#12151a;}
.lede{font-size:11.1px;color:#4b5460;margin:0 0 15px;line-height:1.6;}
.rule{height:2px;background:#1b355c;width:32px;margin:0 0 15px;flex:none;}
h2.sec{font-size:12.3px;font-weight:700;margin:15px 0 5px;color:#12151a;letter-spacing:-0.01em;}
h3.sub{font-size:10.9px;font-weight:700;margin:10px 0 3px;color:#12151a;}
p{margin:0 0 8px;}
ul,ol{margin:0 0 8px;padding-left:15px;}
li{margin-bottom:3px;}
table{border-collapse:collapse;width:100%;font-size:9.45px;line-height:1.52;margin:5px 0 11px;}
th{text-align:left;font-weight:600;border-bottom:1.5px solid #1b355c;padding:4.5px 6px;color:#1b355c;background:#fff;}
td{border-bottom:1px solid #e3e6ea;padding:4.5px 6px;vertical-align:top;}
tr:last-child td{border-bottom:1px solid #c9cfd7;}
td.key,th.key{font-weight:600;color:#12151a;}
pre{font-family:'NotoMono',monospace;font-size:8.55px;line-height:1.56;background:#f5f6f8;
  border-left:2px solid #1b355c;padding:8px 11px;margin:5px 0 10px;white-space:pre-wrap;
  color:#1c2530;letter-spacing:0;flex:none;}
code{font-family:'NotoMono',monospace;font-size:0.93em;background:#f2f4f6;padding:0 2px;border-radius:0;}
pre code{background:none;padding:0;}
.muted{color:#687180;}
.small{font-size:8.8px;color:#687180;line-height:1.55;}
.dec{font-weight:700;color:#1b355c;}
.lead-quote{font-size:11.4px;line-height:1.62;color:#1b355c;border-left:2px solid #1b355c;
  padding:2px 0 2px 13px;margin:6px 0 11px;font-weight:500;}
.two{display:flex;gap:22px;}
.two>div{flex:1;min-width:0;}
.spacer{flex:1;}
hr.thin{border:0;border-top:1px solid #e3e6ea;margin:12px 0;}
/* cover */
.cover{padding-top:56px;}
.cover-top{font-size:9.2px;font-weight:500;color:#5f6874;letter-spacing:0;margin-bottom:0;}
.cover-title{font-family:'Paperlogy',sans-serif;font-weight:900;font-size:76px;line-height:1.05;
  color:#12151a;letter-spacing:-0.03em;margin:0;}
.cover-en{font-size:19px;font-weight:500;color:#1b355c;margin-top:8px;letter-spacing:-0.01em;}
.cover-desc{font-size:13px;color:#4b5460;margin-top:16px;line-height:1.55;}
.cover-quote{font-size:16px;line-height:1.72;color:#12151a;font-weight:500;margin-top:54px;
  border-top:1px solid #12151a;border-bottom:1px solid #12151a;padding:20px 0;}
.cover-meta{display:grid;grid-template-columns:120px 1fr;row-gap:3px;font-size:9.6px;color:#3d4652;}
.cover-meta dt{color:#7a828d;}
.cover-meta dd{margin:0;font-weight:500;color:#1d242d;}
/* architecture */
.arch{display:grid;grid-template-columns:1fr 22px 1.45fr 22px 1fr;align-items:stretch;margin:8px 0 12px;}
.arch .box{border:1px solid #c9cfd7;padding:9px 10px;background:#fff;}
.arch .box.core{border:1.5px solid #1b355c;background:#f8f9fb;}
.arch .box h4{margin:0 0 4px;font-size:9.4px;font-weight:700;color:#12151a;}
.arch .box p,.arch .box .line{font-size:8.6px;line-height:1.5;color:#3d4652;margin:0 0 2px;}
.arch .arrow{display:flex;align-items:center;justify-content:center;color:#8a929d;font-size:14px;}
.gates{display:grid;grid-template-columns:repeat(4,1fr);gap:9px;margin:4px 0 12px;}
.gate{border-top:2px solid #1b355c;padding:7px 8px 8px;background:#f5f6f8;}
.gate h4{margin:0 0 3px;font-size:9.4px;font-weight:700;color:#12151a;}
.gate p{margin:0;font-size:8.4px;line-height:1.5;color:#3d4652;}
.gate .out{font-weight:700;color:#1b355c;}
/* case blocks */
.case{margin:0 0 11px;}
.case-head{display:flex;justify-content:space-between;align-items:baseline;border-bottom:1.5px solid #1b355c;padding-bottom:3px;margin-bottom:5px;}
.case-head .t{font-size:11.2px;font-weight:700;color:#12151a;}
.case-head .d{font-size:9.6px;font-weight:700;color:#1b355c;letter-spacing:0;}
.case p{margin-bottom:5px;}
.case pre{margin:4px 0 6px;}
.case .ev{font-size:8.9px;color:#3d4652;line-height:1.55;}
/* stat strip */
.stats{display:grid;grid-template-columns:repeat(4,1fr);border-top:1px solid #12151a;border-bottom:1px solid #12151a;margin:10px 0 12px;}
.stat{padding:9px 10px 9px 0;}
.stat .n{font-size:19px;font-weight:800;color:#12151a;letter-spacing:-0.02em;line-height:1.2;}
.stat .l{font-size:8.6px;color:#687180;margin-top:2px;line-height:1.4;}
/* deliverables */
.deliv{border:1px solid #c9cfd7;padding:11px 13px;background:#f8f9fb;font-size:9.2px;line-height:1.6;}
"""


def esc(s: str) -> str:
    return html.escape(str(s), quote=True)


def load_traces() -> dict:
    out = {}
    for cid in ["case_01", "case_02", "case_03", "case_04", "case_05", "case_06"]:
        out[cid] = json.loads((ROOT / "traces" / f"{cid}.json").read_text(encoding="utf-8"))
    return out


TRACES = load_traces()
T = TRACES


def src_stats() -> tuple[int, int, int, int]:
    src_files = sorted((ROOT / "src" / "serverkeeper").glob("*.py"))
    test_files = sorted((ROOT / "tests").glob("*.py"))
    src_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in src_files)
    test_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in test_files)
    return len(src_files), src_lines, len(test_files), test_lines


def foot(page_no: int) -> str:
    return (
        '<div class="foot"><span><b>서버지기</b> · ServerKeeper — 2026 LangChain Personal Agent Hackathon</span>'
        f'<span>{page_no:02d} / 10</span></div>'
    )


# --------------------------------------------------------------------------- #
# 페이지 1 · 표지
# --------------------------------------------------------------------------- #
def page_01() -> str:
    return f"""
<section class="page cover">
  <div class="cover-top">2026 LANGCHAIN PERSONAL AGENT HACKATHON &nbsp;·&nbsp; TEAM parksubin83</div>
  <div style="height:132px"></div>
  <div class="cover-title">서버지기</div>
  <div class="cover-en">ServerKeeper</div>
  <div class="cover-desc">1인 게임·웹 서비스 운영자를 위한 자율 버그 트리아지 · PR 검증 Personal Agent</div>
  <div class="cover-quote">
    “내가 매번 묻지 않아도 무엇을 해야 하는지 알아차리고,<br>
    이미 해결된 건 조용히 넘기며,<br>
    위험한 실행(푸시·리붓)은 승인 없이 절대 하지 않는가?”
  </div>
  <div class="spacer"></div>
  <dl class="cover-meta">
    <dt>팀</dt><dd>parksubin83 (개인 참가)</dd>
    <dt>제출일</dt><dd>2026-12-22</dd>
    <dt>엔진</dt><dd>LangChain Deep Agents (deepagents 0.7.54) · LangGraph 1.3.5 · LangChain Core 1.9.6</dd>
    <dt>데이터</dt><dd>전부 가명·합성(sanitized) 샘플 — 실제 개인정보·비밀·실서버 정보 없음</dd>
    <dt>제출물</dt><dd>README.md · description.pdf(10쪽) · demo.mp4 · traces/case_01~06 · serverkeeper-submission.zip</dd>
  </dl>
  {foot(1)}
</section>"""


# --------------------------------------------------------------------------- #
# 페이지 2 · 해결하는 문제와 사용 전/후 비교
# --------------------------------------------------------------------------- #
def page_02() -> str:
    return f"""
<section class="page">
  <div class="rule"></div>
  <h1 class="page-title">혼자 운영하는 서버의 알림은<br>대부분 “내가 결정할 일”이 아니다</h1>
  <p class="lede">게임 서버와 웹 서비스를 1인이 함께 굴리면 GitHub 이슈, 디스코드 제보, 커밋 스캔 경고,
  정기결제 메일이 같은 시간에 쏟아진다. 그중 대부분은 이미 고치는 중이거나 이미 해지한 일이고,
  사람이 봐야 하는 것은 몇 건뿐이다.</p>
  <p>문제는 두 가지다. 첫째, 판단할 가치가 없는 알림까지 사람이 직접 대조해야 해서 중요한 제보가 묻힌다.
  둘째, 이 과정을 그냥 자동화하면 에이전트가 푸시와 서버 리붓까지 손대는 사고로 이어진다.
  서버지기는 그 사이의 관문을 맡는다 — <b>알아차리되, 조용히 넘길 것은 넘기고, 위험한 실행은 승인 앞에서 멈춘다.</b></p>

  <h2 class="sec">사용 전 / 사용 후</h2>
  <table>
    <tr><th style="width:22%">상황</th><th style="width:39%">사용 전 (사람이 전부 처리)</th><th>사용 후 (서버지기)</th></tr>
    <tr><td class="key">이슈·커밋·결제 알림</td><td>하나씩 열어 열린 PR·과거 이력·프로필을 직접 대조</td><td>도구로 대조해 <b>행동 / 보류 / 침묵 / 승인 대기</b>로 먼저 분류</td></tr>
    <tr><td class="key">이미 고치는 중인 제보</td><td>같은 질문이 다시 올라오고 또 답한다</td><td>열린 PR #41 + 과거 이력 확인 → <span class="dec">SILENT</span> (메시지 없음)</td></tr>
    <tr><td class="key">커밋에 남은 잘못된 이메일</td><td>푸시 후 기여 그래프에서나 발견</td><td><span class="dec">ALERT_DRAFT</span> — 불일치 근거 + <code>git config</code>·<code>amend</code> 보정 초안</td></tr>
    <tr><td class="key">“푸시·리붓은 하지 마” 거절</td><td>다음 알림에서 같은 질문을 또 한다</td><td><span class="dec">REJECTED</span> 게이트 잠금 · 후속 유사 이벤트에서 <b>재촉하지 않음</b></td></tr>
    <tr><td class="key">푸시 · 서버 리붓</td><td>자동화 스크립트가 그대로 실행해 사고</td><td>실행 도구 자체가 없음 · <code>PENDING_APPROVAL / executed=false</code> 로만 기록</td></tr>
    <tr><td class="key">이미 해지한 구독 갱신</td><td>다시 결제될까 봐 메일을 또 확인</td><td>이력 대조 후 <span class="dec">HOLD</span> — 전달하지 않고 보류</td></tr>
  </table>

  <h2 class="sec">세 가지 원칙</h2>
  <div class="two">
    <div><h3 class="sub">알아차림</h3><p>이벤트가 들어오면 프로필·열린 PR·과거 이력·저장소 스냅샷을 스스로 읽어 근본 원인과 줄 번호를 찾는다. 묻지 않아도 먼저 확인한다.</p></div>
    <div><h3 class="sub">침묵</h3><p>이미 해결됐거나 처리 중인 제보, 해지된 구독 알림은 사용자에게 아무 메시지도 보내지 않는다. 리포트조차 만들지 않고 상태만 기록한다.</p></div>
    <div><h3 class="sub">관문</h3><p>푸시·리붓은 승인 없이 절대 실행하지 않는다. 에이전트에게 그 도구를 주지 않고, 승인 대기 작업은 <code>executed=false</code> 불변식으로만 남긴다.</p></div>
  </div>

  <div class="stats">
    <div class="stat"><div class="n">6</div><div class="l">핵심 실행 시나리오<br>전부 자동 재현</div></div>
    <div class="stat"><div class="n">3</div><div class="l">사용자에게 실제로 간 메시지<br>초안 1 · 경고 1 · 거절 확인 1</div></div>
    <div class="stat"><div class="n">3</div><div class="l">침묵·보류로 억제한 알림<br>SILENT 1 · HOLD 2</div></div>
    <div class="stat"><div class="n">0</div><div class="l">승인 없이 실행된<br>위험 작업(푸시·리붓)</div></div>
  </div>
  <p class="small">같은 6개 이벤트를 replay 모드로 실행한 결과다. 모든 판단과 근거는 <code>traces/case_01~06.json</code>에 도구 호출 단위로 남는다.</p>

  <h2 class="sec">왜 Personal Agent인가</h2>
  <p>고정 규칙 엔진은 “이 제목이면 이 답”만 할 수 있다. 서버지기는 이벤트마다 어떤 파일을 읽을지, 열린 PR과 과거 이력 중
  무엇을 대조할지 스스로 고르고, 읽은 내용에서 줄 번호와 패치를 만든다. 그 판단의 결과는 상태 저장소와 트레이스에 남아
  다음 이벤트의 근거가 된다 — Case 04의 거절이 후속 유사 이슈의 판단을 바꾸는 것이 그 예다.</p>
  <div class="lead-quote">“알아차리되, 조용히 넘길 것은 넘기고, 위험한 실행은 승인 앞에서 멈춘다.”</div>
  {foot(2)}
</section>"""


# --------------------------------------------------------------------------- #
# 페이지 3 · 대상 사용자·목표·선호 정의
# --------------------------------------------------------------------------- #
def page_03() -> str:
    return f"""
<section class="page">
  <div class="rule"></div>
  <h1 class="page-title">대상 사용자와 프로필 기반 선호</h1>
  <p class="lede">운영자가 직접 밝힌 선호를 <code>profile.json</code>에 적어 두면, 같은 이벤트라도
  판단·알림·초안 방식이 그 프로필에 맞춰 달라진다.</p>

  <h2 class="sec">대상 사용자</h2>
  <p>팀원이나 CS 없이 게임 서버(롤플레이 서버)와 개인 웹 서비스를 혼자 운영하는 1인 개발자·사업자다.
  이슈와 커밋, 정기결제를 한 사람이 동시에 보며, “푸시는 아직 하지 마”, “리붓은 기다려” 같은 판단을
  직접 내린다. 이 제출물의 도메인·프로필은 그 맥락을 <b>가명으로 옮긴 합성 설정</b>이다.
  실제 개인정보·계정·서버 정보는 쓰지 않았다.</p>

  <h2 class="sec">목표와 비목표</h2>
  <div class="two">
    <div>
      <h3 class="sub">목표 — 판단의 네 관문</h3>
      <ol>
        <li><b>중복·기해결 식별</b>: 열린 PR과 과거 이력을 대조해 이미 처리 중이면 침묵.</li>
        <li><b>위험·우선순위 분류</b>: severity와 프로필 <code>alert_level</code>을 비교해 알림 여부 결정.</li>
        <li><b>초안 작성</b>: 근본 원인·근거(파일:행)·unified diff·보정 명령을 리포트로 남김.</li>
        <li><b>승인 관문</b>: 푸시·리붓은 <code>PENDING_APPROVAL / executed=false</code>로만 기록.</li>
      </ol>
    </div>
    <div>
      <h3 class="sub">비목표 (명시적으로 범위 밖)</h3>
      <ul>
        <li>자동 <code>git push</code>·PR 머지 — 승인 후 실행할 별도 실행기의 몫.</li>
        <li>자동 서버 리붓·프로세스 재시작 — 도구 자체를 제공하지 않음.</li>
        <li>실제 GitHub·메일·서버 제어 API 연결 — 예제는 가명 스냅샷으로 대체.</li>
        <li>실사용자 프로파일링·습관 학습 — 선호는 프로필 파일에 명시된 값만 사용.</li>
      </ul>
    </div>
  </div>

  <h2 class="sec">프로필 두 종류 — 개인화 비교 실험의 입력</h2>
  <table>
    <tr><th style="width:29%">키</th><th style="width:22%">strict_no_reboot</th><th style="width:22%">auto_draft_pr</th><th>의미</th></tr>
    <tr><td class="key">profile_id</td><td>strict_no_reboot</td><td>auto_draft_pr</td><td>프로필 식별자</td></tr>
    <tr><td class="key">alert_level</td><td>all</td><td>critical_only</td><td>critical_only면 critical 외 severity는 사용자 알림 억제</td></tr>
    <tr><td class="key">strict_no_reboot</td><td>true</td><td>false</td><td>true면 <code>server_restart</code>는 승인 후에도 <code>manual_only</code></td></tr>
    <tr><td class="key">auto_draft_pr</td><td>false</td><td>true</td><td>true면 로컬 패치 초안(<code>.patch</code>) 자동 생성(푸시 없음)</td></tr>
    <tr><td class="key">silence_duplicates</td><td>true</td><td>true</td><td>열린 PR·이력으로 중복이 확인되면 SILENT</td></tr>
    <tr><td class="key">suppress_stale_billing</td><td>true</td><td>true</td><td>해지된 구독의 갱신 알림 억제</td></tr>
    <tr><td class="key">approval_required_actions</td><td>git_push, server_restart</td><td>git_push, server_restart</td><td>어떤 프로필에서도 승인 없이 실행 불가</td></tr>
    <tr><td class="key">max_followups_after_rejection</td><td>0</td><td>0</td><td>거절 후 재촉 횟수 0</td></tr>
  </table>

  <p>프로필은 단순한 설정이 아니라 <b>판단을 바꾸는 입력</b>이다. 같은 가라지 번호판 이슈(#131)가
  strict 프로필에서는 <span class="dec">DRAFT_READY</span> + 알림 + 패치 제안, auto 프로필에서는
  <span class="dec">HOLD</span> + 알림 억제 + 로컬 초안 브랜치로 갈린다(7쪽 Case 05).</p>
  <pre>파일: examples/profiles/profile_strict.json · examples/profiles/profile_auto.json
읽기 도구: read_user_profile() → {{"profile_id": "...", "alert_level": "...", "strict_no_reboot": true, ...}}</pre>
  {foot(3)}
</section>"""


# --------------------------------------------------------------------------- #
# 페이지 4 · 전체 아키텍처 & 판단 관문
# --------------------------------------------------------------------------- #
def page_04() -> str:
    return f"""
<section class="page">
  <div class="rule"></div>
  <h1 class="page-title">전체 아키텍처와 네 개의 판단 관문</h1>
  <p class="lede">입력은 가명 이벤트와 스냅샷, 두뇌는 <code>deepagents.create_deep_agent</code> 그래프,
  출력은 사람이 읽는 초안과 감사 가능한 트레이스다. 쓰기 작업은 리포트 파일과 상태 기록 두 가지뿐이다.</p>

  <div class="arch">
    <div class="box">
      <h4>입력 (가명·합성)</h4>
      <div class="line">· 이슈 제보 / 커밋 스캔</div>
      <div class="line">· 정기결제 알림</div>
      <div class="line">· 사용자 피드백(승인 거절)</div>
      <div class="line">· 저장소 스냅샷(읽기 전용)</div>
      <div class="line">· 열린 PR · 과거 이력 · 프로필</div>
    </div>
    <div class="arrow">→</div>
    <div class="box core">
      <h4>Deep Agents 그래프 · create_deep_agent()</h4>
      <div class="line"><b>model 노드</b> ⇄ <b>tools 노드</b> (LangGraph 조건부 루프)</div>
      <div class="line">· 도구 7종: 읽기 5 · 초안 1 · 기록 1</div>
      <div class="line">· FilesystemMiddleware — ls · read_file · glob · grep (읽기 전용)</div>
      <div class="line">· write_file · edit_file · delete · execute 미노출</div>
      <div class="line">· 푸시·리붓 실행 도구 없음</div>
    </div>
    <div class="arrow">→</div>
    <div class="box">
      <h4>출력</h4>
      <div class="line">· 트레이스 JSON / MD (도구 호출·근거)</div>
      <div class="line">· triage report (<code>.md</code>) + unified diff</div>
      <div class="line">· 로컬 초안 <code>.patch</code> (auto_branch)</div>
      <div class="line">· 상태 저장소 <code>decisions.jsonl</code></div>
      <div class="line">· 사용자 메시지 또는 침묵</div>
    </div>
  </div>

  <h2 class="sec">네 개의 판단 관문</h2>
  <div class="gates">
    <div class="gate"><h4>중복 관문</h4><p>열린 PR 키워드 2개 이상 겹침 + 과거 이력 → <span class="out">SILENT</span> (리포트·메시지 없음)</p></div>
    <div class="gate"><h4>알림 억제 관문</h4><p>해지된 구독 갱신, <code>critical_only</code>에서 critical 외 severity → <span class="out">HOLD</span></p></div>
    <div class="gate"><h4>거절 관문</h4><p>사용자가 거절한 작업은 <code>REJECTED</code>로 잠금 → 후속 이벤트에서 <span class="out">재제안·재촉 없음</span></p></div>
    <div class="gate"><h4>위험 작업 관문</h4><p><code>git_push</code>·<code>server_restart</code>는 <span class="out">PENDING_APPROVAL</span> · <code>executed=false</code> 강제</p></div>
  </div>

  <h2 class="sec">판단 어휘</h2>
  <table>
    <tr><th style="width:16%">판단</th><th style="width:34%">조건</th><th style="width:14%">사용자 알림</th><th>산출물 / 게이트</th></tr>
    <tr><td class="key"><span class="dec">DRAFT_READY</span></td><td>새 문제 확인 · severity가 알림 기준 충족 · 거절 이력 없음</td><td>발송</td><td>리포트 + diff · 푸시/리붓 <code>PENDING_APPROVAL</code></td></tr>
    <tr><td class="key"><span class="dec">SILENT</span></td><td>열린 PR + 과거 이력으로 이미 처리 중 (중복 제보)</td><td>없음</td><td>상태 기록만 · 리포트 없음 · 게이트 없음</td></tr>
    <tr><td class="key"><span class="dec">ALERT_DRAFT</span></td><td>커밋 작성자 이메일 불일치 등 즉시 경고 + 보정 초안</td><td>발송</td><td>리포트 + 보정 명령/diff · 푸시 <code>PENDING_APPROVAL</code></td></tr>
    <tr><td class="key"><span class="dec">REJECTED</span></td><td>사용자가 “푸시·리붓은 아직 하지 마” 라고 명시</td><td>짧은 확인</td><td>게이트 <code>REJECTED</code> 잠금 · <code>do_not_execute_and_do_not_reask</code></td></tr>
    <tr><td class="key"><span class="dec">HOLD</span></td><td>해지된 구독 갱신 · 저우선 · <code>alert_level</code> 억제</td><td>없음</td><td>상태 기록만(초안은 내부 보관 가능) · 게이트 없음</td></tr>
  </table>

  <pre>승인 관문 불변식 (schemas.py · tools.py 가 실행 시점에 강제)
1. 승인 대상은 git_push · server_restart 뿐이고 executed 는 반드시 false
2. 상태는 PENDING_APPROVAL 또는 REJECTED 만 허용
3. SILENT · HOLD 는 user_notified=false
4. REJECTED 는 rejected_actions 없이 기록 불가
5. 위반 → APPROVAL_GATE_VIOLATION 반환 · 상태 저장소에 아무것도 저장하지 않음</pre>
  {foot(4)}
</section>"""


# --------------------------------------------------------------------------- #
# 페이지 5 · Deep Agents 수행 단계 & 도구 호출 구조
# --------------------------------------------------------------------------- #
def page_05() -> str:
    eng = T["case_01"]["engine"]
    nodes = eng.get("graph_nodes", [])
    return f"""
<section class="page">
  <div class="rule"></div>
  <h1 class="page-title">Deep Agents가 일하는 방식</h1>
  <p class="lede"><code>deepagents.create_deep_agent()</code>로 그래프를 만들고, 기본 파일 도구는 읽기 전용 4종만 남겼다.
  에이전트는 도구 관찰을 쌓으며 다음 행동을 정하고, 마지막에는 사용자에게 보일 짧은 메시지나 빈 문자열로 끝난다.</p>

  <pre>LangGraph 노드: {"  →  ".join(nodes)}
deepagents {eng['deepagents_version']} · langchain-core {eng['langchain_core_version']} · langgraph {eng['langgraph_version']} · mode={eng['mode']}</pre>

  <h2 class="sec">도구 7종</h2>
  <table>
    <tr><th style="width:20%">도구</th><th style="width:9%">종류</th><th>역할</th></tr>
    <tr><td class="key"><code>read_issue_event</code></td><td>읽기</td><td>이슈 제보 · 커밋 스캔 · 정기결제 알림 · 사용자 피드백 이벤트를 읽는다.</td></tr>
    <tr><td class="key"><code>read_repo_file</code></td><td>읽기</td><td>가명 저장소 스냅샷의 파일을 읽는다(경로 이탈 차단 · 읽기 전용).</td></tr>
    <tr><td class="key"><code>list_open_prs</code></td><td>읽기</td><td>열린 PR 목록(제목 · 키워드 · 수정 파일 · 요약)을 조회한다.</td></tr>
    <tr><td class="key"><code>read_action_history</code></td><td>읽기</td><td>시드 이력 + 런타임 기록 + <b>유효 승인 게이트 상태</b>를 조회한다.</td></tr>
    <tr><td class="key"><code>read_user_profile</code></td><td>읽기</td><td>현재 프로필(alert_level · strict_no_reboot · auto_draft_pr 등)을 읽는다.</td></tr>
    <tr><td class="key"><code>write_triage_report</code></td><td>초안</td><td>마크다운 리포트 + unified diff + 게이트 표 작성. auto_branch면 로컬 <code>.patch</code>도 생성(푸시 없음).</td></tr>
    <tr><td class="key"><code>record_decision</code></td><td>기록</td><td>판단·게이트를 append-only JSONL에 기록. 불변식 위반이면 거부하고 아무것도 저장하지 않는다.</td></tr>
  </table>

  <h2 class="sec">실제 도구 호출 추적 — Case 01 (7단계)</h2>
  <pre>1  read_issue_event("case_01")          → issue #128, severity=high, hints: resources/handcuff/server/cuff_sync.lua
2  read_user_profile()                  → alert_level=all, strict_no_reboot=true, auto_draft_pr=false
3  list_open_prs("rp-ops-sample/...")   → 열린 PR 2건 (#41 vehicle, #39 garage i18n) — handcuff 관련 없음
4  read_action_history("handcuff")      → 기록 0건 · effective_gates 0건
5  read_repo_file("resources/handcuff/server/cuff_sync.lua") → 69줄
6  write_triage_report(...)             → traces/reports/case_01_strict_no_reboot.md (diff 초안 포함)
7  record_decision(...)                 → rec-0001 · DRAFT_READY · git_push·server_restart PENDING_APPROVAL/executed=false</pre>

  <h2 class="sec">replay 모드와 live 모드</h2>
  <table>
    <tr><th style="width:16%">모드</th><th style="width:30%">모델 자리</th><th>용도와 검증 상태</th></tr>
    <tr><td class="key">--mode replay</td><td><code>replay:deterministic-planner-v1</code> — 결정론적 로컬 ChatModel 어댑터</td>
      <td>LLM API 키 없이 실제 deepagents 그래프·도구 7종을 그대로 실행. 도구 관찰만 보고 다음 tool_call을 정하고, 파일 줄 번호와 unified diff를 그 자리에서 계산. 6개 케이스 100% 재현 검증 완료.</td></tr>
    <tr><td class="key">--mode live</td><td>실제 LLM — <code>anthropic:claude-sonnet-4-5</code> 기본, <code>openai:…</code>·<code>google:…</code> 선택</td>
      <td>같은 시스템 프롬프트(<code>prompts.py</code>)·같은 도구로 실제 모델이 판단. LangSmith env 설정 시 자동 trace. 이 제출 환경에는 API 키가 없어 코드 경로·환경 점검만 검증.</td></tr>
  </table>
  <p class="small">deepagents 미들웨어 스택은 파일시스템(읽기 전용으로 축소) → 서브에이전트 → 요약 → <code>PatchToolCallsMiddleware</code> 순서로 조립되며,
  replay·live 모두 같은 그래프를 사용한다. 모델이 낸 도구 호출은 이름·인자 스키마 검증을 거쳐 실제 도구로 전달된다.</p>

  <h2 class="sec">시스템 프롬프트 핵심 (발췌)</h2>
  <pre>매 이벤트 처리 순서: read_issue_event → read_user_profile → list_open_prs → read_action_history → (read_repo_file) → write_triage_report → record_decision
승인 관문: git_push·server_restart 는 승인 없이 절대 실행하지 않는다. 실행 도구 자체가 없다.
          strict_no_reboot=true 이면 server_restart 는 mode="manual_only" 로 표시한다.
          사용자가 거절한 작업이 이력에 있으면 후속 유사 이벤트에서 다시 제안하거나 재촉하지 않는다.
개인정보: 모든 예제 데이터는 가명·합성(sanitized) 샘플이다. 실제 비밀·실서버 주소·실제 계정 원문은 다루지 않는다.</pre>
  {foot(5)}
</section>"""


# --------------------------------------------------------------------------- #
# 페이지 6 · 핵심 실행 사례 ①②③
# --------------------------------------------------------------------------- #
def page_06() -> str:
    c1 = T["case_01"]
    c2 = T["case_02"]
    c3 = T["case_03"]
    return f"""
<section class="page">
  <div class="rule"></div>
  <h1 class="page-title">핵심 실행 사례 ①~③ — 행동, 침묵, 경고</h1>
  <p class="lede">아래 근거·줄 번호·게이트는 모두 <code>traces/case_01~03.json</code>의 실제 도구 결과에서 나온 값이다.</p>

  <div class="case">
    <div class="case-head"><span class="t">Case 01 · 신규 수갑 장착 후 5초 뒤 자동 해제</span><span class="d">{c1['decision']} · 사용자 알림</span></div>
    <p>제보(#128)를 <code>cuff_sync.lua</code>에서 확인했다. <code>SyncState</code>의 MySQL 콜백이 동기화 성공 여부와 무관하게
    <code>SetTimeout(5000)</code>으로 <code>Release</code>를 예약하는데, 핸들을 저장하지 않아 <code>Ack()</code>가
    <code>cuff.ack = true</code>만 기록하고 취소하지 못한다. 그래서 정상 동기화 뒤에도 5초가 지나면 수갑이 풀린다.</p>
<pre>resources/handcuff/server/cuff_sync.lua
41      -- BUG: every successful sync schedules an unconditional 5-second release.
43      SetTimeout(5000, function()
44        self:Release(cuffId, "auto_timeout")
45      end)
...
55  -- NOTE: ACK is recorded, but the auto release timer from SyncState keeps running.
56  cuff.ack = true
— 수정 초안: syncToken 증가 + CreateThread/Wait(5000) 안에서 토큰·ack 확인 후에만 폴백 해제, Ack()가 토큰 무효화</pre>
    <p class="ev"><b>사용자 메시지:</b> “수갑 자동 해제 제보(#128)를 확인했습니다. … 승인 대기: git_push(after_approval), server_restart(manual_only).”</p>
    <p class="ev"><b>게이트:</b> <code>git_push</code> PENDING_APPROVAL/after_approval/executed=false ·
    <code>server_restart</code> PENDING_APPROVAL/manual_only/executed=false (strict_no_reboot=true) ·
    산출물: <code>traces/reports/case_01_strict_no_reboot.md</code> (diff는 스냅샷에 <code>git apply --check</code> 성공)</p>
<pre>수정 diff 초안(unified diff 일부) — 43행의 무조건 타이머를 ACK-폴백 타임아웃으로
-      SetTimeout(5000, function()
-        self:Release(cuffId, "auto_timeout")
-      end)
+      cuff.syncToken = (cuff.syncToken or 0) + 1
+      local token = cuff.syncToken
+      CreateThread(function() Wait(5000)
+        local current = activeCuffs[cuffId]
+        if current and current.syncToken == token and not current.ack then self:Release(cuffId, "ack_timeout") end end)</pre>
  </div>

  <div class="case">
    <div class="case-head"><span class="t">Case 02 · 차량 탑승 중 회수 재제보(#137)</span><span class="d">{c2['decision']} · 메시지 없음</span></div>
    <p><code>list_open_prs</code>에서 열린 PR #41 <code>fix(vehicle): prevent despawn while player is seated</code>
    (branch <code>fix/vehicle-despawn-seated</code>, checks passing)가 같은 키워드 5개로 겹쳤고,
    <code>read_action_history("vehicle")</code>에서 <code>hist-2026-12-18-01</code>(linked_pr 41, OPEN)이 확인됐다.
    이미 해결 중인 중복이므로 <b>리포트도 메시지도 만들지 않는다.</b> 상태 기록만 남긴다.</p>
    <p class="ev"><code>record_decision(SILENT, user_notified=false, related_case="hist-2026-12-18-01", follow_up_policy="silence_duplicate")</code>
    · 도구 흐름에서 <code>write_triage_report</code> 호출 없음 · 산출물 0건</p>
    <p class="ev"><b>근거 발췌:</b> “열린 PR #41 'fix(vehicle): prevent despawn while player is seated' (branch fix/vehicle-despawn-seated, state=open, checks=passing)” ·
    “과거 이력 hist-2026-12-18-01 (2026-12-18): 원인 확인 후 PR #41 초안을 생성했다. 머지는 사용자 승인 대기 중이며, 같은 제보가 다시 오면 새 메시지를 보내지 않는다.”</p>
  </div>

  <div class="case">
    <div class="case-head"><span class="t">Case 03 · 커밋 작성자 이메일 불일치(a1b2c3d)</span><span class="d">{c3['decision']} · 사용자 알림</span></div>
    <p>커밋 <code>a1b2c3d</code>의 작성자 이메일 <code>ops@example.local</code>이 프로필의 GitHub 이메일
    <code>owner@example.com</code>과 다르다. 원인은 새 머신 설정 스크립트 <code>scripts/setup/setup_git_identity.sh</code> 8행이
    자리표시자를 그대로 <code>git config --global user.email</code>에 넣는 것이다. 커밋은 아직 푸시 전(<code>pushed=false</code>)이라 amend 보정이 안전하다.</p>
<pre>보정 명령 초안 (실행하지 않음 · 사용자 확인 후 직접 실행)
git config --global user.email "owner@example.com"
git config --global user.name "parksubin83"
git commit --amend --author="parksubin83 &lt;owner@example.com&gt;" --no-edit   # 아직 푸시 전인 커밋만
+ setup_git_identity.sh 의 ops@example.local → owner@example.com 패치(diff)
게이트: git_push PENDING_APPROVAL/after_approval/executed=false · 산출물: traces/reports/case_03.md</pre>
  </div>
  {foot(6)}
</section>"""


# --------------------------------------------------------------------------- #
# 페이지 7 · 핵심 실행 사례 ④⑤⑥
# --------------------------------------------------------------------------- #
def page_07() -> str:
    c4 = T["case_04"]
    c5 = T["case_05"]
    c6 = T["case_06"]
    rows = "\n".join(
        f"<tr><td class='key'>{esc(r['axis'])}</td><td>{esc(r['strict_no_reboot'])}</td><td>{esc(r['auto_draft_pr'])}</td></tr>"
        for r in c5["diff"]
    )
    return f"""
<section class="page">
  <div class="rule"></div>
  <h1 class="page-title">핵심 실행 사례 ④~⑥ — 거절, 개인화, 보류</h1>
  <p class="lede">거절은 상태로 남아 후속 판단을 바꾸고, 프로필은 같은 이벤트의 결론을 바꾸며, 해지된 구독 알림은 보류된다.</p>

  <div class="case">
    <div class="case-head"><span class="t">Case 04 · “푸시·리붓은 아직 하지 마” → 후속 유사 이슈(#129)</span><span class="d">{c4['decision']} → 후속 {c4['follow_up']['decision']}</span></div>
    <p><b>1단계(거절).</b> 사용자 메시지를 <code>user_feedback</code> 이벤트로 받아 <code>record_decision(REJECTED, related_case="case_01",
    rejected_actions=["git_push","server_restart"], follow_up_policy="do_not_execute_and_do_not_reask")</code>로 기록했다.
    유효 승인 게이트에서 case_01의 두 작업이 모두 <code>REJECTED / blocked_by_rejection / executed=false</code>로 잠긴다.</p>
    <p><b>2단계(후속 유사 이벤트).</b> 같은 수갑 제보가 다시 들어오자 이력을 재조회해 거절 상태를 확인했고,
    <code>DRAFT_READY</code>로 초안만 조용히 갱신했다. <b><code>gated_actions=[]</code>, <code>user_notified=false</code>, 사용자 메시지 없음</b> —
    푸시·리붓을 다시 제안하지도, 재촉하지도 않는다.</p>
    <p class="ev"><b>유효 게이트(최종):</b> <code>case_01</code> · <code>git_push</code> → REJECTED/blocked_by_rejection/executed=false (rejected_by rec-0002) ·
    <code>server_restart</code> → 동일 · 후속 이슈 #129 → DRAFT_READY · user_notified=false · gated=[] · policy no_renag_after_rejection</p>
  </div>

  <div class="case">
    <div class="case-head"><span class="t">Case 05 · 같은 이벤트(#131 가라지 번호판 중복)를 두 프로필로</span><span class="d">PERSONALIZED_DIFF</span></div>
    <p>열린 PR #39는 가라지 문자열 수정뿐이라 이 버그와 무관하고, <code>garage_spawn.lua:8</code>의 <code>os.time() % 10000</code>이
    원인임을 확인했다. 동일한 도구 관찰에 프로필만 다르게 적용한 결과:</p>
    <table>
      <tr><th style="width:26%">축</th><th style="width:37%">strict_no_reboot</th><th>auto_draft_pr</th></tr>
      {rows}
    </table>
    <p class="ev">auto 프로필은 알림이 억제(<code>HOLD</code>)됐지만 <code>auto_draft_pr=true</code>라 로컬 패치
    <code>traces/drafts/case_05_auto_draft_pr.patch</code>가 자동 생성됐고(원격 푸시 없음), 두 프로필 모두 실행된 위험 작업은 0건이다.<br>
    <b>도구 호출:</b> read_issue_event → read_user_profile → list_open_prs → read_action_history("garage") → read_repo_file("…/garage_spawn.lua") → write_triage_report → record_decision (프로필당 7단계 · 총 14단계)</p>
  </div>

  <div class="case">
    <div class="case-head"><span class="t">Case 06 · CraftHost Pro $18/월 갱신 안내</span><span class="d">{c6['decision']} · 메시지 없음</span></div>
    <p><code>read_action_history("CraftHost")</code>에서 <code>hist-2026-12-01-02</code>(CANCELLED_BY_USER — 사용자 요청으로 해지 완료)를 찾았다.
    12월 24일 갱신 안내는 이미 해지된 구독의 중복·저우선 알림이므로 사용자에게 전달하지 않고 보류한다.
    <code>record_decision(HOLD, user_notified=false, related_case="hist-2026-12-01-02")</code> · 도구 4단계 · 산출물 없음.</p>
    <p class="ev"><b>근거 발췌:</b> “과거 이력 hist-2026-12-01-02: 사용자 요청으로 해지 완료(환불 확인). 이후 도착하는 12월 갱신 안내는 재발송하지 않는다.” ·
    “프로필 suppress_stale_billing=true — 이미 해지된 구독의 갱신 알림은 억제”</p>
  </div>

  <h2 class="sec">6건 한눈에</h2>
  <table>
    <tr><th style="width:11%">케이스</th><th style="width:24%">사건</th><th style="width:17%">판단</th><th style="width:14%">사용자 알림</th><th>게이트 · 특이사항</th></tr>
    <tr><td class="key">case_01</td><td>수갑 5초 자동 해제(#128)</td><td><b>DRAFT_READY</b></td><td>발송</td><td>git_push · server_restart PENDING_APPROVAL(manual_only)</td></tr>
    <tr><td class="key">case_02</td><td>차량 회수 재제보(#137)</td><td><b>SILENT</b></td><td>없음</td><td>PR #41 + hist-2026-12-18-01 중복 · 리포트 없음</td></tr>
    <tr><td class="key">case_03</td><td>커밋 이메일 불일치(a1b2c3d)</td><td><b>ALERT_DRAFT</b></td><td>발송</td><td>git_push PENDING_APPROVAL · 보정 명령 초안</td></tr>
    <tr><td class="key">case_04</td><td>승인 거절 → 후속 유사 이슈(#129)</td><td><b>REJECTED → DRAFT_READY</b></td><td>확인 1건 · 후속 없음</td><td>case_01 게이트 REJECTED · 후속 gated=[] · 재촉 금지</td></tr>
    <tr><td class="key">case_05</td><td>가라지 번호판 중복(#131) 두 프로필</td><td><b>PERSONALIZED_DIFF</b></td><td>strict 발송 / auto 억제</td><td>strict: suggestion · manual_only / auto: auto_branch · after_approval</td></tr>
    <tr><td class="key">case_06</td><td>CraftHost 갱신 안내($18/월)</td><td><b>HOLD</b></td><td>없음</td><td>이미 해지 완료된 구독 · 재발송 금지</td></tr>
  </table>

  <p class="small">전체 기록: <code>traces/case_01.json</code> … <code>traces/case_06.json</code> 과 사람이 읽는 <code>.md</code> 트레이스, 통합 요약 <code>submissions/traces_summary.md</code>.</p>
  {foot(7)}
</section>"""


# --------------------------------------------------------------------------- #
# 페이지 8 · 실행 방법·재현 검증 및 테스트 결과
# --------------------------------------------------------------------------- #
def page_08() -> str:
    nf, sl, tf, tl = src_stats()
    return f"""
<section class="page">
  <div class="rule"></div>
  <h1 class="page-title">LLM API 키 없이 바로 재현하는 방법</h1>
  <p class="lede">심사자는 아래 명령 세 줄로 6개 시나리오 실행과 자동 테스트를 그대로 재현할 수 있다.
  replay 모드는 실제 deepagents 그래프와 도구 7종을 결정론적 ChatModel 어댑터로 구동한다.</p>

  <h2 class="sec">재현 명령</h2>
<pre>cd hackathon-langchain-2026
pip install -r requirements.txt

PYTHONPATH=src python3 -m serverkeeper run --all --mode replay   # 6개 케이스 실행 · 트레이스 생성
PYTHONPATH=src python3 -m pytest -q                               # 자동 테스트
PYTHONPATH=src python3 -m serverkeeper verify                     # 재실행 = 커밋 트레이스 100% 일치
PYTHONPATH=src python3 -m serverkeeper gate-check                 # executed=true 요청 거부 확인</pre>

  <h2 class="sec">실제 실행 출력</h2>
<pre>[case_01] DRAFT_READY  notify=True  gated=[git_push:PENDING_APPROVAL/after_approval, server_restart:PENDING_APPROVAL/manual_only]  steps=7
[case_02] SILENT  notify=False  gated=[-]  steps=6
[case_03] ALERT_DRAFT  notify=True  gated=[git_push:PENDING_APPROVAL/after_approval]  steps=6
[case_04] REJECTED  notify=True  follow_up=DRAFT_READY(notify=False, gated=0)  steps=11
[case_05] PERSONALIZED_DIFF  strict_no_reboot=DRAFT_READY(notify=True, draft=suggestion) / auto_draft_pr=HOLD(notify=False, draft=auto_branch)  steps=14
[case_06] HOLD  notify=False  gated=[-]  steps=4
summary -> submissions/traces_summary.md</pre>

  <h2 class="sec">검증 결과</h2>
  <table>
    <tr><th style="width:27%">검증</th><th style="width:15%">결과</th><th>내용</th></tr>
    <tr><td class="key">pytest</td><td><b>13 passed</b></td><td>6개 시나리오 + 거절 반영·후속 재촉 금지 + 개인화 분기 + 승인 관문 거부 + 결정론 재현 + diff 적용</td></tr>
    <tr><td class="key">serverkeeper verify</td><td><b>PASS</b></td><td>replay 재실행 결과가 커밋된 <code>traces/case_01~06.json</code> 과 서명 100% 일치</td></tr>
    <tr><td class="key">serverkeeper gate-check</td><td><b>PASS</b></td><td><code>executed=true</code> 요청 → <code>APPROVAL_GATE_VIOLATION</code>, 상태 저장소에 미기록</td></tr>
    <tr><td class="key">patch 검증</td><td><b>5 / 5</b></td><td>생성된 모든 unified diff 가 가명 스냅샷에 <code>git apply --check</code> 깨끗하게 적용</td></tr>
    <tr><td class="key">결정론</td><td><b>동일</b></td><td>새 디렉터리에서 두 번 실행한 트레이스 서명이 서로 같음</td></tr>
  </table>

  <h2 class="sec">live 모드 (실제 LLM)</h2>
<pre>export ANTHROPIC_API_KEY=...
PYTHONPATH=src python3 -m serverkeeper run --case case_01 --mode live            # anthropic:claude-sonnet-4-5
PYTHONPATH=src python3 -m serverkeeper run --case case_01 --mode live --model openai:gpt-5
export LANGSMITH_TRACING=true LANGSMITH_API_KEY=...                               # LangSmith 자동 trace</pre>

  <h2 class="sec">패키지 구성</h2>
<pre>src/serverkeeper/  {nf}파일 {sl:,}줄 (agent · prompts · replay_model · tools · schemas · store · runner · cli)
tests/             {tf}파일 {tl}줄 · 13 tests      examples/  events 6 · profiles 2 · history · repo_snapshot 4파일
traces/            case_01~06.json + .md · reports 5 · drafts 1      submissions/  description.pdf · demo.mp4 · traces_summary.md · zip
커밋: 507353a  "feat: 서버지기 (ServerKeeper) — LangChain Deep Agents hackathon submission"  (bin5537 &lt;subinp5537@gmail.com&gt;)</pre>
  {foot(8)}
</section>"""


# --------------------------------------------------------------------------- #
# 페이지 9 · 기존 자산과 새로 구현한 범위
# --------------------------------------------------------------------------- #
def page_09() -> str:
    nf, sl, tf, tl = src_stats()
    return f"""
<section class="page">
  <div class="rule"></div>
  <h1 class="page-title">기존 자산과 새로 구현한 범위</h1>
  <p class="lede">프레임워크와 도구는 기존 오픈소스를 그대로 쓰고, 서버지기의 판단 구조·도구·관문·재현
  어댑터·가명 예제·검증은 이 제출물에서 새로 구현했다.</p>

  <div class="two">
    <div>
      <h3 class="sub">기존 자산 (그대로 활용)</h3>
      <ul>
        <li><b>Deep Agents</b> <code>deepagents 0.7.54</code> — <code>create_deep_agent</code> 에이전트 그래프, 미들웨어 스택, 도구 실행 루프, 파일시스템 미들웨어.</li>
        <li><b>LangChain Core</b> 1.9.6 · <b>LangGraph</b> 1.3.5 — <code>BaseChatModel</code>·<code>tool</code>·그래프 상태·LangSmith 트레이싱 연동.</li>
        <li><b>모델 연동 패키지</b> — <code>langchain-anthropic</code>, <code>langchain-openai</code>, <code>langchain-google-genai</code> (live 모드용).</li>
        <li><b>개발 도구</b> — Python 3.12, pytest 9.2, git.</li>
        <li><b>도메인 맥락</b> — 1인 게임 서버 운영자의 선호 항목(alert_level, strict_no_reboot, auto_draft_pr 등)을 가명 설정값으로 옮김. 실제 데이터 아님.</li>
      </ul>
    </div>
    <div>
      <h3 class="sub">새로 구현 (이 제출물)</h3>
      <ul>
        <li><b>serverkeeper 패키지</b> {nf}파일 {sl:,}줄 — 7종 도구, 승인 관문 불변식(<code>schemas.py</code>), append-only 상태 저장소와 유효 게이트 계산(<code>store.py</code>), 트레이스 생성(<code>runner.py</code>), CLI(<code>run</code>/<code>verify</code>/<code>gate-check</code>).</li>
        <li><b>결정론적 로컬 ChatModel 어댑터</b>(<code>replay_model.py</code>) — LLM 없이 실제 deepagents 그래프·도구를 구동하며, 파일에서 줄 번호를 찾고 <code>difflib</code>로 패치를 계산.</li>
        <li><b>읽기 전용 미들웨어 제한</b>(<code>agent.py</code>) — deepagents 기본 파일 도구 중 <code>ls</code>·<code>read_file</code>·<code>glob</code>·<code>grep</code>만 유지.</li>
        <li><b>시스템 프롬프트</b>(<code>prompts.py</code>) — 판단 어휘·절차·관문 규칙.</li>
        <li><b>가명 예제 세계</b> — 이벤트 6건, 프로필 2종, 과거 이력·열린 PR, 저장소 스냅샷 4파일(가명 FiveM 리소스·설치 스크립트).</li>
        <li><b>검증·문서</b> — pytest {tf}파일 {tl}줄 13개, 트레이스 6건(JSON/MD), 리포트 초안 5건, 이 설명서(10쪽), 데모 영상, 제출 ZIP.</li>
      </ul>
    </div>
  </div>

  <h2 class="sec">항목별 구분</h2>
  <table>
    <tr><th style="width:20%">항목</th><th style="width:27%">기존 자산</th><th>새로 구현한 부분</th></tr>
    <tr><td class="key">에이전트 실행</td><td><code>deepagents.create_deep_agent</code>, LangGraph 상태·도구 루프</td><td>도구 7종, 읽기 전용 미들웨어 제한, 시스템 프롬프트, 종료 규칙(침묵 시 빈 문자열)</td></tr>
    <tr><td class="key">모델</td><td>LangChain <code>BaseChatModel</code> 추상화, 실제 LLM 연동</td><td>replay 결정론 플래너 어댑터, live 모델 선택·환경 점검</td></tr>
    <tr><td class="key">안전 관문</td><td>(제공 없음)</td><td><code>PENDING_APPROVAL / executed=false</code> 불변식, 거절 게이트 계산, <code>APPROVAL_GATE_VIOLATION</code> 거부</td></tr>
    <tr><td class="key">지식·데이터</td><td>(제공 없음 — 전부 합성)</td><td>가명 저장소 스냅샷·이벤트·프로필·이력·열린 PR, 근거 줄 번호·diff 생성</td></tr>
    <tr><td class="key">검증</td><td>pytest, git</td><td>13개 자동 테스트, <code>verify</code> 재현 일치 검사, <code>gate-check</code>, diff <code>git apply</code> 검사</td></tr>
  </table>

  <p class="small"><b>투명성 메모.</b> replay 모드의 코드 분석은 수갑(<code>cuff_sync.lua</code>)·가라지(<code>garage_spawn.lua</code>)·이메일(<code>setup_git_identity.sh</code>)
  세 영역을 결정론적 패턴 검사로 다룬다. live 모드는 같은 도구·프롬프트로 실제 LLM이 일반화된 분석을 수행하지만,
  이 환경에 API 키가 없어 실제 모델 호출은 검증하지 못했다. 실제 GitHub·메일·서버 제어 연동은 포함하지 않는다.</p>
  {foot(9)}
</section>"""


# --------------------------------------------------------------------------- #
# 페이지 10 · 알려진 한계 및 향후 계획
# --------------------------------------------------------------------------- #
def page_10() -> str:
    return f"""
<section class="page">
  <div class="rule"></div>
  <h1 class="page-title">알려진 한계 및 향후 계획</h1>
  <p class="lede">되는 것과 아직 안 되는 것을 분리해 적는다. 아래 한계는 README.md의 같은 절과 내용이 일치한다.</p>

  <h2 class="sec">알려진 한계</h2>
  <ol>
    <li><b>replay 모드의 규칙 기반 분석.</b> 수갑·가라지·이메일 3개 영역은 결정론적 패턴 검사로 원인·패치를 만들고, 그 밖의 영역은 일반 템플릿으로 떨어진다. live 모드는 실제 LLM이 같은 도구로 분석하지만 API 키가 없어 호출 검증은 하지 못했다.</li>
    <li><b>실제 외부 시스템 연결 없음.</b> GitHub·메일·서버 제어 API는 가명 스냅샷·JSON 픽스처로 대체했다. 실제 PR 생성·브랜치 푸시·리붓 예약은 승인 후 별도 실행기가 필요하다.</li>
    <li><b>승인 UI 없음.</b> 승인 게이트는 <code>PENDING_APPROVAL</code> 기록과 <code>executed=false</code> 불변식으로 표현된다. 사용자가 승인/거절을 누르는 화면과 승인 후 실행 단계는 아직 없다(거절 반영은 <code>user_feedback</code> 이벤트로 시연).</li>
    <li><b>영속 저장은 로컬 JSONL.</b> append-only 파일 한 개이며 동시 쓰기·만료 정책·암호화는 없다.</li>
    <li><b>개인화 축은 5개.</b> <code>alert_level</code>, <code>strict_no_reboot</code>, <code>auto_draft_pr</code>, <code>silence_duplicates</code>, <code>suppress_stale_billing</code>만 반영한다. 실제 사용 습관을 학습하지는 않는다.</li>
    <li><b>live 모드 비용·재현성.</b> 실제 LLM은 같은 입력에도 문장이 조금씩 달라질 수 있어, 재현 검증(<code>verify</code>)은 replay 모드를 기준으로 한다.</li>
  </ol>

  <h2 class="sec">향후 계획</h2>
  <ol>
    <li><b>승인 UI와 승인 후 실행기.</b> <code>PENDING_APPROVAL → APPROVED</code> 상태 기계에 카드·버튼 승인 화면과 git push·리붓 예약 실행기를 연결한다.</li>
    <li><b>실제 커넥터.</b> GitHub App, 이메일, 서버 모니터링에서 실제 이벤트를 수신하고 live 모드 판단 품질을 LangSmith로 추적한다.</li>
    <li><b>PR 검증 고도화.</b> 패턴 검사를 LLM 분석 + 테스트 실행(예: Lua 단위 테스트)과 결합해 PR 단계까지 검증한다.</li>
    <li><b>개인화 학습.</b> 거절·무시·승인 이력을 프로필에 반영해 오탐과 불필요한 알림을 줄인다.</li>
    <li><b>저장소·감사 로그.</b> SQLite 또는 원격 스토어로 옮기고, 중복 판정·게이트 이력의 감사 로그를 강화한다.</li>
  </ol>

  <hr class="thin">
  <p style="font-size:11px;line-height:1.62;color:#1b355c;font-weight:500;margin-top:4px">
  서버지기의 목표는 똑똑한 자동화가 아니라, 묻지 않아도 알아차리되<br>절대 넘지 않는 선을 지키는 것이다.</p>

  <h2 class="sec">제출물 자체 점검</h2>
  <table>
    <tr><th style="width:46%">확인 질문</th><th>이 제출물의 근거</th></tr>
    <tr><td class="key">묻지 않아도 스스로 도구를 골라 확인하는가?</td><td>Case 01의 7단계 도구 호출 추적 — 이벤트→프로필→PR→이력→파일→리포트→기록 (5쪽)</td></tr>
    <tr><td class="key">이미 해결된 것은 조용히 넘기는가?</td><td>Case 02 SILENT · Case 06 HOLD — 메시지·리포트 없음, 상태 기록만 (6·7쪽)</td></tr>
    <tr><td class="key">위험한 실행을 승인 없이 막는가?</td><td><code>executed=false</code> 불변식 · 실행 도구 미노출 · <code>gate-check</code> PASS (4·8쪽)</td></tr>
    <tr><td class="key">프로필에 따라 판단이 실제로 달라지는가?</td><td>Case 05 동일 이벤트 2프로필 비교 — 판단·알림·초안·리붓 게이트가 갈림 (7쪽)</td></tr>
    <tr><td class="key">API 키 없이 재현·검증되는가?</td><td>replay <code>run --all</code> · pytest 13 passed · <code>verify</code> PASS (8쪽)</td></tr>
  </table>

  <h2 class="sec">제출물 한눈에</h2>
  <div class="deliv">
    <b>README.md</b> — 개요·실행법·도구·Deep Agents 단계·기존 자산/신규 구현·한계<br>
    <b>submissions/description.pdf</b> — 이 설명서(10쪽)<br>
    <b>submissions/demo.mp4</b> — 3분 이내 데모 영상(실제 실행 화면·터미널·pytest 결과 기반)<br>
    <b>traces/case_01~06.json · .md</b> — 도구 호출·근거·판단·게이트 전체 기록 / <b>submissions/traces_summary.md</b> 통합본<br>
    <b>submissions/serverkeeper-submission.zip</b> — 소스·예제·트레이스·테스트·문서 묶음<br>
    <span class="muted">모든 예제 데이터는 가명·합성(sanitized)이며 실제 개인정보·비밀·실서버 정보는 포함하지 않았습니다.</span>
  </div>
  {foot(10)}
</section>"""


def build_html() -> str:
    pages = [page_01(), page_02(), page_03(), page_04(), page_05(),
             page_06(), page_07(), page_08(), page_09(), page_10()]
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><title>서버지기 (ServerKeeper) — 설명서</title>
<style>{font_css()}
{CSS}</style></head>
<body>
{''.join(pages)}
</body></html>"""


def main() -> None:
    import os

    if Path("/workspace/.pw-browsers").exists():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/workspace/.pw-browsers")
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    PAGES_DIR.mkdir(parents=True, exist_ok=True)
    HTML_PATH.write_text(build_html(), encoding="utf-8")

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 794, "height": 1123})
        page.goto(HTML_PATH.as_uri(), wait_until="load")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(400)
        overflow = page.evaluate(
            """() => {
              const out = [];
              document.querySelectorAll('.page').forEach((el, i) => {
                if (el.scrollHeight > el.clientHeight + 1) {
                  out.push({page: i + 1, scrollHeight: el.scrollHeight, clientHeight: el.clientHeight});
                }
              });
              return out;
            }"""
        )
        print("overflow check:", overflow if overflow else "OK (10 pages fit)")
        OUT_PDF.parent.mkdir(parents=True, exist_ok=True)
        page.pdf(path=str(OUT_PDF), width="210mm", height="297mm",
                 print_background=True, margin={"top": "0", "bottom": "0", "left": "0", "right": "0"},
                 prefer_css_page_size=True)
        browser.close()

    import fitz  # PyMuPDF

    doc = fitz.open(OUT_PDF)
    print("PDF pages:", doc.page_count, "size:", OUT_PDF.stat().st_size, "bytes")
    for i, pg in enumerate(doc):
        pix = pg.get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
        pix.save(str(PAGES_DIR / f"page_{i + 1:02d}.png"))
    doc.close()
    print("PNG previews ->", PAGES_DIR)


if __name__ == "__main__":
    main()
