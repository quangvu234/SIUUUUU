# Luồng làm việc ContentLens

Ứng dụng chạy cục bộ để thu thập nội dung công khai, phân tích bằng AI và hỗ trợ người duyệt. Danh mục mã, hàm và dữ liệu ở [PROJECT_INVENTORY.md](PROJECT_INVENTORY.md).

## Thu thập và nhập dữ liệu

Nhập URL công khai hoặc từ khóa để tạo lượt thu thập. Playwright đọc DOM; Browser Use dùng model điều khiển trình duyệt riêng. Phạm vi có giới hạn bài, bình luận, phản hồi và OCR. Mỗi lượt lưu dữ liệu đã quan sát và trạng thái hoàn tất/gián đoạn; người dùng có thể dừng worker.

Có thể nhập CSV, JSON, JSONL hoặc SQLite. Nhập dữ liệu giữ provenance và metadata nguồn, không tự phân tích hoặc tạo kết luận duyệt. Các lần quan sát bổ sung nội dung và media; lịch sử bài và raw được giữ riêng.

## Media và bằng chứng

OCR lấy chữ và vùng chữ trong ảnh. Tác vụ âm thanh/video dùng faster-whisper trên CPU để phiên âm, lấy mẫu khung hình và OCR tùy chọn. Cần xử lý media trước để đưa nội dung trích xuất vào AI. Ảnh/video gốc chưa được gửi trực tiếp cho model vision. Khi crawl có thể bật trích văn bản video: tải nguồn native của đúng bài công khai, chờ phiên âm/OCR rồi mới chạy AI. Nguồn không tải được được ghi rõ trong độ bao phủ media. Chế độ Một bài viết chỉ thu thập permalink được nhập, bỏ bài được gợi ý.

Bằng chứng được đối chiếu với nội dung đã gửi. Khi nguồn có dữ liệu định vị, kết quả gắn media, mốc thời gian, khung hình hoặc bbox và cho phép mở/nghe lại. Định vị nguồn không tự xác nhận tính đúng sai của nội dung.

## Kết nối và model từng bước

Trong **Cấu hình AI**, tạo kết nối gồm tên, provider, Base URL, model và key riêng. Hỗ trợ 9Router, FreeLLMAPI và API tương thích OpenAI. Key được bảo vệ bằng DPAPI và không trả về trình duyệt.

Trong **Cấu hình từng bước**, gán kết nối cho bài viết, bình luận, hình ảnh, âm thanh/video, rồi **Lưu phân công**. Chọn **Theo cấu hình từng bước** khi chạy. Model nội dung chọn theo loại media: video/âm thanh → ảnh → văn bản. Bình luận là một lượt gọi riêng. Hàng đợi giữ ID và phiên bản từng cấu hình tại lúc bắt đầu.

## Phân tích và chạy bù theo lượt

Lần phân tích mới theo tiêu chí nội dung hiện hành đưa ra tóm tắt, phân tích tiêu đề/ngữ cảnh, phát hiện kèm bằng chứng, mức ưu tiên và trạng thái `ALERT`, `CONTEXT_REVIEW`, `NO_ALERT`. Đây là gợi ý để người duyệt đánh giá nội dung. Các hợp đồng AI cũ vẫn đọc được trong lịch sử.

Phân tích bình luận thống kê tích cực, tiêu cực, trung lập và chưa rõ trên các bình luận văn bản đã chọn. Kết quả ghi số đã đọc, chưa đọc và giới hạn thu thập. Lỗi bước bình luận không làm mất kết quả bài đã nhận.

Trong công cụ phân tích, mở **Theo lượt thu thập**, chọn lượt crawl hoặc toàn bộ dữ liệu. Mặc định chỉ xếp bài chưa có kết quả theo bộ tiêu chí hiện hành. Có thể bao gồm bài có nội dung đã thay đổi. Phạm vi dựa trên liên kết lượt thu thập và raw đã lưu, không suy đoán từ ngày đăng. Bài được xử lý ở nơi khác sẽ được kiểm tra lại và bỏ qua trước khi gọi model.

Hàng đợi hỗ trợ tạm dừng, tiếp tục và thử lại bài lỗi. Đổi phân công chỉ áp dụng cho lượt mới. Sửa kết nối được hàng đợi cũ tham chiếu yêu cầu tạo lượt mới để tránh đổi key/model trong cùng lượt.

## Người duyệt và báo cáo

Người dùng đọc nguồn và bằng chứng, chọn **Chính xác / Cần thêm bằng chứng / Không chính xác**. Đánh giá gắn với lần AI phân tích mới nhất và phiên bản nguồn, có lịch sử và kiểm tra xung đột giữa các tab. Chính xác/Không chính xác đưa cảnh báo khỏi hàng chờ; Cần thêm bằng chứng vẫn chờ duyệt. Lưu lại cùng đánh giá không tạo lịch sử trùng.

Dashboard và báo cáo dùng dữ liệu đã lưu; đọc hoặc xuất báo cáo không gọi model. Chức năng Xác minh khẳng định và kho tài liệu đối chiếu đã được gỡ. Các API ghi xác minh và KB trả 404.

## Lưu trữ và đánh giá chất lượng

Database hiện hành là `data/osint/osint.db`, schema v16 gồm 27 bảng. Migration tạo bản sao SQLite đầy đủ trước thay đổi. Các bảng của bộ chấm điểm luật, KB và xác minh khẳng định nằm trong bản sao trước migration; bài viết, bình luận, media, raw, kết quả AI và đánh giá cảnh báo tiếp tục được giữ trong database hiện hành. Phân tích ảnh/video độc lập được lưu trong `media_ai_analyses`.

Mỗi kết quả có snapshot đầu vào/cấu hình, model được yêu cầu và trả về, prompt, hash và token khi provider cung cấp. Cấu hình từng bước được ghi trong thông tin lần phân tích. Văn bản/fingerprint tương đồng hỗ trợ tìm nội dung tái sử dụng.

Công cụ foundation tạo tập chờ gán nhãn và đo precision/recall trên phần được người duyệt xác nhận. Chưa có sẵn tập vàng 200–500 mẫu đã gán nhãn; các mẫu chờ gán nhãn không được dùng để tuyên bố độ chính xác.
