"""登录、验证码、注销。"""
import logging

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache

from utils import captcha as captcha_util
from utils.response import fail, ok

logger = logging.getLogger(__name__)


def _client_ip(request) -> str:
    """取真实客户端 IP（兼容反向代理）。"""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "") or "unknown"


def _fail_key(request, username: str) -> str:
    return f"login-fail:{_client_ip(request)}:{username.lower()}"


def _is_locked(key: str) -> bool:
    return cache.get(key, 0) >= int(getattr(settings, "LOGIN_FAIL_LIMIT", 5))


def _mark_fail(key: str):
    """累计失败次数；达到阈值后延长保留时间，形成锁定期。"""
    window = int(getattr(settings, "LOGIN_FAIL_WINDOW", 600))
    count = cache.get(key, 0) + 1
    if count >= int(getattr(settings, "LOGIN_FAIL_LIMIT", 5)):
        cache.set(key, count, int(getattr(settings, "LOGIN_LOCK_SECONDS", 600)))
    else:
        cache.set(key, count, window)
    return count


def _safe_next(request, next_url: str) -> str:
    """只允许跳回本站，拦截 //evil.com、http://... 这类外站地址。"""
    if url_has_allowed_host_and_scheme(
        next_url or "",
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return reverse("parking:dashboard")


def login_view(request):
    if request.user.is_authenticated:
        return redirect(reverse("parking:dashboard"))

    if request.method == "GET":
        next_url = request.GET.get("next", "/")
        return render(request, "login.html", {"next": next_url})

    username = (request.POST.get("username") or "").strip()
    password = request.POST.get("password") or ""
    code = request.POST.get("captcha") or ""
    next_url = request.POST.get("next") or "/"

    if not username or not password:
        return fail("请输入用户名和密码")

    lock_key = _fail_key(request, username)
    if _is_locked(lock_key):
        return fail("失败次数过多，账号已临时锁定，请稍后再试")

    if not captcha_util.verify(request, code):
        _mark_fail(lock_key)
        return fail("验证码错误或已过期")

    user = authenticate(request, username=username, password=password)
    if user is None:
        _mark_fail(lock_key)
        return fail("用户名或密码错误")
    if not user.is_active:
        return fail("账号已被停用，请联系管理员")

    cache.delete(lock_key)
    login(request, user)
    return ok({"redirect": _safe_next(request, next_url),
               "username": user.get_short_name() or user.username})


@never_cache
def captcha_view(request):
    code = captcha_util.generate_code()
    captcha_util.save_to_session(request, code)
    response = HttpResponse(captcha_util.render(code), content_type="image/png")
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response["Pragma"] = "no-cache"
    return response


def logout_view(request):
    logout(request)
    return redirect(reverse("accounts:login"))


# ---------------------------------------------------------------- 用户与权限管理
from django.contrib.auth.models import User                     # noqa: E402
from django.db import transaction                               # noqa: E402
from django.db.models import Q                                  # noqa: E402
from django.views.decorators.http import require_POST           # noqa: E402

from accounts.permissions import MODULES, defaults_for, sanitize  # noqa: E402
from accounts.models import Profile                               # noqa: E402


def _profile_of(user):
    profile, _ = Profile.objects.get_or_create(user=user)
    return profile


def _serialize_user(user):
    profile = _profile_of(user)
    return {
        "id": user.id,
        "username": user.username,
        "name": user.first_name or user.username,
        "role": profile.role,
        "role_display": "管理员" if profile.role == "admin" else "收费员",
        "phone": profile.phone,
        "permissions": sanitize(profile.permissions) if profile.permissions
        else defaults_for(profile.role),
        "is_active": user.is_active,
        "is_superuser": user.is_superuser,
        "last_login": user.last_login.strftime("%Y-%m-%d %H:%M") if user.last_login else "",
        "date_joined": user.date_joined.strftime("%Y-%m-%d"),
    }


def user_page(request):
    from django.shortcuts import render

    return render(request, "user/list.html", {
        "active": "user",
        "modules": MODULES,
    })


def user_list(request):
    keyword = (request.GET.get("q") or "").strip()
    role = (request.GET.get("role") or "").strip()
    qs = User.objects.select_related("profile").order_by("-is_superuser", "id")
    if keyword:
        qs = qs.filter(Q(username__icontains=keyword) | Q(first_name__icontains=keyword))
    if role in ("admin", "operator"):
        qs = qs.filter(profile__role=role)
    return ok({"results": [_serialize_user(user) for user in qs[:200]],
               "total": qs.count(), "modules": MODULES})


@require_POST
def user_save(request):
    from utils.response import form_errors

    pk = (request.POST.get("id") or "").strip()
    username = (request.POST.get("username") or "").strip()
    name = (request.POST.get("name") or "").strip()
    phone = (request.POST.get("phone") or "").strip()
    role = request.POST.get("role") or "operator"
    password = request.POST.get("password") or ""
    is_active = request.POST.get("is_active", "1") in ("1", "true", "on")
    permission_list = sanitize(request.POST.getlist("permissions"))

    if role not in ("admin", "operator"):
        return fail("角色不正确")
    if not username:
        return fail("请填写登录账号", errors={"username": ["请填写登录账号"]})

    instance = User.objects.filter(pk=pk).first() if pk else None
    if instance is None:
        if User.objects.filter(username=username).exists():
            return fail("登录账号已存在", errors={"username": ["登录账号已存在"]})
        if len(password) < 6:
            return fail("初始密码至少 6 位", errors={"password": ["初始密码至少 6 位"]})
    elif instance.pk == request.user.pk and (role != "admin" or not is_active):
        return fail("不能修改自己的角色或停用自己的账号")

    with transaction.atomic():
        if instance is None:
            instance = User.objects.create_user(username=username, password=password)
        instance.first_name = name[:30]
        instance.is_active = is_active
        if password and len(password) < 6:
            return fail("密码至少 6 位", errors={"password": ["密码至少 6 位"]})
        if password and pk:
            instance.set_password(password)
        instance.save()

        profile = _profile_of(instance)
        profile.role = role
        profile.phone = phone[:11]
        profile.permissions = permission_list if role != "admin" else sanitize(
            [code for code, _ in MODULES])
        profile.save()

    log_action(request, "新增用户" if not pk else "编辑用户", username,
               f"角色 {role}，权限 {','.join(profile.permissions) or '默认'}")
    return ok({"id": instance.id, "message": "保存成功"})


@require_POST
def user_reset_password(request, pk: int):
    user = User.objects.filter(pk=pk).first()
    if user is None:
        return fail("用户不存在")
    password = (request.POST.get("password") or "").strip()
    if len(password) < 6:
        return fail("新密码至少 6 位")
    user.set_password(password)
    user.save(update_fields=["password"])
    log_action(request, "重置密码", user.username, "管理员重置了登录密码")
    return ok({"message": f"已重置 {user.username} 的密码"})


@require_POST
def user_toggle(request, pk: int):
    user = User.objects.filter(pk=pk).first()
    if user is None:
        return fail("用户不存在")
    if user.pk == request.user.pk:
        return fail("不能停用自己的账号")
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    log_action(request, "停用用户" if not user.is_active else "启用用户", user.username, "")
    return ok({"is_active": user.is_active,
               "message": "已停用" if not user.is_active else "已启用"})


# ---------------------------------------------------------------- 站内消息
from parking.models import SystemMessage, log_action                  # noqa: E402


def message_page(request):
    from django.shortcuts import render

    return render(request, "message/center.html", {"active": "message"})


def _serialize_message(item):
    return {
        "id": item.id,
        "content": item.content,
        "from_admin": item.from_admin,
        "category": item.category,
        "is_read": item.is_read,
        "sender": item.sender.username if item.sender else ("系统" if item.category == "system" else ""),
        "created_at": item.created_at.strftime("%Y-%m-%d %H:%M"),
    }


def message_threads(request):
    """管理员视角：每个用户一条会话摘要。"""
    from django.db.models import Count, Max, Q

    if not (request.user.is_superuser or getattr(getattr(request.user, "profile", None), "role", "")
            == "admin"):
        return fail("仅管理员可查看所有会话", code="FORBIDDEN")

    rows = (SystemMessage.objects.values("user", "user__username", "user__first_name")
            .annotate(last_at=Max("created_at"), total=Count("id")))
    unread_rows = (SystemMessage.objects.filter(from_admin=False, is_read=False)
                   .values("user").annotate(n=Count("id")))
    unread = {row["user"]: row["n"] for row in unread_rows}
    results = [{
        "user_id": row["user"],
        "username": row["user__username"],
        "name": row["user__first_name"] or row["user__username"],
        "last_at": row["last_at"].strftime("%Y-%m-%d %H:%M") if row["last_at"] else "",
        "total": row["total"],
        "unread": unread.get(row["user"], 0),
    } for row in rows]
    results.sort(key=lambda item: item["last_at"], reverse=True)
    return ok({"results": results})


def message_list(request):
    user_id = (request.GET.get("user_id") or "").strip()
    is_admin_user = _is_admin(request.user)
    if user_id and is_admin_user:
        target = User.objects.filter(pk=user_id).first()
        if target is None:
            return fail("用户不存在")
    else:
        target = request.user

    qs = SystemMessage.objects.filter(user=target).select_related("sender").order_by("id")
    # 打开会话即标记对方发来的消息为已读（先更新再取，避免返回旧状态）
    if is_admin_user:
        SystemMessage.objects.filter(user=target, from_admin=False, is_read=False) \
            .update(is_read=True)
    else:
        SystemMessage.objects.filter(user=target, from_admin=True, is_read=False) \
            .update(is_read=True)
    rows = list(qs[:200])
    return ok({
        "user_id": target.id,
        "username": target.username,
        "results": [_serialize_message(item) for item in rows],
        "is_admin": is_admin_user,
    })


@require_POST
def message_send(request):
    content = (request.POST.get("content") or "").strip()
    if not content:
        return fail("消息内容不能为空")
    if len(content) > 500:
        return fail("消息内容不要超过 500 字")

    is_admin_user = _is_admin(request.user)
    user_id = (request.POST.get("user_id") or "").strip()
    if is_admin_user and user_id:
        target = User.objects.filter(pk=user_id).first()
        if target is None:
            return fail("用户不存在")
    else:
        target = request.user

    item = SystemMessage.objects.create(
        user=target,
        sender=request.user,
        from_admin=is_admin_user and target.pk != request.user.pk,
        category="chat",
        content=content,
    )
    return ok({"id": item.id, "message": "已发送"})


@require_POST
def message_push(request):
    """管理员向指定用户或全部用户推送系统提醒（用于卡到期等）。"""
    if not _is_admin(request.user):
        return fail("仅管理员可推送", code="FORBIDDEN")
    content = (request.POST.get("content") or "").strip()
    user_id = (request.POST.get("user_id") or "").strip()
    if not content:
        return fail("提醒内容不能为空")
    targets = User.objects.filter(is_active=True)
    if user_id:
        targets = targets.filter(pk=user_id)
    items = [SystemMessage(user=user, sender=request.user, from_admin=True,
                           category="system", content=content[:500])
             for user in targets]
    SystemMessage.objects.bulk_create(items)
    log_action(request, "推送系统提醒", user_id or "全部用户", content[:120])
    return ok({"count": len(items), "message": f"已推送给 {len(items)} 个用户"})


def _is_admin(user) -> bool:
    from parking.decorators import is_admin

    return is_admin(user)