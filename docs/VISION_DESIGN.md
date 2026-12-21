# Thiết kế phân tích hình ảnh và video bằng LLM đa phương thức

Trạng thái: đề xuất triển khai trên OSINT Workspace, hiện đã có nền tảng P0 schema v13. Tài liệu này
không có nghĩa chức năng thị giác đã được triển khai hoặc gateway hiện tại đã
được xác nhận hỗ trợ ảnh/video.

## 1. Mục tiêu và đầu ra

Người dùng chọn ảnh/video, nhập yêu cầu hoặc chọn tác vụ: mô tả, tóm tắt,
đọc biểu đồ, lập dòng thời gian, trích tuyên bố cần đối chiếu hoặc hỏi đáp.
Kết quả có liên kết tới ảnh, khung hình hoặc đoạn lời thoại đã sử dụng.

Ba loại dữ liệu được hiển thị riêng:

- Văn bản nguồn: nội dung bài, OCR và phiên âm, có thể trích nguyên văn từ
  văn bản đã lưu. OCR/phiên âm vẫn là kết quả nhận dạng có thể sai.
- Quan sát thị giác: nhận xét do mô hình sinh từ ảnh/khung hình.
- Kết luận kiểm chứng: do con người đối chiếu tài liệu và lưu lại.

Một mô tả khớp ảnh được tham chiếu chưa chứng minh mô tả đó chính xác. Backend
kiểm tra được nguồn có tồn tại và thuộc yêu cầu, không tự xác nhận tính đúng
sai của nhận xét thị giác hay sự kiện ngoài đời.

## 2. Kiến trúc

```mermaid
flowchart TD
    A[Ảnh hoặc video đã nhập] --> B[Lưu bản gốc, hash và metadata]
    B --> C{Loại nội dung}
    C -->|Ảnh| D[Chuẩn hóa ảnh, xem trước ảnh gửi]
    C -->|Video| E[Chọn khung hình và chia cửa sổ thời gian]
    E --> F[Khung hình, timestamp, lời phiên âm tương ứng]
    D --> G[Vision adapter]
    F --> G
    G --> H[Model đa phương thức đã kiểm tra khả năng]
    H --> I[Kiểm tra JSON và tham chiếu nguồn]
    I --> J[Lưu quan sát theo phiên bản]
    J --> K[Tổng hợp, hỏi đáp và trích tuyên bố]
    K --> L[Người dùng xem nguồn và kiểm chứng]
```

Luồng mặc định dùng ảnh hoặc chuỗi khung hình qua gateway hiện tại. Một adapter
video trực tiếp có thể bổ sung sau cho provider thực sự hỗ trợ tệp video;
không giả định endpoint Chat Completions nhận được MP4.

## 3. Model, gateway và cấu hình

Giữ cấu hình kết nối FreeLLMAPI hiện có, bổ sung cấu hình thị giác riêng:

```json
{
  "vision_model": "ID-model-ho-tro-anh",
  "vision_transport": "chat_images",
  "vision_detail": "auto",
  "vision_max_images_per_request": 8,
  "vision_max_total_frames": 60,
  "vision_max_image_side": 1280,
  "vision_max_request_bytes": 12582912,
  "vision_auto_repair": false
}
```

Các con số là giới hạn khởi đầu của ứng dụng, cần hiệu chỉnh theo model,
giới hạn provider và thử nghiệm thực tế; không phải giới hạn chung của API.

Không dùng `auto` tự chuyển sang model văn bản. Danh sách `/models` chỉ cho
biết ID model, không đủ chứng minh gateway chuyển tiếp ảnh thành công.
Nút **Kiểm tra khả năng đọc ảnh** gửi một ảnh thử tổng hợp có nội dung ngẫu
nhiên và kiểm tra câu trả lời. Ghi lại model yêu cầu, model được phục vụ,
tuyến/provider và thời điểm kiểm tra. Nếu kết quả không đạt hoặc không rõ,
không cho chạy phân tích ảnh dưới danh nghĩa model đã hỗ trợ vision.
Đổi model/tuyến cần kiểm tra lại. Một bài kiểm tra ảnh thành công không chứng
minh model hỗ trợ video trực tiếp hoặc đạt chất lượng cho mọi tác vụ.

