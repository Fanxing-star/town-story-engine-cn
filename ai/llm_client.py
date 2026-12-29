"""OpenAI-compatible LLM client for DeepSeek, Qwen (DashScope), Zhipu GLM, and custom endpoints."""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import settings  # noqa: E402


def _load_dotenv_safe():
    env_path = os.path.join(ROOT, ".env")
    if not os.path.exists(env_path):
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(env_path, override=False)
    except ImportError:
        # Pure-Python fallback if python-dotenv is not installed yet
        for k, v in settings._parse_env_file(env_path).items():
            os.environ.setdefault(k, v)


def _is_response_format_error(exc):
    msg = str(exc).lower()
    return ("response_format" in msg or "json_object" in msg or "unsupported" in msg) and (
        "400" in msg or "invalid" in msg or "badrequest" in type(exc).__name__.lower()
    )


class LLMClient:
    """Thin wrapper around the official OpenAI SDK supporting OpenAI-compatible Chinese APIs."""

    def __init__(self, provider=None, base_url=None, model=None, api_key=None, temperature=None, timeout=None):
        _load_dotenv_safe()
        cfg = settings.llm_config(provider=provider, base_url=base_url, model=model, api_key=api_key)
        self.provider = cfg["provider"]
        self.base_url = cfg["base_url"]
        self.model = cfg["model"]
        self.api_key = cfg["api_key"]
        self.temperature = cfg["temperature"] if temperature is None else float(temperature)
        self.timeout = cfg["timeout"] if timeout is None else int(timeout)
        self.max_retries = cfg["max_retries"]
        self._client = None

    def _ensure_client(self):
        if self._client is not None:
            return self._client
        if not self.api_key:
            raise RuntimeError(
                "未检测到 LLM_API_KEY。请先复制 .env.example 为 .env，并填入你的 "
                "DeepSeek / 通义千问 / 智谱 GLM API Key。"
            )
        if not self.base_url:
            raise RuntimeError("未检测到 LLM_BASE_URL。请在 .env 中配置兼容 OpenAI 的接口地址。")
        if not self.model:
            raise RuntimeError("未检测到 LLM_MODEL。请在 .env 中配置模型名称（例如 deepseek-chat 或 qwen-plus）。")
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError(
                "未安装 openai SDK。请运行：pip install openai python-dotenv"
            ) from exc

        self._client = OpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=self.timeout,
        )
        return self._client

    def complete_json(self, messages, temperature=None):
        """Send chat completion request expecting a JSON object string, with automatic fallback."""
        client = self._ensure_client()
        temp = self.temperature if temperature is None else float(temperature)
        kwargs = {
            "model": self.model,
            "messages": messages,
            "temperature": temp,
        }
        try:
            resp = client.chat.completions.create(
                response_format={"type": "json_object"},
                **kwargs,
            )
        except Exception as exc:  # noqa: BLE001
            if _is_response_format_error(exc):
                resp = client.chat.completions.create(**kwargs)
            else:
                raise
        content = resp.choices[0].message.content
        return content or ""
