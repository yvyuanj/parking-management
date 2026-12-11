"""新增功能回归测试：权限、消息、卡续费/延期、寻车、黑名单欠费、规则版本、车牌纠错。"""
import json
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.contrib.auth.models import User
from django.db.models import Sum
from django.test import TestCase
from django.urls import reverse

from accounts.models import Profile
from parking.models import (BillingRule, MonthlyCard, ParkingLot, ParkingRecord, ParkingSpace,
                            RecordDayFee, SystemMessage, Vehicle)
from parking.services import (BusinessError, _apply_daily_cap, correct_plate, entry, exit_vehicle,
                              extend_cards, now, renew_cards)
from utils.billing import calculate

AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("root", password="test123456")
        cls.lot = ParkingLot.objects.create(name="测试车场", total_spaces=10, address="测试")
        ParkingSpace.objects.create(lot=cls.lot, code="A-01")
        cls.rule = BillingRule.objects.create(
            name="标准", version="v1", free_minutes=15, first_period_minutes=60,
            first_period_price=Decimal("5.00"), unit_minutes=15,
            unit_price_per_hour=Decimal("2.00"), daily_cap=Decimal("30.00"), is_active=True)
        cls.vehicle = Vehicle.objects.create(plate_no="川A12345", owner_name="张三",
                                             phone="13800138000")

    def setUp(self):
        self.client.force_login(self.admin)

    def _backdate(self, minutes):
        """把在场记录的入场时间往前挪，制造可计费时长。"""
        ParkingRecord.objects.filter(exit_time__isnull=True).update(
            entry_time=now() - timedelta(minutes=minutes))


class PermissionTests(Base):
    def test_operator_denied_and_allowed(self):
        user = User.objects.create_user("cashier2", password="test123456")
        Profile.objects.update_or_create(user=user, defaults={"role": "operator", "permissions": ["gate", "records", "messages"]})
        self.client.force_login(user)
        # 有权限的页面可以打开
        self.assertEqual(self.client.get(reverse("parking:record_page")).status_code, 200)
        # 无权限的页面被重定向回看板
        self.assertEqual(self.client.get(reverse("parking:card_page")).status_code, 302)
        # 接口返回 FORBIDDEN
        payload = self.client.post(reverse("parking:card_save"), {}, **AJAX).json()
        self.assertFalse(payload["status"])
        self.assertEqual(payload["code"], "FORBIDDEN")

    def test_admin_page_and_user_list(self):
        payload = self.client.get(reverse("accounts:user_list"), **AJAX).json()
        self.assertTrue(payload["status"])
        self.assertEqual(payload["data"]["total"], 1)


class MessageTests(Base):
    def test_chat_and_push(self):
        user = User.objects.create_user("cashier3", password="test123456")
        data = {"content": "月末盘点，请提前对账", "user_id": user.id}
        self.assertTrue(self.client.post(reverse("accounts:message_send"), data, **AJAX)
                        .json()["status"])
        self.assertEqual(SystemMessage.objects.filter(user=user).count(), 1)
        # 用户侧读到自己那条"管理员发来"的消息并标记已读
        self.client.force_login(user)
        payload = self.client.get(reverse("accounts:message_list"), **AJAX).json()
        self.assertEqual(len(payload["data"]["results"]), 1)
        self.assertTrue(payload["data"]["results"][0]["is_read"])

    def test_push_all_users(self):
        User.objects.create_user("u1", password="test123456")
        res = self.client.post(reverse("accounts:message_push"), {"content": "系统维护"},
                              **AJAX).json()
        self.assertTrue(res["status"])
        self.assertEqual(res["data"]["count"], 2)


class CardTests(Base):
    def test_renew_and_extend(self):
        card = MonthlyCard.objects.create(vehicle=self.vehicle, card_type="month",
                                          start_date=now().date(),
                                          end_date=now().date() + timedelta(days=10),
                                          amount=Decimal("300"))
        created = renew_cards([card.id])
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0].start_date, card.end_date + timedelta(days=1))

        extend_cards([card.id], 5)
        card.refresh_from_db()
        self.assertEqual(card.end_date, now().date() + timedelta(days=15))

        res = self.client.post(reverse("parking:card_extend"),
                               {"ids": str(card.id), "days": "0"}, **AJAX).json()
        self.assertFalse(res["status"])

    def test_expiring_and_remind_dedupe(self):
        MonthlyCard.objects.create(vehicle=self.vehicle, card_type="week",
                                   start_date=now().date(),
                                   end_date=now().date() + timedelta(days=2),
                                   amount=Decimal("50"))
        payload = self.client.get(reverse("parking:card_expiring"), **AJAX).json()
        self.assertEqual(payload["data"]["count"], 1)
        first = self.client.post(reverse("parking:card_remind"), {}, **AJAX).json()
        second = self.client.post(reverse("parking:card_remind"), {}, **AJAX).json()
        self.assertEqual(first["data"]["notified"], 1)
        self.assertEqual(second["data"]["notified"], 0)


