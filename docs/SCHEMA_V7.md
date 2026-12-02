# Schema v7: nguồn dữ liệu và tính tái lập

Ứng dụng dùng SQLite, 18 bảng nghiệp vụ và hai view hiện hành. Schema được tạo bởi
`storage/schema.sql` và `storage/schema_v7.sql`; migration ở `storage/migration_v7.py`.

## Các bảng mới

| Bảng | Mục đích |
|---|---|
| `crawl_runs` | Mỗi lượt thu thập trực tiếp: cấu hình JSON, mã phiên bản scraper, thời điểm, trạng thái, lỗi và số liệu |
| `post_hits` | Mỗi lần một bài đã lưu được phát hiện qua một từ khóa/nguồn trong một lượt cào |
| `crawl_observations` | Mẫu số cho thống kê: gồm bài mới, bài cũ và bài bị bộ lọc loại; không lưu nội dung của bài bị loại |
| `labels` | Lịch sử nhãn độc lập với dự đoán: người gán, phiên bản tiêu chí, split, nguồn nhãn và phiên bản bài |
| `entities` | Số điện thoại, URL, tên miền, số tài khoản và định danh Zalo/Telegram đã chuẩn hóa |

`search_hits` vẫn ghi việc tìm thấy cá nhân/nhóm; cột `run_id` liên kết về lượt cào.
`posts.source_id` là nơi đăng được xác định cho bài; đường phát hiện nằm ở `post_hits`.
Một bài có thể có nhiều lần phát hiện và nhiều từ khóa, không cần nhân bản bản ghi `posts`.

## Nhật ký cào và provenance

`crawl_runs.config` giữ plan/nguồn, tùy chọn, schema version và SHA-256 rút gọn của mã
Python ứng dụng. Khi bật bộ lọc trước lưu, config còn giữ bộ rule/ngưỡng đã dùng để lọc.
Không ghi API key hoặc cookie vào cấu hình. Các trạng thái:

- `running`: đang chạy;
- `completed`: kết thúc không ghi nhận lỗi;
- `partial`: có lỗi nhưng đã thu được dữ liệu hoặc đã xử lý thành công một nguồn;
- `failed`: lỗi mà chưa có dữ liệu/nguồn thành công;
- `cancelled`: người dùng dừng;
- `interrupted`: tiến trình sở hữu đã thoát mà chưa khép lượt; phát hiện khi mở lại DB.

`posts_found` là số post_key khác nhau đã thấy trong lượt; `posts_saved` là số bài khác
nhau được lưu mới; `posts_filtered` là số bài khác nhau từng bị lọc. Một bài có thể có kết
quả khác nhau ở các truy vấn nên các số này không nhất thiết tạo thành một phép phân hoạch.
`comments_found` là số bình luận/reply mới được lưu, không phải số Facebook hiển thị.
`sources_completed`/`sources_failed` là số nguồn có kết quả cuối cùng tương ứng;
`errors` đếm sự kiện lỗi, kể cả bước bổ sung ảnh/bình luận.

Khóa chống trùng của `post_hits` là `(run_id, post_id, discovery_key)`, cả ba đều NOT NULL.
Nhờ vậy NULL ở `keyword_id`/`source_id` không làm lọt bản ghi trùng và lượt cào sau vẫn
ghi được lần phát hiện mới. `keyword_snapshot`, URL truy vấn và vị trí được giữ ngay cả
khi từ khóa bị xóa. Xóa từ khóa chỉ đưa FK về NULL, không xóa lịch sử.

Các luồng `posts`, `entity`, `search`, worker giao diện và `monitor` đều ghi lượt cào.
Lượt lồng nhau dùng chung run/context, không tạo một run mới cho mỗi bài.

## Lịch sử dự đoán và nhãn

`risk_assessments.id` là khóa chính. Mỗi bài có nhiều đánh giá; mỗi lần thực sự chấm lại
thì INSERT một dòng, không ghi đè dự đoán cũ. Lưu:

