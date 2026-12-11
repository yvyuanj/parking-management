"""停车记录与台账：筛选、分页、Excel 导出、批量作废。"""
from datetime import datetime

from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from parking.models import ParkingRecord, log_action
from parking.services import BusinessError, correct_plate
from utils import excel
from utils.response import fail, ok

PAGE_SIZE = 10


def _filtered(request):
    qs = ParkingRecord.objects.select_related("vehicle", "operator", "exit_operator").all()
    plate = (request.GET.get("plate") or "").strip().upper()
    status = (request.GET.get("status") or "").strip()
    start = (request.GET.get("start") or "").strip()
    end = (request.GET.get("end") or "").strip()

    if plate:
        qs = qs.filter(plate_no__icontains=plate)
    if status:
        qs = qs.filter(status=status)
    for value, field in ((start, "entry_time__date__gte"), (end, "entry_time__date__lte")):
        if value:
            try:
                datetime.strptime(value, "%Y-%m-%d")
            except ValueError:
                continue
            qs = qs.filter(**{field: value})
    return qs.order_by("-entry_time", "-id"), {"plate": plate, "status": status,
                                              "start": start, "end": end}


def record_page(request):
    return render(request, "record/list.html", {
        "active": "record",
        "status_choices": ParkingRecord.STATUS_CHOICES,
    })


def _serialize(record: ParkingRecord) -> dict:
    return {
        "id": record.id,
        "plate_no": record.plate_no,
        "owner_name": record.vehicle.owner_name if record.vehicle else "",
        "entry_time": record.entry_time.strftime("%Y-%m-%d %H:%M:%S") if record.entry_time else "",
        "exit_time": record.exit_time.strftime("%Y-%m-%d %H:%M:%S") if record.exit_time else "",
        "duration_minutes": record.duration_minutes,
        "duration_text": record.duration_text(),
        "amount": str(record.amount),
        "status": record.status,
        "status_display": record.get_status_display(),
        "billing_detail": record.billing_detail,
        "rule_name": record.rule_name,
        "entry_image": record.entry_image.url if record.entry_image else "",
        "exit_image": record.exit_image.url if record.exit_image else "",
        "entry_confidence": record.entry_confidence,
        "exit_confidence": record.exit_confidence,
        "source_display": record.get_exit_source_display() if record.exit_time
        else record.get_entry_source_display(),
        "operator": (record.exit_operator or record.operator).username
        if (record.exit_operator or record.operator) else "",
    }


def record_list(request):
    qs, filters = _filtered(request)
    try:
        page_no = max(int(request.GET.get("page", 1)), 1)
    except (TypeError, ValueError):
        page_no = 1
    paginator = Paginator(qs, PAGE_SIZE)
    page_obj = paginator.get_page(page_no)
    return ok({
        "results": [_serialize(item) for item in page_obj.object_list],
        "page": page_obj.number,
        "pages": paginator.num_pages,
        "total": paginator.count,
        "filters": filters,
    })


def record_export(request):
    qs, filters = _filtered(request)
    records = qs[:5000]
    content = excel.build_records_workbook(records)
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    log_action(request, "导出记录", f"筛选 {filters}", f"共 {qs.count()} 条，导出于 {stamp}")
    response = HttpResponse(
        content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="parking_records_{stamp}.xlsx"'
    return response


@require_POST
def record_void(request):
    ids = request.POST.getlist("ids") or []
    if not ids:
        raw = request.POST.get("ids", "")
        ids = [item for item in raw.split(",") if item.strip()]
    reason = (request.POST.get("reason") or "").strip() or "人工作废"
    qs = ParkingRecord.objects.filter(id__in=ids).exclude(status=ParkingRecord.STATUS_IN)
    if not qs.exists():
        return fail("没有可作废的记录（在场记录需先出场结算）")
    count = 0
    for record in qs:
        record.status = ParkingRecord.STATUS_ANOMALY
        record.remark = f"{record.remark} 作废：{reason}".strip()
        record.save(update_fields=["status", "remark", "updated_at"])
        count += 1
    log_action(request, "批量作废记录", f"{count} 条", reason)
    return ok({"count": count, "message": f"已作废 {count} 条记录"})


@require_POST
def record_correct(request, pk: int):
    """车牌纠错：改成正确车牌；若该车已有在场记录则合并为一条。"""
    record = ParkingRecord.objects.filter(pk=pk).first()
    if record is None:
        return fail("记录不存在")
    new_plate = (request.POST.get("plate_no") or "").strip().upper()
    try:
        record, merged = correct_plate(record, new_plate, operator=request.user,
                                       request=request)
    except BusinessError as exc:
        return fail(exc.message, code=exc.code)

    return ok({
        "record_id": record.id,
        "plate_no": record.plate_no,
        "merged": merged,
        "amount": str(record.amount),
        "status": record.status,
        "status_display": record.get_status_display(),
        "message": (f"已改为 {record.plate_no}，并把原记录与在场记录合并"
                    if merged else f"车牌已改为 {record.plate_no}"),
    })