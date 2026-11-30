"""OpenAI-compatible provider client, including Gemini."""

import os
from functools import lru_cache
from typing import Optional

from openai import OpenAI, OpenAIError, APIStatusError, APIConnectionError, APITimeoutError
import logging
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

# Groq: free, no card required, fastest to set up. Override in .env.
DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "llama-3.3-70b-versatile"


class LLMError(RuntimeError):
    """Raised when the provider call fails or no key is configured."""


def api_key():
    if urlparse(base_url()).hostname == "router.huggingface.co":
        return os.getenv("HF_TOKEN", "")
    return os.getenv("LLM_API_KEY", "")


def providers():
    """Configured providers in the requested priority order; missing keys are skipped."""
    candidates = [
        ("Gemini", os.getenv("GEMINI_API_KEY"), "https://generativelanguage.googleapis.com/v1beta/openai/", os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")),
        ("Groq", os.getenv("GROQ_API_KEY") or os.getenv("LLM_API_KEY"), "https://api.groq.com/openai/v1", os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")),
        ("Hugging Face", os.getenv("HF_TOKEN"), "https://router.huggingface.co/v1", os.getenv("HF_MODEL", "Qwen/Qwen3-4B-Instruct-2507:nscale")),
    ]
    return [item for item in candidates if item[1]]


def chain_enabled():
    return os.getenv("LLM_PROVIDER_CHAIN", "false").lower() == "true"


@lru_cache(maxsize=6)
def provider_client(name, key, url):
    # Let fallback handle errors rather than retrying each exhausted provider.
    return OpenAI(api_key=key, base_url=url, timeout=60.0, max_retries=0)


def call_llm(prompt, system=None, temperature=0.8, max_tokens=512):
    if not chain_enabled():
        return _call_single(prompt, system, temperature, max_tokens)
    configured = providers()
    if not configured:
        raise LLMError("Configure GEMINI_API_KEY, GROQ_API_KEY or HF_TOKEN in the backend .env.")
    failures = []
    for provider in configured:
        name, key, url, model = provider
        try:
            text = _call_single(prompt, system, temperature, max_tokens, provider=provider)
            logger.info("LLM generation completed: provider=%s model=%s", name, model)
            return text
        except LLMError as exc:
            failures.append(f"{name}: {exc}")
            logger.warning("LLM fallback: provider=%s failed; trying next configured provider", name)
    raise LLMError("All configured AI providers failed. " + " | ".join(failures))


def is_configured() -> bool:
    return bool(providers()) if chain_enabled() else bool(api_key())


def call_generation(prompt, system=None, temperature=0.8, max_tokens=512):
    """Use the served brand adapter when configured; ranker calls stay separate."""
    url = os.getenv("GENERATION_BASE_URL", "").strip()
    model = os.getenv("GENERATION_MODEL", "").strip()
    if bool(url) != bool(model):
        raise LLMError("Set both GENERATION_BASE_URL and GENERATION_MODEL for the tuned generator.")
    if not url:
        return call_llm(prompt, system=system, temperature=temperature, max_tokens=max_tokens)
    provider = ("Brand generator", os.getenv("GENERATION_API_KEY") or "local", url, model)
    return _call_single(prompt, system, temperature, max_tokens, provider=provider)


def model_name() -> str:
    if chain_enabled():
        configured = providers()
        return configured[0][3] if configured else None
    return os.getenv("LLM_MODEL", DEFAULT_MODEL)


def base_url() -> str:
    return os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL)


@lru_cache(maxsize=1)
def _client() -> OpenAI:
    return OpenAI(api_key=api_key(), base_url=base_url(), timeout=90.0, max_retries=2)


def _call_single(
    prompt: str,
    system: Optional[str] = None,
    temperature: float = 0.8,
    max_tokens: int = 512,
    provider=None,
) -> str:
    """Send one prompt, get the text back. Raises LLMError on any failure."""
    if provider is None and not is_configured():
        raise LLMError("Set HF_TOKEN for Hugging Face, or LLM_API_KEY for other hosted providers, in the backend .env.")

    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    active_model = provider[3] if provider else model_name()
    active_url = provider[2] if provider else base_url()
    options = {}
    if urlparse(active_url).hostname == "generativelanguage.googleapis.com":
        # Gemini spends the shared output budget on thinking as well as copy.
        options["reasoning_effort"] = "low"
        max_tokens = max(max_tokens, 8192)
    groq_reasoning = (urlparse(active_url).hostname == "api.groq.com"
                      and active_model in ("openai/gpt-oss-20b", "openai/gpt-oss-120b"))
    if groq_reasoning:
        # GPT-OSS shares the completion budget between reasoning and final text.
        options["reasoning_effort"] = "low"
        max_tokens = max(max_tokens, 8192)

    try:
        client = provider_client(*provider[:3]) if provider else _client()
        for attempt in range(2):
            response = client.chat.completions.create(
                model=active_model, messages=messages,
                temperature=temperature, max_tokens=max_tokens, **options,
            )
            if (groq_reasoning and attempt == 0 and max_tokens < 16384
                    and response.choices and response.choices[0].finish_reason == "length"):
                max_tokens = min(max_tokens * 2, 16384)
                logger.warning("LLM truncated completion: model=%s; retrying once with budget=%s", active_model, max_tokens)
                continue
            break
    except APIStatusError as exc:
        # Do not log provider response bodies: they may contain submitted data.
        logger.warning("LLM provider failure: model=%s status=%s request_id=%s",
                       active_model, exc.status_code, exc.request_id)
        error_body = exc.body if isinstance(exc.body, dict) else {}
        if isinstance(error_body.get("error"), dict):
            error_body = error_body["error"]
        if error_body.get("code") == "model_not_supported":
            setting = "HF_MODEL" if chain_enabled() else "LLM_MODEL"
            message = f"This model is not served by your enabled Hugging Face providers. Choose a hosted model in {setting} or enable its provider in Hugging Face Inference Providers settings."
        elif exc.status_code in (500, 502, 503, 504):
            message = "The AI provider is temporarily unavailable or experiencing high demand. Please retry in a moment."
        elif exc.status_code == 429:
            message = "The AI provider rate limit or quota was reached. Wait before retrying, or check your API quota."
        elif exc.status_code in (401, 403):
            message = "The AI provider rejected the API credentials. Check the backend API key and permissions."
        elif exc.status_code == 402:
            message = "Hosted inference credits are exhausted. Check your provider billing or credit balance."
        elif exc.status_code == 404:
            message = "The configured AI model was not found. Check LLM_MODEL in the backend configuration."
        else:
            message = "The AI provider rejected the generation request. Check the model and provider configuration."
        raise LLMError(message) from exc
    except APITimeoutError as exc:
        logger.warning("LLM provider timeout: model=%s", model_name())
        raise LLMError("The AI provider timed out. Please retry in a moment.") from exc
    except APIConnectionError as exc:
        logger.warning("LLM provider connection failure: model=%s", model_name())
        raise LLMError("Cannot connect to the AI provider. Check the backend internet connection and retry.") from exc
    except OpenAIError as exc:
        logger.warning("LLM client failure: type=%s model=%s", type(exc).__name__, model_name())
        raise LLMError("The AI client could not complete the request. Check the provider configuration.") from exc

    return response_text(response)


def response_text(response):
    if not response.choices:
        raise LLMError("The provider returned no content")
    choice = response.choices[0]
    if choice.finish_reason == "length":
        raise LLMError("The provider truncated the draft; increase the output budget")
    text = (choice.message.content or "").strip()
    if not text:
        raise LLMError("The provider returned an empty draft")
    return text
