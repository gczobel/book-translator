"""An optional adapter that calls the `claude` CLI (`claude -p`), so the calls are billed to the
signed-in Claude plan and not to an API key (ADR 0003). Personal use only: Anthropic's terms bar
products from routing other people's requests through plan credentials.

The plan's 5-hour window is read, in this order, from: (1) the `rate_limit_event` of the CLI's
own stream-json output (documented fields first, then the `unifiedWindows` block seen in practice);
(2) the plan's usage endpoint, called with the login token of `~/.claude/.credentials.json` (the
way the claude-powernap plugin does; an unpublished endpoint, read-only, Linux and WSL only);
(3) the `status` command of the claude-powernap plugin. A window nobody can read never stops a run.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from book_translator.llm import LLMRequest, ModelRefusedError, RawAnswer, build_instructions

_TIMEOUT_SECONDS = 900
_LIMIT_WORDS = ("usage limit", "rate limit", "limit reached", "credit balance")
# With these set, the CLI would bill the API account and not the plan.
_API_CREDENTIALS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
DEFAULT_PAUSE_AT = 50.0  # percent of the 5-hour plan window at which the run pauses
_PROBE_MODEL = "haiku"


class BackendUnavailableError(Exception):
    """The `claude` CLI cannot answer now (not installed, signed out, or a plan limit was hit).

    The run stops and can be resumed later: finished calls are cached. `resume_at` is the epoch
    second when the plan window resets, when it is known: `run --wait` sleeps until then.
    """

    def __init__(self, message: str, resume_at: float | None = None) -> None:
        super().__init__(message)
        self.resume_at = resume_at


@dataclass(frozen=True)
class WindowUsage:
    percent: float  # of the 5-hour window
    resets: str  # local time the window resets, "" if unknown
    resets_epoch: float | None = None  # the same moment as epoch seconds, when known


def _epoch(value: object) -> float | None:
    if not isinstance(value, int | float):
        return None
    return value / 1000 if value > 1e11 else float(value)


def _local_time(epoch: object) -> str:
    if not isinstance(epoch, int | float):
        return ""
    seconds = epoch / 1000 if epoch > 1e11 else epoch  # sources differ on the unit
    return datetime.fromtimestamp(seconds).astimezone().strftime("%Y-%m-%d %H:%M %Z")


def _window_of(event: dict[str, object]) -> WindowUsage | None:
    """The 5-hour window of a `rate_limit_event`; None if the event has no usable reading.

    Documented: `rate_limit_info.utilization` (a 0-1 fraction) for `rateLimitType` five_hour.
    In practice the percentage sits in `unifiedWindows.five_hour`, which is tried next.
    """
    info = event.get("rate_limit_info")
    if not isinstance(info, dict):
        return None
    top = info.get("utilization")
    if info.get("rateLimitType") == "five_hour" and isinstance(top, int | float):
        return WindowUsage(
            float(top) * 100, _local_time(info.get("resetsAt")), _epoch(info.get("resetsAt"))
        )
    windows = info.get("unifiedWindows")
    five = windows.get("five_hour") if isinstance(windows, dict) else None
    if not isinstance(five, dict) or not isinstance(five.get("utilization"), int | float):
        return None
    return WindowUsage(
        float(five["utilization"]) * 100,
        _local_time(five.get("resetsAt")),
        _epoch(five.get("resetsAt")),
    )


# ---- the two fallbacks: each returns None when it cannot read the window

_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
_CREDENTIALS = Path("~/.claude/.credentials.json")
_POWERNAP_CLI = ".claude/plugins/cache/claude-powernap/powernap/*/src/claude_powernap/cli.py"
_WINDOW_LINE = re.compile(r"^5h window:\s*(\d+(?:\.\d+)?)%.*?resets\s+(.*?)\)?\s*$", re.M)


def parse_endpoint(data: object) -> WindowUsage | None:
    """The 5-hour window of the usage endpoint's answer (percent, not a fraction)."""
    if not isinstance(data, dict):
        return None
    for limit in data.get("limits") or []:
        if isinstance(limit, dict) and limit.get("kind") == "session":
            if isinstance(limit.get("percent"), int | float):
                return WindowUsage(float(limit["percent"]), str(limit.get("resets_at") or ""))
    five = data.get("five_hour")
    if isinstance(five, dict) and isinstance(five.get("utilization"), int | float):
        return WindowUsage(float(five["utilization"]), str(five.get("resets_at") or ""))
    return None


