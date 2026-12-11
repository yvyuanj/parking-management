"""业务数据模型：车辆、月卡、停车记录、规则、车场、异常、日志、车位。"""
from datetime import datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from utils.billing import BillingRule as FeeRule


class Vehicle(models.Model):
    """车辆档案。"""

    TYPE_SMALL = "small"
    TYPE_MIDDLE = "middle"
    TYPE_LARGE = "large"
    TYPE_NEW_ENERGY = "new_energy"
    TYPE_CHOICES = [
        (TYPE_SMALL, "小型车"),
        (TYPE_MIDDLE, "中型车"),
        (TYPE_LARGE, "大型车"),
        (TYPE_NEW_ENERGY, "新能源车"),
    ]
    STATUS_CHOICES = [("active", "正常"), ("disabled", "停用")]
    FREE_TYPE_CHOICES = [
        ("none", "不免费"),
        ("principal", "校长"),
        ("leader", "领导视察"),
        ("staff", "教职工"),
        ("other", "其他免费"),
    ]

    plate_no = models.CharField("车牌号", max_length=16, unique=True, db_index=True)
    owner_name = models.CharField("车主", max_length=32)
    phone = models.CharField("手机号", max_length=11)
    vehicle_type = models.CharField("车型", max_length=16, choices=TYPE_CHOICES, default=TYPE_SMALL)
    photo = models.ImageField("车辆照片", upload_to="vehicle/%Y%m/", blank=True, null=True)
    photo_thumb = models.ImageField("照片缩略图", upload_to="vehicle/thumb/%Y%m/",
                                    blank=True, null=True)
    status = models.CharField("状态", max_length=10, choices=STATUS_CHOICES, default="active")
    # 黑白名单：欠费逃费会自动进入黑名单，入场直接拦截
    is_blacklisted = models.BooleanField("黑名单", default=False)
    blacklist_reason = models.CharField("加入黑名单原因", max_length=200, blank=True, default="")
    # 免费用车：校长、视察领导等，出场 0 元但留痕
    free_type = models.CharField("免费类型", max_length=16, choices=FREE_TYPE_CHOICES,
                                 default="none")
    free_reason = models.CharField("免费说明", max_length=200, blank=True, default="")
    remark = models.CharField("备注", max_length=200, blank=True, default="")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "车辆档案"
        verbose_name_plural = "车辆档案"
        ordering = ["-id"]

    def __str__(self):
        return self.plate_no

    def has_valid_card(self, at=None) -> bool:
        """指定时刻是否持有有效月卡。"""
        at = at or timezone.now()
        day = at.date() if isinstance(at, datetime) else at
        return self.cards.filter(
            status="active", start_date__lte=day, end_date__gte=day
        ).exists()

    def valid_card(self, at=None):
        at = at or timezone.now()
        day = at.date() if isinstance(at, datetime) else at
        return self.cards.filter(
            status="active", start_date__lte=day, end_date__gte=day
        ).order_by("-end_date").first()

    @property
    def is_free_vehicle(self) -> bool:
        return self.free_type not in ("", "none")

    @property
    def free_type_display(self) -> str:
        return self.get_free_type_display() if self.is_free_vehicle else ""


class MonthlyCard(models.Model):
    """月卡 / 周卡 / 季卡 / 年卡。"""

    CARD_TYPES = [
        ("week", "周卡"),
        ("month", "月卡"),
        ("quarter", "季卡"),
        ("year", "年卡"),
        ("custom", "自定义"),
    ]
    STATUS_CHOICES = [("active", "生效中"), ("void", "已作废")]
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name="cards",
                                verbose_name="车辆")
    card_type = models.CharField("卡类型", max_length=10, choices=CARD_TYPES, default="month")
    start_date = models.DateField("生效日期")
    end_date = models.DateField("到期日期")
    amount = models.DecimalField("金额(元)", max_digits=8, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField("状态", max_length=10, choices=STATUS_CHOICES, default="active")
    remark = models.CharField("备注", max_length=200, blank=True, default="")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "月卡"
        verbose_name_plural = "月卡"
        ordering = ["-id"]

    def __str__(self):
        return f"{self.vehicle.plate_no} {self.start_date}~{self.end_date}"

    def clean(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "到期日期不能早于生效日期"})

    def is_valid(self, day=None) -> bool:
        day = day or timezone.now().date()
        return self.status == "active" and self.start_date <= day <= self.end_date

    @property
    def display_status(self) -> str:
        """列表展示用状态：生效中 / 已过期 / 已作废。"""
        if self.status == "void":
            return "已作废"
        today = timezone.now().date()
        if self.end_date < today:
            return "已过期"
        if self.start_date > today:
            return "未生效"
        return "生效中"

    @property
    def days_left(self) -> int:
        return (self.end_date - timezone.now().date()).days


