"""Các trang độc lập thuộc module Phân tích, dùng chung khung điều hướng."""
from html import escape
from pathlib import Path

STATIC = Path(__file__).parent / "static"
PAGES = {
    "overview": ("Tổng quan phân tích", "Xem bài gắn cờ và chọn bài cần kiểm tra.", ()),
    "review": ("Duyệt bài viết", "Đọc bằng chứng và lưu kết quả kiểm tra của bạn.", (
        "Tìm bài theo nội dung, mức rủi ro hoặc trạng thái duyệt.",
        "Mở bài để đọc nội dung, bằng chứng và chữ trong ảnh.",
        "Chọn kết quả duyệt, thêm ghi chú nếu cần và lưu.")),
    "tools": ("Chức năng phân tích", "Chọn chức năng theo công việc bạn đang cần thực hiện.", ()),
    "check": ("Kiểm tra một nội dung", "Thử chấm điểm dấu hiệu theo bộ luật từ khóa.", (
        "Dán nội dung bài viết cần kiểm tra.",
        "Bấm Đánh giá để xem điểm và dấu hiệu được phát hiện.",
        "Đối chiếu đoạn bằng chứng được đánh dấu. Kết quả thử này không được lưu.")),
    "actors": ("Tác giả và nơi đăng", "Tìm tác giả, Trang hoặc nhóm xuất hiện trong nhiều bài gắn cờ.", (
        "Chọn số bài tối thiểu và tìm tên tác giả hoặc nơi đăng.",
        "So sánh số bài gắn cờ và kết quả đã duyệt trong hai bảng.",
        "Chọn một dòng để chuyển đến danh sách bài liên quan.")),
    "entities": ("Tra cứu thông tin liên hệ", "Tìm các bài có cùng số điện thoại, liên kết hoặc tài khoản đã trích xuất.", (
        "Chọn loại thông tin như số điện thoại hoặc tên miền.",
        "Nhập giá trị cần tìm. Để trống để xem các giá trị đã trích xuất.",
        "Chọn bài trong kết quả để xem ngữ cảnh xuất hiện.")),
    "keywords": ("Quản lý từ khóa", "Thêm, bật hoặc tắt các từ khóa dùng để tìm bài.", (
        "Thêm từ khóa vào nhóm tuyển dụng, đầu tư hoặc nhóm khác.",
        "Bật các từ khóa muốn sử dụng và kiểm tra thống kê thu thập.",
        "Thiết lập giới hạn bên cạnh rồi bắt đầu thu thập theo từ khóa đang bật.")),
    "expansion": ("Đề xuất từ khóa mới", "Tìm thêm cụm từ để mở rộng việc thu thập bài liên quan.", (
        "Dán nội dung mẫu hoặc để trống để dùng các bài đã gắn cờ.",
        "Bấm Đề xuất từ khóa để xem các cụm từ được tìm thấy.",
        "Chấp nhận cụm từ phù hợp để thêm vào bộ từ khóa, hoặc bỏ qua.")),
    "sources": ("Nguồn theo dõi", "Quản lý các URL Trang, nhóm và hồ sơ cần thu thập.", (
        "Thêm URL nguồn và chọn loại nguồn phù hợp.",
        "Bật theo dõi cho các nguồn cần dùng.",
        "Chọn giới hạn, OCR và bắt đầu thu thập các nguồn đang theo dõi.")),
    "import": ("Nhập dữ liệu", "Đưa dữ liệu từ tệp CSV, JSON, JSONL hoặc SQLite vào hệ thống.", (
        "Chọn hoặc kéo thả một tệp, tối đa 20 MB.",
        "Đặt tên dữ liệu nếu cần và bấm Nhập và phân tích.",
        "Kiểm tra số dòng được nhập, cảnh báo và lịch sử nhập bên dưới.")),
    "rules": ("Bộ quy tắc phát hiện", "Xem điều kiện phát hiện và điều chỉnh trọng số của từng quy tắc.", (
        "Tìm quy tắc bằng tên hoặc mã để đọc điều kiện phát hiện.",
        "Thay đổi trọng số hoặc bật, tắt quy tắc cần điều chỉnh.",
        "Hệ thống chấm lại dữ liệu sau thay đổi. Mở Duyệt bài để đối chiếu kết quả.")),
    "settings": ("Ngưỡng chấm điểm", "Điều chỉnh ngưỡng rủi ro và tham số của bộ luật từ khóa.", (
        "Chọn ngưỡng Trung bình, Cao và các tham số phân tích.",
        "Lưu để chấm lại các bài đã thu thập.",
        "Mở Duyệt bài để đối chiếu bằng chứng; dùng Groq khi cần phân tích ngữ cảnh thêm.")),
    "runs": ("Nhật ký thu thập", "Xem cấu hình, kết quả và lỗi của các lượt thu thập đã lưu.", (
        "Tìm lượt cần kiểm tra trong bảng.",
        "Bấm Chi tiết để xem cấu hình và các lỗi ghi nhận.",
        "Dùng thông tin lỗi để kiểm tra lại nguồn hoặc giới hạn thu thập.")),
}
PAGES["groq"] = ("Phân tích AI (Groq)", "Dùng API key của bạn để nhận đề xuất và bằng chứng trước khi duyệt bài.", (
    "Nhập API key, chọn model và lưu cấu hình. Kiểm tra kết nối chỉ đọc danh sách model.",
    "Chọn bài đã thu thập hoặc dán nội dung; xem trước văn bản sẽ gửi tới Groq.",
    "Bấm Phân tích bằng Groq, đối chiếu bằng chứng rồi mở bài để tự duyệt nhãn."))
