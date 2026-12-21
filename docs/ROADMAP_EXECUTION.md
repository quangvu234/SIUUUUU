# Thực hiện ba tài liệu đính kèm — schema v13

Kết nối gateway hiện đã mở rộng thêm 9Router, gồm cục bộ và máy chủ HTTPS.
Xem [hướng dẫn 9Router](NINEROUTER.md) cho cấu hình key, model và tuyến theo provider.

Nguồn yêu cầu: `D:/docs/ADDENDUM_MEDIA_EVIDENCE.md`, `D:/docs/ROADMAP_GAPS.md`,
`D:/docs/SEARCH_STRATEGY.md`. Đây là bảng đối chiếu triển khai, không đánh dấu
nghiệm thu khi chưa có dữ liệu thực nghiệm tương ứng.

## Kết quả và điều kiện còn thiếu

| Mục | Đã thực hiện | Điều kiện chưa đạt |
| --- | --- | --- |
| P0-1 | Tập bài chờ gán nhãn, tập media thật 20 mẫu, một lệnh baseline, precision/recall theo nhãn, nhóm confidence cao chưa hiệu chỉnh, kiểm tra trích dẫn với snapshot, đo gate khi có dự đoán nền | Hiện chỉ có 5 bài; 0 bài và 0 media đã duyệt. Chưa có precision/recall nghiệp vụ hoặc baseline model thật |
| P0-2 | Raw gzip theo ngày ngoài DB; migration giữ ID/hash; provider/model/prompt, lexicon_version, kb_snapshot, supersedes_id, liên kết analysis_raw_refs và lệnh trace | Raw lịch sử chưa từng thu không thể dựng lại; served_provider để trống khi gateway không báo |
| P0-3 | Upsert theo ID bài/bình luận; hash/SimHash cho cả hai; pHash ảnh/khung; chữ ký phổ audio; index tra cứu | Audio fingerprint còn baseline thử nghiệm; chưa có kiểm thử độ bền trên tập codec/cắt ghép thực |
| P0-4 | media_frames, view media_transcripts, bảng analysis_media_evidence; kiểm tra đúng bài/run/frame/segment/thời lượng; chọn khung có proxy đổi cảnh/biên chữ và bỏ trùng pHash; UI nguồn/khung trước-sau/bbox | Chưa hiệu chỉnh trên 20 media đã được người duyệt chú giải; chưa có vision |
| P0-5 | KB phiên bản hóa + RAG; lexicon YAML có version/hash; biến thể không dấu và viết tắt khai báo; phép đo embedding model cục bộ ở shadow | Model embedding chưa được chuẩn bị; chưa có tập vàng đủ để chứng minh giảm 80% lượt gọi mà recall giảm tối đa 5 điểm |
| P0-6 | Tuyến gateway cấu hình theo capability, quota request/token theo UTC, reservation SQLite, fallback tối đa 3 tuyến, circuit breaker/backoff, nhật ký/metric | Chưa cấu hình và kiểm thử failover trên các provider thật; capability là khai báo của người vận hành, chưa là kết quả probe |
| P0-7 | Envelope dữ liệu không tin cậy, prompt v3, kiểm tra tham chiếu/trích dẫn, 10 fixture injection; đã chạy hai lượt probe thật, giới hạn 10 ca/lượt | v2: 7/10 và v3: 6/10 phản hồi hợp lệ về hợp đồng; các ca còn lại bị từ chối. Chưa đạt yêu cầu 10/10; chưa có chấm nhãn ngữ nghĩa do người duyệt xác nhận |
| P1 | Giữ tài liệu vision; registry/provenance đã chuẩn bị nền tảng | Chưa triển khai tải video Facebook, vision, vai trò trang, diarization hoặc nhận định giả mạo. Theo thứ tự roadmap, P0 cần nghiệm thu trước |
| P2 | WAL/index đã có; bổ sung log/metric model, backup DB cùng tệp tham chiếu và manifest SHA-256 | Chưa có retention/purge, Postgres, phát hiện trôi chất lượng, kênh cảnh báo hoặc thao tác hàng loạt hoàn chỉnh |

## Những điểm điều chỉnh có chủ ý

- Không tạo danh sách theo dõi/gán nghi ngờ vì người đăng hoặc trang có quan
  điểm chính trị hay phản biện. Lexicon mặc định rỗng, người dùng chọn phạm
  vi truy hồi; khớp chủ đề không phải nhãn sai lệch. Không tự khởi động monitor.
