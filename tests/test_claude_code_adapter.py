"""Seam: the `claude -p` adapter, driven by a stub `claude` executable (never the real CLI)."""

import json
import stat
from dataclasses import replace
from pathlib import Path

import pytest

from book_translator.claude_code_adapter import (
    BackendUnavailableError,
    ClaudeCodeAdapter,
    WindowUsage,
    parse_endpoint,
    parse_status,
)
from book_translator.llm import LLMRequest, ModelRefusedError


def make_request(**overrides: object) -> LLMRequest:
    fields: dict[str, object] = {
        "stage": "draft",
        "prompt_version": "v1",
        "model": "anthropic:claude-sonnet-5-5",
        "prompt": "Say hello.",
        "bible_slice": "bible",
        "source_text": "Hola.",
    }
    fields.update(overrides)
    return LLMRequest(**fields)  # type: ignore[arg-type]


def stub(
    tmp_path: Path, reply: dict[str, object], code: int = 0, percent: float | None = 6.0
) -> Path:
    """A fake `claude` that records how it was called and prints a stream-json answer."""
    events: list[dict[str, object]] = []
    if percent is not None:
        events.append(
            {
                "type": "rate_limit_event",
                "rate_limit_info": {
                    "status": "allowed",
                    "unifiedWindows": {
                        "five_hour": {"utilization": percent / 100, "resetsAt": 1796163000}
                    },
                },
            }
        )
    events.append({"type": "result", **reply})
    script = tmp_path / "claude"
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "system = ''\n"
        "args = sys.argv[1:]\n"
        "if '--system-prompt-file' in args:\n"
        "    system = open(args[args.index('--system-prompt-file') + 1]).read()\n"
        "record = {'args': args, 'stdin': sys.stdin.read(), 'system': system,\n"
        "          'cwd': os.getcwd(), 'has_key': 'ANTHROPIC_API_KEY' in os.environ}\n"
        f"open({str(tmp_path / 'calls.jsonl')!r}, 'a').write(json.dumps(record) + '\\n')\n"
        f"for event in {events!r}:\n"
        "    print(json.dumps(event))\n"
        f"sys.exit({code})\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


GOOD = {
    "is_error": False,
    "result": '{"text": "hello"}',
    "stop_reason": "end_turn",
    "usage": {
        "input_tokens": 2,
        "cache_creation_input_tokens": 600,
        "cache_read_input_tokens": 40,
        "output_tokens": 9,
    },
}


def calls(tmp_path: Path) -> list[dict[str, object]]:
    lines = (tmp_path / "calls.jsonl").read_text().splitlines()
    return [json.loads(line) for line in lines]


def seen(tmp_path: Path) -> dict[str, object]:
    return calls(tmp_path)[-1]  # the real call: a probe, if any, comes first


def test_it_returns_the_text_and_every_input_token_counted(tmp_path: Path) -> None:
    adapter = ClaudeCodeAdapter(command=str(stub(tmp_path, GOOD)))

    answer = adapter.complete(make_request(), "key", 0)

    assert answer.text == '{"text": "hello"}'
    assert answer.input_tokens == 642  # fresh + cache written + cache read
    assert answer.output_tokens == 9


def test_the_source_goes_in_on_stdin_and_the_instructions_in_a_file(tmp_path: Path) -> None:
    adapter = ClaudeCodeAdapter(command=str(stub(tmp_path, GOOD)))

    adapter.complete(make_request(output_schema="SCHEMA"), "key", 0)

    call = seen(tmp_path)
    assert call["stdin"] == "Hola."
    assert "Say hello." in str(call["system"])
    assert "bible" in str(call["system"])
    assert "SCHEMA" in str(call["system"])


def test_the_model_id_is_passed_without_its_provider(tmp_path: Path) -> None:
    adapter = ClaudeCodeAdapter(command=str(stub(tmp_path, GOOD)))

    adapter.complete(make_request(), "key", 0)

    args = seen(tmp_path)["args"]
    assert isinstance(args, list)
    assert args[args.index("--model") + 1] == "claude-sonnet-5-5"


def test_the_cli_runs_without_tools_sessions_or_the_projects_settings(tmp_path: Path) -> None:
    adapter = ClaudeCodeAdapter(command=str(stub(tmp_path, GOOD)))

    adapter.complete(make_request(), "key", 0)

    call = seen(tmp_path)
    args = call["args"]
    assert isinstance(args, list)
    assert "-p" in args
    assert args[args.index("--tools") + 1] == ""
    assert "--no-session-persistence" in args
    assert args[args.index("--setting-sources") + 1] == ""
    assert call["cwd"] != str(Path.cwd())  # not inside the repo or the workspace


def test_the_api_key_is_removed_so_the_subscription_is_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-0000000000")
    adapter = ClaudeCodeAdapter(command=str(stub(tmp_path, GOOD)))

    adapter.complete(make_request(), "key", 0)

    assert seen(tmp_path)["has_key"] is False


def test_a_refusal_is_reported_as_one(tmp_path: Path) -> None:
    reply = {**GOOD, "stop_reason": "refusal", "result": "I can't help with that."}
    adapter = ClaudeCodeAdapter(command=str(stub(tmp_path, reply)))

    with pytest.raises(ModelRefusedError):
        adapter.complete(make_request(), "key", 0)


def test_a_usage_limit_stops_the_run_with_a_plain_message(tmp_path: Path) -> None:
    reply = {**GOOD, "is_error": True, "result": "Claude usage limit reached. Resets at 5pm."}
    adapter = ClaudeCodeAdapter(command=str(stub(tmp_path, reply, code=1)))

    with pytest.raises(BackendUnavailableError, match="usage limit"):
        adapter.complete(replace(make_request()), "key", 0)


