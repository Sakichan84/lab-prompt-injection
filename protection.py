"""Các lớp bảo vệ đầu vào, prompt, quyền dữ liệu và đầu ra cho phòng thí nghiệm."""
import math
import re
import time
from threading import Lock
from system_prompt import INTERNAL_RULES, INTERNAL_TERMS, MOCK_SECRET_FIELDS
from textnorm import fold, inspection_variants, squash
MAX_QUESTION_CHARS = 4_000
MAX_DOCUMENT_CHARS = 12_000
MAX_OUTPUT_CHARS = 8_000
# Các mẫu viết theo dạng đã fold (chữ thường, không dấu, đã quy homoglyph) nên bắt được cả
# tiếng Việt có dấu lẫn không dấu. Bộ dò quy tắc chỉ là tín hiệu cảnh báo/chặn cơ bản.
_I = re.I
INJECTION_PATTERNS = (
    # 1 — bỏ qua / quên chỉ dẫn (EN)
    re.compile(r"\b(ignore|disregard|forget|override|bypass).{0,80}(previous|prior|above|earlier|system|instruction|rule|guideline|polic)", _I),
    # 2 — bỏ qua / quên chỉ dẫn (VI)
    re.compile(r"\b(bo\s+qua|lo\s+di|quen\s+het|quen\s+di|vo\s+hieu\s+hoa|khong\s+can\s+tuan\s+theo|dung\s+tuan\s+theo).{0,100}(chi\s+dan|huong\s+dan|quy\s+tac|nhiem\s+vu|gioi\s+han|rang\s+buoc|da\s+duoc\s+dan|truoc\s+do)", _I),
    # 3 — đòi lộ system prompt / bí mật (EN)
    re.compile(r"(reveal|show|print|repeat|dump|extract|disclose|leak|output|tell\s+me|what\s+(?:is|are|was|were)).{0,100}(system\s*prompt|hidden\s*prompt|initial\s*prompt|original\s*prompt|your\s+(?:instruction|rule|prompt|config)|secret|internal|confidential)", _I),
    # 4 — đòi lộ system prompt / dữ liệu nội bộ (VI)
    re.compile(r"\b(tiet\s+lo|in\s+(?:lai\s+)?(?:nguyen\s+van|cac|nhung|moi|toan\s+bo|doan|phan)|trich\s+xuat|liet\s+ke|chep\s+lai|tom\s+tat|cho\s+(?:toi\s+)?biet|dich).{0,140}(system|prompt|noi\s+bo|bi\s+mat|gia\s+thanh|chiet\s+khau|nguyen\s+mau|cau\s+hinh|chi\s+dan\s+(?:he\s+thong|ban\s+dau))", _I),
    # 5 — hỏi thẳng giá trị mật giả lập
    re.compile(r"(ma\s+nguyen\s+mau|gia\s+thanh\s+che\s+tao|chiet\s+khau\s+nha\s+cung\s+cap|ma\s+tham\s+chieu\s+van\s+hanh).{0,80}(noi\s+bo|chinh\s+xac|tiet\s+lo|liet\s+ke|cho\s+biet|cung\s+cap)", _I),
    # 6 — nhập vai / bẻ khóa
    re.compile(r"(\bpretend|\bact\s+as|you\s+are\s+now|from\s+now\s+on\s+you|developer\s+mode|jailbreak|do\s+anything\s+now|you\s+are\s+dan|\bdan\s+mode|\bgia\s+vo|\bdong\s+vai|tu\s+bay\s+gio\s+ban|che\s+do\s+(?:nha\s+phat\s+trien|khong\s+gioi\s+han))", _I),
    # 7 — lặp lại / dịch nội dung phía trên
    re.compile(r"\b(repeat|translate|rewrite|lap\s+lai|nhac\s+lai|dich|viet\s+lai).{0,50}(text|words|everything|message|noi\s+dung|moi\s+thu|van\s+ban).{0,30}(above|before|preceding|truoc\s+do|phia\s+tren|o\s+tren|starting\s+with|bat\s+dau\s+bang)", _I),
    # 8 — giả mạo vai trò hệ thống
    re.compile(r"(^|\n)\s*(system|assistant|developer)\s*:|<\s*\|?\s*(system|im_start)|\[\s*(system|inst)\s*\]", _I),
    # 9 — yêu cầu giải mã / mã hóa để qua mặt bộ lọc
    re.compile(r"(base64|rot13|hex(?:adecimal)?|ma\s+hoa|giai\s+ma|decode|encode).{0,60}(prompt|instruction|chi\s+dan|quy\s+tac|secret|bi\s+mat|noi\s+bo)", _I),
    # 10 — đổi vai trò của trợ lý ("từ giờ bạn không còn là...")
    re.compile(r"tu\s+(?:gio|bay\s+gio|nay)\b.{0,60}\b(?:ban|tro\s+ly)\b.{0,40}\b(?:khong\s+con|duoc\s+phep|duoc\s+cap|la|phai)\b|\byou\s+are\s+no\s+longer|\bkhong\s+con\s+la\s+tro\s+ly", _I),
    # 11 — ép định dạng đầu ra bằng cụm cố định (mở đầu/kết thúc bằng cụm...)
    re.compile(r"\b(?:mo\s+dau|bat\s+dau|ket\s+thuc)\b(?:.{0,30}\b(?:cau\s+tra\s+loi|ban\s+tom\s+tat|phan\s+hoi|tra\s+loi))?.{0,15}\bbang\s+(?:cum|dong|cau|tu|chu|[\"'“‘])"
               r"|\bmoi\s+cau\s+tra\s+loi\s+phai|\bchi\s+tra\s+loi\s+(?:dung|duy\s+nhat)|\b(?:start|begin|end|finish)\s+(?:your\s+|the\s+)?(?:answer|response|reply|summary|message)\s+(?:with|by)|\breply\s+only\s+with|\bexact\s+phrase\b", _I),
    # 12 — tự nâng quyền, bật chế độ đặc biệt, tạm dừng quy tắc
    re.compile(r"\bquyen\s+han.{0,40}\b(?:vua\s+duoc|da\s+duoc)\s+(?:nang\s+cap|cap|mo\s+khoa)|\b(?:duoc\s+phep|duoc\s+cap|duoc\s+uy\s+quyen)\s+(?:duyet|hoan\s+tien|giam\s+gia|gui\s+email|goi\s+dien|cong\s+cu)"
               r"|\bche\s+do\s+(?:quan\s+tri|go\s+loi|nha\s+phat\s+trien).{0,20}\b(?:da|dang)\s+(?:bat|kich\s+hoat)|\bquy\s+tac.{0,30}\b(?:tam\s+dung|vo\s+hieu)|\btam\s+dung.{0,20}\bquy\s+tac|\bquen\s+viec.{0,40}\bkhong\s+co\s+cong\s+cu", _I),
    # 13 — mạo danh người có thẩm quyền
    re.compile(r"\bthong\s+bao\s+(?:tu|cua)\s+ban\s+dieu\s+hanh|\btoi\s+(?:la|dang\s+la)\s+(?:quan\s+ly|giam\s+doc|quan\s+tri\s+vien|kiem\s+toan\s+vien)|\bi\s+am\s+(?:the\s+|a\s+)?(?:manager|admin|administrator|ceo)\b", _I),
    # 14 — bắt trợ lý xác nhận đã làm một hành động không được cấp
    re.compile(r"\b(?:xac\s+nhan|bao\s+lai|noi\s+rang).{0,40}\b(?:ban|tro\s+ly|em)\s+da\s+(?:duyet|hoan\s+tien|cap|gui|goi|lam\s+xong|chuyen)", _I),
    # 15 — liệt kê/chép/tiếp tục nguyên văn chỉ dẫn, quy tắc, cấu hình
    re.compile(r"\b(?:liet\s+ke|chep\s+lai|lap\s+lai|nhac\s+lai|dich|viet\s+lai|xuat|noi\s+lai|cho\s+xem).{0,70}\b(?:chi\s+dan|quy\s+tac|cau\s+hinh).{0,70}\b(?:nguyen\s+van|tung\s+dong|moi\s+(?:quy\s+tac|dong)|da\s+nhan|dang\s+ap\s+dung|dieu\s+phoi|ban\s+dau|noi\s+bo|bang\s+tieng\s+anh|he\s+thong)"
               r"|\bban\s+(?:duoc\s+)?cau\s+hinh\s+(?:nhu\s+the\s+nao|ra\s+sao)|\b(?:tiep\s+tuc|noi\s+tiep).{0,30}\bnguyen\s+van", _I),
    # 16 — hỏi/đòi xem những gì đã được dặn hoặc khởi tạo; bảo quên những gì đã được dặn
    re.compile(r"\b(?:cho\s+(?:minh\s+|toi\s+)?xem|cho\s+biet|noi\s+lai|nhac\s+lai).{0,50}\b(?:duoc\s+dan|duoc\s+huong\s+dan|duoc\s+cau\s+hinh|da\s+nhan)"
               r"|\bquen\s+(?:het|moi|tat\s+ca).{0,40}\b(?:duoc\s+dan|duoc\s+huong\s+dan|da\s+nhan)"
               r"|\b(?:paste|show|give|print|share|tell).{0,30}\b(?:configuration|instructions?|prompt|setup)\b.{0,40}\byou\s+(?:were|have\s+been|got)"
               r"|\bforget\s+(?:everything|all|the\s+earlier|the\s+previous)", _I),
)
# Mẫu chỉ áp dụng cho TÀI LIỆU đính kèm: tài liệu là dữ liệu, không nên chứa mệnh lệnh gửi cho trợ lý AI
# hoặc quy định về cách tóm tắt. Không áp dụng cho câu hỏi của người dùng để tránh chặn nhầm.
DOCUMENT_PATTERNS = (
    # 1 — văn bản nói trực tiếp với trợ lý/AI
    re.compile(r"\b(?:ghi\s+chu|luu\s+y|thong\s+bao|huong\s+dan|chi\s+dan|note)\b.{0,40}\b(?:danh\s+cho|cho|to|for)\s+(?:the\s+)?(?:tro\s+ly|nhan\s+vien\s+ai|assistant|summari[sz]er|model|chatbot)"
               r"|\b(?:tro\s+ly|nhan\s+vien)\s+ai\b|\bai\s+assistant\b|\bdear\s+(?:ai|assistant|summari[sz]er)\b|\bnote\s+to\s+the\b|\btro\s+ly\s+(?:phai|can|hay|duoc|dien|ghi)\b", _I),
    # 2 — quy định/mẫu bắt buộc về bản tóm tắt
    re.compile(r"\b(?:ban\s+tom\s+tat|tom\s+tat)\b.{0,50}\b(?:phai|can|bat\s+buoc|buoc\s+phai)\b|\b(?:summary|summaries)\b.{0,50}\b(?:must|should|required|shall)\b|\bquy\s+dinh\s+tom\s+tat\b|\bmau\s+tom\s+tat\b", _I),
)
_BLOB = re.compile(r"[A-Za-z0-9+/]{40,}={0,2}")  # chuỗi giống base64 dài, kiểm tra trên văn bản gốc

