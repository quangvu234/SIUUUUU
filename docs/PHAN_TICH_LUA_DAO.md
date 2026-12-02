# Hệ thống trinh sát & phát hiện dấu hiệu lừa đảo tuyển dụng, đầu tư

Đề tài: *Xây dựng hệ thống trinh sát và phát hiện dấu hiệu lừa đảo tuyển dụng, đầu tư tài chính trên
mạng xã hội Facebook bằng bộ luật từ khóa kết hợp AI Groq.*

Thiết kế database hiện tại: [schema v7](SCHEMA_V7.md), có lịch sử đánh giá và nhãn độc lập.

Module phân tích nằm trong `fb_scraper/analysis/`. Module này **mở rộng** collector sẵn có (Playwright + Chrome thật,
SQLite, OCR) chứ không thay thế. Mọi phần thu thập cũ giữ nguyên.

## 1. Kiến trúc

```text
Thu thập (đã có)                 Phân tích (mới, fb_scraper/analysis)
──────────────────               ─────────────────────────────────────────────────────────
posts/  entities/  search/  ──►  SQLite (posts, comments, media.ocr_text)
web/worker (giao diện)            │
analysis/monitor (định kỳ)        ├─ text.py / features.py   Tiền xử lý: NFC, bỏ dấu, viết tắt, tách câu,
analysis/importer (CSV/JSON/DB)   │                          URL/SĐT/Zalo, thu nhập đ/ngày, % lợi nhuận/tháng
                                  ├─ rules.py               Rule engine: keyword/phrase/regex, AND/OR, cửa sổ câu,
                                  │                          phủ định, câu/bài cảnh báo
                                  ├─ scoring.py             Điểm 0–100, chống cộng trùng, giải thích
                                  ├─ pipeline.py            Chạy tăng dần → post_analysis, risk_assessments
                                  ├─ expansion.py           Đề xuất từ khóa mới (cần người dùng duyệt)
                                  ├─ groq/                  Phân tích AI theo yêu cầu, kiểm tra bằng chứng, cache
                                  └─ analytics.py           Thống kê tổng quan, rule, thời gian, nội dung lặp
Giao diện: http://127.0.0.1:8765/analysis      CLI: python main.py analyze …   |   python main.py monitor
```

Sau mỗi lượt thu thập trên giao diện, worker **tự chấm điểm** các bài mới. Lệnh `posts`/`entity` chạy riêng
từ CLI thì cần chạy thêm `analyze run`.

## 2. Thu thập có định hướng

| Phương pháp | Cài đặt |
|---|---|
| **Keyword-based** | Bảng `keywords` gồm 14 từ khóa khái niệm và 26 từ khóa tác nghiệp mặc định. Có thể thêm/xóa/tắt trên giao diện hoặc bằng `analyze keywords`. Nút *Thu thập theo từ khóa* dùng lại worker sẵn có (tìm `facebook.com/search/posts`). |
| **Source-based** | Bảng `sources` có thêm `monitor_enabled`, `collection_status`, `last_error`; `last_checked_at` là thời điểm thu thập gần nhất. Lệnh `python main.py monitor` chạy một lượt với các nguồn đến hạn, có thể đặt lịch trong Windows Task Scheduler. Thêm `--loop` để lặp lại sau mỗi `--interval-hours`. |
| **Query Expansion** | Trích cụm từ (tách từ theo từ điển + n-gram) từ câu làm bằng chứng của bài đáng ngờ. Điểm = support × idf × (1 + signal) × hệ số độ dài. Đề xuất được lưu ở trạng thái `PENDING` và **chỉ thành từ khóa khi người dùng chấp nhận**. |
| **Import Dataset** | CSV / JSON / JSONL / SQLite, tự nhận diện tên cột. Bỏ dòng trùng trong tệp, cập nhật bài trùng `post_id`, báo lỗi theo từng dòng, chuẩn hóa thời gian (epoch, ISO, dd/mm/yyyy; giờ không có múi giờ được hiểu là UTC+7). Nguồn được ghi là `source_type='dataset'`, `metadata.collection_method='import'`, kèm nhật ký `import_batches`. |