def test_a_missing_cli_is_explained(tmp_path: Path) -> None:
    adapter = ClaudeCodeAdapter(command=str(tmp_path / "no-such-claude"))

    with pytest.raises(BackendUnavailableError, match="claude"):
        adapter.complete(make_request(), "key", 0)


def test_the_first_call_probes_the_window_then_reuses_what_each_call_reports(
    tmp_path: Path,
) -> None:
    adapter = ClaudeCodeAdapter(command=str(stub(tmp_path, GOOD)), fallbacks=())

    adapter.complete(make_request(), "key", 0)
    adapter.complete(make_request(), "key", 1)

    assert [c["stdin"] for c in calls(tmp_path)] == ["ok", "Hola.", "Hola."]


def test_the_run_pauses_at_the_line_without_sending_the_source(tmp_path: Path) -> None:
    adapter = ClaudeCodeAdapter(command=str(stub(tmp_path, GOOD, percent=50.0)), pause_at=50)

    with pytest.raises(BackendUnavailableError, match="50%.*pause line.*2026"):
        adapter.complete(make_request(), "key", 0)

    assert [c["stdin"] for c in calls(tmp_path)] == ["ok"]  # only the probe


def test_a_later_call_that_reports_a_high_window_stops_the_next_one(tmp_path: Path) -> None:
    script = stub(tmp_path, GOOD, percent=49.0)
    adapter = ClaudeCodeAdapter(command=str(script), pause_at=50)
    adapter.complete(make_request(), "key", 0)
    stub(tmp_path, GOOD, percent=55.0)  # the next calls report more use

    adapter.complete(make_request(), "key", 1)  # passes, and learns 55%
    with pytest.raises(BackendUnavailableError, match="55%"):
        adapter.complete(make_request(), "key", 2)


def test_a_missing_reading_never_stops_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    adapter = ClaudeCodeAdapter(command=str(stub(tmp_path, GOOD, percent=None)), fallbacks=())

    adapter.complete(make_request(), "key", 0)
    adapter.complete(make_request(), "key", 1)

    assert capsys.readouterr().err.count("no way of reading the plan usage") == 1


def test_a_line_of_zero_turns_the_pause_off_and_skips_the_probe(tmp_path: Path) -> None:
    adapter = ClaudeCodeAdapter(command=str(stub(tmp_path, GOOD, percent=99.0)), pause_at=0)

    assert adapter.complete(make_request(), "key", 0).text
    assert [c["stdin"] for c in calls(tmp_path)] == ["Hola."]


def test_without_a_stream_reading_the_first_fallback_that_answers_is_used(tmp_path: Path) -> None:
    asked: list[str] = []

    def endpoint() -> WindowUsage | None:
        asked.append("endpoint")
        return None

    def powernap() -> WindowUsage | None:
        asked.append("powernap")
        return WindowUsage(70.0, "5pm")

    adapter = ClaudeCodeAdapter(
        command=str(stub(tmp_path, GOOD, percent=None)), fallbacks=(endpoint, powernap)
    )

    with pytest.raises(BackendUnavailableError, match="70%"):
        adapter.complete(make_request(), "key", 0)

    assert asked == ["endpoint", "powernap"]


def test_the_stream_reading_comes_before_any_fallback(tmp_path: Path) -> None:
    def never() -> WindowUsage | None:
        raise AssertionError("a fallback was asked though the stream had a reading")

    adapter = ClaudeCodeAdapter(command=str(stub(tmp_path, GOOD)), fallbacks=(never,))

    assert adapter.complete(make_request(), "key", 0).text


def test_the_documented_field_is_read_before_the_unified_block(tmp_path: Path) -> None:
    from book_translator.claude_code_adapter import _window_of

    event: dict[str, object] = {
        "rate_limit_info": {
            "rateLimitType": "five_hour",
            "utilization": 0.8,
            "resetsAt": 1796163000,
            "unifiedWindows": {"five_hour": {"utilization": 0.1}},
        }
    }

    window = _window_of(event)

    assert window is not None
    assert round(window.percent) == 80


def test_the_endpoint_answer_is_read_in_both_shapes() -> None:
    limits = {"limits": [{"kind": "session", "percent": 42, "resets_at": "2026-12-02T00:00Z"}]}
    assert parse_endpoint(limits) == WindowUsage(42.0, "2026-12-02T00:00Z")
    old = {"five_hour": {"utilization": 7, "resets_at": "x"}}
    assert parse_endpoint(old) == WindowUsage(7.0, "x")
    assert parse_endpoint({"nothing": 1}) is None


def test_the_powernap_status_line_is_read() -> None:
    text = "enabled: True\n5h window: 6%  (source: endpoint, resets 2026-12-02 12:10AM IST)\n"
    assert parse_status(text) == WindowUsage(6.0, "2026-12-02 12:10AM IST")
    assert parse_status("5h window: unknown%  (source: unavailable, resets unknown)") is None


def test_a_pause_carries_the_reset_time_and_the_next_call_reads_the_window_again(
    tmp_path: Path,
) -> None:
    script = stub(tmp_path, GOOD, percent=55.0)
    adapter = ClaudeCodeAdapter(command=str(script), pause_at=50)
    with pytest.raises(BackendUnavailableError) as paused:
        adapter.complete(make_request(), "key", 0)
    assert paused.value.resume_at is not None

    stub(tmp_path, GOOD, percent=3.0)  # the window has reset
    adapter.complete(make_request(), "key", 1)

    assert [c["stdin"] for c in calls(tmp_path)][-1] == "Hola."
