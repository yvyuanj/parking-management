"""数据看板：核心指标 + ECharts 图表数据 + 某日流水明细。"""
from datetime import datetime, timedelta

from django.conf import settings
from django.db.models import Count, Q, Sum
from django.db.models.functions import ExtractHour, TruncDate
from django.shortcuts import render

from parking.models import (Anomaly, BillingRule, MonthlyCard, ParkingLot, ParkingRecord,
                            Vehicle)
from parking.services import now, scan_overtime
from utils.response import fail, ok

PAID_STATUSES = ["paid"]


def dashboard_page(request):
    scan_overtime()          # 每次打开看板刷新超时异常，保证台账不遗漏
    return render(request, "dashboard.html", {"active": "dashboard"})


def _overview():
    """一次聚合出全部记录相关指标，避免 8 条 count 查询。"""
    today = now().date()
    lot = ParkingLot.objects.first()
    total_spaces = lot.total_spaces if lot else 0

    agg = ParkingRecord.objects.aggregate(
        occupied=Count("id", filter=Q(exit_time__isnull=True)),
        today_entry=Count("id", filter=Q(entry_time__date=today)),
        today_exit=Count("id", filter=Q(exit_time__date=today)),
        today_free=Count("id", filter=Q(exit_time__date=today, status="free")),
        today_monthly=Count("id", filter=Q(exit_time__date=today, status="monthly")),
        today_income=Sum("amount", filter=Q(exit_time__date=today, status__in=PAID_STATUSES)),
    )
    occupied = agg["occupied"] or 0
    income = agg["today_income"] or 0
    return {
        "today_entry": agg["today_entry"] or 0,
        "today_exit": agg["today_exit"] or 0,
        "occupied": occupied,
        "total_spaces": total_spaces,
        "free_spaces": max(total_spaces - occupied, 0),
        "occupancy_rate": round(occupied / total_spaces * 100, 1) if total_spaces else 0,
        "today_income": float(income),
        "today_free": agg["today_free"] or 0,
        "today_monthly": agg["today_monthly"] or 0,
        "pending_anomaly": Anomaly.objects.filter(handled=False).count(),
        "vehicle_total": Vehicle.objects.count(),
        "expiring_cards": MonthlyCard.objects.filter(
            status="active", end_date__gte=today,
            end_date__lte=today + timedelta(days=settings.EXPIRING_DAYS)).count(),
        "unpaid_count": ParkingRecord.objects.filter(status=ParkingRecord.STATUS_UNPAID).count(),
        "unpaid_amount": float(ParkingRecord.objects.filter(
            status=ParkingRecord.STATUS_UNPAID).aggregate(t=Sum("amount"))["t"] or 0),
        "rule_name": BillingRule.get_active().describe(),
    }


def _income_trend(days=7):
    today = now().date()
    start = today - timedelta(days=days - 1)
    rows = (ParkingRecord.objects
            .filter(exit_time__date__gte=start, status__in=PAID_STATUSES)
            .annotate(day=TruncDate("exit_time"))
            .values("day")
            .annotate(total=Sum("amount"), count=Count("id")))
    mapping = {row["day"]: (float(row["total"] or 0), row["count"]) for row in rows}
    labels, income, counts = [], [], []
    for offset in range(days):
        day = start + timedelta(days=offset)
        labels.append(day.strftime("%m-%d"))
        amount, count = mapping.get(day, (0.0, 0))
        income.append(round(amount, 2))
        counts.append(count)
    return {"dates": labels, "income": income, "counts": counts}


def _vehicle_type_distribution():
    rows = (ParkingRecord.objects.filter(exit_time__isnull=False)
            .values("vehicle__vehicle_type").annotate(count=Count("id")).order_by("-count"))
    labels_map = dict(Vehicle.TYPE_CHOICES)
    data = []
    for row in rows:
        label = labels_map.get(row["vehicle__vehicle_type"], "未建档车辆")
        data.append({"name": label, "value": row["count"]})
    if not data:
        data = [{"name": "暂无数据", "value": 0}]
    return data


def _hour_distribution(day=None):
    day = day or now().date()
    rows = (ParkingRecord.objects.filter(entry_time__date=day)
            .annotate(hour=ExtractHour("entry_time")).values("hour")
            .annotate(count=Count("id")))
    mapping = {row["hour"]: row["count"] for row in rows}
    return {"hours": [f"{h:02d}:00" for h in range(24)],
            "counts": [mapping.get(h, 0) for h in range(24)]}


def api_stats(request):
    return ok({
        "overview": _overview(),
        "income_trend": _income_trend(7),
        "vehicle_type": _vehicle_type_distribution(),
        "hour_distribution": _hour_distribution(),
    })


def api_day_detail(request):
    raw = request.GET.get("date") or now().strftime("%Y-%m-%d")
    try:
        day = datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return fail("日期格式不正确")
    qs = (ParkingRecord.objects.filter(exit_time__date=day)
          .select_related("vehicle").order_by("-exit_time"))
    results = [{
        "id": item.id,
        "plate_no": item.plate_no,
        "owner_name": item.vehicle.owner_name if item.vehicle else "",
        "entry_time": item.entry_time.strftime("%m-%d %H:%M"),
        "exit_time": item.exit_time.strftime("%m-%d %H:%M") if item.exit_time else "",
        "duration_text": item.duration_text(),
        "amount": str(item.amount),
        "status_display": item.get_status_display(),
    } for item in qs[:200]]
    total = qs.aggregate(total=Sum("amount"))["total"] or 0
    return ok({"date": raw, "results": results, "total": float(total), "count": qs.count()})