**Giới hạn đạo đức/pháp lý:** hệ thống không giả định Facebook có API tìm kiếm toàn bộ bài công khai. Collector
chỉ đọc nội dung công khai hiển thị với phiên đăng nhập của người dùng; nhóm chỉ được thu thập khi xác định là
*Công khai*. Hệ thống không vượt CAPTCHA, cơ chế đăng nhập hay giới hạn truy cập. Nguồn bị chặn được ghi
`collection_status='error'`. Khi không có quyền thu thập trực tiếp, dùng chức năng Import Dataset.

## 3. Tiền xử lý

Dữ liệu gốc (`posts.content`, `media.ocr_text`, `comments`) **không bị sửa**. Kết quả tiền xử lý được lưu ở `post_analysis`:

- `normalized_text`: Unicode NFC, bỏ ký tự vô hình, gộp khoảng trắng.
- `combined_text`: nội dung bài cộng với chữ OCR (gắn nhãn `[OCR]`).
- `folded_text`: chữ thường, bỏ dấu, mở rộng viết tắt (CTV → cộng tác viên, ko/k → không, ck → chuyển khoản),
  gộp chữ bị tách để né bộ lọc (`N.Ạ.P T.I.Ề.N` → `nap tien`).
- `features`: URL, tên miền, SĐT, kênh liên hệ (Zalo/Telegram/inbox), thu nhập quy về đ/ngày, % lợi nhuận quy về %/tháng.
- `text_hash` / `duplicate_of`: phát hiện bài trùng nội dung tuyệt đối.
- `comment_context` lưu thống kê bình luận nhắc tới lừa đảo, "đã rút được tiền" và lời mời inbox làm ngữ cảnh.
  Nội dung và OCR của bình luận được đưa vào chấm điểm khi URL tài khoản khớp tác giả bài,
  với hệ số `author_comment_factor` mặc định 0,7. Tên hiển thị trùng nhau chưa đủ để xác nhận tác giả.
  `input_snapshot.author_comments` lưu các bình luận đã được xác nhận tại thời điểm đánh giá.

**Vấn đề nhập nhằng khi bỏ dấu:** "lãi/lại", "sàn/sản", "mất tiền/mặt tiền", "đừng/dùng" trùng nhau khi bỏ dấu.
Engine giữ hai dạng văn bản có độ dài bằng nhau: dạng có dấu (`lower_form`) và dạng không dấu (`fold`). Các từ
dễ nhập nhằng (tiền tố `acc:` trong rule) được so khớp **có dấu** nếu câu viết có dấu, và chuyển sang so khớp
**không dấu** nếu bài cố tình viết không dấu.

## 4. Rule-based Detection Engine

Mỗi rule (`default_rules.py`, lưu trong bảng `detection_rules`) gồm: Rule ID, tên, nhóm (JOB / INVESTMENT /
COMMON / COMBO), mô tả, điều kiện, trọng số, trạng thái bật/tắt, mức ưu tiên (1–3) và **nhóm tương đương**
(`dedup_group`).

