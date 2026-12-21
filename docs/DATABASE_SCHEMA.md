# Database ContentLens — schema v16

Database hiện hành: `data/osint/osint.db`. Có 27 bảng; mọi kết nối ghi dùng WAL và khóa ngoại. Xem [danh mục dự án](PROJECT_INVENTORY.md) và [luồng sử dụng](OSINT_WORKFLOW.md).

Migration v16 bổ sung `media_ai_analyses` và index lịch sử. Nâng từ v15 chỉ thêm schema mới, giữ nguyên phiên bản bài/bình luận, phân tích và đánh giá; sao lưu trước thay đổi.

Migration v15 sao lưu SQLite đầy đủ trước khi gỡ các bảng bộ chấm điểm luật, KB/FTS5 và xác minh khẳng định. Các schema SQL cũ được giữ để nâng cấp database lịch sử. Khi nâng từ v13/v14, migration không chạy lại backfill làm thay đổi phiên bản bài/bình luận.

## Các bảng

| Bảng | Vai trò |
| --- | --- |
| `sources` | Nguồn thu thập và thông tin theo dõi |
| `posts` | Bài viết hiện hành và phiên bản dữ liệu |
| `comments` | Bình luận/phản hồi và quan hệ cha/gốc |
| `media` | Ảnh/audio/video gắn với bài hoặc bình luận |
| `post_versions` | Lịch sử nội dung và số liệu bài |
| `search_hits` | Kết quả tìm Trang/nhóm/hồ sơ |
| `keywords` | Từ khóa và thống kê truy vấn |
| `import_batches` | Nhật ký nhập dữ liệu |
| `crawl_runs` | Lượt thu thập và lỗi/tiến độ |
| `post_hits` | Liên kết bài với truy vấn/lượt thu thập |
| `crawl_observations` | Quan sát phát hiện/lọc bài |
| `entities` | Thực thể văn bản: URL/domain/điện thoại/tài khoản |
| `groq_assessments` | Kết quả AI, hợp đồng và snapshot; tên bảng được giữ để tương thích |
| `ai_reviews` | Lịch sử Chính xác/Cần thêm bằng chứng/Không chính xác |
| `media_processing_runs` | Tác vụ OCR/phiên âm media |
| `media_segments` | Đoạn phiên âm/OCR theo thời gian |
| `media_ai_analyses` | Lịch sử phân tích vision độc lập; snapshot khung/thời gian, hash, provider/model/prompt, usage và call ID |
| `raw_observations` | Quan sát raw bất biến |
| `content_fingerprints` | Dấu vân tay bài và media |
| `analysis_gate_events` | Quyết định gate trước AI |
| `media_blobs` | Các phiên bản byte media được lưu |
| `analysis_raw_refs` | Liên kết phân tích với raw |
| `comment_fingerprints` | Dấu vân tay bình luận |
| `media_frames` | Khung hình/video và vị trí |
| `analysis_media_evidence` | Liên kết bằng chứng đã kiểm tra với media |
| `model_calls` | Log lần gọi, token, trạng thái và chi phí nếu có |
| `provider_circuits` | Trạng thái giới hạn/lỗi tạm thời provider |

## Các cột và khóa ngoại

### sources

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `source_type` | `TEXT` | Có | — | — |
| `source_label` | `TEXT` | Có | — | — |
| `source_ref` | `TEXT` | Không | — | — |
| `created_at` | `TEXT` | Không | CURRENT_TIMESTAMP | — |
| `last_checked_at` | `TEXT` | Không | — | — |
| `metadata` | `TEXT` | Có | '{}' | — |
| `monitor_enabled` | `INTEGER` | Có | 0 | — |
| `collection_status` | `TEXT` | Không | — | — |
| `last_error` | `TEXT` | Không | — | — |

