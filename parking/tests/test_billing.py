"""计费纯函数单元测试（不依赖数据库）。"""
from datetime import datetime
from decimal import Decimal

from django.test import SimpleTestCase

from utils.billing import BillingRule, calculate


def dt(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M")


class BillingTests(SimpleTestCase):
    def setUp(self):
        self.rule = BillingRule()

    def fee(self, start, end):
        return calculate(dt(start), dt(end), self.rule)["amount"]

    def test_free_within_15_minutes(self):
        self.assertEqual(self.fee("2026-12-07 10:00", "2026-12-07 10:10"), Decimal("0.00"))

    def test_exactly_free_limit(self):
        self.assertEqual(self.fee("2026-12-07 10:00", "2026-12-07 10:15"), Decimal("0.00"))

    def test_first_hour(self):
        self.assertEqual(self.fee("2026-12-07 10:00", "2026-12-07 11:00"), Decimal("5.00"))

    def test_round_up_15_minutes(self):
        # 61 分钟 -> 首小时 5 元 + 1 个单位 0.5 元
        self.assertEqual(self.fee("2026-12-07 10:00", "2026-12-07 11:01"), Decimal("5.50"))
        self.assertEqual(self.fee("2026-12-07 10:00", "2026-12-07 11:15"), Decimal("5.50"))
        self.assertEqual(self.fee("2026-12-07 10:00", "2026-12-07 11:16"), Decimal("6.00"))

    def test_six_hours(self):
        # 360 分钟：5 + ceil(300/15)=20 个单位 × 0.5 = 15 元
        self.assertEqual(self.fee("2026-12-07 08:00", "2026-12-07 14:00"), Decimal("15.00"))

    def test_daily_cap(self):
        # 同一天停车 20 小时，封顶 30 元
        self.assertEqual(self.fee("2026-12-07 00:00", "2026-12-07 20:00"), Decimal("30.00"))

    def test_cross_day_split(self):
        # 23:00 入场、次日 01:00 出场：两天各 60 分钟，各 5 元
        result = calculate(dt("2026-12-07 23:00"), dt("2026-12-08 01:00"), self.rule)
        self.assertEqual(result["amount"], Decimal("10.00"))
        self.assertEqual(len(result["segments"]), 2)
        self.assertIn("跨天", result["detail"])

    def test_detail_contains_rule_words(self):
        result = calculate(dt("2026-12-07 10:00"), dt("2026-12-07 12:00"), self.rule)
        self.assertIn("首 60 分钟", result["detail"])
        self.assertEqual(result["duration_minutes"], 120)

    def test_invalid_time(self):
        with self.assertRaises(ValueError):
            calculate(dt("2026-12-07 12:00"), dt("2026-12-07 10:00"), self.rule)

    def test_rule_describe(self):
        text = self.rule.describe()
        self.assertIn("免费 15 分钟", text)
        self.assertIn("封顶 30.00 元", text)