class FindTests(Base):
    def test_find_current_space(self):
        entry("川A12345", source="manual", operator=self.admin)
        payload = self.client.get(reverse("parking:api_find"), {"plate": "川A12345"},
                                 **AJAX).json()
        self.assertTrue(payload["status"])
        self.assertTrue(payload["data"]["parked"])
        self.assertTrue(payload["data"]["record"]["space"])


class BlacklistFreeArrearsTests(Base):
    def test_blacklist_blocks_entry(self):
        self.vehicle.is_blacklisted = True
        self.vehicle.blacklist_reason = "欠费逃费"
        self.vehicle.save()
        with self.assertRaises(BusinessError) as ctx:
            entry("川A12345", source="manual", operator=self.admin)
        self.assertEqual(ctx.exception.code, "BLACKLISTED")

    def test_free_vehicle_charges_zero(self):
        self.vehicle.free_type = "principal"
        self.vehicle.free_reason = "校长用车"
        self.vehicle.save()
        entry("川A12345", source="manual", operator=self.admin)
        self._backdate(90)
        result = exit_vehicle("川A12345", source="manual", operator=self.admin)
        self.assertEqual(result["amount"], "0.00")
        self.assertEqual(result["status"], "free")

    def test_unpaid_then_settle(self):
        entry("川A12345", source="manual", operator=self.admin)
        self._backdate(90)
        result = exit_vehicle("川A12345", source="manual", operator=self.admin,
                              allow_unpaid=True)
        self.assertTrue(result["unpaid"])
        record = ParkingRecord.objects.get(pk=result["record"].id)
        self.assertEqual(record.status, ParkingRecord.STATUS_UNPAID)
        self.vehicle.refresh_from_db()
        self.assertTrue(self.vehicle.is_blacklisted)

        payload = self.client.get(reverse("parking:arrears_list"), **AJAX).json()
        self.assertEqual(payload["data"]["total"], 1)

        res = self.client.post(reverse("parking:arrears_settle", args=[record.id]),
                              {"note": "现金补缴"}, **AJAX).json()
        self.assertTrue(res["status"])
        record.refresh_from_db()
        self.vehicle.refresh_from_db()
        self.assertEqual(record.status, ParkingRecord.STATUS_PAID)
        self.assertFalse(self.vehicle.is_blacklisted)


class RuleVersionTests(Base):
    def test_price_change_creates_new_version(self):
        entry("川A12345", source="manual", operator=self.admin)
        self._backdate(90)
        result = exit_vehicle("川A12345", source="manual", operator=self.admin)
        record = ParkingRecord.objects.get(pk=result["record"].id)
        self.assertEqual(record.rule_id, self.rule.id)
        self.assertIn("v1", record.rule_name)

        data = {
            "id": self.rule.id, "name": "标准", "version": "v2",
            "effective_from": now().strftime("%Y-%m-%dT%H:%M"),
            "free_minutes": 10, "first_period_minutes": 60,
            "first_period_price": "8.00", "unit_minutes": 15,
            "unit_price_per_hour": "3.00", "daily_cap": "40.00", "is_active": "on",
        }
        res = self.client.post(reverse("parking:rule_save"), data, **AJAX).json()
        self.assertTrue(res["status"])
        self.assertEqual(BillingRule.objects.count(), 2)
        self.rule.refresh_from_db()
        self.assertEqual(self.rule.first_period_price, Decimal("5.00"))  # 旧规则未被覆盖
        record.refresh_from_db()
        self.assertEqual(record.rule_id, self.rule.id)


