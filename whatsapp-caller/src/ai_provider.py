import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional
import requests
from dotenv import load_dotenv

logger = logging.getLogger("ai_provider")
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR.parent / ".env")
load_dotenv()
CONFIG_FILE = BASE_DIR / "data" / "ai_provider_config.json"

PROVIDERS = {
    "mixroute": {
        "name": "MixRoute Gateway",
        "base_url": os.getenv("MIXROUTE_BASE_URL", "https://api.mixroute.ai/v1"),
        "default_model": os.getenv("MIXROUTE_MODEL", "gemini-3.5-flash-lite"),
        "available_models": [
            "gemini-3.5-flash-lite",
            "deepseek-v4-flash",
            "qwen3.6-flash",
            "gpt-5-mini",
            "gpt-5-nano",
            "MiniMax-M3",
        ],
        "env_key": "MIXROUTE_API_KEY",
        "docs_url": "https://mixroute.ai",
        "requires_key": True
    },
    "dahl": {
        "name": "Dahl Inference (Decentralized AI)",
        "base_url": "https://inference.dahl.global/v1",
        "default_model": "deepseek-ai/DeepSeek-V4-Flash-0731",
        "available_models": [
            "deepseek-ai/DeepSeek-V4-Flash-0731",
            "zai-org/GLM-5.3-Flash",
            "MiniMaxAI/MiniMax-M2.7"
        ],
        "env_key": "DAHL_API_KEY",
        "docs_url": "https://dahl.global",
        "requires_key": True
    },
    "apinex": {
        "name": "APInex (20M Free Tokens)",
        "base_url": "https://api.apinex.bond/v1",
        "default_model": "free/deepseek-v4.1-flash",
        "available_models": [
            "free/deepseek-v4.1-flash",
            "free/gemini-3.8-flash",
            "free/gpt-6-luna",
            "free/glm-5.3-flash",
            "free/qwen-3.8-max",
            "free/deepseek-v4-flash-0731"
        ],
        "env_key": "APINEX_API_KEY",
        "docs_url": "https://apinex.bond/overview",
        "requires_key": True
    },
    "moonmath": {
        "name": "MoonMath Zro (Private Inference)",
        "base_url": "https://zro.moonmath.ai/v1",
        "default_model": "deepseek-v4-flash-0731",
        "available_models": [
            "deepseek-v4-flash-0731",
            "deepseek-v4.1-flash",
            "zro/deepseek-v4-flash-0731"
        ],
        "env_key": "MOONMATH_API_KEY",
        "docs_url": "https://zro.moonmath.ai",
        "requires_key": True
    },
    "openrouter": {
        "name": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "deepseek/deepseek-chat",
        "available_models": [
            "deepseek/deepseek-chat",
            "deepseek/deepseek-r1:free",
            "meta-llama/llama-3.3-70b-instruct",
            "google/gemini-2.0-flash-exp:free",
            "anthropic/claude-3.5-sonnet"
        ],
        "env_key": "OPENROUTER_API_KEY",
        "docs_url": "https://openrouter.ai",
        "requires_key": True
    },
    "opencode": {
        "name": "OpenCode CLI Runner (Free Models)",
        "base_url": "opencode_cli",
        "default_model": "openrouter/deepseek/deepseek-chat",
        "available_models": [
            "openrouter/deepseek/deepseek-chat",
            "openrouter/google/gemma-4-26b-a4b-it:free",
            "openrouter/cohere/north-mini-code:free",
            "opencode/deepseek-v4.1-flash-free",
            "opencode/beam-free"
        ],
        "env_key": "OPENCODE_API_KEY",
        "docs_url": "https://opencode.ai",
        "requires_key": False
    },
    "kie": {
        "name": "Kie.ai",
        "base_url": "https://api.kie.ai/openai/v1",
        "default_model": "deepseek-v4-1-flash",
        "available_models": [
            "deepseek-v4-1-flash",
            "deepseek-chat"
        ],
        "env_key": "KIE_API_KEY",
        "docs_url": "https://kie.ai",
        "requires_key": True
    },
    "offline": {
        "name": "Offline Fallback (Zero Tokens)",
        "base_url": "",
        "default_model": "rule-based-dynamic",
        "available_models": ["rule-based-dynamic"],
        "env_key": "",
        "docs_url": "",
        "requires_key": False
    }
}


def load_ai_config() -> Dict[str, Any]:
    """Load AI provider settings from JSON config or environment defaults."""
    env_default = os.getenv("DEFAULT_AI_PROVIDER", "").strip().lower()
    if env_default in PROVIDERS and (
        not PROVIDERS[env_default].get("requires_key")
        or os.getenv(PROVIDERS[env_default].get("env_key", ""))
    ):
        default_provider = env_default
    elif os.getenv("MIXROUTE_API_KEY"):
        default_provider = "mixroute"
    elif os.getenv("DAHL_API_KEY"):
        default_provider = "dahl"
    elif os.getenv("MOONMATH_API_KEY"):
        default_provider = "moonmath"
    elif os.getenv("APINEX_API_KEY"):
        default_provider = "apinex"
    elif os.getenv("OPENROUTER_API_KEY"):
        default_provider = "openrouter"
    elif os.getenv("KIE_API_KEY"):
        default_provider = "kie"
    else:
        default_provider = "offline"

    config = {
        "provider": default_provider,
        "api_key": "",
        "model": PROVIDERS[default_provider]["default_model"]
    }

    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                config.update(saved)
        except Exception as e:
            logger.warning(f"Failed to read AI config file: {e}")

    # Fallback to env key if not stored in config
    active_prov = config.get("provider", "offline")
    if not config.get("api_key") and active_prov in PROVIDERS:
        env_var = PROVIDERS[active_prov].get("env_key")
        if env_var:
            config["api_key"] = os.getenv(env_var, "")

    return config