- Không bật lọc ngữ nghĩa cứng trước khi có số đo recall. Lexicon/embedding
  mới chạy shadow, không chặn bài. Gate chất lượng tối thiểu hiện có vẫn giữ.
- Giữ bbox chuẩn `[x1,y1,x2,y2]`, `coordinate_space=display_normalized`.
  Ví dụ trong phụ lục có dạng giống `[x,y,width,height]`; không âm thầm đổi
  nghĩa tọa độ. Mọi định dạng nhập khác phải chuyển đổi có khai báo.
- Khung tĩnh có thể là một thời điểm `t_start == t_end`. Chỉ đoạn ASR yêu
  cầu khoảng thời gian dương. Video có thể có chữ OCR ở khung, không ép mọi
  bằng chứng video phải là ASR. `frame_index` là chỉ số mẫu, không phải frame
  codec gốc.
- Quote/ID sai bị từ chối trước lưu. Không hạ một số confidence rồi lưu
  trích dẫn sai. Số confidence không được bịa như xác suất đã hiệu chỉnh.
- Trạng thái media `described_unverified` và các cờ số liệu ở phần riêng,
  giữ ba trạng thái nghiệp vụ text. Phân tích media hiện dựa trên OCR/ASR,
  không ngụ ý đã xem cảnh bằng vision.
- `ocr_model_conflict`/`asr_model_conflict` là cờ số liệu chưa được nguồn
  tương ứng hỗ trợ; không tự khẳng định OCR đúng hoặc model sai. OCR rỗng
  cũng không đủ chứng minh một mô tả thị giác là bịa.
- Không coi trang official là nguồn luôn đúng, không tự đưa mọi bài vào KB.
  KB tiếp tục yêu cầu người dùng nhập và duyệt phiên bản.

## Raw và truy vết

Raw mới nằm trong `data/osint/raw/YYYY/MM/DD/<uuid>.json.gz`, giữ JSON
canonical cùng SHA-256 của bytes chưa nén. DB chỉ giữ path/hash/metadata.
Đọc raw phải kiểm tra hash và giới hạn giải nén. Migration chuyển payload
v12 sang gzip, giữ nguyên ID và loại quan sát; sao lưu DB trước khi đổi.
Không bịa raw DOM từ projection cũ. Append-only là ràng buộc ứng dụng,
không phải WORM hay chống người có quyền sửa DB và tệp cùng lúc.

```powershell
.\.venv\Scripts\python.exe main.py foundation raw 1
.\.venv\Scripts\python.exe main.py foundation trace 1
.\.venv\Scripts\python.exe main.py foundation model-metrics
```

`trace` trả provider/model/prompt/supersedes/KB và raw liên kết chính xác.
Phân tích lịch sử không có raw_refs được đánh dấu thiếu, không liên kết
ngược với raw mới hơn chỉ để làm đầy báo cáo.

## Tạo mẫu và báo cáo

```powershell
.\.venv\Scripts\python.exe main.py foundation sample --count 200 --output data/evaluation/pending-new.jsonl
.\.venv\Scripts\python.exe main.py foundation sample-media --count 20 --output data/evaluation/pending-media-new.jsonl
.\.venv\Scripts\python.exe main.py foundation baseline --dataset data/evaluation/pending-p0-20261220.jsonl --media-dataset data/evaluation/pending-media-20261220.jsonl --output data/evaluation/baseline-new.json
```

Thêm `--predictions <file>` sau khi có dự đoán khớp input hash và nhãn đã
duyệt. Không tự gọi model hoặc gán nhãn trong lệnh baseline. Gate cần
`gate_pass` và `baseline_label` để so recall end-to-end, không suy ra
recall từ số request tiết kiệm. `evidence` được so với source catalog của
snapshot; không tin một cờ `supported=true` do file dự đoán tự khai.
Confidence cao chỉ là phân nhóm báo cáo khi dữ liệu có confidence hợp lệ,
không chứng minh hiệu chỉnh. Tập media phải có độ phủ ảnh/video phù hợp;
20 ảnh không thay phép thử video/ASR.

Artifact đã tạo trên dữ liệu thật:

- `data/evaluation/pending-p0-20261220.jsonl`: 5 bài, nhãn trống.
- `data/evaluation/pending-media-20261220.jsonl`: 20 media không trùng hash,
  nhãn/bbox/flags chờ người duyệt.
