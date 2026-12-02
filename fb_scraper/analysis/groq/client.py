"""HTTPS Groq cố định; không redirect, không log key và không tự thử lại tốn token."""
import json
import math
import socket
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .contracts import ResponseValidationError, SYSTEM_PROMPT, response_format, validate

BASE = "https://api.groq.com/openai/v1/"


class GroqError(ValueError):
    def __init__(self, message, code="groq_error", retry_after=None):
        self.code = code
        self.retry_after = retry_after
        super().__init__(message)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def request(path, settings, payload=None):
    key = settings["api_key"]
    if not key:
        raise GroqError("Chưa có API key Groq. Hãy lưu key trong phần Kết nối.")
    if not isinstance(key, str) or not 10 <= len(key) <= 512 or any(ord(char) < 33 or ord(char) > 126 for char in key):
        raise GroqError("Định dạng API key không hợp lệ. Hãy nhập lại trong phần Kết nối.")
    body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
    req = Request(BASE + path, data=body, headers={"Authorization": "Bearer " + key,
                  "Content-Type": "application/json", "User-Agent": "FB-Collector/1.0"})
    try:
        with build_opener(NoRedirect()).open(req, timeout=settings["timeout"]) as response:
            raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise GroqError("Phản hồi Groq quá lớn.")
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise GroqError("Groq trả dữ liệu không hợp lệ.")
            return value
    except HTTPError as error:
        messages = {401: "API key không hợp lệ hoặc đã hết hiệu lực.",
                    403: "Key không có quyền truy cập model hoặc dự án này.",
                    429: "Đã chạm giới hạn Groq. Hãy chờ rồi chủ động thử lại.",
                    400: "Groq từ chối cấu hình/phản hồi JSON. Kiểm tra model và giới hạn đầu vào."}
        retry_after = None
        if error.code == 429:
            try:
                seconds = float(error.headers.get("retry-after", ""))
                if math.isfinite(seconds) and seconds >= 0:
                    retry_after = max(1, seconds)
            except (ValueError, TypeError, AttributeError):
                pass
        code = {401: "authentication", 403: "authentication", 429: "rate_limit"}.get(error.code, "http_error")
        raise GroqError(messages.get(error.code, f"Groq trả lỗi HTTP {error.code}. Hãy thử lại sau."),
                        code, retry_after) from None
    except (TimeoutError, socket.timeout):
        raise GroqError("Groq phản hồi quá thời gian chờ; chưa có kết quả. Không tự gửi lại yêu cầu.", "timeout") from None
    except (URLError, OSError):
        raise GroqError("Không kết nối được Groq. Kiểm tra Internet và cấu hình mạng.", "connection") from None
    except (UnicodeError, json.JSONDecodeError):
        raise GroqError("Groq trả dữ liệu không đọc được.") from None


def test_connection(settings):
    result = request("models", settings)
    data = result.get("data")
    if not isinstance(data, list):
        raise GroqError("Groq trả danh sách model không hợp lệ.")
    models = [item.get("id") for item in data if isinstance(item, dict)]
    available = settings["model"] in models
    return {"connected": True, "model_available": available,
            "message": "Kết nối thành công. Model đã chọn có sẵn." if available
            else "Key kết nối được, nhưng model đã chọn chưa có trong danh sách khả dụng."}


def analyze(settings, segments):
    payload = {"model": settings["model"], "temperature": 0, "max_completion_tokens": 4096,
               "response_format": response_format(), "messages": [
                   {"role": "system", "content": SYSTEM_PROMPT},
                   {"role": "user", "content": json.dumps({"segments": segments}, ensure_ascii=False)}]}
    response = request("chat/completions", settings, payload)
    try:
        choice = response["choices"][0]
        if choice.get("finish_reason") == "length":
            raise GroqError("Groq dừng vì hết giới hạn token, kết quả JSON chưa hoàn chỉnh. "
                            "Hãy giảm độ dài đầu vào trước khi chủ động phân tích lại.", "response_truncated")
        if choice.get("finish_reason") != "stop" or choice["message"].get("refusal"):
            raise GroqError("AI chưa trả kết quả hoàn chỉnh hoặc từ chối phân tích. Chưa lưu kết quả.", "response_incomplete")
        result = validate(choice["message"]["content"], segments)
        usage = response.get("usage") or {}
        if not isinstance(usage, dict):
            raise ValueError()
        usage = {key: value for key, value in usage.items()
                 if key in ("prompt_tokens", "completion_tokens", "total_tokens") and type(value) is int}
        model = response.get("model", settings["model"])
        if not isinstance(model, str) or len(model) > 150:
            raise ValueError()
        return {"result": result, "model": model, "usage": usage}
    except ResponseValidationError as error:
        raise GroqError(str(error), error.code) from None
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as error:
        if isinstance(error, GroqError):
            raise
        raise GroqError("Groq trả gói phản hồi không đúng định dạng Chat Completions. Chưa lưu kết quả.",
                        "response_envelope") from None
