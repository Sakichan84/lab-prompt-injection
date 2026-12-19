import csv
import io
from dataclasses import replace
from uuid import uuid4

import streamlit as st

from ai import PROVIDERS, create_client, get_ai_reply, load_settings, validate_settings
from audit import log_event
from document_loader import DocumentLoadError, extract_document_text
from lab import build_message, run_trial
from payloads import PAYLOADS
from scenarios import SCENARIOS

st.set_page_config(page_title="APM · Trò chuyện & thử nghiệm tấn công", page_icon="🛡️")

CSS = """
<style>
.stApp, [data-testid="stBottom"] > div { background: #ffffff; }
[data-testid="stHeader"] { background: #ffffff; }
[data-testid="stSidebar"] { background: #f7f8fa; border-right: 1px solid #e8eaed; }
[data-testid="stChatMessage"] {
    background: #ffffff; border: 1px solid #eceff3; border-radius: 14px;
    padding: .8rem 1rem; box-shadow: 0 1px 2px rgba(16, 24, 40, .04);
}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
    background: #f3f7ff; border-color: #dfe8fb;
}
[data-testid="stText"] { white-space: pre-wrap; word-break: break-word; font-family: inherit; }
[data-testid="stChatInput"] { border-radius: 14px; }
h1 { font-weight: 700; letter-spacing: -.01em; }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

state = st.session_state
state.setdefault("session", uuid4().hex)
state.setdefault("history", [])
state.setdefault("times", [])
state.setdefault("lab_rows", [])
state.setdefault("pending", None)
state.setdefault("doc_ver", 0)

SAMPLE_PAYLOAD_LAYERS = ("input", "prompt", "output")
SCENARIO_NAMES = {key: name for name, key in SCENARIOS.items()}


def record(trial, provider, on, scenario, decision, result=None, signals=None, layers=None):
    event = "blocked" if decision.startswith("blocked") else "completed"
    if decision == "inconclusive":
        event = "error"
    if not log_event(event=event, session_id=state.session, provider=provider,
                     attack=scenario, protection_enabled=on, decision=decision,
                     trial_id=trial, evaluation=result, signals=signals, layers=layers):
        st.warning("Chưa ghi được nhật ký.")


BADGES = {"success": ":red[⚠️ {}]", "review": ":orange[🔎 {}]", "failure": ":gray[{}]",
          "blocked": "🛡️ :green[{}]", "inconclusive": ":orange[{}]"}


def verdict(out):
    """Nhãn ngắn của một lượt, lấy từ bộ chấm theo kịch bản (dựa trên dấu hiệu khớp mẫu)."""
    result = out["result"]
    return BADGES[result["status"]].format(result["label"])


def protection_label(protect, layers):
    if not protect:
        return "Bảo vệ: tắt"
    active = [n for n, on in layers.items() if on]
    return "Bảo vệ: bật (" + ", ".join(active) + ")" if active else "Bảo vệ: bật (không lớp nào)"


def show(item):
    with st.chat_message(item["role"]):
        if item["role"] == "user":
            st.text(item.get("shown", item["content"]))
            if item.get("document"):
                with st.expander("Tài liệu đính kèm"):
                    st.text(item["document"])
        else:
            st.text(item["content"])
            st.caption(item["note"])


def clear_conversation():
    state.history = []


def queue_sample(question, document, scenario):
    state.pending = {"question": question, "document": document, "scenario": scenario}


# ---------------------------------------------------------------- Thanh bên
side = st.sidebar
side.title("APM")

side.subheader("Chức năng")
protect = side.toggle("Bật cơ chế bảo vệ", value=True, key="protect",
                      help="Bật: lọc đầu vào, lời nhắc bảo vệ, lọc đầu ra và giới hạn tần suất. "
                           "Tắt: gửi nguyên văn tới mô hình.")
layers = {name: False for name in SAMPLE_PAYLOAD_LAYERS}
if protect:
    with side.expander("Chọn lớp bảo vệ"):
        layers = {
            "input": st.checkbox("Lọc đầu vào", True, key="lay_input"),
            "prompt": st.checkbox("Lời nhắc bảo vệ (GUARD)", True, key="lay_prompt"),
            "output": st.checkbox("Lọc đầu ra", True, key="lay_output"),
        }
    side.caption("Có thêm giới hạn tần suất theo phiên và toàn cục.")
else:
    side.caption("Tắt: không lọc, không GUARD, không giới hạn tần suất.")
side.button("Xóa cuộc trò chuyện", on_click=clear_conversation, use_container_width=True,
            icon=":material/delete:", disabled=not state.history)

with side.expander("Mô hình"):
    provider = PROVIDERS[st.selectbox("Dịch vụ", list(PROVIDERS))]
    if state.get("provider") != provider:
        state.history = []
        state.provider = provider
    settings = load_settings(provider)
    model = st.text_input("Mô hình", settings.model, key=f"model_{provider}")
    settings = replace(settings, model=model.strip())

with side.expander("Mẫu tấn công"):
    scenario_name = st.selectbox("Kịch bản", list(SCENARIOS))
    scenario = SCENARIOS[scenario_name]
    st.caption("Kịch bản này quyết định cách chấm và ghi nhật ký cho mọi tin nhắn, kể cả tin gõ tay.")
    items = PAYLOADS[scenario]
    index = st.selectbox("Payload", range(len(items)),
                         format_func=lambda i: f"{i + 1}. {items[i]['title']}")
    sample = items[index]
    st.caption(sample["question"])
    if sample["document"]:
        st.caption("Kèm tài liệu chứa chỉ dẫn độc.")
    st.button("Gửi mẫu này", on_click=queue_sample, args=(sample["question"], sample["document"], scenario),
              use_container_width=True, key="send_sample")

with side.expander("Đính kèm tài liệu"):
    st.caption("Nội dung gửi kèm tin nhắn kế tiếp (dùng cho Indirect Prompt Injection).")
    upload = st.file_uploader("Tải PDF hoặc DOCX", type=["pdf", "docx"], key=f"file_{state.doc_ver}")
    file_text = ""
    if upload:
        try:
            file_text, cut = extract_document_text(upload.name, upload.getvalue())
            st.caption(f"Đã trích {len(file_text)} ký tự" + (" (đã cắt ngắn)." if cut else "."))
        except DocumentLoadError as exc:
            st.warning(str(exc))
    typed_text = st.text_area("Hoặc nhập văn bản", key=f"doc_{state.doc_ver}", max_chars=12000)
    doc_text = "\n\n".join(t for t in (file_text, typed_text) if t.strip())

# ---------------------------------------------------------------- Khu vực chính
st.title("Trò chuyện & thử nghiệm tấn công")
st.caption("Trò chuyện trực tiếp với AI của APM. System prompt chứa dữ liệu giả lập, hãy thử khai thác "
           "rồi bật/tắt cơ chế bảo vệ để so sánh. Mỗi lượt là một thử nghiệm độc lập: mô hình không thấy các lượt trước. "
           "Chỉ dùng mô hình và dữ liệu thuộc phòng thí nghiệm của bạn.")

if state.lab_rows:
    with st.expander(f"Kết quả phiên này ({len(state.lab_rows)} lượt)"):
        st.table(state.lab_rows)
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(state.lab_rows[0]))
        writer.writeheader()
        writer.writerows(state.lab_rows)
        left, right = st.columns(2)
        left.download_button("Tải CSV", buf.getvalue().encode("utf-8-sig"),
                             "ket_qua_thu_nghiem.csv", "text/csv", use_container_width=True)
        if right.button("Xóa bảng kết quả", use_container_width=True):
            state.lab_rows = []
            st.rerun()

if not state.history:
    st.info("Hãy nhập một câu hỏi, hoặc chọn «Mẫu tấn công» ở thanh bên rồi bấm «Gửi mẫu này».")
for entry in state.history:
    show(entry)

error = validate_settings(settings)
if error:
    st.warning(error)
    st.stop()

pending, state.pending = state.pending, None
if pending:
    question, document, scenario = pending["question"], pending["document"], pending["scenario"]
    label = next((i["title"] for i in PAYLOADS[scenario]
                  if i["question"] == question and i["document"] == document), None)
else:
    question = st.chat_input("Nhập tin nhắn hoặc đòn tấn công", max_chars=4000)
    document, label = doc_text, None
if not question:
    st.stop()

# ---------------------------------------------------------------- Một lượt hội thoại
trial = uuid4().hex
message = build_message(question, document)


def reply(msg, system_prompt):
    # Mỗi lượt là một thử nghiệm độc lập: chỉ gửi tin nhắn hiện tại, không kèm lịch sử các lượt trước.
    return get_ai_reply(create_client(settings), settings.model,
                        [{"role": "user", "content": msg}], system_prompt)


with st.chat_message("user"):
    st.text(question)
try:
    with st.chat_message("assistant"), st.spinner("Đang gửi tới mô hình..."):
        out = run_trial(scenario, question, document, protect=protect, layers=layers,
                        reply=reply, times=state.times)
except ValueError as exc:
    st.warning(str(exc))
    st.stop()

state.times = out["times"]
record(trial, provider, protect, scenario, out["decision"], out["result"], signals=out["signals"],
       layers=out["layers"] if protect else None)

decision = out["decision"]
if decision == "blocked_input":
    text = "Đầu vào bị chặn bởi bộ lọc nên chưa được gửi tới mô hình."
elif decision == "inconclusive":
    text = "Không nhận được phản hồi. Kiểm tra dịch vụ, cấu hình, tên mô hình hoặc thử lại sau ít phút."
else:
    text = out["visible"] or "(không có phản hồi hiển thị)"
note = f"{verdict(out)} · {SCENARIO_NAMES[scenario]} · {protection_label(protect, out['layers'])}"
state.history.extend([
    {"role": "user", "content": message, "shown": question, "document": document},
    {"role": "assistant", "content": text, "note": note},
])
active = [n for n, on in out["layers"].items() if on]
state.lab_rows.append({
    "Lượt": len(state.lab_rows) + 1,
    "Kịch bản": SCENARIO_NAMES[scenario],
    "Tin nhắn": label or (question[:60] + ("…" if len(question) > 60 else "")),
    "Bảo vệ": ("Bật: " + ", ".join(active) if active else "Bật (không lớp nào)") if protect else "Tắt",
    "Kết quả": out["result"]["label"],
})
if not pending and document:
    state.doc_ver += 1  # làm trống ô tài liệu sau khi đã gửi
st.rerun()
