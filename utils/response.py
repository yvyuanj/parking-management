"""统一 Ajax 返回格式：{"status": bool, "data": ..., "error": ...}。

业务错误一律 HTTP 200 + status=false，避免前端拿到 500 页面。
"""
from django.http import JsonResponse


def ok(data=None, **extra):
    payload = {"status": True, "data": data, "error": ""}
    payload.update(extra)
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


def fail(error="操作失败", errors=None, code=None):
    payload = {"status": False, "data": None, "error": error, "errors": errors or {}}
    if code:
        payload["code"] = code
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


def form_errors(form):
    """把 ModelForm.errors 转成 {"字段": ["消息"]}。"""
    return {field: [str(msg) for msg in msgs] for field, msgs in form.errors.items()}