"""登录拦截中间件：业务页面未登录一律跳转登录页。"""
from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse


class LoginRequiredMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.whitelist = tuple(getattr(settings, "LOGIN_WHITELIST", []))

    def __call__(self, request):
        path = request.path_info
        if (
            not request.user.is_authenticated
            and not path.startswith(self.whitelist)
        ):
            login_url = reverse("accounts:login")
            if request.headers.get("x-requested-with") == "XMLHttpRequest":
                from utils.response import fail

                return fail("登录已失效，请重新登录", code=401)
            return redirect(f"{login_url}?next={path}")
        return self.get_response(request)