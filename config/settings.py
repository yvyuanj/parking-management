"""智慧停车管理系统配置。

数据库默认使用 MySQL 8.0；如需在无 MySQL 的环境快速验证，
可设置环境变量 PARKING_DB=sqlite 切换到本地 SQLite。
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


DEBUG = env("DJANGO_DEBUG", "1") == "1"

# 密钥：开发环境用固定值方便重启，生产环境必须显式配置
SECRET_KEY = env("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "django-insecure-parking-2026-dev-only-do-not-use-in-prod"
    else:
        raise RuntimeError("生产环境（DJANGO_DEBUG=0）必须设置环境变量 DJANGO_SECRET_KEY")

# 允许访问的域名：调试模式放开，生产环境从环境变量读取（逗号分隔）
ALLOWED_HOSTS = ["*"] if DEBUG else [
    item.strip() for item in env("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    if item.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "parking",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # 统一登录拦截：未登录访问业务页面一律跳转登录页
    "parking.middleware.LoginRequiredMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "parking.context_processors.site_context",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ---------------------------------------------------------------- 数据库
if env("PARKING_DB", "mysql").lower() == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": env("DB_NAME", "parking"),
            "USER": env("DB_USER", "root"),
            "PASSWORD": env("DB_PASSWORD", "Root@123456"),
            "HOST": env("DB_HOST", "127.0.0.1"),
            "PORT": env("DB_PORT", "3306"),
            "OPTIONS": {
                "charset": "utf8mb4",
                "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
            },
            "CONN_MAX_AGE": 60,
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 6}},
]

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = False          # 全系统使用本地时间（naive datetime），便于按自然日计费

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
# 白名单：登录页、验证码、静态资源无需登录
# 注意：/media/ 不在白名单内，抓拍图与车辆照片必须登录后经受保护的视图访问
LOGIN_WHITELIST = ["/login/", "/captcha/", "/static/", "/favicon.ico"]

# 登录失败限制：同一 IP+账号在窗口内失败达到次数后锁定一段时间（单位：秒）
LOGIN_FAIL_LIMIT = int(env("LOGIN_FAIL_LIMIT", "5"))
LOGIN_FAIL_WINDOW = int(env("LOGIN_FAIL_WINDOW", "600"))
LOGIN_LOCK_SECONDS = int(env("LOGIN_LOCK_SECONDS", "600"))

# 异常台账合并窗口：同车牌同类型未处理异常在该时间内只保留一条（单位：分钟）
ANOMALY_MERGE_MINUTES = int(env("ANOMALY_MERGE_MINUTES", "10"))

# 出场时允许补录的入场时间最长回溯天数
MAX_BACKFILL_DAYS = int(env("MAX_BACKFILL_DAYS", "7"))

# 卡到期提醒提前天数（看板、卡管理、消息推送共用）
EXPIRING_DAYS = int(env("EXPIRING_DAYS", "7"))

SESSION_COOKIE_AGE = 8 * 60 * 60          # 8 小时
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024
X_FRAME_OPTIONS = "SAMEORIGIN"

# ---------------------------------------------------------------- 业务参数
# 车牌识别：auto=优先 hyperlpr3，失败后由前端人工确认；mock=演示用假识别
PLATE = {
    "MODE": env("PLATE_MODE", "auto"),          # auto / hyperlpr3 / mock
    "MIN_CONFIDENCE": float(env("PLATE_MIN_CONFIDENCE", "0.70")),  # 低于该值转人工
    "MOCK_POOL": ["川A12345", "川A88888", "川B66666", "川A5F6G7", "川AD12345"],
}

# 入场幂等窗口（秒）：同车牌在该时间内重复请求不重复建单
ENTRY_IDEMPOTENT_SECONDS = 60
# 超时未出场阈值（小时），超过则生成异常台账
OVERTIME_HOURS = 24
# 默认计费规则（数据库无启用规则时兜底）
DEFAULT_BILLING_RULE = {
    "free_minutes": 15,
    "first_period_minutes": 60,
    "first_period_price": "5.00",
    "unit_minutes": 15,
    "unit_price_per_hour": "2.00",
    "daily_cap": "30.00",
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "[{asctime}] {levelname} {name}: {message}",
                              "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}