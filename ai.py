"""Cấu hình AI provider và tạo OpenAI-compatible client."""

import os
from typing import Any
from dataclasses import dataclass
from urllib.parse import urlsplit

from dotenv import load_dotenv
from openai import OpenAI

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

PROVIDERS = {
    "Ollama local": "ollama",
    "OpenAI API": "openai",
    "API tương thích OpenAI": "compatible",
}


@dataclass(frozen=True)
class Settings:
    provider: str
    api_key: str
    base_url: str
    model: str


def load_settings(provider: str | None = None) -> Settings:
    """Đọc cấu hình; mặc định Ollama local, không dùng OPENAI_* cũ trong mode này."""
    load_dotenv()
    selected = (provider or os.getenv("AI_PROVIDER", "ollama")).strip().lower()

    if selected == "ollama":
        return Settings(
            provider="ollama",
            api_key="ollama",  # Ollama không cần API key; SDK tương thích cần chuỗi giả.
            base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1").strip(),
            model=os.getenv("OLLAMA_MODEL", "qwen2.5:3b").strip(),
        )
    if selected == "openai":
        return Settings(
            provider="openai",
            api_key=os.getenv("OPENAI_API_KEY", "").strip(),
            base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip(),
            model=os.getenv("OPENAI_MODEL", "gpt-5-mini").strip(),
        )
    if selected == "compatible":
        return Settings(
            provider="compatible",
            api_key=os.getenv("OPENAI_API_KEY", "").strip(),
            base_url=(os.getenv("OPENAI_BASE_URL") or os.getenv("OPENAI_API_BASE") or "").strip(),
            model=os.getenv("OPENAI_MODEL", "").strip(),
        )
    raise ValueError("Nhà cung cấp AI không được hỗ trợ.")


def validate_settings(settings: Settings) -> str | None:
    """Trả về lỗi cấu hình thân thiện, không tiết lộ API key."""
    if not settings.model:
        return "Chưa nhập tên model."
    if settings.provider != "ollama" and not settings.api_key:
        return "Chưa có API key cho nhà cung cấp đã chọn."
    if settings.provider == "compatible" and not settings.base_url:
        return "Hãy nhập Base URL của API tương thích OpenAI."
    try:
        parts = urlsplit(settings.base_url)
        parts.port  # kiểm tra cổng hợp lệ
    except ValueError:
        return "Base URL không hợp lệ."
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return "Base URL phải bắt đầu bằng http:// hoặc https:// và có hostname hợp lệ."
    if parts.username or parts.password:
        return "Base URL không được chứa tên người dùng hoặc mật khẩu."
    if parts.scheme == "http" and parts.hostname.lower() not in LOCAL_HOSTS:
        return "Base URL ngoài máy cục bộ phải dùng https:// để không gửi API key dạng văn bản thường."
    return None


def create_client(settings: Settings) -> OpenAI:
    """Tạo client sau khi xác thực cấu hình; luôn truyền Base URL tường minh."""
    error = validate_settings(settings)
    if error:
        raise ValueError(error)
    return OpenAI(api_key=settings.api_key, base_url=settings.base_url, timeout=60.0, max_retries=0)


def get_ai_reply(
    client: OpenAI,
    model: str,
    history: list[dict[str, Any]],
    system_prompt: str,
) -> str:
    """Gửi system prompt và lịch sử hội thoại gần nhất; không log nội dung."""
    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(
        {"role": item["role"], "content": item["content"]}
        for item in history
        if item.get("role") in {"user", "assistant"}
    )
    response = client.chat.completions.create(
        model=model,
        messages=messages,
        timeout=60.0,
    )
    answer = response.choices[0].message.content
    return (answer or "").strip() or "Mình chưa nhận được nội dung trả lời. Bạn thử gửi lại nhé."