### posts

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `source_id` | `INTEGER` | Có | — | — |
| `post_key` | `TEXT` | Có | — | — |
| `content` | `TEXT` | Không | — | — |
| `posted_at` | `TEXT` | Không | — | — |
| `is_shared` | `INTEGER` | Có | 0 | — |
| `original_post_key` | `TEXT` | Không | — | — |
| `collected_at` | `TEXT` | Không | CURRENT_TIMESTAMP | — |
| `last_seen_at` | `TEXT` | Không | — | — |
| `url` | `TEXT` | Không | — | — |
| `author` | `TEXT` | Không | — | — |
| `author_url` | `TEXT` | Không | — | — |
| `posted_raw` | `TEXT` | Không | — | — |
| `reaction_count` | `INTEGER` | Không | — | — |
| `comment_count` | `INTEGER` | Không | — | — |
| `share_count` | `INTEGER` | Không | — | — |
| `metadata` | `TEXT` | Có | '{}' | — |
| `author_key` | `TEXT` | Không | — | — |
| `data_version` | `INTEGER` | Có | 0 | — |
| `comments_collected` | `INTEGER` | Có | 0 | — |
| `comments_requested` | `INTEGER` | Có | 0 | — |
| `comments_status` | `TEXT` | Có | 'not_requested' | — |
| `comments_last_scanned_at` | `TEXT` | Không | — | — |
| `is_available` | `INTEGER` | Không | — | — |
| `availability_checked_at` | `TEXT` | Không | — | — |
| `availability_reason` | `TEXT` | Không | — | — |

Khóa ngoại: `source_id` → `sources.id` (NO ACTION).

### comments

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `post_id` | `INTEGER` | Có | — | — |
| `parent_comment_id` | `INTEGER` | Không | — | — |
| `comment_key` | `TEXT` | Có | — | — |
| `content` | `TEXT` | Không | — | — |
| `created_at` | `TEXT` | Không | — | — |
| `reaction_count` | `INTEGER` | Không | 0 | — |
| `collected_at` | `TEXT` | Không | CURRENT_TIMESTAMP | — |
| `author` | `TEXT` | Không | — | — |
| `author_url` | `TEXT` | Không | — | — |
| `url` | `TEXT` | Không | — | — |
| `created_raw` | `TEXT` | Không | — | — |
| `parent_comment_key` | `TEXT` | Không | — | — |
| `root_comment_key` | `TEXT` | Không | — | — |
| `is_reply` | `INTEGER` | Không | — | — |
| `author_key` | `TEXT` | Không | — | — |

Khóa ngoại: `parent_comment_id` → `comments.id` (NO ACTION), `post_id` → `posts.id` (NO ACTION).

### media

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `post_id` | `INTEGER` | Không | — | — |
| `comment_id` | `INTEGER` | Không | — | — |
| `media_type` | `TEXT` | Có | — | — |
| `file_path` | `TEXT` | Không | — | — |
| `file_hash` | `TEXT` | Không | — | — |
| `ocr_text` | `TEXT` | Không | — | — |
| `position` | `INTEGER` | Không | 0 | — |
| `media_url` | `TEXT` | Không | — | — |
| `metadata` | `TEXT` | Có | '{}' | — |

Khóa ngoại: `comment_id` → `comments.id` (NO ACTION), `post_id` → `posts.id` (NO ACTION).

### post_versions

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `post_id` | `INTEGER` | Có | — | — |
| `content` | `TEXT` | Không | — | — |
| `content_sha256` | `TEXT` | Có | — | — |
| `author` | `TEXT` | Không | — | — |
| `reaction_count` | `INTEGER` | Không | — | — |
| `comment_count` | `INTEGER` | Không | — | — |
| `share_count` | `INTEGER` | Không | — | — |
| `seen_at` | `TEXT` | Có | — | — |

Khóa ngoại: `post_id` → `posts.id` (NO ACTION).

### search_hits

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `source_id` | `INTEGER` | Có | — | — |
| `keyword` | `TEXT` | Có | — | — |
| `entity_type` | `TEXT` | Có | — | — |
| `name` | `TEXT` | Không | — | — |
| `search_url` | `TEXT` | Không | — | — |
| `found_at` | `TEXT` | Có | — | — |
| `run_id` | `INTEGER` | Không | — | — |

Khóa ngoại: `source_id` → `sources.id` (NO ACTION), `run_id` → `crawl_runs.id` (NO ACTION).

### keywords

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `keyword` | `TEXT` | Có | — | — |
| `keyword_norm` | `TEXT` | Có | — | — |
| `category` | `TEXT` | Có | — | — |
| `origin` | `TEXT` | Có | 'user' | — |
| `enabled` | `INTEGER` | Có | 1 | — |
| `created_at` | `TEXT` | Có | — | — |
| `last_used_at` | `TEXT` | Không | — | — |
| `stats` | `TEXT` | Có | '{}' | — |

