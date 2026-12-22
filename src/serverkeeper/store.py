"""가명(sanitized) 예제 세계와 결정 상태 저장소.

- FixtureLibrary: examples/ 아래의 이벤트·프로필·열린 PR·과거 이력·저장소 스냅샷을 읽는다.
- StateStore: record_decision 이 남긴 결정을 append-only JSONL 로 저장하고,
  과거 이력과 합쳐 read_action_history 결과를 만든다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _tokens(text: str) -> list[str]:
    """소문자로 정규화한 검색 토큰(한글·영문·숫자)."""
    return [t for t in re.split(r"[^0-9A-Za-z가-힣_]+", text.lower()) if len(t) >= 2]


class FixtureLibrary:
    """examples/ 아래의 가명 데이터를 읽는 읽기 전용 라이브러리."""

    def __init__(self, project_root: Path | str):
        self.project_root = Path(project_root).resolve()
        self.examples_dir = self.project_root / "examples"
        self.events_dir = self.examples_dir / "events"
        self.repo_root = self.examples_dir / "repo_snapshot"
        self.default_repo_root = self.repo_root / "rp-ops-sample" / "game-server-demo"
        self._event_index: dict[str, dict[str, Any]] | None = None

    # ------------------------------------------------------------------ events
    def _build_event_index(self) -> dict[str, dict[str, Any]]:
        index: dict[str, dict[str, Any]] = {}
        if not self.events_dir.exists():
            return index
        for f in sorted(self.events_dir.glob("*.json")):
            doc = _read_json(f)
            case_id = doc.get("case_id", f.stem)
            rel_file = str(f.relative_to(self.project_root))
            primary = doc.get("event")
            if isinstance(primary, dict):
                entry = {
                    "case_id": case_id,
                    "event_id": primary.get("id", f.stem),
                    "is_follow_up": False,
                    "event_file": rel_file,
                    "event": primary,
                }
                index[f.stem] = entry
                if primary.get("id"):
                    index[primary["id"]] = entry
            follow = doc.get("follow_up_event")
            if isinstance(follow, dict) and follow.get("id"):
                index[follow["id"]] = {
                    "case_id": case_id,
                    "event_id": follow["id"],
                    "is_follow_up": True,
                    "event_file": rel_file,
                    "event": follow,
                }
        return index

    def get_event(self, event_id: str) -> dict[str, Any]:
        if self._event_index is None:
            self._event_index = self._build_event_index()
        entry = self._event_index.get(event_id)
        if entry is None:
            return {
                "ok": False,
                "error": f"event not found: {event_id!r}",
                "available": sorted({e["event_id"] for e in self._event_index.values()}),
            }
        return {
            "ok": True,
            "event_id": entry["event_id"],
            "case_id": entry["case_id"],
            "is_follow_up": entry["is_follow_up"],
            "event_file": entry["event_file"],
            "event": entry["event"],
        }

    # ---------------------------------------------------------------- profiles
    def load_profile(self, profile_path: str | Path) -> dict[str, Any]:
        p = Path(profile_path)
        if not p.is_absolute():
            p = self.project_root / p
        return _read_json(p)

    # ------------------------------------------------------------ repo snapshot
    def read_repo_file(self, path: str) -> dict[str, Any]:
        rel = Path(path)
        if rel.is_absolute() or ".." in rel.parts:
            return {"ok": False, "error": f"path outside repo snapshot: {path!r}"}
        candidates = [self.repo_root / rel, self.default_repo_root / rel]
        target = None
        for cand in candidates:
            if cand.is_file():
                resolved = cand.resolve()
                if self.repo_root in resolved.parents:
                    target = resolved
                    break
        if target is None:
            return {"ok": False, "error": f"file not found in sanitized snapshot: {path!r}"}
        content = target.read_text(encoding="utf-8")
        return {
            "ok": True,
            "path": path,
            "line_count": len(content.splitlines()),
            "content": content,
        }

    # --------------------------------------------------------------------- PRs
    def list_open_prs(self, repo: str) -> dict[str, Any]:
        f = self.examples_dir / "history" / "open_prs.json"
        if not f.exists():
            return {"ok": True, "repo": repo, "prs": []}
        doc = _read_json(f)
        prs = [p for p in doc.get("prs", []) if p.get("state") == "open"]
        if repo and doc.get("repo") and repo != doc["repo"]:
            return {"ok": True, "repo": repo, "prs": [], "note": "no fixture PRs for this repo"}
        return {"ok": True, "repo": doc.get("repo", repo), "prs": prs}

    # ----------------------------------------------------------------- history
    def seed_history(self) -> list[dict[str, Any]]:
        f = self.examples_dir / "history" / "action_history.json"
        if not f.exists():
            return []
        return _read_json(f)


class StateStore:
    """런타임 결정 기록(append-only JSONL) 저장소."""

    def __init__(self, state_dir: Path | str):
        self.state_dir = Path(state_dir)
        self.path = self.state_dir / "decisions.jsonl"

    def reset(self) -> None:
        if self.path.exists():
            self.path.unlink()

    def records(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        out: list[dict[str, Any]] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                out.append(json.loads(line))
        return out

    def next_record_id(self) -> str:
        return f"rec-{len(self.records()) + 1:04d}"

    def append(self, record: dict[str, Any]) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    # --------------------------------------------------------------- gates
    def effective_gates(self) -> list[dict[str, Any]]:
        """기록된 승인 대기 작업과 이후 거절 기록을 합쳐 유효 상태를 계산한다."""
        records = self.records()
        gates: dict[tuple[str, str, str], dict[str, Any]] = {}
        for rec in records:
            if rec.get("decision") == "REJECTED":
                continue
            for ga in rec.get("gated_actions") or []:
                key = (rec.get("case_id", ""), rec.get("variant", ""), ga.get("action", ""))
                gates[key] = {
                    "case_id": rec.get("case_id", ""),
                    "variant": rec.get("variant", ""),
                    "action": ga.get("action", ""),
                    "status": ga.get("status", "PENDING_APPROVAL"),
                    "mode": ga.get("mode", ""),
                    "executed": bool(ga.get("executed", False)),
                    "source_record": rec.get("record_id", ""),
                }
        for rec in records:
            if rec.get("decision") != "REJECTED":
                continue
            related = rec.get("related_case", "")
            for action in rec.get("rejected_actions") or []:
                for key, gate in gates.items():
                    if gate["case_id"] == related and key[2] == action:
                        gate["status"] = "REJECTED"
                        gate["mode"] = "blocked_by_rejection"
                        gate["rejected_by"] = rec.get("record_id", "")
        return list(gates.values())

    def history(self, query: str, seed: list[dict[str, Any]], limit: int = 10) -> dict[str, Any]:
        all_records = list(seed) + self.records()
        q_tokens = _tokens(query or "")
        if q_tokens:
            matched = [
                r
                for r in all_records
                if any(tok in json.dumps(r, ensure_ascii=False).lower() for tok in q_tokens)
            ]
        else:
            matched = list(all_records)

        gates = self.effective_gates()
        if q_tokens:
            matched_case_ids = {r.get("case_id") for r in matched if r.get("case_id")}
            gates = [g for g in gates if g["case_id"] in matched_case_ids]

        return {
            "ok": True,
            "query": query,
            "records": matched[-limit:],
            "effective_gates": gates,
        }