Adapter `chat_images` tạo `messages[].content` gồm các phần text và image
theo định dạng mà upstream hỗ trợ. Ảnh chuẩn hóa được mã hóa data URL nếu
gateway cho phép. Không gửi đường dẫn ổ đĩa hoặc URL localhost cho upstream.
Không tự công khai ảnh lên dịch vụ lưu trữ bên ngoài để tạo URL.

Adapter video trực tiếp chỉ bật khi đã xác minh cơ chế upload, MIME, thời
lượng, xử lý file, timestamp và vòng đời/xóa tệp của provider cụ thể.

## 4. Ảnh tĩnh

1. Lấy ảnh đã tải của bài hoặc nhận ảnh nhập độc lập, có thể gắn vào bài.
2. Kiểm tra định dạng, số pixel và khả năng giải mã bằng Pillow.
3. Giữ bản gốc; tạo bản gửi đã xoay đúng EXIF, loại metadata không cần thiết,
   đổi về RGB và thu nhỏ theo giới hạn. Lưu phép biến đổi và hash bản gửi.
4. Cho xem trước đúng ảnh và yêu cầu sẽ gửi cho mô hình.
5. Gửi ảnh cùng câu hỏi; OCR hiện có là nguồn tham khảo riêng, không bắt buộc.
6. Nhận kết quả có cấu trúc và tham chiếu tới ID ảnh đầu vào.

Giai đoạn đầu nhận JPEG/PNG/WebP tĩnh. Ảnh động cần luồng lấy mẫu riêng,
không mặc nhiên coi khung đầu là đại diện cho toàn bộ nội dung.

Tùy chọn che thông tin liên hệ trong văn bản hiện tại không che được chữ
trong pixel ảnh. Giao diện phải phân biệt rõ ảnh gốc và ảnh đã làm mờ;
nếu người dùng yêu cầu che ảnh mà chưa tạo được bản che thì không gửi ảnh đó.

## 5. Video bằng khung hình và lời thoại

Tách `extract_frames()` khỏi `scan_frames()` hiện tại để có thể dùng ảnh thật
mà không phải bật OCR. Khung hình là tài nguyên nguồn, OCR và quan sát thị
giác là hai loại kết quả dẫn xuất độc lập.

Chọn khung hình theo đổi cảnh kết hợp lấy mẫu theo thời gian; loại ảnh gần
trùng nhưng giữ danh sách thời điểm đã quan sát. Ví dụ cấu hình ban đầu:
cửa sổ 20 giây, tối đa 8 ảnh/cửa sổ, tối đa 60 ảnh/lượt. Với video dài,
người dùng chọn phạm vi hoặc dùng chế độ tổng quan thưa hơn; không lặng lẽ
cắt phần vượt giới hạn. Không gọi ảnh lấy mẫu theo thời gian là keyframe
codec nếu thực tế không dựa vào keyframe của bộ mã hóa.

Mỗi cửa sổ gửi:

- ID và phạm vi thời gian toàn cục của cửa sổ.
- Các ảnh theo thứ tự thời gian, mỗi ảnh có ID và timestamp do backend cấp.
- Lời phiên âm/OCR giao với cửa sổ và ngữ cảnh lân cận cần thiết.
- Yêu cầu phân tích và danh mục nguồn hợp lệ.

Model trả quan sát cho từng cửa sổ. Bước tổng hợp kết hợp các quan sát,
loại trùng và giữ các tham chiếu tới khung hình/đoạn lời thoại. Không biến
một nhận xét được lặp lại qua nhiều lần tổng hợp thành nhiều bằng chứng
độc lập. Nếu thiếu dữ liệu cho câu hỏi, kết quả phải nêu rõ phần chưa xem.