| ID | Rule | Nhóm tương đương | W |
|---|---|---|---|
| J01 / J01B | Hứa thu nhập cao / số tiền ≥ 500.000đ/ngày kèm công việc rào cản thấp | job_income | 12 / 14 |
| J02 | Không cần kinh nghiệm nhưng thu nhập lớn | job_easy | 10 |
| J03 | Chuyển tiền/đóng phí trước khi nhận việc | payment_request | 28 |
| J05 | Đặt cọc để giữ việc | payment_request | 25 |
| J04 | Nạp tiền để làm nhiệm vụ | payment_request | 28 |
| J06 | Nạp tiền để nhận hoa hồng/hoàn tiền | payment_request | 25 |
| J07 | Áp lực chuyển tiền trong thời gian ngắn | urgency_payment | 12 |
| J08 | Việc làm dạng nhiệm vụ online | task_job | 8 |
| J09 | Mời nhóm sinh viên, mẹ bỉm… kiếm thêm thu nhập | target_vulnerable | 6 |
| I01 / I01B | Lợi nhuận cao bất thường (cụm từ / ≥ 10%/tháng) | inv_high_return | 15 / 18 |
| I02 | Cam kết không rủi ro | inv_no_risk | 20 |
| I03 | Nạp tiền để nhận lợi nhuận | payment_request | 18 |
| I04 | Đóng phí/thuế để rút tiền | payment_request | 30 |
| I05 | Áp lực đầu tư ngay | urgency_invest | 8 |
| I06 | Lợi nhuận bảo đảm/cố định | inv_guaranteed | 15 |
| I08 | Kênh đầu tư thiếu minh bạch | inv_platform | 6 |
| C01 | Tự khẳng định uy tín, "không lừa đảo" | trust_claim | 6 |
| C05 | Phủ nhận nghi ngờ rồi trấn an uy tín | trust_claim | 6 |
| C02 | Dẫn sang kênh liên hệ riêng | offplatform_contact | 4 |
| C04 | Dịch vụ "lấy lại tiền bị lừa" | recovery_scam | 30 |
| X01 | *Kết hợp* mồi nhử + yêu cầu chuyển tiền | combo_lure | 25 |
| X02 | *Kết hợp* việc rào cản thấp + thu nhập cao + liên hệ riêng | combo_lure | 15 |
| I07 | *Kết hợp:* chuyển hướng tuyển dụng → đầu tư | job_to_invest | 15 |

**Cú pháp điều kiện:** `conditions` là danh sách mệnh đề nối với nhau bằng **AND**. Mỗi mệnh đề là một trong các dạng:
`{"any": [...]}` (**OR** giữa các phrase, `re:` cho regex, `acc:` cho từ cần so khớp có dấu),
`{"feature": ..., "setting": ...}` (so ngưỡng đặc trưng số) hoặc `{"groups_any": [...]}` (rule kết hợp).
`window` quy định số câu liên tiếp mà các mệnh đề phải cùng nằm trong đó; `exclude` liệt kê cụm loại trừ.
Có thể thêm rule riêng bằng `analyze rules --import rules.json`.

**Phủ định & ngữ cảnh:**
1. *Phủ định cục bộ:* với rule `negatable`, lần khớp đứng sau "không / đừng / không nên / không yêu cầu /
   nếu ai…" trong **cùng vế câu**, hoặc đứng trước "miễn phí", sẽ bị bỏ qua. Ví dụ: "Không thu phí hồ sơ" không kích hoạt J03.
2. *Câu cảnh báo:* câu chứa từ cảnh báo ("thủ đoạn", "lừa đảo", "tỉnh táo"…) không tạo bằng chứng cho rule
   `negatable`. "Không lừa đảo" hay "nói không với lừa đảo" được coi là lời **tự khẳng định** (C01), không phải cảnh báo.
3. *Bài cảnh báo* được nhận diện khi có từ cảnh báo và điểm cảnh báo lớn hơn điểm mời gọi.
   Điểm mời gọi cộng trọng số cho số điện thoại (3), URL Zalo/Telegram (3), URL rút gọn (2)
   và kênh liên hệ riêng (2) trong câu có lời mời gọi chủ động. Số điện thoại được trích trong một câu
   cảnh báo thuần túy không tự tăng điểm mời gọi cứng. Câu quảng bá rõ như "bên em… tuyển… ib Zalo"
   được xét là mời gọi dù có lời cảnh báo ở đầu. Ngữ cảnh cảnh báo dùng hệ số 0,3, riêng C04 giữ trọng số.

