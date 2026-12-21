"""Danh mục tài nguyên công khai; đường dẫn URL độc lập với bố cục file trên đĩa."""
from pathlib import Path

WEB_ROOT = Path(__file__).parent
STATIC = WEB_ROOT / "static"
TEMPLATES = WEB_ROOT / "templates"

# Chỉ phục vụ các file được khai báo; không mở cả thư mục qua đường dẫn người dùng.
GROUPS = {
    "shared": "shell.js workspace.js alert-review.js material-ux.js material.css components.css workspaces.css favicon.svg",
    "collect": "app.js collection-options.js crawler-options.js recent-runs.js config-dialog.js",
    "dashboard": "dashboard.js dashboard.css",
    "review": "review.js review-detail.js review-links.js review.css",
    "settings": "settings.js",
    "posts": "posts.js post-detail.js comments.js media.js media-library.js media.css",
    "history": "history.js",
    "ai": "ai.js ai-batch.js ai-result.js comment-sentiment.js ai.css",
    "analysis": (
        "analysis.js "
        "analysis-config.js analysis-keywords.js "
        "analysis-similar.js analysis-ui.js"
    ),
}
MIMES = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}
ASSETS = {
    "/": (TEMPLATES / "index.html", "text/html"),
    "/posts": (TEMPLATES / "review.html", "text/html"),
    "/posts/detail": (TEMPLATES / "review-detail.html", "text/html"),
    "/history": (TEMPLATES / "history.html", "text/html"),
    "/dashboard": (TEMPLATES / "dashboard.html", "text/html"),
    "/settings": (TEMPLATES / "settings.html", "text/html"),
    "/ai-config": (TEMPLATES / "settings.html", "text/html"),
}
for group, names in GROUPS.items():
    for name in names.split():
        ASSETS["/" + name] = (STATIC / group / name, MIMES[Path(name).suffix])
