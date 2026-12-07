import os
from typing import Optional

from crewai import LLM

from llm_config import resolve_model


class LLMManager:
    """
    Manages LLM configuration for CrewAI agents.
    Supports OpenAI and Google Gemini; model ids come from GEMINI_MODEL / OPENAI_MODEL.
    """

    @staticmethod
    def get_llm() -> Optional[LLM]:
        """Return a configured LLM based on environment variables (see llm_config)."""
        model, api_key = resolve_model()
        if model.startswith("gemini/"):
            os.environ["GEMINI_API_KEY"] = api_key
        return LLM(model=model, api_key=api_key)
