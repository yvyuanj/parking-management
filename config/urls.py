"""全局路由。"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path

from utils.media import serve_media

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("", include("parking.urls")),
    # 媒体文件统一走登录校验视图，不再由 static() 裸奔
    re_path(r"^media/(?P<path>.+)$", serve_media, name="media"),
]

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.BASE_DIR / "static")