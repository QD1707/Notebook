GHI CHÚ CÁ NHÂN - BẢN NÂNG CẤP
================================

1. CÀI ĐẶT TRÊN MÁY WINDOWS (GIỮ NGUYÊN DỮ LIỆU CŨ)
- Tắt ứng dụng và máy chủ cũ; sao lưu toàn bộ thư mục notes-app, đặc biệt là data.
- Giải nén ZIP. Chép app.py, personal_api.py, requirements-personal.txt,
  test_upgrade.py và passenger_wsgi_upgrade.py vào thư mục notes-app cũ.
- Chép hai tệp trong static/ (index.html và personal.js) vào static/ của dự án.
- Không xóa data/, Dockerfile, Ghi-chu.bat hoặc passenger_wsgi.py hiện có.
  Không cần chép lại thư mục data; máy chủ tự tạo personal.sqlite3 trong data/.
- Mở PowerShell tại thư mục notes-app, chạy:
    python -m pip install -r requirements-personal.txt
    python app.py
- Mở Chrome/Edge: http://localhost:8000
  Không mở index.html bằng cách nhấp đúp. File HTML phải chạy qua máy chủ Python.
- Tài khoản tên/mật khẩu dùng được ngay, kể cả chưa cấu hình Google.
- Có thể chạy Ghi-chu.bat như trước nếu file đó khởi động app.py.
  Riêng thử đăng nhập Google nên mở bằng tab Chrome/Edge thông thường.

2. BẬT ĐĂNG NHẬP GOOGLE THẬT
- Vào https://console.cloud.google.com/ -> chọn hoặc tạo project.
- Trong Google Auth Platform, thiết lập Branding, Audience, Clients.
  Nếu ứng dụng External đang ở chế độ Testing, thêm tài khoản Gmail thử nghiệm
  trong danh sách Test users (nếu Google yêu cầu cho cấu hình của dự án).
- Tạo OAuth client loại Web application. Authorized JavaScript origins:
    http://localhost:8000
  Nếu dùng địa chỉ 127.0.0.1 hoặc port khác, thêm đúng origin tương ứng.
  Nếu dùng demo công khai, thêm https://TEN-MIEN-DEMO (không có đường dẫn).
- Sao chép Client ID dạng ...apps.googleusercontent.com, không dùng Client Secret.
- PowerShell:
    $env:GOOGLE_CLIENT_ID="DAN_CLIENT_ID_CUA_ANH_VAO_DAY"
    python app.py
  CMD:
    set "GOOGLE_CLIENT_ID=DAN_CLIENT_ID_CUA_ANH_VAO_DAY"
    python app.py
- Mở trang, chọn Đăng nhập / Đăng ký, chọn Google. Máy chủ xác minh ID token
  bằng google-auth (chữ ký, đối tượng nhận, hạn và nonce); không tin token tự giải mã.
  Tài khoản Google được nhận diện theo sub, không tự gộp theo email.
- Nếu muốn Google luôn có sau khi khởi động lại, đặt GOOGLE_CLIENT_ID trong biến
  môi trường hệ điều hành hoặc hosting. Dòng PowerShell trên chỉ có hiệu lực trong
  phiên PowerShell hiện tại. Không đưa Client Secret vào HTML.

3. THÙNG RÁC VÀ LƯU TRỮ
- Nút X trên ghi chú chuyển vào Thùng rác, không xóa nội dung ngay.
- Thùng rác có số lượng, tìm theo tiêu đề/nội dung, ngày xóa, xem chữ/nét vẽ,
  khôi phục, xóa vĩnh viễn từng ghi chú và dọn sạch toàn bộ có xác nhận.
- Không tự xóa sau 30 ngày; giữ tới khi người dùng quyết định xóa.
- Khi đăng nhập, ghi chú, nhóm, ảnh/video nhỏ, nét vẽ, cờ quan trọng,
  ngày/giờ nhắc, thứ tự, thùng rác được lưu riêng trong SQLite trên máy chủ.
- Chờ trạng thái "Đã lưu máy chủ" trước khi đóng demo. Nếu mất mạng,
  ứng dụng thử lưu bản nháp trong IndexedDB và gửi lại khi kết nối phục hồi.
  Bản nháp không phải là bản sao lưu đảm bảo nếu trình duyệt bị xóa đột ngột.
- Nếu tab khác đã sửa dữ liệu, nút trạng thái báo xung đột. Tải bản nháp trước
  khi chọn dữ liệu máy chủ hoặc chủ động ghi đè. Không đồng bộ cộng tác thời gian thực.
- Chế độ khách vẫn lưu trên trình duyệt (như bản cũ). Đăng nhập mới có lưu server.
- SQLite giới hạn mỗi yêu cầu lưu khoảng 25 MiB (tổng JSON gồm media), giới hạn
  video 3 MB/tệp từ code cũ vẫn còn. Không phù hợp lưu video lớn không giới hạn.
- Phiên đăng nhập tối đa 30 ngày; sau đó đăng nhập lại, dữ liệu không bị xóa.
- Dữ liệu riêng không bị lẫn giữa các tài khoản. Những ghi chú chủ động chia sẻ
  qua nhóm gia đình vẫn dùng cơ chế mã nhóm cũ; mã nhóm là bí mật truy cập chung.
  Nếu xóa ghi chú chia sẻ, dấu xóa được gửi nhóm; nội dung được giữ trong thùng
  rác của thiết bị/tài khoản đã có nội dung. Khôi phục có thể chia sẻ lại cho nhóm.
  Không dùng mã nhóm dễ đoán để chia sẻ nội dung nhạy cảm.

