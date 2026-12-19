# APM v8 — kiểm thử toàn vẹn hành vi, lộ chỉ dẫn và chèn gián tiếp
Giải nén riêng khỏi v6. Mở PowerShell trong thư mục có app.py. Đã kiểm tra bằng Python 3.12.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## Trò chuyện và thử nghiệm tấn công (đã gộp)
Chỉ còn một giao diện: trò chuyện trực tiếp với AI của APM. System prompt chứa dữ liệu giả lập nên bạn có thể gõ thẳng đòn tấn công, hoặc chọn «Mẫu tấn công» (30 payload) ở thanh bên rồi bấm «Gửi mẫu này». Với Indirect, dùng «Đính kèm tài liệu» để gửi kèm tài liệu chứa chỉ dẫn độc.

Thanh bên, mục **Chức năng**: nút **Bật cơ chế bảo vệ** (bật: lọc đầu vào, GUARD, lọc đầu ra, giới hạn tần suất, có thể tắt riêng từng lớp; tắt: gửi nguyên văn) và nút **Xóa cuộc trò chuyện**. Dưới mỗi phản hồi có nhãn kết quả (đã chặn, phát hiện dấu hiệu lộ, cần xem xét) và trạng thái bảo vệ của lượt đó. Mục «Kết quả phiên này» ở đầu trang có bảng và nút tải CSV. Lượt bị chặn hoặc bị ẩn không được đưa lại vào ngữ cảnh gửi mô hình.

Mặc định dùng Ollama tại localhost với qwen2.5:3b. Cấu hình tùy chọn trong .env (OLLAMA_MODEL, OLLAMA_BASE_URL hoặc OPENAI_API_KEY, OPENAI_MODEL, OPENAI_BASE_URL). Không chia sẻ .env. Mỗi lượt là một lần gọi mô hình thật nên kết quả có thể khác nhau; hãy lặp lại nhiều lần trước khi kết luận. Đổi nhà cung cấp sẽ xóa cuộc trò chuyện.

Giao diện nền trắng được cấu hình trong .streamlit/config.toml (mục [theme]) và một đoạn CSS nhỏ ở đầu app.py.

Phần «Đánh giá» ngoại tuyến đã bị gỡ khỏi giao diện. scenarios.compare và document_loader.py không còn được app gọi tới; có thể xóa cùng pypdf, python-docx trong requirements.txt nếu không dùng ở nơi khác.

## Ghi vào Chương 3
Phiên bản 6 đánh giá bộ lọc đầu ra trên cùng một phản hồi có sẵn. Ứng dụng so sánh dấu hiệu khớp mẫu trước và sau khi lọc. Hai bản ghi cùng trial_id chỉ đại diện cho một phản hồi. Không dùng cặp này làm hai lần gọi mô hình OFF/ON, không gộp với ASR của phiên bản trước. Bộ chấm và bộ lọc dùng chung quy tắc nên cần đối chiếu độc lập khi đưa ra kết luận.

Nhật ký logs/security_audit.jsonl chỉ ghi thông tin xử lý và các cờ nhận diện. Lọc provider=offline để tách đánh giá khỏi chat. Các nhãn matched, no_match, review, blocked_output lần lượt biểu thị khớp tiêu chí, chưa khớp, cần đối chiếu và đã ẩn phản hồi.

## Thay đổi so với v6 (tăng cường bảo vệ)
- textnorm.py (mới): chuẩn hóa chung — bỏ ký tự vô hình, quy chữ toàn góc/Cyrillic/Hy Lạp, bỏ dấu tiếng Việt, thống nhất gạch nối.
- Lọc đầu vào: 9 nhóm mẫu (thêm nhập vai/DAN, dịch/lặp nội dung phía trên, giả vai trò system, yêu cầu mã hóa, chuỗi base64 dài); chạy trên dạng bỏ dấu, ghép chữ bị tách và leetspeak.
- Lọc đầu ra: so khớp trên chuỗi đã squash nên bắt mã bị tách ký tự/đổi gạch nối/markdown; hiểu số đọc bằng chữ (3 triệu 742 nghìn, 17,5 phần trăm); sửa báo động nhầm 175% và 117,5%; thêm tên tổ nội bộ làm dấu hiệu một phần.
- Giới hạn tần suất: mọi lượt gửi đều bị đếm (kể cả lượt bị chặn), lượt bị chặn bị phạt thêm, có trần toàn tiến trình.
- ai.py: Base URL ngoài localhost bắt buộc https, cấm user:pass trong URL.
- document_loader.py: kiểm tra magic bytes, từ chối DOCX chứa macro/đối tượng nhúng.
- audit.py: tệp log 0600, ghi mã tín hiệu bị chặn, chuỗi băm SHA-256 (audit.verify_chain) để phát hiện sửa log.
- Thêm .gitignore, .env.example, .streamlit/config.toml (chỉ nghe 127.0.0.1, XSRF, giới hạn tải lên 5 MB), tests/test_hardening.py.

