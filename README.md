# ContentLens

Ứng dụng thu thập nội dung Facebook công khai, đọc chữ trong ảnh và hỗ trợ con người duyệt cảnh báo nội dung. AI trích xuất các dấu hiệu và bằng chứng nguyên văn; người duyệt đánh giá cảnh báo.

Luồng phân tích mặc định hiện dùng **editorial-alert-v1** theo bộ tiêu chí T0–T5 / C1–C9: đối chiếu tiêu đề–thân bài, phân loại sắc thái, phân biệt lời trích dẫn/phản bác và xuất `ALERT / CONTEXT_REVIEW / NO_ALERT` cùng thứ tự duyệt P1–P3. Cảnh báo không phải kết luận sai sự thật hay vi phạm. Xem [cách triển khai và chuyển đổi](docs/EDITORIAL_IMPLEMENTATION.md).

## Giao diện Material 3

Giao diện ContentLens dùng hệ màu ngữ nghĩa, nút và thẻ bo góc, thanh điều hướng thích ứng theo [Material 3](https://m3.material.io/). Desktop có thanh điều hướng mở rộng hoặc thu gọn; điện thoại dùng menu trượt, hỗ trợ bàn phím và giao diện sáng/tối.

- **Tổng quan**: số liệu thực, công việc chờ xử lý, độ phủ phân tích theo ngày thu thập, chất lượng dữ liệu và hoạt động gần đây.
- **Thu thập**: nhập URL/từ khóa, tùy chọn xử lý, theo dõi tiến độ và mở lịch sử từng lượt.
- **Kho nội dung**: tìm kiếm, lọc trạng thái, xem nhanh, chọn tối đa 200 bài để xuất hoặc phân tích các bài còn thiếu kết quả trong lựa chọn.
- **Hàng chờ duyệt**: ba vùng danh sách, nội dung gốc và bằng chứng AI; chọn đánh giá rồi lưu và chuyển bài tiếp theo. Mẫu đã kết luận rời hàng chờ mặc định.
- **Cấu hình AI** (`/ai-config`): lưu nhiều kết nối 9Router, FreeLLMAPI hoặc API tương thích OpenAI. Mỗi kết nối có tên, Base URL, model và API key riêng; để trống key khi sửa sẽ giữ key của đúng cấu hình đó. Có thể chọn mặc định, kiểm tra kết nối và xóa cấu hình không còn dùng.

Các màn hình dùng dữ liệu đã lưu, không thêm số liệu minh họa. Mở trang, lọc, đọc bằng chứng và duyệt không gọi model. Phân tích AI, thu thập và xử lý media vẫn là các thao tác riêng do người dùng bắt đầu.

## Khởi động trên Windows

Chạy tại thư mục chứa `main.py` bằng PowerShell.

```powershell
.\.venv\Scripts\python.exe main.py web --open
```

Giao diện mặc định ở http://127.0.0.1:8765. Nếu server phiên bản cũ vẫn chạy, dừng bằng Ctrl+C trước khi khởi động phiên bản mới. `web --open` dùng lại server đang chạy nếu cổng đã được dùng bởi ứng dụng.

Môi trường hiện tại được kiểm thử bằng Python 3.13.6. Khi cài lần đầu, dùng Python 3.13 và các phiên bản thư viện được ghim trong requirements.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Cấu hình Chrome trong `.env` theo `.env.example`. Chrome của project dùng hồ sơ đăng nhập riêng `fb_profile`. Chỉ thu thập nội dung có quyền truy cập, dừng khi gặp đăng nhập, checkpoint hoặc CAPTCHA để người dùng xử lý.

## Media: ảnh, video và âm thanh

Mở **Media** ở thanh điều hướng (`/posts/media`). Thư viện dạng lưới có tìm kiếm, lọc loại và phân trang 24 tệp. Bấm media để mở bài viết chứa nó, kể cả media trong bình luận.

Chọn **Phân tích ảnh / video**, tích media trong lưới hoặc tải tệp lên, chọn cấu hình kết nối và model hỗ trợ vision. Có thể tải danh sách model từ gateway, nhập ID riêng và thêm yêu cầu phân tích. Mỗi lượt tối đa 8 tệp; ảnh tối đa 25 MB. Ảnh được gửi dưới dạng hình ảnh; video lấy mẫu tối đa 12 khung kèm mốc thời gian và lời phiên âm đã có. Kết quả mô tả, chữ nhìn thấy, quan sát và giới hạn được lưu riêng trong `media_ai_analyses`, có model/provider/prompt/hash và lịch sử. Chỉ gọi API khi bấm bắt đầu phân tích; kết quả và đánh giá bài viết được giữ riêng.

Mở **Trích xuất âm thanh và chữ trong video** để nhập tệp tối đa 512 MB,
30 phút; bỏ trống ID bài để tạo bản ghi mới, hoặc nhập ID để gắn vào bài đang có.
Chọn model phiên âm và ngôn ngữ; có thể bật OCR khung hình video. Cài phần mở rộng:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-media.txt
```

Phiên âm chạy cục bộ bằng faster-whisper trên CPU; lần dùng đầu tải model vào
`data/models/whisper/`. PyAV đi kèm thư viện FFmpeg nên không cần cài `ffmpeg.exe`.
Model Base đã được chuẩn bị trong môi trường phát triển hiện tại. Tệp gốc và tệp dẫn
xuất nằm trong `data/osint/media/`; ảnh nhập nằm trong `data/osint/images/`. Database hiện dùng schema v16 và tự sao lưu trước migration.

Bấm mốc thời gian để phát lại lời thoại. Khi xử lý xong, chọn **Phân tích và kiểm chứng AI**
để dùng lời phiên âm/OCR làm nguồn đầu vào; phiên âm không tự gọi gateway AI.
Mỗi lần xử lý giữ một phiên bản riêng; lần lỗi/dừng không thay kết quả hoàn tất trước đó.
Trích dẫn AI giữ ID phiên bản và mốc thời gian để nghe/xem lại từ chi tiết tuyên bố.

Khi thu thập, bật **Lấy văn bản từ video** để tải video công khai truy cập được,
phiên âm và tùy chọn OCR khung hình trước khi gọi AI. Hỗ trợ tệp trực tiếp và
DASH tĩnh không mã hóa; giữ nguyên caption và báo thiếu nếu không đọc được media.
Trong **Theo URL**, dán permalink để chỉ thu thập bài/video đó.
OCR video lấy mẫu tối đa
120 khung hình, không mô tả toàn bộ cảnh/hành động. Chỉ nhận dạng track âm thanh đầu tiên;
chưa tách người nói. Phiên âm và OCR có thể sai, cần nghe/xem lại trước khi xác minh.
Codec gốc phụ thuộc trình duyệt; video có âm thanh cung cấp thêm bản WAV để nghe lại.
Xem [thiết kế và vận hành media](docs/MEDIA_WORKFLOW.md).

## Quy trình sử dụng

Ở trang **Thu thập**, nhập URL/từ khóa rồi bấm **Cấu hình** để mở modal.
Các nhóm gồm phạm vi bài/bình luận, công cụ Playwright hoặc Browser Use,
trích chữ ảnh/lời nói và chữ trong video, phân tích AI và kết nối/model cho lượt.
Đóng cửa sổ hoặc bấm **Áp dụng cấu hình** giữ lựa chọn trong trang hiện tại;
chỉ **Bắt đầu thu thập** mới chạy tác vụ. Khi đang chạy, modal chỉ cho xem.


Phân tích hiện dùng bộ tiêu chí **T0–T5 / C1–C9**, đối chiếu tiêu đề với phần
thân và giữ riêng sắc thái, lời trích dẫn và tính xác thực. Xem
[luồng hiện hành](docs/EDITORIAL_IMPLEMENTATION.md). Tài liệu
[hai trục](docs/TWO_AXIS_ANALYSIS.md) mô tả chế độ cũ phục vụ đọc lại lịch sử.
Ứng dụng không tự phân tích lại toàn bộ dữ liệu khi đổi tiêu chí.

Nền tảng P0 dùng schema v16: raw JSON nén theo ngày ngoài DB, ảnh lưu theo hash, dấu vân tay
văn bản/ảnh/audio/video, bằng chứng media có timestamp/bbox khi có dữ liệu định vị,
và lưu phiên bản đầu vào phân tích. Kho tài liệu KB/RAG đã được gỡ khỏi giao diện, API
và luồng phân tích mới. Gate chất lượng tối thiểu áp dụng cho lượt AI tự động, không gán nhãn đúng/sai. Xem [phạm vi P0](docs/FOUNDATION_P0.md).

Tạo tập chờ gán nhãn từ dữ liệu thật bằng `main.py foundation sample --count 200 --output data/evaluation/pending.jsonl`.
Không tự điền nhãn hay báo độ chính xác khi chưa có người duyệt; dữ liệu chưa đủ
thì manifest ghi số mẫu còn thiếu. Xem [đối chiếu ba tài liệu và điều kiện nghiệm thu](docs/ROADMAP_EXECUTION.md)
để biết phần đã triển khai và phần còn chờ tập vàng/provider thật. `foundation baseline`
tạo báo cáo một lệnh; `foundation sample-media` tạo tập media chờ chú giải, không tự điền nhãn.

1. Vào **Cấu hình AI**, bấm **Thêm cấu hình**, nhập tên, API key, Base URL và model. Có thể tạo nhiều cấu hình cùng nhà cung cấp với các key khác nhau. 9Router cục bộ dùng `http://127.0.0.1:20128/v1`; nhập ID model hoặc tên combo thực tế và bấm **Kiểm tra kết nối** để tải danh sách model. Xem [hướng dẫn 9Router](docs/NINEROUTER.md). Ứng dụng không tự tạo model, combo hoặc profile trong gateway.
2. Vào **Thu thập**, nhập URL công khai hoặc từ khóa chủ đề. Chọn Playwright hoặc Browser Use, giới hạn bài, bình luận và OCR. Browser Use cần model điều khiển riêng và dùng token kể cả khi tắt phân tích sau thu thập.
3. Có thể nhập file JSON, JSONL, CSV hoặc SQLite ở **Bài viết → Nhập dữ liệu**. Nhập file không tự gọi AI.
4. Chọn bài để **Phân tích AI**, hoặc mở **Phân tích theo lượt thu thập** để xử lý bài chưa có kết quả theo tiêu chí hiện hành. Bài chỉ có kết quả v3/hai trục được tính là chưa phân tích theo bộ mới; bài đã có editorial được bỏ qua. Xem trước tiêu đề, nội dung, OCR và phần bình luận tác giả theo cấu hình. Thông tin liên hệ được che theo lựa chọn.
5. AI trả **ALERT / CONTEXT_REVIEW / NO_ALERT**, ưu tiên **P1 / P2 / P3 / NONE**, đối tượng, nhãn C1–C9, đối chiếu tiêu đề–thân bài và các khẳng định cần kiểm chứng. Cảnh báo sắc thái không đồng nghĩa sai sự thật, vi phạm hoặc mức nguy hiểm của tác giả. Tên được nhắc đơn thuần không tạo cảnh báo.
6. Trong **Hàng chờ duyệt**, kiểm tra nội dung và bằng chứng, chọn **Chính xác / Cần thêm bằng chứng / Không chính xác**, rồi lưu đánh giá.
7. Xem Dashboard, xuất báo cáo hoặc mở **Nội dung tương đồng** để đọc các bản sao. Tương đồng văn bản không chứng minh có sự phối hợp giữa người đăng.

Kho KB/RAG đã gỡ; phiên bản này không tự tìm kiếm web hay gọi dịch vụ kiểm chứng bên ngoài. Bộ nhãn không xếp loại tác giả theo quan điểm chính trị.

Key được lưu riêng theo gateway và bảo vệ bằng Windows DPAPI. Có thể dùng
`NINEROUTER_API_KEY` hoặc `FREELLMAPI_API_KEY` trong `.env`, tương ứng với gateway
đã chọn trên giao diện. Key không được trả lại trình duyệt.

## Dữ liệu riêng cho phiên bản mới

| Vị trí | Nội dung |
| --- | --- |
| `data/osint/osint.db` | Database của OSINT Workspace |
| `data/osint/images/` | Ảnh của các lượt thu thập mới |
| `data/osint/*.jsonl` | Snapshot xuất từ database mới |
| `data/osint/.ai-config.json` | Cấu hình gateway mới, key bảo vệ bằng Windows DPAPI |
| `data/models/easyocr/` | Bộ model OCR dùng chung để tránh tải lại |
| `fb_profile/` | Hồ sơ Chrome hiện có |

Database `data/posts.db`, ảnh, bản sao lưu và cấu hình cũ được giữ nguyên. Dữ liệu cũ không tự nhập hoặc đổi nhãn. Có thể chủ động nhập bài cũ qua Nhập dữ liệu rồi phân tích lại bằng hợp đồng mới. Trong lần chuyển đổi này, cấu hình kết nối FreeLLMAPI hiện có được sao chép sang vùng mới để tiếp tục dùng, file cũ được giữ nguyên. Với bản cài đặt mới, nhập key trên giao diện hoặc đặt `FREELLMAPI_API_KEY` trong `.env`.

Schema v16 có 27 bảng đang dùng, bổ sung lịch sử phân tích media độc lập. Migration v16 chỉ thêm bảng/index khi nâng từ v15 và tạo bản sao `osint.before-v16-*.db`. Migration v15 trước đó gỡ các bảng của bộ chấm điểm luật, KB/RAG và xác minh khẳng định đã ngừng sử dụng. Bài viết, bình luận, media, kết quả AI và đánh giá cảnh báo được giữ nguyên. Xem [toàn bộ tệp, hàm và chức năng](docs/PROJECT_INVENTORY.md), [schema hiện tại](docs/DATABASE_SCHEMA.md).

Đánh giá cảnh báo gắn với kết quả AI mới nhất và phiên bản dữ liệu; hệ thống ngăn hai tab ghi đè đánh giá của nhau. Chức năng Xác minh khẳng định đã được gỡ cả giao diện và mã xử lý. Các bản ghi thuộc chức năng đã gỡ được lưu trong bản sao database trước migration v15.

## Lệnh đọc dữ liệu và xuất snapshot

```powershell
.\.venv\Scripts\python.exe main.py analyze list --limit 20
.\.venv\Scripts\python.exe main.py analyze show 13
.\.venv\Scripts\python.exe main.py analyze history 13
.\.venv\Scripts\python.exe main.py analyze report
.\.venv\Scripts\python.exe main.py analyze similar --limit 200 --threshold 0.8
.\.venv\Scripts\python.exe main.py storage --export-jsonl
```

ID ở `show` và `history` là ID nội bộ của database hiện tại. So sánh tương đồng dùng Jaccard trên cụm sáu từ, mặc định chỉ xét tối đa 200 bài mới nhất có nội dung, giới hạn tối đa 500 để kiểm soát chi phí tính toán. Trang kết quả hiển thị rõ khi chưa xét hết dữ liệu. Văn bản dưới ba từ được bỏ qua. Nhóm có thể liên kết qua các cặp trung gian, không khẳng định mọi cặp trong nhóm đều tương đồng.

## Thành phần chính

| Module | Vai trò |
| --- | --- |
| `fb_scraper/posts`, `browser_use` | Thu thập DOM hoặc điều hướng bằng AI |
| `fb_scraper/ocr` | OCR tiếng Việt và tiếng Anh |
| `fb_scraper/analysis/ai` | Chuẩn bị dữ liệu, hợp đồng JSON, kiểm tra bằng chứng, gateway và hàng đợi |
| `fb_scraper/analysis/similarity.py` | Nhóm văn bản tương đồng |
| `fb_scraper/web` | Dashboard, thu thập, bài viết, phân tích và lịch sử |

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
```

Các kiểm thử tích hợp dùng database tạm và phản hồi mô hình giả lập. Không cần gọi API trả phí để chạy kiểm thử. Bộ kiểm thử mới tập trung vào hợp đồng OSINT, tính toàn vẹn trích dẫn, nguồn tham khảo, xung đột phiên bản và giao diện kiểm chứng. Xem thêm [nghiệp vụ hiện tại](docs/OSINT_WORKFLOW.md). Tài liệu cũ được lưu trong [hướng dẫn phiên bản trước](docs/LEGACY_FB_COLLECTOR.md).

Người duyệt có thể đánh giá từng ALERT: **Chính xác / Cần thêm bằng chứng / Không chính xác** trong Hàng chờ duyệt hoặc dưới kết quả chi tiết. Đánh giá gắn với đúng lần phân tích, lưu lịch sử và kiểm tra xung đột giữa các tab; phân tích lại bắt đầu đánh giá mới. Schema v14 giữ nguyên đánh giá cũ, thêm trạng thái `needs_evidence` riêng với trạng thái chưa duyệt.

Dashboard chỉ đếm và hiển thị ALERT chưa có kết luận cuối cùng. Chọn **Chính xác** hoặc **Không chính xác** sẽ đưa bài khỏi hàng đợi; **Cần thêm bằng chứng** vẫn chờ duyệt. Đánh giá giữ trong chi tiết bài và lịch sử. Bấm lại đánh giá không đổi không tạo dòng lịch sử mới.

Phân tích thái độ bình luận (editorial): mặc định bật cho lần phân tích mới, tối đa 100 bình luận văn bản/bài (có thể chọn 1–200). Đây là một yêu cầu AI riêng, tách khỏi bằng chứng và cảnh báo của bài đăng; không gửi tên/URL tài khoản trong trường tác giả. Nội dung liên hệ trong lượt bình luận được che. Chương trình đếm positive/negative/neutral/unclear từ từng ID hợp lệ, lưu snapshot và model/prompt/hash, hiển thị số lượng, tỷ lệ, nhóm nổi trội và phân loại từng bình luận. Chỉ chọn bình luận nguyên văn vừa giới hạn ký tự, theo thứ tự ID đã lưu; số chưa đọc và bình luận không có chữ được ghi rõ. Đây là xu hướng của phần đã đọc tại thời điểm phân tích, không phải đo biến động theo thời gian hoặc toàn bộ Facebook. Lỗi ở lượt bình luận không xóa kết quả phân tích bài đã nhận. Xem trước cũng hiển thị riêng phần dữ liệu bình luận sẽ gửi. Không tự chạy lại kết quả cũ.

Kho tài liệu đối chiếu đã được gỡ: không còn trang quản lý, menu, mã nhập/duyệt/truy hồi, tùy chọn RAG hoặc các lệnh `kb-*`. Cấu hình RAG cũ bị vô hiệu hóa. Migration v15 gỡ các bảng KB và chỉ mục FTS; dữ liệu cũ nằm trong bản sao trước migration. Snapshot nằm sẵn trong kết quả AI lịch sử vẫn được giữ.

Khi phân tích một bài, hàng đợi, bài đã chọn trong kho hoặc sau thu thập, chọn cấu hình kết nối cần dùng. Browser Use có lựa chọn kết nối riêng trong tùy chọn thu thập nâng cao. Cấu hình được gắn vào yêu cầu, không phải đổi key mặc định để chuyển model. Hàng đợi ghi ID và phiên bản cấu hình; nếu kết nối bị sửa trong lúc tạm dừng, cần tạo lượt mới để tránh tiếp tục bằng key/model khác. Bài đã có kết quả vẫn được bỏ qua theo phạm vi đã chọn.

Trong **Cấu hình AI → Cấu hình từng bước**, gán kết nối riêng cho **Bài viết**, **Bình luận**, **Hình ảnh**, **Âm thanh và video**, rồi bấm **Lưu phân công**. Mỗi kết nối dùng đúng Base URL, API key và model đã lưu. Khi đã phân công, các công cụ phân tích mặc định chọn **Theo cấu hình từng bước**; vẫn có thể chọn một kết nối cụ thể cho nội dung của lượt đó. Bình luận tiếp tục dùng phân công riêng.

Model nội dung được chọn theo media của bài: âm thanh/video trước, rồi ảnh, rồi văn bản. Đây là một lượt phân tích nội dung bằng model phù hợp; lượt phân tích bình luận gọi riêng. Bước ảnh hiện nhận chữ OCR; bước âm thanh/video nhận lời phiên âm và OCR khung hình, chưa gửi ảnh/video gốc cho model vision. Cần trích xuất media trước để nội dung đó có trong đầu vào. Bước ảnh/video chưa được gán sẽ dùng cấu hình Bài viết; Bình luận chưa được gán sẽ dùng model nội dung của bài. Bài viết chưa được gán dùng kết nối mặc định.

Phân công mới áp dụng cho lượt mới; hàng đợi đang lưu giữ ID và phiên bản từng kết nối lúc bắt đầu. Thay đổi phân công không tự phân tích lại bài cũ. Kết quả ghi riêng cấu hình/model cho nội dung và bình luận trong **Thông tin lần phân tích**.

Các key tiếp tục được bảo vệ bằng Windows DPAPI và không được trả về trình duyệt hay lưu trong snapshot phân tích. Cấu hình hiện có được đọc tương thích và chỉ chuyển sang danh sách nhiều kết nối khi bạn lưu thay đổi. API tùy chỉnh cần hỗ trợ `chat/completions` và phản hồi JSON theo giao thức OpenAI.


## Văn bản video khi crawl và một bài viết cụ thể

Trong **Thu thập**, bật **Trích văn bản từ video trước khi phân tích**. Worker tải các video công khai có nguồn native truy cập được, lưu tệp gốc cùng SHA-256, xếp hàng phiên âm tiếng Việt bằng faster-whisper/base rồi đợi hoàn tất trước bước AI. Có thể bật OCR khung hình. Caption vẫn giữ nguyên; phiên âm/OCR là các nguồn riêng có mốc thời gian và bằng chứng. Giới hạn hiện tại là 20 video/lượt, 512 MB và 30 phút/video.

Nguồn dùng blob/MSE được thử đọc URL video native từ dữ liệu đã có của đúng bài công khai. Hỗ trợ cả DASH tĩnh không có bảo vệ nội dung: tải hai luồng vào máy và ghép audio/video bằng PyAV, giữ bản nguồn cùng SHA-256. Không xử lý luồng có ContentProtection hoặc DRM. Nếu không lấy được tệp đầy đủ, ứng dụng báo phần media còn thiếu và chỉ phân tích caption/nguồn đã đọc được. Kết quả lưu mức độ bao phủ media và không mặc định đã xem toàn bộ video.

Trong **Theo URL**, nhập một permalink công khai để thu thập/phân tích đúng bài đó. Có thể chọn cấu hình AI, bật trích video, OCR và bình luận như lượt thông thường. Chế độ này dùng Playwright; không lấy bài được gợi ý thay thế. URL bài cụ thể cũng được nhận diện ở chế độ Tự nhận diện.


## Nội dung và cảnh báo

Menu **Nội dung & cảnh báo** (`/posts`) gộp kho bài viết và danh sách cảnh báo.
Danh sách có các cột nội dung, nguồn, mức độ, phân tích, kiểm duyệt, media và
số bình luận đã thu thập. Mặc định 10 bài/trang, có thể chọn 20/30/50 và chuyển trang.

Ba bộ lọc độc lập, có thể kết hợp:

- **Kiểm duyệt:** Đã kiểm duyệt / Chưa kiểm duyệt.
- **Mức độ từ phân tích:** Cảnh báo / Cần thêm bằng chứng / Bình thường.
- **Phân tích:** Đã phân tích / Chưa phân tích.

Chỉ Chính xác hoặc Không chính xác mới hoàn tất kiểm duyệt. Cần thêm bằng chứng
vẫn nằm trong Chưa kiểm duyệt, được ghi rõ tại cột Kiểm duyệt. Mức độ AI và kết
luận người duyệt được giữ riêng. Bài chưa phân tích hoặc nguồn đã đổi không tự
được xếp Bình thường; kết quả đã lỗi phiên bản có chỉ báo Cần cập nhật.

Bấm bài để mở `/posts/detail?post_id=<id>`. Bài chưa phân tích vẫn đọc được và có
liên kết phân tích bài đó. Trang chi tiết chia các tab Bài viết, Phân tích & bằng
chứng và Đánh giá. Bộ lọc, trang và số bài/trang được giữ khi quay lại. Các liên
kết `/review` cũ chuyển đến danh sách chung; liên kết bài cũ mở đúng chi tiết.

Chọn nhiều bài để xuất dữ liệu hoặc phân tích những bài còn thiếu kết quả;
không tự phân tích lại bài đã có kết quả. Nhập dữ liệu và cấu hình từng bước AI
vẫn dùng các chức năng hiện có.

Ảnh và audio/video hiện dưới nội dung theo tệp thực có; không có tab media trống
hoặc nút thêm media trong chi tiết. Trích dẫn nguồn bổ sung, câu hỏi và giới hạn
phân tích không hiện thành ba mục phụ trong chi tiết; dữ liệu gốc vẫn được giữ.