def endpoint_window() -> WindowUsage | None:
    """Ask the plan's usage endpoint, with the login token Claude Code keeps in its file."""
    try:
        oauth = json.loads(_CREDENTIALS.expanduser().read_text()).get("claudeAiOauth", {})
        token, expires = oauth.get("accessToken"), oauth.get("expiresAt", 0)
        if not token or expires <= time.time() * 1000 + 60_000:
            return None
        request = urllib.request.Request(  # noqa: S310 - a fixed https URL
            _USAGE_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "anthropic-beta": "oauth-2025-04-20",
                "User-Agent": "book-translator (reads the plan window only)",
            },
        )
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
            return parse_endpoint(json.loads(response.read().decode()))
    except (OSError, ValueError, AttributeError):
        return None


def parse_status(status_text: str) -> WindowUsage | None:
    """The 5-hour window line of `claude-powernap status`; None if absent or unknown."""
    match = _WINDOW_LINE.search(status_text)
    return WindowUsage(float(match.group(1)), match.group(2).strip()) if match else None


def powernap_window() -> WindowUsage | None:
    """Ask the claude-powernap plugin's `status` command."""
    found = sorted(Path.home().glob(_POWERNAP_CLI))
    if not found:
        return None
    try:
        done = subprocess.run(
            [sys.executable, str(found[-1]), "status"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return parse_status(done.stdout)


WindowReader = Callable[[], WindowUsage | None]
DEFAULT_FALLBACKS: tuple[WindowReader, ...] = (endpoint_window, powernap_window)


@dataclass(frozen=True)
class _Reply:
    answer: RawAnswer
    window: WindowUsage | None


class ClaudeCodeAdapter:
    """Sends each request through `claude -p` with no tools and none of the project's settings.

    The run pauses (BackendUnavailableError) once the plan's 5-hour window is at `pause_at`
    percent, to leave room for other work. The first call of a process sends one tiny probe to
    read the window, so a resume while it is still high stops at once. 0 turns the pause off.
    """

    def __init__(
        self,
        command: str = "claude",
        *,
        pause_at: float = DEFAULT_PAUSE_AT,
        fallbacks: Sequence[WindowReader] = DEFAULT_FALLBACKS,
    ) -> None:
        self._command = command
        self._pause_at = pause_at
        self._fallbacks = fallbacks
        self._window: WindowUsage | None = None
        self._warned = False

    def complete(self, request: LLMRequest, key: str, attempt: int) -> RawAnswer:
        if self._pause_at > 0:
            if self._window is None:
                self._window = self._probe() or self._read_elsewhere()
            self._check_window()
        reply = self._call(request.model.split(":", 1)[-1], build_instructions(request), request)
        self._window = reply.window or self._read_elsewhere() or self._window
        return reply.answer

    def _read_elsewhere(self) -> WindowUsage | None:
        if self._pause_at <= 0:
            return None
        for read in self._fallbacks:
            window = read()
            if window is not None:
                return window
        return None

    def _probe(self) -> WindowUsage | None:
        probe = LLMRequest("probe", "v1", _PROBE_MODEL, "Reply ok.", "", "ok")
        return self._call(_PROBE_MODEL, "Reply with the word ok.", probe).window

    def _check_window(self) -> None:
        window = self._window
        if window is None:
            if not self._warned:
                self._warned = True
                print(
                    "warning: no way of reading the plan usage worked; the run will not pause"
                    " before the limit",
                    file=sys.stderr,
                )
            return
        if window.percent >= self._pause_at:
            resets = f" (resets {window.resets})" if window.resets else ""
            self._window = None  # a resume (or a wait) reads the window again
            raise BackendUnavailableError(
                f"your 5-hour plan window is at {window.percent:.0f}%, at or above the"
                f" {self._pause_at:g}% pause line{resets}; raise the line with `run --pause-at`",
                resume_at=window.resets_epoch,
            )

    def _call(self, model: str, instructions: str, request: LLMRequest) -> _Reply:
        env = {k: v for k, v in os.environ.items() if k not in _API_CREDENTIALS}
        with tempfile.TemporaryDirectory(prefix="book-translator-claude-") as scratch:
            system_file = Path(scratch) / "system.txt"
            system_file.write_text(instructions, encoding="utf-8")
            command = [
                self._command,
                "-p",
                "--model",
                model,
                "--output-format",
                "stream-json",
                "--verbose",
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


def _events(stdout: str) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def _read(done: subprocess.CompletedProcess[str]) -> _Reply:
    events = _events(done.stdout)
    results = [e for e in events if e.get("type") == "result"]
    window = None
    for event in events:
        if event.get("type") == "rate_limit_event":
            window = _window_of(event) or window
    if not results:
        detail = (done.stderr or done.stdout).strip()[:500]
        raise BackendUnavailableError(f"`claude -p` gave no answer: {detail}")
    reply = results[-1]
    text = str(reply.get("result", ""))
    usage = reply.get("usage")
    usage = usage if isinstance(usage, dict) else {}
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
    return _Reply(RawAnswer(text, input_tokens, output_tokens), window)
