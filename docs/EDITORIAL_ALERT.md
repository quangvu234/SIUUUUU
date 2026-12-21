# editorial-alert-v1 — bổ sung có cờ, không viết lại hệ thống

Chế độ thứ ba, chạy song song với `osint-verification-v3` và `two-axis-staged-v1`.
Cảnh báo khi bài viết gắn Đảng, Nhà nước, chính sách hoặc lãnh đạo trong vai trò
công vụ với nhận định tiêu cực, kể cả khi sự gắn kết chỉ xuất hiện ở tiêu đề.
Nhắc tên đơn thuần không tạo cảnh báo.

Cảnh báo phục vụ đọc và đánh giá nội dung; không phải kết luận “phản động”,
sai sự thật hoặc vi phạm pháp luật.

## 1. Hợp đồng dữ liệu

Nguồn chuẩn nằm trong repo, không gõ lại trong code:

| Tệp | Vai trò |
| --- | --- |
| `config/editorial_rules.json` | Mã T0–T5, C1–C9, `voice`, `body_support`, `decision`, `priority`, giới hạn độ dài, ánh xạ nhãn |
| `config/editorial_system_prompt.txt` | System prompt, dùng nguyên văn |
| `config/editorial_post_prompt.txt` | Prompt từng bài, dùng nguyên văn |

Bắt buộc:

- Pydantic `Extra.forbid` + `strict=True`.
- Mọi giá trị enum lấy từ file luật, không hard-code.
- `prompt_hash` = sha256(system prompt + post prompt + sha256 file luật).
- Thiếu hoặc sai file luật: báo lỗi rõ, chưa gọi model.

## 2. Bất biến nghiệp vụ phải kiểm tra

1. `targets[].code` thuộc T0–T5; `findings[].label` thuộc C1–C9.
2. Mỗi `finding` bắt buộc `evidence`, `source_field`, `voice`.
3. `evidence` phải khớp nguyên văn một segment; backend thay bằng trích dẫn đã xác thực.
4. `ALERT` ⇒ `priority` ∈ {P1, P2, P3}; `NO_ALERT` ⇒ `priority = NONE`; `CONTEXT_REVIEW` mặc định P3.
5. `ALERT` bắt buộc có ít nhất một `finding`; `NO_ALERT` bắt buộc `findings = []`.
6. `negative_content_origin` không rỗng khi có finding thuộc diện trích dẫn hoặc bị phản bác.
7. Không nhận trường ngoài schema; không nhận `triage`, `label`, xác suất do model tự thêm.
8. `post_id` trả về phải trùng đầu vào.

## 3. Phân tích tiêu đề

Bảng dữ liệu `posts` chưa có cột `title`. Quy ước:

- Chỉ dùng dòng đầu tiên của nội dung khi dòng đó ngắn (≤ 160 ký tự) và tách được khỏi phần thân.
- Luôn ghi `title_origin = "inferred"`; không có tiêu đề thì `title_text = null`,
  `title_origin = "absent"`, `body_support = "not_applicable"`.
- Phần thân là phần còn lại sau dòng tiêu đề.
- Tiêu đề gắn đối tượng với nhận định tiêu cực vẫn tạo cảnh báo kể cả khi thân bài
  không nhắc lại; khi đó `body_support` thường là `not_demonstrated_in_body` và
  `priority = P2` nếu là quy trách nhiệm sai phạm.
- Phân biệt căn cứ về cơ quan/bộ máy với căn cứ về cá nhân; không suy trách nhiệm
  cá nhân chỉ từ chức vụ.

Thiếu `shared_post_text` và `author_comment_on_share`: để `null` và ghi vào `limitations`.

## 4. Ánh xạ sang trường cũ (không đổi schema)

| Kết quả | Trường lưu |
| --- | --- |
| `analysis_version` | `editorial-alert-v1` |
| `ALERT` / `CONTEXT_REVIEW` / `NO_ALERT` | `suggested_label` = `needs_verification` / `insufficient_data` / `no_claims` |
| `alert.priority` | `result.alert.priority` (P1/P2/P3/NONE) |
| `findings[]` | giữ nguyên trong `result.findings`, đồng thời đẩy evidence vào `result.evidence` |
| `claims_to_verify[]` | `result.claims[]` với `statement` = `claim`, giữ `source_id`/`quote` đã xác thực |
| `summary` | `result.reason` (nối thêm lý do cảnh báo) |
| `reviewer_questions` | `result.missing_information` |
| `limitations` | `result.limitations` |