def save_ai_config(provider: str, api_key: Optional[str] = None, model: Optional[str] = None) -> Dict[str, Any]:
    """Save active provider and model to persistent JSON file."""
    if provider not in PROVIDERS:
        raise ValueError(f"Unknown provider '{provider}'. Must be one of: {list(PROVIDERS.keys())}")

    current = load_ai_config()
    current["provider"] = provider

    if api_key is not None:
        current["api_key"] = api_key.strip()

    if model:
        current["model"] = model.strip()
    elif not current.get("model") or current.get("model") not in PROVIDERS[provider]["available_models"]:
        current["model"] = PROVIDERS[provider]["default_model"]

    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(current, f, indent=2)

    return current


def call_active_llm(prompt: str, system_prompt: Optional[str] = None) -> str:
    """
    Execute completion through the currently selected provider.
    Includes automatic multi-model failover for Dahl inference.
    """
    config = load_ai_config()
    provider_name = config.get("provider", "offline")

    if provider_name == "offline":
        raise RuntimeError("AI provider set to 'offline'. Using template fallback.")

    meta = PROVIDERS.get(provider_name)
    if not meta:
        raise ValueError(f"Provider '{provider_name}' is not configured.")

    if provider_name == "opencode":
        import subprocess
        model = config.get("model") or meta["default_model"]
        full_prompt = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
        cmd = ["opencode", "run", full_prompt, "-m", model]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if res.returncode != 0:
                raise RuntimeError(f"OpenCode run failed: {res.stderr or res.stdout}")
            return res.stdout.strip()
        except Exception as e:
            raise RuntimeError(f"OpenCode CLI execution error: {e}")

    api_key = config.get("api_key")
    if not api_key:
        raise ValueError(f"API key for '{provider_name}' is missing. Please configure it in settings.")

    base_url = meta["base_url"].rstrip("/")
    url = f"{base_url}/chat/completions"
    model = config.get("model") or meta["default_model"]

    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "AutomationTools-Agent/1.0"
    }
    if provider_name == "openrouter":
        headers["HTTP-Referer"] = "https://github.com/12345Shahid/Automation-Tools"
        headers["X-Title"] = "Outreach Automation Agent"

    # Multi-model retry list for active provider
    voice_mode = os.getenv("VOICE_CALL_MODE", "").strip() == "1"
    models_to_try = [model]
    if provider_name == "mixroute":
        for fallback_m in ["gemini-3.5-flash-lite", "deepseek-v4-flash"]:
            if fallback_m not in models_to_try:
                models_to_try.append(fallback_m)
    elif provider_name == "dahl" and not (voice_mode and os.getenv("MOONMATH_API_KEY")):
        for fallback_m in ["deepseek-ai/DeepSeek-V4-Flash-0731", "zai-org/GLM-5.3-Flash", "MiniMaxAI/MiniMax-M2.7"]:
            if fallback_m not in models_to_try:
                models_to_try.append(fallback_m)

    # Allow environment override to skip slow/congested provider cleanly for real-time voice calls
    override_provider = os.getenv("FAST_VOICE_LLM_PROVIDER", "").strip().lower()
    if override_provider and override_provider in PROVIDERS and override_provider != provider_name:
        o_meta = PROVIDERS[override_provider]
        o_key = os.getenv(o_meta.get("env_key", ""), "")
        if o_key:
            provider_name = override_provider
            meta = o_meta
            api_key = o_key
            url = f"{meta['base_url'].rstrip('/')}/chat/completions"
            headers["Authorization"] = f"Bearer {api_key}"
            models_to_try = [meta["default_model"]]
            if override_provider == "moonmath":
                models_to_try.append("deepseek-v4.1-flash")

    req_timeout = 10 if provider_name == "mixroute" else (8 if provider_name == "moonmath" else ((3.5 if voice_mode else 5) if provider_name == "dahl" else 18))
    last_error = None
    for attempt_model in models_to_try:
        payload = {
            "model": attempt_model,
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 500
        }
        if provider_name in ("moonmath", "dahl") or "deepseek" in attempt_model.lower():
            payload["thinking"] = {"type": "disabled"}
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=req_timeout)
            if resp.status_code == 200:
                data = resp.json()
                choices = data.get("choices", [])
                if choices and "message" in choices[0]:
                    msg = choices[0]["message"]
                    content = (msg.get("content") or "").strip()
                    if content:
                        return content
                    reasoning = (msg.get("reasoning") or "").strip()
                    if reasoning.startswith("{") and "reply_text" in reasoning:
                        return reasoning
                last_error = f"Empty or unparsable content from {meta['name']}: {data}"
                continue
            elif resp.status_code == 429 or "concurrency" in resp.text:
                logger.warning(f"Model {attempt_model} at concurrency limit, trying alternative model...")
                continue
            else:
                last_error = f"{meta['name']} returned HTTP {resp.status_code}: {resp.text}"
        except Exception as e:
            last_error = str(e)
            continue

    # Fast failover to MoonMath if Dahl is timing out and MOONMATH_API_KEY is available
    if provider_name != "moonmath" and os.getenv("MOONMATH_API_KEY"):
        try:
            mm_key = os.getenv("MOONMATH_API_KEY")
            mm_url = f"{PROVIDERS['moonmath']['base_url'].rstrip('/')}/chat/completions"
            mm_payload = {
                "model": PROVIDERS["moonmath"]["default_model"],
                "messages": messages,
                "temperature": 0.7,
                "max_tokens": 500,
                "thinking": {"type": "disabled"}
            }
            logger.info("⚡ Primary LLM timed out; failing over to MoonMath fast inference...")
            mm_resp = requests.post(
                mm_url,
                headers={"Authorization": f"Bearer {mm_key}", "Content-Type": "application/json"},
                json=mm_payload,
                timeout=8
            )
            if mm_resp.status_code == 200:
                mm_data = mm_resp.json()
                mm_content = mm_data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
                if mm_content:
                    if voice_mode:
                        os.environ["FAST_VOICE_LLM_PROVIDER"] = "moonmath"
                    return mm_content
        except Exception as e:
            logger.debug(f"MoonMath failover error: {e}")

    # Automatic fallback to OpenCode free runner if APIs are busy
    try:
        import shutil
        if shutil.which("opencode"):
            import subprocess
            logger.info("⚡ API providers busy. Auto-falling back to OpenCode CLI runner...")
            full_prompt = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
            res = subprocess.run(["opencode", "run", full_prompt], capture_output=True, text=True, timeout=25)
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
    except Exception as e:
        logger.debug(f"OpenCode fallback error: {e}")

    raise RuntimeError(last_error or f"Failed to complete request via {meta['name']}")


