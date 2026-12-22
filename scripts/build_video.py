#!/usr/bin/env python3
"""서버지기 데모 영상 빌드 스크립트 (2:00~2:45, 1920x1080, H.264/AAC).

흐름
  1) 문장(chunk)별 한국어 TTS(edge-tts) 생성 + 길이 측정 → 타임라인 계산
  2) 슬라이드를 PIL 로 2000x1125 렌더링(터미널 장면은 단계별 reveal)
  3) 프레임마다 느린 줌(1.00↔1.035), 장면 간 크로스페이드, 하단 자막을 합성해
     ffmpeg stdin 으로 전달 → 저장소 나레이션 WAV 와 함께 MP4 인코딩
  4) ffprobe 검증 + 주요 프레임 PNG 추출

실행: python3 scripts/build_video.py
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
WORK = Path("/workspace/_work/sk-video")
AUDIO_DIR = WORK / "audio"
SLIDES_DIR = WORK / "slides"
FRAMES_DIR = WORK / "frames"
OUT_MP4 = ROOT / "submissions" / "demo.mp4"

W, H = 2000, 1125          # 슬라이드 원본(줌 크롭 여유)
OUT_W, OUT_H = 1920, 1080
FPS = 25
VOICE = "ko-KR-SunHiNeural"
RATE = "+25%"

LEAD_IN, CHUNK_GAP, SCENE_TAIL, XFADE = 0.45, 0.30, 0.55, 0.40

# --------------------------------------------------------------------------- #
# 팔레트 · 폰트
# --------------------------------------------------------------------------- #
BG = (249, 248, 245)
INK = (18, 21, 26)
NAVY = (27, 53, 92)
MUTED = (107, 115, 128)
RULE = (214, 211, 205)
SOFT = (240, 239, 235)
TERM_BG = (20, 24, 30)
TERM_FG = (229, 232, 235)
TERM_DIM = (138, 147, 160)
TERM_OK = (143, 209, 158)
TERM_WARN = (232, 195, 122)
TERM_ACC = (159, 193, 232)
TERM_RED = (224, 128, 120)
TERM_GREEN = (127, 184, 138)

FONT_PATHS = {
    "black": "/workspace/fonts/Paperlogy-9Black.ttf",
    "xb": "/workspace/fonts/Pretendard-ExtraBold.otf",
    "b": "/workspace/fonts/Pretendard-Bold.otf",
    "sb": "/workspace/fonts/Pretendard-SemiBold.otf",
    "m": "/workspace/fonts/Pretendard-Medium.otf",
    "mono": "/usr/share/fonts/pickle-hwp/NotoSansMonoCJKkr-Regular.ttf",
}
_font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def F(name: str, size: int) -> ImageFont.FreeTypeFont:
    key = (name, size)
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(FONT_PATHS[name], size)
    return _font_cache[key]


def new_canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), BG)
    return img, ImageDraw.Draw(img)


def header(d: ImageDraw.ImageDraw, right: str = "2026 LangChain Personal Agent Hackathon") -> None:
    d.text((130, 66), "서버지기 · ServerKeeper", font=F("sb", 30), fill=NAVY)
    d.text((1870, 70), right, font=F("m", 26), fill=MUTED, anchor="ra")


# --------------------------------------------------------------------------- #
# 슬라이드 (2000x1125)
# --------------------------------------------------------------------------- #
def slide_s01(stage: int = 0) -> Image.Image:
    img, d = new_canvas()
    header(d)
    d.text((130, 140), "알림은 쏟아지는데,", font=F("xb", 84), fill=INK)
    d.text((130, 244), "결정할 것은 몇 건뿐", font=F("xb", 84), fill=INK)
    d.text((134, 376), "하루에 들어오는 6개 이벤트 · 사용자에게 보여줄 것은 3건", font=F("sb", 34), fill=MUTED)

    rows = [
        ("GitHub 이슈 #137", "차량 탑승 중 회수됨 · 재제보", "이미 고치는 중  →  SILENT"),
        ("GitHub 이슈 #128", "신규 수갑 장착 후 5초 뒤 자동 해제", "새 버그  →  DRAFT_READY"),
        ("커밋 스캔 a1b2c3d", "작성자 ops@example.local (불일치)", "경고 + 보정 초안  →  ALERT_DRAFT"),
        ("결제 메일 CraftHost", "$18/월 · 12-24 자동 갱신 예정", "이미 해지 완료  →  HOLD"),
    ]
    y = 470
    for src, title, status in rows:
        d.line((130, y - 14, 1870, y - 14), fill=RULE, width=2)
        d.text((130, y), src, font=F("mono", 27), fill=NAVY)
        d.text((560, y - 2), title, font=F("sb", 33), fill=INK)
        d.text((1870, y), status, font=F("b", 30), fill=MUTED, anchor="ra")
        y += 92
    d.line((130, y - 14, 1870, y - 14), fill=RULE, width=2)
    d.text((130, y + 12), "examples/events/case_01~06.json — 전부 가명·합성(sanitized) 샘플", font=F("m", 26), fill=MUTED)
    return img


def slide_s02(stage: int = 0) -> Image.Image:
    img, d = new_canvas()
    header(d)
    d.text((134, 150), "1인 게임·웹 서비스 운영자를 위한 Personal Agent", font=F("sb", 36), fill=MUTED)
    d.text((120, 198), "서버지기", font=F("black", 172), fill=INK)
    d.text((134, 410), "ServerKeeper", font=F("xb", 56), fill=NAVY)

    principles = [
        ("알아차림", "이벤트·프로필·PR·이력을 스스로 대조"),
        ("침묵", "이미 해결된 제보, 해지된 알림은 넘긴다"),
        ("관문", "푸시·리붓은 승인 앞에서 멈춘다"),
    ]
    y = 250
    for title, desc in principles:
        d.text((1120, y), title, font=F("xb", 46), fill=NAVY)
        d.text((1120, y + 58), desc, font=F("m", 30), fill=INK)
        d.line((1120, y + 112, 1870, y + 112), fill=RULE, width=2)
        y += 140

    d.line((130, 640, 1870, 640), fill=NAVY, width=2)
    d.text((130, 672), "“내가 매번 묻지 않아도 무엇을 해야 하는지 알아차리고,", font=F("sb", 42), fill=INK)
    d.text((130, 734), "이미 해결된 건 조용히 넘기며,", font=F("sb", 42), fill=INK)
    d.text((130, 796), "위험한 실행(푸시·리붓)은 승인 없이 절대 하지 않는가?”", font=F("sb", 42), fill=NAVY)
    return img


def slide_s03(stage: int = 0) -> Image.Image:
    img, d = new_canvas()
    header(d)
    d.text((130, 136), "Deep Agents 그래프 위의 도구 7종", font=F("xb", 68), fill=INK)

    boxes = [
        (130, 640, "입력 · 가명 샘플", [
            "이슈 제보 / 커밋 스캔",
            "정기결제 알림 / 사용자 피드백",
            "열린 PR · 과거 이력 · 프로필",
            "저장소 스냅샷 (읽기 전용)",
        ]),
        (710, 1300, "deepagents.create_deep_agent()", [
            "model <-> tools 노드 (LangGraph)",
            "도구 7종 — 읽기 5 · 초안 1 · 기록 1",
            "FilesystemMiddleware: ls·read_file·glob·grep",
            "write_file · delete · execute 미노출",
            "푸시 · 리붓 실행 도구 없음",
        ]),
        (1370, 1870, "출력", [
            "트레이스 JSON / MD",
            "triage report + unified diff",
            "로컬 .patch 초안 (auto_branch)",
            "decisions.jsonl (상태 저장소)",
            "사용자 메시지 또는 침묵",
        ]),
    ]
    y0, y1 = 250, 520
    for i, (x0, x1, title, lines) in enumerate(boxes):
        core = i == 1
        d.rectangle((x0, y0, x1, y1), outline=NAVY if core else RULE, width=4 if core else 2,
                    fill=(246, 247, 249) if core else BG)
        d.text((x0 + 22, y0 + 18), title, font=F("b", 29), fill=NAVY if core else INK)
        ly = y0 + 72
        for ln in lines:
            d.text((x0 + 22, ly), ln, font=F("m", 24), fill=INK if core else MUTED)
            ly += 36
    for ax in (658, 1328):
        d.text((ax, 366), "→", font=F("m", 44), fill=MUTED, anchor="mm")

    # 도구 목록
    d.text((130, 566), "도구 (tools)", font=F("b", 32), fill=NAVY)
    tools_l = ["read_issue_event", "read_repo_file", "list_open_prs", "read_action_history"]
    tools_r = ["read_user_profile", "write_triage_report", "record_decision"]
    for i, t in enumerate(tools_l):
        d.text((130 + (i % 2) * 470, 622 + (i // 2) * 48), t, font=F("mono", 27), fill=INK)
    for i, t in enumerate(tools_r):
        d.text((130 + (i % 2) * 470, 718 + (i // 2) * 48), t, font=F("mono", 27), fill=INK)

    # 승인 관문 불변식
    d.text((1080, 566), "승인 관문 불변식 — schemas.py · tools.py", font=F("b", 32), fill=NAVY)
    rules = [
        "git_push · server_restart → executed 는 반드시 false",
        "상태는 PENDING_APPROVAL 또는 REJECTED 만",
        "SILENT · HOLD → user_notified=false · 메시지 없음",
        "REJECTED → rejected_actions 필수 · 후속 재촉 금지",
        "위반 시 APPROVAL_GATE_VIOLATION · 저장하지 않음",
    ]
    ry = 622
    for r in rules:
        d.text((1080, ry), "· " + r, font=F("mono", 25), fill=INK)
        ry += 52
    return img


def slide_s04(stage: int = 0) -> Image.Image:
    img, d = new_canvas()
    header(d, "Case 01 · DRAFT_READY")
    d.text((130, 130), "수갑이 5초 뒤 풀린다 — 원인은 저장되지 않는 타이머", font=F("xb", 54), fill=INK)
    d.text((130, 212), "이슈 #128 · severity high · reporter tester_07 · area handcuff", font=F("mono", 26), fill=MUTED)

    # 코드 블록
    bx0, by0, bx1, by1 = 130, 262, 1150, 560
    d.rectangle((bx0, by0, bx1, by1), fill=TERM_BG)
    d.text((bx0 + 26, by0 + 20), "resources/handcuff/server/cuff_sync.lua", font=F("mono", 25), fill=TERM_ACC)
    code_lines = [
        ("41", "-- BUG: every successful sync schedules an unconditional 5-second release.", TERM_FG),
        ("43", "SetTimeout(5000, function()", TERM_WARN),
        ("44", '  self:Release(cuffId, "auto_timeout")', TERM_WARN),
        ("45", "end)", TERM_WARN),
        ("55", "-- NOTE: ACK is recorded, but the auto release timer ... keeps running.", TERM_FG),
        ("56", "cuff.ack = true", TERM_WARN),
    ]
    ly = by0 + 64
    for num, text, color in code_lines:
        d.text((bx0 + 26, ly), num, font=F("mono", 24), fill=TERM_DIM)
        d.text((bx0 + 92, ly), text, font=F("mono", 24), fill=color)
        ly += 36

    if stage == 0:
        d.text((130, 596), "로그 단서", font=F("b", 30), fill=NAVY)
        d.rectangle((130, 642, 1150, 736), fill=SOFT)
        d.text((152, 668), "[handcuff] released cuff:12:34 (auto_timeout)", font=F("mono", 28), fill=INK)
        d.text((130, 772), "→ 비동기 SQL 콜백이 5초 해제를 무조건 예약 · ACK가 취소하지 못함", font=F("sb", 30), fill=INK)
    else:
        d.rectangle((130, 588, 1150, 888), fill=TERM_BG)
        d.text((156, 608), "수정 diff 초안 — unified diff (스냅샷에 git apply --check 성공)", font=F("mono", 24), fill=TERM_ACC)
        diff_lines = [
            ("-", '      SetTimeout(5000, function() ... self:Release(cuffId, "auto_timeout") ...', TERM_RED),
            ("+", "      cuff.syncToken = (cuff.syncToken or 0) + 1", TERM_GREEN),
            ("+", "      local token = cuff.syncToken", TERM_GREEN),
            ("+", "      CreateThread(function() Wait(5000)", TERM_GREEN),
            ("+", "        if current.syncToken == token and not current.ack then", TERM_GREEN),
            ("+", '          self:Release(cuffId, "ack_timeout") end end)', TERM_GREEN),
        ]
        ly = 660
        for sign, text, color in diff_lines:
            d.text((156, ly), sign + " " + text, font=F("mono", 23), fill=color)
            ly += 35

    # 오른쪽: 승인 관문 · 산출물 · 실행 0
    rx = 1210
    d.text((rx, 262), "승인 관문", font=F("b", 32), fill=NAVY)
    gates = [
        ("git_push", "PENDING_APPROVAL · after_approval", "executed=false"),
        ("server_restart", "PENDING_APPROVAL · manual_only", "executed=false"),
    ]
    gy = 318
    for name, status, ex in gates:
        d.line((rx, gy - 10, 1870, gy - 10), fill=RULE, width=2)
        d.text((rx, gy), name, font=F("mono", 28), fill=INK)
        d.text((rx, gy + 40), status, font=F("mono", 22), fill=MUTED)
        d.text((1870, gy + 4), ex, font=F("mono", 23), fill=NAVY, anchor="ra")
        gy += 104
    d.line((rx, gy - 10, 1870, gy - 10), fill=RULE, width=2)

    d.text((rx, 552), "산출물", font=F("b", 30), fill=NAVY)
    d.text((rx, 598), "traces/reports/", font=F("mono", 23), fill=INK)
    d.text((rx, 630), "  case_01_strict_no_reboot.md", font=F("mono", 23), fill=INK)

    d.text((rx, 706), "실행된 위험 작업", font=F("b", 30), fill=NAVY)
    d.text((rx, 748), "0", font=F("xb", 130), fill=INK)
    d.text((rx + 120, 820), "푸시 0 · 리붓 0", font=F("sb", 30), fill=MUTED)

    d.text((rx, 884), "사용자 메시지 — “초안을 준비했습니다. 승인 대기: …”", font=F("m", 23), fill=MUTED)
    return img


def slide_s05(stage: int = 0) -> Image.Image:
    img, d = new_canvas()
    header(d, "traces/case_01.json")
    d.text((130, 130), "실제 실행 기록 — 도구 호출 7단계", font=F("xb", 58), fill=INK)

    x0, y0, x1, y1 = 130, 226, 1870, 920
    d.rectangle((x0, y0, x1, y1), fill=TERM_BG)
    d.text((x0 + 28, y0 + 22), "$ PYTHONPATH=src python3 -m serverkeeper run --case case_01 --mode replay",
           font=F("mono", 25), fill=TERM_WARN)
    d.line((x0, y0 + 66, x1, y0 + 66), fill=(52, 59, 70), width=2)

    lines: list[tuple[str, tuple[int, int, int]]] = []
    lines.append(("[case_01] DRAFT_READY  notify=True  gated=[git_push:PENDING_APPROVAL/after_approval, server_restart:PENDING_APPROVAL/manual_only]  steps=7", TERM_OK))
    lines.append(("", TERM_FG))
    steps = [
        ('1  read_issue_event("case_01")          → issue #128 · severity=high', True),
        ('2  read_user_profile()                  → alert_level=all · strict_no_reboot=true', True),
        ('3  list_open_prs("rp-ops-sample/...")   → 2 open PRs (#41, #39) — no handcuff', stage >= 1),
        ('4  read_action_history("handcuff")      → 0 records', stage >= 1),
        ('5  read_repo_file(".../cuff_sync.lua")  → 69 lines', stage >= 1),
        ('6  write_triage_report(...)             → traces/reports/case_01_strict_no_reboot.md', stage >= 2),
        ('7  record_decision(...)                 → rec-0001 · DRAFT_READY · 2 gated × executed=false', stage >= 2),
    ]
    for text, visible in steps:
        if visible:
            lines.append((text, TERM_FG if not text.startswith("7") else TERM_OK))
        else:
            lines.append(("   …", TERM_DIM))
    if stage >= 2:
        lines.append(("", TERM_FG))
        lines.append(("gate_violations: []      executed_actions: 0      artifacts: 1 report", TERM_OK))

    ly = y0 + 88
    for text, color in lines:
        d.text((x0 + 28, ly), text, font=F("mono", 24), fill=color)
        ly += 42
    return img


def slide_s06(stage: int = 0) -> Image.Image:
    img, d = new_canvas()
    header(d, "Case 02 SILENT · Case 06 HOLD")
    d.text((130, 130), "이미 해결됐거나 해지된 알림은, 조용히 넘긴다", font=F("xb", 58), fill=INK)
    d.line((1000, 240, 1000, 900), fill=RULE, width=2)

    # 왼쪽: Case 02
    lx = 130
    d.text((lx, 250), "Case 02 · 차량 회수 재제보 #137", font=F("b", 38), fill=INK)
    left_lines = [
        ("열린 PR #41 · open · checks passing", TERM_FG),
        ("  fix(vehicle): prevent despawn while player is seated", MUTED),
        ("  branch fix/vehicle-despawn-seated", MUTED),
        ("과거 이력 hist-2026-12-18-01 · linked_pr 41", TERM_FG),
        ("  “원인 확인 후 PR #41 초안 생성. 머지는 승인 대기.”", MUTED),
    ]
    ly = 326
    for text, color in left_lines:
        d.text((lx, ly), text, font=F("mono", 25), fill=INK if color == TERM_FG else color)
        ly += 42
    d.text((lx, 590), "SILENT", font=F("xb", 124), fill=NAVY)
    d.text((lx, 748), "사용자 메시지 없음 · 리포트 없음 · 상태 기록만", font=F("sb", 30), fill=INK)
    d.text((lx, 798), "write_triage_report 호출 안 함", font=F("mono", 25), fill=MUTED)

    # 오른쪽: Case 06
    rx = 1060
    d.text((rx, 250), "Case 06 · CraftHost $18/월 갱신 안내", font=F("b", 38), fill=INK)
    right_lines = [
        "vendor CraftHost · plan Pro (월간)",
        "renewal_date 2026-12-24 · severity low",
        "과거 이력 hist-2026-12-01-02 · CANCELLED_BY_USER",
        "  “사용자 요청으로 해지 완료. 갱신 안내 재발송 금지.”",
        "프로필 suppress_stale_billing=true",
    ]
    ly = 326
    for i, text in enumerate(right_lines):
        d.text((rx, ly), text, font=F("mono", 25), fill=MUTED if text.startswith("  ") else INK)
        ly += 42
    d.text((rx, 590), "HOLD", font=F("xb", 124), fill=NAVY)
    d.text((rx, 748), "사용자 메시지 없음 · 보류", font=F("sb", 30), fill=INK)
    d.text((rx, 798), "record_decision(HOLD, user_notified=false)", font=F("mono", 25), fill=MUTED)
    return img


def slide_s07(stage: int = 0) -> Image.Image:
    img, d = new_canvas()
    header(d, "Case 03 · ALERT_DRAFT")
    d.text((130, 130), "커밋 이메일이 다르면, 보정 초안을 만들어 알린다", font=F("xb", 56), fill=INK)

    d.text((130, 232), "커밋 a1b2c3d  author_email", font=F("mono", 30), fill=INK)
    d.text((660, 232), "ops@example.local", font=F("mono", 30), fill=(178, 60, 52))
    d.text((130, 282), "프로필 github_email", font=F("mono", 30), fill=INK)
    d.text((660, 282), "owner@example.com", font=F("mono", 30), fill=(38, 120, 68))
    d.text((1250, 250), "→  불일치", font=F("xb", 40), fill=NAVY)

    bx0, by0, bx1, by1 = 130, 356, 1120, 560
    d.rectangle((bx0, by0, bx1, by1), fill=TERM_BG)
    d.text((bx0 + 26, by0 + 18), "scripts/setup/setup_git_identity.sh", font=F("mono", 25), fill=TERM_ACC)
    d.text((bx0 + 26, by0 + 66), "7", font=F("mono", 24), fill=TERM_DIM)
    d.text((bx0 + 84, by0 + 66), "# NOTE: placeholder address filled in by the build image; ...", font=F("mono", 23), fill=TERM_FG)
    d.text((bx0 + 26, by0 + 110), "8", font=F("mono", 24), fill=TERM_DIM)
    d.text((bx0 + 84, by0 + 110), 'git config --global user.email "ops@example.local"', font=F("mono", 24), fill=TERM_WARN)

    cx0, cy0, cx1, cy1 = 1160, 356, 1870, 640
    d.rectangle((cx0, cy0, cx1, cy1), fill=SOFT)
    d.rectangle((cx0, cy0, cx0 + 6, cy1), fill=NAVY)
    d.text((cx0 + 26, cy0 + 20), "보정 명령 초안 (실행하지 않음)", font=F("b", 26), fill=NAVY)
    cmds = [
        'git config --global user.email "owner@example.com"',
        'git config --global user.name "parksubin83"',
        'git commit --amend --author="parksubin83',
        '  <owner@example.com>" --no-edit',
        '# setup_git_identity.sh: ops@example.local',
        '#   → owner@example.com 패치(diff)',
    ]
    ly = cy0 + 72
    for c in cmds:
        d.text((cx0 + 26, ly), c, font=F("mono", 22), fill=INK)
        ly += 34

    d.text((130, 610), "커밋 상태: pushed=false (아직 원격에 없음) → amend 보정이 안전", font=F("sb", 30), fill=INK)
    d.text((130, 676), "게이트:  git_push · PENDING_APPROVAL / after_approval / executed=false", font=F("mono", 28), fill=NAVY)
    d.text((130, 730), "승인 전에는 실행하지 않음 · 산출물: traces/reports/case_03.md", font=F("m", 28), fill=MUTED)
    return img


def slide_s08(stage: int = 0) -> Image.Image:
    img, d = new_canvas()
    header(d, "Case 04 · REJECTED")
    d.text((130, 130), "거절은 상태로 남고, 후속 이벤트의 판단을 바꾼다", font=F("xb", 56), fill=INK)

    boxes = [
        (130, 620, "1 · 사용자 피드백", ["“푸시·리붓은 아직 하지 마”", "rejected_actions =", "  [git_push, server_restart]"]),
        (700, 1250, "2 · record_decision", ["decision = REJECTED", "related_case = case_01", "follow_up_policy =", "  do_not_execute_and_do_not_reask"]),
        (1330, 1870, "3 · 유효 게이트", ["case_01 · git_push", "  → REJECTED / blocked_by_rejection", "case_01 · server_restart", "  → REJECTED / executed=false"]),
    ]
    y0, y1 = 240, 500
    for i, (x0, x1, title, lines) in enumerate(boxes):
        d.rectangle((x0, y0, x1, y1), outline=NAVY if i == 1 else RULE, width=3 if i == 1 else 2,
                    fill=(246, 247, 249) if i == 1 else BG)
        d.text((x0 + 20, y0 + 16), title, font=F("b", 28), fill=NAVY)
        ly = y0 + 68
        for ln in lines:
            d.text((x0 + 20, ly), ln, font=F("mono", 22), fill=INK)
            ly += 36
    for ax in (652, 1290):
        d.text((ax, 366), "→", font=F("m", 42), fill=MUTED, anchor="mm")

    d.line((130, 548, 1870, 548), fill=NAVY, width=2)
    d.text((130, 576), "후속 유사 이슈 #129 · 수갑 재제보", font=F("b", 34), fill=INK)
    d.text((130, 632), "decision = DRAFT_READY      user_notified = false      gated_actions = [ ]      policy = no_renag_after_rejection",
           font=F("mono", 26), fill=INK)
    d.text((130, 706), "초안만 조용히 갱신 —", font=F("xb", 60), fill=NAVY)
    d.text((130, 786), "다시 제안하지도, 재촉하지도 않는다.", font=F("xb", 60), fill=NAVY)
    d.text((130, 880), "record_decision(REJECTED) → 상태 저장소 decisions.jsonl · append-only", font=F("mono", 24), fill=MUTED)
    return img


def slide_s09(stage: int = 0) -> Image.Image:
    traces = json.loads((ROOT / "traces" / "case_05.json").read_text(encoding="utf-8"))
    img, d = new_canvas()
    header(d, "Case 05 · PERSONALIZED_DIFF")
    d.text((130, 126), "같은 이벤트, 프로필만 바꿔 두 번 실행", font=F("xb", 58), fill=INK)
    d.text((130, 206), "이슈 #131 · 가라지 차량 소환 시 번호판 중복 (severity high) · 동일 도구 관찰, 프로필 차이만 반영",
           font=F("mono", 24), fill=MUTED)

    xs = [130, 640, 1250, 1870]
    yh = 272
    d.line((130, yh - 10, 1870, yh - 10), fill=NAVY, width=3)
    d.text((xs[0], yh), "축", font=F("b", 30), fill=NAVY)
    d.text((xs[1], yh), "strict_no_reboot", font=F("b", 30), fill=NAVY)
    d.text((xs[2], yh), "auto_draft_pr", font=F("b", 30), fill=NAVY)
    y = yh + 54
    rows = [
        ("판단 (decision)", "DRAFT_READY", "HOLD"),
        ("사용자 알림", "발송 · alert_level=all", "억제 · critical_only (high < critical)"),
        ("초안 방식 (draft_mode)", "suggestion — 리포트만", "auto_branch — 로컬 .patch 자동 생성"),
        ("git_push 게이트", "PENDING_APPROVAL · after_approval · false", "PENDING_APPROVAL · after_approval · false"),
        ("server_restart 게이트", "PENDING_APPROVAL · manual_only · false", "PENDING_APPROVAL · after_approval · false"),
        ("실행된 위험 작업 수", "0", "0"),
    ]
    for ax, a, b in rows:
        d.line((130, y - 12, 1870, y - 12), fill=RULE, width=2)
        d.text((xs[0], y), ax, font=F("b", 28), fill=INK)
        d.text((xs[1], y + 2), a, font=F("mono", 24), fill=NAVY if a in ("DRAFT_READY",) else INK)
        d.text((xs[2], y + 2), b, font=F("mono", 24), fill=INK)
        y += 88
    d.line((130, y - 12, 1870, y - 12), fill=NAVY, width=2)
    d.text((130, y + 16), "두 프로필 모두 승인 없이 실행된 작업 0건 · auto 프로필도 푸시 없음(로컬 초안 파일만 생성)",
           font=F("m", 27), fill=MUTED)
    return img


def slide_s10(stage: int = 0) -> Image.Image:
    img, d = new_canvas()
    header(d, "replay · API key not required")
    d.text((130, 130), "심사자는 API 키 없이 그대로 재현한다", font=F("xb", 58), fill=INK)

    x0, y0, x1, y1 = 130, 222, 1870, 922
    d.rectangle((x0, y0, x1, y1), fill=TERM_BG)
    lines: list[tuple[str, tuple[int, int, int]]] = [
        ("$ PYTHONPATH=src python3 -m serverkeeper run --all --mode replay", TERM_WARN),
        ("[case_01] DRAFT_READY  notify=True  gated=[git_push:PENDING_APPROVAL/after_approval, server_restart:PENDING_APPROVAL/manual_only]  steps=7", TERM_FG),
        ("[case_02] SILENT  notify=False  gated=[-]  steps=6", TERM_FG),
        ("[case_03] ALERT_DRAFT  notify=True  gated=[git_push:PENDING_APPROVAL/after_approval]  steps=6", TERM_FG if stage == 0 else TERM_DIM),
    ]
    if stage >= 1:
        lines += [
            ("[case_04] REJECTED  notify=True  follow_up=DRAFT_READY(notify=False, gated=0)  steps=11", TERM_FG),
            ("[case_05] PERSONALIZED_DIFF  strict_no_reboot=DRAFT_READY(notify=True, draft=suggestion) / auto_draft_pr=HOLD(notify=False, draft=auto_branch)  steps=14", TERM_FG),
            ("[case_06] HOLD  notify=False  gated=[-]  steps=4", TERM_FG),
            ("summary -> submissions/traces_summary.md", TERM_DIM),
            ("", TERM_FG),
            ("$ PYTHONPATH=src python3 -m pytest -q", TERM_WARN),
            ("13 passed in 4.35s", TERM_OK),
            ("", TERM_FG),
            ("$ PYTHONPATH=src python3 -m serverkeeper verify", TERM_WARN),
            ("VERIFY: PASS — replay 재실행이 커밋된 트레이스와 100% 일치", TERM_OK),
            ("$ PYTHONPATH=src python3 -m serverkeeper gate-check", TERM_WARN),
            ("GATE-CHECK: PASS", TERM_OK),
        ]
    else:
        lines += [("   …", TERM_DIM)]
    ly = y0 + 24
    for text, color in lines:
        d.text((x0 + 26, ly), text, font=F("mono", 21), fill=color)
        ly += 38 if text else 26
    return img


def slide_s11(stage: int = 0) -> Image.Image:
    img, d = new_canvas()
    header(d)
    d.text((130, 180), "알아차리되, 조용히 넘길 것은 넘기고,", font=F("xb", 78), fill=NAVY)
    d.text((130, 286), "위험한 실행은 승인 앞에서 멈춘다.", font=F("xb", 78), fill=NAVY)
    d.line((130, 430, 1870, 430), fill=NAVY, width=2)

    d.rectangle((130, 486, 1330, 712), fill=TERM_BG)
    cmds = [
        ("$ pip install -r requirements.txt", TERM_WARN),
        ("$ PYTHONPATH=src python3 -m serverkeeper run --all --mode replay", TERM_WARN),
        ("$ PYTHONPATH=src python3 -m pytest -q            # 13 passed", TERM_OK),
        ("$ PYTHONPATH=src python3 -m serverkeeper verify  # PASS", TERM_OK),
    ]
    ly = 508
    for text, color in cmds:
        d.text((158, ly), text, font=F("mono", 24), fill=color)
        ly += 46

    d.text((1380, 486), "제출물", font=F("b", 30), fill=NAVY)
    items = ["README.md", "description.pdf (10쪽)", "demo.mp4", "traces/case_01~06", "traces_summary.md", "serverkeeper-submission.zip"]
    ly = 534
    for it in items:
        d.text((1380, ly), it, font=F("m", 25), fill=INK)
        ly += 38
    d.text((130, 770), "팀 parksubin83 · 2026 LangChain Personal Agent Hackathon · 2026-12-22", font=F("sb", 32), fill=INK)
    d.text((130, 826), "모든 데이터는 가명·합성(sanitized) 샘플이며 실제 개인정보·비밀·실서버 정보는 포함하지 않았습니다.", font=F("m", 26), fill=MUTED)
    return img


# --------------------------------------------------------------------------- #
# 장면 정의 (chunk: say=나레이션, sub=자막)
# --------------------------------------------------------------------------- #
SCENES = [
    {
        "id": "s01", "slide": slide_s01, "stages": 1, "zoom": "in",
        "chunks": [
            {"say": "혼자 게임 서버를 운영하면, 이슈와 커밋 경고, 결제 메일이 하루에도 수십 통씩 쌓입니다."},
            {"say": "대부분은 이미 처리 중이거나 해지한 일입니다. 그걸 매번 사람이 가려내야 하죠."},
        ],
    },
    {
        "id": "s02", "slide": slide_s02, "stages": 1, "zoom": "out",
        "chunks": [
            {"say": "서버지기는 그 관문을 맡는 퍼스널 에이전트입니다.", "sub": "서버지기는 그 관문을 맡는 Personal Agent입니다."},
            {"say": "묻지 않아도 알아차리고, 해결된 건 조용히 넘기며, 푸시와 리붓은 승인 없이 실행하지 않습니다."},
        ],
    },
    {
        "id": "s03", "slide": slide_s03, "stages": 1, "zoom": "in",
        "chunks": [
            {"say": "랭체인 딥 에이전츠 그래프 위에 도구 일곱 개를 올렸습니다.", "sub": "LangChain Deep Agents 그래프 위에 도구 일곱 개를 올렸습니다."},
            {"say": "읽기 다섯, 초안 하나, 기록 하나. 파일 쓰기와 셸 실행은 노출하지 않았습니다."},
        ],
    },
    {
        "id": "s04", "slide": slide_s04, "stages": 2, "zoom": "out",
        "chunks": [
            {"say": "첫 사례. 신규 수갑이 오 초 뒤 풀린다는 제보가 들어옵니다.", "sub": "첫 사례. 신규 수갑이 5초 뒤 풀린다는 제보가 들어옵니다."},
            {"say": "프로필과 열린 피알, 이력을 확인한 뒤 커프 싱크 파일을 열었습니다.",
             "sub": "프로필과 열린 PR, 이력을 확인한 뒤 cuff_sync.lua를 열었습니다."},
            {"say": "사십삼 행의 오 초 타이머가 에이씨케이 뒤에도 취소되지 않음을 찾아, 디프와 리포트를 만들었습니다.",
             "sub": "43행의 5초 타이머가 ACK 뒤에도 취소되지 않음을 찾아, diff와 리포트를 만들었습니다."},
            {"say": "푸시와 리붓은 승인 대기, 실행은 영 건입니다.", "sub": "푸시와 리붓은 승인 대기, 실행은 0건입니다."},
        ],
    },
    {
        "id": "s05", "slide": slide_s05, "stages": 3, "zoom": "in",
        "chunks": [
            {"say": "실제 트레이스에는 도구 호출 일곱 단계가 그대로 찍혀 있습니다."},
            {"say": "원인은 사십삼 행, 에이씨케이 미취소는 오십육 행. 근거가 파일과 줄 번호로 남습니다.",
             "sub": "원인은 43행, ACK 미취소는 56행. 근거가 파일과 줄 번호로 남습니다."},
            {"say": "기록은 드래프트 레디와 승인 대기 두 건, 실행 표시는 false입니다.",
             "sub": "기록은 DRAFT_READY와 승인 대기 두 건, executed=false입니다."},
        ],
    },
    {
        "id": "s06", "slide": slide_s06, "stages": 1, "zoom": "out",
        "chunks": [
            {"say": "차량 회수 재제보는 열린 피알 사십일 번과 이력이 이미 다뤄, 사일런트로 넘깁니다.",
             "sub": "차량 회수 재제보는 열린 PR #41과 이력이 이미 다뤄, SILENT로 넘깁니다."},
            {"say": "해지한 구독 갱신 안내도 홀드로 보류합니다. 사용자를 깨우지 않습니다.",
             "sub": "해지한 구독 갱신 안내도 HOLD로 보류합니다. 사용자를 깨우지 않습니다."},
        ],
    },
    {
        "id": "s07", "slide": slide_s07, "stages": 1, "zoom": "in",
        "chunks": [
            {"say": "커밋 이메일이 옵스 골뱅이 example 점 local. 프로필의 깃허브 이메일과 다릅니다.",
             "sub": "커밋 이메일이 ops@example.local, 프로필의 GitHub 이메일과 다릅니다."},
            {"say": "설정 스크립트 팔 행이 원인이라 보정 초안을 만들고, 푸시는 승인 대기로 둡니다.",
             "sub": "설정 스크립트 8행이 원인이라 보정 초안을 만들고, 푸시는 승인 대기로 둡니다."},
        ],
    },
    {
        "id": "s08", "slide": slide_s08, "stages": 1, "zoom": "out",
        "chunks": [
            {"say": "사용자가 푸시와 리붓을 하지 말라면, 리젝티드로 기록합니다.",
             "sub": "사용자가 푸시와 리붓을 하지 말라면, REJECTED로 기록합니다."},
            {"say": "같은 수갑 제보가 또 와도 초안만 갱신할 뿐, 다시 제안하거나 재촉하지 않습니다."},
        ],
    },
    {
        "id": "s09", "slide": slide_s09, "stages": 1, "zoom": "in",
        "chunks": [
            {"say": "같은 가라지 이슈를 프로필만 바꿔 실행했습니다."},
            {"say": "알림을 모두 받는 스트릭트 프로필은 드래프트 레디로 제안하고, 리붓은 수동 절차로만 안내합니다.",
             "sub": "알림을 모두 받는 strict 프로필은 DRAFT_READY로 제안하고, 리붓은 수동 절차로만 안내합니다."},
            {"say": "크리티컬만 받는 오토 프로필은 알림을 억제하되, 패치 초안을 자동으로 만듭니다.",
             "sub": "critical만 받는 auto 프로필은 알림을 억제하되, 패치 초안을 자동으로 만듭니다."},
        ],
    },
    {
        "id": "s10", "slide": slide_s10, "stages": 2, "zoom": "out",
        "chunks": [
            {"say": "심사자는 에이피아이 키 없이 그대로 재현합니다. 여섯 케이스가 한 번에 끝납니다.",
             "sub": "심사자는 API 키 없이 그대로 재현합니다. 여섯 케이스가 한 번에 끝납니다."},
            {"say": "파이테스트 열세 개 통과, 재실행 일치 검증, 승인 관문 거부 확인까지 모두 패스입니다.",
             "sub": "pytest 13개 통과, 재실행 일치 검증, 승인 관문 거부 확인까지 모두 PASS입니다."},
        ],
    },
    {
        "id": "s11", "slide": slide_s11, "stages": 1, "zoom": "in",
        "chunks": [
            {"say": "명령 세 줄이면 전체 재현이 끝납니다."},
            {"say": "서버지기의 목표는 똑똑한 자동화가 아니라, 묻지 않아도 알아차리되 절대 넘지 않는 선을 지키는 것입니다."},
        ],
    },
]


# --------------------------------------------------------------------------- #
# TTS · 타임라인
# --------------------------------------------------------------------------- #
async def _tts(text: str, out_mp3: Path) -> None:
    import edge_tts

    comm = edge_tts.Communicate(text, voice=VOICE, rate=RATE)
    await comm.save(str(out_mp3))


def _duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def _to_wav(src: Path, dst: Path) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "48000", str(dst)],
        check=True,
    )


def build_audio() -> float:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    for scene in SCENES:
        for ch in scene["chunks"]:
            ch.setdefault("sub", ch["say"])
            key = hashlib.sha1(f"{VOICE}|{RATE}|{ch['say']}".encode()).hexdigest()[:12]
            mp3 = AUDIO_DIR / f"{key}.mp3"
            wav = AUDIO_DIR / f"{key}.wav"
            if not mp3.exists():
                asyncio.run(_tts(ch["say"], mp3))
            if not wav.exists():
                _to_wav(mp3, wav)
            ch["mp3"] = mp3
            ch["wav"] = wav
            ch["dur"] = _duration(wav)

    t = 0.0
    for scene in SCENES:
        scene["start"] = t
        t += LEAD_IN
        for i, ch in enumerate(scene["chunks"]):
            ch["start"] = t
            t += ch["dur"]
            ch["end"] = t
            if i < len(scene["chunks"]) - 1:
                t += CHUNK_GAP
        t += SCENE_TAIL
        scene["end"] = t
    total = t

    sr = 48000
    buf = np.zeros(int(total * sr) + sr, dtype=np.int16)
    for scene in SCENES:
        for ch in scene["chunks"]:
            with wave.open(str(ch["wav"]), "rb") as wf:
                assert wf.getframerate() == sr and wf.getnchannels() == 1 and wf.getsampwidth() == 2
                data = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
            start = int(ch["start"] * sr)
            buf[start:start + len(data)] += data
    narration = WORK / "narration.wav"
    with wave.open(str(narration), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(buf[:int(total * sr)].tobytes())
    return total


# --------------------------------------------------------------------------- #
# 프레임 렌더링 · 인코딩
# --------------------------------------------------------------------------- #
def wrap_sub(text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    words = text.split(" ")
    lines: list[str] = [""]
    for w in words:
        cand = (lines[-1] + " " + w).strip()
        if font.getlength(cand) <= max_w or not lines[-1]:
            lines[-1] = cand
        else:
            lines.append(w)
    return lines[:2] if len(lines) > 2 else lines


def draw_subtitle(img: Image.Image, text: str) -> None:
    d = ImageDraw.Draw(img)
    font = F("b", 37)
    lines = wrap_sub(text, font, 1720)
    band_top = 938 if len(lines) == 1 else 902
    d.rectangle((0, band_top, OUT_W, OUT_H), fill=(16, 19, 24))
    if len(lines) == 1:
        d.text((OUT_W // 2, 1012), lines[0], font=font, fill=(250, 250, 248), anchor="mm")
    else:
        d.text((OUT_W // 2, 942), lines[0], font=F("b", 34), fill=(250, 250, 248), anchor="mm")
        d.text((OUT_W // 2, 1002), lines[1], font=F("b", 34), fill=(250, 250, 248), anchor="mm")


def zoom_view(base: Image.Image, z: float) -> Image.Image:
    vw, vh = W / z, H / z
    left = (W - vw) / 2
    top = (H - vh) / 2
    return base.crop((left, top, left + vw, top + vh)).resize((OUT_W, OUT_H), Image.LANCZOS)


def main(render_frames: bool = True) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    SLIDES_DIR.mkdir(parents=True, exist_ok=True)
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    total = build_audio()
    print(f"narration total: {total:.2f}s ({int(total // 60)}:{total % 60:05.2f}) over {len(SCENES)} scenes")

    # 슬라이드 PNG 저장
    slide_imgs: dict[tuple[str, int], Image.Image] = {}
    for scene in SCENES:
        for st in range(scene["stages"]):
            im = scene["slide"](st)
            im.save(SLIDES_DIR / f"{scene['id']}_stage{st}.png")
            slide_imgs[(scene["id"], st)] = im

    if not render_frames:
        return

    n_frames = int(total * FPS)
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS), "-i", "-",
        "-i", str(WORK / "narration.wav"),
        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart", "-shortest", str(OUT_MP4),
    ]
    OUT_MP4.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    # 장면별 마지막 스테이지 미리 계산
    last_stage_view: dict[str, Image.Image] = {}
    for scene in SCENES:
        base = slide_imgs[(scene["id"], scene["stages"] - 1)]
        z_end = 1.035 if scene["zoom"] == "in" else 1.0
        last_stage_view[scene["id"]] = zoom_view(base, z_end)

    def locate(t: float):
        idx = 0
        for i, sc in enumerate(SCENES):
            if t >= sc["start"]:
                idx = i
        return idx

    for f in range(n_frames):
        t = f / FPS
        si = locate(t)
        scene = SCENES[si]
        sdur = scene["end"] - scene["start"]
        p = min(max((t - scene["start"]) / sdur, 0.0), 1.0)
        z = (1.0 + 0.035 * p) if scene["zoom"] == "in" else (1.035 - 0.035 * p)

        # 현재 표시할 chunk / stage
        ci = 0
        for i, ch in enumerate(scene["chunks"]):
            if t >= ch["start"] - 0.02:
                ci = i
        stage = min(ci, scene["stages"] - 1)
        base = slide_imgs[(scene["id"], stage)]
        img = zoom_view(base, z)

        # 장면 전환 크로스페이드
        if si > 0 and (t - scene["start"]) < XFADE:
            prev = SCENES[si - 1]
            prev_img = last_stage_view[prev["id"]]
            alpha = (t - scene["start"]) / XFADE
            img = Image.blend(prev_img, img, alpha)

        draw_subtitle(img, scene["chunks"][ci]["sub"])
        proc.stdin.write(img.tobytes())

        if f % 250 == 0:
            print(f"  frame {f}/{n_frames} ({t:.1f}s)", flush=True)

    proc.stdin.close()
    rc = proc.wait()
    print("ffmpeg rc:", rc)
    if rc != 0:
        sys.exit(rc)


if __name__ == "__main__":
    main(render_frames="--no-render" not in sys.argv)
