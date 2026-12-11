"""车牌识别封装。

优先使用 hyperlpr3（ONNX 预训练模型，CPU 推理）；未安装或权重缺失时降级为
"识别失败 + 人工确认" 的流程，保证业务不会因为缺少模型而中断。

对外只暴露两个函数：
    recognize(image_bytes) -> dict   识别
    save_capture(image_bytes, prefix) -> str   抓拍图落盘并返回相对 URL
"""
import hashlib
import io
import logging
import os
import time
import uuid
from datetime import datetime

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

logger = logging.getLogger(__name__)

_engine = None          # None=未初始化, False=不可用, 其它=已加载模型
_engine_error = ""

BOX_UNIT = 4            # hyperlpr3 返回的框坐标可能需要按比例还原


def _cfg():
    return getattr(settings, "PLATE", {})


def _get_engine():
    """惰性加载 hyperlpr3，避免每次请求都初始化模型。"""
    global _engine, _engine_error
    if _engine is not None:
        return _engine

    mode = str(_cfg().get("MODE", "auto")).lower()
    if mode == "mock":
        _engine = False
        _engine_error = "当前为演示模式（PLATE_MODE=mock）"
        return _engine

    try:
        import hyperlpr3 as lpr3

        _engine = lpr3.LicensePlateCatcher(detect_level=lpr3.DETECT_LEVEL_LOW)
        logger.info("hyperlpr3 车牌识别引擎加载成功")
    except Exception as exc:                      # noqa: BLE001
        _engine = False
        _engine_error = f"车牌识别引擎不可用：{exc}"
        logger.warning(_engine_error)
    return _engine


def normalize_plate(text: str) -> str:
    if not text:
        return ""
    return str(text).replace(" ", "").replace("·", "").strip().upper()


def _mock_recognize(image_bytes: bytes) -> dict:
    pool = _cfg().get("MOCK_POOL") or ["川A12345"]
    digest = hashlib.md5(image_bytes or b"").hexdigest()
    plate = pool[int(digest[:8], 16) % len(pool)]
    return {
        "success": True,
        "plate_no": plate,
        "confidence": 0.93,
        "box": [120, 240, 620, 380],
        "low_confidence": False,
    }


def _hyperlpr_recognize(image_bytes: bytes) -> dict:
    import numpy as np
    from PIL import Image

    image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    # 控制长边，兼顾速度与精度
    max_side = 1280
    ratio = 1.0
    if max(image.size) > max_side:
        ratio = max_side / max(image.size)
        image = image.resize((int(image.width * ratio), int(image.height * ratio)))
    array = np.array(image)[:, :, ::-1]          # RGB -> BGR，hyperlpr3 按 OpenCV 图读取

    results = _get_engine()(array)
    if not results:
        return {"success": False, "plate_no": "", "confidence": 0.0, "box": None,
                "low_confidence": True, "message": "未检测到车牌，请调整角度或手动输入"}

    best = max(results, key=lambda item: float(item[1]))
    plate = normalize_plate(best[0])
    confidence = round(float(best[1]), 4)
    box = None
    if len(best) >= 4 and best[3]:
        # 模型是在缩放后的图上推理的，坐标要按比例还原回原图，否则前端画框会偏
        box = [int(round(float(v) / ratio)) for v in best[3][:4]]
    return {
        "success": bool(plate),
        "plate_no": plate,
        "confidence": confidence,
        "box": box,
        "low_confidence": confidence < float(_cfg().get("MIN_CONFIDENCE", 0.7)),
    }


def recognize(image_bytes: bytes) -> dict:
    """识别图片中的车牌，永远返回结构化结果，异常不抛出。"""
    started = time.perf_counter()
    mode = str(_cfg().get("MODE", "auto")).lower()
    result = {
        "success": False,
        "plate_no": "",
        "confidence": 0.0,
        "box": None,
        "low_confidence": True,
        "engine": mode,
        "message": "",
    }

    if not image_bytes:
        result["message"] = "未收到图片数据"
        result["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
        return result

    try:
        if mode == "mock":
            data = _mock_recognize(image_bytes)
            result["engine"] = "mock"
        else:
            engine = _get_engine()
            if engine:
                data = _hyperlpr_recognize(image_bytes)
                result["engine"] = "hyperlpr3"
            else:
                data = {"success": False, "plate_no": "", "confidence": 0.0,
                        "box": None, "low_confidence": True}
                result["engine"] = "none"
                result["message"] = _engine_error or "识别引擎不可用，请手动输入车牌"
        result.update(data)
    except Exception as exc:                      # noqa: BLE001
        logger.exception("车牌识别异常")
        result["message"] = f"识别失败：{exc}"

    if result["success"] and result.get("low_confidence"):
        result["message"] = result.get("message") or "识别置信度偏低，请核对车牌"
    result["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
    # 这里不再落盘：抓拍图只在真正进场/出场时保存一次，避免每张图存两份
    result["image_saved"] = False
    return result


def save_capture(image_bytes: bytes, prefix: str = "capture") -> str:
    """抓拍图写入 media，返回可直接访问的 URL；失败返回空串。"""
    if not image_bytes:
        return ""
    try:
        suffix = ".jpg"
        name = f"{prefix}/{datetime.now():%Y%m%d}/{uuid.uuid4().hex}{suffix}"
        path = default_storage.save(name, ContentFile(image_bytes))
        return default_storage.url(path)
    except Exception:                             # noqa: BLE001
        logger.exception("抓拍图保存失败")
        return ""