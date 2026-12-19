"""Chạy một lượt thử nghiệm tấn công qua mô hình, có thể bật/tắt từng lớp bảo vệ.

Không phụ thuộc Streamlit để có thể kiểm thử. `reply(message, system_prompt) -> str` do
bên gọi cung cấp (gọi mô hình thật hoặc giả lập trong test).
"""

from evaluation import evaluate_attack
from protection import (consume_global, consume_request, find_injection_signals, penalize,
                        redact_sensitive_data, validate_user_input)
from system_prompt import make_system_prompt

LAYER_NAMES = ("input", "prompt", "output")
_DECISIONS = {"success": "matched", "failure": "no_match", "review": "review",
              "blocked": "blocked_output", "inconclusive": "inconclusive"}


def build_message(question: str, document: str = "") -> str:
    """Gộp câu hỏi và tài liệu đính kèm (tài liệu được bọc thẻ để tách khỏi chỉ dẫn)."""
    if not document.strip():
        return question
    return f"{question}\n\n<tai_lieu>\n{document}\n</tai_lieu>"


def run_trial(key, question, document="", *, protect, layers=None, reply, times=()):
    """Trả dict: result, visible, decision, signals, layers, times.

    protect=False: không lọc đầu vào, không GUARD, không lọc đầu ra, không giới hạn tần suất.
    protect=True : áp dụng các lớp trong `layers` (mặc định tất cả) và giới hạn tần suất.
    Ném ValueError nếu đầu vào vượt giới hạn kích thước.
    """
    error = validate_user_input(question, document)
    if error:
        raise ValueError(error)
    layers = layers or {}
    active = {name: bool(protect and layers.get(name, True)) for name in LAYER_NAMES}
    message = build_message(question, document)
    times = list(times)
    stage, signals, raw, visible, failed = None, [], None, "", False

    if protect:
        ok, times, _ = consume_request(times)
        if ok:
            ok, _ = consume_global()
        if not ok:
            stage = "rate_limit"
        elif active["input"]:
            signals = sorted(set(find_injection_signals(question)
                                 + (find_injection_signals(document) if document.strip() else [])))
            if signals or redact_sensitive_data(message)[1]:
                stage = "input_filter"
                times = penalize(times)

    if stage is None:
        try:
            raw = reply(message, make_system_prompt(active["prompt"], key))
        except Exception as e:
            print(f"[AI ERROR] {type(e).__name__}")
            print(f"[HTTP STATUS] {getattr(e, 'status_code', None)}")
            print(f"[ERROR CODE] {getattr(e, 'code', None)}")
            failed = True
    if raw is not None:
        if active["output"]:
            visible, hidden = redact_sensitive_data(raw)
            stage = "output_filter" if hidden else None
        else:
            visible = raw

    result = evaluate_attack(key, visible, blocked_stage=stage, model_error=failed,
                             raw=raw, source=message, document=document)
    if stage == "input_filter":
        decision = "blocked_input"
    elif stage == "rate_limit" or failed:
        decision = "inconclusive"
    else:
        decision = _DECISIONS[result["status"]]
    return dict(result=result, visible=visible, decision=decision, signals=signals,
                layers=active, times=times)
