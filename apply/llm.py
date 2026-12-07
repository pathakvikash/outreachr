"""complete_json(prompt) -> dict, with three backends picked by env APPLY_LLM."""
import json
import os
import subprocess
import tempfile
from typing import Callable, List, Union


class LLMError(Exception):
    pass


def parse_json(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0]
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("no JSON object in reply")
        value = json.loads(cleaned[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("reply is not a JSON object")
    return value


class LLM:
    def complete_text(self, prompt: str) -> str:
        raise NotImplementedError

    def complete_json(self, prompt: str) -> dict:
        reply = self.complete_text(prompt)
        try:
            return parse_json(reply)
        except ValueError:
            reply = self.complete_text(prompt + "\n\nYour last reply was not valid JSON. Return one JSON object only.")
        try:
            return parse_json(reply)
        except ValueError as e:
            raise LLMError(f"invalid JSON twice: {e}")


class LiteLLMBackend(LLM):
    def complete_text(self, prompt: str) -> str:
        from llm_config import resolve_model

        try:
            model, api_key = resolve_model()
        except RuntimeError as e:  # e.g. "set GEMINI_MODEL / OPENAI_MODEL / LLM_MODEL"
            raise LLMError(str(e))
        import litellm  # after the config check: importing it is slow and fetches a price list

        try:
            resp = litellm.completion(model=model, api_key=api_key, messages=[{"role": "user", "content": prompt}])
        except Exception as e:
            raise LLMError(f"litellm call failed: {e}")
        return resp.choices[0].message.content or ""


class CLIBackend(LLM):
    def complete_text(self, prompt: str) -> str:
        cmd = ["claude", "-p", prompt, "--tools", "", "--strict-mcp-config", "--setting-sources", ""]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600, cwd=tempfile.gettempdir())
        except FileNotFoundError:
            raise LLMError("the claude CLI is not installed or not on PATH (APPLY_LLM=cli)")
        except subprocess.TimeoutExpired:
            raise LLMError("claude CLI timed out after 600 seconds")
        if proc.returncode != 0:
            raise LLMError(f"claude exited {proc.returncode}: {proc.stderr.strip()[:200]}")
        return proc.stdout


class FakeLLM(LLM):
    """Test backend: queued replies (str or dict) or a callable prompt -> reply."""

    def __init__(self, replies: Union[List, Callable[[str], Union[str, dict]]]):
        self.replies = replies
        self.prompts: List[str] = []

    def complete_text(self, prompt: str) -> str:
        self.prompts.append(prompt)
        reply = self.replies(prompt) if callable(self.replies) else self.replies.pop(0)
        return reply if isinstance(reply, str) else json.dumps(reply)


def get_llm() -> LLM:
    kind = os.getenv("APPLY_LLM", "litellm").lower()
    if kind == "litellm":
        return LiteLLMBackend()
    if kind == "cli":
        return CLIBackend()
    raise LLMError(f"APPLY_LLM={kind!r}: use litellm or cli")


def complete_json(prompt: str) -> dict:
    return get_llm().complete_json(prompt)
