"""Seam: the `claude -p` adapter, driven by a stub `claude` executable (never the real CLI)."""

import json
import stat
from dataclasses import replace
from pathlib import Path

import pytest

from book_translator.claude_code_adapter import BackendUnavailableError, ClaudeCodeAdapter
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


def stub(tmp_path: Path, reply: dict[str, object], code: int = 0) -> Path:
    """A fake `claude` that records how it was called and prints `reply` as JSON."""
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
        f"open({str(tmp_path / 'call.json')!r}, 'w').write(json.dumps(record))\n"
        f"print(json.dumps({reply!r}))\n"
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


def seen(tmp_path: Path) -> dict[str, object]:
    call: dict[str, object] = json.loads((tmp_path / "call.json").read_text())
    return call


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
