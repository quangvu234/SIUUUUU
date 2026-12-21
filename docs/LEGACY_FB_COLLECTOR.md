> Tài liệu lưu trữ của phiên bản phát hiện lừa đảo trước khi chuyển sang OSINT. Đọc README.md cho phiên bản hiện tại.

# FB Collector

Ứng dụng Python thu thập bài viết Facebook công khai, bình luận và ảnh, sau đó
phân tích dấu hiệu lừa đảo tuyển dụng/đầu tư bằng AI qua FreeLLMAPI.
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
hoặc phân tích lại. `web` không có `--open` chỉ in địa chỉ và thoát khi đã có server.
Nếu cổng bị ứng dụng khác chiếm, dùng `--port 8766` hoặc giải phóng cổng đó.

## Chọn công cụ crawl

Trang **Thu thập → Công cụ thu thập** cho chọn đúng một crawler:

| Công cụ | Cách hoạt động |
|---|---|
| **Playwright · DOM** (mặc định) | Bộ trích xuất hiện có; không dùng token AI để điều hướng |
| **Browser Use · AI** | Dùng model qua FreeLLMAPI để điều hướng, đọc bài và gọi công cụ lưu bài đã đối chiếu với trang thật |

Cài thêm thư viện tùy chọn vào môi trường dự án:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pip install -r requirements-browser-use.txt
```

Tích hợp ghim **browser-use 0.13.11** để khớp Pydantic/Pillow/python-dotenv hiện tại.
API của Browser Use 1.x khác 0.x; không tự nâng phiên bản khi chưa cập nhật adapter.
Mã upstream: [browser-use/browser-use, bản 0.13.11](https://github.com/browser-use/browser-use/tree/0.13.11).

1. Cấu hình Unified API key và Base URL ở **Phân tích → Phân tích AI**.
2. Ở Thu thập, chọn **Browser Use · AI**, nhập model/profile điều khiển trình duyệt,
   ví dụ `auto:browser-agent` nếu đã tạo profile này trong FreeLLMAPI.
3. Chọn giới hạn bước AI trên mỗi nguồn (mặc định 20, tối đa 200), nhập nguồn và số bài.
   Có thể bắt đầu với 3–5 bài; số bước và số bài là hai giới hạn khác nhau.
4. Bật **AI · FreeLLMAPI** nếu muốn phân tích sau thu thập, rồi bấm bắt đầu.

Model crawl độc lập với model phân tích. **Browser Use dùng token ngay khi crawl**,
kể cả khi không bật phân tích bài sau thu thập. Nội dung DOM của trang được gửi
tới model qua gateway; tùy chọn che liên hệ của phần phân tích không áp dụng cho bước crawl.
Không dùng Browser Use Cloud và không cần key Browser Use riêng; adapter tắt telemetry,
cloud sync, ảnh gửi model và lượt AI judge. Model cần trả đúng cấu trúc hành động của Browser Use.
Hạn mức, khả năng của model và thay đổi giao diện Facebook vẫn có thể làm crawl thất bại.

Luồng Browser Use dùng `Agent` thật để chọn hành động qua FreeLLMAPI:

1. Playwright mở nguồn trong tab Chrome riêng và đưa tab thu thập ra trước.
2. AI gọi `collect_visible_posts` để đọc các card tại nguồn và lưu từng bài được xác minh.
3. AI gọi `scroll`, rồi đọc tiếp để lấy các bài mới. Nhật ký hiển thị từng thao tác.
4. Chỉ mở permalink bằng `navigate` khi cần đọc riêng một bài. Không bắt buộc mở
   mọi permalink trước khi lưu nội dung đã có trên feed.

Bộ đọc ràng buộc bài với đúng nguồn và card: permalink phải có trong card, nội dung,
tác giả, thời gian và ảnh phải khớp dữ liệu quan sát. Nhóm phải được xác minh công khai;
kết quả được dùng lại trong cùng nguồn. Bài ẩn danh vẫn được nhận trong nhóm công khai.
Không xác minh được thì bỏ qua và ghi lý do. Bộ đọc vẫn phụ thuộc DOM Facebook.
Prompt/DOM/lịch sử gửi AI đã được thu gọn; request vượt **40 KB** bị chặn trước khi gửi.
Giới hạn byte không bảo đảm phù hợp với mọi giới hạn token của nhà cung cấp.
Thời gian chờ mỗi yêu cầu AI dùng đúng cấu hình FreeLLMAPI đã lưu (mặc định 90 giây),
không tự ép xuống 40 giây làm cắt ngang chuỗi fallback của gateway.
Không retry tại SDK; lỗi gateway/hạn mức/đầu vào quá lớn dừng lượt chạy, giữ bài đã lưu
và không tiếp tục gửi các nguồn còn lại hay tự chạy phân tích AI sau đó.
Sau khi mở nguồn, ứng dụng chờ nội dung bằng DOM tại máy tối đa khoảng 30 giây,
trước khi khởi động SDK/gọi model. Chỉ có khung `role=main` rỗng chưa được coi là đã tải.
Nếu trang trắng, còn tải, yêu cầu đăng nhập hoặc bị chặn, lượt chạy dừng với lý do cụ thể
và không gửi thêm yêu cầu AI hay chuyển sang phân tích 0 bài. Sau mỗi thao tác, trang
đang tải lại cũng được chờ tại máy trước lượt model tiếp theo. Bốn lần đọc không thu thêm bài sẽ kết thúc
để tránh lặp vô hạn. Không báo thành công nếu chưa có thao tác thu thập.
Không đọc được card chưa có nghĩa nguồn rỗng: agent được hướng dẫn kiểm tra permalink
thật và mở riêng bài khi cần.
Các khối `role=article` không có permalink hoặc bị ẩn không được dùng để chặn bước
tìm card trong feed/message; bộ đọc tiếp tục các cách nhận diện còn lại.
Bộ đọc bỏ qua hộp Thông báo/modal ẩn khi tìm permalink và đối chiếu bằng chứng.
Schema bắt buộc đúng một hành
động có công cụ; `action: []`/`action: [{}]` bị từ chối ngay ở lớp model để không đi
vào cơ chế tự retry phản hồi rỗng của SDK. Không tự đoán hành động từ phần giải thích.
Lỗi **503** từ nhà cung cấp vẫn cần đợi hoặc đổi model/profile trong FreeLLMAPI.
Nếu ưu tiên tốc độ thu thập, chọn **Playwright · DOM**, rồi chọn AI ở bước phân tích.

Browser Use kết nối cùng Chrome/hồ sơ đăng nhập đã được project kiểm tra. Agent chỉ
thấy một tab riêng của lượt crawl qua relay CDP cục bộ; tab giao diện và các tab khác
không được công bố cho agent và không bị bộ kiểm soát tên miền của SDK đóng.
Tab thu thập được dùng lại cho agent; điều hướng dùng Playwright theo sự kiện `commit`,
giống crawler DOM, để không phụ thuộc `DOMContentLoaded` của ứng dụng Facebook.
Mở nguồn tối đa hai lượt, 30 giây/lượt; kết nối SDK có giới hạn 15 giây và thông báo
tiến trình riêng. Các lỗi này dừng trước khi gọi AI. Tab tạm để xác minh nhóm hoặc
đọc bình luận vẫn có thể xuất hiện trong lúc bổ sung dữ liệu và được đóng sau đó.
Lỗi kết nối tạm thời như `ERR_INTERNET_DISCONNECTED`, `ERR_NETWORK_CHANGED` hoặc
`ERR_CONNECTION_RESET` được thử lại một lần sau 1 giây. Nếu vẫn lỗi, giao diện giữ
mã lỗi mạng cụ thể; thông báo không mặc định khẳng định đã thử hai lượt cho mọi lỗi.
Trên Windows, worker dùng `PeekNamedPipe` để chờ lệnh Dừng và chỉ đọc khi có dữ liệu.
Cách này tránh deadlock khi watchdog của Browser Use nạp `imageio`/NumPy trong lúc
pipe điều khiển vẫn mở. Kiểm thử worker giữ pipe mở trong toàn bộ lượt thu thập,
dùng Chrome và SDK thật với trang/model giả; không chỉ kiểm tra kết nối độc lập.
Nếu báo Chrome không phản hồi đầy đủ khi kết nối CDP, đóng và mở lại cửa sổ Chrome
của project rồi thử lại. Cổng CDP vẫn trả lời không có nghĩa mọi tab đều phản hồi;
không cần xóa `fb_profile` hoặc dữ liệu đăng nhập để xử lý trường hợp này.
Relay chỉ mở trên loopback với đường dẫn ngẫu nhiên và đóng cùng lượt xử lý nguồn.
Agent chỉ
được cấp các công cụ điều hướng/đọc, cuộn/chờ và mở rộng “Xem thêm”; không cấp nhập liệu, click
tùy ý, chạy JavaScript tùy ý, đọc/ghi file hay upload. Công cụ lưu chỉ nhận bài đang mở
đúng permalink hoặc card đã ràng buộc tại nguồn, đối chiếu nguyên văn và trạng thái công khai.
Nhóm phải được xác minh công khai trước khi chạy agent.
Bài lưu ngay qua pipeline chung; bình luận/reply, ảnh và OCR tiếp tục dùng các module
hiện có. Vì vậy phần bổ sung này vẫn có thể bị ảnh hưởng khi DOM bình luận/ảnh thay đổi.
Nếu không xác minh được dữ liệu, adapter bỏ qua hoặc báo lỗi, không tự bịa trường còn thiếu.
`list_post_links` kích hoạt việc hiển thị link thời gian bị ẩn, chuẩn hóa permalink
và giữ URL đầy đủ trong bộ nhớ agent. Nếu AI đọc cùng một danh sách link ba lần mà
không có bài mới hoặc thay đổi danh sách, lượt xử lý nguồn dừng để hạn chế dùng token.

Nút Dừng ngắt agent và giữ các bài đã lưu. Nếu sau 5 giây worker chưa phản hồi,
server kết thúc cây tiến trình worker, dọn các tab do lượt crawl tạo và giải phóng
khóa AI để có thể bắt đầu lượt mới. Chrome, tab khác và phiên đăng nhập được giữ.
Khi lỗi hoặc hết giới hạn bước, không tự
chuyển sang crawler khác. Lịch sử lưu công cụ, model crawl và giới hạn bước trong
`crawl_runs.config`. Chọn Browser Use không tự đánh dấu bài “đã phân tích AI”; dấu đó
chỉ xuất hiện khi thực sự có kết quả phân tích AI được lưu.

## Chọn phân tích khi bắt đầu crawl

Hệ thống **chỉ phân tích bằng AI**. Trang Thu thập có ô **AI · FreeLLMAPI**:

- Bật: lưu bài, bình luận, ảnh/OCR rồi phân tích các bài thuộc lượt đó qua `post_hits.run_id`.
- Tắt: chỉ thu thập và lưu; có thể mở Phân tích AI để phân tích sau.

Chọn model/profile cho lượt này, ví dụ `auto`, `auto:scam-fast`, `auto:scam-deep`.
Lựa chọn không thay cấu hình chung. Nút tải danh sách model chỉ đọc danh sách, không suy luận.
Muốn bật AI cần lưu Unified API key trong **Phân tích → Phân tích AI** trước.

Kết quả gồm nhận định **Có dấu hiệu lừa đảo / Có vẻ hợp lệ / Chưa đủ thông tin**,
mục đích bài, lý do, trích dẫn bằng chứng và dữ kiện còn thiếu. Bài đã có kết quả
hiện dấu **Đã phân tích bằng: AI**. Nội dung thay đổi sẽ hiện **Cần phân tích lại**;
kết quả cũ vẫn được giữ trong lịch sử nhưng không tính vào cảnh báo hiện hành.

Dashboard chỉ thống kê kết quả AI mới nhất còn phù hợp với dữ liệu.
Dashboard hiển thị đủ ba mức: **Cao** (AI thấy dấu hiệu lừa đảo), **Trung bình**
(AI chưa chắc chắn/cần thêm thông tin), **Thấp** (AI nhận định có vẻ hợp lệ).
Mỗi mức có số lượng, tối đa 5 bài xem trước và liên kết xem toàn bộ theo cùng bộ lọc ngày/nguồn.
Mở bài hoặc xem bằng chứng chỉ đọc lịch sử đã lưu, không gọi model.
Từ khóa tìm kiếm vẫn được dùng để thu thập; không có điểm 0–100, ngưỡng luật,
bộ lọc dấu hiệu trước khi lưu hay gán nhãn train/test.

AI nghỉ 15 giây giữa các yêu cầu mới, dùng cache khi đầu vào/cấu hình/model không đổi.
Lỗi hạn mức, kết nối hoặc nhà cung cấp sẽ dừng gửi thêm bài và giữ dữ liệu đã lưu.
Nút Dừng kết thúc trước bài tiếp theo; nếu worker treo quá 5 giây, server kết thúc
riêng worker để có thể bắt đầu lượt mới. Kết quả chưa commit có thể chưa được lưu.

## Phân tích bằng AI

1. Chạy giao diện, mở **Phân tích → Phân tích AI** tại
   [http://127.0.0.1:8765/analysis/ai](http://127.0.0.1:8765/analysis/ai).
2. Nhập **Unified API key FreeLLMAPI**, Base URL và model/profile, rồi bấm **Lưu cấu hình**.
   Để trống ô key khi chỉ đổi tùy chọn.
3. Bấm **Kiểm tra kết nối** để đọc danh sách model, không tạo yêu cầu suy luận.
4. Chọn bài đã thu thập hoặc dán văn bản. Bấm **Xem nội dung sẽ gửi** để kiểm tra
   văn bản sau khi che thông tin liên hệ và giới hạn độ dài.
5. Bấm **Phân tích bằng FreeLLMAPI**. Xem đề xuất, bằng chứng, dữ kiện còn thiếu;
   mở bài để đối chiếu nội dung gốc và lịch sử phân tích.

### Kết nối FreeLLMAPI

Mở ứng dụng [FreeLLMAPI](https://github.com/tashfeenahmed/freellmapi) và cấu hình
key của các nhà cung cấp trong đó. Trong FB Collector, điền các trường kết nối FreeLLMAPI:

| Trường | Giá trị |
|---|---|
| OpenAI base URL | `http://127.0.0.1:31415/v1` (đối chiếu Keys → Unified API key của gateway) |
| Unified API key | Bấm **Copy** trong FreeLLMAPI rồi dán trực tiếp vào ô key của FB Collector |
| Model hoặc profile | `auto` dùng chuỗi dự phòng đã cấu hình; hoặc `auto:tên-profile` / ID model |

