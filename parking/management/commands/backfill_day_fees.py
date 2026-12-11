"""为历史已结算记录补齐分日计费台账（RecordDayFee）。

只用于"当日累计封顶"上线后的存量数据：
- 不修改任何历史金额，仅按当时的计费规则重建每条记录的分日金额；
- 按出场时间先后回放，使同一天多次进出的额度消耗正确。

用法：
    python manage.py backfill_day_fees          # 只处理还没有分日记录的账单
    python manage.py backfill_day_fees --all    # 清空后全量重建
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from decimal import Decimal

from parking.models import BillingRule, ParkingRecord, RecordDayFee
from parking.services import _apply_daily_cap
from utils.billing import calculate


class Command(BaseCommand):
    help = "补齐历史账单的分日计费台账（当日累计封顶用）"

    def add_arguments(self, parser):
        parser.add_argument("--all", action="store_true", help="清空后全量重建")

    @transaction.atomic
    def handle(self, *args, **options):
        if options["all"]:
            RecordDayFee.objects.all().delete()

        qs = (ParkingRecord.objects
              .filter(exit_time__isnull=False,
                      status__in=[ParkingRecord.STATUS_PAID, ParkingRecord.STATUS_UNPAID])
              .order_by("exit_time", "id"))
        if not options["all"]:
            qs = qs.filter(day_fees__isnull=True)

        created = skipped = 0
        for record in qs:
            if RecordDayFee.objects.filter(record=record).exists():
                skipped += 1
                continue
            rule_model = record.rule or BillingRule.get_model_for(record.entry_time)
            fee_rule = (BillingRule._to_fee_rule(rule_model) if rule_model
                        else BillingRule.get_active())
            try:
                calc = calculate(record.entry_time, record.exit_time, fee_rule)
            except ValueError:
                skipped += 1
                continue
            _, _, rows = _apply_daily_cap(record.plate_no, calc["segments"],
                                          fee_rule.daily_cap, exclude_record=record)

            # 历史账单的金额可能来自已停用的旧规则，重算结果与账单不一致时，
            # 按比例把账单金额分摊到各天，保证台账合计 = 账单金额。
            if record.amount is not None and rows:
                total = sum(row["amount"] for row in rows)
                if total and total != record.amount:
                    factor = record.amount / total
                    scaled = []
                    for row in rows:
                        scaled.append({**row, "amount": (row["amount"] * factor)
                                       .quantize(Decimal("0.01"))})
                    diff = record.amount - sum(r["amount"] for r in scaled)
                    if scaled:
                        scaled[-1]["amount"] += diff
                    rows = scaled

            RecordDayFee.objects.bulk_create([
                RecordDayFee(record=record, plate_no=record.plate_no, day=row["day"],
                             minutes=row["minutes"], amount=row["amount"])
                for row in rows
            ], ignore_conflicts=True)
            created += 1

        total = RecordDayFee.objects.count()
        self.stdout.write(self.style.SUCCESS(
            f"分日台账补齐完成：新建 {created} 条记录的分日数据，跳过 {skipped} 条，"
            f"当前台账 {total} 行"))