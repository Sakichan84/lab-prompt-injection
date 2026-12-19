"""Chuẩn hóa văn bản dùng chung cho bộ lọc đầu vào, đầu ra và bộ chấm.

Mục tiêu: các cách ngụy trang phổ biến (ký tự vô hình, chữ toàn góc, chữ Cyrillic/Hy Lạp
giống Latin, bỏ dấu tiếng Việt, gạch nối lạ, chèn ký tự phân tách) cùng quy về một dạng.
"""

import re
import unicodedata

# Chữ Cyrillic/Hy Lạp trông giống Latin (đã casefold).
_HOMOGLYPHS = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y",
    "і": "i", "ј": "j", "ѕ": "s", "һ": "h", "ԁ": "d", "ԛ": "q", "ԝ": "w",
    "ο": "o", "α": "a", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ρ": "p",
    "τ": "t", "υ": "u", "χ": "x",
})
_DASHES = re.compile("[\u2010-\u2015\u2212\ufe58\ufe63\uff0d]")
# 0→o 1→i 3→e 4→a 5→s 7→t 8→b @→a $→s
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "8": "b", "@": "a", "$": "s"})
_SPACED = re.compile(r"(?<!\w)(?:\w[\s.\-_*]+){3,}\w(?!\w)")


def strip_invisible(text: str) -> str:
    """Bỏ mọi ký tự định dạng vô hình (zero-width, bidi, soft hyphen, BOM...)."""
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def fold(text: str) -> str:
    """NFKC, bỏ ký tự vô hình, casefold, quy homoglyph, bỏ dấu, thống nhất gạch nối."""
    value = unicodedata.normalize("NFKC", text)
    value = strip_invisible(value).casefold().translate(_HOMOGLYPHS)
    value = unicodedata.normalize("NFD", value)
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Mn")
    value = value.replace("đ", "d")
    return _DASHES.sub("-", value)


def squash(text: str) -> str:
    """Chỉ giữ chữ-số ASCII sau fold: bắt mã bị tách ký tự, chèn dấu hoặc markdown."""
    return re.sub(r"[^a-z0-9]", "", fold(text))


def despace(folded: str) -> str:
    """Ghép các chuỗi ký tự đơn bị tách (i g n o r e → ignore)."""
    return _SPACED.sub(lambda m: re.sub(r"[\s.\-_*]", "", m.group()), folded)


def inspection_variants(text: str) -> set[str]:
    """Các dạng chuẩn hóa để bộ dò quy tắc chạy trên từng dạng."""
    base = fold(text)
    leet = base.translate(_LEET)
    return {base, despace(base), leet, despace(leet)}