Bấm **Lưu cấu hình → Kiểm tra kết nối**, rồi thử một bài. Kiểm tra kết nối chỉ gọi
`GET /v1/models?available=true`, chưa xác minh được toàn bộ quá trình suy luận/JSON.
Gateway phải tiếp tục mở khi phân tích. URL chỉ chấp nhận HTTP trên máy cục bộ,
gồm cổng và `/v1`; không nhập đường dẫn `/chat/completions` vào ô base URL.

Kết quả qua gateway lưu model yêu cầu và model/provider thực tế khi có
header `X-Routed-Via`; cache được tách theo kết nối và cấu hình. JSON/bằng chứng vẫn
được kiểm tra tại backend trước khi lưu. Nếu model không hỗ trợ JSON Schema hoặc
trả sai bằng chứng, hãy chọn model khác trong gateway và chủ động thử lại.
FreeLLMAPI dùng hạn mức của nhà cung cấp bạn bật, không tạo thêm token miễn phí.

Project chỉ kết nối FreeLLMAPI. Cấu hình và hàng đợi cũ được chuyển sang `.ai-config.json`
và `.ai-batch.json`, giữ Unified key, model/profile và tiến độ. Key Groq trực tiếp không được
chuyển sang cấu hình mới. Bookmark `/analysis/groq` chuyển hướng sang `/analysis/ai`.
Lịch sử AI cũ vẫn được giữ trong bảng `groq_assessments` để tương thích dữ liệu hiện có.

