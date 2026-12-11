"""业务服务层：进场、出场、异常生成等核心流程。

视图只做参数解析与响应包装，判定与计费逻辑集中在这里，
计费公式再下沉到 utils.billing（纯函数），保证规则不散落在视图中。
"""
import logging
import math
from contextlib import contextmanager
from datetime import datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone

from utils.billing import calculate
from utils.plate import save_capture

from .models import (Anomaly, BillingRule, MonthlyCard, OperationLog, ParkingLot,
                     ParkingRecord, ParkingSpace, RecordDayFee, Vehicle, log_action)

logger = logging.getLogger(__name__)


class BusinessError(Exception):
    """业务异常：携带错误码与可展示信息，视图统一转 status=false。"""

    def __init__(self, message, code="BUSINESS_ERROR", data=None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.data = data or {}


def now():
    """统一取本地当前时间（USE_TZ=False，返回 naive 本地时间）。"""
    return timezone.now()


def get_lot():
    return ParkingLot.objects.first()


@contextmanager
def plate_lock(plate_no: str, timeout: int = 5):
    """按车牌加数据库级互斥锁，避免同一辆车并发请求建出两条在场记录。

    MySQL 用 GET_LOCK（连接级、跨进程有效）；SQLite 只用于测试，降级为无锁。
    """
    if connection.vendor != "mysql":
        yield
        return

    key = f"parking:entry:{plate_no}"[:64]
    with connection.cursor() as cursor:
        cursor.execute("SELECT GET_LOCK(%s, %s)", [key, timeout])
        acquired = cursor.fetchone()[0]
    if acquired != 1:
        raise BusinessError("当前车辆正在处理中，请稍后重试", code="LOCK_TIMEOUT")
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT RELEASE_LOCK(%s)", [key])


def record_anomaly(plate_no, anomaly_type, description, record=None,
                   window_minutes=None, **extra):
    """写异常台账（带合并）：同车牌+同类型+未处理，在窗口内只保留一条并累计次数。

    避免收费员反复操作时把台账刷屏。
    """
    window = window_minutes if window_minutes is not None \
        else int(getattr(settings, "ANOMALY_MERGE_MINUTES", 10))
    since = now() - timedelta(minutes=window)
    existing = (Anomaly.objects
                .filter(plate_no=plate_no, anomaly_type=anomaly_type,
                        handled=False, created_at__gte=since)
                .order_by("-id").first())
    if existing:
        existing.repeat_count = (existing.repeat_count or 1) + 1
        existing.description = description[:255]
        if record is not None and existing.record_id is None:
            existing.record = record
        existing.save(update_fields=["repeat_count", "description", "record"])
        return existing

    return Anomaly.objects.create(
        record=record, plate_no=plate_no, anomaly_type=anomaly_type,
        description=description[:255], repeat_count=1, **extra
    )


class _LotFull(Exception):
    """内部信号：车位已满（在事务内抛出，事务外写异常台账）。"""

    def __init__(self, occupied, total):
        super().__init__("车位已满")
        self.occupied = occupied
        self.total = total


def _pick_free_space(lot):
    """取一个空闲车位并标记占用。

    必须在事务内调用；MySQL 下用 SELECT ... FOR UPDATE SKIP LOCKED，
    并发进场不会抢到同一个车位。
    """
    if not lot:
        return None
    qs = ParkingSpace.objects.filter(lot=lot, status="free")
    if connection.vendor == "mysql":
        qs = qs.select_for_update(skip_locked=True)
    space = qs.order_by("code").first()
    if space:
        space.status = "used"
        space.save(update_fields=["status"])
    return space


def _release_space(record):
    """出场释放车位，只释放确实属于本条记录的车位。"""
    space = record.space
    if space and space.current_record_id in (None, record.id):
        space.status = "free"
        space.current_record = None
        space.save(update_fields=["status", "current_record"])


def _save_image(image_bytes, prefix):
    """把抓拍字节流写入 ImageField，返回文件名。"""
    if not image_bytes:
        return None
    import uuid

    from django.core.files.base import ContentFile

    name = f"{prefix}-{uuid.uuid4().hex}.jpg"
    return ContentFile(image_bytes, name=name)


def find_open_record(plate_no):
    return ParkingRecord.objects.filter(plate_no=plate_no, exit_time__isnull=True) \
        .order_by("-entry_time").first()


def _apply_daily_cap(plate_no, segments, daily_cap, exclude_record=None):
    """同一车牌同一自然日累计封顶。

    segments 来自 utils.billing.calculate()，每个元素带 day / minutes / fee。
    逐日取"封顶 - 当天已计费金额"作为本次该日可收上限，超出部分直接截断。

    返回 (实收合计, 截断说明, 分日台账行)
    """
    if not segments:
        return Decimal("0.00"), "", []

    days = [seg.day for seg in segments]
    used_qs = RecordDayFee.objects.filter(
        plate_no=plate_no, day__in=days,
        record__status__in=[ParkingRecord.STATUS_PAID, ParkingRecord.STATUS_UNPAID],
    )
    if exclude_record is not None:
        used_qs = used_qs.exclude(record_id=exclude_record.pk)
    used = {
        row["day"]: Decimal(str(row["total"] or 0))
        for row in used_qs.values("day").annotate(total=Sum("amount"))
    }

    cap = Decimal(str(daily_cap))
    total = Decimal("0.00")
    rows, notes = [], []
    for seg in segments:
        already = used.get(seg.day, Decimal("0.00"))
        remain = cap - already
        if remain < 0:
            remain = Decimal("0.00")
        fee = min(Decimal(str(seg.fee)), remain)
        if fee < Decimal(str(seg.fee)):
            notes.append(
                f"{seg.day:%m-%d} 当日累计已收 {already:.2f} 元，本次该日按封顶只收 {fee:.2f} 元"
            )
        used[seg.day] = already + fee
        total += fee
        rows.append({"day": seg.day, "minutes": seg.minutes, "amount": fee})

    note = ("；" + "；".join(notes)) if notes else ""
    return total, note, rows


def _attach_vehicle(plate_no):
    return Vehicle.objects.filter(plate_no=plate_no).first()


def _mark_low_confidence(record, confidence, stage):
    threshold = float(settings.PLATE.get("MIN_CONFIDENCE", 0.7))
    if confidence is None or confidence >= threshold:
        return
    record_anomaly(
        record.plate_no, "low_confidence",
        f"{stage}识别置信度 {confidence:.2f} 低于阈值 {threshold:.2f}，已人工确认",
        record=record,
    )


def entry(plate_no, image_bytes=None, confidence=None, source="auto", operator=None,
          request=None):
    """车辆入场。

    并发控制：
    1. plate_lock 保证同一车牌同时只有一个进场流程（跨进程）；
    2. 事务内锁车场行做容量判断，避免超卖；
    3. 车位用 SKIP LOCKED 取空闲，避免两个请求抢同一车位。
    """
    plate_no = (plate_no or "").strip().upper()
    if not plate_no:
        raise BusinessError("车牌号为空，无法进场", code="EMPTY_PLATE")

    lot = ParkingLot.objects.first()

    with plate_lock(plate_no):
        current = find_open_record(plate_no)

        if current:
            window = int(getattr(settings, "ENTRY_IDEMPOTENT_SECONDS", 60))
            if current.entry_time and (now() - current.entry_time).total_seconds() <= window:
                # 60 秒内的重复请求视为同一次抓拍的幂等重试，不重复建单
                return {"record": current, "idempotent": True,
                        "message": f"{plate_no} 已在 {current.entry_time:%H:%M:%S} 进场，本次请求已忽略"}

            record_anomaly(
                plate_no, "duplicate",
                f"车辆已于 {current.entry_time:%Y-%m-%d %H:%M:%S} 进场且尚未出场，再次触发入场识别",
                record=current,
            )
            raise BusinessError(
                f"{plate_no} 已在场（{current.entry_time:%m-%d %H:%M} 入场），本次记为重复入场异常",
                code="DUPLICATE_ENTRY", data={"record_id": current.id},
            )

        vehicle = _attach_vehicle(plate_no)
        if vehicle and vehicle.is_blacklisted:
            record_anomaly(
                plate_no, "blacklist",
                f"{plate_no} 在黑名单中（{vehicle.blacklist_reason or '欠费/违规'}），拒绝入场",
            )
            raise BusinessError(f"{plate_no} 已被列入黑名单，禁止入场，请联系管理员",
                                code="BLACKLISTED")
        if vehicle and vehicle.status == "disabled":
            raise BusinessError(f"{plate_no} 档案已停用，请联系管理员", code="VEHICLE_DISABLED")

        try:
            with transaction.atomic():
                locked_lot = (ParkingLot.objects.select_for_update().filter(pk=lot.pk).first()
                              if lot else None)
                if locked_lot and locked_lot.total_spaces:
                    occupied = ParkingRecord.objects.filter(exit_time__isnull=True).count()
                    if occupied >= locked_lot.total_spaces:
                        raise _LotFull(occupied, locked_lot.total_spaces)

                space = _pick_free_space(locked_lot)
                record = ParkingRecord.objects.create(
                    plate_no=plate_no,
                    vehicle=vehicle,
                    lot=locked_lot,
                    entry_time=now(),
                    status=ParkingRecord.STATUS_IN,
                    entry_image=_save_image(image_bytes, "entry"),
                    entry_confidence=confidence,
                    entry_source="manual" if source == "manual" else "auto",
                    operator=operator,
                    space=space,
                )
                if space:
                    ParkingSpace.objects.filter(pk=space.pk).update(current_record=record)
        except _LotFull as exc:
            record_anomaly(
                plate_no, "full",
                f"车位已满（{exc.occupied}/{exc.total}），拒绝 {plate_no} 入场",
            )
            raise BusinessError(f"车位已满（{exc.occupied}/{exc.total}），禁止入场",
                                code="LOT_FULL") from exc

    _mark_low_confidence(record, confidence, "入场")
    if request is not None:
        log_action(request, "车辆入场", plate_no, f"记录 #{record.id}，来源 {record.get_entry_source_display()}")
    return {"record": record, "idempotent": False,
            "message": f"{plate_no} 进场成功"}


def exit_vehicle(plate_no, image_bytes=None, confidence=None, source="auto", operator=None,
                 entry_time_override=None, request=None, allow_unpaid=False):
    """车辆出场并结算。

    - 无入场记录时若提供 entry_time_override（补录入场时间），则直接补单并结算；
    - allow_unpaid=True 时允许"欠费放行"：照常出场，账单记为欠费，车辆自动进黑名单。
    """
    plate_no = (plate_no or "").strip().upper()
    if not plate_no:
        raise BusinessError("车牌号为空，无法出场", code="EMPTY_PLATE")

    exit_time = now()
    record = find_open_record(plate_no)
    manual_supplement = False

    if record is None:
        if entry_time_override:
            if entry_time_override >= exit_time:
                raise BusinessError("补录的入场时间必须早于当前时间", code="INVALID_ENTRY_TIME")
            max_back = int(getattr(settings, "MAX_BACKFILL_DAYS", 7))
            earliest = exit_time - timedelta(days=max_back)
            if entry_time_override < earliest:
                raise BusinessError(
                    f"补录的入场时间不能早于 {max_back} 天前（最早 {earliest:%Y-%m-%d %H:%M}）",
                    code="INVALID_ENTRY_TIME",
                )
            vehicle = _attach_vehicle(plate_no)
            with transaction.atomic():
                record = ParkingRecord.objects.create(
                    plate_no=plate_no, vehicle=vehicle, lot=get_lot(),
                    entry_time=entry_time_override, status=ParkingRecord.STATUS_IN,
                    entry_source="manual", operator=operator,
                    remark="出场时无入场记录，人工补录",
                )
            manual_supplement = True
            record_anomaly(
                plate_no, "no_entry",
                f"出场时未找到入场记录，已补录入场时间 {entry_time_override:%Y-%m-%d %H:%M}",
                record=record, handled=True, handler=operator, handled_at=now(),
                handle_note="已人工补录入场时间并结算",
            )
            if request is not None:
                log_action(request, "补录入场", plate_no,
                           f"补录时间 {entry_time_override:%Y-%m-%d %H:%M:%S}，记录 #{record.id}")
        else:
            record_anomaly(
                plate_no, "no_entry",
                f"{plate_no} 于 {exit_time:%Y-%m-%d %H:%M:%S} 出场，但无入场记录",
            )
            raise BusinessError(
                f"{plate_no} 无入场记录，请补录入场时间后结算",
                code="NO_ENTRY",
                data={"plate_no": plate_no, "server_time": exit_time.strftime("%Y-%m-%dT%H:%M")},
            )

    if record.exit_time:
        raise BusinessError(f"{plate_no} 本次停车已结算，请勿重复出场", code="ALREADY_EXITED",
                            data={"record_id": record.id})

    vehicle = record.vehicle or _attach_vehicle(plate_no)
    card = vehicle.valid_card(exit_time) if vehicle else None
    rule_model = None
    day_rows = []

    if vehicle and vehicle.is_free_vehicle:
        # 免费用车优先级最高：校长、视察领导等，0 元但保留完整记录
        duration = int(math.ceil((exit_time - record.entry_time).total_seconds() / 60))
        calc = {
            "amount": Decimal("0.00"),
            "duration_minutes": duration,
            "detail": f"免费用车（{vehicle.get_free_type_display()}）"
                      f"{'：' + vehicle.free_reason if vehicle.free_reason else ''}",
        }
        status = ParkingRecord.STATUS_FREE
    elif card:
        # 与临停计费保持同一口径：不足 1 分钟按 1 分钟
        duration = int(math.ceil((exit_time - record.entry_time).total_seconds() / 60))
        calc = {
            "amount": Decimal("0.00"),
            "duration_minutes": duration,
            "detail": f"{(card.get_card_type_display())}车辆（{card.start_date:%Y-%m-%d} 至 "
                      f"{card.end_date:%Y-%m-%d}），免收停车费",
        }
        status = ParkingRecord.STATUS_MONTHLY
    else:
        # 按入场时间锁定规则版本：改价后，历史在场记录仍按旧规则结算
        rule_model = BillingRule.get_model_for(record.entry_time)
        fee_rule = BillingRule._to_fee_rule(rule_model) if rule_model else BillingRule.get_active()
        try:
            calc = calculate(record.entry_time, exit_time, fee_rule)
        except ValueError as exc:
            raise BusinessError(str(exc), code="BILLING_ERROR") from exc

        # 当日累计封顶：同一车牌同一天多次进出，总额不超过日封顶
        capped, cap_note, day_rows = _apply_daily_cap(
            plate_no, calc["segments"], fee_rule.daily_cap, exclude_record=record)
        if cap_note:
            calc["amount"] = capped
            calc["detail"] = f"{calc['detail']}{cap_note}"
        status = ParkingRecord.STATUS_FREE if calc["amount"] == 0 else ParkingRecord.STATUS_PAID

    if allow_unpaid and calc["amount"] > 0:
        status = ParkingRecord.STATUS_UNPAID

    rule_name = ""
    if rule_model is not None:
        rule_name = f"{rule_model.name} {rule_model.version}".strip()

    with transaction.atomic():
        record.exit_time = exit_time
        record.duration_minutes = calc["duration_minutes"]
        record.amount = calc["amount"]
        record.billing_detail = calc["detail"]
        record.status = status
        record.rule = rule_model
        record.rule_name = rule_name
        record.exit_image = _save_image(image_bytes, "exit")
        record.exit_confidence = confidence
        record.exit_source = "manual" if source == "manual" else "auto"
        record.exit_operator = operator
        record.save()
        _release_space(record)

        if day_rows:
            RecordDayFee.objects.filter(record=record).delete()
            RecordDayFee.objects.bulk_create([
                RecordDayFee(record=record, plate_no=plate_no, day=row["day"],
                             minutes=row["minutes"], amount=row["amount"])
                for row in day_rows
            ], ignore_conflicts=True)

    if status == ParkingRecord.STATUS_UNPAID:
        blacklist_vehicle(plate_no, f"欠费 {record.amount} 元（记录 #{record.id}）")
        record_anomaly(
            plate_no, "unpaid",
            f"{plate_no} 欠费放行，应收 {record.amount} 元，已加入黑名单",
            record=record,
        )

    _mark_low_confidence(record, confidence, "出场")

    if request is not None:
        log_action(request, "车辆出场", plate_no,
                   f"记录 #{record.id}，金额 {record.amount} 元，状态 {record.get_status_display()}"
                   f"{'，规则 ' + rule_name if rule_name else ''}"
                   f"{'（人工补录）' if manual_supplement else ''}"
                   f"{'（欠费放行）' if status == ParkingRecord.STATUS_UNPAID else ''}")

    return {
        "record": record,
        "amount": str(record.amount),
        "duration_minutes": record.duration_minutes,
        "billing_detail": record.billing_detail,
        "status": record.status,
        "status_display": record.get_status_display(),
        "manual_supplement": manual_supplement,
        "rule_name": rule_name,
        "unpaid": status == ParkingRecord.STATUS_UNPAID,
        "message": (f"{plate_no} 欠费放行，登记欠费 {record.amount} 元"
                    if status == ParkingRecord.STATUS_UNPAID
                    else f"{plate_no} 出场结算完成，应收 {record.amount} 元"),
    }


def blacklist_vehicle(plate_or_vehicle, reason: str):
    """把车辆加入黑名单；没有档案时自动建一条欠费车辆档案。"""
    vehicle = (plate_or_vehicle if isinstance(plate_or_vehicle, Vehicle)
               else _attach_vehicle(plate_or_vehicle))
    if vehicle is None:
        plate = str(plate_or_vehicle).strip().upper()
        vehicle = Vehicle.objects.create(
            plate_no=plate, owner_name="欠费车辆", phone="",
            is_blacklisted=True, blacklist_reason=reason[:200],
        )
    else:
        vehicle.is_blacklisted = True
        vehicle.blacklist_reason = reason[:200]
        vehicle.save(update_fields=["is_blacklisted", "blacklist_reason", "updated_at"])
    return vehicle


def settle_arrears(record, operator=None, request=None, note="已补缴"):
    """欠费补缴：记录转为已收费，若该车没有其他欠费则自动解除黑名单。"""
    if record.status != ParkingRecord.STATUS_UNPAID:
        raise BusinessError("该记录不是欠费状态", code="NOT_ARREARS")
    with transaction.atomic():
        record.status = ParkingRecord.STATUS_PAID
        record.remark = f"{record.remark} 补缴：{note}".strip()
        record.exit_operator = operator or record.exit_operator
        record.save(update_fields=["status", "remark", "exit_operator", "updated_at"])

        vehicle = record.vehicle or _attach_vehicle(record.plate_no)
        if vehicle:
            still = ParkingRecord.objects.filter(
                plate_no=record.plate_no, status=ParkingRecord.STATUS_UNPAID).exclude(
                pk=record.pk).exists()
            if not still and vehicle.is_blacklisted:
                vehicle.is_blacklisted = False
                vehicle.blacklist_reason = f"欠费已补缴（记录 #{record.id}）"
                vehicle.save(update_fields=["is_blacklisted", "blacklist_reason", "updated_at"])
    if request is not None:
        log_action(request, "欠费补缴", record.plate_no,
                   f"记录 #{record.id}，金额 {record.amount} 元，{note}")
    return record


# ---------------------------------------------------------------- 月卡续费 / 延期
CARD_DAYS = {"week": 7, "month": 30, "quarter": 90, "year": 365}


def renew_cards(card_ids, days=None, card_type=None, amount=None, operator=None, request=None):
    """批量续费：在原到期日之后接续一段新周期，生成新卡记录。"""
    cards = list(MonthlyCard.objects.filter(pk__in=card_ids).select_related("vehicle"))
    if not cards:
        raise BusinessError("没有可续费的卡", code="NO_CARDS")

    today = now().date()
    created = []
    for card in cards:
        kind = card_type or card.card_type
        length = int(days) if days else CARD_DAYS.get(kind, 30)
        if length <= 0:
            raise BusinessError("续费天数必须大于 0", code="INVALID_DAYS")
        start = max(card.end_date + timedelta(days=1), today)
        end = start + timedelta(days=length - 1)
        new_card = MonthlyCard.objects.create(
            vehicle=card.vehicle, card_type=kind, start_date=start, end_date=end,
            amount=amount if amount is not None else card.amount,
            status="active", remark=f"续费（原卡 #{card.id}）",
        )
        created.append(new_card)

    if request is not None:
        log_action(request, "批量续费卡", f"{len(created)} 张",
                   f"{created[0].start_date}~{created[-1].end_date}")
    return created


def extend_cards(card_ids, days, operator=None, request=None):
    """批量延期：在原到期日（已过期为今天）基础上顺延 N 天。"""
    days = int(days or 0)
    if days <= 0:
        raise BusinessError("延期天数必须大于 0", code="INVALID_DAYS")
    cards = list(MonthlyCard.objects.filter(pk__in=card_ids).select_related("vehicle"))
    if not cards:
        raise BusinessError("没有可延期的卡", code="NO_CARDS")

    today = now().date()
    for card in cards:
        base = card.end_date if card.end_date >= today else today - timedelta(days=1)
        card.end_date = base + timedelta(days=days)
        card.save(update_fields=["end_date", "updated_at"])
    if request is not None:
        log_action(request, "批量延期卡", f"{len(cards)} 张", f"每张 +{days} 天")
    return cards


# ---------------------------------------------------------------- 记录纠错 / 合并
def correct_plate(record, new_plate, operator=None, request=None):
    """把录错车牌的记录改成正确车牌；若该车已有在场记录则合并成一条。

    返回 (record, merged)：merged=True 表示发生了数据合并。
    """
    new_plate = (new_plate or "").strip().upper()
    if not new_plate:
        raise BusinessError("请填写正确的车牌号", code="EMPTY_PLATE")
    if new_plate == record.plate_no:
        raise BusinessError("新旧车牌相同，无需纠正", code="SAME_PLATE")

    target = (ParkingRecord.objects.filter(plate_no=new_plate, exit_time__isnull=True)
              .exclude(pk=record.pk).order_by("-entry_time").first())
    merged = False

    with transaction.atomic():
        if target is None:
            record.plate_no = new_plate
            record.vehicle = _attach_vehicle(new_plate)
            record.save(update_fields=["plate_no", "vehicle", "updated_at"])
            # 车牌改了，分日台账跟着改，否则当日累计封顶会算到错误车牌上
            RecordDayFee.objects.filter(record=record).update(plate_no=new_plate)
        else:
            merged = True
            entry_time = min(record.entry_time, target.entry_time)
            exits = [item for item in (record.exit_time, target.exit_time) if item]
            exit_time = max(exits) if (record.exit_time and target.exit_time) else None

            record.entry_image = target.entry_image or record.entry_image
            record.exit_image = target.exit_image or record.exit_image
            if exit_time:
                rule_model = BillingRule.get_model_for(entry_time)
                fee_rule = (BillingRule._to_fee_rule(rule_model) if rule_model
                            else BillingRule.get_active())
                calc = calculate(entry_time, exit_time, fee_rule)
                record.entry_time = entry_time
                record.exit_time = exit_time
                record.duration_minutes = calc["duration_minutes"]
                record.amount = calc["amount"]
                record.billing_detail = calc["detail"]
                record.status = (ParkingRecord.STATUS_FREE if calc["amount"] == 0
                                 else ParkingRecord.STATUS_PAID)
                record.rule = rule_model
                record.rule_name = (f"{rule_model.name} {rule_model.version}".strip()
                                    if rule_model else "")
            else:
                record.entry_time = entry_time
                record.exit_time = None
                record.duration_minutes = 0
                record.amount = Decimal("0.00")
                record.billing_detail = ""
                record.status = ParkingRecord.STATUS_IN
            record.plate_no = new_plate
            record.vehicle = target.vehicle or _attach_vehicle(new_plate)
            record.exit_operator = target.exit_operator or record.exit_operator
            record.save()

            Anomaly.objects.filter(record=target).update(record=record)
            target.delete()

            # 合并后金额重算，分日台账同步重建
            RecordDayFee.objects.filter(record=record).delete()
            if record.exit_time:
                rule_model = record.rule
                fee_rule = (BillingRule._to_fee_rule(rule_model) if rule_model
                            else BillingRule.get_active())
                calc2 = calculate(record.entry_time, record.exit_time, fee_rule)
                capped, cap_note, rows = _apply_daily_cap(
                    new_plate, calc2["segments"], fee_rule.daily_cap,
                    exclude_record=record)
                record.amount = capped if cap_note else calc2["amount"]
                record.billing_detail = f"{calc2['detail']}{cap_note}"
                record.status = (ParkingRecord.STATUS_FREE if record.amount == 0
                                 else ParkingRecord.STATUS_PAID)
                record.save(update_fields=["amount", "billing_detail", "status", "updated_at"])
                RecordDayFee.objects.bulk_create([
                    RecordDayFee(record=record, plate_no=new_plate, day=row["day"],
                                 minutes=row["minutes"], amount=row["amount"])
                    for row in rows
                ], ignore_conflicts=True)

    if request is not None:
        log_action(request, "车牌纠错", f"{record.pk}",
                   f"{'合并' if merged else '修改'}为 {new_plate}")
    return record, merged


def scan_overtime(limit_hours=None):
    """扫描超时未出场车辆并写入异常台账。

    幂等且只查一次：用 NOT EXISTS 排除已登记过的记录，避免逐条 exists()。
    """
    limit_hours = limit_hours or int(getattr(settings, "OVERTIME_HOURS", 24))
    deadline = now() - timedelta(hours=limit_hours)

    from django.db.models import Exists, OuterRef

    registered = Anomaly.objects.filter(record=OuterRef("pk"), anomaly_type="overtime")
    records = (ParkingRecord.objects
               .filter(exit_time__isnull=True, entry_time__lt=deadline)
               .exclude(Exists(registered)))
    pending = list(records)
    if not pending:
        return 0
    Anomaly.objects.bulk_create([
        Anomaly(record=record, plate_no=record.plate_no, anomaly_type="overtime",
                description=(f"入场 {record.entry_time:%Y-%m-%d %H:%M}，"
                             f"已超过 {limit_hours} 小时未出场")[:255])
        for record in pending
    ])
    return len(pending)