"""生成演示数据：车场、车位、计费规则、账号、车辆、月卡、历史记录、异常。

用法：
    python manage.py seed_demo          # 仅有空库时写入
    python manage.py seed_demo --force  # 清空业务数据后重建
"""
import random
from datetime import datetime, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import Profile
from parking.models import (Anomaly, BillingRule, MonthlyCard, OperationLog, ParkingLot,
                            ParkingRecord, ParkingSpace, Vehicle)
from parking.services import now
from utils.billing import calculate

VEHICLES = [
    ("川A12345", "张伟", "13800138001", "small"),
    ("川A88888", "李静", "13800138002", "small"),
    ("川B66666", "王强", "13800138003", "middle"),
    ("川A5F6G7", "赵敏", "13800138004", "small"),
    ("川AD12345", "陈晨", "13800138005", "new_energy"),
    ("川A32178", "刘洋", "13800138006", "small"),
    ("川B12321", "周涛", "13800138007", "large"),
    ("川A66699", "吴倩", "13800138008", "small"),
    ("川AF98765", "郑凯", "13800138009", "new_energy"),
    ("川A11223", "孙丽", "13800138010", "small"),
    ("川B55588", "马超", "13800138011", "middle"),
    ("川A90909", "胡军", "13800138012", "small"),
]


