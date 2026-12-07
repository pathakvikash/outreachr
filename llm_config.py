import os
from typing import Tuple


def _require_model(*names: str) -> str:
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    raise RuntimeError(f"No model configured. Set {' or '.join(names)} to a current model id.")


def resolve_model() -> Tuple[str, str]:
    """Return (litellm model id, api key) from env. No default model id: set one."""
    provider = os.getenv("LLM_PROVIDER", "").lower()
    openai_key = os.getenv("OPENAI_API_KEY")
    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")

    if provider == "gemini" and not gemini_key:
        raise RuntimeError("LLM_PROVIDER=gemini requires GEMINI_API_KEY or GOOGLE_API_KEY.")
    if provider == "openai" and not openai_key:
        raise RuntimeError("LLM_PROVIDER=openai requires OPENAI_API_KEY.")

    use_gemini = provider == "gemini" or (provider != "openai" and gemini_key)
    if use_gemini:
        model = _require_model("GEMINI_MODEL", "LLM_MODEL")
        return (model if model.startswith("gemini/") else f"gemini/{model}"), gemini_key
    if openai_key:
        return _require_model("OPENAI_MODEL", "LLM_MODEL"), openai_key

    raise RuntimeError(
        "No valid LLM configuration found. Set OPENAI_API_KEY, GEMINI_API_KEY, or GOOGLE_API_KEY."
    )