Để phân tích toàn bộ database, bấm **Phân tích tất cả N bài viết**. Hàng đợi lấy tất cả
bài tại thời điểm bắt đầu, kể cả bài cũ ngoài trang đang xem hoặc ngoài kết quả tìm kiếm;
không giới hạn 50 bài. Danh sách chọn từng bài có **Trang trước / Trang sau**, 50 bài mỗi trang.

Hàng đợi xử lý tuần tự, dùng cache và nghỉ mặc định 15 giây giữa các yêu cầu mới.
Tiến độ hiển thị kết quả mới, cache, lỗi, bài còn chờ và token đã ghi nhận từ kết quả thành công
(không phải tổng chi phí tài khoản; phản hồi lỗi vẫn có thể đã tiêu token).
Đóng tab không dừng hàng đợi nếu server còn chạy. Bấm **Tạm dừng** để dừng sau yêu cầu hiện tại,
**Tiếp tục** để xử lý phần còn lại. Tiến độ lưu tại `data/.ai-batch.json`, không chứa API key
hoặc nội dung bài; sau khi khởi động lại server, hàng đợi chờ bạn bấm Tiếp tục.

Lỗi 429 có `Retry-After` không quá 5 phút sẽ chờ rồi thử lại tối đa 3 lần cho bài hiện tại.
Hạn mức chờ dài/không rõ, lỗi key, mất mạng, timeout hoặc lỗi upstream HTTP 5xx sẽ tạm dừng, giữ nguyên các bài chờ.
Lỗi cấu trúc/bằng chứng ghi nhận ở bài tương ứng và tiếp tục bài khác. Khi hàng đợi đã dừng,
bấm **Thử lại N bài lỗi** hoặc **Tiếp tục + thử lại N bài lỗi** nếu vẫn còn bài chờ.
Chỉ bài lỗi được xếp lại cùng những bài còn chờ; giữ nguyên bài thành công trong lượt đó,
kể cả khi prompt/model đã đổi. Không tự thử lại khi tải trang hoặc khởi động server.
Nếu tạo lượt mới bằng Phân tích tất cả, cache chỉ áp dụng khi đầu vào/cấu hình/prompt khớp.
Đổi phiên bản prompt có thể khiến lượt mới gọi lại API cho cả bài đã thành công.
Có thể đổi cấu hình khi đã tạm dừng;
các bài còn lại dùng cấu hình hiện tại, mỗi kết quả vẫn lưu model/cấu hình riêng.

