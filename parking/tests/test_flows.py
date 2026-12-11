"""接口与业务流程测试：登录、入场、出场、月卡、异常、导出。"""
import json
from datetime import datetime, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from parking.models import (Anomaly, BillingRule, MonthlyCard, ParkingLot, ParkingRecord,
                            Vehicle)
from parking.services import now

AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


class BaseFlowTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser("tester", password="test123456")
        cls.lot = ParkingLot.objects.create(name="测试车场", total_spaces=2, address="测试地址")
        BillingRule.objects.create(name="默认", free_minutes=15, first_period_minutes=60,
                                   first_period_price=Decimal("5.00"), unit_minutes=15,
                                   unit_price_per_hour=Decimal("2.00"), daily_cap=Decimal("30.00"),
                                   is_active=True)
        cls.vehicle = Vehicle.objects.create(plate_no="川A12345", owner_name="张三",
                                             phone="13800138000", vehicle_type="small")

    def setUp(self):
        self.client.force_login(self.user)

    def post_json(self, name, payload):
        return self.client.post(reverse(name), data=json.dumps(payload),
                                content_type="application/json", **AJAX)

    def post_form(self, name, data):
        return self.client.post(reverse(name), data=data, **AJAX)


class AuthTests(BaseFlowTest):
    def test_login_page_available(self):
        self.client.logout()
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 200)

    def test_business_page_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("parking:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_captcha_image(self):
        self.client.logout()
        response = self.client.get(reverse("accounts:captcha"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")


class VehicleApiTests(BaseFlowTest):
    def test_list_search(self):
        response = self.client.get(reverse("parking:vehicle_list"), {"q": "川A123"})
        payload = response.json()
        self.assertTrue(payload["status"])
        self.assertEqual(payload["data"]["total"], 1)

    def test_create_and_validation(self):
        response = self.post_form("parking:vehicle_save", {
            "plate_no": "川A99999", "owner_name": "李四", "phone": "13900139000",
            "vehicle_type": "small", "status": "active",
        })
        self.assertTrue(response.json()["status"])
        self.assertTrue(Vehicle.objects.filter(plate_no="川A99999").exists())

        bad = self.post_form("parking:vehicle_save", {
            "plate_no": "ABC", "owner_name": "李", "phone": "123",
            "vehicle_type": "small", "status": "active",
        }).json()
        self.assertFalse(bad["status"])
        self.assertIn("plate_no", bad["errors"])
        self.assertIn("phone", bad["errors"])

    def test_duplicate_plate(self):
        bad = self.post_form("parking:vehicle_save", {
            "plate_no": "川A12345", "owner_name": "王五", "phone": "13700137000",
            "vehicle_type": "small", "status": "active",
        }).json()
        self.assertFalse(bad["status"])
        self.assertIn("已存在", bad["errors"]["plate_no"][0])


class CardTests(BaseFlowTest):
    def test_end_before_start(self):
        payload = self.post_form("parking:card_save", {
            "vehicle": self.vehicle.id, "start_date": "2026-12-31",
            "end_date": "2026-12-01", "amount": "300", "status": "active",
        }).json()
        self.assertFalse(payload["status"])
        self.assertIn("end_date", payload["errors"])

    def test_valid_card_makes_exit_free(self):
        MonthlyCard.objects.create(vehicle=self.vehicle, start_date=now().date() - timedelta(days=1),
                                   end_date=now().date() + timedelta(days=10),
                                   amount=Decimal("300"))
        self.post_json("parking:api_entry", {"plate": "川A12345"})
        response = self.post_json("parking:api_exit", {"plate": "川A12345"}).json()
        self.assertTrue(response["status"])
        self.assertEqual(Decimal(response["data"]["amount"]), Decimal("0.00"))
        self.assertEqual(response["data"]["status"], "monthly")


class GateTests(BaseFlowTest):
    def test_entry_and_idempotent(self):
        first = self.post_json("parking:api_entry", {"plate": "川A12345"}).json()
        self.assertTrue(first["status"])
        self.assertFalse(first["data"]["idempotent"])

        second = self.post_json("parking:api_entry", {"plate": "川A12345"}).json()
        self.assertTrue(second["status"])
        self.assertTrue(second["data"]["idempotent"])
        self.assertEqual(ParkingRecord.objects.filter(plate_no="川A12345").count(), 1)

    def test_duplicate_entry_after_window(self):
        first = self.post_json("parking:api_entry", {"plate": "川A12345"}).json()
        record = ParkingRecord.objects.get(pk=first["data"]["record_id"])
        record.entry_time = now() - timedelta(minutes=10)
        record.save(update_fields=["entry_time"])

        response = self.post_json("parking:api_entry", {"plate": "川A12345"}).json()
        self.assertFalse(response["status"])
        self.assertEqual(response["code"], "DUPLICATE_ENTRY")
        self.assertTrue(Anomaly.objects.filter(anomaly_type="duplicate").exists())

    def test_lot_full(self):
        ParkingLot.objects.filter(pk=self.lot.pk).update(total_spaces=1)
        self.post_json("parking:api_entry", {"plate": "川A11111"})
        response = self.post_json("parking:api_entry", {"plate": "川A22222"}).json()
        self.assertFalse(response["status"])
        self.assertEqual(response["code"], "LOT_FULL")
        self.assertTrue(Anomaly.objects.filter(anomaly_type="full").exists())

    def test_exit_without_entry(self):
        response = self.post_json("parking:api_exit", {"plate": "川A55555"}).json()
        self.assertFalse(response["status"])
        self.assertEqual(response["code"], "NO_ENTRY")
        self.assertTrue(Anomaly.objects.filter(anomaly_type="no_entry").exists())

    def test_exit_with_manual_entry_time(self):
        entry = (now() - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M")
        response = self.post_json("parking:api_exit", {
            "plate": "川A55555", "entry_time": entry,
        }).json()
        self.assertTrue(response["status"])
        self.assertTrue(response["data"]["manual_supplement"])
        self.assertEqual(response["data"]["status"], "paid")
        # 3 小时停车：首小时 5 元 + 2 小时按 15 分钟计 8~9 个单位
        self.assertGreaterEqual(Decimal(response["data"]["amount"]), Decimal("9.00"))
        self.assertLessEqual(Decimal(response["data"]["amount"]), Decimal("9.50"))

    def test_empty_plate(self):
        response = self.post_json("parking:api_entry", {"plate": ""}).json()
        self.assertFalse(response["status"])


class RecordAndStatsTests(BaseFlowTest):
    def test_record_list_filter(self):
        self.post_json("parking:api_entry", {"plate": "川A12345"})
        payload = self.client.get(reverse("parking:record_list"),
                                  {"status": "in"}).json()
        self.assertTrue(payload["status"])
        self.assertEqual(payload["data"]["total"], 1)

    def test_export_excel(self):
        self.post_json("parking:api_entry", {"plate": "川A12345"})
        response = self.client.get(reverse("parking:record_export"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response["Content-Type"])

    def test_dashboard_stats(self):
        self.post_json("parking:api_entry", {"plate": "川A12345"})
        payload = self.client.get(reverse("parking:api_stats")).json()
        self.assertTrue(payload["status"])
        self.assertEqual(payload["data"]["overview"]["occupied"], 1)
        self.assertEqual(len(payload["data"]["income_trend"]["dates"]), 7)

    def test_handle_anomaly(self):
        self.post_json("parking:api_exit", {"plate": "川A55555"})
        anomaly = Anomaly.objects.filter(anomaly_type="no_entry").first()
        res = self.client.post(reverse("parking:anomaly_handle", args=[anomaly.id]),
                               {"note": "已补录"}, **AJAX).json()
        self.assertTrue(res["status"])
        anomaly.refresh_from_db()
        self.assertTrue(anomaly.handled)
        self.assertEqual(anomaly.handler, self.user)