- `post_id`, `post_version_id`;
- điểm, mức, loại, rule kích hoạt, bằng chứng và giải thích;
- `model_name='rule_based'`, `model_version`, `ruleset_hash`, `assessed_at`;
- `config_snapshot`: toàn bộ rule, cấu hình, phiên bản engine/pipeline và hash phần cài đặt;
- `input_snapshot` lưu nội dung chuẩn hóa, OCR, đặc trưng, ngữ cảnh bình luận và `author_comments` đã xác nhận
  theo URL tài khoản tại thời điểm chấm điểm. Các bản đánh giá cũ tiếp tục giữ cấu hình và bằng chứng đã lưu.

`ruleset_hash` bao gồm cấu hình liên quan đến chấm điểm, mọi điều kiện rule và hash mã
matcher/scoring/tiền xử lý. Đổi rule, cờ ngữ cảnh cảnh báo hoặc phần cài đặt sẽ yêu cầu chấm lại.

Hai view tránh đếm trùng khi thống kê:

- `current_risk_assessments`: đánh giá có ID lớn nhất của mỗi bài; JOIN trạng thái duyệt từ nhãn;
- `current_labels`: nhãn mới nhất, ưu tiên nguồn thủ công hơn nhãn dataset.

Ứng dụng đọc các view này cho danh sách, KPI, CSV, thống kê tác giả và hiệu chỉnh ngưỡng.
JSONL `risk_assessments.jsonl` xuất toàn bộ lịch sử để đối chiếu.

`labels.label` nhận `scam`, `legit`, `uncertain`; NULL là sự kiện bỏ nhãn về chờ duyệt.
`origin` phân biệt `manual` và `dataset`. Các trạng thái giao diện cũ được ánh xạ:

| Giao diện | Nhãn |
|---|---|
| CONFIRMED_SCAM | scam |
| FALSE_POSITIVE | legit |
| NEEDS_INFO | uncertain |
| PENDING | NULL |

Chấm lại không sửa nhãn. Nhãn gắn với phiên bản nội dung; đánh giá định lượng bỏ qua
nhãn của nội dung đã thay đổi. Số tương tác thay đổi không làm nhãn mất hiệu lực.

`data_split` nhận `train`, `val`, `test` hoặc NULL. Khi gán lại nhãn, split cũ được giữ;
không cho chuyển một bài hoặc bản trùng chính xác đã biết sang split khác. Trước khi chia
tập nên phân tích toàn bộ dữ liệu để nhận diện bản trùng. Các bản gần giống vẫn cần người
nghiên cứu kiểm tra để tránh rò rỉ giữa train/test.

Chọn ngưỡng bằng tập `val`; không dùng `train`/`test` để tối ưu ngưỡng. Nếu chưa chia tập,
có thể hiệu chỉnh tham khảo trên mẫu chưa gán split, nhưng đó chưa phải đánh giá độc lập.
Precision/recall/F1 ở ngưỡng cố định được trả thêm theo từng split.

## Thực thể, tác giả, chất lượng

`entities` thuộc đúng một post hoặc comment; các unique index riêng cho mỗi loại owner
ngăn lặp `(owner, entity_type, value_norm)`. Index `(entity_type,value_norm)` phục vụ tìm
số điện thoại, tài khoản, tên miền dùng lại. Mỗi lần phân tích cập nhật bộ thực thể hiện tại;
JSON input_snapshot của dự đoán vẫn giữ dữ liệu đầu vào lịch sử.

Trích xuất dựa trên biểu thức chính quy: số tài khoản phải có nhãn STK/số tài khoản ở gần;
không xác minh chủ sở hữu số tài khoản hoặc tài khoản mạng xã hội. `value_raw`, nguồn
bằng chứng và phiên bản extractor được giữ cùng giá trị chuẩn hóa.

`posts.author_key` và `comments.author_key` dùng HMAC-SHA256, chuẩn hóa link profile và
link thành viên nhóm về cùng Facebook ID khi đọc được. Tên chỉ là fallback, không chứng
minh hai người cùng tên là một người. Khóa ngẫu nhiên của project nằm ở `data/.author-key`,
không nằm trong JSONL và được .gitignore loại trừ. Không thay/xóa khóa này nếu muốn giữ
định danh ổn định. Đây là định danh giả: bản xuất mặc định còn tên, URL và nội dung gốc,
vì vậy chưa phải dataset được ẩn danh hoàn toàn.