class DailyCapTests(Base):
    """同一车牌同一天多次进出：每次单独算，累计不超过日封顶。"""

    def _session(self, hours):
        entry("川A12345", source="manual", operator=self.admin)
        record = ParkingRecord.objects.filter(plate_no="川A12345",
                                              exit_time__isnull=True).first()
        record.entry_time = now() - timedelta(hours=hours)
        record.save(update_fields=["entry_time"])
        result = exit_vehicle("川A12345", source="manual", operator=self.admin)
        return ParkingRecord.objects.get(pk=result["record"].id)

    def _uncapped(self, record):
        fee_rule = BillingRule.get_active()
        return calculate(record.entry_time, record.exit_time, fee_rule)["amount"]

    def test_helper_cap_math(self):
        day = now().date()
        ParkingRecord.objects.all().delete()
        other = ParkingRecord.objects.create(plate_no="川A12345", entry_time=now(),
                                            exit_time=now(), amount=Decimal("25.00"),
                                            status=ParkingRecord.STATUS_PAID)
        RecordDayFee.objects.create(record=other, plate_no="川A12345", day=day,
                                    minutes=600, amount=Decimal("25.00"))
        seg = SimpleNamespace(day=day, minutes=300, fee=Decimal("10.00"))
        total, note, rows = _apply_daily_cap("川A12345", [seg], Decimal("30.00"))
        self.assertEqual(total, Decimal("5.00"))
        self.assertIn("封顶", note)
        self.assertEqual(rows[0]["amount"], Decimal("5.00"))

    def test_helper_no_usage_keeps_full_fee(self):
        day = now().date()
        seg = SimpleNamespace(day=day, minutes=120, fee=Decimal("7.00"))
        total, note, rows = _apply_daily_cap("川B00001", [seg], Decimal("30.00"))
        self.assertEqual(total, Decimal("7.00"))
        self.assertEqual(note, "")
        self.assertEqual(rows[0]["amount"], Decimal("7.00"))

    def test_helper_excludes_self(self):
        day = now().date()
        record = ParkingRecord.objects.create(plate_no="川A12345", entry_time=now(),
                                             exit_time=now(), amount=Decimal("24.00"),
                                             status=ParkingRecord.STATUS_PAID)
        RecordDayFee.objects.create(record=record, plate_no="川A12345", day=day,
                                    minutes=600, amount=Decimal("24.00"))
        seg = SimpleNamespace(day=day, minutes=120, fee=Decimal("7.00"))
        total, _, _ = _apply_daily_cap("川A12345", [seg], Decimal("30.00"),
                                       exclude_record=record)
        self.assertEqual(total, Decimal("7.00"))

    def test_sessions_never_exceed_cap(self):
        cap = self.rule.daily_cap
        records = [self._session(10), self._session(4), self._session(2)]
        for day in set(RecordDayFee.objects.filter(plate_no="川A12345")
                       .values_list("day", flat=True)):
            total = (RecordDayFee.objects.filter(plate_no="川A12345", day=day)
                     .aggregate(t=Sum("amount"))["t"] or Decimal("0"))
            self.assertLessEqual(total, cap)
        for record in records:
            self.assertLessEqual(record.amount, self._uncapped(record))

    def test_second_session_gets_remaining_quota(self):
        cap = self.rule.daily_cap
        first = self._session(10)
        second = self._session(2)
        if first.exit_time.date() == second.entry_time.date():
            first_fee = ParkingRecord.objects.get(pk=first.pk).amount
            expected = min(self._uncapped(second), max(cap - first_fee, Decimal("0")))
            self.assertEqual(ParkingRecord.objects.get(pk=second.pk).amount, expected)
            if expected < self._uncapped(second):
                self.assertIn("封顶", ParkingRecord.objects.get(pk=second.pk).billing_detail)

    def test_monthly_card_not_affected(self):
        MonthlyCard.objects.create(vehicle=self.vehicle, card_type="month",
                                   start_date=now().date(),
                                   end_date=now().date() + timedelta(days=20),
                                   amount=Decimal("300"))
        record = self._session(3)
        self.assertEqual(record.status, ParkingRecord.STATUS_MONTHLY)
        self.assertEqual(record.amount, Decimal("0.00"))
        self.assertFalse(RecordDayFee.objects.filter(record=record).exists())


class CorrectPlateTests(Base):
    def test_correct_without_open_record(self):
        entry("川A12345", source="manual", operator=self.admin)
        exit_vehicle("川A12345", source="manual", operator=self.admin)
        record = ParkingRecord.objects.filter(plate_no="川A12345").first()
        new_record, merged = correct_plate(record, "川A12346", operator=self.admin)
        self.assertFalse(merged)
        self.assertEqual(new_record.plate_no, "川A12346")

    def test_correct_merges_open_record(self):
        entry("川A12345", source="manual", operator=self.admin)
        old = ParkingRecord.objects.get(plate_no="川A12345")
        # 同一辆车被误录成另一个车牌，产生第二条在场记录
        old.plate_no = "川A12399"
        old.save(update_fields=["plate_no"])
        entry("川A12345", source="manual", operator=self.admin)
        dup = ParkingRecord.objects.get(plate_no="川A12345", exit_time__isnull=True)

        merged_record, merged = correct_plate(dup, "川A12399", operator=self.admin)
        self.assertTrue(merged)
        self.assertEqual(merged_record.plate_no, "川A12399")
        self.assertEqual(ParkingRecord.objects.filter(plate_no="川A12399").count(), 1)
        self.assertEqual(ParkingRecord.objects.filter(plate_no="川A12345").count(), 0)

    def test_api_correct(self):
        record = ParkingRecord.objects.create(plate_no="川A12345", entry_time=now(),
                                              exit_time=now(), status="paid",
                                              duration_minutes=10, amount=Decimal("0"))
        res = self.client.post(reverse("parking:record_correct", args=[record.id]),
                              {"plate_no": "川A12346"}, **AJAX).json()
        self.assertTrue(res["status"])

    def test_same_plate_rejected(self):
        record = ParkingRecord.objects.create(plate_no="川A12345", entry_time=now())
        with self.assertRaises(BusinessError):
            correct_plate(record, "川A12345")


class PageSmokeTests(Base):
    def test_new_pages_open(self):
        for name in ["parking:find_page", "parking:blacklist_page", "parking:arrears_page",
                     "accounts:user_page", "accounts:message_page", "parking:card_page",
                     "parking:rule_page", "parking:vehicle_page", "parking:space_page",
                     "parking:anomaly_page", "parking:dashboard", "parking:entry_page",
                     "parking:exit_page", "parking:record_page", "parking:log_page"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)


