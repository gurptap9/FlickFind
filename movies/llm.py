"""
Tiny LLM client for FlickFind (free-tier friendly).

Works with ANY OpenAI-compatible chat API. Defaults to Groq's free tier.
Change provider by editing environment variables only (no code changes):

    LLM_API_KEY   your key           (GROQ_API_KEY also works)
    LLM_BASE_URL  https://api.groq.com/openai/v1
    LLM_MODEL     comma-separated list; tried in order if one fails

If no key is set, or the free quota is used up, every function returns
None and the app falls back to its normal (non-LLM) ranking. The site
never breaks because the LLM is unavailable.
"""

import hashlib
import json
import logging
import re

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

_session = requests.Session()


def llm_enabled():
    return bool(getattr(settings, "LLM_API_KEY", ""))


def _models():
    return [m.strip() for m in settings.LLM_MODEL.split(",") if m.strip()]


def _extract_json(text):
    """Parse JSON even if the model wraps it in ```json fences or chatter."""
    if not text:
        return None

    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            return None

    return None


def chat_json(system, user, max_tokens=900, temperature=0.3, cache_seconds=3600):
    """
    Ask the LLM for a JSON object. Returns a dict, or None on any problem.
    Identical prompts are cached to save your free quota.
    """
    if not llm_enabled():
        return None

    cache_key = "llm:" + hashlib.md5(
        json.dumps([system, user, _models()]).encode()
    ).hexdigest()

    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    url = settings.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.LLM_API_KEY}",
        "Content-Type": "application/json",
    }

    for model in _models():
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }

        try:
            response = _session.post(url, headers=headers, json=payload, timeout=25)

            # Some models reject response_format; retry once without it.
            if response.status_code == 400 and "response_format" in response.text:
                payload.pop("response_format")
                response = _session.post(url, headers=headers, json=payload, timeout=25)

            if response.status_code != 200:
                logger.warning(
                    "LLM %s returned %s: %s",
                    model, response.status_code, response.text[:200],
                )
                continue  # try the next model (rate limit / model removed...)

            content = response.json()["choices"][0]["message"]["content"]
            data = _extract_json(content)

            if isinstance(data, dict):
                cache.set(cache_key, data, cache_seconds)
                return data

        except (requests.RequestException, KeyError, IndexError, ValueError) as error:
            logger.warning("LLM call failed (%s): %s", model, error)

    return None
