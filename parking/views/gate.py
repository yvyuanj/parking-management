"""进出场：摄像头抓拍识别、进场、出场结算。"""
import base64
import binascii
import json
import logging
from datetime import datetime

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from parking.models import BillingRule, ParkingLot, ParkingRecord
from parking.services import BusinessError, entry, exit_vehicle, get_lot, now
from utils.plate import recognize
from utils.response import fail, ok

logger = logging.getLogger(__name__)


def _payload(request):
    """兼容 JSON 与表单两种提交方式。"""
    if request.content_type and "application/json" in request.content_type:
        try:
            return json.loads(request.body.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return {}
    return request.POST.dict()


def _image_bytes(request, payload):
    upload = request.FILES.get("image")
    if upload:
        return upload.read()
    data = payload.get("image") or ""
    if not data:
        return b""
    if isinstance(data, str) and data.startswith("data:"):
        data = data.split(",", 1)[-1]
    try:
        return base64.b64decode(data, validate=False)
    except (binascii.Error, ValueError):
        return b""


def _common_context(request):
    lot = get_lot()
    return {
        "lot": lot,
        "occupied": lot.occupied_count() if lot else 0,
        "rule_text": BillingRule.get_active().describe(),
        "today_entries": ParkingRecord.objects.filter(entry_time__date=now().date()).count(),
        "today_exits": ParkingRecord.objects.filter(exit_time__date=now().date()).count(),
    }


def _gate_context(request, mode):
    from django.conf import settings

    ctx = _common_context(request)
    ctx.update({
        "active": mode,
        "mode": mode,
        "min_confidence": settings.PLATE.get("MIN_CONFIDENCE", 0.7),
        "server_now": now().strftime("%Y-%m-%dT%H:%M"),
    })
    return ctx


def entry_page(request):
    return render(request, "gate/gate.html", _gate_context(request, "entry"))


def exit_page(request):
    return render(request, "gate/gate.html", _gate_context(request, "exit"))


@require_POST
def api_recognize(request):
    payload = _payload(request)
    image = _image_bytes(request, payload)
    if not image:
        return fail("未收到抓拍图片")
    result = recognize(image)
    return ok(result)


@require_POST
def api_entry(request):
    payload = _payload(request)
    image = _image_bytes(request, payload)
    plate = (payload.get("plate") or "").strip()
    manual = str(payload.get("manual", "")).lower() in ("1", "true", "yes")
    try:
        confidence = float(payload.get("confidence")) if payload.get("confidence") not in (None, "") else None
    except (TypeError, ValueError):
        confidence = None

    if not plate:
        return fail("未识别到车牌，请手动输入后再提交")

    try:
        result = entry(plate, image_bytes=image, confidence=confidence,
                       source="manual" if manual else "auto", operator=request.user, request=request)
    except BusinessError as exc:
        return fail(exc.message, errors={}, code=exc.code)
    except Exception as exc:                      # noqa: BLE001
        logger.exception("进场处理失败")
        return fail(f"进场处理失败：{exc}")

    record = result["record"]
    return ok({
        "record_id": record.id,
        "plate_no": record.plate_no,
        "entry_time": record.entry_time.strftime("%Y-%m-%d %H:%M:%S"),
        "idempotent": result["idempotent"],
        "space": record.space.code if record.space else "",
        "message": result["message"],
    })


@require_POST
def api_exit(request):
    payload = _payload(request)
    image = _image_bytes(request, payload)
    plate = (payload.get("plate") or "").strip()
    manual = str(payload.get("manual", "")).lower() in ("1", "true", "yes")
    unpaid = str(payload.get("unpaid", "")).lower() in ("1", "true", "yes")
    entry_time = None
    raw_entry = (payload.get("entry_time") or "").strip()
    if raw_entry:
        for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
            try:
                entry_time = datetime.strptime(raw_entry, fmt)
                break
            except ValueError:
                continue
        if entry_time is None:
            return fail("补录的入场时间格式不正确")

    try:
        confidence = float(payload.get("confidence")) if payload.get("confidence") not in (None, "") else None
    except (TypeError, ValueError):
        confidence = None

    if not plate:
        return fail("未识别到车牌，请手动输入后再提交")

    try:
        result = exit_vehicle(plate, image_bytes=image, confidence=confidence,
                              source="manual" if manual else "auto", operator=request.user,
                              entry_time_override=entry_time, request=request,
                              allow_unpaid=unpaid)
    except BusinessError as exc:
        return fail(exc.message, code=exc.code, errors={})
    except Exception as exc:                      # noqa: BLE001
        logger.exception("出场处理失败")
        return fail(f"出场处理失败：{exc}")

    record = result["record"]
    return ok({
        "record_id": record.id,
        "plate_no": record.plate_no,
        "entry_time": record.entry_time.strftime("%Y-%m-%d %H:%M:%S") if record.entry_time else "",
        "exit_time": record.exit_time.strftime("%Y-%m-%d %H:%M:%S"),
        "duration_minutes": result["duration_minutes"],
        "duration_text": record.duration_text(),
        "amount": result["amount"],
        "billing_detail": result["billing_detail"],
        "status": result["status"],
        "status_display": result["status_display"],
        "rule_name": result.get("rule_name", ""),
        "unpaid": result.get("unpaid", False),
        "manual_supplement": result["manual_supplement"],
        "message": result["message"],
    })