class ParkingLot(models.Model):
    """车场。"""

    name = models.CharField("车场名称", max_length=64)
    total_spaces = models.PositiveIntegerField("总车位", default=0)
    address = models.CharField("地址", max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "停车场"
        verbose_name_plural = "停车场"

    def __str__(self):
        return self.name

    def occupied_count(self) -> int:
        return ParkingRecord.objects.filter(exit_time__isnull=True).count()

    def free_count(self) -> int:
        return max(self.total_spaces - self.occupied_count(), 0)


class ParkingSpace(models.Model):
    """车位（扩展功能：车位级管理）。"""

    STATUS_CHOICES = [("free", "空闲"), ("used", "占用"), ("repair", "维修")]

    lot = models.ForeignKey(ParkingLot, on_delete=models.CASCADE, related_name="spaces",
                            verbose_name="所属车场")
    code = models.CharField("车位编号", max_length=16)
    status = models.CharField("状态", max_length=10, choices=STATUS_CHOICES, default="free")
    current_record = models.ForeignKey("ParkingRecord", on_delete=models.SET_NULL, null=True,
                                       blank=True, related_name="+", verbose_name="当前记录")

    class Meta:
        verbose_name = "车位"
        verbose_name_plural = "车位"
        unique_together = ("lot", "code")
        ordering = ["code"]

    def __str__(self):
        return self.code


class BillingRule(models.Model):
    """计费规则（可维护多条，只有一条启用）。"""

    name = models.CharField("规则名称", max_length=64, default="默认规则")
    free_minutes = models.PositiveIntegerField("免费时长(分钟)", default=15)
    first_period_minutes = models.PositiveIntegerField("首段时长(分钟)", default=60)
    first_period_price = models.DecimalField("首段价格(元)", max_digits=8, decimal_places=2,
                                             default=Decimal("5.00"))
    unit_minutes = models.PositiveIntegerField("计费单位(分钟)", default=15)
    unit_price_per_hour = models.DecimalField("后续单价(元/小时)", max_digits=8, decimal_places=2,
                                              default=Decimal("2.00"))
    daily_cap = models.DecimalField("单日封顶(元)", max_digits=8, decimal_places=2,
                                    default=Decimal("30.00"))
    is_active = models.BooleanField("是否启用", default=True)
    # 版本化：每条规则带生效时间，改价时新增一条，历史账单仍指向旧规则
    version = models.CharField("版本号", max_length=32, blank=True, default="")
    effective_from = models.DateTimeField("生效时间", default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "计费规则"
        verbose_name_plural = "计费规则"
        ordering = ["-is_active", "-id"]

    def __str__(self):
        return f"{self.name}{'（启用）' if self.is_active else ''}"

    @classmethod
    def get_active(cls) -> FeeRule:
        """当前生效规则（列表展示、默认引用用）。"""
        obj = cls.objects.filter(is_active=True).order_by("-id").first()
        return cls._to_fee_rule(obj) if obj else cls._default_rule()

    @classmethod
    def get_for(cls, moment):
        """取某个时刻适用的规则：生效时间不晚于该时刻的最新一条。

        用于出场结算——按入场时间锁规则，改价后历史在场记录仍按旧规则计费。
        """
        obj = (cls.objects.filter(effective_from__lte=moment)
               .order_by("-effective_from", "-id").first())
        if obj is None:
            obj = cls.objects.order_by("-is_active", "-id").first()
        return cls._to_fee_rule(obj) if obj else cls._default_rule()

    @classmethod
    def get_model_for(cls, moment):
        """同上，返回模型实例（用于把规则挂到停车记录上）。"""
        obj = (cls.objects.filter(effective_from__lte=moment)
               .order_by("-effective_from", "-id").first())
        return obj or cls.objects.order_by("-is_active", "-id").first()

    @classmethod
    def _to_fee_rule(cls, obj) -> FeeRule:
        return FeeRule.from_model(obj)

    @classmethod
    def _default_rule(cls) -> FeeRule:
        cfg = getattr(settings, "DEFAULT_BILLING_RULE", {})
        return FeeRule(
            free_minutes=int(cfg.get("free_minutes", 15)),
            first_period_minutes=int(cfg.get("first_period_minutes", 60)),
            first_period_price=Decimal(str(cfg.get("first_period_price", "5.00"))),
            unit_minutes=int(cfg.get("unit_minutes", 15)),
            unit_price_per_hour=Decimal(str(cfg.get("unit_price_per_hour", "2.00"))),
            daily_cap=Decimal(str(cfg.get("daily_cap", "30.00"))),
        )


class ParkingRecord(models.Model):
    """停车记录（一次进出为一条）。"""

    STATUS_IN = "in"
    STATUS_PAID = "paid"
    STATUS_FREE = "free"
    STATUS_MONTHLY = "monthly"
    STATUS_UNPAID = "unpaid"
    STATUS_ANOMALY = "anomaly"
    STATUS_CHOICES = [
        (STATUS_IN, "在场"),
        (STATUS_PAID, "已收费"),
        (STATUS_FREE, "免费"),
        (STATUS_MONTHLY, "月卡"),
        (STATUS_UNPAID, "欠费"),
        (STATUS_ANOMALY, "异常"),
    ]
    SOURCE_CHOICES = [("auto", "自动识别"), ("manual", "人工录入")]

    plate_no = models.CharField("车牌号", max_length=16, db_index=True)
    vehicle = models.ForeignKey(Vehicle, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="records", verbose_name="车辆")
    lot = models.ForeignKey(ParkingLot, on_delete=models.SET_NULL, null=True, blank=True,
                            verbose_name="车场")
    entry_time = models.DateTimeField("入场时间", db_index=True)
    exit_time = models.DateTimeField("出场时间", null=True, blank=True)
    duration_minutes = models.PositiveIntegerField("时长(分钟)", default=0)
    amount = models.DecimalField("金额(元)", max_digits=8, decimal_places=2, default=Decimal("0.00"))
    billing_detail = models.TextField("计费明细", blank=True, default="")
    status = models.CharField("状态", max_length=10, choices=STATUS_CHOICES, default=STATUS_IN)
    # 计费规则版本：结算时冻结当时的规则，便于事后追溯"这笔按哪版规则算的"
    rule = models.ForeignKey(BillingRule, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="records", verbose_name="计费规则")
    rule_name = models.CharField("规则名称/版本", max_length=64, blank=True, default="")
    entry_image = models.ImageField("入场抓拍", upload_to="record/%Y%m%d/", blank=True, null=True)
    exit_image = models.ImageField("出场抓拍", upload_to="record/%Y%m%d/", blank=True, null=True)
    entry_confidence = models.FloatField("入场置信度", null=True, blank=True)
    exit_confidence = models.FloatField("出场置信度", null=True, blank=True)
    entry_source = models.CharField("入场来源", max_length=10, choices=SOURCE_CHOICES, default="auto")
    exit_source = models.CharField("出场来源", max_length=10, choices=SOURCE_CHOICES,
                                   default="auto", blank=True)
    space = models.ForeignKey(ParkingSpace, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="records", verbose_name="车位")
    operator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                 blank=True, related_name="entry_records", verbose_name="入场操作员")
    exit_operator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                      null=True, blank=True, related_name="exit_records",
                                      verbose_name="出场操作员")
    remark = models.CharField("备注", max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "停车记录"
        verbose_name_plural = "停车记录"
        ordering = ["-entry_time", "-id"]
        indexes = [
            models.Index(fields=["plate_no", "exit_time"]),
            models.Index(fields=["status", "entry_time"]),
        ]

    def __str__(self):
        return f"{self.plate_no} {self.entry_time:%Y-%m-%d %H:%M}"

    @property
    def is_parked(self) -> bool:
        return self.exit_time is None

    def duration_text(self) -> str:
        if self.duration_minutes is None:
            return "-"
        hours, minutes = divmod(self.duration_minutes, 60)
        if hours:
            return f"{hours}小时{minutes}分"
        return f"{minutes}分钟"


class RecordDayFee(models.Model):
    """分日计费台账：一条停车记录在每个自然日的时长与实收金额。

    用于实现"同一车牌同一天累计不超过日封顶"：
    出场时先查该车牌当天已计费金额，再把本次费用截断到剩余额度。
    """

    record = models.ForeignKey(ParkingRecord, on_delete=models.CASCADE,
                               related_name="day_fees", verbose_name="停车记录")
    plate_no = models.CharField("车牌号", max_length=16, db_index=True)
    day = models.DateField("自然日", db_index=True)
    minutes = models.PositiveIntegerField("当日停车分钟", default=0)
    amount = models.DecimalField("当日实收(元)", max_digits=8, decimal_places=2,
                                 default=Decimal("0.00"))
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "分日计费"
        verbose_name_plural = "分日计费"
        ordering = ["day", "id"]
        constraints = [
            models.UniqueConstraint(fields=["record", "day"], name="uniq_record_day_fee"),
        ]
        indexes = [models.Index(fields=["plate_no", "day"])]

    def __str__(self):
        return f"{self.plate_no} {self.day} {self.amount} 元"


class Anomaly(models.Model):
    """异常台账。"""

    TYPE_CHOICES = [
        ("no_entry", "无入场记录"),
        ("duplicate", "重复入场"),
        ("overtime", "超时未出场"),
        ("low_confidence", "识别低置信"),
        ("full", "车位已满"),
        ("blacklist", "黑名单拦截"),
        ("unpaid", "欠费放行"),
    ]

    record = models.ForeignKey(ParkingRecord, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="anomalies", verbose_name="关联记录")
    plate_no = models.CharField("车牌号", max_length=16, blank=True, default="", db_index=True)
    anomaly_type = models.CharField("异常类型", max_length=20, choices=TYPE_CHOICES)
    description = models.CharField("说明", max_length=255, blank=True, default="")
    repeat_count = models.PositiveIntegerField("重复次数", default=1)
    handled = models.BooleanField("是否处理", default=False)
    handler = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                blank=True, verbose_name="处理人")
    handle_note = models.CharField("处理说明", max_length=200, blank=True, default="")
    handled_at = models.DateTimeField("处理时间", null=True, blank=True)
    created_at = models.DateTimeField("发生时间", auto_now_add=True)

    class Meta:
        verbose_name = "异常"
        verbose_name_plural = "异常"
        ordering = ["handled", "-id"]

    def __str__(self):
        return f"{self.plate_no} {self.get_anomaly_type_display()}"


