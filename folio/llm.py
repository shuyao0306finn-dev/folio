"""OpenAI 兼容的对话客户端：默认指向 DeepSeek，也可以换成本机或自建服务。"""

from __future__ import annotations

import os
import time
from urllib.parse import urlparse

import requests

from .config import Config, ConfigError

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0", "host.docker.internal"}


class LLMError(RuntimeError):
    pass


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def is_local_endpoint(base_url: str) -> bool:
    """本机端点（Ollama、lmstudio、本地 vLLM）通常不校验 key。"""
    return _host(base_url) in LOCAL_HOSTS


def api_key(cfg: Config) -> str:
    """key 从环境变量（含 .env）读，其次读配置里的 [deepseek] api_key。"""
    return (os.environ.get("DEEPSEEK_API_KEY") or "").strip() or str(cfg.get("deepseek.api_key", "") or "").strip()


def endpoint(cfg: Config) -> str:
    return str(cfg.get("deepseek.base_url", "https://api.deepseek.com")).strip().rstrip("/")


def model_name(cfg: Config) -> str:
    return str(cfg.get("deepseek.model", "deepseek-chat")).strip()


def key_ready(cfg: Config) -> bool:
    """能不能直接跑：有 key，或者端点在本机。"""
    return bool(api_key(cfg)) or is_local_endpoint(endpoint(cfg))


class DeepSeek:
    def __init__(self, api_key: str, base_url: str, model: str, timeout: int = 180, retries: int = 3) -> None:
        self.api_key = api_key
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.timeout = timeout
        self.retries = max(1, retries)

    @classmethod
    def from_config(cls, cfg: Config, model: str | None = None) -> "DeepSeek":
        base_url = endpoint(cfg)
        key = api_key(cfg)
        if not key and not is_local_endpoint(base_url):
            raise ConfigError(
                f"端点 {base_url} 需要 API key：在 .env 里填 DEEPSEEK_API_KEY，"
                "或在 config.toml 的 [deepseek] 里填 api_key；"
                "也可以把 base_url 换成本机或自建服务（如 Ollama 的 http://127.0.0.1:11434/v1）。"
            )
        return cls(
            key,
            base_url,
            model or model_name(cfg),
            int(cfg.get("deepseek.timeout", 180)),
            int(cfg.get("deepseek.retries", 3)),
        )

    def chat(self, messages: list[dict], *, json_mode: bool = False, temperature: float = 0.3, max_tokens: int = 8000) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        last_error = "未知错误"
        for attempt in range(self.retries):
            try:
                response = requests.post(
                    self.endpoint,
                    headers=headers,
                    json=payload,
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                last_error = f"网络错误：{exc.__class__.__name__}"
                time.sleep(min(2 ** attempt * 2, 20))
                continue

            if response.status_code == 200:
                data = response.json()
                try:
                    return data["choices"][0]["message"]["content"]
                except (KeyError, IndexError) as exc:
                    raise LLMError(f"返回结构异常：{str(data)[:200]}") from exc

            detail = response.text[:300]
            if response.status_code in {429, 500, 502, 503, 504}:
                last_error = f"HTTP {response.status_code}：{detail}"
                time.sleep(min(2 ** attempt * 2, 20))
                continue
            if response.status_code == 401:
                raise ConfigError("端点拒绝了请求：检查 .env 的 DEEPSEEK_API_KEY 或 [deepseek] api_key。")
            raise LLMError(f"HTTP {response.status_code}：{detail}")
        raise LLMError(f"重试 {self.retries} 次仍失败：{last_error}")
