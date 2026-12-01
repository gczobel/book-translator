"""An optional adapter that calls the `claude` CLI (`claude -p`), so the calls are billed to the
signed-in Claude plan and not to an API key (ADR 0003). Personal use only: Anthropic's terms bar
products from routing other people's requests through plan credentials.
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from book_translator.llm import LLMRequest, ModelRefusedError, RawAnswer, build_instructions

_TIMEOUT_SECONDS = 900
_LIMIT_WORDS = ("usage limit", "rate limit", "limit reached", "credit balance")
# With these set, the CLI would bill the API account and not the plan.
_API_CREDENTIALS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


class BackendUnavailableError(Exception):
    """The `claude` CLI cannot answer now (not installed, signed out, or a plan limit was hit).

    The run stops and can be resumed later: finished calls are cached.
    """


class ClaudeCodeAdapter:
    """Sends each request through `claude -p` with no tools and none of the project's settings."""

    def __init__(self, command: str = "claude") -> None:
        self._command = command

    def complete(self, request: LLMRequest, key: str, attempt: int) -> RawAnswer:
        model = request.model.split(":", 1)[-1]
        env = {k: v for k, v in os.environ.items() if k not in _API_CREDENTIALS}
        with tempfile.TemporaryDirectory(prefix="book-translator-claude-") as scratch:
            system_file = Path(scratch) / "system.txt"
            system_file.write_text(build_instructions(request), encoding="utf-8")
            command = [
                self._command,
                "-p",
                "--model",
                model,
                "--output-format",
                "json",
                "--tools",
                "",
                "--no-session-persistence",
                "--disable-slash-commands",
                "--strict-mcp-config",
                "--setting-sources",
                "",
                "--system-prompt-file",
                str(system_file),
            ]
            try:
                done = subprocess.run(
                    command,
                    input=request.source_text,
                    capture_output=True,
                    text=True,
                    check=False,
                    cwd=scratch,
                    env=env,
                    timeout=_TIMEOUT_SECONDS,
                )
            except FileNotFoundError as exc:
                raise BackendUnavailableError(
                    f"the `{self._command}` command was not found: install Claude Code and sign in"
                ) from exc
            except subprocess.TimeoutExpired as exc:
                raise BackendUnavailableError(
                    f"`claude -p` did not answer within {_TIMEOUT_SECONDS} seconds"
                ) from exc
        return _read(done)


def _read(done: subprocess.CompletedProcess[str]) -> RawAnswer:
    try:
        reply = json.loads(done.stdout)
    except json.JSONDecodeError as exc:
        detail = (done.stderr or done.stdout).strip()[:500]
        raise BackendUnavailableError(f"`claude -p` gave no JSON answer: {detail}") from exc
    text = str(reply.get("result", ""))
    usage = reply.get("usage") or {}
    input_tokens = sum(
        int(usage.get(name, 0))
        for name in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    )
    output_tokens = int(usage.get("output_tokens", 0))
    if reply.get("stop_reason") == "refusal":
        raise ModelRefusedError(text, input_tokens=input_tokens, output_tokens=output_tokens)
    if reply.get("is_error") or done.returncode != 0:
        lowered = text.lower()
        why = "a plan usage limit" if any(w in lowered for w in _LIMIT_WORDS) else "an error"
        raise BackendUnavailableError(f"`claude -p` stopped on {why}: {text[:500]}")
    return RawAnswer(text, input_tokens, output_tokens)
