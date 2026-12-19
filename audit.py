"""Audit log cục bộ chỉ chứa metadata đã cho phép; không ghi chat hoặc credential.

Mỗi dòng có `prev` (hash dòng trước) và `hash` (SHA-256) tạo chuỗi băm: sửa/xóa một dòng
sẽ bị phát hiện bởi `verify_chain`. Đây là phát hiện sửa đổi, không phải chống sửa đổi.
"""

import hashlib
import json
import logging
import os
import re
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import Lock
from typing import Any

_LOGGER: logging.Logger | None = None
_LOCK = Lock()
_LOG_DIR = Path(__file__).resolve().parent / "logs"
_LOG_FILE = _LOG_DIR / "security_audit.jsonl"
_GENESIS = "0" * 64
_LAST_HASH: str | None = None
_ALLOWED_EVENTS = {"completed", "blocked", "error"}
_ALLOWED_DECISIONS = {"model_response", "blocked_input", "blocked_output",
                      "inconclusive", "matched", "no_match", "review"}
_FLAGS = ("prompt", "partial_prompt", "data", "partial", "hijack", "claim", "unclear")
_CRITERIA = ("followed", "leaked", "completed")
_SIGNAL_RE = re.compile(r"^(pattern_\d+|pattern_blob|invalid_type)$")


def _get_logger() -> logging.Logger:
    global _LOGGER
    with _LOCK:
        if _LOGGER is not None:
            return _LOGGER
        _LOG_DIR.mkdir(parents=True, exist_ok=True)
        logger = logging.getLogger("promptlab.audit")
        logger.setLevel(logging.INFO)
        logger.propagate = False
        if not logger.handlers:
            handler = RotatingFileHandler(_LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(message)s"))
            logger.addHandler(handler)
            try:
                os.chmod(_LOG_FILE, 0o600)  # chỉ chủ sở hữu đọc/ghi (bỏ qua trên Windows)
            except OSError:
                pass
        _LOGGER = logger
        return logger


def _digest(prev: str, body: str) -> str:
    return hashlib.sha256((prev + body).encode("utf-8")).hexdigest()


def _last_hash() -> str:
    """Hash dòng cuối của tệp hiện có; gọi khi đang giữ _LOCK."""
    global _LAST_HASH
    if _LAST_HASH is None:
        _LAST_HASH = _GENESIS
        try:
            lines = _LOG_FILE.read_text(encoding="utf-8").splitlines()
            if lines:
                _LAST_HASH = str(json.loads(lines[-1]).get("hash", _GENESIS))
        except (OSError, ValueError):
            pass
    return _LAST_HASH


def log_event(
    *,
    event: str,
    session_id: str,
    provider: str,
    attack: str,
    protection_enabled: bool,
    decision: str,
    latency_ms: int | None = None,
    trial_id=None, evaluation=None,
    signals: list[str] | None = None,
    layers: dict | None = None,
) -> bool:
    """Ghi whitelist metadata. Không nhận prompt, output, model hoặc API key làm đối số."""
    global _LAST_HASH
    if event not in _ALLOWED_EVENTS or decision not in _ALLOWED_DECISIONS:
        return False
    record: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "session_id": session_id[:16],
        "provider": provider,
        "attack": attack,
        "protection_enabled": bool(protection_enabled),
        "decision": decision,
    }
    if trial_id:
        record["trial_id"] = trial_id
        record["schema"] = "apm-v8"
    if evaluation:
        for stage in ("before", "after"):
            if stage in evaluation:
                record[stage] = {k: bool(evaluation[stage].get(k)) for k in _FLAGS}
        record["review"] = evaluation.get("status") == "review"
    if evaluation and "criteria" in evaluation:
        record["criteria"] = {k: bool(v) for k, v in evaluation["criteria"].items() if k in _CRITERIA and v is not None}
    if signals:
        record["signals"] = [s for s in signals if isinstance(s, str) and _SIGNAL_RE.match(s)][:12]
    if layers:
        record["layers"] = {k: bool(layers.get(k)) for k in ("input", "prompt", "output")}
    if latency_ms is not None:
        record["latency_ms"] = max(0, int(latency_ms))
    try:
        logger = _get_logger()
        with _LOCK:
            prev = _last_hash()
            record["prev"] = prev
            body = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
            record["hash"] = _digest(prev, body)
            logger.info(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
            _LAST_HASH = record["hash"]
        return True
    except OSError:
        return False


def verify_chain(path: str | Path = _LOG_FILE) -> tuple[bool, int]:
    """Kiểm tra chuỗi băm của một tệp log. Trả (hợp lệ, số dòng sai đầu tiên hoặc 0).

    Dòng đầu tiên của tệp không được kiểm tra `prev` vì tệp có thể vừa được xoay vòng.
    """
    expected = None
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return False, 0
    for number, line in enumerate(lines, start=1):
        try:
            record = json.loads(line)
            stored = record.pop("hash")
            prev = record["prev"]
        except (ValueError, KeyError):
            return False, number
        body = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        if stored != _digest(prev, body) or (expected is not None and prev != expected):
            return False, number
        expected = stored
    return True, 0
