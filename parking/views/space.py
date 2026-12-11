"""车位级管理（扩展功能）：车位图、状态维护。"""
from django.shortcuts import render
from django.views.decorators.http import require_POST

from parking.models import ParkingLot, ParkingRecord, ParkingSpace
from utils.response import fail, ok


def space_page(request):
    return render(request, "space/list.html", {"active": "space"})


def space_list(request):
    lot = ParkingLot.objects.first()
    if lot is None:
        return ok({"lot": None, "spaces": [], "summary": {}})
    spaces = ParkingSpace.objects.filter(lot=lot).order_by("code")
    results = []
    for space in spaces:
        record = ParkingRecord.objects.filter(space=space, exit_time__isnull=True).first()
        results.append({
            "id": space.id,
            "code": space.code,
            "status": "used" if record else space.status,
            "status_display": "占用" if record else space.get_status_display(),
            "plate_no": record.plate_no if record else "",
            "record_id": record.id if record else None,
        })
    summary = {
        "total": len(results),
        "used": sum(1 for item in results if item["status"] == "used"),
        "free": sum(1 for item in results if item["status"] == "free"),
        "repair": sum(1 for item in results if item["status"] == "repair"),
    }
    return ok({"lot": {"name": lot.name, "address": lot.address,
                       "total_spaces": lot.total_spaces}, "spaces": results, "summary": summary})


@require_POST
def space_toggle(request, pk: int):
    space = ParkingSpace.objects.filter(pk=pk).first()
    if space is None:
        return fail("车位不存在")
    if ParkingRecord.objects.filter(space=space, exit_time__isnull=True).exists():
        return fail("该车位有在场车辆，不能设为维修")
    space.status = "free" if space.status == "repair" else "repair"
    space.save(update_fields=["status"])
    return ok({"message": "已更新", "status": space.get_status_display()})