"""受保护的媒体文件访问。

抓拍图和车辆照片属于敏感数据，不再由 Django 的 static() 直接暴露，
统一走这里：必须登录 + 只允许访问 MEDIA_ROOT 内的文件。
生产环境可交给 Nginx 的 auth_request 处理，本视图用于开发/单机部署。
"""
import mimetypes
import os

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.utils._os import safe_join


@login_required
def serve_media(request, path):
    """校验路径后返回文件，禁止目录穿越。"""
    try:
        full_path = safe_join(str(settings.MEDIA_ROOT), path)
    except Exception:                       # SuspiciousFileOperation 等
        raise Http404("文件不存在")

    if not os.path.isfile(full_path):
        raise Http404("文件不存在")

    content_type = mimetypes.guess_type(full_path)[0] or "application/octet-stream"
    response = FileResponse(open(full_path, "rb"), content_type=content_type)
    response["Cache-Control"] = "private, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    return response