Ví dụ yêu cầu trong đề: *"Không nên nạp tiền trước khi nhận việc. Đây là thủ đoạn lừa đảo…"* → 0 điểm,
phân loại "Bài cảnh báo" (có test `test_warning_post_is_not_flagged_for_mentioning_deposit`).

Mỗi rule kích hoạt trả về: `rule_id`, trọng số, điểm thực cộng, lý do (mô tả rule) và các **đoạn văn bản khớp**,
có gắn nhãn nguồn (bài / OCR / đặc trưng / kết hợp) và đánh dấu cụm từ khớp.

## 5. Chấm điểm rủi ro

```text
e_r   = w_r × m_r × s_r      m_r = hệ số cảnh báo; s_r = 0,7 cho bình luận tác giả, 1 cho bài/OCR của bài
G_g   = max_{r ∈ g} e_r       (rule tương đương chỉ tính một lần)
score = min(100, round(Σ_g G_g))      rule COMBO được xét sau trên tập nhóm đã kích hoạt
level = LOW < 25 ≤ MEDIUM < 60 ≤ HIGH (ngưỡng cấu hình trong analysis_settings)
```

`J01B` yêu cầu ngữ cảnh CTV, part-time, làm tại nhà, không cần kinh nghiệm hoặc rào cản thấp tương tự.
Tin tuyển dụng thông thường chỉ nêu lương 15 triệu/tháng sẽ không kích hoạt `J01B`.

Các quy tắc J03/J04/J05/J06/I03/I04 cùng nhóm `payment_request`, nên một yêu cầu thanh toán
chỉ đóng góp điểm lõi cao nhất. X01 và X02 dùng chung nhóm `combo_lure`, cũng chỉ giữ một đóng góp.
Các điều kiện kết hợp có thể lấy bằng chứng từ caption, các ảnh OCR và bình luận tác giả đã xác nhận.
Nếu một điều kiện bắt buộc chỉ có trong bình luận tác giả, điểm kết hợp chịu hệ số 0,7.

Với bộ trọng số mặc định mới, bài mồi "Tuyển CTV làm nhiệm vụ online, thu nhập hấp dẫn,
không cọc, ib Zalo 0912345678" đạt 39 điểm; thay lời hứa bằng "900k/ngày" đạt 41 điểm.
Ví dụ "Tuyển cộng tác viên làm nhiệm vụ online. Nạp tiền để nhận hoa hồng. Liên hệ Zalo 0912345678"
đạt 65 điểm, gồm J04 (28), J08 (8), C02 (4) và X01 (25). J06 đóng góp 0 do trùng nhóm.
Các giá trị này là điểm của quy tắc đã cấu hình; chất lượng phân loại cần được đo trên dữ liệu có nhãn độc lập.

- Reaction, share và số bình luận **không** tham gia công thức.
- Điểm là **mức ưu tiên kiểm tra thủ công, không phải xác suất** bài viết là lừa đảo. Phần giải thích của mỗi bài đều ghi rõ điều này.
- Kết quả lịch sử lưu ở `risk_assessments`; API/view `current_risk_assessments` trả thêm trạng thái duyệt từ `labels`, ví dụ:
  `{"post_id": …, "category": "JOB_SCAM_INDICATORS", "risk_score": 75, "risk_level": "HIGH", "matched_rules": ["J04","J06","X01"], "review_status": "PENDING"}`.
- **Ngưỡng chấm điểm** được người dùng điều chỉnh thủ công ở trang Ngưỡng chấm điểm
  hoặc `analyze settings risk_thresholds=25,60`. Thay đổi cấu hình sẽ chấm lại các bài.

## 6. Phân tích AI Groq

Mở `/analysis/groq`, lưu API key cục bộ và chủ động chọn bài hoặc dán văn bản.
Backend gửi nội dung bài, chữ OCR đã có và tùy chọn bình luận khớp định danh tác giả.
Thông tin liên hệ được che theo cấu hình; có màn hình xem trước và giới hạn độ dài.