Key lưu ở `data/.ai-config.json`, được mã hóa bằng Windows DPAPI trên Windows
(chỉ tài khoản Windows đã lưu mới giải mã được). Trên hệ khác, file có quyền `0600`
và không mã hóa. Key không trả về trình duyệt, không ghi vào SQLite/snapshot/xuất JSONL.
Thư mục `data/` được Git bỏ qua; không chia sẻ file cấu hình hoặc file `.env` có key.
Cũng có thể dùng biến môi trường `FREELLMAPI_API_KEY`; key lưu qua giao diện được ưu tiên.
**Xóa key đã lưu** chỉ xóa key trong file, không xóa biến môi trường.

Khi bấm phân tích hoặc chọn AI rồi bắt đầu crawl, backend gửi văn bản tới FreeLLMAPI;
với crawl, việc gửi bắt đầu sau khi đã lưu bài. Token được tính theo tài khoản của bạn.
Chỉ mở trang hoặc chọn thu thập không phân tích sẽ không chạy AI phân tích bài. Cache tránh gọi lại
cùng đầu vào/cấu hình; nút phân tích lại bằng API chủ động tạo yêu cầu mới.
Kết quả của bài đã lưu nằm ở `groq_assessments`; văn bản dán thử chỉ được cache tạm
trong RAM (tối đa 32 mục), mất khi dừng server. Mỗi kết quả lưu model, phiên bản/hash
prompt, đầu vào đã xử lý, cấu hình và token usage. Dữ liệu dài có thể bị cắt và có cảnh báo.

