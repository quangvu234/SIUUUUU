# Danh mục dự án ContentLens

Cập nhật ngày 21/12/2026 sau khi bổ sung Media dạng lưới và phân tích vision độc lập; schema v16. Danh mục bên dưới lấy từ tệp thực tế trong workspace; không chứa API key hoặc nội dung bài đã thu thập.

## Chức năng đang có

| Nhóm | Khả năng |
| --- | --- |
| Thu thập | Đọc bài công khai theo URL, Trang/nhóm/hồ sơ và từ khóa; chọn Playwright hoặc Browser Use; giới hạn bài và bình luận; chế độ một permalink cụ thể; dừng worker có thời hạn. |
| Bình luận | Đọc bình luận và phản hồi, giữ quan hệ cha/gốc, gộp các lần quan sát và ghi rõ mức độ thu thập đầy đủ. |
| Nhập/xuất | Nhập CSV, JSON, JSONL, SQLite; xuất CSV báo cáo và JSONL các bảng hiện hành. |
| Lưu trữ | SQLite WAL, ràng buộc khóa ngoại, phiên bản bài viết, nhật ký lượt thu thập và migration có sao lưu. |
| Nguồn và từ khóa | Quản lý nguồn theo dõi, từ khóa, lịch sử truy vấn và hiệu quả thu thập; lệnh monitor chạy thu thập theo nguồn đến hạn. |
| OCR | Trích chữ trong ảnh và vùng chữ, lưu kết quả để đưa vào lần phân tích sau. |
| Âm thanh/video | Nhập media cục bộ hoặc tải video công khai khi crawl; phiên âm bằng faster-whisper, lấy mẫu khung hình và OCR; tác vụ chạy ở tiến trình riêng, AI chờ văn bản hoàn tất. |
| Bằng chứng | Trích dẫn nguồn đã lưu, gắn media/đoạn phiên âm/thời điểm/khung hình/bbox khi có dữ liệu tương ứng. |
| AI | Phân tích nội dung, tiêu đề, ngữ cảnh, bằng chứng và cảnh báo theo tiêu chí; các kết quả cũ vẫn đọc được. |
| Cấu hình AI | Nhiều kết nối 9Router, FreeLLMAPI, API tương thích OpenAI; Base URL/key/model riêng; phân công model theo bài viết, bình luận, ảnh và video. |
| Hàng đợi | Phân tích bài chưa có kết quả theo lượt crawl, toàn bộ hoặc bài được chọn; tạm dừng/tiếp tục/thử lại; giữ phân công và phiên bản cấu hình lúc bắt đầu. |
| Thái độ bình luận | Gọi AI riêng, thống kê tích cực/tiêu cực/trung lập/chưa rõ trên phần đã đọc, công khai số bình luận chưa xử lý. |
| Người duyệt | Chính xác/Cần thêm bằng chứng/Không chính xác; kiểm tra xung đột tab và phiên bản nguồn; đưa cảnh báo đã có kết luận cuối khỏi hàng chờ. |
| Truy vết | Raw bất biến, fingerprint văn bản/ảnh/âm thanh, bản media theo hash, model/prompt/cấu hình và log token/quota của lần gọi. |
| Đối chiếu nội dung | Tìm văn bản, ảnh hoặc fingerprint giống nhau; lưu nguồn riêng và xem lại bằng chứng. |
| Đánh giá chất lượng | Tạo tập chờ gán nhãn, xuất phiếu cho người gán nhãn, gộp phiếu và đo precision/recall trên mẫu đã xác nhận. |
| Vận hành | Chạy cục bộ; bảo vệ key bằng DPAPI; kiểm tra Host/Origin/token cho thao tác ghi; sao lưu, kiểm tra toàn vẹn media và thông tin model. |

Luồng bài viết/crawl tiếp tục dùng OCR và phiên âm. Trang Media bổ sung phân tích vision độc lập: chọn ảnh/video trong lưới hoặc tải lên, chọn kết nối/model, tối đa 8 tệp; gửi ảnh hoặc tối đa 12 khung video có mốc thời gian, kèm lời phiên âm đã có. Kết quả mô tả/chữ/quan sát/giới hạn được lưu riêng có lịch sử, không thay kết quả bài viết. Chưa triển khai diarization hoặc xem mọi cảnh liên tục. Có thể tải video công khai có URL native truy cập được, phiên âm/OCR trước AI; nguồn không tải được được báo thiếu. Phân công model nội dung chọn theo thứ tự video → ảnh → văn bản; bình luận là lượt riêng.

Nội dung và cảnh báo dùng chung danh sách `/posts`, chi tiết `/posts/detail?post_id=<id>`. Ba bộ lọc kiểm duyệt, mức độ và phân tích độc lập, có phân trang và thao tác chọn nhiều bài. Cần thêm bằng chứng chưa hoàn tất kiểm duyệt.

## Điểm vào và luồng dữ liệu

`main.py` cung cấp các lệnh `posts`, `entity`, `search`, `browser`, `storage`, `web`, `analyze`, `monitor`, `ocr`, `foundation`. Các lệnh CLI và API lưu trữ công khai vẫn có giá trị sử dụng dù không phải nút trên giao diện.

Luồng chính: nguồn → worker thu thập → chuẩn hóa bài/bình luận/media → SQLite/raw → OCR/phiên âm → chọn cấu hình từng bước → AI → kiểm tra bằng chứng → lưu kết quả → người duyệt → báo cáo.

Worker thu thập và media được khởi chạy bằng tên module trong tiến trình con; vì vậy không thể kết luận chúng thừa chỉ từ tìm kiếm import trực tiếp. Các schema/migration cũ tiếp tục phục vụ nâng cấp database cũ.

## Database và dữ liệu cần giữ

- `data/osint/osint.db`: database hiện hành, schema v16; xem [các bảng/cột](DATABASE_SCHEMA.md).
- `data/posts.db`: dữ liệu cũ độc lập; tại lần rà soát có 61 bài có khóa không nằm trong database hiện hành. Giữ nguyên để người dùng có thể nhập lại khi cần.
- `*.before-v*.db`, `data/backups/`: bản sao phục hồi và lịch sử migration; giữ nguyên.
- `data/osint/images/`, `data/images/`: media mới và media của dữ liệu cũ; giữ nguyên.
- `data/evaluation/`: tập chờ gán nhãn và kết quả đánh giá; giữ nguyên.
- `.env`, `.author-key`, `.ai-config.json`, `.ai-batch.json`, `fb_profile/`: cấu hình, định danh cục bộ, hàng đợi và hồ sơ trình duyệt; giữ nguyên.
- `.venv/`, `data/models/`: môi trường chạy và model OCR/phiên âm; giữ nguyên.

## Kiểm tra sau dọn

Đợt kiểm tra Media chạy 645 ca toàn dự án, phát hiện hai lỗi về thông báo rỗng và xuất bảng mới. Sau khi sửa, chạy lại 29 ca thuộc AI web, persistence, thư viện media và giao diện media: đều đạt. Các ca mới kiểm tra gửi pixel thật với model giả lập, chọn model/kết nối riêng, khung video có thời gian, lịch sử, hash, bảo vệ token, xuất JSON và migration v15 → v16. Kiểm tra trực tiếp trang Media trên máy tính/điện thoại không có lỗi JavaScript/API. Sau migration, số bài/bình luận/media/kết quả/đánh giá giữ nguyên; `quick_check` thành công, không lỗi khóa ngoại.

## Nội dung đã dọn

- Xóa `analysis/knowledge.py`: `sha`, `import_document`, `review`, `versions`, `retrieve` không còn đường gọi từ ứng dụng.
- Xóa `storage/claim_reviews.py`: `_text`, `_sources`, `_decode`, `attach`, `save` của chức năng xác minh khẳng định đã gỡ.
- Xóa `analysis_pages.page_url`; mã dùng trực tiếp bảng URL của các trang.
- Thay bộ kiểm thử ghi xác minh cũ bằng kiểm thử migration, sao lưu, rollback và chặn API đã gỡ; bỏ import không dùng.
- Migration v15 gỡ 12 bảng chính đã ngừng dùng và 5 bảng phụ FTS5, cùng hai view cũ. Sau v15 còn 26 bảng; v16 bổ sung `media_ai_analyses`, tổng cộng 27 bảng. Bản sao trước migration chứa cả dữ liệu thuộc các bảng được gỡ.

Thao tác xóa 159 tệp ảnh/log và kết quả chạy kiểm thử cũ trong `data/` bị bộ xét duyệt tự động chặn với lý do `blocked by policy`; các tệp phát sinh này vẫn còn. Danh sách đường dẫn và checksum nằm trong `data/cleanup-20261221.json`. Việc này không ảnh hưởng phần mã và migration đã dọn.

## Danh mục tệp và hàm

Phần Python gồm 160 tệp, 669 hàm có tên, phương thức và hàm lồng nhau theo AST. Phần JavaScript liệt kê khai báo hàm/arrow có tên; callback ẩn danh không được đặt tên giả. Số dòng là vị trí tại thời điểm lập danh mục.

### Python

#### [main.py](../main.py)

Điểm chạy chung: python main.py <lệnh> [tùy chọn].

Hàm: [`main`](../main.py#L8).

#### [fb_scraper/__init__.py](../fb_scraper/__init__.py)

Mã nguồn thu thập Facebook, chia theo chức năng.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/analysis/__init__.py](../fb_scraper/analysis/__init__.py)

Phân tích AI qua FreeLLMAPI và quản lý đầu vào thu thập.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/analysis/ai/__init__.py](../fb_scraper/analysis/ai/__init__.py)

Nhận định AI có kiểm tra cấu trúc và bằng chứng; không chấm điểm bằng luật.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/analysis/ai/batch.py](../fb_scraper/analysis/ai/batch.py)

Hàng đợi AI tuần tự: lưu trạng thái nguyên tử, chạy, tạm dừng và tiếp tục.

Lớp: `BatchQueue`.