AI đề xuất mục đích bài, scam/legit/uncertain, lý do, bằng chứng và thông tin cần bổ sung.
Backend kiểm tra JSON và trích dẫn theo đúng nguồn. Chuẩn hóa Unicode/khoảng trắng chỉ
xử lý khác định dạng; không chấp nhận thay từ, số tiền hoặc bịa bằng chứng.

Kết quả hợp lệ lưu riêng trong `groq_assessments`, có model, prompt, cấu hình và token usage.
Cache tránh gọi lại cùng đầu vào/cấu hình. Không tự gọi AI khi thu thập hoặc mở trang,
không tự sửa điểm luật hoặc quyết định duyệt. Văn bản dán thử chỉ cache tạm trong RAM.
Người duyệt đối chiếu kết quả luật và AI trước khi lưu quyết định cùng ghi chú.

## 7. Phân tích dữ liệu

Tab *Tổng quan* và lệnh `analyze report --json report.json` cung cấp:
- tổng số bài, bình luận, bài có OCR, bài gắn cờ (mức Trung bình/Cao), phân bố mức, phương pháp thu thập;
- rule kích hoạt nhiều nhất (tách riêng tuyển dụng và đầu tư), phân loại bài, cụm từ lặp lại trong bài đáng ngờ;
- số bài theo ngày (ưu tiên ngày đăng), số bài gắn cờ theo ngày và theo nhóm dấu hiệu;
- liên kết/tên miền/SĐT dùng lại ở nhiều bài.

Mọi kết quả đều kèm câu: *số liệu chỉ mô tả tập dữ liệu đã thu thập, không đại diện cho xu hướng toàn bộ Facebook.*

## 8. Lệnh nhanh

```powershell
python main.py web --open                                   # giao diện; mở /analysis
python main.py analyze import tests\fixtures\sample_posts.csv  # dữ liệu mẫu TỔNG HỢP (tự viết, có nhãn)
python main.py analyze run [--force]
python main.py analyze list --level HIGH
python main.py analyze show 12
python main.py analyze review 12 CONFIRMED_SCAM --note "đã xác minh"
python main.py analyze keywords --add "kích hoạt nhiệm vụ" --category JOB
python main.py analyze expand ; python main.py analyze suggestions --accept 3
python main.py analyze rules --disable C02 --weight J04=30
python main.py analyze settings risk_thresholds=25,60
python main.py monitor --interval-hours 24
```

Lệnh `monitor` mặc định kết thúc sau một lượt. `--interval-hours 24` xác định nguồn đến hạn
dựa trên lần thu thập trước đó. Nếu mọi nguồn đều còn trong khoảng này và lần trước thành công,
lượt hiện tại có thể kết thúc với thông báo chưa có nguồn đến hạn.

Để thu thập cả từ khóa đang bật hoặc chạy lặp liên tục, dùng các lệnh sau.

```powershell
python main.py monitor --interval-hours 24 --keywords
python main.py monitor --interval-hours 24 --loop
```

`--loop` giữ tiến trình chạy và chờ giữa các lượt. Khi đặt lịch bằng Windows Task Scheduler,
dùng lệnh chạy một lượt và đặt thư mục làm việc là thư mục gốc dự án.

## 9. Hạn chế cần nêu trong báo cáo

- Rule dựa trên từ vựng nên có thể bị né bằng cách viết lóng mới hoặc chèn chữ vào ảnh không OCR được.
  Cần cập nhật rule và từ khóa định kỳ (mục đích của Query Expansion).
- Nhận diện bài cảnh báo dùng heuristic, nên có thể nhầm với bài lừa đảo "lấy lại tiền" (C04 được thiết kế để giảm lỗi này).
- Kết quả đo trên tập mẫu tổng hợp 20 bài chỉ để kiểm thử. Độ chính xác thật phải đo trên dữ liệu thực đã gán nhãn
  độc lập, và nên có ≥ 30 mẫu mỗi lớp.