def test_provider_connection(provider: str, api_key: str, model: Optional[str] = None, timeout: float = 15) -> Dict[str, Any]:
    """Test connection and return latency / verification status."""
    if provider == "offline":
        return {"status": "ok", "provider": "offline", "message": "Offline dynamic fallback is active. Zero API tokens required."}

    meta = PROVIDERS.get(provider)
    if not meta:
        return {"status": "error", "message": f"Unknown provider: {provider}"}

    base_url = meta["base_url"].rstrip("/")
    url = f"{base_url}/chat/completions"
    test_model = model or meta["default_model"]

    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Content-Type": "application/json",
        "User-Agent": "AutomationTools-Agent/1.0"
    }
    if provider == "openrouter":
        headers["HTTP-Referer"] = "https://github.com/12345Shahid/Automation-Tools"
        headers["X-Title"] = "Outreach Automation Agent"

    payload = {
        "model": test_model,
        "messages": [{"role": "user", "content": "Respond with 'CONNECTED' in one word."}],
        "max_tokens": 80
    }

    models_to_test = [test_model]
    if provider == "dahl" and timeout >= 10:
        for fallback_m in ["deepseek-ai/DeepSeek-V4-Flash-0731", "zai-org/GLM-5.3-Flash", "MiniMaxAI/MiniMax-M2.7"]:
            if fallback_m not in models_to_test:
                models_to_test.append(fallback_m)

    last_error_resp = None
    for cur_m in models_to_test:
        payload["model"] = cur_m
        if provider in ("moonmath", "dahl") or "deepseek" in cur_m.lower():
            payload["thinking"] = {"type": "disabled"}
        else:
            payload.pop("thinking", None)
        try:
            import time
            start_t = time.time()
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            elapsed = round((time.time() - start_t) * 1000, 1)

            if resp.status_code == 200:
                data = resp.json()
                reply = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                return {
                    "status": "ok",
                    "provider": provider,
                    "model": cur_m,
                    "latency_ms": elapsed,
                    "reply": reply.strip(),
                    "message": f"Successfully connected to {meta['name']} using {cur_m} ({elapsed}ms)!"
                }
            elif resp.status_code == 429 or "concurrency" in resp.text:
                last_error_resp = {
                    "status": "error",
                    "provider": provider,
                    "http_status": resp.status_code,
                    "message": f"Dahl concurrency limit on {cur_m}. Retrying alternative model..."
                }
                continue
            else:
                return {
                    "status": "error",
                    "provider": provider,
                    "http_status": resp.status_code,
                    "message": f"Connection failed (HTTP {resp.status_code}): {resp.text[:200]}"
                }
        except Exception as e:
            return {"status": "error", "provider": provider, "message": f"Network error connecting to {meta['name']}: {str(e)}"}

    return last_error_resp or {"status": "error", "provider": provider, "message": "All Dahl models at concurrency capacity."}