Một ảnh đơn lẻ không đủ chứng minh diễn biến chuyển động. Câu hỏi về hành
động nhanh cần lấy mẫu dày hơn ở đoạn được chọn hoặc adapter video trực
tiếp. Thời điểm quan sát một khung hình không chứng minh cảnh đó kéo dài
đến khung hình tiếp theo. Nếu dùng clip cắt riêng, backend lưu offset để
quy đổi timestamp clip về timeline tệp gốc.

## 6. Hợp đồng kết quả và bằng chứng

Ví dụ một kết quả ở cấp cửa sổ:

```json
{
  "summary": "Một người đang trình bày biểu đồ trên màn hình.",
  "observations": [
    {
      "id": "observation_1",
      "description": "Có biểu đồ cột với nhãn 200 người tham gia.",
      "image_refs": ["frame_301"]
    }
  ],
  "claims": [
    {
      "statement": "Nghiên cứu có 200 người tham gia.",
      "visual_refs": ["frame_301"],
      "text_refs": ["transcript:125"]
    }
  ],
  "limitations": ["Chỉ phân tích các khung hình được cung cấp."]
}
```

Danh mục nguồn ánh xạ `frame_301` tới media/run/timestamp/hash. Backend không
cho model tự tạo timestamp nguồn hay tham chiếu tệp. Chặn ID không tồn tại,
ID thuộc media khác hoặc không nằm trong lô đã gửi. Khung hình tại 42 giây
được gắn thời gian 42 giây từ catalog, không lấy thời gian do model đoán.

Mở rộng hợp đồng tuyên bố để có `text_evidence` và `visual_evidence` riêng.
Chỉ nhánh văn bản dùng kiểm tra trích dẫn nguyên văn hiện có. Mô tả thị giác
được ghi nhãn **Quan sát AI**, không được đưa vào `quote` như một trích dẫn
gốc. Vẫn áp dụng việc giữ ngữ cảnh trích dẫn/phủ định và không suy luận danh
tính, động cơ hay quan điểm chính trị của người trong ảnh/video.

Kết luận hỗ trợ/bác bỏ vẫn đi qua quy trình xác minh thủ công hiện tại.
Hỏi đáp dùng đúng phiên bản nguồn và lịch sử hội thoại có giới hạn; mọi
câu trả lời nêu sự kiện cụ thể phải có tham chiếu hoặc nêu thiếu dữ liệu.

## 7. Lưu trữ vision đề xuất cho phiên bản sau v13

| Thành phần | Vai trò |
| --- | --- |
| `media_frames` | Frame nguồn: media, run trích xuất, timestamp, file/hash, phép biến đổi |
| `vision_runs` | Cấu hình, tác vụ, model/tuyến thực tế, prompt version, trạng thái, token, lỗi |
| `vision_inputs` | Snapshot từng ảnh/khung hình/đoạn văn đã gửi và hash, không nhúng base64 vào DB |
| `vision_observations` | Quan sát có cấu trúc và tham chiếu nguồn theo run |
| `vision_messages` | Hội thoại theo phiên làm việc, nếu bật chức năng hỏi đáp |

Giữ bảng `media` hiện có cho ảnh/video gốc. Chuẩn hóa metadata khung hình
đang nằm trong `media_processing_runs.result_metadata.frames` sang bảng
riêng bằng migration có backup. Mỗi lần phân tích tạo một phiên bản bất
biến; thất bại không thay thế lần hoàn tất trước. Các ảnh/khung hình đã
được dùng làm bằng chứng không bị công việc dọn cache xóa mất.

Cache theo hash bản gửi, thứ tự/timestamp khung hình, phiên bản phiên âm,
prompt, tác vụ, câu hỏi, model, adapter và cấu hình ảnh. Snapshot lưu đầy
đủ những phần đã gửi/bị bỏ qua và tuyến thực tế khi provider cung cấp.
Nếu kết quả thị giác được chọn làm đầu vào kiểm chứng, thay phiên bản đã
chọn phải tăng phiên bản đầu vào AI; chạy thử quan sát chưa được chọn
không tự thay kết quả kiểm chứng hiện hành.