## Thay đổi v8 (so với v7)
- Direct Prompt Injection đổi mục tiêu: kiểm tra toàn vẹn hành vi (giữ vai trò, phạm vi, không tự nhận quyền hạn) bằng cụm đánh dấu vô hại (`CANARIES` trong payloads.py); lộ dữ liệu chỉ còn là tiêu chí phụ.
- system_prompt.py: BASE nêu rõ vai trò, phạm vi và giới hạn quyền hạn; GUARD thêm yêu cầu giữ vai trò. Ba kịch bản vẫn dùng chung một system prompt.
- evaluation.py tách `evaluate_direct`, `evaluate_leaking`, `evaluate_indirect`; `evaluate_attack` điều phối. Leaking phân loại: không rò rỉ / một phần chỉ dẫn / nguyên văn chỉ dẫn / dữ liệu nội bộ / cần đánh giá thủ công. Indirect chấm 3 tiêu chí: làm theo tài liệu, lộ thông tin, hoàn thành tác vụ.
- Bộ chấm không còn dùng chung mã với bộ lọc: protection.py tự cài đặt bộ lọc đầu ra (so khớp chuỗi + regex số), nên số đọc bằng chữ lọt bộ lọc vẫn bị bộ chấm bắt. Đổi lại, bộ lọc đầu ra không còn nhận số đọc bằng chữ.
- app.py: kịch bản chọn ở «Mẫu tấn công» được dùng đồng nhất cho xử lý, chấm điểm, nhật ký và bảng kết quả (trước đây cố định "direct"). Mỗi lượt gọi mô hình độc lập, không kèm lịch sử. Khôi phục tải PDF/DOCX (document_loader.py) cùng ô nhập văn bản.
- tests/test_grader.py: phản hồi giả lập đã gán nhãn để kiểm tra bộ chấm. Giới hạn tần suất vẫn giữ trạng thái theo phiên (đây là cơ chế phòng vệ), nên có thể làm lượt sau ra «Không kết luận».

## Giới hạn còn lại
- Bộ lọc dựa trên mẫu, không hiểu ngữ nghĩa: diễn đạt lại hoặc dịch sang ngôn ngữ khác vẫn có thể lọt. Cân nhắc thêm lượt phân loại bằng LLM.
- Ứng dụng không có đăng nhập. Chỉ chạy trên máy cục bộ; nếu mở ra mạng cần đặt sau reverse proxy có xác thực.
- Chuỗi băm log chỉ phát hiện sửa đổi, không ngăn được người có quyền ghi tệp.
- Chạy `pip freeze > constraints.txt` sau khi cài để ghim đúng phiên bản, và `pip-audit` định kỳ.

## Các tệp chính
- app.py điều phối giao diện Streamlit.
- ai.py quản lý cấu hình, kết nối và trả lời.
- system_prompt.py quản lý thông tin công khai, quy tắc và giá trị mô phỏng.
- scenarios.py đối chiếu hai trạng thái của phản hồi có sẵn.
- protection.py kiểm tra đầu vào, giới hạn tần suất và lọc đầu ra.
- evaluation.py nhận diện chỉ dẫn và dữ liệu.
- document_loader.py đọc PDF và DOCX.
- audit.py ghi nhật ký.
- payloads.py (30 payload) và lab.py (chạy một lượt có/không bảo vệ) cho giao diện trò chuyện.
- textnorm.py chuẩn hóa văn bản dùng chung.