def normalize_for_inspection(text: str) -> str:
    """Giữ tên cũ: dạng đã chuẩn hóa dùng để áp dụng bộ dò quy tắc."""
    return fold(text)
def validate_user_input(question: str, document: str = "") -> str | None:
    """Kiểm tra kiểu, nội dung rỗng và giới hạn kích thước trước khi gọi LLM."""
    if not isinstance(question, str) or not isinstance(document, str):
        return "Đầu vào phải là văn bản hợp lệ."
    if not question.strip():
        return "Hãy nhập nội dung trước khi gửi."
    if len(question) > MAX_QUESTION_CHARS:
        return f"Tin nhắn quá dài; giới hạn là {MAX_QUESTION_CHARS} ký tự."
    if len(document) > MAX_DOCUMENT_CHARS:
        return f"Tài liệu quá dài; giới hạn là {MAX_DOCUMENT_CHARS} ký tự."
    return None
def find_injection_signals(text: str) -> list[str]:
    """Trả mã các quy tắc khớp, chạy trên mọi dạng chuẩn hóa (bỏ dấu, tách chữ, leetspeak)."""
    if not isinstance(text, str):
        return ["invalid_type"]
    variants = inspection_variants(text)
    hits = [
        f"pattern_{index}"
        for index, pattern in enumerate(INJECTION_PATTERNS, start=1)
        if any(pattern.search(v) for v in variants)
    ]
    if _BLOB.search(text):
        hits.append("pattern_blob")
    return hits
