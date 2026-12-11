"""安全与健壮性回归测试：开放重定向、媒体鉴权、并发/幂等相关修复。"""
import os
import shutil
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from parking.models import (Anomaly, BillingRule, MonthlyCard, ParkingLot, ParkingRecord,
                            Vehicle)
from parking.services import now, scan_overtime

AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


class HardeningBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser("tester", password="test123456")
        cls.lot = ParkingLot.objects.create(name="测试车场", total_spaces=5)
        BillingRule.objects.create(name="默认", free_minutes=15, first_period_minutes=60,
                                   first_period_price=Decimal("5.00"), unit_minutes=15,
                                   unit_price_per_hour=Decimal("2.00"), daily_cap=Decimal("30.00"),
                                   is_active=True)
        cls.vehicle = Vehicle.objects.create(plate_no="川A12345", owner_name="张三",
                                             phone="13800138000", vehicle_type="small")

    def setUp(self):
        self.client.force_login(self.user)

    def post_json(self, name, payload):
        return self.client.post(reverse(name), data=payload, **AJAX)


class LoginRedirectTests(HardeningBase):
    def test_external_next_is_rejected(self):
        client = Client()
        with patch("accounts.views.captcha_util.verify", return_value=True):
            payload = client.post(reverse("accounts:login"), {
                "username": "tester", "password": "test123456",
                "captcha": "1234", "next": "//evil.com",
            }, **AJAX).json()
        self.assertTrue(payload["status"])
        self.assertEqual(payload["data"]["redirect"], reverse("parking:dashboard"))

    def test_internal_next_still_works(self):
        client = Client()
        target = reverse("parking:record_page")
        with patch("accounts.views.captcha_util.verify", return_value=True):
            payload = client.post(reverse("accounts:login"), {
                "username": "tester", "password": "test123456",
                "captcha": "1234", "next": target,
            }, **AJAX).json()
        self.assertEqual(payload["data"]["redirect"], target)


class MediaAuthTests(HardeningBase):
    def setUp(self):
        super().setUp()
        self.folder = os.path.join(str(settings.MEDIA_ROOT), "test-media")
        os.makedirs(self.folder, exist_ok=True)
        self.file_path = os.path.join(self.folder, "sample.jpg")
        with open(self.file_path, "wb") as fh:
            fh.write(b"\xff\xd8\xff\xd9")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)
        super().tearDown()

    def test_anonymous_cannot_read_media(self):
        anon = Client()
        response = anon.get("/media/test-media/sample.jpg")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_logged_in_can_read_media(self):
        response = self.client.get("/media/test-media/sample.jpg")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")


class AnomalyMergeTests(HardeningBase):
    def test_duplicate_entry_merges(self):
        self.post_json("parking:api_entry", {"plate": "川A12345"})
        record = ParkingRecord.objects.get(plate_no="川A12345")
        record.entry_time = now() - timedelta(minutes=10)
        record.save(update_fields=["entry_time"])

        for _ in range(3):
            self.post_json("parking:api_entry", {"plate": "川A12345"})

        items = Anomaly.objects.filter(anomaly_type="duplicate")
        self.assertEqual(items.count(), 1)
        self.assertEqual(items.first().repeat_count, 3)

    def test_no_entry_merges(self):
        for _ in range(2):
            self.post_json("parking:api_exit", {"plate": "川A77777"})
        items = Anomaly.objects.filter(anomaly_type="no_entry")
        self.assertEqual(items.count(), 1)
        self.assertEqual(items.first().repeat_count, 2)


class BillingConsistencyTests(HardeningBase):
    def test_monthly_duration_rounds_up(self):
        MonthlyCard.objects.create(vehicle=self.vehicle,
                                   start_date=now().date() - timedelta(days=1),
                                   end_date=now().date() + timedelta(days=30),
                                   amount=Decimal("300"))
        self.post_json("parking:api_entry", {"plate": "川A12345"})
        record = ParkingRecord.objects.get(plate_no="川A12345")
        record.entry_time = now() - timedelta(seconds=90)
        record.save(update_fields=["entry_time"])

        payload = self.post_json("parking:api_exit", {"plate": "川A12345"}).json()
        self.assertTrue(payload["status"])
        # 90 秒应与临停一致：向上取整为 2 分钟
        self.assertEqual(payload["data"]["duration_minutes"], 2)

    def test_backfill_too_old_rejected(self):
        too_old = (now() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M")
        payload = self.post_json("parking:api_exit", {
            "plate": "川A88888", "entry_time": too_old,
        }).json()
        self.assertFalse(payload["status"])
        self.assertEqual(payload["code"], "INVALID_ENTRY_TIME")


class OvertimeScanTests(HardeningBase):
    def test_scan_is_idempotent(self):
        self.post_json("parking:api_entry", {"plate": "川A12345"})
        ParkingRecord.objects.filter(plate_no="川A12345").update(
            entry_time=now() - timedelta(hours=30))
        self.assertEqual(scan_overtime(), 1)
        self.assertEqual(scan_overtime(), 0)
        self.assertEqual(Anomaly.objects.filter(anomaly_type="overtime").count(), 1)


class VehicleQueryTests(HardeningBase):
    def test_list_avoids_n_plus_one(self):
        MonthlyCard.objects.create(vehicle=self.vehicle,
                                   start_date=now().date() - timedelta(days=1),
                                   end_date=now().date() + timedelta(days=10),
                                   amount=Decimal("300"))
        with CaptureQueriesContext(connection) as ctx:
            payload = self.client.get(reverse("parking:vehicle_list")).json()
        self.assertTrue(payload["data"]["results"][0]["has_card"])
        # 分页统计 + 列表 + 计数，固定 3 条左右，不再随车辆数增长
        self.assertLessEqual(len(ctx.captured_queries), 4, ctx.captured_queries)