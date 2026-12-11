"""角色与权限守卫。"""
from functools import wraps

from django.shortcuts import redirect

from accounts.permissions import has_permission
from utils.response import fail


def is_admin(user) -> bool:
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    profile = getattr(user, "profile", None)
    return bool(profile and profile.role == "admin")


def _is_ajax(request) -> bool:
    return (request.headers.get("x-requested-with") == "XMLHttpRequest"
            or "application/json" in (request.content_type or ""))


def admin_required(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if is_admin(request.user):
            return view_func(request, *args, **kwargs)
        if _is_ajax(request):
            return fail("该操作仅管理员可用", code="FORBIDDEN")
        return redirect("/")
    return wrapper


def permission_required(code: str, message: str = "没有该功能的访问权限"):
    """按功能权限码放行：管理员天然通过，其他用户看 Profile.permissions。"""
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if is_admin(request.user) or has_permission(request.user, code):
                return view_func(request, *args, **kwargs)
            if _is_ajax(request):
                return fail(message, code="FORBIDDEN")
            return redirect("/")
        return wrapper
    return decorator