"""反向寻车：按车牌查当前停放位置与最近出入记录。"""
from django.shortcuts import render

from parking.models import ParkingRecord
from parking.services import now
from utils.response import fail, ok


def find_page(request):
    return render(request, "find/index.html", {"active": "find"})


def _duration_text(minutes: int) -> str:
    if minutes is None:
        return "-"
    hours, mins = divmod(int(minutes), 60)
    return f"{hours}小时{mins}分" if hours else f"{mins}分钟"


def api_find(request):
    plate = (request.GET.get("plate") or "").strip().upper()
    if not plate:
        return fail("请输入车牌号")

    current = (ParkingRecord.objects.filter(plate_no=plate, exit_time__isnull=True)
               .select_related("space", "lot", "vehicle").order_by("-entry_time").first())

    data = {
        "plate_no": plate,
        "parked": bool(current),
        "record": None,
        "history": [],
    }
    if current:
        minutes = int((now() - current.entry_time).total_seconds() // 60)
        data["record"] = {
            "id": current.id,
            "space": current.space.code if current.space else "",
            "lot": current.lot.name if current.lot else "",
            "entry_time": current.entry_time.strftime("%Y-%m-%d %H:%M"),
            "duration_text": _duration_text(minutes),
            "owner_name": current.vehicle.owner_name if current.vehicle else "",
            "photo": current.entry_image.url if current.entry_image else "",
        }

    history = (ParkingRecord.objects.filter(plate_no=plate, exit_time__isnull=False)
               .order_by("-exit_time")[:5])
    data["history"] = [{
        "id": item.id,
        "entry_time": item.entry_time.strftime("%m-%d %H:%M"),
        "exit_time": item.exit_time.strftime("%m-%d %H:%M") if item.exit_time else "",
        "duration_text": _duration_text(item.duration_minutes),
        "amount": str(item.amount),
        "space": item.space.code if item.space else "",
    } for item in history]

    return ok(data)