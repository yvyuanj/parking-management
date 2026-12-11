"""为新增功能补充演示数据（可重复执行，不会重复插入）。

覆盖：用户与权限、站内消息、周/月/季/年卡与临期、批量续费/延期、反向寻车、
免费用车、黑名单与欠费逃费、规则版本化、车牌纠错示例。

用法：
    python manage.py seed_new_features
"""
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import Profile
from parking.models import (Anomaly, BillingRule, MonthlyCard, ParkingRecord, ParkingSpace,
                            SystemMessage, Vehicle)
from parking.services import entry, exit_vehicle, now

DEMO_IMAGES = Path(settings.MEDIA_ROOT) / "record" / "demo"


class Command(BaseCommand):
    help = "为新增功能生成演示数据（用户权限、卡、欠费、消息、抓拍图）"

    @transaction.atomic
    def handle(self, *args, **options):
        users = self._users()
        rules = self._rules()
        vehicles = self._vehicles()
        self._cards(vehicles)
        self._records(vehicles, rules)
        self._messages(users)
        self._summary()

    # ---------------------------------------------------------------- 用户
    def _users(self):
        result = {}
        plans = [
            ("manager", "李海", "admin", "13800000001", "admin123", None),
            ("cashier2", "王芳", "operator", "13800000002", "user123",
             ["gate", "records", "find", "messages"]),
            ("finance", "赵敏", "operator", "13800000003", "user123",
             ["dashboard", "cards", "arrears", "blacklist", "messages"]),
        ]
        for username, name, role, phone, password, perms in plans:
            user, created = User.objects.get_or_create(username=username)
            if created:
                user.set_password(password)
                user.first_name = name
                user.save()
            Profile.objects.update_or_create(
                user=user, defaults={"role": role, "phone": phone,
                                     "permissions": perms or []})
            result[username] = user
        result["admin"] = User.objects.filter(is_superuser=True).first()
        return result

    # ---------------------------------------------------------------- 规则
    def _rules(self):
        v1 = BillingRule.objects.filter(version="v1").first()
        if v1 is None:
            v1 = (BillingRule.objects.filter(version="").order_by("id").first()
                  or BillingRule.objects.create(
                      name="标准计费规则", free_minutes=15, first_period_minutes=60,
                      first_period_price=Decimal("5.00"), unit_minutes=15,
                      unit_price_per_hour=Decimal("2.00"), daily_cap=Decimal("30.00")))
            v1.version = "v1"
            v1.save(update_fields=["version"])

        # 旧版本从 6 月起生效，保证 11 月的历史账单也有对应规则
        if v1.effective_from.month != 6 or v1.effective_from.year != now().year:
            v1.effective_from = v1.effective_from.replace(month=6, day=1, hour=0,
                                                          minute=0, second=0, microsecond=0)
            v1.save(update_fields=["effective_from"])

        v2, _ = BillingRule.objects.get_or_create(
            version="v2",
            defaults={
                "name": "标准计费规则（12月调价）",
                "effective_from": now().replace(month=12, day=1, hour=8, minute=0,
                                                second=0, microsecond=0),
                "free_minutes": 15, "first_period_minutes": 60,
                "first_period_price": Decimal("6.00"), "unit_minutes": 15,
                "unit_price_per_hour": Decimal("2.50"), "daily_cap": Decimal("35.00"),
                "is_active": True,
            },
        )
        BillingRule.objects.exclude(pk=v2.pk).update(is_active=False)
        v2.is_active = True
        v2.save(update_fields=["is_active"])
        return {"v1": v1, "v2": v2}

    # ---------------------------------------------------------------- 车辆
    def _vehicles(self):
        data = [
            ("川A6D889", "陈志远", "13908001234", "small", "none", ""),
            ("川A8K777", "校办", "13908005678", "middle", "principal", "校长公务用车"),
            ("川A3T520", "黄磊", "13908009999", "small", "none", ""),
            ("川A2B168", "刘敏", "13908001111", "small", "none", ""),
            ("川A7H666", "周建华", "13908002222", "new_energy", "staff", "教职工通勤"),
        ]
        result = {}
        for plate, owner, phone, vtype, free_type, free_reason in data:
            vehicle, _ = Vehicle.objects.get_or_create(
                plate_no=plate,
                defaults={"owner_name": owner, "phone": phone, "vehicle_type": vtype,
                          "free_type": free_type, "free_reason": free_reason,
                          "status": "active"},
            )
            result[plate] = vehicle
        return result

    # ---------------------------------------------------------------- 卡
    def _cards(self, vehicles):
        today = now().date()
        plans = [
            ("川A6D889", "week", today - timedelta(days=2), today + timedelta(days=5),
             Decimal("60")),
            ("川A8K777", "year", today.replace(month=1, day=1),
             today.replace(month=12, day=31), Decimal("3600")),
            ("川A2B168", "quarter", today - timedelta(days=100), today - timedelta(days=8),
             Decimal("800")),
            ("川A7H666", "month", today - timedelta(days=10), today + timedelta(days=20),
             Decimal("300")),
        ]
        for plate, ctype, start, end, amount in plans:
            vehicle = vehicles[plate]
            if MonthlyCard.objects.filter(vehicle=vehicle, end_date=end).exists():
                continue
            MonthlyCard.objects.create(vehicle=vehicle, card_type=ctype, start_date=start,
                                       end_date=end, amount=amount, status="active")

    # ---------------------------------------------------------------- 记录
    def _records(self, vehicles, rules):
        lot = ParkingSpace.objects.first().lot if ParkingSpace.objects.exists() else None

        # 在场：周卡临期车辆
        if not ParkingRecord.objects.filter(plate_no="川A6D889",
                                            exit_time__isnull=True).exists():
            entry("川A6D889", image_bytes=self._img("entry_6d889.jpg"), confidence=0.94)

        # 在场：校长公务用车（免费用车）
        if not ParkingRecord.objects.filter(plate_no="川A8K777",
                                            exit_time__isnull=True).exists():
            entry("川A8K777", image_bytes=self._img("exit_8k777.jpg"), confidence=0.91)

        # 欠费逃费：两天前入场，出场时欠费放行 → 自动拉黑 + 欠费清单 + 异常
        if not ParkingRecord.objects.filter(plate_no="川A3T520").exists():
            entry("川A3T520", image_bytes=self._img("inside_3t520.jpg"), confidence=0.88)
            record = ParkingRecord.objects.filter(plate_no="川A3T520",
                                                  exit_time__isnull=True).first()
            if record:
                record.entry_time = now() - timedelta(days=2, hours=3)
                record.save(update_fields=["entry_time"])
                exit_vehicle("川A3T520", confidence=0.88, allow_unpaid=True)

        # 历史账单：11 月 28 日按 v1 结算，展示"历史账单仍指向旧规则"
        if not ParkingRecord.objects.filter(plate_no="川A2B168",
                                            status=ParkingRecord.STATUS_PAID).exists():
            start = now().replace(month=11, day=28, hour=9, minute=10,
                                  second=0, microsecond=0)
            ParkingRecord.objects.create(
                plate_no="川A2B168", vehicle=vehicles["川A2B168"], lot=lot,
                entry_time=start, exit_time=start + timedelta(hours=3, minutes=20),
                duration_minutes=200, amount=Decimal("9.00"),
                billing_detail="首段 5.00 元 + 后续 2 小时 40 分 × 2.00 元/小时 = 9.00 元（v1）",
                status=ParkingRecord.STATUS_PAID,
                rule=rules["v1"], rule_name=f"{rules['v1'].name} {rules['v1'].version}",
                entry_source="auto", exit_source="auto", remark="演示：历史规则版本",
            )

        # 车牌录错示例：可到"停车记录-纠错"把 川A8K77 改为 川A8K777
        if not ParkingRecord.objects.filter(plate_no="川A8K77").exists():
            start = now() - timedelta(days=1, hours=6)
            ParkingRecord.objects.create(
                plate_no="川A8K77", lot=lot, entry_time=start,
                exit_time=start + timedelta(hours=2), duration_minutes=120,
                amount=Decimal("6.00"),
                billing_detail="演示：车牌识别少一位，可手动纠错",
                status=ParkingRecord.STATUS_PAID,
                rule=rules["v2"], rule_name=f"{rules['v2'].name} {rules['v2'].version}",
                entry_source="auto", exit_source="auto", remark="车牌录错，待纠错",
            )

        # 黑名单拦截异常
        if not Anomaly.objects.filter(anomaly_type="blacklist",
                                      plate_no="川A3T520").exists():
            Anomaly.objects.create(
                plate_no="川A3T520", anomaly_type="blacklist",
                description="黑名单车辆尝试入场，已被道闸拦截（欠费未补缴）")

    def _img(self, name):
        path = DEMO_IMAGES / name
        return path.read_bytes() if path.exists() else None

    # ---------------------------------------------------------------- 消息
    def _messages(self, users):
        cashier, admin = users.get("cashier2"), users.get("admin")
        if not cashier or not admin:
            return
        if not SystemMessage.objects.filter(user=cashier).exists():
            SystemMessage.objects.create(user=cashier, sender=cashier,
                                         content="A 区道闸今天上午偶尔不抬杆，麻烦看一下。")
            SystemMessage.objects.create(user=cashier, sender=admin, from_admin=True,
                                         content="收到，已让维保下午过去检查，先手动放行并登记。")
            SystemMessage.objects.create(user=cashier, sender=cashier,
                                         content="好的，已经按手动放行处理了 3 辆车。")

        marker = f"[卡到期提醒 {now():%Y-%m-%d}]"
        if not SystemMessage.objects.filter(category="system",
                                            content__startswith=marker).exists():
            for user in User.objects.filter(is_active=True):
                SystemMessage.objects.create(
                    user=user, sender=admin, from_admin=True, category="system",
                    content=f"{marker}川A6D889 周卡 5 天后到期，川A2B168 季卡已过期 8 天，"
                            f"请到「卡管理」批量续费或延期。",
                )

    def _summary(self):
        unpaid = ParkingRecord.objects.filter(status=ParkingRecord.STATUS_UNPAID)
        self.stdout.write(self.style.SUCCESS(
            "新增功能演示数据就绪："
            f"卡 {MonthlyCard.objects.count()} 张（临期 1、过期 1） / "
            f"在场 {ParkingRecord.objects.filter(exit_time__isnull=True).count()} 辆 / "
            f"欠费 {unpaid.count()} 笔 / "
            f"黑名单 {Vehicle.objects.filter(is_blacklisted=True).count()} 辆 / "
            f"消息 {SystemMessage.objects.count()} 条"))
        self.stdout.write("账号：manager/admin123（管理员）、cashier2/user123（日常权限）、"
                          "finance/user123（卡/欠费/名单）")