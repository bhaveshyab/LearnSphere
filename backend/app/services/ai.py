"""Model provider abstraction.

Two providers are supported:
- Ollama (local, free) at OLLAMA_BASE_URL with OLLAMA_MODEL.
- Any OpenAI-compatible cloud endpoint at OPENAI_BASE_URL with OPENAI_API_KEY and OPENAI_MODEL
  (for example free tiers from Groq, OpenRouter or Google Gemini's compatible API).

When AI_PROVIDER=auto, the cloud provider is used when all three OPENAI_* values are set;
otherwise Ollama is used. When no model is reachable, callers must degrade to an honestly
labelled extractive mode or fail clearly. Nothing is simulated.
"""
import json
import re

import httpx

from ..config import settings

LANGUAGE_NAMES = {"en": "English", "ta": "Tamil", "hi": "Hindi", "de": "German"}


class AIUnavailable(RuntimeError):
    pass


class AIOutputError(RuntimeError):
    pass


def _provider_name() -> str:
    return "openai-compatible" if settings.use_cloud_ai else "ollama"


async def ai_status() -> dict:
    """Report the active LLM provider and whether it looks ready to answer."""
    info = {
        "provider": _provider_name(),
        "configured": False,
        "reachable": False,
        "model": "",
        "model_available": False,
        "models": [],
        "mode": settings.ai_generation_mode,
        "message": "",
    }
    if settings.use_cloud_ai:
        base = settings.openai_base_url.rstrip("/")
        info["configured"] = True
        info["model"] = settings.openai_model
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                r = await client.get(f"{base}/models", headers={"Authorization": f"Bearer {settings.openai_api_key}"})
            if r.status_code in (401, 403):
                info["message"] = "The cloud AI provider refused the API key. Check OPENAI_API_KEY."
                return info
            if r.status_code == 200:
                try:
                    info["models"] = [m.get("id", "") for m in (r.json().get("data") or [])][:30]
                except Exception:
                    info["models"] = []
            # A missing /models route (404) does not prove the chat route is down.
            info["reachable"] = True
            info["model_available"] = True
            info["message"] = f"Cloud AI provider is configured with {settings.openai_model}."
        except Exception as exc:
            info["message"] = f"The cloud AI provider is not reachable at {base}: {type(exc).__name__}"
        return info

    base = settings.ollama_base_url.rstrip("/")
    info["provider"] = "ollama"
    info["configured"] = bool(base and settings.ollama_model)
    info["model"] = settings.ollama_model
    if not info["configured"]:
        if settings.ai_provider.strip().lower() == "openai":
            info["message"] = "AI_PROVIDER=openai but OPENAI_BASE_URL, OPENAI_API_KEY or OPENAI_MODEL is missing."
        else:
            info["message"] = "Ollama is not configured. Set OLLAMA_BASE_URL and OLLAMA_MODEL."
        return info
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            r = await client.get(f"{base}/api/tags")
            r.raise_for_status()
            models = [m.get("name", "") for m in r.json().get("models", [])]
        info["reachable"] = True
        info["models"] = models
        info["model_available"] = settings.ollama_model in models or any(
            m.split(":")[0] == settings.ollama_model.split(":")[0] for m in models)
        if info["model_available"]:
            info["message"] = f"Ollama is ready with {settings.ollama_model}."
        else:
            info["message"] = (f"Ollama is running, but model '{settings.ollama_model}' is not installed. "
                               f"Run: ollama pull {settings.ollama_model}")
    except Exception as exc:
        info["message"] = f"Ollama is not reachable at {base}: {type(exc).__name__}"
    return info


async def _ollama_chat(messages: list[dict], *, json_mode: bool, temperature: float, timeout: float | None) -> str:
    base = settings.ollama_base_url.rstrip("/")
    payload = {
        "model": settings.ollama_model,
        "messages": messages,
        "stream": False,
        "options": {"temperature": temperature, "num_ctx": 8192},
    }
    if json_mode:
        payload["format"] = "json"
    try:
        async with httpx.AsyncClient(timeout=timeout or settings.ai_timeout_seconds) as client:
            r = await client.post(f"{base}/api/chat", json=payload)
            if r.status_code >= 400:
                raise AIUnavailable(f"Ollama returned HTTP {r.status_code}: {r.text[:300]}")
            data = r.json()
            content = (data.get("message") or {}).get("content", "")
            if not content:
                raise AIUnavailable("Ollama returned an empty response.")
            return content
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout) as exc:
        raise AIUnavailable(f"Ollama request failed: {type(exc).__name__}") from exc


async def _cloud_chat(messages: list[dict], *, json_mode: bool, temperature: float, timeout: float | None) -> str:
    base = settings.openai_base_url.rstrip("/")
    url = f"{base}/chat/completions"
    headers = {"Authorization": f"Bearer {settings.openai_api_key}", "Content-Type": "application/json"}
    payload: dict = {
        "model": settings.openai_model,
        "messages": messages,
        "temperature": temperature,
        "stream": False,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    try:
        async with httpx.AsyncClient(timeout=timeout or settings.ai_timeout_seconds) as client:
            r = await client.post(url, json=payload, headers=headers)
            if json_mode and r.status_code == 400 and "response_format" in r.text.lower():
                # Some compatible endpoints reject response_format. Retry once with an instruction instead.
                payload.pop("response_format", None)
                msgs = list(messages)
                msgs.append({"role": "user", "content": "Return only valid JSON that follows the requested shape. No prose."})
                payload["messages"] = msgs
                r = await client.post(url, json=payload, headers=headers)
            if r.status_code >= 400:
                raise AIUnavailable(f"Cloud AI returned HTTP {r.status_code}: {r.text[:300]}")
            data = r.json()
            choices = data.get("choices") or []
            content = ""
            if choices and isinstance(choices[0], dict):
                msg = choices[0].get("message") or {}
                content = msg.get("content") or ""
            if isinstance(content, list):  # some providers return content parts
                content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
            if not content:
                raise AIUnavailable("The cloud AI provider returned an empty response.")
            return content
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout) as exc:
        raise AIUnavailable(f"Cloud AI request failed: {type(exc).__name__}") from exc


async def ollama_chat(messages: list[dict], *, json_mode: bool = False, temperature: float = 0.25,
                      timeout: float | None = None) -> str:
    """Send a chat request to the active LLM provider (kept under this name for existing callers)."""
    if settings.use_cloud_ai:
        return await _cloud_chat(messages, json_mode=json_mode, temperature=temperature, timeout=timeout)
    return await _ollama_chat(messages, json_mode=json_mode, temperature=temperature, timeout=timeout)


# New, provider-neutral alias. Existing modules call ollama_chat; new code can call llm_chat.
llm_chat = ollama_chat


def parse_json_output(text: str):
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except Exception:
        pass
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    if not starts:
        raise AIOutputError("The model did not return JSON.")
    start = min(starts)
    opener = text[start]
    closer = "}" if opener == "{" else "]"
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == opener:
            depth += 1
        elif c == closer:
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except Exception as exc:
                    raise AIOutputError("The model returned malformed JSON.") from exc
    raise AIOutputError("The model returned incomplete JSON.")


async def require_json(messages: list[dict], *, temperature: float = 0.2, retries: int = 1):
    last: Exception | None = None
    for attempt in range(retries + 1):
        raw = await ollama_chat(messages, json_mode=True, temperature=temperature)
        try:
            return parse_json_output(raw)
        except AIOutputError as exc:
            last = exc
            messages = messages + [{"role": "user", "content": "Return only valid JSON that follows the requested shape. No prose."}]
    raise last or AIOutputError("No JSON output")