### import_batches

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `source_id` | `INTEGER` | Có | — | — |
| `file_name` | `TEXT` | Có | — | — |
| `file_format` | `TEXT` | Có | — | — |
| `total_rows` | `INTEGER` | Có | 0 | — |
| `inserted` | `INTEGER` | Có | 0 | — |
| `updated` | `INTEGER` | Có | 0 | — |
| `duplicates` | `INTEGER` | Có | 0 | — |
| `errors` | `TEXT` | Có | '[]' | — |
| `imported_at` | `TEXT` | Có | — | — |

Khóa ngoại: `source_id` → `sources.id` (NO ACTION).

### crawl_runs

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `job_id` | `TEXT` | Không | — | — |
| `owner_pid` | `INTEGER` | Không | — | — |
| `started_at` | `TEXT` | Có | — | — |
| `finished_at` | `TEXT` | Không | — | — |
| `config` | `TEXT` | Có | — | — |
| `posts_found` | `INTEGER` | Có | 0 | — |
| `posts_saved` | `INTEGER` | Có | 0 | — |
| `posts_filtered` | `INTEGER` | Có | 0 | — |
| `comments_found` | `INTEGER` | Có | 0 | — |
| `sources_completed` | `INTEGER` | Có | 0 | — |
| `sources_failed` | `INTEGER` | Có | 0 | — |
| `errors` | `INTEGER` | Có | 0 | — |
| `error_details` | `TEXT` | Có | '[]' | — |
| `status` | `TEXT` | Có | — | — |
| `stop_reason` | `TEXT` | Không | — | — |

### post_hits

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `post_id` | `INTEGER` | Có | — | — |
| `post_version_id` | `INTEGER` | Không | — | — |
| `keyword_id` | `INTEGER` | Không | — | — |
| `source_id` | `INTEGER` | Không | — | — |
| `run_id` | `INTEGER` | Có | — | — |
| `discovery_key` | `TEXT` | Có | — | — |
| `keyword_snapshot` | `TEXT` | Không | — | — |
| `query_url` | `TEXT` | Không | — | — |
| `position` | `INTEGER` | Không | — | — |
| `found_at` | `TEXT` | Có | — | — |

Khóa ngoại: `run_id` → `crawl_runs.id` (NO ACTION), `source_id` → `sources.id` (NO ACTION), `keyword_id` → `keywords.id` (SET NULL), `post_version_id` → `post_versions.id` (NO ACTION), `post_id` → `posts.id` (NO ACTION).

### crawl_observations

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `run_id` | `INTEGER` | Có | — | — |
| `post_key` | `TEXT` | Có | — | — |
| `discovery_key` | `TEXT` | Có | — | — |
| `outcome` | `TEXT` | Có | — | — |
| `reason` | `TEXT` | Không | — | — |
| `found_at` | `TEXT` | Có | — | — |

Khóa ngoại: `run_id` → `crawl_runs.id` (NO ACTION).

### entities

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `post_id` | `INTEGER` | Không | — | — |
| `comment_id` | `INTEGER` | Không | — | — |
| `entity_type` | `TEXT` | Có | — | — |
| `value_norm` | `TEXT` | Có | — | — |
| `value_raw` | `TEXT` | Không | — | — |
| `evidence_source` | `TEXT` | Có | 'post' | — |
| `extractor_version` | `TEXT` | Có | '1' | — |

Khóa ngoại: `comment_id` → `comments.id` (CASCADE), `post_id` → `posts.id` (CASCADE).

### groq_assessments

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `post_id` | `INTEGER` | Có | — | — |
| `data_version` | `INTEGER` | Có | — | — |
| `created_at` | `TEXT` | Có | — | — |
| `requested_model` | `TEXT` | Có | — | — |
| `model` | `TEXT` | Có | — | — |
| `prompt_version` | `TEXT` | Có | — | — |
| `prompt_hash` | `TEXT` | Có | — | — |
| `input_hash` | `TEXT` | Có | — | — |
| `cache_key` | `TEXT` | Có | — | — |
| `config_snapshot` | `TEXT` | Có | — | — |
| `input_snapshot` | `TEXT` | Có | — | — |
| `result` | `TEXT` | Có | — | — |
| `usage` | `TEXT` | Có | — | — |
| `provider` | `TEXT` | Không | — | — |
| `served_provider` | `TEXT` | Không | — | — |
| `prompt_text` | `TEXT` | Không | — | — |
| `lexicon_version` | `TEXT` | Không | — | — |
| `kb_snapshot` | `TEXT` | Có | '{}' | — |
| `supersedes_id` | `INTEGER` | Không | — | — |

