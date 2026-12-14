import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(Path(__file__).with_name(".env"))

GEMINI_FALLBACK_MODELS = ("gemini-3.5-flash-lite", "gemini-3.8-flash")


def get_llm_client() -> tuple[OpenAI, str]:
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()

    if provider == "gemini":
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key or api_key == "pune_cheia_ta_gemini_aici":
            raise ValueError("Configurează GEMINI_API_KEY în fișierul .env.")

        base_url = os.getenv(
            "GEMINI_BASE_URL",
            "https://generativelanguage.googleapis.com/v1beta/openai/",
        ).strip()
        model = os.getenv("GEMINI_MODEL", "").strip() or GEMINI_FALLBACK_MODELS[0]
        return OpenAI(api_key=api_key, base_url=base_url), model

    if provider == "ollama":
        base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1").strip()
        model = os.getenv("OLLAMA_MODEL", "qwen2.5:7b").strip()
        if not model:
            raise ValueError("Configurează OLLAMA_MODEL în fișierul .env.")
        return OpenAI(api_key="ollama", base_url=base_url), model

    raise ValueError("LLM_PROVIDER trebuie să fie 'gemini' sau 'ollama'.")
