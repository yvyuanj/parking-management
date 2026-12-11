"""月卡管理：列表、新增/编辑、作废、Excel 批量导入与模板下载。"""
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth.models import User
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from parking.forms import MonthlyCardForm
from parking.models import MonthlyCard, SystemMessage, Vehicle, log_action
from parking.services import BusinessError, extend_cards, renew_cards
from utils import excel
from utils.response import fail, form_errors, ok

PAGE_SIZE = 10


def card_page(request):
    return render(request, "card/list.html", {
        "active": "card",
        "card_types": MonthlyCard.CARD_TYPES,
        "expiring_days": settings.EXPIRING_DAYS,
    })


def _serialize(card: MonthlyCard) -> dict:
    return {
        "id": card.id,
        "plate_no": card.vehicle.plate_no,
        "vehicle_id": card.vehicle_id,
        "owner_name": card.vehicle.owner_name,
        "card_type": card.card_type,
        "card_type_display": card.get_card_type_display(),
        "start_date": card.start_date.strftime("%Y-%m-%d"),
        "end_date": card.end_date.strftime("%Y-%m-%d"),
        "amount": str(card.amount),
        "status": card.status,
        "status_display": card.display_status,
        "days_left": card.days_left,
        "expiring": 0 <= card.days_left <= int(settings.EXPIRING_DAYS)
        and card.display_status == "生效中",
        "remark": card.remark,
    }


def card_list(request):
    keyword = (request.GET.get("q") or "").strip()
    state = (request.GET.get("state") or "").strip()
    card_type = (request.GET.get("card_type") or "").strip()
    qs = MonthlyCard.objects.select_related("vehicle").all()
    if keyword:
        qs = qs.filter(Q(vehicle__plate_no__icontains=keyword)
                       | Q(vehicle__owner_name__icontains=keyword))
    if card_type in dict(MonthlyCard.CARD_TYPES):
        qs = qs.filter(card_type=card_type)
    today = datetime.now().date()
    if state == "valid":
        qs = qs.filter(status="active", start_date__lte=today, end_date__gte=today)
    elif state == "expired":
        qs = qs.filter(status="active", end_date__lt=today)
    elif state == "expiring":
        limit = today + timedelta(days=int(settings.EXPIRING_DAYS))
        qs = qs.filter(status="active", end_date__gte=today, end_date__lte=limit)
    elif state == "void":
        qs = qs.filter(status="void")

    try:
        page_no = max(int(request.GET.get("page", 1)), 1)
    except (TypeError, ValueError):
        page_no = 1

    from django.core.paginator import Paginator

    paginator = Paginator(qs, PAGE_SIZE)
    page_obj = paginator.get_page(page_no)
    return ok({
        "results": [_serialize(item) for item in page_obj.object_list],
        "page": page_obj.number,
        "pages": paginator.num_pages,
        "total": paginator.count,
        "query": keyword,
        "state": state,
    })


@require_POST
def card_save(request):
    pk = request.POST.get("id")
    instance = MonthlyCard.objects.filter(pk=pk).first() if pk else None
    form = MonthlyCardForm(request.POST, instance=instance)
    if not form.is_valid():
        return fail("请检查表单填写", errors=form_errors(form))
    card = form.save()
    log_action(request, "编辑卡" if pk else "新增卡", card.vehicle.plate_no,
               f"{card.get_card_type_display()} {card.start_date}~{card.end_date}，"
               f"金额 {card.amount} 元")
    return ok({"id": card.id, "message": "保存成功"})


@require_POST
def card_void(request, pk: int):
    card = MonthlyCard.objects.filter(pk=pk).first()
    if card is None:
        return fail("月卡不存在")
    card.status = "void"
    card.save(update_fields=["status", "updated_at"])
    log_action(request, "作废月卡", card.vehicle.plate_no, f"月卡 #{card.id}")
    return ok({"message": "已作废"})