4. CHUYỂN DỮ LIỆU TỪ BẢN CŨ
- Đừng xóa dữ liệu trình duyệt hay đổi origin trước khi nhập dữ liệu.
- Đăng nhập tên/mật khẩu cũ trên cùng trình duyệt: nếu tài khoản chưa có trên server,
  ứng dụng đề nghị tạo tài khoản server và nhập ghi chú cũ nếu mật khẩu cũ khớp.
- Đăng nhập Google bằng đúng Google account trước đây: ứng dụng đề nghị nhập
  ghi chú đã lưu dưới mã Google cũ nếu tìm thấy.
- Muốn chuyển dữ liệu khách: sau khi đăng nhập, mở Tài khoản -> Nhập ghi chú khách.
- Bản cũ không bị xóa; dữ liệu trùng ID giữ phiên bản hiện có. Chỉ nhập một lần
  khi chuyển đổi để tránh đưa trở lại các ghi chú đã xóa vĩnh viễn sau này.
- Nếu tài khoản Google cũ từng có tên liên kết, ưu tiên đăng nhập Google trước,
  nhập dữ liệu rồi đặt thêm tên đăng nhập/mật khẩu trong Tài khoản.
- Cấu hình mã gia đình cũ của tài khoản không tự gắn sang tài khoản server;
  nhập lại mã nhóm trong giao diện Nhóm gia đình nếu cần.
- Không thể phục hồi ghi chú mà bản cũ đã xóa vĩnh viễn và không có sao lưu.

5. HOSTING DEMO / PASSENGER / DOCKER
- Nếu chạy bằng python app.py, không cần WSGI.
- Nếu hosting dùng Passenger, chưa có file passenger_wsgi.py gốc để kiểm tra.
  Bản này cung cấp passenger_wsgi_upgrade.py riêng; sao lưu file WSGI hiện tại,
  sau đó có thể thêm ở cuối passenger_wsgi.py dòng:
    from passenger_wsgi_upgrade import application
  Cài requirements-personal.txt trên đúng Python environment của hosting.
  Khởi động lại ứng dụng. Adapter này dành cho Linux/Passenger (file lock nhóm).
  Nếu file cũ có cấu hình đặc biệt, cần kiểm tra trước khi chuyển entrypoint.
- Đặt GOOGLE_CLIENT_ID và GHICHU_ORIGIN trên hosting, ví dụ:
    GHICHU_ORIGIN=https://TEN-MIEN-DEMO
  GHICHU_ORIGIN là origin công khai chính xác, không có đường dẫn.
- Demo công khai phải dùng HTTPS; triển khai sau reverse proxy thích hợp.
  Không bật CORS tùy tiện. app.py gốc là server phát triển, không phải production server.
- Bảo đảm thư mục data/ nằm trên ổ đĩa lưu bền vững và tài khoản chạy Python có
  quyền ghi. Nếu Docker, gắn volume tới data/ của dự án trong container. Nếu dịch vụ
  demo xóa filesystem khi restart/redeploy thì SQLite cũng mất nếu không có volume.
  Có thể đặt GHICHU_DB=/duong-dan-ben-vung/personal.sqlite3 nếu cần.
- Nếu Dockerfile cũ không cài requirements-personal.txt hoặc không COPY các file mới,
  bổ sung các lệnh phù hợp vào Dockerfile; file gốc không được gửi nên chưa sửa.
- Không đưa data/ lên Git công khai, không phục vụ data/ qua web. Sao lưu định kỳ
  personal.sqlite3 và families.json (tắt server trước khi sao chép SQLite).
- Chưa kiểm thử OAuth với Client ID thật, chưa triển khai vào hosting của anh.
  Chưa có tính năng quên mật khẩu qua email; đăng nhập Google vẫn hoạt động nếu
  người dùng có liên kết Google. Đây là bản nâng cấp demo, chưa audit bảo mật production.

6. KIỂM THỬ
    python test_upgrade.py
- Test sử dụng SQLite tạm, không chạm dữ liệu tài khoản thật.
- Đã chạy kiểm tra API đăng ký, mật khẩu sai, đăng nhập lại, phiên và logout,
  tài khoản cách ly, lưu/đọc thùng rác, xung đột revision, kiểm tra dữ liệu và CSRF.
- Kiểm tra Google dùng kết quả xác minh giả lập để kiểm tra nonce, nhận diện sub,
  liên kết tên đăng nhập; chưa xác thực qua mạng Google thật.
- Đã kiểm tra cú pháp JS/Python. Chromium trong môi trường kiểm thử chặn localhost,
  nên chưa kiểm thử trực tiếp toàn bộ giao diện; cần thử trên máy anh.

7. FILE GỐC
- app.py: giữ tất cả dòng gốc, chỉ chèn import + cài API mới trước main().
- static/index.html: giữ tất cả dòng gốc, thêm bootstrap, chuyển callback timer
  nhóm gia đình sang hàm an toàn mới, và nạp personal.js.
- Các hàm cũ được giữ nguyên văn bản, nhưng một số hành vi được thay bằng lớp
  bổ sung khi chạy (đăng nhập, lưu, xóa, đồng bộ và sao lưu).