Đầu vào gồm nội dung bài, **chữ OCR đã có** trong ảnh bài và tùy chọn bình luận
khớp URL tài khoản tác giả (gồm reply/chữ OCR của chúng). Không gửi ảnh gốc, bình luận
người khác hoặc metadata nhãn từ tệp nhập. Tùy chọn che thông tin không loại bỏ mọi dữ liệu
cá nhân (ví dụ tên nằm trong văn bản); luôn xem trước nếu nội dung nhạy cảm.
AI hỗ trợ phân biệt bài tìm việc, tuyển dụng, đầu tư và cảnh báo; đề xuất vẫn có thể sai.
Từ prompt `facebook-review-v3`, văn bản được chia thành các đoạn liên tục có mã `quote_id`.
AI chọn `source_id` + `quote_id` từ danh sách trong request; backend lấy nguyên văn đoạn
tương ứng trước khi lưu. Nội dung chỉ gửi một lần, không nhân đôi danh sách trích dẫn.
Prompt giải thích đầy đủ 6 giá trị `intent`, schema cũng giới hạn enum; giá trị khác vẫn bị từ chối.
Mã đoạn không tồn tại hoặc sai nguồn vẫn bị từ chối, không suy đoán hay bỏ qua bằng chứng lỗi.
Phản hồi dạng trích dẫn trực tiếp vẫn được kiểm tra để tương thích model không tuân theo schema.
Trích dẫn được đối chiếu sau khi chuẩn hóa Unicode/khoảng trắng và được lưu bằng
đoạn gốc thực tế trong đầu vào. Khác nội dung, số tiền, dấu tiếng Việt hoặc sai nguồn
vẫn bị từ chối; không dùng so khớp gần đúng để chấp nhận bằng chứng AI bịa ra.
Từ prompt `facebook-review-v4`, backend chuẩn hóa tại máy những khác biệt định dạng
không thay nghĩa: JSON bọc trong khối Markdown, chữ hoa/khoảng trắng ở enum và mã đã có.
Không tự đoán intent lạ, không sửa số tiền/phủ định hay bỏ bằng chứng không khớp.
Mặc định bật **Tự hiệu chỉnh phản hồi sai** trong Tùy chọn gửi dữ liệu: nếu phản hồi vẫn
sai JSON/cấu trúc/bằng chứng, gửi thêm **tối đa một yêu cầu hiệu chỉnh** kèm dữ liệu nguồn
và phản hồi trước (giới hạn 8.000 ký tự). Tối đa hai yêu cầu cho một lần phân tích mới;
có thể tắt tùy chọn để chỉ dùng một yêu cầu. Hiệu chỉnh vẫn phải vượt đầy đủ kiểm tra.
Không tự hiệu chỉnh lỗi mạng, key, timeout, phản hồi bị từ chối hoặc hết giới hạn token.
Nếu vẫn không hợp lệ, không lưu kết quả và không tiếp tục gọi thêm API trong lượt đó.
Kết quả lưu thông tin chuẩn hóa/hiệu chỉnh ở `config_snapshot.response_processing`,
gồm số yêu cầu, model từng lượt và lỗi kiểm tra lượt đầu; không lưu phản hồi lỗi thô.
Token của các lượt có số liệu được cộng vào kết quả và hàng đợi; giao diện báo nếu thiếu
thống kê từ một lượt. Đây không phải tổng chi phí của tài khoản.

