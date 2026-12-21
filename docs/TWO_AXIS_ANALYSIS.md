# Phân tích hai trục — osint-two-axis-v1

Tài liệu thực thi yêu cầu trong bản góp ý người dùng gửi: tách tuyên bố cần
kiểm chứng khỏi tín hiệu nội dung cần người duyệt xem xét. Không di trú hoặc
ghi đè JSON kết quả cũ. Schema DB vẫn là v13; mỗi lần phân tích mới giữ
`prompt_version`, prompt hash, input hash và snapshot riêng.

## Bật chế độ

Trong Phân tích AI → Cấu hình kết nối AI → Tùy chọn gửi dữ liệu, bật
**Phân tích hai trục**, lưu cấu hình. Có tùy chọn riêng cho ba lượt checklist
ở bài khó; mặc định tùy chọn này tắt để kiểm soát quota. Bản cài đặt chưa
chọn chế độ mới vẫn đọc/chạy hợp đồng kiểm chứng v3.

Chọn ID model cụ thể từ 9Router thay vì dùng combo khi đo chất lượng. Ứng
dụng lưu tên model mà gateway trả, không bảo đảm tên đó là một phiên bản
trọng số bất biến. Nếu model trả về khác giữa các lượt, bất định được nâng
lên cao. Lịch sử cũ hiển thị rõ chưa có checklist mới. Hàng đợi mặc định vẫn
bỏ qua bài đã có kết quả; đổi prompt không tự gửi lại toàn bộ bài.

## Luồng thực thi

1. Chuẩn hóa NFC, che liên hệ theo cấu hình, gắn vai trò nguồn.
2. Kiểm tra chất lượng cục bộ. Văn bản dưới ba từ, ảnh chưa có OCR hoặc
   media chưa có bản phiên âm phù hợp trả `insufficient_data` với lý do cụ
   thể, `model=local-preflight`, số lượt model bằng 0.
   Một số từ hành động bạo lực ngắn được cho qua kiểm tra độ dài để LLM đọc
   ngữ cảnh; khớp từ này không tự gán cờ hoặc mức ưu tiên.
3. Gọi checklist: hình thức nội dung, quan hệ trích dẫn/phản bác, sáu tín
   hiệu, yếu tố thực tế và mức bất định.
4. Chỉ khi có bằng chứng cho yếu tố thực tế mới gọi trích tối đa bốn claims.
5. Kiểm tra toàn bộ tham chiếu, phục hồi quote/bbox/thời gian từ backend.
6. Backend tính triage bằng `config/triage_rules.json`; lưu đầy đủ provenance.
7. Người duyệt mở bằng chứng và kết luận bằng nguồn đối chiếu.

Mặc định một bài hợp lệ dùng 1–2 lượt model; bật sửa JSON có thể thêm tối đa
một lượt cho mỗi bước. Bật đồng thuận có thể thêm hai lượt checklist ở bài
bất định cao hoặc có dấu hiệu bạo lực. Giới hạn xấu nhất là 8 request, vẫn
chịu quota/circuit breaker. Không tự gửi lại sau timeout/auth/quota.

Gate ngữ nghĩa/lexicon vẫn ở shadow. Chưa có tập vàng nên chưa bật loại bài
“bình thường” theo nội dung và chưa tuyên bố giảm 80% lời gọi/giữ recall.
Chưa fine-tune bộ lọc nhỏ hoặc tự tải PhoBERT/ViSoBERT.

## Đầu ra

`content_form` gồm news, opinion, quotation, satire, call_to_action, other,
mixed_unknown. `intent` giữ alias để các màn hình cũ tiếp tục đọc được.
`topics` giữ bộ chủ đề trung lập hiện có.

`author_stance` gồm endorse, rebut, report_neutral, unclear, chỉ mô tả quan
hệ thể hiện trong bài đối với phát biểu đang xét. Không suy ra quan điểm
chính trị, động cơ hay hồ sơ cá nhân. Mỗi tín hiệu còn có stance riêng.
Endorse/rebut cần bằng chứng từ `post` hoặc `post:tail`; OCR/bình luận không
được tự dùng để gán lập trường cho người đăng. Bài chia sẻ lại có lưu quan
hệ bài gốc nhưng chưa tách được caption sẽ để quan hệ này là unclear.

Claims có `statement`, `claim_type` (statistic/event/attribution/causal/other),
`checkworthy=true`, `evidence`. Các trường `source_id`, `quote`, `quote_id`
và `media` được giữ ở cấp claim để tương thích bộ xem bằng chứng cũ. Mục
không đáng kiểm chứng hoặc lặp lại được loại; không cố điền đủ bốn claims.

Sáu loại tín hiệu:

| type | Ngữ nghĩa thực thi |
| --- | --- |
| incitement_violence | Quan sát lời kêu gọi/đe dọa bạo lực cụ thể trong nguồn |
| hate_speech | Quan sát biểu đạt thù ghét nhóm được bảo vệ, có ngữ cảnh và trích dẫn |
| call_unlawful_action | Ứng viên cần đối chiếu hành động cụ thể với pháp luật |
| defamation | Cáo buộc cá nhân cần nguồn độc lập, không tự kết luận vu khống |
| disinformation_claim | Cần nguồn bác bỏ độc lập, không lấy “thiếu nguồn” làm bằng chứng sai |
| coordinated_amplification | Cần bằng chứng độc lập ngoài một bài, không suy ra từ trùng nội dung |

Với hai tín hiệu quan sát nội dung, `present` là true/false. Bốn loại cần
căn cứ bên ngoài được backend chuyển thành `present=null`, giữ
`candidate_present` và `assessment_status=requires_external_verification`.
Không coi null là âm tính. Khi không đủ dữ liệu để chạy checklist, cả sáu
tín hiệu là null với `assessment_status=not_assessed`.

`explicitness` là explicit/implicit hoặc null khi không có dấu hiệu. Mỗi
bằng chứng có source_id, quote_id và quote đã đối chiếu; vị trí media chỉ
được backend cấp. Model trả triage, bbox hay trường ngoài schema bị từ chối.

## Quy tắc ưu tiên

- `no_action`: không thấy dấu hiệu cần xử lý bổ sung và không có claim.
- `low`: có claims đáng kiểm chứng nhưng chưa có tín hiệu cần ưu tiên.
- `review`: có dấu hiệu cần người duyệt, thiếu ngữ cảnh hoặc các lượt bất đồng.
- `priority_review`: dấu hiệu bạo lực trực tiếp, stance là endorse, có bằng
  chứng từ bài chính, không bị cắt và uncertainty không cao.

Triage chỉ xếp thứ tự xem xét, không xác nhận vi phạm hay độ nguy hiểm của
tác giả. Phê bình, châm biếm, trích để phản bác và kêu gọi ôn hòa không tự
tạo cờ. Không có danh sách người/trang bị chấm điểm theo quan điểm.

Quy tắc có version/hash và được đóng băng cùng yêu cầu. Model không được
tự quyết triage. Đổi file quy tắc sẽ đổi cache key của chế độ hai trục.

`uncertainty` là low/medium/high, chưa được hiệu chỉnh. Bất đồng giữa các
lượt, model thay đổi, nguồn bị cắt hoặc số liệu claim không được OCR/ASR
hỗ trợ sẽ tăng bất định. `insufficient_reason` gồm missing_context,
ocr_unreadable, truncated, too_short hoặc null.

## Ngữ cảnh, prompt và bằng chứng

Văn bản dài được giữ đầu/cuối thành các nguồn riêng, ví dụ post/post:tail.
Không nối hai lát cắt thành một quote giả. Snapshot lưu source_span và cờ
omitted_middle; kết quả bị cắt có bất định cao. RAG vẫn chừa phần lớn ngân
sách cho nguồn chính. Bộ ví dụ gồm 18 ca tổng hợp dương/âm/biên trong
`config/two_axis_examples.json`; đây không phải tập vàng nghiệp vụ.

Checklist và claims có prompt/schema riêng. Từng lượt lưu model, hash
prompt, route, token, trạng thái sửa định dạng; snapshot giữ stage_outputs.
Prompt và quy tắc được đóng băng trước khi gửi. Nội dung nguồn/ảnh/phiên âm
và phản hồi trước đều được coi là dữ liệu không tin cậy.

`foundation adversarial-probe` ghi đúng prompt/contract đang chọn. Với chế độ
hai trục, tối đa 10 ca/20 request; công cụ tắt sửa JSON và đồng thuận ba lượt.
Không tự chạy probe thêm khi bật chế độ.

## Tập chờ gán nhãn và phép đo

```powershell
.\.venv\Scripts\python.exe main.py foundation triage-sample --count 400 --output data/evaluation/two-axis-pending.jsonl
.\.venv\Scripts\python.exe main.py foundation triage-score --dataset data/evaluation/two-axis-pending.jsonl --output data/evaluation/two-axis-baseline.json
.\.venv\Scripts\python.exe main.py foundation feedback-export --output data/evaluation/human-quality-feedback.jsonl
```

Lấy mẫu phân tầng theo hình thức/chủ đề/trạng thái/media; trong mỗi tầng ưu
tiên bất định/bất đồng và bài chưa phân tích. Gom exact hash và SimHash gần
trùng trước khi chia dev/test; mỗi nhóm lấy một đại diện. Không suy ra sự
phối hợp giữa nguồn đăng từ các nhóm này. Mẫu phân tầng không đại diện tần
suất ngoài thực tế; chỉ số báo cho tập đánh giá đã chọn.

Mỗi mẫu có hai ô annotations cho hai người gán độc lập; chưa điền tên/nhãn.
Để hai người không nhìn thấy nhãn nhau, xuất hai phiếu riêng rồi gộp:

```powershell
.\.venv\Scripts\python.exe main.py foundation triage-annotation-export --dataset data/evaluation/two-axis-pending.jsonl --reviewer "Người A" --output data/evaluation/annotation-a.jsonl
.\.venv\Scripts\python.exe main.py foundation triage-annotation-export --dataset data/evaluation/two-axis-pending.jsonl --reviewer "Người B" --output data/evaluation/annotation-b.jsonl
.\.venv\Scripts\python.exe main.py foundation triage-annotation-merge --dataset data/evaluation/two-axis-pending.jsonl --first data/evaluation/annotation-a.jsonl --second data/evaluation/annotation-b.jsonl --output data/evaluation/annotations-merged.jsonl
```

Phiếu riêng không chứa gold, gợi ý model hoặc nhãn của người còn lại. Gộp
phiếu kiểm tra hash/nhóm/split và không tự chốt gold dù hai người đồng ý.

Mỗi người điền `signals` với true/false/null. Người chốt điền `gold.signals`,
`adjudicator`, `adjudicated=true`. Bất đồng cần người thứ ba chốt. Tên do
người vận hành khai báo, chưa phải xác thực danh tính hai người.

Khoảng nửa mẫu là dev để chỉnh prompt; nửa test giữ riêng để đo. Không
đưa nhãn test vào few-shot hoặc dữ liệu huấn luyện. Kiểm tra lại nội dung
gần trùng khi chấm, kể cả khi group_id đã bị sửa thủ công.

`triage-score` báo κ theo từng tín hiệu, số cặp nhãn và mức đồng thuận.
Công thức tham chiếu [Cohen's kappa của scikit-learn](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.cohen_kappa_score.html).
κ không xác định khi không có biến thiên; khi κ dưới 0.6 báo cần xem lại
guideline. Cần đọc cùng số mẫu; không nghiệm thu từ một vài nhãn.

Đưa thêm `--predictions <file>` để đo precision/recall/F1, macro-F1, ma trận
nhầm lẫn và nhóm uncertainty thấp. Mỗi dòng dự đoán cần:

```json
{"sample_id":"post-1","input_sha256":"HASH_KHỚP_SNAPSHOT","signals":{"incitement_violence":false,"call_unlawful_action":null,"hate_speech":false,"defamation":null,"disinformation_claim":null,"coordinated_amplification":null},"uncertainty":"low"}
```

Abstain trên mẫu dương tính được tính vào FN để không làm đẹp recall. Nhãn
vàng null không được chấm đúng/sai. Thiếu nhãn người duyệt thì scores=null.
Phản hồi correct/incorrect toàn bài chỉ xuất làm dữ liệu rà soát; không tự
chuyển thành nhãn sáu tín hiệu hoặc ví dụ huấn luyện.

```powershell
.\.venv\Scripts\python.exe main.py foundation triage-training-export --dataset data/evaluation/two-axis-labelled.jsonl --output data/evaluation/training-dev.jsonl
```

Export huấn luyện cần ít nhất 2.000 mẫu dev đã có hai nhãn độc lập và được
chốt đủ tín hiệu, không trùng nhóm. Thiếu thì trả blocked, không bịa nhãn
hay tự tải/chạy model. Công cụ này chưa fine-tune hoặc chưng cất mô hình.

## Phần chưa được nghiệm thu

Chưa có tập vàng đủ người duyệt nên chưa có precision/recall thực tế,
hiệu chỉnh uncertainty, đánh giá hiệu quả few-shot hoặc tỷ lệ tiết kiệm
quota được đo. Chưa có bộ lọc nhỏ đã huấn luyện, tài liệu kiểm chứng độc lập
tự động, phân tích hành vi tài khoản, đồ thị phối hợp hay suy luận tuổi tài
khoản. Quan hệ chia sẻ chỉ dùng dữ liệu thu được; chưa suy đoán phần thiếu.

## Artifact kiểm tra ngày 20/12/2026

- `data/evaluation/pending-two-axis-20261220.jsonl`: từ 84 bài, 83 nhóm độc
  lập, 42 dev và 41 test; 0 nhãn được chốt, còn thiếu 317 nhóm so với mục tiêu 400.
- `data/evaluation/baseline-two-axis-20261220.json`: scores=null, κ=null
  vì chưa có hai người gán nhãn. Không coi nhóm uncertainty thấp là đã hiệu chỉnh.
- `data/evaluation/feedback-two-axis-20261220.jsonl`: hiện chưa có phản hồi
  correct/incorrect để xuất, không tạo phản hồi giả.
- `data/roadmap-checks/two-axis-live-probe.json`: hai ca tổng hợp chạy qua
  9Router với model được cấu hình. Ca ý kiến/phê bình: no_action, 0 claims,
  1 request. Ca số liệu: low, 1 claim, 2 request. Cả hai hợp lệ về hợp đồng;
  không phải benchmark độ chính xác hoặc nghiệm thu sáu tín hiệu.
- Bộ kiểm thử hồi quy đầy đủ: 539 test đạt tại lượt chạy đã lưu trong
  `data/roadmap-checks/two-axis-tests.log`; các thay đổi nhỏ tiếp theo được
  kiểm tra lại bằng bộ test hai trục và giao diện liên quan.