def card_template(request):
    content = excel.build_card_template()
    response = HttpResponse(
        content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="monthly_card_template.xlsx"'
    return response


@require_POST
def card_import(request):
    upload = request.FILES.get("file")
    if not upload:
        return fail("请选择要导入的 Excel 文件")
    if not upload.name.lower().endswith((".xlsx", ".xlsm")):
        return fail("仅支持 .xlsx 格式（可用下载的模板填写）")

    try:
        rows = excel.parse_card_rows(upload)
    except Exception as exc:                      # noqa: BLE001
        return fail(f"文件解析失败：{exc}")

    if not rows:
        return fail("文件中没有可导入的数据行")

    success, skipped, failed = 0, 0, []
    today = datetime.now().date()
    for line_no, row in rows:
        plate = row["plate_no"]
        if not plate or not row["start_date"] or not row["end_date"]:
            failed.append({"line": line_no, "plate": plate, "reason": "车牌号/日期缺失或格式错误"})
            continue
        if row["end_date"] < row["start_date"]:
            failed.append({"line": line_no, "plate": plate, "reason": "到期日期早于生效日期"})
            continue
        vehicle = Vehicle.objects.filter(plate_no=plate).first()
        if vehicle is None:
            failed.append({"line": line_no, "plate": plate, "reason": "车辆档案不存在"})
            continue
        exists = MonthlyCard.objects.filter(
            vehicle=vehicle, status="active", start_date__lte=today, end_date__gte=today
        ).exists()
        if exists:
            skipped += 1
            continue
        try:
            amount = Decimal(str(row["amount"] or 0)).quantize(Decimal("0.01"))
        except (InvalidOperation, TypeError):
            amount = Decimal("0.00")
        MonthlyCard.objects.create(
            vehicle=vehicle, start_date=row["start_date"], end_date=row["end_date"],
            amount=amount, status="active", remark=row.get("remark", "")[:200],
        )
        success += 1

    log_action(request, "导入月卡", upload.name,
               f"成功 {success} 条，跳过 {skipped} 条，失败 {len(failed)} 条")
    return ok({
        "total": len(rows), "success": success, "skipped": skipped,
        "failed": len(failed), "errors": failed[:20],
        "message": f"导入完成：成功 {success} 条，重复跳过 {skipped} 条，失败 {len(failed)} 条",
    })


# ---------------------------------------------------------------- 到期提醒 / 续费 / 延期
def _ids(request):
    raw = request.POST.getlist("ids") or (request.POST.get("ids") or "").split(",")
    result = []
    for item in raw:
        try:
            result.append(int(item))
        except (TypeError, ValueError):
            continue
    return result


@require_POST
def card_renew(request):
    """批量续费：按卡类型或指定天数生成下一周期。"""
    ids = _ids(request)
    if not ids:
        return fail("请先勾选要续费的卡")
    days = (request.POST.get("days") or "").strip()
    card_type = (request.POST.get("card_type") or "").strip()
    amount = (request.POST.get("amount") or "").strip()
    try:
        created = renew_cards(
            ids,
            days=int(days) if days else None,
            card_type=card_type or None,
            amount=Decimal(amount) if amount else None,
            operator=request.user, request=request,
        )
    except (BusinessError, InvalidOperation) as exc:
        return fail(getattr(exc, "message", str(exc)))
    return ok({"count": len(created),
               "message": f"已续费 {len(created)} 张卡"})


@require_POST
def card_extend(request):
    """批量延期：在原到期日基础上顺延 N 天。"""
    ids = _ids(request)
    if not ids:
        return fail("请先勾选要延期的卡")
    try:
        days = int(request.POST.get("days") or 0)
        cards = extend_cards(ids, days, operator=request.user, request=request)
    except BusinessError as exc:
        return fail(exc.message, code=exc.code)
    return ok({"count": len(cards), "message": f"已延期 {len(cards)} 张卡，每张 +{days} 天"})


def card_expiring(request):
    """到期提醒：N 天内到期的卡，供看板和卡管理页展示。"""
    try:
        days = int(request.GET.get("days") or settings.EXPIRING_DAYS)
    except (TypeError, ValueError):
        days = settings.EXPIRING_DAYS
    today = datetime.now().date()
    limit = today + timedelta(days=days)
    qs = (MonthlyCard.objects.filter(status="active", end_date__gte=today,
                                     end_date__lte=limit)
          .select_related("vehicle").order_by("end_date"))
    results = [_serialize(item) for item in qs[:200]]
    return ok({
        "days": days,
        "count": len(results),
        "total_amount": float(qs.aggregate(total=Sum("amount"))["total"] or 0),
        "results": results,
    })


@require_POST
def card_remind(request):
    """把到期清单推送到管理员消息中心（同一天只推一次）。"""
    days = int(settings.EXPIRING_DAYS)
    today = datetime.now().date()
    qs = (MonthlyCard.objects.filter(status="active", end_date__gte=today,
                                     end_date__lte=today + timedelta(days=days))
          .select_related("vehicle").order_by("end_date"))
    cards = list(qs)
    if not cards:
        return ok({"count": 0, "message": "近期没有到期卡，无需提醒"})

    marker = f"[卡到期提醒 {today:%Y-%m-%d}]"
    targets = User.objects.filter(is_active=True, profile__role="admin")
    sent = 0
    for user in targets:
        if SystemMessage.objects.filter(user=user, category="system",
                                        content__startswith=marker).exists():
            continue
        lines = "\n".join(
            f"· {card.vehicle.plate_no} {card.get_card_type_display()} "
            f"{card.end_date:%m-%d} 到期（剩 {card.days_left} 天）" for card in cards[:30]
        )
        content = (f"{marker}共 {len(cards)} 张卡将在 {days} 天内到期：\n{lines}\n"
                   f"请到「卡管理」批量续费或延期。")
        SystemMessage.objects.create(user=user, sender=request.user, from_admin=True,
                                     category="system", content=content)
        sent += 1
    log_action(request, "推送卡到期提醒", f"{len(cards)} 张", f"通知管理员 {sent} 人")
    return ok({"count": len(cards), "notified": sent,
               "message": f"已提醒 {sent} 位管理员，共 {len(cards)} 张卡临期"})