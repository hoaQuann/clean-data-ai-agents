"""Role-based Google Gemini LLM & Embeddings factory using LangChain."""

from __future__ import annotations

import hashlib
import math
import re
from typing import List, Literal

from langchain_core.embeddings import Embeddings
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings

from src.config import settings

LLMRole = Literal["fast", "pro"]


def has_valid_api_key() -> bool:
    """Return True if a non-placeholder Google API key is configured."""
    key = (settings.google_api_key or "").strip()
    return bool(key) and key != "your_google_api_key_here"


class LocalHashEmbeddings(Embeddings):
    """Deterministic lightweight local embeddings fallback (no network required).

    Uses signed feature hashing over character + word n-grams so RAG remains
    functional offline or before the user configures GOOGLE_API_KEY.
    """

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def _embed_single(self, text: str) -> List[float]:
        vec = [0.0] * self.dim
        normalized = text.lower()
        tokens = re.findall(r"[\w\u00C0-\u024F\u1E00-\u1EFF]+", normalized)
        # Include unigrams + bigrams for better Vietnamese/English phrase matching
        features = list(tokens) + [
            f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1)
        ]
        if not features:
            return vec
        for feat in features:
            digest = hashlib.sha256(feat.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "big") % self.dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [self._embed_single(t) for t in texts]

    def embed_query(self, text: str) -> List[float]:
        return self._embed_single(text)


def get_llm(role: LLMRole = "fast", temperature: float | None = None) -> ChatGoogleGenerativeAI:
    """Return a LangChain ChatGoogleGenerativeAI instance tailored to the task role.

    Role routing strategy:
    - `fast` (`GEMINI_FAST_MODEL`): Agent tool routing, SQL/Python generation, RAG lookup, quick Q&A.
    - `pro`  (`GEMINI_PRO_MODEL`):  Complex Star Schema design, Data Dictionary business descriptions,
                                    semantic feature grouping, and executive EDA insight synthesis.
    """
    if not has_valid_api_key():
        raise ValueError(
            "GOOGLE_API_KEY chưa được cấu hình trong file .env. "
            "Vui lòng tạo file .env từ .env.example và điền GOOGLE_API_KEY của bạn."
        )

    model_name = (
        settings.gemini_pro_model if role == "pro" else settings.gemini_fast_model
    )
    temp = settings.llm_temperature if temperature is None else temperature

    return ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=settings.google_api_key,
        temperature=temp,
        max_retries=2,
    )


def get_fast_llm(temperature: float | None = None) -> ChatGoogleGenerativeAI:
    """Shortcut for the Fast Gemini model (tool routing, SQL, interactive chat)."""
    return get_llm(role="fast", temperature=temperature)


def get_pro_llm(temperature: float | None = None) -> ChatGoogleGenerativeAI:
    """Shortcut for the Pro Gemini model (deep analysis, modeling, insights)."""
    return get_llm(role="pro", temperature=temperature)


def get_embeddings(prefer_remote: bool = True) -> Embeddings:
    """Return Gemini embeddings if API key is configured, otherwise local fallback."""
    if prefer_remote and has_valid_api_key():
        try:
            return GoogleGenerativeAIEmbeddings(
                model=settings.gemini_embedding_model,
                google_api_key=settings.google_api_key,
            )
        except Exception:
            pass
    return LocalHashEmbeddings()


def list_available_gemini_models() -> List[dict[str, str]]:
    """Query Google GenAI API to list models accessible with the configured GOOGLE_API_KEY."""
    if not has_valid_api_key():
        raise ValueError("Chưa cấu hình GOOGLE_API_KEY trong .env.")

    from google import genai

    client = genai.Client(api_key=settings.google_api_key)
    models: List[dict[str, str]] = []
    for m in client.models.list():
        name = getattr(m, "name", "")
        display_name = getattr(m, "display_name", "") or name
        actions = getattr(m, "supported_actions", None) or []
        models.append(
            {
                "name": name,
                "display_name": display_name,
                "supported_actions": ", ".join(str(a) for a in actions),
            }
        )
    return models