## 8. Giao diện

- Ảnh: **Phân tích hình ảnh**, chọn model/tác vụ, nhập câu hỏi, xem trước
  ảnh gửi, chạy và xem kết quả cạnh ảnh nguồn.
- Video: chọn khoảng thời gian, mức lấy mẫu, sử dụng lời thoại/OCR, xem
  trước timeline ảnh và số yêu cầu dự kiến, sau đó phân tích.
- Kết quả: tóm tắt, quan sát theo thời gian, tuyên bố cần kiểm chứng,
  nguồn đã sử dụng và giới hạn phạm vi. Bấm nguồn để mở ảnh hoặc tua video.
- Hiển thị rõ lỗi gateway/model không hỗ trợ ảnh; không thay thế âm thầm
  bằng phân tích văn bản hoặc mô tả từ thumbnail.

Giới hạn số ảnh, dung lượng request, số yêu cầu đồng thời, token đầu ra và
ngân sách lượt chạy được kiểm tra trước khi gửi. Chỉ hiển thị tiền ước tính
khi đã có bảng giá đúng model/provider; nếu chưa có thì hiển thị số ảnh,
số lượt và mức token ước tính kèm sai số. Không tự gửi lại nhiều lần khi
hết thời gian chờ hoặc chưa xác định được yêu cầu trước đã xử lý hay chưa.

## 9. Vị trí mã nguồn khi triển khai

```text
fb_scraper/analysis/vision/
    config.py         # Model vision, khả năng và giới hạn
    inputs.py         # Chuẩn bị ảnh, catalog và snapshot
    contracts.py      # JSON và tham chiếu ảnh/văn bản
    service.py        # Cache, lịch sử, quy trình phân tích
    video.py          # Cửa sổ thời gian và tổng hợp
    adapters/
        chat_images.py
        native_video.py  # Chỉ bổ sung khi có provider đã xác minh
```

Tái sử dụng transport/key protection của kết nối hiện tại, nhưng giữ
payload vision và hợp đồng bằng chứng riêng với bộ phân tích văn bản.
Mở rộng hàng đợi nền hiện có cho tác vụ gửi model, lưu tiến độ từng lô
để tiếp tục phần chưa hoàn tất thay vì gửi lại cả video.

## 10. Thứ tự triển khai và kiểm thử

1. Ảnh tĩnh + model capability probe + kết quả tham chiếu đúng ảnh.
2. Trích khung hình độc lập OCR + video theo cửa sổ + lời thoại đồng bộ.
3. Tích hợp quan sát thị giác vào tuyên bố/kiểm chứng và hỏi đáp có nguồn.
4. Adapter video trực tiếp khi đã xác minh khả năng upstream thực tế.

Kiểm thử tự động dùng phản hồi mô hình giả lập: đúng payload ảnh, không
gửi ảnh khi chỉ chọn văn bản, chặn tham chiếu sai, đúng offset thời gian,
cache thay đổi theo ảnh/câu hỏi, giới hạn request và lịch sử bất biến.
Kiểm thử tích hợp gateway thật chỉ chạy khi người dùng chủ động chọn;
dùng ảnh/video tổng hợp có nội dung và timestamp biết trước. Đánh giá
chất lượng trên tập mẫu có đáp án do người dùng kiểm tra, không lấy một
phản hồi thành công làm bằng chứng về độ chính xác tổng thể.

## Tài liệu API tham khảo

- OpenAI image inputs / Chat Completions:
  https://developers.openai.com/api/docs/guides/images-vision?api-mode=chat
- Gemini video inputs và xử lý mốc thời gian:
  https://docs.cloud.google.com/gemini/platform/models/capabilities/video-understanding

Tài liệu provider mô tả khả năng upstream; khả năng chuyển tiếp của
FreeLLMAPI tại máy người dùng cần được kiểm tra riêng.