`intent` và `topics`: giữ giá trị mặc định hợp lệ (`other`, `["public_policy"]`) nếu mô hình không trả;
không thêm trường mới vào schema đã có.

## 5. Các bước thực hiện

Mỗi bước một lượt. Hết bước dừng, báo lại, chờ duyệt.

### Bước 1 — Dữ liệu tiêu chí (đã có sẵn trong repo)

Kiểm tra 3 tệp `config/` đọc được, JSON hợp lệ, `version = editorial-alert-v1`,
đủ T0–T5 và C1–C9. Tạo `tests/test_editorial_rules.py` kiểm tra đúng tập mã,
không thừa mã, ánh xạ nhãn đầy đủ.

### Bước 2 — Hợp đồng và bộ phân tích

Tạo `fb_scraper/analysis/ai/editorial_contract.py` và `fb_scraper/analysis/ai/editorial.py`.

- `analyze(settings, segments, context)` gọi đúng **một lượt** `routing.request`.
- Xác thực trích dẫn theo cách của `two_axis_inference.resolve`: dựng wrapper legacy rồi
  gọi `contracts.validate`, thay bằng `quote` do backend phục hồi.
- Trả `{result, model, usage, routing, processing}` như các protocol khác.
- Bọc mọi lỗi schema thành `AIError` với mã `response_schema` / `evidence_reference`.

Test `tests/test_editorial.py` dùng phản hồi mô phỏng, không gọi mạng:
ALERT/P2, CONTEXT_REVIEW/P3, NO_ALERT/NONE, quote sai, thiếu `source_field`,
`ALERT` thiếu finding, `NO_ALERT` mà priority khác NONE, model tự thêm trường.

### Bước 3 — Nối sau cờ

- `config.py`: thêm `editorial_enabled: True` vào `DEFAULTS`.
- `service.py`: chọn protocol theo thứ tự `editorial_enabled` → `two_axis_enabled` → v3.
  `prompt_version` = `editorial-alert-v1`; `prompt_hash` gồm cả hash file luật.
- Không sửa nhánh cũ, không đổi định dạng kết quả cũ.

Test: cờ tắt cho kết quả y như trước; cờ bật cho `analysis_version` mới; đổi file luật đổi cache key.

### Bước 4 — Giao diện

- `ai-result.js`: `renderEditorial()` chỉ chạy khi `analysis_version === 'editorial-alert-v1'`.
  Hiển thị quyết định, ưu tiên, đối tượng, nhãn, `body_support`, trích dẫn, `limitations`,
  và dòng cảnh báo khi nội dung chỉ là trích dẫn hoặc bị tác giả phản bác.
- `ai.html` + `ai.js`: một checkbox gắn với `editorial_enabled`.

Test giao diện: bài mẫu hiển thị ALERT/P2 kèm câu “phần thân chưa chứng minh”;
bài không có đối tượng hiển thị NO_ALERT.

## 6. Không được đụng

```text
contracts.py  two_axis*.py  routing.py  inputs.py  client.py  gate.py
ai_reviews.py  migration_v15.py  schema*.sql  migration_*.py  batch*.py
tests hiện có (chỉ được thêm file test mới)
```

Không xóa tệp, không migration, không đổi định dạng kết quả v3.
Nếu buộc phải sửa tệp trong danh sách trên: dừng và báo.

## 7. Ví dụ chuẩn

Tiêu đề: “Ông Tô Lâm và bộ máy hành xử trái pháp luật”.
Thân bài chỉ nêu nhận định chung, không nêu hành vi hay quyết định cụ thể của ông.

```json
{
  "scope": "in_scope",
  "title_analysis": {
    "title_origin": "inferred",
    "sentiment": "negative",
    "body_support": "not_demonstrated_in_body",
    "explanation": "Tiêu đề quy trách nhiệm cho cá nhân; thân bài chưa nêu hành vi cụ thể của ông."
  },
  "alert": {"decision": "ALERT", "priority": "P2", "negative_content_origin": ["author_endorsed"]}
}
```

`claims_to_verify` để `status = "unverified"` vì chưa có tài liệu được đọc.
