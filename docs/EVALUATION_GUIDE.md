# Tập chờ gán nhãn và đánh giá

Không gọi các mẫu chưa duyệt là tập vàng. Đích ban đầu là 200–500 mẫu thật
đã được hai người kiểm tra và phân xử. Kiểm thử Python/UI chỉ chứng minh
hành vi mã trong các tình huống kiểm thử, không đo chất lượng nghiệp vụ.

## Task và đơn vị

`triage` đo ba trạng thái của quy trình hiện tại trên một bài/snapshot:

- `needs_verification`: có ít nhất một tuyên bố thực tế cụ thể cần đối chiếu.
- `no_claims`: không có tuyên bố thực tế cần kiểm chứng trong phần đầu vào.
- `insufficient_data`: thiếu nội dung/ngữ cảnh để xác định.

Đây không phải phân loại thông tin đúng/sai, xuyên tạc hay tác giả nguy hiểm.
Không gán `needs_verification` chỉ vì không đồng ý với quan điểm bài viết.

`verification` đo kết luận từng tuyên bố: supported/refuted/unresolved.
Mỗi mẫu phải chứa đúng một `claim_statement` trong input_snapshot; không
gán chung một nhãn cho bài có nhiều tuyên bố mâu thuẫn. Cần nguồn đối chiếu
khi chọn supported/refuted. Công cụ hiện chỉ kiểm tra cấu trúc nguồn có mặt,
không thay người duyệt kiểm tra nội dung của nguồn.

## Lấy mẫu

Chạy `main.py foundation sample --count 200 --output data/evaluation/pending.jsonl`.
File không được ghi đè nếu đã tồn tại để tránh làm mất nhãn con người.
Mẫu lấy từ dữ liệu thật, seed 42, loại trùng văn bản chuẩn hóa chính xác.
Manifest nêu số thực có và số thiếu. Chưa loại được mọi bản sao gần giống
hay mọi media tái dùng; người lập tập cần kiểm tra fingerprint/group trước
khi chốt. Không có dữ liệu đủ thì thu thập/nhập thêm nguồn phù hợp.

Mỗi dòng có sample_id, post_id, input_snapshot, input_sha256, group_id,
task, label=null, reviewers=[], adjudicated=false, sources và note.
Không sửa snapshot/hash để làm khớp một dự đoán khác. Khi xây mẫu verification,
chốt claim_statement vào snapshot và tính lại SHA-256 JSON canonical
(sort_keys=True, ensure_ascii=False, separators=(',', ':')) trước khi đưa
mẫu cho người duyệt hoặc chạy model. Đây là một đơn vị đầu vào mới.

Hai người gán nhãn độc lập trước khi xem dự đoán mô hình. Khi khác nhau,
đọc lại nguồn và phân xử; sau đó ghi label, reviewers (hai tên khác nhau),
adjudicated=true và ghi chú/nguồn cần thiết. Chỉ chốt những phần có thể
đối chiếu; tên reviewer là khai báo trong ứng dụng cục bộ, chưa xác thực.

Không dùng cùng nhóm nội dung tái dùng để vừa tinh chỉnh prompt vừa báo
điểm kiểm thử độc lập. Giữ tập kiểm thử cố định chưa dùng hiệu chỉnh, lưu
phiên bản hướng dẫn nhãn, thời gian chốt và phân bố nhãn/chủ đề/nguồn/loại
media. Bộ lấy mẫu hiện là khởi đầu, chưa thay thế thiết kế lấy mẫu phân tầng.

## Định dạng dự đoán và chấm điểm

Một dòng prediction chứa sample_id, input_sha256, label, provider, model,
prompt_version. Hash phải trùng snapshot đã được người duyệt xem. Chạy
model trên snapshot đó, không lấy kết quả hiện hành của bài nếu nguồn đã đổi.
Chưa có lệnh tự gọi model để sinh toàn bộ predictions: bước này có thể
tiêu quota và cần quy trình chạy benchmark được cấu hình riêng.

`main.py foundation score --gold reviewed.jsonl --predictions predictions.jsonl`
chỉ dùng mẫu adjudicated, yêu cầu đủ dự đoán cho chúng, từ chối ID trùng,
nhãn sai, hash khác và trộn nhiều model/prompt trong cùng lần đo. Kết quả
gồm confusion matrix, precision/recall/F1 từng nhãn, macro-F1, accuracy,
support, số còn chờ và cờ đã đạt mục tiêu 200–500 hay chưa.

Không xuất điểm khi chưa có mẫu được con người duyệt. Nếu mới có ít mẫu,
điểm chỉ phục vụ kiểm tra pipeline, chưa đủ kết luận hiệu quả thực tế.
Hiện chưa có confidence calibration, khoảng tin cậy, agreement giữa người
gán nhãn hay benchmark đo chất lượng định vị bbox/timestamp; cần bổ sung
theo từng task sau khi có dữ liệu chú giải thật.
