"""车辆档案：页面、列表查询、Ajax 新增/编辑/删除。"""
from django.core.paginator import Paginator
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_POST

from parking.forms import VehicleForm
from parking.models import MonthlyCard, ParkingRecord, Vehicle, log_action
from utils.response import fail, form_errors, ok

PAGE_SIZE = 10


def vehicle_page(request):
    return render(request, "vehicle/list.html", {"active": "vehicle"})


def _with_card_flag(qs):
    """用一次 EXISTS 子查询带出"是否有有效月卡"，避免逐行查询（N+1）。"""
    today = timezone.now().date()
    active_cards = MonthlyCard.objects.filter(
        vehicle=OuterRef("pk"), status="active",
        start_date__lte=today, end_date__gte=today,
    )
    return qs.annotate(has_card=Exists(active_cards))


def _serialize(vehicle: Vehicle) -> dict:
    photo = vehicle.photo_thumb.url if vehicle.photo_thumb else (
        vehicle.photo.url if vehicle.photo else "")
    has_card = getattr(vehicle, "has_card", None)
    return {
        "id": vehicle.id,
        "plate_no": vehicle.plate_no,
        "owner_name": vehicle.owner_name,
        "phone": vehicle.phone,
        "vehicle_type": vehicle.vehicle_type,
        "vehicle_type_display": vehicle.get_vehicle_type_display(),
        "status": vehicle.status,
        "status_display": vehicle.get_status_display(),
        "photo": photo,
        "remark": vehicle.remark,
        "is_blacklisted": vehicle.is_blacklisted,
        "blacklist_reason": vehicle.blacklist_reason,
        "free_type": vehicle.free_type,
        "free_type_display": vehicle.free_type_display,
        "free_reason": vehicle.free_reason,
        # 列表场景用 annotation 的值，单条场景回退到方法查询
        "has_card": has_card if has_card is not None else vehicle.has_valid_card(),
    }


def vehicle_list(request):
    keyword = (request.GET.get("q") or "").strip()
    qs = _with_card_flag(Vehicle.objects.all())
    if keyword:
        qs = qs.filter(
            Q(plate_no__icontains=keyword)
            | Q(owner_name__icontains=keyword)
            | Q(phone__icontains=keyword)
        )
    if request.GET.get("all") in ("1", "true"):
        return ok({
            "results": [_serialize(item) for item in qs[:500]],
            "page": 1, "pages": 1, "total": qs.count(), "query": keyword,
        })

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
        "query": keyword,
    })


@require_POST
def vehicle_save(request):
    pk = request.POST.get("id")
    instance = Vehicle.objects.filter(pk=pk).first() if pk else None
    form = VehicleForm(request.POST, request.FILES, instance=instance)
    if not form.is_valid():
        return fail("请检查表单填写", errors=form_errors(form))

    vehicle = form.save()
    log_action(request, "编辑车辆" if pk else "新增车辆", vehicle.plate_no,
               f"车主 {vehicle.owner_name}，{vehicle.get_vehicle_type_display()}")
    return ok({"id": vehicle.id, "message": "保存成功"})


@require_POST
def vehicle_delete(request, pk: int):
    vehicle = Vehicle.objects.filter(pk=pk).first()
    if vehicle is None:
        return fail("车辆不存在或已被删除")
    if ParkingRecord.objects.filter(vehicle=vehicle, exit_time__isnull=True).exists():
        return fail("该车辆当前仍在场，无法删除档案")
    plate = vehicle.plate_no
    vehicle.delete()
    log_action(request, "删除车辆", plate, "同时解除该车辆的月卡关联")
    return ok({"message": "删除成功"})