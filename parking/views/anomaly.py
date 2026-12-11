"""异常台账与操作日志。"""
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from django.views.decorators.http import require_POST

from parking.models import Anomaly, OperationLog, log_action
from parking.services import now, scan_overtime
from utils.response import fail, ok

PAGE_SIZE = 10


def anomaly_page(request):
    scan_overtime()
    return render(request, "anomaly/list.html", {
        "active": "anomaly",
        "type_choices": Anomaly.TYPE_CHOICES,
    })


def anomaly_list(request):
    qs = Anomaly.objects.select_related("record", "handler").all()
    kind = (request.GET.get("type") or "").strip()
    state = (request.GET.get("handled") or "").strip()
    plate = (request.GET.get("plate") or "").strip().upper()

    if kind:
        qs = qs.filter(anomaly_type=kind)
    if state in ("0", "1"):
        qs = qs.filter(handled=(state == "1"))
    if plate:
        qs = qs.filter(plate_no__icontains=plate)

    try:
        page_no = max(int(request.GET.get("page", 1)), 1)
    except (TypeError, ValueError):
        page_no = 1
    paginator = Paginator(qs, PAGE_SIZE)
    page_obj = paginator.get_page(page_no)

    results = [{
        "id": item.id,
        "plate_no": item.plate_no,
        "type": item.anomaly_type,
        "type_display": item.get_anomaly_type_display(),
        "description": item.description,
        "repeat_count": item.repeat_count,
        "record_id": item.record_id,
        "handled": item.handled,
        "handler": item.handler.username if item.handler else "",
        "handled_at": item.handled_at.strftime("%Y-%m-%d %H:%M") if item.handled_at else "",
        "handle_note": item.handle_note,
        "created_at": item.created_at.strftime("%Y-%m-%d %H:%M:%S"),
    } for item in page_obj.object_list]

    return ok({
        "results": results,
        "page": page_obj.number,
        "pages": paginator.num_pages,
        "total": paginator.count,
        "pending": Anomaly.objects.filter(handled=False).count(),
    })


@require_POST
def anomaly_handle(request, pk: int):
    item = Anomaly.objects.filter(pk=pk).first()
    if item is None:
        return fail("异常记录不存在")
    if item.handled:
        return fail("该异常已处理")
    note = (request.POST.get("note") or "").strip() or "已核实并处理"
    item.handled = True
    item.handler = request.user
    item.handle_note = note[:200]
    item.handled_at = now()
    item.save(update_fields=["handled", "handler", "handle_note", "handled_at"])
    log_action(request, "处理异常", f"{item.plate_no} {item.get_anomaly_type_display()}", note)
    return ok({"message": "已标记为处理"})


# ---------------------------------------------------------------- 操作日志
def log_page(request):
    return render(request, "log/list.html", {"active": "log"})


def log_list(request):
    qs = OperationLog.objects.select_related("user").all()
    keyword = (request.GET.get("q") or "").strip()
    if keyword:
        qs = qs.filter(Q(action__icontains=keyword) | Q(target__icontains=keyword))
    try:
        page_no = max(int(request.GET.get("page", 1)), 1)
    except (TypeError, ValueError):
        page_no = 1
    paginator = Paginator(qs, 15)
    page_obj = paginator.get_page(page_no)
    results = [{
        "id": item.id,
        "user": item.user.username if item.user else "系统",
        "action": item.action,
        "target": item.target,
        "detail": item.detail,
        "ip": item.ip,
        "created_at": item.created_at.strftime("%Y-%m-%d %H:%M:%S"),
    } for item in page_obj.object_list]
    return ok({"results": results, "page": page_obj.number, "pages": paginator.num_pages,
               "total": paginator.count})