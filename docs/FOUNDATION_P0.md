# Nền tảng P0: phạm vi triển khai

> Cập nhật hiện tại: Kho tài liệu đối chiếu và KB/RAG đã gỡ khỏi ứng dụng. Các mục KB/RAG bên dưới là lịch sử thiết kế; không còn trang quản lý hoặc lệnh `kb-*`.

> Tài liệu này mô tả nền v12. Hiện tại dùng v13 với raw gzip ngoài DB,
> registry khung hình và router quota. Xem [đối chiếu hiện tại](ROADMAP_EXECUTION.md).

Phiên bản schema v12 bổ sung ba ưu tiên: provenance/raw/fingerprint,
bằng chứng media có cấu trúc, và KB/RAG/gate cùng công cụ đánh giá ngoại tuyến.
Không coi bộ kiểm thử mã nguồn là bằng chứng về độ chính xác nghiệp vụ.

## Các cơ chế đã có và được giữ

Trước v12 đã có `model`, `requested_model`, `prompt_version`, `prompt_hash`,
`input_hash`, snapshot đầu vào/cấu hình, SHA-256 tệp media, SHA-256 nội dung
ở `post_versions`, timestamp phiên âm và SQLite WAL. Hàng đợi AI đã có xử
lý 429 với Retry-After giới hạn số lần thử. v12 mở rộng những phần này.

Giữ người duyệt là trung tâm, ba trạng thái AI, lịch sử xác minh bất biến,
kiểm soát xung đột tab, đánh dấu phân tích lại khi dữ liệu thay đổi, worker
media tách tiến trình và sao lưu database trước migration.

## 1. Provenance và raw

`groq_assessments` giữ tên lịch sử để tương thích, thêm cột `provider`,
`served_provider`, `prompt_text`. Model yêu cầu/thực tế, prompt version/hash,
usage và snapshot đã có tiếp tục được lưu. Prompt mới là
`osint-verification-v2`. Không điền provider hay toàn bộ prompt lịch sử nếu
không có bằng chứng. `provider` là kết nối gateway; `served_provider` chỉ
có khi gateway báo tuyến upstream, không suy ra từ tên model.

`raw_observations` lưu JSON nhận được từ bộ đọc DOM trước bước parser làm
sạch, hoặc input tại ranh giới lưu trữ đối với nhập tệp/cập nhật nội bộ.
`kind` phân biệt hai nguồn này; không gọi projection đã chuẩn hóa là raw DOM.
Mỗi lần quan sát/cập nhật thêm một hàng với timestamp, post_key, crawl_run_id,
hash payload và phiên bản định dạng. Raw không tự mất khi xóa projection bài.
Không ghi cookie, API key hay toàn bộ lưu lượng trình duyệt vào raw.

Trigger chặn UPDATE/DELETE trực tiếp trên raw để tránh sửa vô ý. Đây là
append-only trong ứng dụng, không phải WORM/chữ ký số hay khả năng chống
người có quyền sửa toàn bộ database. Raw có thể chứa dữ liệu cá nhân;
quy trình xóa theo thời hạn/quyền riêng tư phải xử lý rõ cả raw, blob,
snapshot và backup. v12 chưa triển khai chính sách retention hoàn chỉnh
và không tuyên bố đáp ứng pháp luật chỉ nhờ cơ chế này.

Ảnh được lưu thêm theo hash vào `images/blobs/`. Manifest `media_blobs`
giữ đường dẫn cho từng media/hash; bằng chứng cũ mở bằng hash cũ. Raw JSON
không thay thế bytes media: chỉ bảo toàn được bytes đã thực sự tải về.
Các URL/tệp không từng tải được không thể phục hồi từ raw.

Dữ liệu trước migration không được dựng raw giả. `foundation backfill`
chỉ đánh chỉ mục hash/fingerprint từ nội dung/tệp hiện còn và lưu blob ảnh.
Không thể khôi phục ảnh đã bị ghi đè trước khi có blob archive.

## 2. Dấu vân tay và tính toàn vẹn

`content_fingerprints` giữ:

| Thuật toán | Ý nghĩa |
| --- | --- |
| content-sha256-v1 | Nội dung văn bản chính xác |
| normalized-sha256-v1 | Văn bản chuẩn hóa Unicode/chữ thường/khoảng trắng |
| simhash64-v1 | Ứng viên văn bản gần giống |
| file-sha256-v1 | Bytes tệp chính xác |
| phash64-dct-v1 | Ứng viên ảnh tái dùng sau đổi kích thước/nén |
| video-frame-phash64-v1 | Khung hình video lấy mẫu, có timestamp |
| audio-spectral64-v1 | Chữ ký phổ từng giây của WAV chuẩn hóa, thử nghiệm |

Không fingerprint text rỗng. Ảnh được lập chỉ mục khi lưu, audio/video sau
xử lý. Video được lấy tối đa 60 mẫu để đánh dấu ứng viên tái dùng, không
chứng minh toàn bộ video giống nhau. Fingerprint audio hiện là baseline
thử nghiệm, chưa thay thế Chromaprint hoặc bộ đối sánh acoustic đã được
đánh giá trên tập biến đổi codec/cắt ghép/tốc độ. Một đoạn phổ tương đồng
không đủ kết luận hai bản ghi là một; cần nghe lại.

