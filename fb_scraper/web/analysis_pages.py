"""Trang phân tích và quản lý dữ liệu, đặt đúng module và giữ liên kết cũ."""
from html import escape
from urllib.parse import parse_qs, urlencode

from fb_scraper.web.assets import TEMPLATES

PAGES = {
    "media": ("Media", "Xem ảnh, video và âm thanh; phân tích ảnh/video bằng model bạn chọn.", ()),
    "similar": ("Nội dung tương đồng", "Đối chiếu văn bản có đoạn trùng hoặc gần giống nhau.", ()),
    "ai": ("Phân tích AI", "Phân tích tiêu đề, sắc thái và bằng chứng; kết quả do bạn duyệt.", ()),
    "keywords": ("Từ khóa tìm kiếm", "Quản lý từ khóa dùng để tìm và thu thập bài viết.", ()),
    "sources": ("Nguồn theo dõi", "Quản lý Trang, nhóm và hồ sơ cần thu thập.", ()),
    "import": ("Nhập dữ liệu", "Nhập CSV, JSON, JSONL hoặc SQLite vào danh sách Bài viết.", ()),
}
URLS = {"ai": "/analysis/ai", "similar": "/analysis/similar",
        "keywords": "/collect/keywords", "sources": "/collect/sources", "import": "/posts/import", "media": "/posts/media"}
REDIRECTS = {
    "/reports": "/dashboard",
    "/verify": "/review",
    "/analysis/knowledge": "/analysis/ai",
    "/analysis/actors": "/posts", "/analysis/entities": "/posts",
    "/analysis": "/analysis/ai", "/analysis/groq": "/analysis/ai",
    "/analysis/overview": "/dashboard", "/analysis/results": "/posts",
    "/analysis/review": "/posts", "/analysis/runs": "/history",
    "/analysis/tools": "/analysis/ai", "/analysis/keywords": "/collect/keywords",
    "/analysis/sources": "/collect/sources", "/analysis/import": "/posts/import",
}


def redirect(path, query=""):
    old = path.rstrip("/")
    params = parse_qs(query, keep_blank_values=True)
    if old in {'/review','/review/detail'}:
        status=params.pop('status',[None])[0]
        if status in {'open','reviewed','needs_evidence'}:
            params.setdefault('review',['reviewed' if status=='reviewed' else 'unreviewed'])
            params.setdefault('level',['ALERT'])
            if status=='needs_evidence':params['verdict']=['needs_evidence']
        target='/posts/detail' if old.endswith('/detail') or 'selected' in params else '/posts'
        return target+('?' + urlencode(params,doseq=True) if params else '')
    if old=='/posts' and any(key in params for key in ('post','post_id','selected')):
        return '/posts/detail?'+urlencode(params,doseq=True)
    if old=='/posts' and params.get('level',[''])[0] in {'UNASSESSED','stale'}:
        value=params.pop('level')[0]
        params['analysis']=['unanalysed' if value=='UNASSESSED' else 'analysed']
        if value=='stale':params['stale']=['true']
        return '/posts?'+urlencode(params,doseq=True)
    target = REDIRECTS.get(old)
    if not target:
        return None
    if old in {"/analysis/results", "/analysis/review"} and "post" in params:
        params.setdefault("post_id", params.pop("post"))
    return target + ("?" + urlencode(params, doseq=True) if params else "")


def render_page(path):
    key = next((key for key, url in URLS.items() if url == path.rstrip("/")), None)
    if key is None:
        return None
    title, description, _steps = PAGES[key]
    if key in {"keywords", "sources"}:
        module, name, home = "collect", "Thu thập", "/"
    elif key in {"import", "media"}:
        module, name, home = "posts", "Bài viết", "/posts"
    else:
        module, name, home = "analysis", "Phân tích", "/analysis/ai"
    navigation = ""
    if module == "collect":
        navigation = '<nav class="workspace-tabs" aria-label="Chức năng thu thập">'
        for url, label in (("/", "Thu thập mới"), ("/collect/keywords", "Từ khóa tìm kiếm"),
                           ("/collect/sources", "Nguồn theo dõi")):
            current = ' aria-current="page"' if url == path.rstrip("/") else ""
            navigation += f'<a href="{url}"{current}>{label}</a>'
        navigation += '</nav>'
    actions = '<a class="secondary-button" href="/posts">Xem bài viết và kết quả AI</a>' if key == "ai" else ""
    breadcrumb = f'<a href="{home}">{name}</a><span>/</span><span>{escape(title)}</span>'
    values = {"page_key": key, "module_key": module, "module_title": name,
              "title": escape(title), "description": escape(description), "actions": actions,
              "breadcrumb": breadcrumb, "navigation": navigation,
              "content": (TEMPLATES / "analysis" / (key + ".html")).read_text(encoding="utf-8")}
    template = (TEMPLATES / "workspace.html").read_text(encoding="utf-8")
    for name, value in values.items():
        template = template.replace("{{" + name + "}}", value)
    return template.encode("utf-8")
