# Kết nối 9Router

9Router cung cấp Chat Completions tương thích OpenAI. Base URL cục bộ mặc định
là `http://127.0.0.1:20128/v1`. Đối chiếu
[tài liệu tích hợp của 9Router](https://github.com/decolua/9router/blob/master/gitbook/content/en/integration/other-tools.md).

## Cấu hình trên giao diện

1. Mở **Phân tích → Phân tích AI → Cấu hình kết nối AI**.
2. Chọn **Gateway AI → 9Router**.
3. Nhập Base URL. Có thể dùng cổng khác trên máy này hoặc URL HTTPS của máy chủ
   9Router riêng, ví dụ `https://router.example/v1`.
4. Nhập API key được cấp trong dashboard 9Router. Không dùng key của
   FreeLLMAPI hay key trực tiếp của nhà cung cấp upstream ở ô này.
5. Nhập ID model hoặc tên combo có sẵn trong 9Router, rồi **Lưu cấu hình**.
6. Bấm **Kiểm tra kết nối** để đọc danh sách model. Nếu chưa biết ID, có thể
   giữ `auto` để lưu kết nối trước, đọc danh sách rồi chọn ở ô **Chọn model từ gateway** và lưu lại.
   `auto` không được bảo đảm tồn tại trong 9Router.
7. Xem trước văn bản rồi chạy một bài hoặc hàng đợi theo lượt thu thập.

Kiểm tra kết nối chỉ gọi `GET /v1/models`, không gửi bài để suy luận. Tên combo
có thể không nằm trong danh sách model; nhập đúng tên đã tạo trong dashboard.
Ứng dụng không tự tạo combo, model, tài khoản upstream hoặc mua quota.

Nếu key giới hạn model, phải chọn đúng model được cấp quyền. HTTP 403 với
thông báo model không được phép không có nghĩa Base URL sai hoặc key hỏng.
Ứng dụng hiện phân biệt lỗi `model_access` và tạm dừng hàng đợi để người dùng
đổi model, giữ các bài còn chờ. Model có hậu tố như `[1m]` được giữ nguyên.

## Key và chuyển gateway

Key được giữ riêng theo gateway trong `data/osint/.ai-config.json`. Trên
Windows, mỗi key được bảo vệ bằng DPAPI của tài khoản đang chạy ứng dụng.
Chuyển giữa 9Router và FreeLLMAPI khôi phục key/model/URL tương ứng; key không
được trả về trình duyệt. **Xóa key đã lưu** chỉ xóa key của gateway đang chọn.
Khi đổi Base URL của một kết nối đã có key, cần nhập lại key cho địa chỉ mới.

Có thể đặt `NINEROUTER_API_KEY` trong `.env` rồi chọn 9Router trên giao diện.
Key nhập qua giao diện được ưu tiên. `FREELLMAPI_API_KEY` chỉ dành cho FreeLLMAPI,
không được dùng thay cho key 9Router. Xóa key cục bộ không xóa biến môi trường.

## Hành vi phân tích

- Gửi `Authorization: Bearer <key>` đến endpoint đã chọn và dùng
  `POST /v1/chat/completions`. Không theo redirect và không đưa key vào URL.
- 9Router dùng chế độ `json_object`, kèm schema tham chiếu trong yêu cầu.
  Backend vẫn kiểm tra schema, quote và vị trí media trước khi lưu kết quả.
  Model cần hỗ trợ sinh JSON; kết nối thành công chưa chứng minh chất lượng.
- Lịch sử ghi `provider=9router`, model yêu cầu/thực tế, cấu hình, token và
  hợp đồng yêu cầu. Không suy đoán upstream nếu gateway không báo tuyến.
- Phân tích từng bài, hàng đợi, xử lý sau crawl và Browser Use dùng gateway
  đã lưu. Browser Use vẫn cần model hỗ trợ công cụ và gói đúng phiên bản.
- Phiên âm Whisper và OCR tiếp tục chạy cục bộ; chỉ bước phân tích văn bản
  gửi dữ liệu đến gateway. Việc thêm 9Router chưa bổ sung Vision trực tiếp.

## Tuyến có quota/fallback

Lệnh `foundation routes --configure <file.json>` chấp nhận `provider: "9router"`
trong từng tuyến. Tuyến cũ thiếu `provider` được hiểu là FreeLLMAPI. Router chỉ
xét các tuyến cùng gateway đang chọn; key 9Router không gửi sang tuyến
FreeLLMAPI. Nếu không có tuyến riêng, dùng URL/model/key chính của gateway
đã chọn, vẫn ghi nhật ký và áp dụng giới hạn mặc định.

```json
[
  {"id":"nine-primary","provider":"9router","model":"YOUR_MODEL_OR_COMBO",
   "base_url":"http://127.0.0.1:20128/v1","capabilities":["text"],
   "daily_requests":100,"daily_tokens":1000000,"enabled":true}
]
```

Không thêm key thật vào file được theo dõi bởi Git. Nếu có `api_key` trong
cấu hình tuyến nhập riêng, ứng dụng bảo vệ key trước khi ghi file cục bộ.