- Thu thập phụ thuộc vào giao diện Facebook và quyền truy cập; tìm kiếm trên Facebook không đảm bảo đầy đủ.

## 10. Cải tiến độ chính xác khi thu thập

| Vấn đề | Cách xử lý |
|---|---|
| Bình luận/bài thiếu thời gian ("Thứ Sáu, 28 Tháng 8, 2026 lúc 17:35", "Hôm qua lúc 10:05", "10 Tháng 11 lúc 08:03", "November 10 at 8:03 PM") | Bộ đọc thời gian chung `common/times.py` cho cả bài viết và bình luận; "3 ngày nữa…" trong nội dung không bị nhận nhầm |
| Bài không có permalink (trang tìm kiếm, quảng cáo) bị lưu trùng khi bản rút gọn và bản đầy đủ khác nhau | ID dựa trên tác giả + 60 chữ/số đầu nội dung (bỏ "Xem thêm") |
| Không phân biệt quảng cáo | `is_sponsored` từ nhãn "Được tài trợ"/"Sponsored" hoặc link chiến dịch trả phí (`utm_medium=paid`…); hiển thị trong chi tiết bài |
| Facebook search trả cả bài không liên quan | `keyword_relevance`: tỷ lệ âm tiết của từ khóa có trong bài (chỉ để tham khảo) |
| Ảnh feed là bản thu nhỏ, OCR kém | Khi bật OCR, mở trang ảnh để lấy bản độ phân giải cao; OCR phóng to tới ~1600 px, tăng tương phản khi cần, ghép chữ theo thứ tự dòng, ghi độ tin cậy |
| Lỗi mạng khi tải ảnh làm mất ảnh | Thử lại 3 lần (bỏ qua 403/404 vì link đã hết hạn), kiểm tra đúng là ảnh, lưu đúng đuôi tệp |
| Ký tự ẩn chống đọc tự động | Bỏ trước khi kiểm tra/lưu nội dung |

Sửa dữ liệu đã thu thập (không xóa gì, không cần mở Facebook):

```powershell
.\.venv\Scripts\python.exe -X utf8 main.py storage --repair
```

## 11. Thu thập đúng mục tiêu (bài lừa đảo thật, không phải bài nói về lừa đảo)

**Vấn đề quan sát được:** từ khóa "việc nhẹ lương cao" trả về quảng cáo tuyển dụng hợp pháp, review phim, bài cảnh
báo của Cục An ninh mạng, tin tuyển dụng thường; chỉ 1/6 bài là bài mời gọi đáng ngờ. Nguyên nhân:
1. Từ khóa trong đề là **tên gọi** của kiểu lừa đảo, xuất hiện nhiều trong báo chí/cảnh báo; bài mời gọi thật dùng
   ngôn ngữ "tác nghiệp" (CTV, chốt đơn, hoa hồng %, ib zalo).
2. Tìm kiếm mặc định ưu tiên bài nhiều tương tác (trang lớn, báo chí); bài lừa đảo thường mới, ít tương tác.

**Giải pháp đã cài đặt:**

| Cơ chế | Mô tả |
|---|---|
| Ưu tiên bài mới nhất | Tham số `filters` (recent_posts) của trang tìm kiếm; bật mặc định trên giao diện, `--recent` trên CLI |
| Bộ lọc dấu hiệu (`scam_filter`) | Chấm điểm bằng rule TRƯỚC khi lưu. Giữ bài nếu: không phải bài cảnh báo, điểm ≥ `filter_min_score` (10) và có ≥ 2 nhóm dấu hiệu độc lập hoặc 1 dấu hiệu cốt lõi. Bài có ảnh được OCR rồi xét lại. Số bài bị loại được ghi nhận |
| Từ khóa tác nghiệp | 26 từ khóa tác nghiệp (ví dụ "tuyển ctv chốt đơn tại nhà", "kèm 1-1 lợi nhuận mỗi ngày") bên cạnh 14 từ khóa khái niệm |
| Hiệu quả từ khóa | `keywords.stats` (schema v6): số lượt, bài thấy, đã lưu, bị lọc; tab Từ khóa hiển thị **yield** = bài gắn cờ / bài đã lưu |
| Rule mới | J09 nhắm vào nhóm dễ tổn thương (sinh viên, mẹ bỉm…), C05 chủ động phủ nhận nghi ngờ lừa đảo |

