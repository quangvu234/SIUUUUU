"""Phát hiện dấu hiệu lừa đảo tuyển dụng/đầu tư bằng bộ luật từ khóa và AI Groq.

Luồng xử lý: posts/media/comments (SQLite) → text/features (tiền xử lý) → rules (so khớp)
→ scoring (điểm rủi ro 0–100) → analytics (thống kê); Groq hỗ trợ phân tích theo yêu cầu.
Điểm rủi ro chỉ là MỨC ƯU TIÊN KIỂM TRA, không phải xác suất một bài viết là lừa đảo.
"""
