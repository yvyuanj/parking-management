"""模板全局上下文：站点信息、当前用户角色与功能权限。"""
from parking.models import ParkingLot, SystemMessage


def site_context(request):
    lot = ParkingLot.objects.first()
    role = ""
    is_admin_user = False
    perms = {}
    if request.user.is_authenticated:
        from accounts.permissions import MODULES, user_permissions
        from parking.decorators import is_admin

        profile = getattr(request.user, "profile", None)
        role = profile.get_role_display() if profile else ("超级管理员" if request.user.is_superuser else "收费员")
        is_admin_user = is_admin(request.user)
        granted = user_permissions(request.user)
        perms = {code: True for code, _ in MODULES if code in granted}
        perms["is_admin"] = is_admin_user

    unread = 0
    if request.user.is_authenticated:
        unread = SystemMessage.objects.filter(
            user=request.user, from_admin=True, is_read=False).count()

    return {
        "site_name": "智慧停车管理系统",
        "current_lot": lot,
        "current_role": role,
        "is_admin_user": is_admin_user,
        "perms": perms,
        "unread_messages": unread,
    }