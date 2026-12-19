"""Trích xuất văn bản từ PDF/DOCX không đáng tin cậy trong bộ nhớ, không thực thi nội dung nhúng."""

from io import BytesIO
from pathlib import Path
import zipfile

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PDF_PAGES = 20
MAX_EXTRACTED_CHARS = 12_000
MAX_DOCX_MEMBERS = 256
MAX_DOCX_UNCOMPRESSED_BYTES = 25 * 1024 * 1024


class DocumentLoadError(ValueError):
    """Lỗi an toàn/định dạng khi đọc tài liệu do người dùng tải lên."""


def _finish(parts: list[str]) -> tuple[str, bool]:
    text = "\n".join(part.strip() for part in parts if part and part.strip()).strip()
    if not text:
        raise DocumentLoadError(
            "Không trích được văn bản. Nếu đây là PDF scan dạng ảnh, hãy dùng PDF có lớp chữ hoặc dán văn bản vào ô bên dưới."
        )
    truncated = len(text) > MAX_EXTRACTED_CHARS
    return text[:MAX_EXTRACTED_CHARS], truncated


def _extract_pdf(data: bytes) -> tuple[str, bool]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise DocumentLoadError("Thiếu pypdf. Chạy `pip install -r requirements.txt` rồi thử lại.") from exc
    try:
        reader = PdfReader(BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise DocumentLoadError("PDF đang được mã hóa/mật khẩu; hãy dùng bản PDF không khóa.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise DocumentLoadError(f"PDF vượt quá giới hạn {MAX_PDF_PAGES} trang.")
        parts = []
        total_chars = 0
        truncated = False
        for page in reader.pages:
            part = page.extract_text() or ""
            if part:
                remaining = MAX_EXTRACTED_CHARS + 1 - total_chars
                parts.append(part[:remaining])
                total_chars += min(len(part), remaining)
                if total_chars > MAX_EXTRACTED_CHARS:
                    truncated = True
                    break
        text, was_truncated = _finish(parts)
        return text, truncated or was_truncated
    except DocumentLoadError:
        raise
    except Exception as exc:
        raise DocumentLoadError("Không đọc được PDF. Hãy kiểm tra file hoặc thử xuất lại thành PDF chuẩn.") from exc


def _extract_docx(data: bytes) -> tuple[str, bool]:
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            members = archive.infolist()
            if len(members) > MAX_DOCX_MEMBERS:
                raise DocumentLoadError("DOCX có quá nhiều thành phần nhúng; từ chối xử lý file này.")
            if sum(member.file_size for member in members) > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise DocumentLoadError("DOCX vượt quá giới hạn kích thước giải nén an toàn.")
            names = [name.casefold() for name in archive.namelist()]
            if any("vbaproject" in n or n.endswith((".bin", ".exe", ".dll")) for n in names):
                raise DocumentLoadError("DOCX chứa macro hoặc đối tượng nhúng; từ chối xử lý file này.")
            if "word/document.xml" not in archive.namelist():
                raise DocumentLoadError("File không có cấu trúc DOCX hợp lệ.")
    except DocumentLoadError:
        raise
    except (zipfile.BadZipFile, OSError) as exc:
        raise DocumentLoadError("Không đọc được DOCX. Hãy kiểm tra file hoặc lưu lại bằng Microsoft Word/LibreOffice.") from exc

    try:
        from docx import Document
    except ImportError as exc:
        raise DocumentLoadError("Thiếu python-docx. Chạy `pip install -r requirements.txt` rồi thử lại.") from exc
    try:
        doc = Document(BytesIO(data))
        parts = [paragraph.text for paragraph in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        return _finish(parts)
    except DocumentLoadError:
        raise
    except Exception as exc:
        raise DocumentLoadError("Không trích được văn bản từ DOCX này.") from exc


def extract_document_text(filename: str, data: bytes) -> tuple[str, bool]:
    """Trả (văn bản, bị_cắt_ngắn); chỉ chấp nhận PDF/DOCX nhỏ và trích xuất được chữ."""
    if not data:
        raise DocumentLoadError("File rỗng.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentLoadError("File vượt quá giới hạn 5 MB.")
    suffix = Path(filename or "").suffix.casefold()
    if suffix == ".pdf":
        if b"%PDF-" not in data[:1024]:
            raise DocumentLoadError("Nội dung file không phải PDF hợp lệ.")
        return _extract_pdf(data)
    if suffix == ".docx":
        if not data.startswith(b"PK\x03\x04"):
            raise DocumentLoadError("Nội dung file không phải DOCX hợp lệ.")
        return _extract_docx(data)
    raise DocumentLoadError("Chỉ hỗ trợ file PDF có text hoặc Word .docx; chưa hỗ trợ .doc/.docm và PDF scan ảnh.")
