"""欠费逃费清单：记录欠费放行的车辆，支持补缴并自动解除黑名单。"""
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.shortcuts import render
from django.views.decorators.http import require_POST

from parking.models import ParkingRecord
from parking.services import BusinessError, settle_arrears
from utils.response import fail, ok

PAGE_SIZE = 10


def arrears_page(request):
    return render(request, "arrears/list.html", {"active": "arrears"})


def _serialize(record: ParkingRecord) -> dict:
    return {
        "id": record.id,
        "plate_no": record.plate_no,
        "owner_name": record.vehicle.owner_name if record.vehicle else "",
        "entry_time": record.entry_time.strftime("%Y-%m-%d %H:%M") if record.entry_time else "",
        "exit_time": record.exit_time.strftime("%Y-%m-%d %H:%M") if record.exit_time else "",
        "duration_text": record.duration_text(),
        "amount": str(record.amount),
        "blacklisted": bool(record.vehicle and record.vehicle.is_blacklisted),
        "remark": record.remark,
    }


def arrears_list(request):
    keyword = (request.GET.get("q") or "").strip()
    qs = (ParkingRecord.objects.filter(status=ParkingRecord.STATUS_UNPAID)
          .select_related("vehicle").order_by("-exit_time", "-id"))
    if keyword:
        qs = qs.filter(Q(plate_no__icontains=keyword) | Q(vehicle__owner_name__icontains=keyword))

    total_amount = qs.aggregate(total=Sum("amount"))["total"] or 0
    paginator = Paginator(qs, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page") or 1)
    return ok({
        "results": [_serialize(item) for item in page_obj.object_list],
        "page": page_obj.number,
        "pages": paginator.num_pages,
        "total": paginator.count,
        "total_amount": float(total_amount),
    })


@require_POST
def arrears_settle(request, pk: int):
    record = ParkingRecord.objects.filter(pk=pk).first()
    if record is None:
        return fail("记录不存在")
    note = (request.POST.get("note") or "").strip() or "现金补缴"
    try:
        settle_arrears(record, operator=request.user, request=request, note=note[:120])
    except BusinessError as exc:
        return fail(exc.message, code=exc.code)
    return ok({"message": f"{record.plate_no} 欠费 {record.amount} 元已补缴"})