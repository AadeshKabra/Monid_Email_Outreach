"""LLM access through the local Claude Code CLI (`claude -p`), so no Anthropic API key is needed.

Uses the Claude Code login on this machine. Adapted from the user's existing helper; the
LangChain chat-model adapter is left out until the app needs agent-style tool calling.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from app.config import get_settings

T = TypeVar("T", bound=BaseModel)


class LLMUnavailableError(RuntimeError):
    """The LLM could not answer: not installed, timed out, usage limit, or an error reply.

    `limit_reached` is True when the provider says the usage limit was hit,
    so the API can tell the user to wait instead of retrying right away.
    """

    def __init__(self, message: str, limit_reached: bool = False):
        super().__init__(message)
        self.limit_reached = limit_reached


def _looks_like_limit(text: str) -> bool:
    text = (text or "").lower()
    return "limit" in text and ("usage" in text or "rate" in text or "reached" in text)


def _claude_code_command() -> str:
    command = shutil.which("claude.exe") or shutil.which("claude.cmd") or shutil.which("claude")
    if command is None:
        raise LLMUnavailableError("Claude Code is not installed or not on PATH (the 'claude' command).")
    return command


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    return text


def _claude_code(system: str, user: str, schema: type[T] | None = None) -> T | str:
    s = get_settings()
    prompt = user
    if schema is not None:
        json_schema = schema.model_json_schema()
        prompt = (f"{user}\n\nReply with only a JSON object matching this schema, and no other text:\n"
                  f"{json.dumps(json_schema)}")

    with tempfile.TemporaryDirectory() as work:
        system_file = Path(work) / "system.txt"
        system_file.write_text(system, encoding="utf-8")
        cmd = [
            _claude_code_command(), "-p",
            "--model", s.claude_code_model,
            "--output-format", "json",
            "--system-prompt-file", str(system_file),
            "--tools", "",
            "--strict-mcp-config",
            "--no-session-persistence",
        ]
        if s.claude_code_effort:
            cmd.extend(["--effort", s.claude_code_effort])
        # Drop ANTHROPIC_API_KEY so the CLI uses the Claude Code login, not API billing.
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        try:
            result = subprocess.run(
                cmd, input=prompt, cwd=work, capture_output=True, text=True,
                encoding="utf-8", timeout=s.claude_code_timeout, env=env,
            )
        except subprocess.TimeoutExpired:
            raise LLMUnavailableError(
                f"Claude Code took longer than {s.claude_code_timeout:g}s; raise CLAUDE_CODE_TIMEOUT."
            ) from None

    if result.returncode != 0 and not result.stdout.strip():
        err = result.stderr.strip()
        raise LLMUnavailableError(f"Claude Code failed: {err}", limit_reached=_looks_like_limit(err))

    try:
        reply = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise LLMUnavailableError("Claude Code returned output that is not JSON.") from None
    if reply.get("is_error"):
        detail = str(reply.get("result") or reply.get("subtype"))
        raise LLMUnavailableError(f"Claude Code failed: {detail}", limit_reached=_looks_like_limit(detail))

    text = _strip_fences(reply.get("result") or "")
    if schema is None:
        return text
    try:
        return schema.model_validate_json(text)
    except ValueError as err:
        raise LLMUnavailableError(f"Claude Code reply did not match {schema.__name__}: {err}") from None


async def claude_code_invoke(system: str, user: str, schema: type[T] | None = None) -> T | str:
    """Run one prompt through Claude Code off the event loop. Returns text, or a `schema` instance."""
    return await asyncio.to_thread(_claude_code, system, user, schema)
