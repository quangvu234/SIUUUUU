# FB Collector

Ứng dụng Python thu thập bài viết Facebook công khai, bình luận và ảnh, sau đó
phân tích dấu hiệu lừa đảo tuyển dụng/đầu tư bằng bộ luật từ khóa có trọng số và AI Groq.
Project dùng Playwright kết nối Chrome, SQLite để lưu dữ liệu và EasyOCR đọc
chữ tiếng Việt/Anh trong ảnh.

**Các lệnh PowerShell bên dưới đều chạy tại thư mục chứa `main.py`, ví dụ
`fbbtl-main`.** Dùng trực tiếp Python trong `.venv`, không cần kích hoạt môi trường.

## Chạy nhanh

Nếu đã cài môi trường và thư viện:

```powershell
.\.venv\Scripts\python.exe main.py web
```

Mở **[http://127.0.0.1:8765](http://127.0.0.1:8765)**.
Giữ PowerShell mở; nhấn `Ctrl+C` tại đó để dừng server.

Để tự mở giao diện và Facebook trong Chrome của project:

```powershell
.\.venv\Scripts\python.exe main.py web --open
```

Có thể nhấp đúp **`start_ui.cmd`** để chạy tương đương. Nếu server đã chạy,
lệnh `web --open` sẽ dùng lại server và mở tab giao diện, không khởi tạo database
hoặc chấm điểm lại. `web` không có `--open` chỉ in địa chỉ và thoát khi đã có server.
Nếu cổng bị ứng dụng khác chiếm, dùng `--port 8766` hoặc giải phóng cổng đó.

## Phân tích bằng API key Groq

1. Chạy giao diện, mở **Phân tích → Phân tích AI (Groq)** tại
   [http://127.0.0.1:8765/analysis/groq](http://127.0.0.1:8765/analysis/groq).
2. Nhập API key, chọn model và bấm **Lưu cấu hình**. Để trống ô key khi chỉ đổi tùy chọn.
3. Bấm **Kiểm tra kết nối** để đọc danh sách model, không tạo yêu cầu suy luận.
4. Chọn bài đã thu thập hoặc dán văn bản. Bấm **Xem nội dung sẽ gửi** để kiểm tra
   văn bản sau khi che thông tin liên hệ và giới hạn độ dài.
5. Bấm **Phân tích bằng Groq**. Xem đề xuất, bằng chứng, dữ kiện còn thiếu;
   mở bài để tự duyệt. AI không tự thay đổi nhãn hoặc điểm theo luật.

Để phân tích toàn bộ database, bấm **Phân tích tất cả N bài viết**. Hàng đợi lấy tất cả
bài tại thời điểm bắt đầu, kể cả bài cũ ngoài trang đang xem hoặc ngoài kết quả tìm kiếm;
không giới hạn 50 bài. Danh sách chọn từng bài có **Trang trước / Trang sau**, 50 bài mỗi trang.

Hàng đợi xử lý tuần tự, dùng cache và nghỉ mặc định 15 giây giữa các yêu cầu mới.
Tiến độ hiển thị kết quả mới, cache, lỗi, bài còn chờ và token đã ghi nhận từ kết quả thành công
(không phải tổng chi phí tài khoản; phản hồi lỗi vẫn có thể đã tiêu token).
Đóng tab không dừng hàng đợi nếu server còn chạy. Bấm **Tạm dừng** để dừng sau yêu cầu hiện tại,
**Tiếp tục** để xử lý phần còn lại. Tiến độ lưu tại `data/.groq-batch.json`, không chứa API key
hoặc nội dung bài; sau khi khởi động lại server, hàng đợi chờ bạn bấm Tiếp tục.

Lỗi 429 có `Retry-After` không quá 5 phút sẽ chờ rồi thử lại tối đa 3 lần cho bài hiện tại.
Hạn mức chờ dài/không rõ, lỗi key, mất mạng hoặc timeout sẽ tạm dừng, giữ nguyên các bài chờ.
Lỗi cấu trúc/bằng chứng ghi nhận ở bài tương ứng và tiếp tục bài khác. Muốn thử lại bài lỗi,
bấm Phân tích tất cả lần nữa; kết quả hợp lệ đã có sẽ dùng cache. Có thể đổi cấu hình khi đã tạm dừng;
các bài còn lại dùng cấu hình hiện tại, mỗi kết quả vẫn lưu model/cấu hình riêng.

Key lưu ở `data/.groq-config.json`, được mã hóa bằng Windows DPAPI trên Windows
(chỉ tài khoản Windows đã lưu mới giải mã được). Trên hệ khác, file có quyền `0600`
và không mã hóa. Key không trả về trình duyệt, không ghi vào SQLite/snapshot/xuất JSONL.
Thư mục `data/` được Git bỏ qua; không chia sẻ file cấu hình hoặc file `.env` có key.
Cũng có thể dùng biến môi trường `GROQ_API_KEY`; key lưu qua giao diện được ưu tiên.
**Xóa key đã lưu** chỉ xóa key trong file, không xóa biến môi trường.

Chỉ khi bấm phân tích, backend mới gửi văn bản tới Groq; token được tính theo tài khoản
của bạn. Không tự chạy AI trong lúc thu thập hoặc khi mở trang. Cache tránh gọi lại
cùng đầu vào/cấu hình; nút phân tích lại bằng API chủ động tạo yêu cầu mới.
Kết quả của bài đã lưu nằm ở `groq_assessments`; văn bản dán thử chỉ được cache tạm
trong RAM (tối đa 32 mục), mất khi dừng server. Mỗi kết quả lưu model, phiên bản/hash
prompt, đầu vào đã xử lý, cấu hình và token usage. Dữ liệu dài có thể bị cắt và có cảnh báo.

Đầu vào gồm nội dung bài, **chữ OCR đã có** trong ảnh bài và tùy chọn bình luận
khớp URL tài khoản tác giả (gồm reply/chữ OCR của chúng). Không gửi ảnh gốc, bình luận
người khác, điểm luật hoặc nhãn thủ công. Tùy chọn che thông tin không loại bỏ mọi dữ liệu
cá nhân (ví dụ tên nằm trong văn bản); luôn xem trước nếu nội dung nhạy cảm.
Groq hỗ trợ phân biệt bài tìm việc, tuyển dụng, đầu tư và cảnh báo; đề xuất vẫn có thể sai.
Trích dẫn được đối chiếu sau khi chuẩn hóa Unicode/khoảng trắng và được lưu bằng
đoạn gốc thực tế trong đầu vào. Khác nội dung, số tiền, dấu tiếng Việt hoặc sai nguồn
vẫn bị từ chối; không dùng so khớp gần đúng để chấp nhận bằng chứng AI bịa ra.
Lỗi hiển thị rõ nhóm nguyên nhân (JSON, cấu trúc, nguồn trích dẫn, nội dung trích dẫn
hoặc hết giới hạn token). Kết quả không hợp lệ không được lưu và không tự gọi lại API.

Tích hợp dùng HTTPS từ thư viện chuẩn, không cần cài thêm SDK. Các model được chọn
hỗ trợ [Structured Outputs của Groq](https://console.groq.com/docs/structured-outputs).
Lỗi xác thực, giới hạn 429 và timeout được hiển thị để bạn xử lý, không tự gửi lại yêu cầu.

## Cài đặt lần đầu

Môi trường đã kiểm thử: **Windows, PowerShell, Python 3.13 và Google Chrome**.
Project dùng Chrome đã cài trên máy, không yêu cầu tải Chromium riêng.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Chỉ tạo .env khi chưa có, giữ nguyên cấu hình đang dùng.
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath .env.example -Destination .env
}
```

Nếu không có lệnh `py`, dùng đường dẫn tới Python 3.13 đã cài để tạo môi trường.
Các lần chạy sau dùng `.\.venv\Scripts\python.exe` để tránh nhầm Python khác
hoặc bí danh Microsoft Store của Windows.

Cấu hình mặc định trong `.env.example`:

```dotenv
USE_SYSTEM_CHROME=0
USE_LOCAL_BROWSER=1
CHROME_USER_DATA_DIR=fb_profile
CHROME_PROFILE_DIRECTORY=Default
BROWSER_CDP_URL=http://127.0.0.1:9223
OCR_MODEL_DIR=data/models/easyocr
```

Đường dẫn tương đối được tính từ thư mục project. Nếu Chrome nằm ở vị trí khác,
thêm `CHROME_EXECUTABLE` trỏ tới `chrome.exe`.
Biến môi trường của tiến trình được ưu tiên hơn `.env`; `.env` cạnh `main.py`
được ưu tiên hơn `.venv/.env`.

`requirements.txt` khai báo Playwright, Pydantic, python-dotenv, EasyOCR, OpenCV,
NumPy, Pillow và PyTorch. Các thư viện phụ được pip cài tự động.

## Đăng nhập Facebook và dùng giao diện

1. Chạy `web --open` hoặc bấm **Mở Chrome** trên giao diện.
2. Đăng nhập Facebook trong Chrome của project nếu cần.
3. Nhập mỗi từ khóa hoặc URL Facebook trên một dòng. **Tự nhận diện** cho phép
   trộn từ khóa, URL cá nhân/Trang và URL nhóm.
4. Chọn số bài tối đa mỗi nguồn và số bình luận gốc mỗi bài.
5. Bật **Đọc chữ trong ảnh (OCR)** nếu cần, rồi bấm **Bắt đầu thu thập**.
6. Mở **Bài viết** để lọc theo nội dung, tác giả, nguồn hoặc mức rủi ro.
   Chọn một bài rồi chuyển giữa các tab **Nội dung**, **Bình luận**, **Ảnh & OCR**.

Giao diện có năm trang dùng chung thanh điều hướng.

Giao diện dùng hệ màu, phân cấp chữ và thành phần theo định hướng
[Google Material Design 3](https://m3.material.io/). Trên điện thoại, năm mục chính
chuyển thành thanh điều hướng phía dưới. Bấm Phân tích để xổ menu con theo
chiều dọc ngay trong thanh điều hướng, đẩy các mục phía sau xuống. Menu con
không có khung cuộn riêng: toàn bộ thanh menu bên trái cuộn độc lập với nội dung
bên phải. Bấm lại Phân tích hoặc nhấn Escape trong menu để thu gọn.
Trên máy tính, trạng thái mở và vị trí cuộn của menu được giữ khi chuyển chức năng
trong cùng tab trình duyệt. Trên điện thoại, menu đóng sau khi chọn trang để hiện nội dung.
Nút đổi giao diện sáng/tối nằm trên tiêu đề trang khi dùng điện thoại.
Bạn có thể dùng phím Tab để đi qua các điều khiển, liên kết bỏ qua menu để đến
nội dung, và Escape để đóng menu Phân tích.

Trang **Quản lý từ khóa** có tìm kiếm không dấu, lọc theo nhóm/trạng thái và
phân trang 10 từ khóa. Các tùy chọn thu thập nâng cao được thu gọn mặc định.
Trang **Ngưỡng chấm điểm** hiển thị ba khoảng điểm và tách tham số nâng cao
khỏi cấu hình ngưỡng thường dùng.

| Trang | Chức năng |
| --- | --- |
| [Dashboard](http://127.0.0.1:8765/dashboard) | Thống kê theo ngày thu thập và nguồn, xem bài gắn cờ chờ duyệt, theo dõi OCR và xuất báo cáo CSV |
| [Thu thập](http://127.0.0.1:8765/) | Thiết lập nguồn, giới hạn, OCR; theo dõi tiến độ, mở nhật ký và dừng lượt chạy |
| [Bài viết](http://127.0.0.1:8765/posts) | Tìm kiếm, lọc nguồn/rủi ro, phân trang và xem chi tiết cạnh danh sách |
| [Phân tích](http://127.0.0.1:8765/analysis) | Mở rộng mục **Phân tích** trên thanh menu để chọn Tổng quan, Duyệt bài và các trang chức năng riêng |
| [Lịch sử](http://127.0.0.1:8765/history) | Lọc lượt chạy theo nguồn, trạng thái, thời gian; xem kết quả, cấu hình và lỗi đã lưu |

Danh sách chỉ hiển thị trích đoạn ngắn; nội dung đầy đủ nằm trong khung chi tiết.
Bấm mục **Phân tích** trên menu bên trái để mở hoặc thu gọn các menu con.
Chọn trực tiếp chức năng cần dùng. Mỗi trang có hướng dẫn riêng và mục đang xem được đánh dấu trên menu.
Các tùy chọn thu thập nâng cao và thống kê chi tiết được thu gọn mặc định.
Trên điện thoại, điều hướng nằm ở cạnh dưới; chọn bài để mở khung chi tiết.

Nút **Dừng thu thập** yêu cầu kết thúc tác vụ và lưu kết quả đã có.
Giao diện chạy một lượt tại một thời điểm. Lịch sử lượt cào lưu trong database;
nhật ký chi tiết nằm tại `data/logs/scraper.log`.

Chrome dùng hồ sơ riêng `fb_profile/Default` để giữ phiên Facebook.
Không cần đăng nhập Google hoặc bật đồng bộ Chrome. Khi phiên hết hạn hoặc
Facebook yêu cầu xác minh, đăng nhập/xác minh trực tiếp rồi chạy lại.

Mở riêng Chrome:

```powershell
.\.venv\Scripts\python.exe main.py browser --open
```

Các tab do collector tạo được đóng khi xử lý xong; Chrome được giữ lại.
Không chạy đồng thời nhiều collector trên cùng hồ sơ.

Mở [giao diện cục bộ](http://127.0.0.1:8765/) sau khi khởi động để xem các trang.
Database, dữ liệu thu thập, ảnh chụp màn hình có dữ liệu thật, profile Chrome và
file `.env` được giữ cục bộ, không đưa vào Git. Repository có `.env.example`
và dữ liệu tổng hợp trong `tests/fixtures/` để thiết lập và kiểm thử.

## Thu thập bằng CLI

### Tìm bài theo từ khóa

```powershell
.\.venv\Scripts\python.exe main.py posts --keyword "việc làm online tại nhà" --max-posts 5 --comments 10
```

Có thể lặp `--keyword` để tìm nhiều từ khóa. `--max-posts` áp dụng cho mỗi nguồn.
Nhập tiếng Việt bình thường; chương trình tự mã hóa từ khóa trong URL.

| Tùy chọn | Tác dụng |
| --- | --- |
| `--recent` | Yêu cầu Facebook ưu tiên bài mới trong tìm kiếm |
| `--ocr` | Đọc chữ trong ảnh bài viết |
| `--gpu` | Yêu cầu dùng GPU cho OCR khi môi trường hỗ trợ |
| `--scam-filter` | Chỉ giữ bài qua bộ lọc dấu hiệu lừa đảo trước khi lưu |

Khi xây tập dữ liệu đánh giá, cần cả mẫu bình thường và mẫu có dấu hiệu.
Bỏ cờ `--scam-filter` khi thu bằng CLI và bỏ chọn **Chỉ giữ bài có dấu hiệu** trên giao diện.
Bộ lọc có thể loại nhiều mẫu bình thường và các biến thể lừa đảo chưa khớp quy tắc, làm thay đổi
thành phần dữ liệu được lưu. Nguồn, từ khóa và thứ tự kết quả Facebook
cũng ảnh hưởng đến phạm vi bài thu thập được.

### Thu thập cá nhân, Trang và nhóm

Thay URL minh họa bằng nguồn thực tế:

```powershell
# Chỉ lấy thông tin giới thiệu.
.\.venv\Scripts\python.exe main.py entity "https://www.facebook.com/ten.tai.khoan" --type profile --info-only

# Thu thập một Trang.
.\.venv\Scripts\python.exe main.py entity "https://www.facebook.com/ten.trang" --type page --max-posts 5 --comments 10

# Thu thập nhóm công khai.
.\.venv\Scripts\python.exe main.py entity "https://www.facebook.com/groups/ID_NHOM" --type group --max-posts 5 --comments 10
```

Có thể truyền nhiều URL cùng loại. `--info-only` hoặc `--max-posts 0` chỉ lấy
thông tin nguồn. Nhóm phải được xác định là công khai; bài cá nhân cần có nhãn
chia sẻ công khai để collector thu thập.

### Tìm cá nhân/nhóm theo từ khóa

```powershell
.\.venv\Scripts\python.exe main.py search "Python Việt Nam" --type group --max-results 10
```

`search` tìm URL và đọc thông tin giới thiệu; dùng `posts` để tìm nội dung bài.
`--type` của `search` nhận `profile`, `group` hoặc `both`.

### Bình luận và phản hồi

`--comments 10` yêu cầu **10 bình luận gốc** mỗi bài. Phản hồi được lấy kèm,
tối đa 20 phản hồi mỗi luồng, không tính vào giới hạn bình luận gốc.

Bộ đọc chọn **Tất cả bình luận** khi có menu, tải thêm và cuộn vùng hội thoại.
Facebook có thể không hiển thị toàn bộ bình luận; số tổng có thể gồm phản hồi
hoặc nội dung không truy cập được.

Trạng thái và lý do thiếu được lưu để phân biệt đạt giới hạn, chưa đầy đủ,
không truy cập được hoặc thiếu permalink. Thu lại cùng ID cập nhật bản ghi;
bình luận cũ được giữ nên tổng tích lũy có thể lớn hơn giới hạn một lượt.

## OCR tiếng Việt và tiếng Anh

Chuẩn bị model sau khi cài thư viện:

```powershell
.\.venv\Scripts\python.exe main.py ocr --prepare
.\.venv\Scripts\python.exe main.py ocr --check
```

`--prepare` tải và thử nạp model. `--check` kiểm tra sự hiện diện của thư viện
và liệt kê model đã có, không tải model.

Model mặc định nằm tại `data/models/easyocr`, đổi bằng `OCR_MODEL_DIR`.
Lần tải đầu cần Internet; những lần đọc sau dùng model cục bộ.
OCR chạy trên CPU mặc định; GPU là tùy chọn.

Khi bật OCR trong giao diện, nhật ký hiển thị lần lượt bước nạp thư viện/model,
OCR sẵn sàng và kết nối Chrome trước khi bắt đầu đọc nguồn. Có thể chạy
`ocr --prepare` trước để hoàn tất tải model ngay từ bước thiết lập.

```powershell
# Đọc một ảnh, chỉ in kết quả, không thêm ảnh vào database.
.\.venv\Scripts\python.exe main.py ocr --image ".\anh_can_doc.png"

# OCR ảnh đã tải, lưu SQLite/JSONL và phân tích lại bài bị ảnh hưởng.
.\.venv\Scripts\python.exe main.py ocr --pending

# Giới hạn theo khóa Facebook của bài.
.\.venv\Scripts\python.exe main.py ocr --pending --post POST_KEY

# Đọc lại cả ảnh đã xử lý.
.\.venv\Scripts\python.exe main.py ocr --pending --force
```

Thay `POST_KEY` bằng khóa bài thực tế. `--post` và `--force` chỉ dùng với
`--pending`. Lệnh này xử lý file ảnh đã tải, không tự tải media chỉ có URL.

Kết quả gồm chữ, URL, số điện thoại, độ tin cậy, hash ảnh, phiên bản và trạng thái
`ok` / `empty` / `error`. Ảnh lỗi không xóa kết quả OCR cũ và được thử lại
trong lần chạy sau. Ảnh đã xử lý với cùng nội dung/cấu hình được bỏ qua nếu không
dùng `--force`.

Bộ đọc hỗ trợ đường dẫn tiếng Việt trên Windows, chiều ảnh EXIF, ảnh trong suốt,
phóng to ảnh nhỏ và tăng tương phản. Chữ nhỏ, ảnh mờ hoặc nền phức tạp vẫn có thể
đọc sai. Độ tin cậy OCR không phải độ chính xác của kết luận lừa đảo.

## Phân tích dấu hiệu lừa đảo

Pipeline chuẩn hóa nội dung bài và chữ OCR, trích xuất thông tin liên hệ,
thu nhập/lợi nhuận rồi đối chiếu bộ luật có trọng số. Có xét phủ định, ngữ cảnh
cảnh báo, nhóm dấu hiệu tương đương và các tổ hợp dấu hiệu.

Ngưỡng mặc định: **thấp dưới 25**, **trung bình từ 25 đến 59**, **cao từ 60**;
điểm tối đa 100. Có thể đổi cấu hình trên trang Phân tích.
Điểm dùng để ưu tiên kiểm tra, không phải xác suất bài viết là lừa đảo.

Bình luận được tổng hợp riêng cho người duyệt. Nội dung và OCR trong bình luận có URL tài khoản
khớp tác giả bài được xét với hệ số mặc định 0,7. Tên hiển thị trùng nhau chưa đủ để xác nhận tác giả.
Chữ OCR của ảnh bài viết tiếp tục tham gia chấm điểm với hệ số nguồn 1.
Các chức năng khác gồm tra cứu thực thể, thống kê và duyệt thủ công.
Groq hỗ trợ giải thích ngữ cảnh, đề xuất kết quả và trích bằng chứng theo yêu cầu.
Điểm 0–100 do bộ luật tính; đề xuất AI và quyết định của người duyệt được lưu riêng.
Không có bước huấn luyện, chia tập hoặc tự hiệu chỉnh ngưỡng từ dữ liệu có nhãn.
Ngưỡng được chỉnh thủ công tại **Phân tích → Ngưỡng chấm điểm**.

Giao diện web phân tích sau lượt thu thập. Với CLI `posts` hoặc `entity`,
chạy phân tích riêng sau khi thu thập:

```powershell
.\.venv\Scripts\python.exe main.py analyze run
.\.venv\Scripts\python.exe main.py analyze list --level HIGH
.\.venv\Scripts\python.exe main.py analyze report
```

`ocr --pending` tự phân tích lại bài có media được xử lý.
Mỗi lần đánh giá lưu phiên bản, cấu hình, bằng chứng và đầu vào;
nhãn thủ công được lưu riêng với dự đoán.

Xem [Hướng dẫn phân tích](docs/PHAN_TICH_LUA_DAO.md) và
[Schema v7, lịch sử đánh giá và nhãn](docs/SCHEMA_V7.md).

## Dữ liệu và lưu trữ

| Vị trí | Nội dung |
| --- | --- |
| `data/posts.db` | SQLite, nguồn dữ liệu chính |
| `data/*.jsonl` | Snapshot của các bảng được hỗ trợ xuất |
| `data/images/` | Ảnh đã tải |
| `data/models/easyocr/` | Model OCR |
| `data/logs/scraper.log` | Nhật ký lỗi |
| `data/.author-key` | Khóa tạo định danh tác giả giả danh ổn định |
| `fb_profile/` | Hồ sơ Chrome chứa phiên Facebook |

SQLite lưu bài, nguồn, bình luận, media, phiên bản bài và kết quả phân tích.
Schema v7 bổ sung lịch sử lượt cào, liên kết bài–từ khóa/nguồn, lịch sử đánh giá,
nhãn và thực thể trích xuất.

Dữ liệu được commit theo từng bước; JSONL xuất khi kết thúc lượt.
Nếu tiến trình bị tắt cưỡng bức, xuất lại snapshot từ SQLite:

```powershell
.\.venv\Scripts\python.exe main.py storage --export-jsonl
.\.venv\Scripts\python.exe main.py storage --runs
```

SQLite dùng WAL nên có thể xuất hiện `posts.db-wal` và `posts.db-shm`; giữ chúng
khi database đang được sử dụng. Trước khi nâng schema, migration tạo bản sao lưu
`posts.before-v*-*.db`. Nếu JSONL bị khóa, có thể có file `*.pending.jsonl`;
xem vị trí và lỗi trong log.

Trong database, `posts.id` và `comments.id` là ID nội bộ; khóa Facebook nằm ở
`post_key` và `comment_key`. Trường `post_id`/`comment_id` trong DTO của collector
có thể mang nghĩa khác với khóa ngoại trong SQLite.
Đường dẫn ảnh thường được lưu tương đối với thư mục `data/`.

Xem [Các bảng nền tảng và ví dụ JOIN](docs/DATABASE_SCHEMA.md) cùng
[Phần mở rộng schema v7](docs/SCHEMA_V7.md).

Khi chia sẻ project, loại dữ liệu thu thập, `.env`, `.venv/` và `fb_profile/`
khỏi bản chia sẻ. Giữ `data/.author-key` khi di chuyển database cần duy trì cùng
định danh tác giả.

## Cấu trúc mã nguồn

```text
fbbtl-main/
├── main.py                 # Điều phối CLI
├── start_ui.cmd            # Mở web và Chrome trên Windows
├── requirements.txt
├── .env.example
├── fb_scraper/
│   ├── browser/            # Khởi động và kết nối Chrome
│   ├── posts/              # Bài, bình luận, tải ảnh
│   ├── entities/           # Thông tin cá nhân/Trang/nhóm
│   ├── search/             # Tìm URL đối tượng
│   ├── common/             # Mô hình dữ liệu, URL, engine OCR
│   ├── ocr/                # CLI và OCR ảnh đã lưu
│   ├── analysis/           # Bộ luật, điểm, nhãn, thống kê và theo dõi nguồn
│   ├── storage/            # SQLite, migration và xuất dữ liệu
│   └── web/                # HTTP server, worker và giao diện
├── tests/
├── scripts/
└── docs/
```

Các lệnh hiện có: `web`, `browser`, `posts`, `entity`, `search`, `ocr`,
`analyze`, `storage` và `monitor`. `monitor` thu thập các nguồn được đánh dấu
theo dõi; xem trợ giúp trước khi cấu hình chạy lặp.

```powershell
.\.venv\Scripts\python.exe main.py --help
.\.venv\Scripts\python.exe main.py posts --help
.\.venv\Scripts\python.exe main.py monitor --help
```

[Hướng dẫn đọc code](docs/HUONG_DAN_DOC_CODE.md) giải thích luồng chương trình,
`async/await`, generator, Pydantic và JavaScript đọc giao diện.

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -X utf8 -B -m unittest discover -s tests -t . -p "test_*.py" -v
.\.venv\Scripts\python.exe scripts/check_code_size.py
```

Kiểm thử dùng database tạm, mock và HTML cục bộ, không thu thập Facebook.
Các ca DOM dùng Chrome headless với hồ sơ tạm. Một số ca có thể bị bỏ qua nếu thiếu
Chrome, Node.js hoặc thư viện ảnh. Kiểm thử OCR tự động không tải model;
dùng `ocr --image` để kiểm tra nhận diện thực tế.

`check_code_size.py` kiểm tra mỗi file Python do project quản lý dưới 300 dòng,
tính cả dòng trống và chú thích; không quét thư viện trong `.venv/`.

## Xử lý lỗi thường gặp

| Hiện tượng | Cách xử lý |
| --- | --- |
| `python` mở Microsoft Store hoặc sai môi trường | Dùng `.\.venv\Scripts\python.exe` |
| Không thấy Python trong `.venv` | Tạo môi trường và cài thư viện theo mục Cài đặt lần đầu |
| Cổng 8765 đang dùng | Kiểm tra server đã chạy, hoặc dùng `web --port 8766` và mở cổng tương ứng |
| Chưa đăng nhập hoặc gặp checkpoint | Mở Chrome của project, đăng nhập/xác minh trực tiếp rồi thử lại |
| Sai hồ sơ Chrome hoặc không kết nối được | Kiểm tra `.env`, cổng 9223 và `CHROME_USER_DATA_DIR`; nếu hồ sơ đang mở thủ công không có CDP, đóng cửa sổ đó để project mở lại |
| OCR thiếu thư viện hoặc model | Cài `requirements.txt`, chạy `ocr --prepare`, sau đó `ocr --check` |
| Thiếu bình luận | Xem trạng thái/lý do trong chi tiết bài; kiểm tra permalink, quyền xem và giao diện Facebook |
| Thu thập dừng bất thường | Xem `data/logs/scraper.log` và lịch sử lượt cào; dữ liệu đã commit vẫn nằm trong SQLite |

Bộ thu thập phụ thuộc giao diện Facebook; thay đổi DOM có thể làm thiếu trường
hoặc cần cập nhật bộ đọc. Bài chỉ có ảnh, video hoặc chữ quá ngắn cũng có thể chưa
được bộ đọc hiện tại nhận diện đầy đủ.
# SIUUUUU
