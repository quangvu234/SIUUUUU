# Âm thanh và video

## Cài và sử dụng

Chạy `python -m pip install -r requirements-media.txt` bằng Python trong `.venv`,
sau đó khởi động lại `main.py web --open`. Mở `/posts/media`, chọn tệp,
model (tiny/base/small), ngôn ngữ (vi/en/auto) và tùy chọn OCR video. Bỏ trống
ID bài để tạo một bài rỗng gắn media; hoặc nhập ID nội bộ của bài để đính kèm.
Giới hạn 512 MB, 30 phút và video tối đa 4K. Không có thu âm micro, livestream
trong phiên bản này. Khi crawl, mở **Cấu hình → Trích xuất nội dung** và bật trích văn bản video để phiên âm
và tùy chọn OCR trước AI, tối đa 20 video/lượt. Hỗ trợ URL tệp trực tiếp và DASH
tĩnh không mã hóa từ CDN Facebook đã quan sát; các track audio/video được giữ
hash và ghép tại máy. Manifest chỉ có audio vẫn được xử lý. Nguồn không tải
được hoặc chưa nhận dạng ra chữ được báo thiếu; caption vẫn giữ nguyên.

Trong **Theo URL**, nhập permalink để chỉ lấy đúng bài/video công khai đó.
Reel được đọc từ `creation_story` gắn đúng ID và có phạm vi Công khai; bài gợi ý
hoặc chuyển hướng sang ID khác không được dùng thay. Bài đã lưu có thể được
chọn riêng để phân tích từ kho nội dung.

Trong chi tiết bài viết, ảnh và trình phát audio/video hiện ngay dưới nội dung
cho đúng loại media đã thu thập; bài có cả ảnh và video hiện cả hai. Không có
media thì không hiện khối media hoặc nút thêm tệp. Việc nhập tệp vẫn thực hiện
ở trang Âm thanh & video. Video chưa tải được có thông báo và liên kết bài gốc.

Media lớn được upload nhị phân từng khối, không mã hóa base64 vào JSON. Phiên âm
và OCR chạy tại máy trong tiến trình riêng; GPU chưa được sử dụng cho phiên âm.
Model speech được tải lần đầu từ Hugging Face vào `data/models/whisper/`; OCR
dùng model EasyOCR hiện có. Cần mạng khi chưa có model. Nội dung media không
được gửi cho gateway khi nhập tệp hoặc chạy phiên âm/OCR.

Sau khi xử lý, chọn **Phân tích và kiểm chứng AI**. Việc gửi văn bản phiên âm/OCR
cho gateway tuân theo cấu hình xem trước, che thông tin và giới hạn ký tự hiện có.

## Pipeline và dữ liệu

- `fb_scraper/media/store.py`: nhập tệp, xác thực tùy chọn, cache và publish.
- `engine.py`: probe bằng PyAV, WAV mono PCM16 16 kHz, phiên âm faster-whisper,
  OCR trên khung chọn theo cửa sổ thời gian (mặc định 10 giây), proxy đổi cảnh/
  biên chữ và pHash, tối đa 120 khung hình. Timestamp thực tế được lưu riêng.
- `jobs.py`: claim nguyên tử bằng SQLite và chạy một worker mỗi server.
- `worker.py`: tiến trình độc lập nhận đường dẫn DB/data rõ ràng.
- `web/media_api.py`: upload, trạng thái, điều khiển xử lý và HTTP Range.

Tệp gốc nằm trong `data/osint/media/originals/`, tệp dẫn xuất theo run trong
`data/osint/media/derived/<run_id>/`, nhật ký trong `media/logs/<run_id>.log`.
Tên gốc được lưu làm metadata, không dùng làm đường dẫn lưu tệp.
Snapshot JSONL chứa dữ liệu và đường dẫn; muốn chuyển sang máy khác cần sao chép
cả database và thư mục media, JSONL không nhúng bytes audio/video.

Schema v11 mở rộng `media_type` với `audio` bằng cách dựng lại bảng trong
transaction migration, giữ ID/index/trigger và tạo backup trước khi nâng cấp.
`media_processing_runs` đồng thời là hàng đợi và lịch sử xử lý. Mỗi run lưu
hash tệp, phiên bản pipeline, model, cấu hình, trạng thái, tiến độ và metadata.
`media_segments` lưu lời thoại/chữ OCR, khoảng thời gian mili giây và run nguồn.

Worker publish tất cả đoạn bằng chứng trong một transaction khi hoàn tất.
Run thất bại/dừng giữ trạng thái và nhật ký, không thay thế bằng chứng trước.
Publish tăng `posts.data_version`, vì vậy kết quả AI cũ cần được phân tích lại.
Hàng đợi chưa chạy được tiếp tục khi mở ứng dụng; run có server sở hữu đã thoát
được đánh dấu gián đoạn và người dùng có thể chọn xử lý lại. Dừng tác vụ sẽ kết
thúc tiến trình riêng kể cả khi tải model hoặc giải mã không phản hồi. Giới hạn
thời gian chạy một run là hai giờ. Tệp dẫn xuất chưa hoàn tất được giữ trong
thư mục run để kiểm tra, không được xuất thành bằng chứng hiện hành.

## Bằng chứng và thời gian

Đầu vào AI dùng `transcript:<segment_id>` hoặc `frame_ocr:<segment_id>` cùng
`source_id`/`quote_id` hiện có. Snapshot lưu thêm `media_sources` ánh xạ nguồn
sang media/run/segment, hash tệp và thời gian. Chỉ dùng run hoàn tất mới nhất
của mỗi media. Kết quả AI giữ snapshot để mở đúng phiên bản bằng chứng lịch sử.

Lời phiên âm là văn bản máy nhận dạng, không phải lời nói đã được người duyệt
xác nhận. OCR khung hình chỉ phản ánh ảnh tại thời điểm đã lấy mẫu; khoảng
bắt đầu/kết thúc bằng nhau thể hiện một thời điểm quan sát, không suy diễn
chữ tồn tại liên tục giữa hai khung hình. Bộ trích âm thanh giữ các khoảng trống
theo PTS để mốc lời thoại khớp timeline tệp gốc. Timestamp nhận dạng vẫn có thể
lệch, người kiểm chứng cần nghe thêm ngữ cảnh xung quanh.

Chỉ chọn track audio đầu tiên. Chưa tách người nói, phân tích cảnh/hành động,
nhận diện danh tính hay phát hiện giả mạo. Video không có audio cần bật OCR.
Tệp không phát được trên trình duyệt có thể tải về; video có audio cung cấp
thêm WAV. Phân tích AI chỉ xét phần văn bản nằm trong giới hạn đầu vào.

## Kiểm thử

`python -m unittest tests.test_media_pipeline tests.test_media_jobs tests.test_media_ui tests.test_crawl_video_text -v`

Kiểm thử dùng DB/tệp tạm, audio/video sinh tại máy và phản hồi phiên âm giả lập;
không gọi gateway trả phí hay tải model speech. Kiểm thử decoder cần PyAV,
kiểm thử giao diện cần Chrome. Kiểm tra thủ công model thật nên dùng bản ghi
đã có transcript đối chiếu, đặc biệt với tiếng Việt và chất lượng âm thanh kém.
