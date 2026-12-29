"""Shared settings: settings.json (your choices), .env / keys.env (your private keys), and where Blender is.

settings.json, .env and keys.env live next to this file. All are optional: anything missing uses the defaults below.
.env and keys.env are never uploaded anywhere by these tools and are listed in .gitignore.
"""
import glob
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.join(ROOT, "settings.json")
KEYS = os.path.join(ROOT, "keys.env")
ENV_FILE = os.path.join(ROOT, ".env")

LLM_PRESETS = {
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "env_key": "DEEPSEEK_API_KEY",
    },
    "qwen": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "env_key": "DASHSCOPE_API_KEY",
    },
    "glm": {
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "glm-4-plus",
        "env_key": "ZHIPU_API_KEY",
    },
    "custom": {
        "base_url": "",
        "model": "",
        "env_key": "LLM_API_KEY",
    },
}

DEFAULTS = {
    "llm": {
        "provider": "deepseek",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "temperature": 0.7,
        "timeout": 120,
        "max_retries": 3,
    },
    "voice": {
        "provider": "edge",
        "speed": 1.1,
        "volume": "+0%",
        "edge_voice": "zh-CN-YunxiNeural",
        "kokoro_voice": "am_puck",
        "elevenlabs_voice": "TX3LPaxmHKxFdv7VOQHJ",
    },
    "subtitle": {
        "mode": "clause",
        "max_chars": 6,
        "min_chars": 2,
        "font": "",
        "keep_strong_punct": False,
    },
    "blender": "",
    "render_jobs": 3,
}


def load():
    cfg = json.loads(json.dumps(DEFAULTS))
    if os.path.exists(SETTINGS):
        with open(SETTINGS, encoding="utf-8") as f:
            mine = json.load(f)
        for k, v in mine.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    return cfg


def _parse_env_file(path):
    """Lightweight UTF-8 .env / keys.env parser (no third-party dependency required)."""
    values = {}
    if not os.path.exists(path):
        return values
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
                v = v[1:-1]
            if k:
                values[k] = v
    return values


def key(name):
    """A key from os.environ, .env, or keys.env (lines like NAME=value). Never printed."""
    env_val = os.environ.get(name)
    if env_val and env_val.strip():
        return env_val.strip()
    for path in (ENV_FILE, KEYS):
        val = _parse_env_file(path).get(name)
        if val:
            return val
    return None


def _as_float(val, default):
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _as_int(val, default):
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def llm_config(provider=None, base_url=None, model=None, api_key=None):
    """Resolve OpenAI-compatible LLM settings.

    Priority for base_url / model / api_key:
      CLI override > .env / env vars (LLM_*) > provider-specific key > settings.json > LLM_PRESETS.
    When `provider` is explicitly provided on CLI, that provider's preset base_url/model
    is preferred over generic LLM_BASE_URL/LLM_MODEL unless base_url/model is also passed.
    """
    cfg = load().get("llm", {})
    chosen_provider = (provider or key("LLM_PROVIDER") or cfg.get("provider") or "deepseek").strip().lower()
    preset = LLM_PRESETS.get(chosen_provider, LLM_PRESETS["custom"])

    if provider is not None:
        resolved_base_url = base_url or preset.get("base_url") or key("LLM_BASE_URL") or cfg.get("base_url") or ""
        resolved_model = model or preset.get("model") or key("LLM_MODEL") or cfg.get("model") or ""
        resolved_key = (
            api_key
            or key(preset["env_key"])
            or key("LLM_API_KEY")
            or key("OPENAI_API_KEY")
            or ""
        )
    else:
        resolved_base_url = base_url or key("LLM_BASE_URL") or cfg.get("base_url") or preset.get("base_url") or ""
        resolved_model = model or key("LLM_MODEL") or cfg.get("model") or preset.get("model") or ""
        resolved_key = (
            api_key
            or key("LLM_API_KEY")
            or key(preset["env_key"])
            or key("OPENAI_API_KEY")
            or ""
        )

    temperature = _as_float(key("LLM_TEMPERATURE"), _as_float(cfg.get("temperature"), 0.7))
    timeout = _as_int(key("LLM_TIMEOUT"), _as_int(cfg.get("timeout"), 120))
    max_retries = _as_int(key("LLM_MAX_RETRIES"), _as_int(cfg.get("max_retries"), 3))

    return {
        "provider": chosen_provider,
        "base_url": resolved_base_url.strip(),
        "model": resolved_model.strip(),
        "api_key": resolved_key.strip(),
        "temperature": temperature,
        "timeout": max(10, timeout),
        "max_retries": max(1, max_retries),
    }


def blender_exe(required=True):
    """Find Blender: settings.json "blender", the BLENDER env var, PATH, then the usual install folders."""
    cands = [load().get("blender") or "", os.environ.get("BLENDER", ""), shutil.which("blender") or ""]
    if sys.platform == "win32":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("LOCALAPPDATA", "")):
            cands += sorted(glob.glob(os.path.join(base, "Blender Foundation", "Blender*", "blender.exe")),
                            key=_ver, reverse=True)
        cands += sorted(glob.glob(os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "WindowsApps",
                                               "BlenderFoundation.Blender*", "Blender", "blender.exe")), reverse=True)
        cands += sorted(glob.glob(r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe"))
    elif sys.platform == "darwin":
        cands += ["/Applications/Blender.app/Contents/MacOS/Blender",
                  os.path.expanduser("~/Applications/Blender.app/Contents/MacOS/Blender")]
    else:
        cands += ["/usr/bin/blender", "/snap/bin/blender"]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    if required:
        sys.exit("Blender was not found. Install it free from https://www.blender.org/download/ "
                 "(or run: python setup_check.py) and try again.")
    return None


def _ver(path):
    import re
    m = re.search(r"Blender\s*([\d.]+)", path)
    return tuple(int(x) for x in m.group(1).split(".") if x) if m else (0,)