GROUPS = (
    ("Kiểm tra và đối chiếu", "Làm việc với nội dung và các dấu hiệu đã phát hiện.",
     ("check", "groq", "actors", "entities")),
    ("Chuẩn bị dữ liệu", "Quản lý đầu vào để thu thập hoặc nhập thêm dữ liệu.",
     ("keywords", "expansion", "sources", "import")),
    ("Cấu hình và theo dõi", "Điều chỉnh thuật toán và kiểm tra các lượt chạy.",
     ("rules", "settings", "runs")),
)
ICONS = {"check": "shield", "groq": "shield", "actors": "layers", "entities": "search",
         "keywords": "filter", "expansion": "search", "sources": "external", "import": "upload",
         "rules": "shield", "settings": "filter", "runs": "clock"}


def page_url(key):
    return "/analysis" if key == "overview" else "/analysis/" + key


def directory():
    parts = ['<section class="module-start"><div><h2>Kiểm tra bài đã thu thập</h2>'
             '<p>Mở danh sách bài, xem bằng chứng và lưu kết quả duyệt.</p></div>'
             '<a class="primary-button" href="/analysis/review">Mở danh sách duyệt bài</a></section>']
    for title, description, keys in GROUPS:
        parts.append(f'<section class="module-group"><header><h2>{title}</h2><p>{description}</p></header>'
                     '<div class="module-cards">')
        for key in keys:
            name, purpose, _ = PAGES[key]
            parts.append(f'<a class="module-card" href="{page_url(key)}">'
                         f'<span class="module-icon" data-icon="{ICONS[key]}"></span>'
                         f'<h3>{name}</h3><p>{purpose}</p><span class="module-open">Mở chức năng</span></a>')
        parts.append('</div></section>')
    return "".join(parts)


def render_page(path):
    path = path.rstrip("/")
    key = "overview" if path == "/analysis" else path.removeprefix("/analysis/").rstrip("/")
    if key not in PAGES:
        return None
    title, description, steps = PAGES[key]
    guide = ""
    if steps:
        guide = '<details class="module-guide"><summary>Hướng dẫn sử dụng</summary><ol>'
        guide += "".join(f"<li>{escape(step)}</li>" for step in steps) + "</ol></details>"
    actions = ""
    if key in {"overview", "review", "rules", "settings"}:
        actions = ('<a id="job-pill" class="status-badge running" href="/" hidden><span>Đang thu thập</span></a>'
                   '<button id="run-analysis" class="secondary-button" type="button"><span data-icon="refresh"></span>'
                   'Phân tích lại</button><a class="secondary-button" href="/api/analysis/export" download>'
                   '<span data-icon="download"></span>Xuất CSV</a>')
    breadcrumb = '<a href="/analysis">Phân tích</a>'
    if key != "overview":
        breadcrumb += '<span>/</span><span>' + escape(title) + "</span>"
    content = directory() if key == "tools" else (STATIC / "analysis" / (key + ".html")).read_text(encoding="utf-8")
    values = {"page_key": key, "title": escape(title), "description": escape(description), "actions": actions,
              "breadcrumb": breadcrumb, "guide": guide, "content": content}
    template = (STATIC / "analysis.html").read_text(encoding="utf-8")
    for name, value in values.items():
        template = template.replace("{{" + name + "}}", value)
    return template.encode("utf-8")
