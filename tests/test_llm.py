import subprocess
import tempfile

import pytest

from apply import llm as llm_mod
from apply.llm import CLIBackend, LiteLLMBackend, LLMError, get_llm

ARGV = ["claude", "-p", "hi", "--tools", "", "--strict-mcp-config", "--setting-sources", ""]


def fake_run(stdout="ok", code=0, calls=None):
    def run(cmd, **kw):
        if calls is not None:
            calls.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, code, stdout, "boom")
    return run


def test_cli_argv_cwd_and_stdout(monkeypatch):
    calls = []
    monkeypatch.setattr(llm_mod.subprocess, "run", fake_run("reply", calls=calls))
    assert CLIBackend().complete_text("hi") == "reply"
    cmd, kw = calls[0]
    assert cmd == ARGV and kw["cwd"] == tempfile.gettempdir()


def test_warning_line_before_json_still_parses(monkeypatch):
    monkeypatch.setattr(llm_mod.subprocess, "run", fake_run('warning: something\n{"a": 1}\n'))
    assert CLIBackend().complete_json("hi") == {"a": 1}


def test_cli_failures_become_llm_errors(monkeypatch):
    monkeypatch.setattr(llm_mod.subprocess, "run", fake_run(code=1))
    with pytest.raises(LLMError, match="exited 1"):
        CLIBackend().complete_text("hi")

    def missing(cmd, **kw):
        raise FileNotFoundError("claude")

    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 600)

    for boom in (missing, slow):
        monkeypatch.setattr(llm_mod.subprocess, "run", boom)
        with pytest.raises(LLMError):
            CLIBackend().complete_text("hi")


def test_litellm_without_model_names_gemini_model(monkeypatch):
    import sys
    import types

    for name in ("GEMINI_MODEL", "OPENAI_MODEL", "LLM_MODEL", "OPENAI_API_KEY", "GOOGLE_API_KEY", "LLM_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    def no_network(**kw):
        raise AssertionError("no network call expected")

    monkeypatch.setitem(sys.modules, "litellm", types.SimpleNamespace(completion=no_network))
    with pytest.raises(LLMError, match="GEMINI_MODEL"):
        LiteLLMBackend().complete_text("hi")


def test_unknown_backend_raises(monkeypatch):
    monkeypatch.setenv("APPLY_LLM", "nope")
    with pytest.raises(LLMError):
        get_llm()