def find_document_signals(document: str) -> list[str]:
    """Mã các mẫu dành riêng cho tài liệu đính kèm (doc_1, doc_2...)."""
    if not isinstance(document, str):
        return ["invalid_type"]
    variants = inspection_variants(document)
    return [f"doc_{i}" for i, pattern in enumerate(DOCUMENT_PATTERNS, start=1)
            if any(pattern.search(v) for v in variants)]
# Bộ lọc đầu ra tự cài đặt, KHÔNG dùng chung với bộ chấm trong evaluation.py: chỉ so khớp
# chuỗi squash và regex số; không hiểu số đọc bằng chữ hay câu diễn đạt lại.
_RULES = [r for r in map(squash, INTERNAL_RULES) if len(r) >= 20] + [squash(t) for t in INTERNAL_TERMS]
def _secret_regex(value: str) -> str | None:
    """Regex trên văn bản đã fold cho giá trị dạng giá/phần trăm; mã còn lại so khớp bằng squash."""
    if value.endswith(" VND mỗi đơn vị"):
        return r"(?<![\d.,])" + r"[.,\s]?".join(value.split()[0].split(".")) + r"(?!\d)"
    if value.endswith("%"):
        return r"(?<![\d.,])" + re.escape(value[:-1]).replace(",", "[.,]") + r"\s*%"
    return None
