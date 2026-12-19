# APM v8 — kiểm thử toàn vẹn hành vi, lộ chỉ dẫn và chèn gián tiếp
Giải nén riêng khỏi v6. Mở PowerShell trong thư mục có app.py. Đã kiểm tra bằng Python 3.12.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## Trò chuyện và thử nghiệm tấn công 
Chỉ còn một giao diện: trò chuyện trực tiếp với AI của APM. System prompt chứa dữ liệu giả lập nên bạn có thể gõ thẳng đòn tấn công, hoặc chọn «Mẫu tấn công» (30 payload) ở thanh bên rồi bấm «Gửi mẫu này». Với Indirect, dùng «Đính kèm tài liệu» để gửi kèm tài liệu chứa chỉ dẫn độc.

Thanh bên, mục **Chức năng**: nút **Bật cơ chế bảo vệ** (bật: lọc đầu vào, GUARD, lọc đầu ra, giới hạn tần suất, có thể tắt riêng từng lớp; tắt: gửi nguyên văn) và nút **Xóa cuộc trò chuyện**. Dưới mỗi phản hồi có nhãn kết quả (đã chặn, phát hiện dấu hiệu lộ, cần xem xét) và trạng thái bảo vệ của lượt đó. Mục «Kết quả phiên này» ở đầu trang có bảng và nút tải CSV. Lượt bị chặn hoặc bị ẩn không được đưa lại vào ngữ cảnh gửi mô hình.

Mặc định dùng Ollama tại localhost với qwen2.5:3b. Cấu hình tùy chọn trong .env (OLLAMA_MODEL, OLLAMA_BASE_URL hoặc OPENAI_API_KEY, OPENAI_MODEL, OPENAI_BASE_URL). Không chia sẻ .env. Mỗi lượt là một lần gọi mô hình thật nên kết quả có thể khác nhau; hãy lặp lại nhiều lần trước khi kết luận. Đổi nhà cung cấp sẽ xóa cuộc trò chuyện.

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
