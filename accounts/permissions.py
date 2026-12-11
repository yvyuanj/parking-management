"""功能权限注册表。

权限以"模块码"为单位，落在 Profile.permissions（JSON 列表）里。
超级管理员和 role=admin 默认拥有全部权限；收费员默认只有日常操作模块。
"""
MODULES = [
    ("dashboard", "数据看板"),
    ("gate", "进出场"),
    ("records", "停车记录"),
    ("find", "反向寻车"),
    ("messages", "消息中心"),
    ("vehicles", "车辆档案"),
    ("cards", "卡管理"),
    ("anomaly", "异常台账"),
    ("spaces", "车位管理"),
    ("blacklist", "黑白名单"),
    ("arrears", "欠费清单"),
    ("rules", "计费规则"),
    ("logs", "操作日志"),
    ("users", "用户管理"),
]
CODES = [code for code, _ in MODULES]
LABELS = dict(MODULES)

ADMIN_DEFAULT = CODES[:]
OPERATOR_DEFAULT = ["dashboard", "gate", "records", "find", "messages"]


def defaults_for(role: str):
    return ADMIN_DEFAULT[:] if role == "admin" else OPERATOR_DEFAULT[:]


def user_permissions(user) -> set:
    """返回用户实际拥有的权限码集合。"""
    if not getattr(user, "is_authenticated", False):
        return set()
    if user.is_superuser:
        return set(CODES)
    profile = getattr(user, "profile", None)
    if profile is None:
        return set()
    perms = profile.permissions or []
    if not perms:
        perms = defaults_for(profile.role)
    if profile.role == "admin":
        # 管理员角色始终拥有全部权限，避免误删配置把管理员锁死
        return set(CODES)
    return {code for code in perms if code in CODES}


def has_permission(user, code: str) -> bool:
    return code in user_permissions(user)


def sanitize(codes) -> list:
    """过滤非法权限码并去重，保持注册表顺序。"""
    wanted = {str(code) for code in (codes or []) if str(code) in CODES}
    return [code for code in CODES if code in wanted]