class OperationLog(models.Model):
    """操作日志：补录、改价、作废、导入等。"""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                             blank=True, verbose_name="操作人")
    action = models.CharField("动作", max_length=32)
    target = models.CharField("对象", max_length=64, blank=True, default="")
    detail = models.TextField("明细", blank=True, default="")
    ip = models.CharField("IP", max_length=45, blank=True, default="")
    created_at = models.DateTimeField("时间", auto_now_add=True)

    class Meta:
        verbose_name = "操作日志"
        verbose_name_plural = "操作日志"
        ordering = ["-id"]

    def __str__(self):
        return f"{self.action} {self.target}"


def log_action(request, action, target="", detail=""):
    """写操作日志的便捷函数。"""
    user = getattr(request, "user", None)
    if user is not None and not user.is_authenticated:
        user = None
    ip = ""
    if request is not None:
        ip = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() \
            or request.META.get("REMOTE_ADDR", "")
    return OperationLog.objects.create(
        user=user, action=action, target=target[:64], detail=detail, ip=ip
    )


class SystemMessage(models.Model):
    """站内消息：普通用户与管理员之间的对话（也可以由系统推送提醒）。"""

    CATEGORY_CHOICES = [("chat", "对话"), ("system", "系统提醒")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="parking_messages", verbose_name="对话用户")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                               null=True, blank=True, related_name="sent_parking_messages",
                               verbose_name="发送人")
    from_admin = models.BooleanField("管理员发出", default=False)
    category = models.CharField("类型", max_length=10, choices=CATEGORY_CHOICES, default="chat")
    content = models.TextField("内容")
    is_read = models.BooleanField("接收方已读", default=False)
    created_at = models.DateTimeField("时间", auto_now_add=True)

    class Meta:
        verbose_name = "站内消息"
        verbose_name_plural = "站内消息"
        ordering = ["id"]
        indexes = [models.Index(fields=["user", "from_admin", "is_read"])]

    def __str__(self):
        return f"{self.user.username}: {self.content[:20]}"