Không gộp/xóa các bài khác URL chỉ vì nội dung giống nhau: phải giữ đường
phát hiện và nguồn đăng để phân tích lan truyền. `foundation matches`
trả ứng viên cùng thuật toán/khoảng cách/locator, có giới hạn và cờ truncated.
Đây chưa phải chỉ mục tìm kiếm gần đúng có khả năng mở rộng hàng triệu tệp.

`foundation verify-media` đọc lại SHA-256 tệp hiện hành và blob ảnh, phân
biệt ok/missing/corrupt/unknown_hash. Không sửa đè tệp làm bằng chứng.

## 3. Bằng chứng media

Kết quả mới có thể chứa `evidence[].media` và `claims[].media`:

```json
{
  "source_id": "frame_ocr:125",
  "quote": "Nghiên cứu có 200 người tham gia",
  "media": {
    "media_id": 18,
    "kind": "video_frame",
    "run_id": 9,
    "segment_id": 125,
    "frame_index": 4,
    "t_sec": 42.0,
    "end_sec": 42.0,
    "bbox": [0.1, 0.2, 0.8, 0.4],
    "coordinate_space": "display_normalized",
    "scope": "ocr_regions"
  }
}
```

Model chỉ chọn source/quote trong catalog. Backend đối chiếu trích dẫn và
tự gắn vị trí từ dữ liệu đã lưu; từ chối tọa độ/timestamp model tự đưa vào.
BBox là vùng OCR bao đoạn liên quan trong ảnh hiển thị sau xử lý EXIF,
chuẩn hóa [x1,y1,x2,y2] từ 0 đến 1. `frame_index` là chỉ số mẫu trích xuất,
không phải số thứ tự frame codec nguyên bản. Thời gian phiên âm là khoảng
segment chứa câu, chưa phải alignment từng từ. `scope` ghi rõ độ chi tiết.

OCR v3 lưu vùng phát hiện. OCR cũ không có vùng thì không bịa bbox; cần chạy
lại OCR. UI mở ảnh/bản ảnh theo hash, khung hình hoặc đoạn audio để xem lại.
Định vị đúng không có nghĩa nhận dạng chữ/lời nói hoặc nội dung sự kiện đúng.
Vision và phân tích cảnh/hành động vẫn chưa được triển khai trong v12.

## 4. KB và RAG đã gỡ

Chức năng KB/RAG không còn trong ứng dụng. Schema v15 gỡ các bảng `kb_*`
và chỉ mục FTS5; bản sao database trước migration giữ dữ liệu lịch sử.
Mã nhập, duyệt và truy hồi tài liệu đã được xóa. Các cờ cấu hình cũ luôn
bị vô hiệu hóa; lần phân tích mới không truy hồi tài liệu. Snapshot có
sẵn trong kết quả AI trước đây vẫn được giữ nguyên.

## 5. Gate

Gate `input-quality-v1` áp dụng cho hàng đợi và phân tích sau thu thập.
Nó bỏ qua văn bản dưới ba từ có chữ, không gán nhãn đúng/sai và không lọc
theo chủ đề, quan điểm hoặc danh tính. Cache hiện có tiếp tục tránh gọi
lại cùng đầu vào/cấu hình. Quyết định gate được lưu trong bảng sự kiện.

Phân tích thủ công vẫn là cách chủ động xem một trường hợp ngắn. Có thể
tắt gate hoặc RAG trong tùy chọn gửi dữ liệu của trang AI. Đây là gate
chất lượng tối thiểu, chưa phải bộ phân loại claim đã được hiệu chỉnh
recall; cần tập vàng để quyết định có nên thêm bộ lọc ngữ nghĩa.

## 6. Đánh giá và các lệnh

```powershell
.\.venv\Scripts\python.exe main.py foundation status
.\.venv\Scripts\python.exe main.py foundation backfill
.\.venv\Scripts\python.exe main.py foundation raw 1
.\.venv\Scripts\python.exe main.py foundation matches --post 1
.\.venv\Scripts\python.exe main.py foundation matches --media 1
.\.venv\Scripts\python.exe main.py foundation verify-media
.\.venv\Scripts\python.exe main.py foundation sample --count 200 --output data/evaluation/pending.jsonl
.\.venv\Scripts\python.exe main.py foundation score --gold data/evaluation/reviewed.jsonl --predictions data/evaluation/predictions.jsonl
```

Tập sample dùng bài thật, snapshot đầu vào, bỏ trùng văn bản chuẩn hóa,
không đưa dự đoán cũ cho người gán nhãn và không tự điền kết luận. Nếu thiếu
200 mẫu duy nhất thì manifest báo shortfall; không bù bằng mẫu tổng hợp.
Đầu vào bị cắt/che thông tin được ghi trong snapshot. Xem
[quy trình gán nhãn và đánh giá](EVALUATION_GUIDE.md).

## Phần chưa thuộc lần triển khai này

Không tuyên bố hoàn tất P1/P2: tải video Facebook, vision, diarization,
taxonomy xuyên tạc/severity/confidence có hiệu chỉnh, uy tín nguồn,
EXIF/C2PA, đồ thị lan truyền, cảnh báo, Postgres, ngân sách provider,
retention/xóa dữ liệu đầy đủ hoặc đo độ chính xác đã có ground truth.