class Command(BaseCommand):
    help = "生成智慧停车系统演示数据"

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="清空已有业务数据后重建")

    @transaction.atomic
    def handle(self, *args, **options):
        if ParkingRecord.objects.exists() and not options["force"]:
            self.stdout.write(self.style.WARNING("已存在业务数据，跳过初始化（如需重建请加 --force）"))
            return

        if options["force"]:
            ParkingRecord.objects.all().delete()
            Anomaly.objects.all().delete()
            MonthlyCard.objects.all().delete()
            OperationLog.objects.all().delete()
            ParkingSpace.objects.all().delete()
            Vehicle.objects.all().delete()
            ParkingLot.objects.all().delete()

        # 账号
        admin, created = User.objects.get_or_create(
            username="admin", defaults={"is_staff": True, "is_superuser": True,
                                        "email": "admin@example.com"})
        if created:
            admin.set_password("admin123")
            admin.save()
        Profile.objects.get_or_create(user=admin, defaults={"role": Profile.ROLE_ADMIN})

        cashier, created = User.objects.get_or_create(username="cashier")
        if created:
            cashier.set_password("user123")
            cashier.save()
        Profile.objects.get_or_create(user=cashier, defaults={"role": Profile.ROLE_OPERATOR})

        # 车场与车位
        lot = ParkingLot.objects.create(name="成都东软学院智慧停车场", total_spaces=60,
                                        address="四川省成都市都江堰市青城山镇东软大道1号")
        ParkingSpace.objects.bulk_create([
            ParkingSpace(lot=lot, code=f"A-{index:02d}") for index in range(1, 61)
        ])

        # 计费规则
        BillingRule.objects.create(
            name="标准计费规则", free_minutes=15, first_period_minutes=60,
            first_period_price=Decimal("5.00"), unit_minutes=15,
            unit_price_per_hour=Decimal("2.00"), daily_cap=Decimal("30.00"),
            is_active=True,
        )

        # 车辆与月卡
        vehicles = []
        for plate, owner, phone, vtype in VEHICLES:
            vehicles.append(Vehicle.objects.create(plate_no=plate, owner_name=owner,
                                                   phone=phone, vehicle_type=vtype))
        today = datetime.now().date()
        for vehicle in vehicles[:3]:
            MonthlyCard.objects.create(
                vehicle=vehicle, start_date=today - timedelta(days=10),
                end_date=today + timedelta(days=20),
                amount=Decimal("300.00"), status="active", remark="演示月卡",
            )

        rule = BillingRule.get_active()
        rng = random.Random(20261207)
        finished = 0
        for day_offset in range(7, 0, -1):
            day = now() - timedelta(days=day_offset)
            for _ in range(rng.randint(8, 14)):
                vehicle = rng.choice(vehicles)
                start = day.replace(hour=rng.randint(7, 20), minute=rng.randint(0, 59),
                                    second=0, microsecond=0)
                minutes = rng.choice([8, 20, 45, 75, 130, 200, 320, 480, 1500])
                end = start + timedelta(minutes=minutes)
                calc = calculate(start, end, rule)

                card = MonthlyCard.objects.filter(
                    vehicle=vehicle, status="active",
                    start_date__lte=start.date(), end_date__gte=start.date()).exists()
                if card:
                    amount, detail, status = Decimal("0.00"), "月卡车辆，免收停车费", "monthly"
                else:
                    amount, detail = calc["amount"], calc["detail"]
                    status = "free" if amount == 0 else "paid"

                ParkingRecord.objects.create(
                    plate_no=vehicle.plate_no, vehicle=vehicle, lot=lot,
                    entry_time=start, exit_time=end,
                    duration_minutes=int((end - start).total_seconds() // 60),
                    amount=amount, billing_detail=detail, status=status,
                    entry_confidence=round(rng.uniform(0.82, 0.99), 2),
                    exit_confidence=round(rng.uniform(0.80, 0.99), 2),
                    entry_source="auto", exit_source="auto",
                    operator=cashier, exit_operator=cashier,
                )
                finished += 1

        # 在场车辆
        in_records = []
        free_spaces = list(ParkingSpace.objects.filter(lot=lot, status="free").order_by("code"))
        for index, vehicle in enumerate(vehicles[3:8]):
            space = free_spaces.pop(0) if free_spaces else None
            record = ParkingRecord.objects.create(
                plate_no=vehicle.plate_no, vehicle=vehicle, lot=lot,
                entry_time=now() - timedelta(hours=rng.randint(1, 6), minutes=rng.randint(0, 59)),
                status="in", entry_confidence=0.95, entry_source="auto", operator=cashier,
                space=space,
            )
            if space:
                space.status = "used"
                space.current_record = record
                space.save(update_fields=["status", "current_record"])
            in_records.append(record)

        # 异常样本
        Anomaly.objects.create(
            record=in_records[0], plate_no=in_records[0].plate_no, anomaly_type="duplicate",
            description="车辆已进场且未出场，再次触发入场识别",
        )
        Anomaly.objects.create(
            plate_no="川A12345", anomaly_type="no_entry",
            description="出场识别时未找到入场记录，等待补录",
        )
        space = free_spaces.pop(0) if free_spaces else None
        overtime = ParkingRecord.objects.create(
            plate_no="川A77777", lot=lot, entry_time=now() - timedelta(hours=30),
            status="in", entry_confidence=0.66, entry_source="manual",
            remark="入场置信度低，人工确认", space=space,
        )
        if space:
            space.status = "used"
            space.current_record = overtime
            space.save(update_fields=["status", "current_record"])
        Anomaly.objects.create(
            record=overtime, plate_no="川A77777", anomaly_type="overtime",
            description="入场已超过 24 小时，仍未出场",
        )
        Anomaly.objects.create(
            record=overtime, plate_no="川A77777", anomaly_type="low_confidence",
            description="入场识别置信度 0.66，已人工确认车牌",
        )
        Anomaly.objects.create(
            plate_no="川B00001", anomaly_type="full",
            description="车位已满，拒绝该车入场", handled=True, handler=admin,
            handled_at=now(), handle_note="已引导至临时停车区",
        )

        OperationLog.objects.create(user=admin, action="初始化演示数据",
                                    target="seed_demo", detail="生成车辆、月卡、记录与异常样本")
        self.stdout.write(self.style.SUCCESS(
            f"演示数据就绪：车辆 {len(vehicles)} 辆，历史记录 {finished} 条，"
            f"在场 {len(in_records) + 1} 辆\n"
            f"管理员 admin/admin123，收费员 cashier/user123"))