Các chỉ mục bổ sung: `comments(root_comment_key)`, `media(file_hash)`, `posts(author_key)`
và `comments(author_key)`. Unique của post_key/comment_key và CHECK owner của media vẫn áp dụng.

Độ đầy đủ bình luận nằm trong `posts.comments_collected`, `comments_requested`,
`comments_status`, `comments_last_scanned_at`. Các trạng thái chính: `not_requested`,
`partial`, `limit_reached`, `complete`, `unavailable`, `error`. Số đã lưu gồm reply;
giới hạn yêu cầu của collector tính theo bình luận gốc. Không coi đạt giới hạn là đã thu hết.

`is_available` là ba trạng thái: 1 = đã quan sát được bài, 0 = permalink báo không truy cập
được, NULL = chưa xác định. Bị yêu cầu đăng nhập, lỗi mạng hoặc không thấy bài trong feed
không chứng minh bài đã bị xóa. `availability_reason` và thời điểm kiểm tra giữ lý do.
`last_seen_at` vẫn là lần thu thập thực sự gần nhất.

Trigger tăng `posts.data_version` khi bài/bình luận/media thay đổi. `post_analysis.data_version`
giúp phát hiện thay đổi OCR riêng hoặc xóa bình luận, không giữ ngữ cảnh đã lỗi thời.

## Lệnh và API

```powershell
python main.py storage --runs
python main.py analyze history 1
python main.py analyze label 1 --label scam --labeler reviewer-1 --guideline-ver 1 --split val
python main.py analyze labels --split val --export labels.csv
python main.py analyze entities --type phone --value 0912345678
python main.py storage --check-availability --post "POST_KEY"
python main.py storage --export-jsonl
```

Giao diện `/analysis`: tab Nhật ký cào, tìm thực thể trong Nội dung tương tự; hộp duyệt bài
có người gán nhãn, phiên bản tiêu chí, split và nút xem lịch sử đánh giá.

- GET `/api/analysis/runs`
- GET `/api/analysis/history/<post_id>`
- GET `/api/analysis/labels?split=val`
- POST `/api/analysis/labels`
- GET `/api/analysis/entities?type=phone&value=...`

Các POST dùng token/Origin như phần API hiện có.

## Migration và dữ liệu cũ

Nâng v6 lên v7 tạo backup trước khi chuyển. Toàn bộ DDL/dữ liệu đổi trong một transaction,
kiểm tra FK trước commit, rollback nếu thất bại. Đánh giá v6 được giữ thành một dòng lịch sử;
kết quả duyệt được chuyển sang labels, nhãn dataset cũ cũng được chuyển sang nguồn dataset.
Giữ nguyên ID bài, nguồn, bình luận và nội dung gốc.

Snapshot của đánh giá chuyển từ v6 có `legacy=true`: cấu hình có sẵn lúc migration không
chứng minh đó là cấu hình lịch sử thực sự. Không bịa crawl_runs/post_hits cho dữ liệu cũ.
Lần chấm lại đầu tiên tạo snapshot v7 đầy đủ.

Backup là để phục hồi lỗi vận hành; hash nội dung và snapshot không phải chữ ký số hay
cơ chế chống người có quyền sửa đồng thời database và hash.

## Thu thập bình luận

Bộ đọc phiên bản 3 chọn “Tất cả bình luận” khi Facebook có menu lọc, cuộn tới cuối
vùng bình luận của bài và chờ các bản ghi mới xuất hiện. Các bản sao giao diện bị
ẩn không được đọc. Giới hạn vẫn tính theo bình luận gốc; phản hồi được lưu kèm luồng.
Bài đã quét bằng phiên bản cũ được thử đọc lại trong lần thu thập tiếp theo.

`posts.metadata.comment_scan_reason` ghi lý do khi chưa đọc đủ: thiếu permalink,
yêu cầu đăng nhập, bài không truy cập được hoặc không còn bình luận hiển thị.
API trả trường `comments_reason`; hộp chi tiết bài hiển thị lời giải thích tương ứng.
Số bình luận Facebook hiển thị có thể gồm phản hồi hoặc nội dung không được phép xem,
nên không coi việc hết bình luận đang hiển thị là đã thu đủ toàn bộ.
