"""车位状态一致性检查。

业务上车位 status 只在进出场时维护，如果记录被手工改库/作废，可能和在场记录漂移。
用法：
    python manage.py check_spaces          # 只报告
    python manage.py check_spaces --fix    # 顺带修正
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from parking.models import ParkingSpace


class Command(BaseCommand):
    help = "检查并修复车位状态与在场记录不一致的问题"

    def add_arguments(self, parser):
        parser.add_argument("--fix", action="store_true", help="发现问题时自动修正")

    def handle(self, *args, **options):
        fix = options["fix"]
        problems = []

        for space in ParkingSpace.objects.select_related("current_record").all():
            record = space.current_record
            if record is None:
                if space.status == "used":
                    problems.append((space, "状态为占用但没有关联记录，应改为空闲", "free"))
                continue
            if record.exit_time is not None:
                problems.append((space, f"关联记录 #{record.id} 已出场，应释放车位", "free"))
            elif space.status != "used":
                problems.append((space, f"关联记录 #{record.id} 仍在场，状态应为占用", "used"))

        if not problems:
            self.stdout.write(self.style.SUCCESS("车位状态一致，未发现异常"))
            return

        for space, reason, target in problems:
            self.stdout.write(f"[{space.code}] {reason}")
            if fix:
                with transaction.atomic():
                    space.status = target
                    if target == "free":
                        space.current_record = None
                    space.save(update_fields=["status", "current_record"])

        if fix:
            self.stdout.write(self.style.SUCCESS(f"已修正 {len(problems)} 个车位"))
        else:
            self.stdout.write(self.style.WARNING(
                f"共发现 {len(problems)} 个问题，加上 --fix 可自动修正"))