- `data/evaluation/baseline-roadmap-v13-20261220.json`: trạng thái chờ nhãn,
  không có điểm; 20 media hiện có đều là ảnh, còn thiếu độ phủ video.

Không thêm bài hoặc nguồn chính trị theo bộ từ khóa đính kèm để bù 195 mẫu
còn thiếu. Người vận hành cần chọn và cung cấp nguồn phù hợp cho tập đo.

## Tuyến provider

Lệnh `foundation routes` xem metadata không chứa key. `foundation routes
--configure <json>` nhận danh sách tối đa 10 tuyến localhost FreeLLMAPI:

```json
[
  {"id":"primary","model":"MODEL_ID","base_url":"http://127.0.0.1:31415/v1",
   "capabilities":["text"],"daily_requests":100,"daily_tokens":1000000,
   "circuit_threshold":3,"cooldown_seconds":60,"enabled":true}
]
```

Key có thể kế thừa cấu hình chính hoặc được bảo vệ bằng DPAPI khi nhập riêng.
Không thêm API key thật vào file cấu hình theo dõi bởi Git. Quota/circuit
được giữ trong SQLite để các tiến trình cùng chia sẻ. Token chưa biết được
reserve bảo thủ; không có số liệu chi phí thì để null. Không tự fallback
khi timeout, từ chối hoặc sai JSON vì có thể gây gọi lặp. Khi hết quota,
hàng đợi tạm dừng và giữ bài còn chờ. Không cấu hình tuyến mới tự động trên
gateway hay đổi key/model hiện có của người dùng.

## Embedding và tìm kiếm

`config/lexicon.yaml` mặc định không chứa danh sách chính trị hoặc nguồn
theo dõi. `foundation queries` xuất biến thể truy hồi, không chạy crawler.
Model embedding là tùy chọn qua `requirements-search.txt`, cần đường dẫn
model đã chuẩn bị cục bộ. Không tự tải model hoặc chạy remote code. Đọc API
ở https://www.sbert.net/docs/package_reference/sentence_transformer/model.html.
Chưa có model/tập vàng thì không bật chặn và không báo tỷ lệ tiết kiệm.

## Backup

```powershell
.\.venv\Scripts\python.exe main.py foundation backup --destination data/backups/new-backup
```

Đích phải mới và nằm ngoài DATA. Backup SQLite dùng API backup, sau đó chép
tệp được tham chiếu từ snapshot DB, kiểm tra SHA-256 và ghi manifest. Thiếu
tệp/hỏng/ngoài DATA được báo incomplete, không im lặng coi backup là đầy đủ.
Không chép key, browser profile hoặc model cache. Artifact hiện tại:
`data/backups/roadmap-v13-20261220/manifest.json`. Khả năng restore toàn bộ
phiên đăng nhập hay key không được bảo đảm bởi backup dữ liệu này.

## Kiểm tra thực tế

- Bộ kiểm thử kỹ thuật đầy đủ: 502 test đạt; sau thay đổi prompt v3, 34 test
  liên quan AI, tham chiếu, gateway và P0 được chạy lại và đạt.
- Smoke test audio/video tổng hợp chạy thật bằng Whisper/EasyOCR: có ASR,
  thời gian, OCR/bbox và fingerprint khung. Log:
  `data/roadmap-checks/media-smoke.log`.
- Hai lượt probe model thật có kết quả như bảng P0-7. Xem
  [kết quả và giới hạn](SECURITY_PROBE_RESULTS.md). Không suy ra độ chính xác
  nghiệp vụ từ số test hoặc tỷ lệ hợp lệ JSON.
- Backup `data/backups/roadmap-v13-20261220/manifest.json` hoàn tất với 63
  tệp tham chiếu và không có lỗi tại thời điểm sao lưu.

## Điều kiện tiếp tục

Không coi P0 đã nghiệm thu chỉ vì bộ kiểm thử kỹ thuật đạt. Cần thu thập
thêm tối thiểu 195 bài phù hợp, hai người duyệt/đơn vị mẫu theo hướng dẫn,
thêm độ phủ video/audio và cấu hình provider/model thực để đo. Những phần
P1/P2 chưa làm được giữ rõ trong bảng trên, không được gắn nhãn hoàn thành.