Khóa ngoại: `supersedes_id` → `groq_assessments.id` (NO ACTION), `post_id` → `posts.id` (CASCADE).

### ai_reviews

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `assessment_id` | `INTEGER` | Có | — | — |
| `verdict` | `TEXT` | Có | — | — |
| `reviewer` | `TEXT` | Có | — | — |
| `note` | `TEXT` | Có | '' | — |
| `reviewed_at` | `TEXT` | Có | — | — |

Khóa ngoại: `assessment_id` → `groq_assessments.id` (CASCADE).

### media_processing_runs

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `media_id` | `INTEGER` | Có | — | — |
| `status` | `TEXT` | Có | — | — |
| `stage` | `TEXT` | Có | 'queued' | — |
| `progress` | `REAL` | Có | 0 | — |
| `config` | `TEXT` | Có | — | — |
| `file_hash` | `TEXT` | Có | — | — |
| `result_metadata` | `TEXT` | Có | '{}' | — |
| `error` | `TEXT` | Không | — | — |
| `owner_pid` | `INTEGER` | Không | — | — |
| `cancel_requested` | `INTEGER` | Có | 0 | — |
| `created_at` | `TEXT` | Có | — | — |
| `started_at` | `TEXT` | Không | — | — |
| `finished_at` | `TEXT` | Không | — | — |

Khóa ngoại: `media_id` → `media.id` (NO ACTION).

### media_segments

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `run_id` | `INTEGER` | Có | — | — |
| `position` | `INTEGER` | Có | — | — |
| `kind` | `TEXT` | Có | — | — |
| `start_ms` | `INTEGER` | Có | — | — |
| `end_ms` | `INTEGER` | Có | — | — |
| `text` | `TEXT` | Có | — | — |
| `metadata` | `TEXT` | Có | '{}' | — |

Khóa ngoại: `run_id` → `media_processing_runs.id` (NO ACTION).

### raw_observations

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `post_id` | `INTEGER` | Có | — | — |
| `post_key` | `TEXT` | Có | — | — |
| `crawl_run_id` | `INTEGER` | Không | — | — |
| `kind` | `TEXT` | Có | — | — |
| `collected_at` | `TEXT` | Có | — | — |
| `payload_path` | `TEXT` | Có | — | — |
| `payload_sha256` | `TEXT` | Có | — | — |
| `collector_version` | `TEXT` | Có | — | — |

### content_fingerprints

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `post_id` | `INTEGER` | Không | — | — |
| `media_id` | `INTEGER` | Không | — | — |
| `algorithm` | `TEXT` | Có | — | — |
| `value` | `TEXT` | Có | — | — |
| `locator` | `TEXT` | Có | '' | — |
| `metadata` | `TEXT` | Có | '{}' | — |
| `created_at` | `TEXT` | Có | — | — |

Khóa ngoại: `media_id` → `media.id` (CASCADE), `post_id` → `posts.id` (CASCADE).

### analysis_gate_events

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `post_id` | `INTEGER` | Không | — | — |
| `data_version` | `INTEGER` | Không | — | — |
| `input_hash` | `TEXT` | Có | — | — |
| `decision` | `TEXT` | Có | — | — |
| `config_snapshot` | `TEXT` | Có | — | — |
| `created_at` | `TEXT` | Có | — | — |

Khóa ngoại: `post_id` → `posts.id` (NO ACTION).

### media_blobs

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `media_id` | `INTEGER` | Có | — | — |
| `file_hash` | `TEXT` | Có | — | — |
| `file_path` | `TEXT` | Có | — | — |
| `created_at` | `TEXT` | Có | — | — |

### analysis_raw_refs

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `assessment_id` | `INTEGER` | Có | — | 1 |
| `observation_id` | `INTEGER` | Có | — | 2 |