Tích hợp dùng thư viện chuẩn, không cần cài thêm SDK; gateway dùng HTTP trên máy cục bộ.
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
4. Chọn số bài tối đa mỗi nguồn và số bình luận gốc mỗi bài, hoặc tích **Tất cả bình luận**.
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
Trang **Bài viết** là nơi tra cứu nội dung và kết quả AI; lọc theo nhận định, bài chưa phân tích hoặc kết quả đã cũ.

| Trang | Chức năng |
| --- | --- |
| [Dashboard](http://127.0.0.1:8765/dashboard) | Thống kê theo ngày thu thập và nguồn, xem cảnh báo và bằng chứng AI, theo dõi OCR và xuất báo cáo CSV |
| [Thu thập](http://127.0.0.1:8765/) | Thiết lập nguồn, giới hạn, OCR; theo dõi tiến độ, mở nhật ký và dừng lượt chạy |
| [Bài viết](http://127.0.0.1:8765/posts) | Tìm kiếm, lọc nguồn/nhận định AI, phân trang và xem chi tiết cạnh danh sách |
| [Phân tích](http://127.0.0.1:8765/analysis) | Chỉ gồm Phân tích AI, Tác giả & nơi đăng và Thông tin liên hệ |
| [Lịch sử](http://127.0.0.1:8765/history) | Lọc lượt chạy theo nguồn, trạng thái, thời gian; xem kết quả, cấu hình và lỗi đã lưu |

Danh sách chỉ hiển thị trích đoạn ngắn; nội dung đầy đủ nằm trong khung chi tiết.
Bấm mục **Phân tích** trên menu bên trái để mở hoặc thu gọn các menu con.
Chọn trực tiếp chức năng cần dùng; mục đang xem được đánh dấu trên menu.
Phân tích không lặp lại Dashboard, danh sách Bài viết hoặc Lịch sử. Quản lý từ khóa và nguồn
nằm trong **Thu thập** (các tab Thu thập mới / Từ khóa tìm kiếm / Nguồn theo dõi);
nhập file nằm ở **Bài viết → Nhập dữ liệu**. Kết quả, ảnh/OCR và lịch sử AI được xem
trực tiếp trong chi tiết bài. Trang AI tập trung vào chọn nội dung và chạy phân tích;
cấu hình kết nối và phân tích hàng loạt được thu gọn khi không cần dùng.
Các URL cũ được chuyển hướng, giữ bộ lọc ngày/nguồn, nhóm AI và bài đang chọn.
Các tùy chọn thu thập nâng cao và thống kê chi tiết được thu gọn mặc định.
Trên điện thoại, điều hướng nằm ở cạnh dưới; chọn bài để mở khung chi tiết.

Nút **Dừng thu thập** yêu cầu kết thúc tác vụ và lưu kết quả đã có. Nếu worker bị
treo, server tự kết thúc riêng worker sau thời gian chờ 5 giây; giao diện cập nhật
**Đã dừng** và mở lại nút Bắt đầu. Các bản ghi đã commit trong SQLite được giữ;
file xuất JSONL có thể chưa cập nhật hết nếu phải kết thúc cưỡng bức.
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
Ở cả chế độ DOM và Browser Use, collector kết nối qua relay CDP cục bộ và chỉ
quản lý các tab do lượt thu thập tạo. Vì vậy một tab Facebook/giao diện đang mở
không còn buộc Playwright phải khởi tạo lại tab đó trước khi bắt đầu crawl.
Các tab cũ, nội dung đang nhập và phiên đăng nhập được giữ nguyên; khi dừng/lỗi,
relay chỉ dọn các tab của lượt thu thập. Chế độ `web --open` vẫn dùng kết nối
thông thường để tìm và dùng lại tab giao diện đã mở.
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

Khi xây tập dữ liệu đánh giá, cần cả mẫu bình thường và mẫu có dấu hiệu.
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

Tích **Tất cả bình luận** cạnh ô số lượng trên trang Thu thập để bỏ giới hạn này,
bao gồm cả phản hồi. Tùy chọn cũng có ở thu thập theo từ khóa và nguồn theo dõi.
Ô số lượng tạm vô hiệu hóa khi chọn tất cả; bỏ tích sẽ khôi phục số đã nhập.
CLI `posts`, `entity`, `monitor` dùng cờ `--all-comments`, ví dụ:

```powershell
.\.venv\Scripts\python.exe main.py posts --keyword "việc làm online tại nhà" --max-posts 5 --all-comments
```

Chế độ tất cả không giới hạn số bình luận gốc hoặc 20 phản hồi/luồng; tiếp tục đọc
đến khi nhiều lượt liên tiếp không nhận thêm bình luận. Có thể bấm Dừng bất cứ lúc nào.
Lịch sử lưu lựa chọn `all_comments`; metadata bài lưu `comments_requested_all`.
Chỉ ghi trạng thái đầy đủ khi dữ liệu thu được đủ đối chiếu, không coi việc hết nút tải là đã có mọi bình luận.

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

Đọc nội dung bài, OCR ảnh và tùy chọn bình luận/ảnh của tác giả đã xác minh;
che thông tin liên hệ theo cấu hình rồi gửi các đoạn có mã nguồn tới FreeLLMAPI.
Backend kiểm tra cấu trúc JSON và đối chiếu từng trích dẫn trước khi lưu.
Phản hồi không hợp lệ không được coi là bài đã phân tích thành công.

Chỉ có phương pháp AI; đã gỡ rule-based, chấm điểm thủ công và duyệt nhãn.
Trong kết quả AI, người dùng có thể chọn **AI nhận định đúng** hoặc **AI nhận định sai**,
rồi bấm **Lưu xác nhận**. Có thể thêm người xác nhận và ghi chú, hoặc bỏ xác nhận.
Chức năng này có ở Phân tích AI và Bài viết → Phân tích AI; không cần key và không dùng token.
Mỗi xác nhận gắn với một lần phân tích, lưu thời điểm và lịch sử sửa đổi trong `ai_reviews`.
Phân tích lại cần xác nhận mới; khi nội dung đổi, kết quả cũ chỉ cho đọc.
Xác nhận không ghi đè nhận định AI và không thay đổi mức rủi ro trên Dashboard.
OCR chỉ cập nhật chữ/thực thể, không tự gọi AI. Sau khi thu bằng CLI, mở trang AI
để chọn bài hoặc dùng hàng đợi Phân tích tất cả. Các lệnh đọc kết quả:

```powershell
.\.venv\Scripts\python.exe main.py analyze list --limit 20
.\.venv\Scripts\python.exe main.py analyze show 13
.\.venv\Scripts\python.exe main.py analyze history 13
.\.venv\Scripts\python.exe main.py analyze report
```

`show` và `history` nhận ID nội bộ trong SQLite. Xem
[Hướng dẫn phân tích](docs/PHAN_TICH_LUA_DAO.md).
Các bảng luật/nhãn cũ vẫn giữ để tương thích database lịch sử; ứng dụng không dùng
chúng để tính kết quả hay cảnh báo hiện tại và không cung cấp thao tác sửa chúng.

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
Schema hiện tại là v9. Phần v7 bổ sung lịch sử lượt cào, liên kết bài–từ khóa/nguồn,
lịch sử đánh giá, nhãn và thực thể trích xuất; v8 thêm kết quả phân tích AI;
v9 thêm xác nhận của con người trong `ai_reviews`, được xuất kèm các snapshot JSONL.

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
├── requirements-browser-use.txt  # Cài crawler AI tùy chọn
├── .env.example
├── fb_scraper/
│   ├── browser/            # Khởi động và kết nối Chrome
│   ├── browser_use/        # Adapter crawler AI và các công cụ đọc Facebook
│   ├── posts/              # Bài, bình luận, tải ảnh
│   ├── entities/           # Thông tin cá nhân/Trang/nhóm
│   ├── search/             # Tìm URL đối tượng
│   ├── common/             # Mô hình dữ liệu, URL, engine OCR
│   ├── ocr/                # CLI và OCR ảnh đã lưu
│   ├── analysis/           # AI, từ khóa tìm kiếm và theo dõi nguồn
│   │   └── ai/            # FreeLLMAPI: cấu hình, prompt, kiểm chứng, hàng đợi
│   ├── storage/            # SQLite, migration và xuất dữ liệu
│   └── web/
│       ├── server.py       # HTTP, bảo vệ đầu vào và điều phối endpoint
│       ├── assets.py       # Danh mục URL tài nguyên được phép phục vụ
│       ├── api/            # API AI, dữ liệu và truy vết
│       ├── collection/     # Job manager, worker, phân tích sau crawl và dừng
│       ├── dashboard/      # Truy vấn thống kê, phạm vi lọc và kết quả AI
│       ├── templates/      # HTML; analysis/ chứa nội dung từng trang phân tích
│       └── static/         # JS/CSS chia theo chức năng
│           ├── shared/     # Khung trang, API, giao diện và thành phần dùng chung
│           ├── collect/    # Form thu thập và lựa chọn crawler/phân tích
│           ├── posts/      # Danh sách, chi tiết bài và bình luận
│           ├── analysis/   # Các trang phân tích và analysis-ui.js dùng chung
│           ├── ai/         # Cấu hình, hàng đợi và bằng chứng FreeLLMAPI
│           ├── dashboard/  # Biểu đồ và thống kê
│           └── history/    # Lịch sử thu thập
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
`async/await`, generator, Pydantic và JavaScript đọc giao diện. Mục 12 của tài liệu
chỉ rõ điểm vào và trách nhiệm từng nhóm mã nguồn sau khi tổ chức lại.

Các URL như `/app.js`, `/analysis.js` và `/analysis/ai` giữ nguyên. Vị trí file
được ánh xạ tập trung ở `web/assets.py`; không phục vụ tùy ý các thư mục trên đĩa.
Khi thêm JS/CSS mới, khai báo trong danh mục này và nhập từ module sử dụng nó.

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -X utf8 -B -m unittest discover -s tests -t . -p "test_*.py" -v
.\.venv\Scripts\python.exe scripts/check_code_size.py
```

Kiểm thử dùng database tạm, mock và HTML cục bộ, không thu thập Facebook.
Các ca DOM dùng Chrome headless với hồ sơ tạm. Một số ca có thể bị bỏ qua nếu thiếu
Chrome, Node.js hoặc thư viện ảnh. Kiểm thử OCR tự động không tải model;
dùng `ocr --image` để kiểm tra nhận diện thực tế.

`check_code_size.py` thống kê số dòng và cảnh báo file trên 500 dòng để xem xét.
Số dòng là tín hiệu tham khảo, không phải lý do tự động tách thêm file. Chỉ tách
khi có trách nhiệm độc lập hoặc cần dùng lại; các helper cùng luồng được đặt chung.
Dùng `--limit N` để đổi ngưỡng, thêm `--strict` nếu muốn kiểm tra trả mã lỗi khi
vượt ngưỡng. Script không quét thư viện trong `.venv/`.

## Xử lý lỗi thường gặp

| Hiện tượng | Cách xử lý |
| --- | --- |
| `python` mở Microsoft Store hoặc sai môi trường | Dùng `.\.venv\Scripts\python.exe` |
| Không thấy Python trong `.venv` | Tạo môi trường và cài thư viện theo mục Cài đặt lần đầu |
| Cổng 8765 đang dùng | Kiểm tra server đã chạy, hoặc dùng `web --port 8766` và mở cổng tương ứng |
| Chrome báo `ERR_INTERNET_DISCONNECTED` | Lỗi xảy ra trước khi AI chạy. Hệ thống thử mở lại một lần; nếu vẫn lỗi, kiểm tra truy cập Facebook ngay trong Chrome của project và kết nối mạng/VPN/proxy |
| Chưa đăng nhập hoặc gặp checkpoint | Mở Chrome của project, đăng nhập/xác minh trực tiếp rồi thử lại |
| Sai hồ sơ Chrome hoặc không kết nối được | Kiểm tra `.env`, cổng 9223 và `CHROME_USER_DATA_DIR`; nếu hồ sơ đang mở thủ công không có CDP, đóng cửa sổ đó để project mở lại |
| CDP đã báo `ws connected` nhưng vẫn timeout | Collector dùng relay để bỏ qua việc khởi tạo tab có sẵn. Thử lượt mới với code hiện tại; nếu cả tab mới cũng không phản hồi, mở lại Chrome của project, giữ nguyên `fb_profile` |
| `BrowserStartEvent` báo 15/30 giây nhưng thực tế kẹt vài phút trên Windows | Bản hiện tại đọc pipe điều khiển không chặn để tránh deadlock khi watchdog nạp NumPy. Bắt đầu lượt mới để worker nạp code đã sửa |
| OCR thiếu thư viện hoặc model | Cài `requirements.txt`, chạy `ocr --prepare`, sau đó `ocr --check` |
| Thiếu bình luận | Xem trạng thái/lý do trong chi tiết bài; kiểm tra permalink, quyền xem và giao diện Facebook |
| Thu thập dừng bất thường | Xem `data/logs/scraper.log` và lịch sử lượt cào; dữ liệu đã commit vẫn nằm trong SQLite |

Bộ thu thập phụ thuộc giao diện Facebook; thay đổi DOM có thể làm thiếu trường
hoặc cần cập nhật bộ đọc. Bài chỉ có ảnh, video hoặc chữ quá ngắn cũng có thể chưa
được bộ đọc hiện tại nhận diện đầy đủ.
