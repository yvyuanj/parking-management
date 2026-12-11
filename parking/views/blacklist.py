"""黑白名单与免费用车管理。"""
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from django.views.decorators.http import require_POST

from parking.models import Vehicle, log_action
from utils.response import fail, ok

PAGE_SIZE = 10


def blacklist_page(request):
    return render(request, "blacklist/list.html", {
        "active": "blacklist",
        "free_types": Vehicle.FREE_TYPE_CHOICES,
    })


def _serialize(vehicle: Vehicle) -> dict:
    return {
        "id": vehicle.id,
        "plate_no": vehicle.plate_no,
        "owner_name": vehicle.owner_name,
        "phone": vehicle.phone,
        "is_blacklisted": vehicle.is_blacklisted,
        "blacklist_reason": vehicle.blacklist_reason,
        "free_type": vehicle.free_type,
        "free_type_display": vehicle.get_free_type_display(),
        "free_reason": vehicle.free_reason,
    }


def blacklist_list(request):
    keyword = (request.GET.get("q") or "").strip()
    kind = (request.GET.get("kind") or "").strip()
    qs = Vehicle.objects.all().order_by("-is_blacklisted", "plate_no")
    if keyword:
        qs = qs.filter(Q(plate_no__icontains=keyword) | Q(owner_name__icontains=keyword))
    if kind == "black":
        qs = qs.filter(is_blacklisted=True)
    elif kind == "free":
        qs = qs.exclude(free_type="none")

    paginator = Paginator(qs, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page") or 1)
    return ok({
        "results": [_serialize(item) for item in page_obj.object_list],
        "page": page_obj.number,
        "pages": paginator.num_pages,
        "total": paginator.count,
        "black_total": Vehicle.objects.filter(is_blacklisted=True).count(),
        "free_total": Vehicle.objects.exclude(free_type="none").count(),
    })


@require_POST
def blacklist_save(request):
    pk = (request.POST.get("id") or "").strip()
    vehicle = Vehicle.objects.filter(pk=pk).first() if pk else None
    if vehicle is None:
        return fail("车辆不存在")

    is_blacklisted = request.POST.get("is_blacklisted") in ("1", "true", "on")
    reason = (request.POST.get("blacklist_reason") or "").strip()
    free_type = request.POST.get("free_type") or "none"
    free_reason = (request.POST.get("free_reason") or "").strip()

    if free_type not in dict(Vehicle.FREE_TYPE_CHOICES):
        return fail("免费类型不正确")
    if is_blacklisted and not reason:
        return fail("加入黑名单请填写原因")

    vehicle.is_blacklisted = is_blacklisted
    vehicle.blacklist_reason = reason[:200] if is_blacklisted else ""
    vehicle.free_type = free_type
    vehicle.free_reason = free_reason[:200] if free_type != "none" else ""
    vehicle.save(update_fields=["is_blacklisted", "blacklist_reason", "free_type",
                                "free_reason", "updated_at"])

    action = "更新黑白名单" if not is_blacklisted else "加入黑名单"
    log_action(request, action, vehicle.plate_no,
               f"黑名单={is_blacklisted}，免费类型={vehicle.get_free_type_display()}")
    return ok({"message": "已保存", "is_blacklisted": vehicle.is_blacklisted})


@require_POST
def blacklist_add(request):
    """按车牌快速拉黑（没有档案时自动建档）。"""
    plate = (request.POST.get("plate_no") or "").strip().upper()
    reason = (request.POST.get("reason") or "").strip() or "人工列入黑名单"
    if not plate:
        return fail("请填写车牌号")
    vehicle = Vehicle.objects.filter(plate_no=plate).first()
    if vehicle is None:
        vehicle = Vehicle.objects.create(
            plate_no=plate, owner_name="未登记车主", phone="",
            is_blacklisted=True, blacklist_reason=reason[:200],
        )
    else:
        vehicle.is_blacklisted = True
        vehicle.blacklist_reason = reason[:200]
        vehicle.save(update_fields=["is_blacklisted", "blacklist_reason", "updated_at"])
    log_action(request, "加入黑名单", plate, reason[:120])
    return ok({"id": vehicle.id, "message": f"{plate} 已加入黑名单"})