Khóa ngoại: `observation_id` → `raw_observations.id` (NO ACTION), `assessment_id` → `groq_assessments.id` (NO ACTION).

### comment_fingerprints

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `comment_id` | `INTEGER` | Có | — | 1 |
| `algorithm` | `TEXT` | Có | — | 2 |
| `value` | `TEXT` | Có | — | 3 |
| `created_at` | `TEXT` | Có | — | — |

Khóa ngoại: `comment_id` → `comments.id` (CASCADE).

### media_frames

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `media_id` | `INTEGER` | Có | — | — |
| `run_id` | `INTEGER` | Có | — | — |
| `frame_index` | `INTEGER` | Có | — | — |
| `t_ms` | `INTEGER` | Có | — | — |
| `file_path` | `TEXT` | Có | — | — |
| `phash` | `TEXT` | Không | — | — |
| `ocr_text` | `TEXT` | Có | '' | — |
| `regions` | `TEXT` | Có | '[]' | — |

Khóa ngoại: `run_id` → `media_processing_runs.id` (NO ACTION), `media_id` → `media.id` (NO ACTION).

### analysis_media_evidence

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `INTEGER` | Có | — | 1 |
| `assessment_id` | `INTEGER` | Có | — | — |
| `source_id` | `TEXT` | Có | — | — |
| `media_id` | `INTEGER` | Có | — | — |
| `frame_id` | `INTEGER` | Không | — | — |
| `quote` | `TEXT` | Có | — | — |
| `location` | `TEXT` | Có | — | — |

Khóa ngoại: `frame_id` → `media_frames.id` (NO ACTION), `media_id` → `media.id` (NO ACTION), `assessment_id` → `groq_assessments.id` (NO ACTION).

### model_calls

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `id` | `TEXT` | Có | — | 1 |
| `route_id` | `TEXT` | Có | — | — |
| `day` | `TEXT` | Có | — | — |
| `capability` | `TEXT` | Có | — | — |
| `requested_model` | `TEXT` | Có | — | — |
| `served_model` | `TEXT` | Không | — | — |
| `status` | `TEXT` | Có | — | — |
| `reserved_tokens` | `INTEGER` | Có | 0 | — |
| `total_tokens` | `INTEGER` | Không | — | — |
| `started_at` | `TEXT` | Có | — | — |
| `finished_at` | `TEXT` | Không | — | — |
| `error_code` | `TEXT` | Không | — | — |
| `elapsed_ms` | `INTEGER` | Không | — | — |
| `estimated_cost` | `REAL` | Không | — | — |

### provider_circuits

| Cột | Kiểu | Bắt buộc | Mặc định | Khóa chính |
| --- | --- | --- | --- | --- |
| `route_id` | `TEXT` | Có | — | 1 |
| `failures` | `INTEGER` | Có | 0 | — |
| `open_until` | `REAL` | Có | 0 | — |

### media_ai_analyses

`id`, `media_id` (khóa ngoại đến media, xóa cùng media khi người dùng xóa dữ liệu), `created_at`, `provider`, `requested_model`, `model`, `profile_id`, `profile_revision`, `prompt_version`, `prompt_hash`, `file_hash`, `input_snapshot`, `result`, `usage`, `call_id`. Ba trường snapshot/result/usage lưu JSON; không lưu key hoặc base64 trong bản ghi phân tích. Chỉ mục `(media_id,id DESC)` dùng để đọc lịch sử. Khi gộp media trùng, chuyển liên kết phân tích sang bản ghi được giữ.

## Ràng buộc và bảo toàn dữ liệu

Raw có trigger chặn sửa/xóa trực tiếp. Media gắn đúng một chủ sở hữu bài/bình luận; dấu vân tay và bằng chứng giữ định vị nguồn. Đánh giá người duyệt có lịch sử và kiểm tra lần phân tích/phiên bản nguồn khi ghi. Chi tiết CHECK/index/trigger nằm trong các file schema SQL và migration được liệt kê ở danh mục dự án.

`data/posts.db` và các file `*.before-v*.db` là dữ liệu độc lập/bản sao phục hồi; không tự xóa hoặc nhập lại. Các trường/snapshot cũ nằm sẵn trong kết quả AI vẫn được giữ nguyên.