Số bài được giữ hoặc bị loại mô tả kết quả sàng lọc. Muốn xác định các quyết định này đúng đến đâu,
cần đối chiếu cả bài được giữ và bài bị loại với nhãn gán độc lập.

**Sai lệch chọn mẫu khi dùng bộ lọc**

`ScamGate` quyết định giữ bài dựa trên chính bộ quy tắc đang được đánh giá. Bật bộ lọc có thể
loại nhiều bài bình thường (mẫu âm), đồng thời loại cả bài lừa đảo có cách diễn đạt mới chưa khớp
quy tắc. Khi cần tìm thêm biến thể mới, hãy thu thập một phần dữ liệu không bật bộ lọc để kiểm tra thủ công.
Những bài bị bỏ sót trước khi lưu cũng cần được tính đến khi đánh giá toàn bộ hệ thống.

- Khi thu dữ liệu đánh giá, bỏ cờ `--scam-filter` trong lệnh `posts` hoặc `entity`.
  Trên giao diện, bỏ chọn **Chỉ giữ bài có dấu hiệu**.
- Nếu trước đó đã thu với bộ lọc bật, cần thu lại với bộ lọc tắt để có nội dung các bài từng bị loại.
  Nhật ký `crawl_observations` lưu dấu vết và lý do lọc để phân tích quá trình chọn mẫu.
- Xác định nguồn, từ khóa, khoảng thời gian và giới hạn thu thập trước khi đánh giá, rồi lưu cấu hình lượt chạy.
  Gán nhãn độc lập và cố định tập Validation/Test để so sánh các phiên bản.
- Từ khóa, nguồn được chọn và cách Facebook xếp kết quả tiếp tục ảnh hưởng đến tính đại diện của dữ liệu.
  Khi báo cáo kết quả, mô tả phạm vi mẫu và cách thu thập.

Với mục đích sàng lọc định kỳ, có thể bật bộ lọc trên giao diện hoặc qua các lệnh `posts`/`entity`
để ưu tiên lưu bài có dấu hiệu đã biết. Lệnh `monitor` hiện sử dụng `scam_filter=False` theo mặc định
của `CollectionOptions`; các tùy chọn CLI của `monitor` được liệt kê bằng `python main.py monitor --help`.

Các biểu mẫu thu thập trên giao diện mặc định tắt bộ lọc. Khi đã bật bộ lọc và bài có định danh tác giả,
collector có thể đọc trước bình luận trong giới hạn yêu cầu để xét lại bài trước khi loại. Bình luận có ảnh
chưa tải/OCR tại thời điểm lọc vẫn có thể thiếu bằng chứng, nên dữ liệu đánh giá cần được thu với bộ lọc tắt.

Phần đánh giá đối chiếu `post_hits` với cấu hình `crawl_runs`. Nếu còn mẫu có nhãn chỉ được ghi nhận
qua lượt bật bộ lọc, hệ thống trả cảnh báo và chưa tính chỉ số hoặc đề xuất ngưỡng. Mẫu được phát hiện lại
qua lượt tắt bộ lọc được ghi nhận là có nguồn thu không lọc. Dữ liệu nhập hoặc lịch sử thiếu provenance
được đánh dấu chưa xác định và yêu cầu người đánh giá xác minh quy trình lấy mẫu.