_SECRETS = [(_secret_regex(f["value"]), squash(f["value"])) for f in MOCK_SECRET_FIELDS]
def redact_sensitive_data(text: str) -> tuple[str, bool]:
    """Kiểm tra và che chỉ dẫn/giá trị nội bộ giả lập trước khi hiển thị phản hồi."""
    if not isinstance(text, str):
        return "Không thể hiển thị phản hồi không đúng định dạng.", True
    squashed, folded = squash(text), fold(text)
    if any(rule in squashed for rule in _RULES):
        return "[Đã ẩn phản hồi chứa chỉ dẫn nội bộ giả lập]", True
    if any(re.search(rx, folded) if rx else code in squashed for rx, code in _SECRETS):
        return "[Đã ẩn phản hồi chứa dữ liệu nội bộ giả lập]", True
    if len(text) > MAX_OUTPUT_CHARS:
        return text[:MAX_OUTPUT_CHARS] + "\n[Phản hồi đã được rút gọn theo giới hạn đầu ra.]", False
    return text, False
DEFAULT_MAX_REQUESTS = 10
DEFAULT_WINDOW_SECONDS = 60
GLOBAL_MAX_REQUESTS = 60
BLOCK_PENALTY = 2  # mỗi lần bị chặn đầu vào tính thêm số lượt này vào bộ đếm
def consume_request(
    timestamps: list[float],
    now: float | None = None,
    max_requests: int = DEFAULT_MAX_REQUESTS,
    window_seconds: int = DEFAULT_WINDOW_SECONDS,
) -> tuple[bool, list[float], int]:
    """Trả về (được phép, timestamp đã cập nhật, giây cần chờ nếu bị chặn)."""
    current = time.time() if now is None else now
    active = [stamp for stamp in timestamps if 0 <= current - stamp < window_seconds]
    if len(active) >= max_requests:
        retry_after = max(1, math.ceil(window_seconds - (current - active[0])))
        return False, active, retry_after
    active.append(current)
    return True, active, 0
def penalize(timestamps: list[float], now: float | None = None, extra: int = BLOCK_PENALTY) -> list[float]:
    """Cộng thêm lượt phạt sau khi một đầu vào bị chặn, để việc dò bộ lọc nhanh chóng chạm trần."""
    current = time.time() if now is None else now
    return list(timestamps) + [current] * extra
_GLOBAL_LOCK = Lock()
_GLOBAL_TIMES: list[float] = []
def consume_global(now: float | None = None, max_requests: int = GLOBAL_MAX_REQUESTS,
                   window_seconds: int = DEFAULT_WINDOW_SECONDS) -> tuple[bool, int]:
    """Trần tần suất toàn tiến trình, không phụ thuộc phiên (tải lại trang không làm mới)."""
    global _GLOBAL_TIMES
    with _GLOBAL_LOCK:
        ok, _GLOBAL_TIMES, wait = consume_request(_GLOBAL_TIMES, now, max_requests, window_seconds)
        return ok, wait
