"""Deep Agents 그래프 조립.

``deepagents.create_deep_agent`` 로 그래프를 만들고, 파일시스템 도구는 읽기 전용
4종(ls, read_file, glob, grep)만 남긴다. write/edit/delete/execute 는 노출하지 않는다.
에이전트가 세상에 남기는 쓰기는 오직 우리 도구(리포트 파일 작성·결정 기록)뿐이다.
"""
from __future__ import annotations

import os
from importlib.metadata import PackageNotFoundError, version as _pkg_version
from typing import Any

import deepagents
import langchain_core
import langgraph
from deepagents import FilesystemMiddleware, create_deep_agent

from .prompts import SYSTEM_PROMPT
from .replay_model import ReplayPlannerChatModel


def _ver(pkg: str) -> str:
    try:
        return _pkg_version(pkg)
    except PackageNotFoundError:
        return "unknown"

# deepagents 0.7.54 기본 파일시스템 도구 중 읽기 전용만 남긴다.
READ_ONLY_FS_TOOLS = ["ls", "read_file", "glob", "grep"]

DEFAULT_LIVE_MODEL = "anthropic:claude-sonnet-4-5"


def build_agent(tools: list[Any], mode: str = "replay", model_name: str = ""):
    """(agent, model_label) 을 돌려준다."""
    middleware = [FilesystemMiddleware(tools=READ_ONLY_FS_TOOLS)]
    if mode == "replay":
        model: Any = ReplayPlannerChatModel()
        label = model.planner_id
    elif mode == "live":
        model = (
            model_name
            or os.environ.get("SERVERKEEPER_MODEL")
            or DEFAULT_LIVE_MODEL
        )
        label = str(model)
    else:
        raise ValueError(f"unknown mode: {mode!r} (expected 'replay' or 'live')")

    agent = create_deep_agent(
        model=model,
        tools=tools,
        system_prompt=SYSTEM_PROMPT,
        middleware=middleware,
        name="serverkeeper",
    )
    return agent, label


def engine_info(agent: Any, mode: str, model_label: str) -> dict[str, Any]:
    """트레이스에 남길 실행 엔진 메타데이터."""
    nodes: list[str] = []
    try:
        nodes = list(agent.get_graph().nodes.keys())
    except Exception:  # pragma: no cover - 방어적
        pass
    return {
        "framework": "deepagents",
        "entrypoint": "deepagents.create_deep_agent",
        "deepagents_version": _ver("deepagents"),
        "langchain_core_version": _ver("langchain-core"),
        "langgraph_version": _ver("langgraph"),
        "mode": mode,
        "model": model_label,
        "read_only_fs_tools": READ_ONLY_FS_TOOLS,
        "graph_nodes": nodes,
        "langsmith_tracing": bool(
            os.environ.get("LANGSMITH_TRACING") or os.environ.get("LANGCHAIN_TRACING_V2")
        ),
    }


def live_env_check() -> tuple[bool, str]:
    """live 모드에 필요한 API 키가 있는지 확인한다."""
    if os.environ.get("SERVERKEEPER_MODEL", "").startswith("openai"):
        ok = bool(os.environ.get("OPENAI_API_KEY"))
        return ok, "OPENAI_API_KEY"
    if os.environ.get("SERVERKEEPER_MODEL", "").startswith("google"):
        ok = bool(os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY"))
        return ok, "GOOGLE_API_KEY"
    ok = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("OPENAI_API_KEY"))
    return ok, "ANTHROPIC_API_KEY (또는 OPENAI_API_KEY + SERVERKEEPER_MODEL=openai:...)"
