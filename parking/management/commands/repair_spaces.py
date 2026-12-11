"""校正车位与在场记录的一一对应关系。

出现"在场有车但没车位"的常见原因：
- 历史导入 / 演示数据直接写了 ParkingRecord，没走 entry() 的车位分配；
- 记录被人工改过出场时间，车位没释放；
- 换绑车场后旧车位仍标记 used。

本命令幂等，可重复执行：
    python manage.py repair_spaces           # 只报告
    python manage.py repair_spaces --apply   # 实际修正
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from parking.models import ParkingRecord, ParkingSpace


class Command(BaseCommand):
    help = "修正在场记录与车位绑定（补车位 / 释放僵尸占用）"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="实际写入修正结果")

    def handle(self, *args, **options):
        apply = options["apply"]
        bound = released = assigned = 0

        with transaction.atomic():
            # 1. 车位标成 used，但对应的在场记录已不存在 → 释放
            for space in ParkingSpace.objects.filter(status="used").select_related("current_record"):
                record = space.current_record
                if record is None:
                    record = ParkingRecord.objects.filter(
                        space=space, exit_time__isnull=True).first()
                if record is None or record.exit_time is not None:
                    released += 1
                    self.stdout.write(f"释放僵尸车位 {space.code}（记录已出场或无记录）")
                    if apply:
                        space.status = "free"
                        space.current_record = None
                        space.save(update_fields=["status", "current_record"])

            # 2. 在场记录没有车位 → 从同车场空闲车位补一个
            taken = set(ParkingSpace.objects.filter(status="used")
                        .values_list("id", flat=True))
            for record in (ParkingRecord.objects.filter(exit_time__isnull=True, space__isnull=True)
                           .select_related("lot").order_by("entry_time")):
                qs = (ParkingSpace.objects.filter(lot=record.lot, status="free")
                      .exclude(pk__in=taken) if record.lot else ParkingSpace.objects.none())
                space = qs.order_by("code").first()
                if space is None:
                    self.stdout.write(f"跳过 {record.plate_no}（车场无空闲车位或未指定车场）")
                    continue
                taken.add(space.pk)
                assigned += 1
                self.stdout.write(f"给 {record.plate_no} 补车位 {space.code}")
                if apply:
                    space.status = "used"
                    space.current_record = record
                    space.save(update_fields=["status", "current_record"])
                    ParkingRecord.objects.filter(pk=record.pk).update(space=space)

            # 3. 记录有车位但车位状态不是 used → 补状态
            for record in (ParkingRecord.objects.filter(exit_time__isnull=True)
                           .exclude(space__isnull=True).select_related("space")):
                space = record.space
                if space.status != "used" or space.current_record_id != record.id:
                    bound += 1
                    self.stdout.write(f"修正车位状态 {space.code} → used（{record.plate_no}）")
                    if apply:
                        space.status = "used"
                        space.current_record = record
                        space.save(update_fields=["status", "current_record"])

        if not apply:
            self.stdout.write(self.style.WARNING(
                f"试运行：待补车位 {assigned}，待释放 {released}，待修正状态 {bound}；"
                f"加 --apply 才会写入"))
        else:
            self.stdout.write(self.style.SUCCESS(
                f"完成：补车位 {assigned}，释放 {released}，修正状态 {bound}"))