Hàm: [`read`](../fb_scraper/analysis/ai/batch.py#L13), [`write`](../fb_scraper/analysis/ai/batch.py#L25), [`summary`](../fb_scraper/analysis/ai/batch.py#L38), [`BatchQueue.__init__`](../fb_scraper/analysis/ai/batch.py#L51), [`BatchQueue._path`](../fb_scraper/analysis/ai/batch.py#L57), [`BatchQueue.active`](../fb_scraper/analysis/ai/batch.py#L70), [`BatchQueue._load`](../fb_scraper/analysis/ai/batch.py#L73), [`BatchQueue.state`](../fb_scraper/analysis/ai/batch.py#L81), [`BatchQueue._launch`](../fb_scraper/analysis/ai/batch.py#L87), [`BatchQueue.start`](../fb_scraper/analysis/ai/batch.py#L98), [`BatchQueue.pause`](../fb_scraper/analysis/ai/batch.py#L131), [`BatchQueue.resume`](../fb_scraper/analysis/ai/batch.py#L140), [`BatchQueue.retry_failed`](../fb_scraper/analysis/ai/batch.py#L159), [`BatchQueue._update`](../fb_scraper/analysis/ai/batch.py#L182), [`BatchQueue._finish_item`](../fb_scraper/analysis/ai/batch.py#L188), [`BatchQueue._wait`](../fb_scraper/analysis/ai/batch.py#L197), [`BatchQueue._process`](../fb_scraper/analysis/ai/batch.py#L204), [`BatchQueue._run`](../fb_scraper/analysis/ai/batch.py#L237).

#### [fb_scraper/analysis/ai/batch_scope.py](../fb_scraper/analysis/ai/batch_scope.py)

Chọn bài chưa phân tích theo provenance của lượt thu thập, không suy đoán theo ngày.

Hàm: [`active_profile`](../fb_scraper/analysis/ai/batch_scope.py#L10), [`latest`](../fb_scraper/analysis/ai/batch_scope.py#L20), [`validate`](../fb_scraper/analysis/ai/batch_scope.py#L26), [`_scope`](../fb_scraper/analysis/ai/batch_scope.py#L33), [`selection`](../fb_scraper/analysis/ai/batch_scope.py#L41), [`candidates`](../fb_scraper/analysis/ai/batch_scope.py#L53), [`is_pending`](../fb_scraper/analysis/ai/batch_scope.py#L60), [`runs`](../fb_scraper/analysis/ai/batch_scope.py#L67).

#### [fb_scraper/analysis/ai/client.py](../fb_scraper/analysis/ai/client.py)

Gateway OpenAI tương thích; không redirect, không log key.

Lớp: `AIError`, `NoRedirect`.

Hàm: [`AIError.__init__`](../fb_scraper/analysis/ai/client.py#L16), [`NoRedirect.redirect_request`](../fb_scraper/analysis/ai/client.py#L23), [`_model_denied`](../fb_scraper/analysis/ai/client.py#L27), [`request`](../fb_scraper/analysis/ai/client.py#L38), [`test_connection`](../fb_scraper/analysis/ai/client.py#L94), [`output_format`](../fb_scraper/analysis/ai/client.py#L113), [`analyze`](../fb_scraper/analysis/ai/client.py#L117), [`_decode`](../fb_scraper/analysis/ai/client.py#L151).

#### [fb_scraper/analysis/ai/comment_sentiment.py](../fb_scraper/analysis/ai/comment_sentiment.py)

Anonymous comment-tone snapshot and one bounded model request; counts are computed locally.

Lớp: `Strict`.

Hàm: [`response_model`](../fb_scraper/analysis/ai/comment_sentiment.py#L29), [`contract`](../fb_scraper/analysis/ai/comment_sentiment.py#L36), [`prepare`](../fb_scraper/analysis/ai/comment_sentiment.py#L42), [`analyze`](../fb_scraper/analysis/ai/comment_sentiment.py#L73), [`attach`](../fb_scraper/analysis/ai/comment_sentiment.py#L127).

#### [fb_scraper/analysis/ai/config.py](../fb_scraper/analysis/ai/config.py)

Cấu hình gateway, tách khóa theo kết nối và bảo vệ bằng Windows DPAPI.

Lớp: `Blob`.

Hàm: [`_dpapi`](../fb_scraper/analysis/ai/config.py#L29), [`protect`](../fb_scraper/analysis/ai/config.py#L49), [`unprotect`](../fb_scraper/analysis/ai/config.py#L55), [`_path`](../fb_scraper/analysis/ai/config.py#L66), [`_json`](../fb_scraper/analysis/ai/config.py#L70), [`_legacy`](../fb_scraper/analysis/ai/config.py#L80), [`_read`](../fb_scraper/analysis/ai/config.py#L94), [`_write`](../fb_scraper/analysis/ai/config.py#L109), [`load`](../fb_scraper/analysis/ai/config.py#L122), [`public`](../fb_scraper/analysis/ai/config.py#L139), [`_profiles`](../fb_scraper/analysis/ai/config.py#L150), [`save`](../fb_scraper/analysis/ai/config.py#L166), [`_save_legacy`](../fb_scraper/analysis/ai/config.py#L174), [`checked_key`](../fb_scraper/analysis/ai/config.py#L202), [`validated`](../fb_scraper/analysis/ai/config.py#L210), [`clear_key`](../fb_scraper/analysis/ai/config.py#L233).

#### [fb_scraper/analysis/ai/contracts.py](../fb_scraper/analysis/ai/contracts.py)

Hợp đồng AI hỗ trợ kiểm chứng nội dung công khai, có phiên bản.

Lớp: `Evidence`, `Claim`, `Result`, `EvidenceReference`, `ClaimReference`, `ResponseValidationError`.

Hàm: [`ResponseValidationError.__init__`](../fb_scraper/analysis/ai/contracts.py#L79), [`_schema_error`](../fb_scraper/analysis/ai/contracts.py#L84), [`response_format`](../fb_scraper/analysis/ai/contracts.py#L96), [`validate`](../fb_scraper/analysis/ai/contracts.py#L116).

#### [fb_scraper/analysis/ai/editorial.py](../fb_scraper/analysis/ai/editorial.py)

Một lượt model cho hợp đồng nội dung editorial; không tự retry sau lỗi.

Hàm: [`request_contract`](../fb_scraper/analysis/ai/editorial.py#L34), [`preflight`](../fb_scraper/analysis/ai/editorial.py#L41), [`analyze`](../fb_scraper/analysis/ai/editorial.py#L59).

#### [fb_scraper/analysis/ai/editorial_contract.py](../fb_scraper/analysis/ai/editorial_contract.py)

Hợp đồng cảnh báo nội dung; tiêu chí/prompt được đóng băng trong từng lượt.

Lớp: `Strict`, `Reference`.

Hàm: [`load`](../fb_scraper/analysis/ai/editorial_contract.py#L23), [`model`](../fb_scraper/analysis/ai/editorial_contract.py#L47), [`response_format`](../fb_scraper/analysis/ai/editorial_contract.py#L84).

#### [fb_scraper/analysis/ai/editorial_inputs.py](../fb_scraper/analysis/ai/editorial_inputs.py)

Tách tiêu đề có căn cứ; không tự coi mọi dòng đầu Facebook là tiêu đề.

Hàm: [`prepare`](../fb_scraper/analysis/ai/editorial_inputs.py#L6), [`source_field`](../fb_scraper/analysis/ai/editorial_inputs.py#L55).

#### [fb_scraper/analysis/ai/editorial_policy.py](../fb_scraper/analysis/ai/editorial_policy.py)

Đối chiếu tham chiếu nguồn và tính cảnh báo nội dung; không chấm điểm tài khoản.

Hàm: [`fail`](../fb_scraper/analysis/ai/editorial_policy.py#L8), [`resolve`](../fb_scraper/analysis/ai/editorial_policy.py#L13), [`checked`](../fb_scraper/analysis/ai/editorial_policy.py#L28), [`checked.proof`](../fb_scraper/analysis/ai/editorial_policy.py#L37).

#### [fb_scraper/analysis/ai/endpoints.py](../fb_scraper/analysis/ai/endpoints.py)

Gateway tương thích OpenAI: kiểm tra endpoint/model và ghi nhận tuyến thực tế.

Hàm: [`provider_id`](../fb_scraper/analysis/ai/endpoints.py#L14), [`base_url`](../fb_scraper/analysis/ai/endpoints.py#L20), [`model_id`](../fb_scraper/analysis/ai/endpoints.py#L47), [`route`](../fb_scraper/analysis/ai/endpoints.py#L58).

#### [fb_scraper/analysis/ai/gate.py](../fb_scraper/analysis/ai/gate.py)

Gate chất lượng đầu vào; không dùng chủ đề/quan điểm để loại nội dung.

Hàm: [`decide`](../fb_scraper/analysis/ai/gate.py#L8), [`record`](../fb_scraper/analysis/ai/gate.py#L24).

#### [fb_scraper/analysis/ai/input_quality.py](../fb_scraper/analysis/ai/input_quality.py)

Cắt đầu/cuối thành hai nguồn liên tục, không nối giả một đoạn trích dẫn.

Hàm: [`select`](../fb_scraper/analysis/ai/input_quality.py#L5), [`preflight`](../fb_scraper/analysis/ai/input_quality.py#L23).

#### [fb_scraper/analysis/ai/inputs.py](../fb_scraper/analysis/ai/inputs.py)

Đọc nội dung, che thông tin liên hệ và giới hạn đầu vào trước khi gửi FreeLLMAPI.

Hàm: [`connect`](../fb_scraper/analysis/ai/inputs.py#L14), [`redact`](../fb_scraper/analysis/ai/inputs.py#L19), [`_domain`](../fb_scraper/analysis/ai/inputs.py#L28), [`prepare`](../fb_scraper/analysis/ai/inputs.py#L37).

#### [fb_scraper/analysis/ai/media_evidence.py](../fb_scraper/analysis/ai/media_evidence.py)

Định vị bằng chứng do backend cấp; không nhận tọa độ/timestamp do model đoán.

Lớp: `MediaEvidence`.

Hàm: [`coverage`](../fb_scraper/analysis/ai/media_evidence.py#L7), [`MediaEvidence.geometry`](../fb_scraper/analysis/ai/media_evidence.py#L38), [`locate`](../fb_scraper/analysis/ai/media_evidence.py#L48).

#### [fb_scraper/analysis/ai/profiles.py](../fb_scraper/analysis/ai/profiles.py)

Named OpenAI-compatible connections; secrets never enter public projections.

Hàm: [`rows`](../fb_scraper/analysis/ai/profiles.py#L10), [`selected`](../fb_scraper/analysis/ai/profiles.py#L26), [`effective`](../fb_scraper/analysis/ai/profiles.py#L34), [`public`](../fb_scraper/analysis/ai/profiles.py#L44), [`_update`](../fb_scraper/analysis/ai/profiles.py#L56), [`_store`](../fb_scraper/analysis/ai/profiles.py#L84), [`upsert`](../fb_scraper/analysis/ai/profiles.py#L91), [`save_current`](../fb_scraper/analysis/ai/profiles.py#L101), [`activate`](../fb_scraper/analysis/ai/profiles.py#L109), [`delete`](../fb_scraper/analysis/ai/profiles.py#L117), [`clear_key`](../fb_scraper/analysis/ai/profiles.py#L129).

#### [fb_scraper/analysis/ai/repair.py](../fb_scraper/analysis/ai/repair.py)

Một yêu cầu hiệu chỉnh có giới hạn; không thực hiện mạng trong module này.

Hàm: [`usage`](../fb_scraper/analysis/ai/repair.py#L8), [`attempt`](../fb_scraper/analysis/ai/repair.py#L15), [`payload`](../fb_scraper/analysis/ai/repair.py#L27), [`processing`](../fb_scraper/analysis/ai/repair.py#L45).

#### [fb_scraper/analysis/ai/responses.py](../fb_scraper/analysis/ai/responses.py)

Chuẩn hóa phản hồi AI, chia đoạn có mã và đối chiếu bằng chứng.

Hàm: [`_canonical`](../fb_scraper/analysis/ai/responses.py#L11), [`source_quote`](../fb_scraper/analysis/ai/responses.py#L33), [`catalog`](../fb_scraper/analysis/ai/responses.py#L62), [`wire_segments`](../fb_scraper/analysis/ai/responses.py#L86), [`normalize`](../fb_scraper/analysis/ai/responses.py#L95).

#### [fb_scraper/analysis/ai/routing.py](../fb_scraper/analysis/ai/routing.py)

Router cục bộ: quota nguyên tử, capability, circuit và fallback có giới hạn.

Hàm: [`configure`](../fb_scraper/analysis/ai/routing.py#L17), [`load`](../fb_scraper/analysis/ai/routing.py#L56), [`public`](../fb_scraper/analysis/ai/routing.py#L61), [`reserve`](../fb_scraper/analysis/ai/routing.py#L65), [`finish`](../fb_scraper/analysis/ai/routing.py#L82), [`request`](../fb_scraper/analysis/ai/routing.py#L103).

#### [fb_scraper/analysis/ai/service.py](../fb_scraper/analysis/ai/service.py)

Cache và lịch sử AI riêng; có thể hiệu chỉnh một lần khi người dùng bật tùy chọn.

Hàm: [`encoded`](../fb_scraper/analysis/ai/service.py#L20), [`fingerprint`](../fb_scraper/analysis/ai/service.py#L24), [`_decode`](../fb_scraper/analysis/ai/service.py#L28), [`history`](../fb_scraper/analysis/ai/service.py#L35), [`assessment`](../fb_scraper/analysis/ai/service.py#L49), [`list_posts`](../fb_scraper/analysis/ai/service.py#L63), [`analyze`](../fb_scraper/analysis/ai/service.py#L86).

#### [fb_scraper/analysis/ai/stages.py](../fb_scraper/analysis/ai/stages.py)

Assign independent connections to content and comment analysis steps.

Hàm: [`assignments`](../fb_scraper/analysis/ai/stages.py#L7), [`public`](../fb_scraper/analysis/ai/stages.py#L12), [`save`](../fb_scraper/analysis/ai/stages.py#L16), [`metadata`](../fb_scraper/analysis/ai/stages.py#L32), [`capture`](../fb_scraper/analysis/ai/stages.py#L37), [`connection`](../fb_scraper/analysis/ai/stages.py#L52), [`checked`](../fb_scraper/analysis/ai/stages.py#L62), [`detect`](../fb_scraper/analysis/ai/stages.py#L71), [`resolve`](../fb_scraper/analysis/ai/stages.py#L79).

#### [fb_scraper/analysis/ai/two_axis.py](../fb_scraper/analysis/ai/two_axis.py)

Sàng tín hiệu, trích claims có điều kiện, rồi tính ưu tiên bằng quy tắc.

Hàm: [`request_contract`](../fb_scraper/analysis/ai/two_axis.py#L8), [`_disagreement`](../fb_scraper/analysis/ai/two_axis.py#L15), [`analyze`](../fb_scraper/analysis/ai/two_axis.py#L23).

#### [fb_scraper/analysis/ai/two_axis_contract.py](../fb_scraper/analysis/ai/two_axis_contract.py)

Hợp đồng hai trục; vị trí media vẫn chỉ do backend cấp.

Lớp: `Strict`, `Signal`, `Screen`, `TypedClaim`, `ClaimSet`.

Hàm: [`Screen.complete`](../fb_scraper/analysis/ai/two_axis_contract.py#L105), [`response_format`](../fb_scraper/analysis/ai/two_axis_contract.py#L127), [`screen_prompt`](../fb_scraper/analysis/ai/two_axis_contract.py#L132).

#### [fb_scraper/analysis/ai/two_axis_inference.py](../fb_scraper/analysis/ai/two_axis_inference.py)

Lượt gọi nhỏ, tối đa một lần sửa mỗi bước; lưu provenance cho từng lượt.

Hàm: [`source_role`](../fb_scraper/analysis/ai/two_axis_inference.py#L9), [`resolve`](../fb_scraper/analysis/ai/two_axis_inference.py#L18), [`checked_screen`](../fb_scraper/analysis/ai/two_axis_inference.py#L30), [`checked_claims`](../fb_scraper/analysis/ai/two_axis_inference.py#L48), [`stage`](../fb_scraper/analysis/ai/two_axis_inference.py#L62).

#### [fb_scraper/analysis/ai/two_axis_policy.py](../fb_scraper/analysis/ai/two_axis_policy.py)

Ưu tiên người duyệt theo quy tắc, không đánh giá con người hoặc quan điểm.

Hàm: [`rules`](../fb_scraper/analysis/ai/two_axis_policy.py#L8), [`derive`](../fb_scraper/analysis/ai/two_axis_policy.py#L20), [`unassessed`](../fb_scraper/analysis/ai/two_axis_policy.py#L56).

#### [fb_scraper/analysis/author_comments.py](../fb_scraper/analysis/author_comments.py)

Chỉ chấm bình luận có URL tài khoản khớp với tác giả bài viết.

Hàm: [`account_identity`](../fb_scraper/analysis/author_comments.py#L10), [`verified_comments`](../fb_scraper/analysis/author_comments.py#L30), [`from_database`](../fb_scraper/analysis/author_comments.py#L49).

#### [fb_scraper/analysis/baseline.py](../fb_scraper/analysis/baseline.py)

Báo cáo nghiệm thu từ mẫu đã duyệt; không bịa baseline khi thiếu ground truth.

Hàm: [`report`](../fb_scraper/analysis/baseline.py#L9).

#### [fb_scraper/analysis/cli.py](../fb_scraper/analysis/cli.py)

Đọc dữ liệu và kết quả AI; phân tích AI được thực hiện trên giao diện /analysis/ai.

Hàm: [`build_parser`](../fb_scraper/analysis/cli.py#L9), [`dispatch`](../fb_scraper/analysis/cli.py#L38), [`run_cli`](../fb_scraper/analysis/cli.py#L68).

#### [fb_scraper/analysis/evaluation.py](../fb_scraper/analysis/evaluation.py)

Tập chờ gán nhãn và đánh giá ngoại tuyến; không tự tạo ground truth.

Hàm: [`sample`](../fb_scraper/analysis/evaluation.py#L16), [`read_jsonl`](../fb_scraper/analysis/evaluation.py#L59), [`sample_media`](../fb_scraper/analysis/evaluation.py#L67), [`score`](../fb_scraper/analysis/evaluation.py#L97).

#### [fb_scraper/analysis/fingerprints.py](../fb_scraper/analysis/fingerprints.py)

Dấu vân tay để tìm nội dung tái dùng; không tự gộp/xóa các nguồn đăng khác nhau.

Hàm: [`normalized`](../fb_scraper/analysis/fingerprints.py#L10), [`digest`](../fb_scraper/analysis/fingerprints.py#L14), [`simhash`](../fb_scraper/analysis/fingerprints.py#L18), [`put`](../fb_scraper/analysis/fingerprints.py#L30), [`index_text`](../fb_scraper/analysis/fingerprints.py#L36), [`phash_image`](../fb_scraper/analysis/fingerprints.py#L46), [`index_image`](../fb_scraper/analysis/fingerprints.py#L58), [`index_audio`](../fb_scraper/analysis/fingerprints.py#L72), [`matches`](../fb_scraper/analysis/fingerprints.py#L92).

#### [fb_scraper/analysis/foundation_cli.py](../fb_scraper/analysis/foundation_cli.py)

Provenance, fingerprint và đánh giá; adversarial-probe gọi model tối đa 10 ca.

Hàm: [`parser`](../fb_scraper/analysis/foundation_cli.py#L12), [`dispatch`](../fb_scraper/analysis/foundation_cli.py#L47), [`run_cli`](../fb_scraper/analysis/foundation_cli.py#L152).

#### [fb_scraper/analysis/importer.py](../fb_scraper/analysis/importer.py)

Nhập dữ liệu từ CSV, JSON/JSONL hoặc SQLite — phương án dự phòng khi không thu thập trực tiếp.

Hàm: [`normalize_time`](../fb_scraper/analysis/importer.py#L47), [`parse_label`](../fb_scraper/analysis/importer.py#L76), [`_pick`](../fb_scraper/analysis/importer.py#L87), [`_count`](../fb_scraper/analysis/importer.py#L95), [`_list`](../fb_scraper/analysis/importer.py#L106), [`read_rows`](../fb_scraper/analysis/importer.py#L120), [`to_post`](../fb_scraper/analysis/importer.py#L148), [`import_file`](../fb_scraper/analysis/importer.py#L177).

#### [fb_scraper/analysis/monitor.py](../fb_scraper/analysis/monitor.py)

Quản lý nguồn nghiên cứu được phép truy cập và thu thập định kỳ.

Hàm: [`list_sources`](../fb_scraper/analysis/monitor.py#L22), [`set_monitored`](../fb_scraper/analysis/monitor.py#L33), [`add_source`](../fb_scraper/analysis/monitor.py#L43), [`record_status`](../fb_scraper/analysis/monitor.py#L58), [`due_plan`](../fb_scraper/analysis/monitor.py#L79), [`keyword_plan`](../fb_scraper/analysis/monitor.py#L96), [`run_round`](../fb_scraper/analysis/monitor.py#L102), [`run_cli`](../fb_scraper/analysis/monitor.py#L119).

#### [fb_scraper/analysis/search_strategy.py](../fb_scraper/analysis/search_strategy.py)

Phạm vi tìm kiếm trung lập, phiên bản hóa; không suy ra độ thật/giả từ chủ đề.

Hàm: [`fold`](../fb_scraper/analysis/search_strategy.py#L10), [`load`](../fb_scraper/analysis/search_strategy.py#L15), [`queries`](../fb_scraper/analysis/search_strategy.py#L37), [`shadow`](../fb_scraper/analysis/search_strategy.py#L58).

#### [fb_scraper/analysis/security_probe.py](../fb_scraper/analysis/security_probe.py)

Probe hợp đồng trên fixture tổng hợp, không báo như độ chính xác nghiệp vụ.

Hàm: [`run`](../fb_scraper/analysis/security_probe.py#L11).

#### [fb_scraper/analysis/similarity.py](../fb_scraper/analysis/similarity.py)

Nhóm văn bản tương đồng để hỗ trợ đọc đối chiếu, không suy luận về tác giả.

Hàm: [`tokens`](../fb_scraper/analysis/similarity.py#L6), [`compare`](../fb_scraper/analysis/similarity.py#L10).

#### [fb_scraper/analysis/store.py](../fb_scraper/analysis/store.py)

Từ khóa phục vụ tìm kiếm/thu thập; không có luật chấm điểm.

Hàm: [`_rows`](../fb_scraper/analysis/store.py#L9), [`list_keywords`](../fb_scraper/analysis/store.py#L13), [`add_keyword`](../fb_scraper/analysis/store.py#L23), [`remove_keyword`](../fb_scraper/analysis/store.py#L40), [`set_keyword_enabled`](../fb_scraper/analysis/store.py#L48), [`ensure_defaults`](../fb_scraper/analysis/store.py#L52), [`keyword_performance`](../fb_scraper/analysis/store.py#L60).

#### [fb_scraper/analysis/text.py](../fb_scraper/analysis/text.py)

Chuẩn hóa đầu vào nhập liệu, từ khóa tìm kiếm và thông tin liên hệ.

Hàm: [`normalize`](../fb_scraper/analysis/text.py#L37), [`_base_char`](../fb_scraper/analysis/text.py#L48), [`strip_accents`](../fb_scraper/analysis/text.py#L55), [`_join_split`](../fb_scraper/analysis/text.py#L60), [`lower_form`](../fb_scraper/analysis/text.py#L64), [`lower_form.keep_url`](../fb_scraper/analysis/text.py#L74), [`fold`](../fb_scraper/analysis/text.py#L88), [`tokens`](../fb_scraper/analysis/text.py#L93), [`keyword_norm`](../fb_scraper/analysis/text.py#L99).

#### [fb_scraper/analysis/triage_annotation.py](../fb_scraper/analysis/triage_annotation.py)

Phiếu gán nhãn độc lập: không lộ nhãn của người còn lại hoặc gợi ý model.

Hàm: [`export`](../fb_scraper/analysis/triage_annotation.py#L9), [`merge`](../fb_scraper/analysis/triage_annotation.py#L21).

#### [fb_scraper/analysis/triage_dataset.py](../fb_scraper/analysis/triage_dataset.py)

Lấy mẫu phân tầng, gom bản sao và chia nhóm trước khi con người gán nhãn.

Hàm: [`write_rows`](../fb_scraper/analysis/triage_dataset.py#L15), [`digest`](../fb_scraper/analysis/triage_dataset.py#L21), [`groups`](../fb_scraper/analysis/triage_dataset.py#L24), [`groups.root`](../fb_scraper/analysis/triage_dataset.py#L27), [`sample`](../fb_scraper/analysis/triage_dataset.py#L48), [`feedback`](../fb_scraper/analysis/triage_dataset.py#L97).

#### [fb_scraper/analysis/triage_evaluation.py](../fb_scraper/analysis/triage_evaluation.py)

Đo trên nhãn con người; κ và mức abstain được báo riêng, không bịa điểm.

Hàm: [`kappa`](../fb_scraper/analysis/triage_evaluation.py#L11), [`reviewed`](../fb_scraper/analysis/triage_evaluation.py#L19), [`validate_rows`](../fb_scraper/analysis/triage_evaluation.py#L40), [`metrics`](../fb_scraper/analysis/triage_evaluation.py#L63), [`report`](../fb_scraper/analysis/triage_evaluation.py#L74), [`training_export`](../fb_scraper/analysis/triage_evaluation.py#L122).

#### [fb_scraper/browser/__init__.py](../fb_scraper/browser/__init__.py)

Cấu hình, khởi động và kết nối Chrome.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/browser/connection.py](../fb_scraper/browser/connection.py)

Kết nối trình duyệt và kiểm tra đúng hồ sơ trước khi thu thập.

Hàm: [`verify_profile`](../fb_scraper/browser/connection.py#L19), [`browser_context`](../fb_scraper/browser/connection.py#L50), [`run_cli`](../fb_scraper/browser/connection.py#L94).

#### [fb_scraper/browser/launcher.py](../fb_scraper/browser/launcher.py)

Tìm Chrome, mở hồ sơ cố định và chờ cổng điều khiển sẵn sàng.

Hàm: [`find_chrome`](../fb_scraper/browser/launcher.py#L17), [`_debugging_ready`](../fb_scraper/browser/launcher.py#L43), [`_port_open`](../fb_scraper/browser/launcher.py#L71), [`_local_profile_path`](../fb_scraper/browser/launcher.py#L83), [`local_launch_arguments`](../fb_scraper/browser/launcher.py#L100), [`ensure_local_chrome`](../fb_scraper/browser/launcher.py#L118), [`open_chrome`](../fb_scraper/browser/launcher.py#L145).

#### [fb_scraper/browser/relay.py](../fb_scraper/browser/relay.py)

Relay CDP: cô lập tab collector, ghi nhận quyền sở hữu và dọn đúng tài nguyên.

Lớp: `Registry`.

Hàm: [`Registry.__init__`](../fb_scraper/browser/relay.py#L18), [`Registry.observe`](../fb_scraper/browser/relay.py#L22), [`collector_endpoint`](../fb_scraper/browser/relay.py#L35), [`collector_endpoint.disconnect`](../fb_scraper/browser/relay.py#L44), [`collector_endpoint.relay`](../fb_scraper/browser/relay.py#L57), [`collector_endpoint.relay.commands`](../fb_scraper/browser/relay.py#L68), [`collector_endpoint.relay.events`](../fb_scraper/browser/relay.py#L75).

#### [fb_scraper/browser/settings.py](../fb_scraper/browser/settings.py)

Đọc cấu hình hồ sơ Chrome và xác định endpoint CDP.

Hàm: [`use_system_chrome`](../fb_scraper/browser/settings.py#L16), [`use_local_browser`](../fb_scraper/browser/settings.py#L23), [`profile_directory`](../fb_scraper/browser/settings.py#L33), [`chrome_user_data_dir`](../fb_scraper/browser/settings.py#L52), [`connection_help`](../fb_scraper/browser/settings.py#L75), [`get_cdp_url`](../fb_scraper/browser/settings.py#L88), [`local_cdp_url`](../fb_scraper/browser/settings.py#L134).

#### [fb_scraper/browser/targets.py](../fb_scraper/browser/targets.py)

Chỉ công bố các target do kết nối collector tạo, không nhận tab có sẵn.

Lớp: `CollectorTargets`.

Hàm: [`CollectorTargets.__init__`](../fb_scraper/browser/targets.py#L5), [`CollectorTargets.request`](../fb_scraper/browser/targets.py#L13), [`CollectorTargets.response`](../fb_scraper/browser/targets.py#L31), [`CollectorTargets.event`](../fb_scraper/browser/targets.py#L52).

#### [fb_scraper/browser/workspace.py](../fb_scraper/browser/workspace.py)

Mở Facebook và giao diện trong đúng hồ sơ Chrome dùng cho collector.

Hàm: [`same_ui_url`](../fb_scraper/browser/workspace.py#L11), [`open_workspace`](../fb_scraper/browser/workspace.py#L17).

#### [fb_scraper/browser_use/__init__.py](../fb_scraper/browser_use/__init__.py)

Crawler Browser Use tùy chọn; không nạp thư viện agent khi dùng crawler DOM.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/browser_use/capture.py](../fb_scraper/browser_use/capture.py)

Xác minh nguồn công khai và đọc bài trên trang permalink trước khi lưu.

Lớp: `PublicUnavailable`, `PublicContext`.

Hàm: [`PublicContext.__init__`](../fb_scraper/browser_use/capture.py#L19), [`PublicContext.validate`](../fb_scraper/browser_use/capture.py#L23), [`from_page`](../fb_scraper/browser_use/capture.py#L46).

#### [fb_scraper/browser_use/collector.py](../fb_scraper/browser_use/collector.py)

Chọn nguồn và đưa bài Browser Use vào cùng pipeline lưu/bình luận/ảnh/OCR.

Hàm: [`collect`](../fb_scraper/browser_use/collector.py#L9), [`collect.accept`](../fb_scraper/browser_use/collector.py#L33), [`collect.accept.one_post`](../fb_scraper/browser_use/collector.py#L35).

#### [fb_scraper/browser_use/config.py](../fb_scraper/browser_use/config.py)

Kiểm tra gói và cấu hình trước khi bắt đầu crawl; không gọi model.

Hàm: [`public`](../fb_scraper/browser_use/config.py#L10), [`validate_start`](../fb_scraper/browser_use/config.py#L20).

#### [fb_scraper/browser_use/extraction.py](../fb_scraper/browser_use/extraction.py)

Đọc và xác minh dữ liệu Facebook từ feed, permalink và DOM đang hiển thị.

Lớp: `StallGuard`, `ObservedPost`, `PageView`.

Hàm: [`StallGuard.__init__`](../fb_scraper/browser_use/extraction.py#L37), [`StallGuard.repeated`](../fb_scraper/browser_use/extraction.py#L40), [`discover`](../fb_scraper/browser_use/extraction.py#L47), [`normalized`](../fb_scraper/browser_use/extraction.py#L89), [`public_marker`](../fb_scraper/browser_use/extraction.py#L93), [`verify`](../fb_scraper/browser_use/extraction.py#L98), [`_facebook_image`](../fb_scraper/browser_use/extraction.py#L137), [`PageView.__init__`](../fb_scraper/browser_use/extraction.py#L149), [`PageView.evaluate`](../fb_scraper/browser_use/extraction.py#L152), [`same_source`](../fb_scraper/browser_use/extraction.py#L156), [`observed_card`](../fb_scraper/browser_use/extraction.py#L163), [`visible_cards`](../fb_scraper/browser_use/extraction.py#L191).

#### [fb_scraper/browser_use/model.py](../fb_scraper/browser_use/model.py)

Hợp đồng hành động, prompt, ngân sách yêu cầu và lỗi gateway của Browser Use.

Lớp: `GatewayUnavailable`, `RequestBudget`, `checked_model.Checked`.

Hàm: [`RequestBudget.__init__`](../fb_scraper/browser_use/model.py#L26), [`RequestBudget.request`](../fb_scraper/browser_use/model.py#L30), [`RequestBudget.response`](../fb_scraper/browser_use/model.py#L39), [`RequestBudget.failure`](../fb_scraper/browser_use/model.py#L52), [`response_model`](../fb_scraper/browser_use/model.py#L60), [`response_model.populated`](../fb_scraper/browser_use/model.py#L66), [`checked_model`](../fb_scraper/browser_use/model.py#L77), [`checked_model.Checked.ainvoke`](../fb_scraper/browser_use/model.py#L81).

#### [fb_scraper/browser_use/runtime.py](../fb_scraper/browser_use/runtime.py)

Browser Use Agent chọn hành động; tab Playwright thực hiện và đối chiếu dữ liệu.

Hàm: [`sdk`](../fb_scraper/browser_use/runtime.py#L20), [`run`](../fb_scraper/browser_use/runtime.py#L28), [`_run`](../fb_scraper/browser_use/runtime.py#L37), [`_run.before_step`](../fb_scraper/browser_use/runtime.py#L49), [`_run.progress`](../fb_scraper/browser_use/runtime.py#L60).

#### [fb_scraper/browser_use/scope.py](../fb_scraper/browser_use/scope.py)

CDP relay chỉ công bố tab của lượt crawl, giữ nguyên các tab Chrome khác.

Lớp: `TargetScope`, `Endpoint`.

Hàm: [`allowed`](../fb_scraper/browser_use/scope.py#L12), [`TargetScope.__init__`](../fb_scraper/browser_use/scope.py#L17), [`TargetScope.request`](../fb_scraper/browser_use/scope.py#L22), [`TargetScope.response`](../fb_scraper/browser_use/scope.py#L37), [`Endpoint.__new__`](../fb_scraper/browser_use/scope.py#L63), [`connection`](../fb_scraper/browser_use/scope.py#L71), [`connection.abort`](../fb_scraper/browser_use/scope.py#L80), [`connection.relay`](../fb_scraper/browser_use/scope.py#L100), [`connection.relay.commands`](../fb_scraper/browser_use/scope.py#L110), [`connection.relay.events`](../fb_scraper/browser_use/scope.py#L116).

#### [fb_scraper/browser_use/startup.py](../fb_scraper/browser_use/startup.py)

Mở nguồn, kiểm tra nội dung đã tải và khởi động kết nối Browser Use có hạn chót.

Lớp: `PageNotReady`, `BrowserStartupError`.

Hàm: [`wait`](../fb_scraper/browser_use/startup.py#L30), [`open_source`](../fb_scraper/browser_use/startup.py#L63), [`_consume`](../fb_scraper/browser_use/startup.py#L85), [`connect`](../fb_scraper/browser_use/startup.py#L90).

#### [fb_scraper/browser_use/tools.py](../fb_scraper/browser_use/tools.py)

Hành động Browser Use điều khiển đúng tab Playwright và lưu bài ngay trên feed.

Lớp: `CollectionTools`.

Hàm: [`CollectionTools.__init__`](../fb_scraper/browser_use/tools.py#L17), [`CollectionTools.announce`](../fb_scraper/browser_use/tools.py#L27), [`CollectionTools.front`](../fb_scraper/browser_use/tools.py#L31), [`CollectionTools.result`](../fb_scraper/browser_use/tools.py#L35), [`CollectionTools.save`](../fb_scraper/browser_use/tools.py#L38), [`CollectionTools.skip`](../fb_scraper/browser_use/tools.py#L48), [`CollectionTools.register`](../fb_scraper/browser_use/tools.py#L56), [`CollectionTools.register.navigate`](../fb_scraper/browser_use/tools.py#L58), [`CollectionTools.register.collect_visible_posts`](../fb_scraper/browser_use/tools.py#L76), [`CollectionTools.register.scroll`](../fb_scraper/browser_use/tools.py#L122), [`CollectionTools.register.wait`](../fb_scraper/browser_use/tools.py#L131), [`CollectionTools.register.done`](../fb_scraper/browser_use/tools.py#L137), [`CollectionTools.register.list_post_links`](../fb_scraper/browser_use/tools.py#L145), [`CollectionTools.register.expand_post_text`](../fb_scraper/browser_use/tools.py#L152), [`CollectionTools.register.capture_post`](../fb_scraper/browser_use/tools.py#L157).

#### [fb_scraper/common/__init__.py](../fb_scraper/common/__init__.py)

Mẫu dữ liệu, URL, OCR và đường dẫn dùng chung.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/common/comments.py](../fb_scraper/common/comments.py)

Bình luận có cấu trúc; giữ tương thích với danh sách chuỗi của bản cũ.

Lớp: `Comment`.

Hàm: [`canonical_comment_id`](../fb_scraper/common/comments.py#L11), [`Comment.accept_legacy_text`](../fb_scraper/common/comments.py#L38), [`Comment.normalize_id`](../fb_scraper/common/comments.py#L46), [`Comment.check_relationship`](../fb_scraper/common/comments.py#L52), [`normalize_comments`](../fb_scraper/common/comments.py#L62), [`comment_key`](../fb_scraper/common/comments.py#L66), [`merge_comment_records`](../fb_scraper/common/comments.py#L74), [`needs_comment_refresh`](../fb_scraper/common/comments.py#L87).

#### [fb_scraper/common/content.py](../fb_scraper/common/content.py)

Nhãn bình luận/reply dùng chung và lựa chọn nội dung đầy đủ.

Hàm: [`comment_author`](../fb_scraper/common/content.py#L35), [`is_collapsed_text`](../fb_scraper/common/content.py#L40), [`fuller_text`](../fb_scraper/common/content.py#L44).

#### [fb_scraper/common/identity.py](../fb_scraper/common/identity.py)

Định danh giả ổn định bằng HMAC; khóa bí mật riêng của project không được đưa vào bản xuất.

Hàm: [`normalized_author`](../fb_scraper/common/identity.py#L10), [`author_key`](../fb_scraper/common/identity.py#L29).

#### [fb_scraper/common/logs.py](../fb_scraper/common/logs.py)

Ghi traceback đầy đủ vào data/logs/scraper.log.

Hàm: [`get_logger`](../fb_scraper/common/logs.py#L16), [`setup_logging`](../fb_scraper/common/logs.py#L21).

#### [fb_scraper/common/models.py](../fb_scraper/common/models.py)

Mẫu dữ liệu chung cho collector và storage.

Lớp: `Post`, `Entity`, `Profile`, `Group`, `SearchResult`, `CollectionOptions`.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/common/numbers.py](../fb_scraper/common/numbers.py)

Đổi số hiển thị trên Facebook (1,2K; 56.060; 3 triệu) thành số nguyên.

Hàm: [`parse_count`](../fb_scraper/common/numbers.py#L13).

#### [fb_scraper/common/ocr.py](../fb_scraper/common/ocr.py)

OCR: đọc chữ trong ảnh bằng EasyOCR, hỗ trợ tiếng Việt và tiếng Anh.

Lớp: `OCREngine`.

Hàm: [`model_directory`](../fb_scraper/common/ocr.py#L24), [`order_lines`](../fb_scraper/common/ocr.py#L29), [`OCREngine.__init__`](../fb_scraper/common/ocr.py#L55), [`OCREngine._load`](../fb_scraper/common/ocr.py#L78), [`OCREngine._preprocess`](../fb_scraper/common/ocr.py#L91), [`OCREngine.read`](../fb_scraper/common/ocr.py#L104).

#### [fb_scraper/common/page_actions.py](../fb_scraper/common/page_actions.py)

Thao tác dùng chung trên một tab Facebook: mở trang, chờ ngẫu nhiên, mở nội dung bị thu gọn.

Hàm: [`navigation_error_code`](../fb_scraper/common/page_actions.py#L22), [`open_page`](../fb_scraper/common/page_actions.py#L27), [`human_pause`](../fb_scraper/common/page_actions.py#L59), [`expand_see_more`](../fb_scraper/common/page_actions.py#L64).

#### [fb_scraper/common/paths.py](../fb_scraper/common/paths.py)

Đường dẫn gốc dùng chung, không phụ thuộc thư mục terminal đang đứng.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/common/runtime.py](../fb_scraper/common/runtime.py)

Thiết lập dùng chung khi chương trình khởi động từ main.py.

Hàm: [`setup_console`](../fb_scraper/common/runtime.py#L9), [`load_env`](../fb_scraper/common/runtime.py#L19).

#### [fb_scraper/common/times.py](../fb_scraper/common/times.py)

Đọc mốc thời gian Facebook hiển thị (tiếng Việt/tiếng Anh) thành ISO UTC.

Hàm: [`_hour`](../fb_scraper/common/times.py#L38), [`_local`](../fb_scraper/common/times.py#L48), [`_relative`](../fb_scraper/common/times.py#L61), [`parse_relative`](../fb_scraper/common/times.py#L71), [`parse_post_time`](../fb_scraper/common/times.py#L83).

#### [fb_scraper/common/urls.py](../fb_scraper/common/urls.py)

Phân biệt permalink bài Facebook với trang tìm kiếm/điều hướng.

Hàm: [`is_login_url`](../fb_scraper/common/urls.py#L13), [`content_fingerprint`](../fb_scraper/common/urls.py#L31), [`make_post_id`](../fb_scraper/common/urls.py#L44), [`canonical_entity_url`](../fb_scraper/common/urls.py#L69), [`entity_about_url`](../fb_scraper/common/urls.py#L155), [`canonical_post_url`](../fb_scraper/common/urls.py#L170).

#### [fb_scraper/entities/__init__.py](../fb_scraper/entities/__init__.py)

Đọc thông tin cá nhân, Trang và nhóm.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/entities/collector.py](../fb_scraper/entities/collector.py)

Điều phối thu thập thông tin và bài viết cá nhân/nhóm qua CLI.

Hàm: [`validate_sources`](../fb_scraper/entities/collector.py#L18), [`post_source`](../fb_scraper/entities/collector.py#L41), [`collect_entities`](../fb_scraper/entities/collector.py#L49), [`main`](../fb_scraper/entities/collector.py#L128), [`argument_parser`](../fb_scraper/entities/collector.py#L146), [`run_cli`](../fb_scraper/entities/collector.py#L161).

#### [fb_scraper/entities/parser.py](../fb_scraper/entities/parser.py)

Ghép dữ liệu DOM thành bản ghi profile hoặc nhóm; không làm I/O.

Hàm: [`parse_entity`](../fb_scraper/entities/parser.py#L13), [`_looks_like_place`](../fb_scraper/entities/parser.py#L114), [`_read_profile_fields`](../fb_scraper/entities/parser.py#L127), [`_read_group_fields`](../fb_scraper/entities/parser.py#L198).

#### [fb_scraper/entities/reader.py](../fb_scraper/entities/reader.py)

Đọc trang chính và mục Giới thiệu trong một tab Chrome.

Hàm: [`read_snapshot`](../fb_scraper/entities/reader.py#L36), [`scrape_entity`](../fb_scraper/entities/reader.py#L68).

#### [fb_scraper/entities/text.py](../fb_scraper/entities/text.py)

Các hàm xử lý dòng văn bản và định danh cá nhân/nhóm.

Hàm: [`text_lines`](../fb_scraper/entities/text.py#L23), [`section_lines`](../fb_scraper/entities/text.py#L40), [`entity_identity`](../fb_scraper/entities/text.py#L81), [`prepare_snapshot`](../fb_scraper/entities/text.py#L99).

#### [fb_scraper/media/__init__.py](../fb_scraper/media/__init__.py)

Nhập và xử lý âm thanh/video, bằng chứng có mốc thời gian.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/media/engine.py](../fb_scraper/media/engine.py)

Giải mã bằng PyAV/FFmpeg, phiên âm cục bộ và OCR khung hình lấy mẫu.

Hàm: [`av_module`](../fb_scraper/media/engine.py#L10), [`open_media`](../fb_scraper/media/engine.py#L18), [`probe`](../fb_scraper/media/engine.py#L25), [`extract_audio`](../fb_scraper/media/engine.py#L48), [`extract_audio.write`](../fb_scraper/media/engine.py#L58), [`transcribe`](../fb_scraper/media/engine.py#L84), [`scan_frames`](../fb_scraper/media/engine.py#L115), [`fingerprint_video`](../fb_scraper/media/engine.py#L134).

#### [fb_scraper/media/frame_sampling.py](../fb_scraper/media/frame_sampling.py)

Chọn khung trong các cửa sổ thời gian theo đổi cảnh, biên chữ và pHash.

Hàm: [`extract`](../fb_scraper/media/frame_sampling.py#L7).

#### [fb_scraper/media/jobs.py](../fb_scraper/media/jobs.py)

Điều phối một worker media mỗi server, claim hàng đợi bằng SQLite.

Lớp: `MediaJobs`.

Hàm: [`MediaJobs.__init__`](../fb_scraper/media/jobs.py#L20), [`MediaJobs.start`](../fb_scraper/media/jobs.py#L26), [`MediaJobs._claim`](../fb_scraper/media/jobs.py#L32), [`MediaJobs._finish`](../fb_scraper/media/jobs.py#L47), [`MediaJobs._execute`](../fb_scraper/media/jobs.py#L52), [`MediaJobs._loop`](../fb_scraper/media/jobs.py#L81), [`MediaJobs.close`](../fb_scraper/media/jobs.py#L99).

#### [fb_scraper/media/registry.py](../fb_scraper/media/registry.py)

Khung hình chuẩn hóa và kiểm tra locator với database trước khi lưu kết quả.

Hàm: [`register_frames`](../fb_scraper/media/registry.py#L6), [`validate_locations`](../fb_scraper/media/registry.py#L16), [`save_evidence`](../fb_scraper/media/registry.py#L54).

#### [fb_scraper/media/store.py](../fb_scraper/media/store.py)

Lưu media gốc, hàng đợi và các đoạn bằng chứng theo phiên bản.

Hàm: [`connect`](../fb_scraper/media/store.py#L23), [`initialize`](../fb_scraper/media/store.py#L33), [`config_options`](../fb_scraper/media/store.py#L38), [`ingest`](../fb_scraper/media/store.py#L52), [`media_path`](../fb_scraper/media/store.py#L103), [`get_media`](../fb_scraper/media/store.py#L111), [`run_record`](../fb_scraper/media/store.py#L121), [`enqueue`](../fb_scraper/media/store.py#L128), [`detail`](../fb_scraper/media/store.py#L153), [`list_media`](../fb_scraper/media/store.py#L179), [`publish`](../fb_scraper/media/store.py#L200), [`cancel`](../fb_scraper/media/store.py#L217).

#### [fb_scraper/media/worker.py](../fb_scraper/media/worker.py)

Worker tiến trình riêng; được phép dừng cứng khi model/codec không phản hồi.

Hàm: [`process`](../fb_scraper/media/worker.py#L11), [`process.progress`](../fb_scraper/media/worker.py#L22), [`main`](../fb_scraper/media/worker.py#L69).

#### [fb_scraper/ocr/__init__.py](../fb_scraper/ocr/__init__.py)

Chạy OCR cho ảnh riêng hoặc ảnh đã lưu, không cần mở Facebook.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/ocr/cli.py](../fb_scraper/ocr/cli.py)

OCR độc lập và thu bù ảnh trong database; CPU mặc định.

Hàm: [`run_cli`](../fb_scraper/ocr/cli.py#L9).

#### [fb_scraper/ocr/service.py](../fb_scraper/ocr/service.py)

Bổ sung OCR theo ID media; lưu ngay từng ảnh và không xóa chữ cũ khi đọc lỗi.

Hàm: [`process_media`](../fb_scraper/ocr/service.py#L9).

#### [fb_scraper/posts/__init__.py](../fb_scraper/posts/__init__.py)

Thu thập và xử lý bài viết, bình luận, ảnh.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/posts/availability.py](../fb_scraper/posts/availability.py)

Kiểm tra permalink tường minh; không suy ra bài bị gỡ chỉ vì vắng trong feed.

Hàm: [`check_posts`](../fb_scraper/posts/availability.py#L9).

#### [fb_scraper/posts/collector.py](../fb_scraper/posts/collector.py)

Thu thập bài đăng CÔNG KHAI trên Facebook qua Playwright, gắn vào Chrome thật (CDP).

Hàm: [`build_sources`](../fb_scraper/posts/collector.py#L33), [`main`](../fb_scraper/posts/collector.py#L52), [`argument_parser`](../fb_scraper/posts/collector.py#L96), [`run_cli`](../fb_scraper/posts/collector.py#L114).

#### [fb_scraper/posts/comment_controls.py](../fb_scraper/posts/comment_controls.py)

Điều khiển chế độ hiển thị và vùng cuộn bình luận, chỉ dùng thao tác đọc.

Hàm: [`select_all_comments`](../fb_scraper/posts/comment_controls.py#L54), [`wait_for_comments`](../fb_scraper/posts/comment_controls.py#L88), [`wait_for_more`](../fb_scraper/posts/comment_controls.py#L95), [`page_status`](../fb_scraper/posts/comment_controls.py#L103).

#### [fb_scraper/posts/comment_reader.py](../fb_scraper/posts/comment_reader.py)

JavaScript đọc từng bình luận và quan hệ trả lời, không lấy lẫn DOM con.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/posts/comments.py](../fb_scraper/posts/comments.py)

Đọc và tải thêm bình luận (kèm reply) trong tab riêng.

Hàm: [`clean_comment_text`](../fb_scraper/posts/comments.py#L51), [`merge_comments`](../fb_scraper/posts/comments.py#L58), [`root_count`](../fb_scraper/posts/comments.py#L82), [`select_threads`](../fb_scraper/posts/comments.py#L86), [`select_threads.thread_of`](../fb_scraper/posts/comments.py#L99), [`click_more`](../fb_scraper/posts/comments.py#L128), [`click_in_page`](../fb_scraper/posts/comments.py#L141), [`expand_replies`](../fb_scraper/posts/comments.py#L145), [`load_more_comments`](../fb_scraper/posts/comments.py#L150), [`scrape_top_comments`](../fb_scraper/posts/comments.py#L158).

#### [fb_scraper/posts/details.py](../fb_scraper/posts/details.py)

Đọc permalink trong tab phụ khi thẻ nguồn vẫn bị rút gọn hoặc thiếu người đăng.

Hàm: [`complete_post`](../fb_scraper/posts/details.py#L10).

#### [fb_scraper/posts/images.py](../fb_scraper/posts/images.py)

Tải ảnh đính kèm: thử lại khi lỗi mạng, ưu tiên ảnh độ phân giải cao cho OCR.

Hàm: [`is_photo_page`](../fb_scraper/posts/images.py#L30), [`resolve_full_image`](../fb_scraper/posts/images.py#L35), [`fetch_image`](../fb_scraper/posts/images.py#L56), [`fetch_browser_image`](../fb_scraper/posts/images.py#L87), [`download_images`](../fb_scraper/posts/images.py#L103).

#### [fb_scraper/posts/parser.py](../fb_scraper/posts/parser.py)

Làm sạch dữ liệu bài viết trong bộ nhớ; không mở Chrome hay ghi file.

Hàm: [`find_post_link`](../fb_scraper/posts/parser.py#L19), [`find_post_link.rank`](../fb_scraper/posts/parser.py#L30), [`parse_relative_time`](../fb_scraper/posts/parser.py#L61), [`parse_vietnamese_date`](../fb_scraper/posts/parser.py#L69), [`find_posted_time`](../fb_scraper/posts/parser.py#L74), [`is_sponsored`](../fb_scraper/posts/parser.py#L101), [`author_from_labels`](../fb_scraper/posts/parser.py#L110), [`reaction_total`](../fb_scraper/posts/parser.py#L119), [`parse_counts`](../fb_scraper/posts/parser.py#L132), [`without_post_text`](../fb_scraper/posts/parser.py#L149), [`card_counts`](../fb_scraper/posts/parser.py#L163), [`parse_article`](../fb_scraper/posts/parser.py#L174).

#### [fb_scraper/posts/pipeline.py](../fb_scraper/posts/pipeline.py)

Lưu bài trước, rồi bổ sung bình luận, ảnh và OCR.

Hàm: [`read_images`](../fb_scraper/posts/pipeline.py#L20), [`read_comment_images`](../fb_scraper/posts/pipeline.py#L38), [`collect_source_posts`](../fb_scraper/posts/pipeline.py#L62), [`_collect_source_posts`](../fb_scraper/posts/pipeline.py#L72).

#### [fb_scraper/posts/quality.py](../fb_scraper/posts/quality.py)

Ghi độ đầy đủ bình luận: giới hạn theo root khác tổng bình luận/reply đã lưu.

Lớp: `CommentBatch`.

Hàm: [`CommentBatch.__init__`](../fb_scraper/posts/quality.py#L7), [`mark_comment_quality`](../fb_scraper/posts/quality.py#L13).

#### [fb_scraper/posts/reader.py](../fb_scraper/posts/reader.py)

Đọc và cuộn nguồn Facebook, trả từng bài hợp lệ cho bên gọi.

Hàm: [`iter_source_posts`](../fb_scraper/posts/reader.py#L153).

#### [fb_scraper/posts/single.py](../fb_scraper/posts/single.py)

Collect exactly the public post named by a permalink, excluding recommendations.

Hàm: [`collect`](../fb_scraper/posts/single.py#L37), [`collect.observed`](../fb_scraper/posts/single.py#L40).

#### [fb_scraper/posts/video_download.py](../fb_scraper/posts/video_download.py)

Download observed public Facebook media; progressive and unprotected static DASH.

Lớp: `VideoRedirects`.

Hàm: [`allowed`](../fb_scraper/posts/video_download.py#L16), [`VideoRedirects.redirect_request`](../fb_scraper/posts/video_download.py#L25), [`download`](../fb_scraper/posts/video_download.py#L30), [`resolve`](../fb_scraper/posts/video_download.py#L94), [`acquire`](../fb_scraper/posts/video_download.py#L127).

#### [fb_scraper/posts/video_streams.py](../fb_scraper/posts/video_streams.py)

Read unprotected static DASH resources and remux downloaded tracks without transcoding.

Hàm: [`select_tracks`](../fb_scraper/posts/video_streams.py#L16), [`remux`](../fb_scraper/posts/video_streams.py#L59), [`remux.packets`](../fb_scraper/posts/video_streams.py#L69), [`download_clear`](../fb_scraper/posts/video_streams.py#L79).

#### [fb_scraper/search/__init__.py](../fb_scraper/search/__init__.py)

Tìm đối tượng theo từ khóa.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/search/collector.py](../fb_scraper/search/collector.py)

Tìm cá nhân/nhóm theo từ khóa rồi chạy crawler tương ứng ở chế độ info-only.

Hàm: [`validate_args`](../fb_scraper/search/collector.py#L23), [`main`](../fb_scraper/search/collector.py#L50), [`argument_parser`](../fb_scraper/search/collector.py#L113), [`run_cli`](../fb_scraper/search/collector.py#L122).

#### [fb_scraper/search/reader.py](../fb_scraper/search/reader.py)

Đọc và cuộn kết quả tìm kiếm; trả từng URL đã chuẩn hóa.

Hàm: [`search_url`](../fb_scraper/search/reader.py#L49), [`normalize_results`](../fb_scraper/search/reader.py#L62), [`iter_keyword_results`](../fb_scraper/search/reader.py#L91).

#### [fb_scraper/storage/__init__.py](../fb_scraper/storage/__init__.py)

Lưu SQLite và xuất snapshot.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/storage/ai_reviews.py](../fb_scraper/storage/ai_reviews.py)

Xác nhận đúng/sai của con người, độc lập với nhận định và bằng chứng AI.

Lớp: `ReviewConflict`.

Hàm: [`attach`](../fb_scraper/storage/ai_reviews.py#L13), [`save`](../fb_scraper/storage/ai_reviews.py#L32).

#### [fb_scraper/storage/backup.py](../fb_scraper/storage/backup.py)

Backup SQLite nhất quán cùng các tệp được tham chiếu, có manifest SHA-256.

Hàm: [`digest`](../fb_scraper/storage/backup.py#L13), [`create`](../fb_scraper/storage/backup.py#L18).

#### [fb_scraper/storage/cli.py](../fb_scraper/storage/cli.py)

Lệnh storage: xuất lại JSONL từ SQLite, không chạy trình duyệt.

Hàm: [`export_all`](../fb_scraper/storage/cli.py#L7), [`run_repair`](../fb_scraper/storage/cli.py#L15), [`run_cli`](../fb_scraper/storage/cli.py#L32).

#### [fb_scraper/storage/comment_store.py](../fb_scraper/storage/comment_store.py)

Lưu reply bằng ID nội bộ; nối cha sau khi đã lưu đủ các bình luận trong batch.

Hàm: [`local_key`](../fb_scraper/storage/comment_store.py#L20), [`comment_rows`](../fb_scraper/storage/comment_store.py#L28), [`delete_comments`](../fb_scraper/storage/comment_store.py#L33), [`resolve_parents`](../fb_scraper/storage/comment_store.py#L40), [`write_comments`](../fb_scraper/storage/comment_store.py#L62), [`comment_view`](../fb_scraper/storage/comment_store.py#L107).

#### [fb_scraper/storage/crawl_store.py](../fb_scraper/storage/crawl_store.py)

Nhật ký cào bền vững và mỗi lần phát hiện bài theo truy vấn/lượt cào.

Lớp: `CrawlRun`.

Hàm: [`scraper_version`](../fb_scraper/storage/crawl_store.py#L17), [`CrawlRun.__init__`](../fb_scraper/storage/crawl_store.py#L26), [`CrawlRun.error`](../fb_scraper/storage/crawl_store.py#L37), [`CrawlRun.source_finished`](../fb_scraper/storage/crawl_store.py#L43), [`CrawlRun.finish`](../fb_scraper/storage/crawl_store.py#L49), [`crawl_run`](../fb_scraper/storage/crawl_store.py#L67), [`record_error`](../fb_scraper/storage/crawl_store.py#L90), [`finish_source`](../fb_scraper/storage/crawl_store.py#L96), [`discovery`](../fb_scraper/storage/crawl_store.py#L102), [`record_discovery`](../fb_scraper/storage/crawl_store.py#L109), [`list_runs`](../fb_scraper/storage/crawl_store.py#L136), [`recover_interrupted`](../fb_scraper/storage/crawl_store.py#L147), [`recover_interrupted.alive`](../fb_scraper/storage/crawl_store.py#L149).

#### [fb_scraper/storage/database.py](../fb_scraper/storage/database.py)

SQLite chuẩn hóa: sources → posts → comments/media (+ post_versions, search_hits).

Hàm: [`configure`](../fb_scraper/storage/database.py#L23), [`init_db`](../fb_scraper/storage/database.py#L35), [`save_post`](../fb_scraper/storage/database.py#L51), [`clear_comments`](../fb_scraper/storage/database.py#L60), [`mark_comments_scanned`](../fb_scraper/storage/database.py#L69), [`known_ids`](../fb_scraper/storage/database.py#L76), [`save_search_result`](../fb_scraper/storage/database.py#L80), [`count_rows`](../fb_scraper/storage/database.py#L93), [`export_sources`](../fb_scraper/storage/database.py#L99), [`export_jsonl`](../fb_scraper/storage/database.py#L103), [`print_storage_paths`](../fb_scraper/storage/database.py#L129).

#### [fb_scraper/storage/entity_store.py](../fb_scraper/storage/entity_store.py)

Thực thể trích xuất có chỉ mục; JSON features vẫn được giữ để đọc lại các đánh giá cũ.

Hàm: [`normalized_url`](../fb_scraper/storage/entity_store.py#L14), [`extract_entities`](../fb_scraper/storage/entity_store.py#L21), [`extract_entities.add`](../fb_scraper/storage/entity_store.py#L26), [`_write`](../fb_scraper/storage/entity_store.py#L52), [`refresh_entities`](../fb_scraper/storage/entity_store.py#L60), [`list_entities`](../fb_scraper/storage/entity_store.py#L76).

#### [fb_scraper/storage/files.py](../fb_scraper/storage/files.py)

Xuất snapshot qua file tạm và xử lý khóa file trên Windows.

Hàm: [`csv_value`](../fb_scraper/storage/files.py#L11), [`export_rows`](../fb_scraper/storage/files.py#L20), [`export_rows.write_rows`](../fb_scraper/storage/files.py#L22), [`atomic_write`](../fb_scraper/storage/files.py#L39).

#### [fb_scraper/storage/media_store.py](../fb_scraper/storage/media_store.py)

Media thuộc đúng một bài hoặc bình luận, giữ thứ tự, hash và kết quả OCR.

Hàm: [`data_dir`](../fb_scraper/storage/media_store.py#L13), [`stored_path`](../fb_scraper/storage/media_store.py#L19), [`absolute_path`](../fb_scraper/storage/media_store.py#L32), [`file_hash`](../fb_scraper/storage/media_store.py#L40), [`media_rows`](../fb_scraper/storage/media_store.py#L53), [`_matches`](../fb_scraper/storage/media_store.py#L62), [`write_media`](../fb_scraper/storage/media_store.py#L70), [`post_media_input`](../fb_scraper/storage/media_store.py#L137).

#### [fb_scraper/storage/migration.py](../fb_scraper/storage/migration.py)

Chuyển schema cũ lên phiên bản hiện tại trong transaction; giữ bản sao SQLite trước khi đổi.

Hàm: [`read_rows`](../fb_scraper/storage/migration.py#L13), [`decode_legacy`](../fb_scraper/storage/migration.py#L18), [`hydrate_parent_keys`](../fb_scraper/storage/migration.py#L26), [`upgrade_v4`](../fb_scraper/storage/migration.py#L47), [`upgrade`](../fb_scraper/storage/migration.py#L79).

#### [fb_scraper/storage/migration_v11.py](../fb_scraper/storage/migration_v11.py)

Mở rộng loại media, giữ ID, dữ liệu, index và trigger của phiên bản cũ.

Hàm: [`allow_audio`](../fb_scraper/storage/migration_v11.py#L4).

#### [fb_scraper/storage/migration_v12.py](../fb_scraper/storage/migration_v12.py)

Thêm provenance rõ ràng; không suy đoán provider lịch sử bị thiếu.

Hàm: [`extend_assessments`](../fb_scraper/storage/migration_v12.py#L5).

#### [fb_scraper/storage/migration_v13.py](../fb_scraper/storage/migration_v13.py)

Raw JSON nén ngoài DB; giữ nguyên ID, hash và loại quan sát lịch sử.

Hàm: [`extend`](../fb_scraper/storage/migration_v13.py#L5), [`backfill_frames`](../fb_scraper/storage/migration_v13.py#L23).

#### [fb_scraper/storage/migration_v14.py](../fb_scraper/storage/migration_v14.py)

Allow an explicit needs-evidence review without changing existing review meanings.

Hàm: [`extend_reviews`](../fb_scraper/storage/migration_v14.py#L4).

#### [fb_scraper/storage/migration_v15.py](../fb_scraper/storage/migration_v15.py)

Retire removed features; migration.upgrade backs up the complete old database first.

Hàm: [`retire_tables`](../fb_scraper/storage/migration_v15.py#L10).

#### [fb_scraper/storage/migration_v5.py](../fb_scraper/storage/migration_v5.py)

v4 → v5: cho phép nguồn 'dataset' và thêm cột theo dõi nguồn, giữ nguyên mọi dòng và ID.

Hàm: [`sources_allow_dataset`](../fb_scraper/storage/migration_v5.py#L32), [`upgrade_v5`](../fb_scraper/storage/migration_v5.py#L37).

#### [fb_scraper/storage/migration_v7.py](../fb_scraper/storage/migration_v7.py)

v6 → v7: giữ đánh giá/duyệt cũ, chuyển sang lịch sử và nhãn riêng trong transaction.

Hàm: [`upgrade_v7`](../fb_scraper/storage/migration_v7.py#L7).

#### [fb_scraper/storage/post_store.py](../fb_scraper/storage/post_store.py)

Ghi toàn bộ bài/nguồn/bình luận/media/lịch sử trong một transaction của bên gọi.

Hàm: [`content_hash`](../fb_scraper/storage/post_store.py#L17), [`record_version`](../fb_scraper/storage/post_store.py#L21), [`write_post`](../fb_scraper/storage/post_store.py#L37).

#### [fb_scraper/storage/provenance.py](../fb_scraper/storage/provenance.py)

Raw JSON append-only và dấu vết thu thập, không tự tạo raw cho dữ liệu cũ.

Hàm: [`canonical`](../fb_scraper/storage/provenance.py#L10), [`write_blob`](../fb_scraper/storage/provenance.py#L16), [`read_blob`](../fb_scraper/storage/provenance.py#L35), [`append_raw`](../fb_scraper/storage/provenance.py#L48), [`observations`](../fb_scraper/storage/provenance.py#L63), [`preserve_image`](../fb_scraper/storage/provenance.py#L74).

#### [fb_scraper/storage/records.py](../fb_scraper/storage/records.py)

Bản ghi chuẩn hóa để xuất; projection riêng cho collector và giao diện hiện có.

Hàm: [`version_rows`](../fb_scraper/storage/records.py#L10), [`post_record`](../fb_scraper/storage/records.py#L15), [`post_view`](../fb_scraper/storage/records.py#L56), [`load_post`](../fb_scraper/storage/records.py#L87).

#### [fb_scraper/storage/repair.py](../fb_scraper/storage/repair.py)

Sửa dữ liệu đã thu thập bằng bộ đọc mới, không cần mở Facebook. Không xóa bản ghi nào.

Hàm: [`_base_time`](../fb_scraper/storage/repair.py#L17), [`repair`](../fb_scraper/storage/repair.py#L27).

#### [fb_scraper/storage/schema.py](../fb_scraper/storage/schema.py)

Tạo schema mà không implicit commit; mọi kết nối ghi đều bật khóa ngoại.

Hàm: [`now`](../fb_scraper/storage/schema.py#L42), [`json_text`](../fb_scraper/storage/schema.py#L46), [`execute_schema`](../fb_scraper/storage/schema.py#L50), [`create_tables`](../fb_scraper/storage/schema.py#L61), [`columns`](../fb_scraper/storage/schema.py#L96), [`as_dict`](../fb_scraper/storage/schema.py#L100).

#### [fb_scraper/storage/source_store.py](../fb_scraper/storage/source_store.py)

Nguồn cá nhân/Trang/nhóm; thông tin giới thiệu và lịch sử tìm kiếm nằm trong metadata.

Hàm: [`get_source`](../fb_scraper/storage/source_store.py#L10), [`write_source`](../fb_scraper/storage/source_store.py#L20), [`source_for_post`](../fb_scraper/storage/source_store.py#L41), [`write_entity`](../fb_scraper/storage/source_store.py#L74), [`save_entity`](../fb_scraper/storage/source_store.py#L86), [`insert_search_hit`](../fb_scraper/storage/source_store.py#L91), [`write_search_result`](../fb_scraper/storage/source_store.py#L99).

#### [fb_scraper/web/__init__.py](../fb_scraper/web/__init__.py)

Giao diện thu thập chạy trên localhost, dùng collector và hồ sơ Chrome hiện có.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/web/analysis_pages.py](../fb_scraper/web/analysis_pages.py)

Trang phân tích và quản lý dữ liệu, đặt đúng module và giữ liên kết cũ.

Hàm: [`redirect`](../fb_scraper/web/analysis_pages.py#L30), [`render_page`](../fb_scraper/web/analysis_pages.py#L56).

#### [fb_scraper/web/api/__init__.py](../fb_scraper/web/api/__init__.py)

Các endpoint phân tích luật, FreeLLMAPI và truy vết dữ liệu.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/web/api/ai.py](../fb_scraper/web/api/ai.py)

Endpoints AI cho các gateway; POST được bảo vệ bằng token/same-origin.

Hàm: [`handle_get`](../fb_scraper/web/api/ai.py#L12), [`handle_post`](../fb_scraper/web/api/ai.py#L46), [`_handle_post`](../fb_scraper/web/api/ai.py#L59).

#### [fb_scraper/web/api/analysis.py](../fb_scraper/web/api/analysis.py)

API phân tích AI và quản lý đầu vào thu thập; không có chấm điểm bằng luật.

Hàm: [`retired`](../fb_scraper/web/api/analysis.py#L18), [`writable`](../fb_scraper/web/api/analysis.py#L22), [`_rows`](../fb_scraper/web/api/analysis.py#L29), [`handle_get`](../fb_scraper/web/api/analysis.py#L34), [`_save_upload`](../fb_scraper/web/api/analysis.py#L90), [`handle_post`](../fb_scraper/web/api/analysis.py#L105).

#### [fb_scraper/web/api/foundation.py](../fb_scraper/web/api/foundation.py)

API truy vết và dấu vân tay; dùng Host/Origin/token chung của server.

Hàm: [`get`](../fb_scraper/web/api/foundation.py#L7).

#### [fb_scraper/web/api/research.py](../fb_scraper/web/api/research.py)

API truy vết lượt cào và lịch sử phân tích tự động.

Hàm: [`get`](../fb_scraper/web/api/research.py#L4), [`_ai_history`](../fb_scraper/web/api/research.py#L13).

#### [fb_scraper/web/assessment_status.py](../fb_scraper/web/assessment_status.py)

Dấu phương pháp được suy ra từ kết quả đã lưu, không từ lựa chọn crawl hay nhãn duyệt.

Hàm: [`attach`](../fb_scraper/web/assessment_status.py#L5).

#### [fb_scraper/web/assets.py](../fb_scraper/web/assets.py)

Danh mục tài nguyên công khai; đường dẫn URL độc lập với bố cục file trên đĩa.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/web/collection/__init__.py](../fb_scraper/web/collection/__init__.py)

Điều khiển lượt thu thập web: đầu vào, worker, phân tích và dừng tác vụ.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/web/collection/analysis.py](../fb_scraper/web/collection/analysis.py)

Phân tích đúng các bài thuộc lượt thu thập, không chạy lại toàn database.

Hàm: [`validate_start`](../fb_scraper/web/collection/analysis.py#L11), [`acquire`](../fb_scraper/web/collection/analysis.py#L27), [`release`](../fb_scraper/web/collection/analysis.py#L36), [`crawl_ai_running`](../fb_scraper/web/collection/analysis.py#L41), [`_save`](../fb_scraper/web/collection/analysis.py#L47), [`_infer`](../fb_scraper/web/collection/analysis.py#L59), [`analyze`](../fb_scraper/web/collection/analysis.py#L77), [`_analyze_method`](../fb_scraper/web/collection/analysis.py#L85).

#### [fb_scraper/web/collection/control.py](../fb_scraper/web/collection/control.py)

Đọc pipe điều khiển Windows theo dữ liệu sẵn có, không chờ đọc stdin.

Hàm: [`lines`](../fb_scraper/web/collection/control.py#L10), [`_posix_lines`](../fb_scraper/web/collection/control.py#L67).

#### [fb_scraper/web/collection/jobs.py](../fb_scraper/web/collection/jobs.py)

Quản lý worker với dừng có hạn chót, không giữ HTTP hoặc khóa AI vô thời hạn.

Lớp: `JobManager`.

Hàm: [`now`](../fb_scraper/web/collection/jobs.py#L18), [`JobManager.__init__`](../fb_scraper/web/collection/jobs.py#L23), [`JobManager.snapshot`](../fb_scraper/web/collection/jobs.py#L31), [`JobManager.start`](../fb_scraper/web/collection/jobs.py#L37), [`JobManager._watch`](../fb_scraper/web/collection/jobs.py#L86), [`JobManager._finish`](../fb_scraper/web/collection/jobs.py#L118), [`JobManager._signal_stop`](../fb_scraper/web/collection/jobs.py#L145), [`JobManager._force_stop`](../fb_scraper/web/collection/jobs.py#L152), [`JobManager.stop`](../fb_scraper/web/collection/jobs.py#L168), [`JobManager.close`](../fb_scraper/web/collection/jobs.py#L186).

#### [fb_scraper/web/collection/sources.py](../fb_scraper/web/collection/sources.py)

Kiểm tra đầu vào và phân loại nguồn của giao diện.

Lớp: `RunRequest`.

Hàm: [`RunRequest.validate_ai_model`](../fb_scraper/web/collection/sources.py#L31), [`build_plan`](../fb_scraper/web/collection/sources.py#L36).

#### [fb_scraper/web/collection/stop.py](../fb_scraper/web/collection/stop.py)

Kết thúc riêng cây worker và dọn các tab nó sở hữu, giữ Chrome của người dùng.

Hàm: [`terminate_worker`](../fb_scraper/web/collection/stop.py#L16), [`cleanup_tabs`](../fb_scraper/web/collection/stop.py#L48), [`_close_tabs`](../fb_scraper/web/collection/stop.py#L57), [`mark_cancelled`](../fb_scraper/web/collection/stop.py#L80).

#### [fb_scraper/web/collection/videos.py](../fb_scraper/web/collection/videos.py)

Extract video text for the collected scope, then allow the AI step to start.

Hàm: [`prepare`](../fb_scraper/web/collection/videos.py#L10), [`prepare.save`](../fb_scraper/web/collection/videos.py#L16).

#### [fb_scraper/web/collection/worker.py](../fb_scraper/web/collection/worker.py)

Tiến trình riêng cho lượt thu thập; hủy tác vụ vẫn đi qua finally để xuất dữ liệu.

Hàm: [`emit`](../fb_scraper/web/collection/worker.py#L17), [`watch_stop`](../fb_scraper/web/collection/worker.py#L21), [`_record_status`](../fb_scraper/web/collection/worker.py#L31), [`collect`](../fb_scraper/web/collection/worker.py#L40), [`main`](../fb_scraper/web/collection/worker.py#L139).

#### [fb_scraper/web/dashboard/__init__.py](../fb_scraper/web/dashboard/__init__.py)

Truy vấn thống kê dashboard và bộ lọc thời gian/nguồn.

Hàm: Không khai báo hàm; module dữ liệu/khởi tạo package.

#### [fb_scraper/web/dashboard/assessments.py](../fb_scraper/web/dashboard/assessments.py)

Kết quả AI mới nhất và cảnh báo; không sử dụng điểm luật hay nhãn thủ công.

Hàm: [`selected`](../fb_scraper/web/dashboard/assessments.py#L11), [`metrics`](../fb_scraper/web/dashboard/assessments.py#L40), [`_items`](../fb_scraper/web/dashboard/assessments.py#L57), [`alerts`](../fb_scraper/web/dashboard/assessments.py#L74), [`alert_table`](../fb_scraper/web/dashboard/assessments.py#L78), [`groups`](../fb_scraper/web/dashboard/assessments.py#L86).

#### [fb_scraper/web/dashboard/operations.py](../fb_scraper/web/dashboard/operations.py)

Operational summaries for the Material workspace, based on real stored records.

Hàm: [`collect`](../fb_scraper/web/dashboard/operations.py#L5).

#### [fb_scraper/web/dashboard/scope.py](../fb_scraper/web/dashboard/scope.py)

Khoảng ngày thu thập và nguồn dùng chung giữa Dashboard và hàng đợi duyệt.

Lớp: `Scope`.

Hàm: [`Scope.parse`](../fb_scraper/web/dashboard/scope.py#L18), [`Scope.parse.first`](../fb_scraper/web/dashboard/scope.py#L19), [`Scope.dates`](../fb_scraper/web/dashboard/scope.py#L42), [`Scope.posts`](../fb_scraper/web/dashboard/scope.py#L45), [`timeline`](../fb_scraper/web/dashboard/scope.py#L57), [`timeline.index`](../fb_scraper/web/dashboard/scope.py#L73), [`timeline.beginning`](../fb_scraper/web/dashboard/scope.py#L79).

#### [fb_scraper/web/dashboard/service.py](../fb_scraper/web/dashboard/service.py)

Thống kê chỉ đọc trong cùng một ảnh chụp SQLite.

Hàm: [`origins`](../fb_scraper/web/dashboard/service.py#L14), [`planned`](../fb_scraper/web/dashboard/service.py#L28), [`planned.keyword`](../fb_scraper/web/dashboard/service.py#L29), [`run_counts`](../fb_scraper/web/dashboard/service.py#L45), [`collect`](../fb_scraper/web/dashboard/service.py#L70), [`collect.query`](../fb_scraper/web/dashboard/service.py#L73), [`dashboard`](../fb_scraper/web/dashboard/service.py#L109).

#### [fb_scraper/web/data.py](../fb_scraper/web/data.py)

Đọc 4 bảng chuẩn hóa; API dùng projection cho giao diện và xuất bản ghi theo schema.

Hàm: [`database`](../fb_scraper/web/data.py#L12), [`has_posts`](../fb_scraper/web/data.py#L24), [`summary`](../fb_scraper/web/data.py#L28), [`list_posts`](../fb_scraper/web/data.py#L37), [`_attach_analysis`](../fb_scraper/web/data.py#L88), [`get_post`](../fb_scraper/web/data.py#L93), [`media_file`](../fb_scraper/web/data.py#L101), [`export_lines`](../fb_scraper/web/data.py#L124), [`crawl_history`](../fb_scraper/web/data.py#L131).

#### [fb_scraper/web/media_api.py](../fb_scraper/web/media_api.py)

API media: upload streaming, phát tệp có Range và đọc các phiên bản bằng chứng.

Hàm: [`_identity`](../fb_scraper/web/media_api.py#L12), [`get`](../fb_scraper/web/media_api.py#L18), [`post`](../fb_scraper/web/media_api.py#L34), [`upload`](../fb_scraper/web/media_api.py#L48), [`_file`](../fb_scraper/web/media_api.py#L72), [`stream_file`](../fb_scraper/web/media_api.py#L111).

#### [fb_scraper/web/server.py](../fb_scraper/web/server.py)

HTTP server cục bộ cho giao diện, không cần cài thêm framework.

Lớp: `AppServer`, `Handler`.

Hàm: [`AppServer.server_bind`](../fb_scraper/web/server.py#L32), [`AppServer.__init__`](../fb_scraper/web/server.py#L39), [`AppServer.server_close`](../fb_scraper/web/server.py#L47), [`AppServer.browser_ready`](../fb_scraper/web/server.py#L52), [`Handler.log_message`](../fb_scraper/web/server.py#L73), [`Handler.valid_host`](../fb_scraper/web/server.py#L76), [`Handler.respond`](../fb_scraper/web/server.py#L80), [`Handler.do_GET`](../fb_scraper/web/server.py#L95), [`Handler.read_body`](../fb_scraper/web/server.py#L176), [`Handler.valid_mutation`](../fb_scraper/web/server.py#L190), [`Handler.do_POST`](../fb_scraper/web/server.py#L196), [`open_startup_tabs`](../fb_scraper/web/server.py#L259), [`run_cli`](../fb_scraper/web/server.py#L268).

#### [fb_scraper/web/startup.py](../fb_scraper/web/startup.py)

Nhận diện giao diện cục bộ để chạy lại launcher không tạo server trùng cổng.

Hàm: [`source_revision`](../fb_scraper/web/startup.py#L9), [`identity`](../fb_scraper/web/startup.py#L23), [`_json`](../fb_scraper/web/startup.py#L28), [`_existing_identity`](../fb_scraper/web/startup.py#L46), [`reuse_ui`](../fb_scraper/web/startup.py#L67).

#### [fb_scraper/web/work_queues.py](../fb_scraper/web/work_queues.py)

Đọc nội dung hợp nhất và danh sách cảnh báo tương thích; không gọi model.

Hàm: [`listing`](../fb_scraper/web/work_queues.py#L7), [`contents`](../fb_scraper/web/work_queues.py#L56).

#### [fb_scraper/media/library.py](../fb_scraper/media/library.py)

Read the complete media catalog, including media attached to comments.

Hàm: [`listing`](../fb_scraper/media/library.py#L10).

#### [fb_scraper/media/visual_analysis.py](../fb_scraper/media/visual_analysis.py)

Independent multimodal analysis of local images and sampled video frames.

Hàm: [`_jpeg`](../fb_scraper/media/visual_analysis.py#L43), [`prepare`](../fb_scraper/media/visual_analysis.py#L51), [`history`](../fb_scraper/media/visual_analysis.py#L105), [`analyze`](../fb_scraper/media/visual_analysis.py#L118).

### JavaScript

| Tệp | Hàm có tên |
| --- | --- |
| [fb_scraper/web/static/ai/ai-batch.js](../fb_scraper/web/static/ai/ai-batch.js) | `active`, `paint`, `configureBatch`, `batchActive`, `loadBatch`, `initBatch` |
| [fb_scraper/web/static/ai/ai-result.js](../fb_scraper/web/static/ai/ai-result.js) | `disclosure`, `stageAudit`, `sourceLabel`, `evidenceKey`, `evidenceNode`, `renderAxes`, `renderAIResult`, `renderEditorial`, `humanReview`, `persist`, `loadAIHistory`, `aiPostPanel` |
| [fb_scraper/web/static/ai/ai.js](../fb_scraper/web/static/ai/ai.js) | `aiName`, `runLabel`, `analysisMode`, `followAnchor`, `providerHelp`, `status`, `paintModels`, `analyzeAI`, `updateRun`, `paintConfig`, `payload`, `act`, `showHistory`, `searchPosts`, `loadAIPage`, `initAIPage` |
| [fb_scraper/web/static/ai/comment-sentiment.js](../fb_scraper/web/static/ai/comment-sentiment.js) | `commentSentiment` |
| [fb_scraper/web/static/analysis/analysis-config.js](../fb_scraper/web/static/analysis/analysis-config.js) | `refreshAll`, `loadKeywords`, `loadSources`, `loadImports`, `showFile`, `collectOptions`, `initConfig`, `update` |
| [fb_scraper/web/static/analysis/analysis-keywords.js](../fb_scraper/web/static/analysis/analysis-keywords.js) | `searchText`, `keywordStat`, `keywordRow`, `paint`, `renderKeywords`, `showKeyword`, `initKeywordList` |
| [fb_scraper/web/static/analysis/analysis-similar.js](../fb_scraper/web/static/analysis/analysis-similar.js) | `loadSimilar` |
| [fb_scraper/web/static/analysis/analysis-ui.js](../fb_scraper/web/static/analysis/analysis-ui.js) | `guard`, `day`, `empty` |
| [fb_scraper/web/static/analysis/analysis.js](../fb_scraper/web/static/analysis/analysis.js) | `showError`, `poll`, `boot`, `refresh` |
| [fb_scraper/web/static/collect/app.js](../fb_scraper/web/static/collect/app.js) | `updateInput`, `updateJob` |
| [fb_scraper/web/static/collect/collection-options.js](../fb_scraper/web/static/collect/collection-options.js) | `callback`, `hasAI`, `analysisName`, `analysisMode`, `analysisReady`, `selectedAIProfile`, `selectedAIModel`, `lockAnalysisOptions`, `loadConfig`, `initAnalysisOptions` |
| [fb_scraper/web/static/collect/config-dialog.js](../fb_scraper/web/static/collect/config-dialog.js) | `initCrawlConfig`, `open`, `validate`, `update` |
| [fb_scraper/web/static/collect/crawler-options.js](../fb_scraper/web/static/collect/crawler-options.js) | `selected`, `crawlerReady`, `crawlerPayload`, `lockCrawlerOptions`, `load`, `initCrawlerOptions` |
| [fb_scraper/web/static/collect/recent-runs.js](../fb_scraper/web/static/collect/recent-runs.js) | `loadRecentRuns` |
| [fb_scraper/web/static/dashboard/dashboard.js](../fb_scraper/web/static/dashboard/dashboard.js) | `params`, `scoped`, `metric`, `render`, `workRow`, `renderWork`, `progressRow`, `renderProgress`, `renderChart`, `renderQuality`, `renderActivity`, `load`, `csv`, `exportReport` |
| [fb_scraper/web/static/history/history.js](../fb_scraper/web/static/history/history.js) | `sources`, `disclosure`, `show`, `render`, `load`, `safeLoad` |
| [fb_scraper/web/static/posts/comments.js](../fb_scraper/web/static/posts/comments.js) | `element`, `facebookLink`, `renderMedia`, `renderComments`, `branch`, `renderPost` |
| [fb_scraper/web/static/posts/media.js](../fb_scraper/web/static/posts/media.js) | `mediaTime`, `fileURL`, `evidenceImage`, `mediaPlayer`, `timedEvidence`, `postMediaPanel`, `settings`, `uploadFile`, `selectMedia`, `renderDetail`, `renderSegments`, `showFrame`, `paintRun`, `loadMediaPage`, `initMediaPage` |
| [fb_scraper/web/static/posts/media-library.js](../fb_scraper/web/static/posts/media-library.js) | Lưới, bộ lọc/phân trang, chọn/tải media, chọn model và kết quả vision độc lập |
| [fb_scraper/web/static/posts/post-detail.js](../fb_scraper/web/static/posts/post-detail.js) | `renderArticle`, `keepActiveTabVisible`, `activate` |
| [fb_scraper/web/static/posts/posts.js](../fb_scraper/web/static/posts/posts.js) | `initPosts`, `filters`, `safeLoad`, `open`, `load` |
| [fb_scraper/web/static/review/review-detail.js](../fb_scraper/web/static/review/review-detail.js) | `activate`, `load`, `reviewState` |
| [fb_scraper/web/static/review/review-links.js](../fb_scraper/web/static/review/review-links.js) | `listParams`, `listURL`, `detailURL` |
| [fb_scraper/web/static/review/review.js](../fb_scraper/web/static/review/review.js) | `filters`, `paintPagination`, `load`, `paintSelection` |
| [fb_scraper/web/static/settings/settings.js](../fb_scraper/web/static/settings/settings.js) | `controls`, `list`, `paint`, `select`, `act`, `payload`, `stageRows` |
| [fb_scraper/web/static/shared/alert-review.js](../fb_scraper/web/static/shared/alert-review.js) | `alertReview`, `paint`, `save` |
| [fb_scraper/web/static/shared/material-ux.js](../fb_scraper/web/static/shared/material-ux.js) | `initMaterialUX`, `paint` |
| [fb_scraper/web/static/shared/shell.js](../fb_scraper/web/static/shared/shell.js) | `icon`, `renderIcons`, `$`, `fmt`, `el`, `iconEl`, `api`, `toast`, `storedTheme`, `currentTheme`, `paintThemeButton`, `initTheme`, `showBrowserState` |
| [fb_scraper/web/static/shared/workspace.js](../fb_scraper/web/static/shared/workspace.js) | `date`, `statusPill`, `editorialTone`, `priorityPill`, `aiPill`, `analysisMethods`, `initLayout`, `link`, `syncDrawer`, `open`, `paintState`, `pollState`, `poll` |

### HTML, CSS, SQL, cấu hình, công cụ và kiểm thử

| Tệp | Vai trò |
| --- | --- |
| [fb_scraper/web/templates/analysis/ai.html](../fb_scraper/web/templates/analysis/ai.html) | Template giao diện |
| [fb_scraper/web/templates/analysis/import.html](../fb_scraper/web/templates/analysis/import.html) | Template giao diện |
| [fb_scraper/web/templates/analysis/keywords.html](../fb_scraper/web/templates/analysis/keywords.html) | Template giao diện |
| [fb_scraper/web/templates/analysis/media.html](../fb_scraper/web/templates/analysis/media.html) | Template giao diện |
| [fb_scraper/web/templates/analysis/similar.html](../fb_scraper/web/templates/analysis/similar.html) | Template giao diện |
| [fb_scraper/web/templates/analysis/sources.html](../fb_scraper/web/templates/analysis/sources.html) | Template giao diện |
| [fb_scraper/web/templates/dashboard.html](../fb_scraper/web/templates/dashboard.html) | Template giao diện |
| [fb_scraper/web/templates/history.html](../fb_scraper/web/templates/history.html) | Template giao diện |
| [fb_scraper/web/templates/index.html](../fb_scraper/web/templates/index.html) | Template giao diện |
| [fb_scraper/web/templates/review.html](../fb_scraper/web/templates/review.html) | Template giao diện |
| [fb_scraper/web/templates/review-detail.html](../fb_scraper/web/templates/review-detail.html) | Trang chi tiết một cảnh báo |
| [fb_scraper/web/templates/settings.html](../fb_scraper/web/templates/settings.html) | Template giao diện |
| [fb_scraper/web/templates/workspace.html](../fb_scraper/web/templates/workspace.html) | Template giao diện |
| [fb_scraper/web/static/ai/ai.css](../fb_scraper/web/static/ai/ai.css) | Kiểu giao diện |
| [fb_scraper/web/static/dashboard/dashboard.css](../fb_scraper/web/static/dashboard/dashboard.css) | Kiểu giao diện |
| [fb_scraper/web/static/posts/media.css](../fb_scraper/web/static/posts/media.css) | Kiểu giao diện |
| [fb_scraper/web/static/review/review.css](../fb_scraper/web/static/review/review.css) | Kiểu giao diện |
| [fb_scraper/web/static/shared/components.css](../fb_scraper/web/static/shared/components.css) | Kiểu giao diện |
| [fb_scraper/web/static/shared/material.css](../fb_scraper/web/static/shared/material.css) | Kiểu giao diện |
| [fb_scraper/web/static/shared/workspaces.css](../fb_scraper/web/static/shared/workspaces.css) | Kiểu giao diện |
| [fb_scraper/web/static/shared/favicon.svg](../fb_scraper/web/static/shared/favicon.svg) | Tài nguyên/công cụ/cấu hình dự án |
| [fb_scraper/storage/schema.sql](../fb_scraper/storage/schema.sql) | Schema dùng khi tạo hoặc nâng cấp database |
| [fb_scraper/storage/schema_v10.sql](../fb_scraper/storage/schema_v10.sql) | Schema dùng khi tạo hoặc nâng cấp database |
| [fb_scraper/storage/schema_v11.sql](../fb_scraper/storage/schema_v11.sql) | Schema dùng khi tạo hoặc nâng cấp database |
| [fb_scraper/storage/schema_v12.sql](../fb_scraper/storage/schema_v12.sql) | Schema dùng khi tạo hoặc nâng cấp database |
| [fb_scraper/storage/schema_v13.sql](../fb_scraper/storage/schema_v13.sql) | Schema dùng khi tạo hoặc nâng cấp database |
| [fb_scraper/storage/schema_v7.sql](../fb_scraper/storage/schema_v7.sql) | Schema dùng khi tạo hoặc nâng cấp database |
| [fb_scraper/storage/schema_v8.sql](../fb_scraper/storage/schema_v8.sql) | Schema dùng khi tạo hoặc nâng cấp database |
| [fb_scraper/storage/schema_v9.sql](../fb_scraper/storage/schema_v9.sql) | Schema dùng khi tạo hoặc nâng cấp database |
| [config/editorial_post_prompt.txt](../config/editorial_post_prompt.txt) | Cấu hình tiêu chí/prompt |
| [config/editorial_rules.json](../config/editorial_rules.json) | Cấu hình tiêu chí/prompt |
| [config/editorial_system_prompt.txt](../config/editorial_system_prompt.txt) | Cấu hình tiêu chí/prompt |
| [config/lexicon.yaml](../config/lexicon.yaml) | Cấu hình tiêu chí/prompt |
| [config/triage_rules.json](../config/triage_rules.json) | Cấu hình tiêu chí/prompt |
| [config/two_axis_examples.json](../config/two_axis_examples.json) | Cấu hình tiêu chí/prompt |
| [scripts/check_code_size.py](../scripts/check_code_size.py) | Tài nguyên/công cụ/cấu hình dự án |
| [scripts/open_chrome.ps1](../scripts/open_chrome.ps1) | Tài nguyên/công cụ/cấu hình dự án |
| [tests/__init__.py](../tests/__init__.py) | Kiểm thử/fixture |
| [tests/editorial_fixtures.py](../tests/editorial_fixtures.py) | Kiểm thử/fixture |
| [tests/fixtures/browser_use_collection_worker.py](../tests/fixtures/browser_use_collection_worker.py) | Kiểm thử/fixture |
| [tests/fixtures/browser_use_worker_pipe.py](../tests/fixtures/browser_use_worker_pipe.py) | Kiểm thử/fixture |
| [tests/fixtures/ocr_worker_pipe.py](../tests/fixtures/ocr_worker_pipe.py) | Kiểm thử/fixture |
| [tests/fixtures/prompt_injection_cases.json](../tests/fixtures/prompt_injection_cases.json) | Kiểm thử/fixture |
| [tests/fixtures/sample_posts.csv](../tests/fixtures/sample_posts.csv) | Kiểm thử/fixture |
| [tests/fixtures/stuck_collection_worker.py](../tests/fixtures/stuck_collection_worker.py) | Kiểm thử/fixture |
| [tests/persistence_fixtures.py](../tests/persistence_fixtures.py) | Kiểm thử/fixture |
| [tests/test_9router.py](../tests/test_9router.py) | Kiểm thử/fixture |
| [tests/test_ai.py](../tests/test_ai.py) | Kiểm thử/fixture |
| [tests/test_ai_batch.py](../tests/test_ai_batch.py) | Kiểm thử/fixture |
| [tests/test_ai_batch_scope.py](../tests/test_ai_batch_scope.py) | Kiểm thử/fixture |
| [tests/test_ai_only_workflow.py](../tests/test_ai_only_workflow.py) | Kiểm thử/fixture |
| [tests/test_ai_profiles.py](../tests/test_ai_profiles.py) | Kiểm thử/fixture |
| [tests/test_ai_references.py](../tests/test_ai_references.py) | Kiểm thử/fixture |
| [tests/test_ai_repair.py](../tests/test_ai_repair.py) | Kiểm thử/fixture |
| [tests/test_ai_reviews.py](../tests/test_ai_reviews.py) | Kiểm thử/fixture |
| [tests/test_ai_stages.py](../tests/test_ai_stages.py) | Kiểm thử/fixture |
| [tests/test_ai_validation.py](../tests/test_ai_validation.py) | Kiểm thử/fixture |
| [tests/test_ai_web.py](../tests/test_ai_web.py) | Kiểm thử/fixture |
| [tests/test_analysis_pipeline.py](../tests/test_analysis_pipeline.py) | Kiểm thử/fixture |
| [tests/test_assessment_status.py](../tests/test_assessment_status.py) | Kiểm thử/fixture |
| [tests/test_browser_connection.py](../tests/test_browser_connection.py) | Kiểm thử/fixture |
| [tests/test_browser_use.py](../tests/test_browser_use.py) | Kiểm thử/fixture |
| [tests/test_browser_use_actions.py](../tests/test_browser_use_actions.py) | Kiểm thử/fixture |
| [tests/test_browser_use_dom.py](../tests/test_browser_use_dom.py) | Kiểm thử/fixture |
| [tests/test_browser_use_feed.py](../tests/test_browser_use_feed.py) | Kiểm thử/fixture |
| [tests/test_browser_use_performance.py](../tests/test_browser_use_performance.py) | Kiểm thử/fixture |
| [tests/test_browser_use_scope.py](../tests/test_browser_use_scope.py) | Kiểm thử/fixture |
| [tests/test_browser_use_sdk.py](../tests/test_browser_use_sdk.py) | Kiểm thử/fixture |
| [tests/test_browser_use_startup.py](../tests/test_browser_use_startup.py) | Kiểm thử/fixture |
| [tests/test_browser_use_web.py](../tests/test_browser_use_web.py) | Kiểm thử/fixture |
| [tests/test_collection_analysis.py](../tests/test_collection_analysis.py) | Kiểm thử/fixture |
| [tests/test_collection_jobs.py](../tests/test_collection_jobs.py) | Kiểm thử/fixture |
| [tests/test_collection_quality.py](../tests/test_collection_quality.py) | Kiểm thử/fixture |
| [tests/test_collection_ui.py](../tests/test_collection_ui.py) | Kiểm thử/fixture |
| [tests/test_collector_relay.py](../tests/test_collector_relay.py) | Kiểm thử/fixture |
| [tests/test_collector_targets.py](../tests/test_collector_targets.py) | Kiểm thử/fixture |
| [tests/test_comment_controls.py](../tests/test_comment_controls.py) | Kiểm thử/fixture |
| [tests/test_comment_dom.py](../tests/test_comment_dom.py) | Kiểm thử/fixture |
| [tests/test_comment_sentiment.py](../tests/test_comment_sentiment.py) | Kiểm thử/fixture |
| [tests/test_comment_storage.py](../tests/test_comment_storage.py) | Kiểm thử/fixture |
| [tests/test_comments.py](../tests/test_comments.py) | Kiểm thử/fixture |
| [tests/test_content_expansion.py](../tests/test_content_expansion.py) | Kiểm thử/fixture |
| [tests/test_dashboard.py](../tests/test_dashboard.py) | Kiểm thử/fixture |
| [tests/test_dashboard_ai.py](../tests/test_dashboard_ai.py) | Kiểm thử/fixture |
| [tests/test_editorial.py](../tests/test_editorial.py) | Kiểm thử/fixture |
| [tests/test_editorial_ui.py](../tests/test_editorial_ui.py) | Kiểm thử/fixture |
| [tests/test_entities.py](../tests/test_entities.py) | Kiểm thử/fixture |
| [tests/test_crawl_video_text.py](../tests/test_crawl_video_text.py) | Kiểm thử video từ crawl, phạm vi một bài, văn bản theo thời gian và model Luna |
| [tests/test_foundation.py](../tests/test_foundation.py) | Kiểm thử/fixture |
| [tests/test_foundation_ui.py](../tests/test_foundation_ui.py) | Kiểm thử/fixture |
| [tests/test_gateway.py](../tests/test_gateway.py) | Kiểm thử/fixture |
| [tests/test_gateway_web.py](../tests/test_gateway_web.py) | Kiểm thử/fixture |
| [tests/test_identity.py](../tests/test_identity.py) | Kiểm thử/fixture |
| [tests/test_job_stop.py](../tests/test_job_stop.py) | Kiểm thử/fixture |
| [tests/test_job_stop_ui.py](../tests/test_job_stop_ui.py) | Kiểm thử/fixture |
| [tests/test_material_redesign.py](../tests/test_material_redesign.py) | Kiểm thử/fixture |
| [tests/test_material_ui.py](../tests/test_material_ui.py) | Kiểm thử/fixture |
| [tests/test_media_jobs.py](../tests/test_media_jobs.py) | Kiểm thử/fixture |
| [tests/test_media_pipeline.py](../tests/test_media_pipeline.py) | Kiểm thử/fixture |
| [tests/test_media_ui.py](../tests/test_media_ui.py) | Kiểm thử/fixture |
| [tests/test_navigation.py](../tests/test_navigation.py) | Kiểm thử/fixture |
| [tests/test_ocr.py](../tests/test_ocr.py) | Kiểm thử/fixture |
| [tests/test_ocr_storage.py](../tests/test_ocr_storage.py) | Kiểm thử/fixture |
| [tests/test_osint_ai.py](../tests/test_osint_ai.py) | Kiểm thử/fixture |
| [tests/test_osint_similarity.py](../tests/test_osint_similarity.py) | Kiểm thử/fixture |
| [tests/test_osint_ui.py](../tests/test_osint_ui.py) | Kiểm thử/fixture |
| [tests/test_osint_workflow.py](../tests/test_osint_workflow.py) | Kiểm thử/fixture |
| [tests/test_persistence.py](../tests/test_persistence.py) | Kiểm thử/fixture |
| [tests/test_post_details.py](../tests/test_post_details.py) | Kiểm thử/fixture |
| [tests/test_post_keywords.py](../tests/test_post_keywords.py) | Kiểm thử/fixture |
| [tests/test_post_pipeline.py](../tests/test_post_pipeline.py) | Kiểm thử/fixture |
| [tests/test_relational_storage.py](../tests/test_relational_storage.py) | Kiểm thử/fixture |
| [tests/test_research_migration.py](../tests/test_research_migration.py) | Kiểm thử/fixture |
| [tests/test_research_storage.py](../tests/test_research_storage.py) | Kiểm thử/fixture |
| [tests/test_retired_knowledge.py](../tests/test_retired_knowledge.py) | Kiểm thử/fixture |
| [tests/test_roadmap_p0.py](../tests/test_roadmap_p0.py) | Kiểm thử/fixture |
| [tests/test_schema_migration.py](../tests/test_schema_migration.py) | Kiểm thử/fixture |
| [tests/test_schema_retirement.py](../tests/test_schema_retirement.py) | Kiểm thử/fixture |
| [tests/test_search_collector.py](../tests/test_search_collector.py) | Kiểm thử/fixture |
| [tests/test_storage_v4.py](../tests/test_storage_v4.py) | Kiểm thử/fixture |
| [tests/test_targeting.py](../tests/test_targeting.py) | Kiểm thử/fixture |
| [tests/test_triage_evaluation.py](../tests/test_triage_evaluation.py) | Kiểm thử/fixture |
| [tests/test_two_axis.py](../tests/test_two_axis.py) | Kiểm thử/fixture |
| [tests/test_two_axis_ui.py](../tests/test_two_axis_ui.py) | Kiểm thử/fixture |
| [tests/test_urls.py](../tests/test_urls.py) | Kiểm thử/fixture |
| [tests/test_web.py](../tests/test_web.py) | Kiểm thử/fixture |
| [tests/test_web_assets.py](../tests/test_web_assets.py) | Kiểm thử/fixture |
| [tests/test_web_jobs.py](../tests/test_web_jobs.py) | Kiểm thử/fixture |
| [tests/test_web_launcher.py](../tests/test_web_launcher.py) | Kiểm thử/fixture |
| [tests/test_web_startup.py](../tests/test_web_startup.py) | Kiểm thử/fixture |
| [tests/test_web_ui.py](../tests/test_web_ui.py) | Kiểm thử/fixture |
| [tests/test_worker_control_pipe.py](../tests/test_worker_control_pipe.py) | Kiểm thử/fixture |
| [tests/test_worker_ocr_pipe.py](../tests/test_worker_ocr_pipe.py) | Kiểm thử/fixture |
| [tests/test_workspace_browser.py](../tests/test_workspace_browser.py) | Kiểm thử/fixture |
| [tests/two_axis_fixtures.py](../tests/two_axis_fixtures.py) | Kiểm thử/fixture |
| [tests/test_unified_content.py](../tests/test_unified_content.py) | Bộ lọc hợp nhất, trạng thái duyệt, chi tiết, xuất và phân tích bài đã chọn |
| [tests/test_media_library.py](../tests/test_media_library.py) | Lưới/media bình luận, gửi pixel/model, lịch sử, hash, migration và giao diện |
| [fb_scraper/storage/schema_media_ai.sql](../fb_scraper/storage/schema_media_ai.sql) | Bảng/index kết quả media độc lập của schema v16 |
| [requirements-browser-use.txt](../requirements-browser-use.txt) | Thư viện tùy chọn |
| [requirements-media.txt](../requirements-media.txt) | Thư viện tùy chọn |
| [requirements-search.txt](../requirements-search.txt) | Thư viện tùy chọn |
| [requirements.txt](../requirements.txt) | Thư viện chạy chính |
| [start_ui.cmd](../start_ui.cmd) | Tài nguyên/công cụ/cấu hình dự án |
| [.env.example](../.env.example) | Tài nguyên/công cụ/cấu hình dự án |
| [.gitignore](../.gitignore) | Tài nguyên/công cụ/cấu hình dự án |
| [.gitattributes](../.gitattributes) | Tài nguyên/công cụ/cấu hình dự án |

### Tài liệu

| Tệp | Nội dung |
| --- | --- |
| [README.md](../README.md) | ContentLens |
| [docs/Bao_cao_du_an_FB_Collector.docx](../docs/Bao_cao_du_an_FB_Collector.docx) | Bao_cao_du_an_FB_Collector |
| [docs/DATABASE_SCHEMA.md](../docs/DATABASE_SCHEMA.md) | Database: sources, posts, comments, media, post_versions, search_hits |
| [docs/EDITORIAL_ALERT.md](../docs/EDITORIAL_ALERT.md) | editorial-alert-v1 — bổ sung có cờ, không viết lại hệ thống |
| [docs/EDITORIAL_IMPLEMENTATION.md](../docs/EDITORIAL_IMPLEMENTATION.md) | Phân tích theo bộ tiêu chí nội dung |
| [docs/EVALUATION_GUIDE.md](../docs/EVALUATION_GUIDE.md) | Tập chờ gán nhãn và đánh giá |
| [docs/FOUNDATION_P0.md](../docs/FOUNDATION_P0.md) | Nền tảng P0: phạm vi triển khai |
| [docs/HUONG_DAN_DOC_CODE.md](../docs/HUONG_DAN_DOC_CODE.md) | Hướng dẫn đọc code |
| [docs/LEGACY_FB_COLLECTOR.md](../docs/LEGACY_FB_COLLECTOR.md) | FB Collector |
| [docs/MEDIA_WORKFLOW.md](../docs/MEDIA_WORKFLOW.md) | Âm thanh và video |
| [docs/NINEROUTER.md](../docs/NINEROUTER.md) | Kết nối 9Router |
| [docs/OSINT_WORKFLOW.md](../docs/OSINT_WORKFLOW.md) | Luồng làm việc ContentLens |
| [docs/PHAN_TICH_LUA_DAO.md](../docs/PHAN_TICH_LUA_DAO.md) | Phân tích dấu hiệu lừa đảo bằng AI |
| [docs/PROJECT_INVENTORY.md](../docs/PROJECT_INVENTORY.md) | Danh mục dự án ContentLens |
| [docs/ROADMAP_EXECUTION.md](../docs/ROADMAP_EXECUTION.md) | Thực hiện ba tài liệu đính kèm — schema v13 |
| [docs/SCHEMA_V7.md](../docs/SCHEMA_V7.md) | Schema v7: nguồn dữ liệu và tính tái lập |
| [docs/SECURITY_PROBE_RESULTS.md](../docs/SECURITY_PROBE_RESULTS.md) | Kiểm tra prompt injection ngày 20/12/2026 |
| [docs/TWO_AXIS_ANALYSIS.md](../docs/TWO_AXIS_ANALYSIS.md) | Phân tích hai trục — osint-two-axis-v1 |
| [docs/VISION_DESIGN.md](../docs/VISION_DESIGN.md) | Thiết kế phân tích hình ảnh và video bằng LLM đa phương thức |
