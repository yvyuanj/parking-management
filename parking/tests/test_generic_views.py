"""类视图与通用视图：登录装饰器、ListView 分页搜索、DetailView 单条对象。"""
from django.test import TestCase
from django.urls import reverse

from accounts.models import Profile
from parking.models import BillingRule, ParkingLot, ParkingRecord, ParkingSpace, Vehicle
from parking.services import now
from parking.tests.test_new_features import Base


class GenericViewTests(Base):
    def test_list_view_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("parking:vehicle_list_view"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_list_view_paginates_and_searches(self):
        response = self.client.get(reverse("parking:vehicle_list_view"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["paginator"].per_page, 10)
        self.assertEqual(len(response.context["vehicles"]), 1)

        response = self.client.get(reverse("parking:vehicle_list_view"), {"q": "川A12345"})
        self.assertEqual(len(response.context["vehicles"]), 1)
        response = self.client.get(reverse("parking:vehicle_list_view"), {"q": "不存在的车"})
        self.assertEqual(len(response.context["vehicles"]), 0)

    def test_operator_without_permission_denied(self):
        from django.contrib.auth.models import User
        user = User.objects.create_user("viewer", password="test123456")
        Profile.objects.update_or_create(user=user, defaults={"role": "operator",
                                                             "permissions": ["gate"]})
        self.client.force_login(user)
        response = self.client.get(reverse("parking:vehicle_list_view"))
        self.assertEqual(response.status_code, 403)

    def test_detail_view_shows_record(self):
        record = ParkingRecord.objects.create(
            plate_no="川A12345", vehicle=self.vehicle, lot=self.lot, entry_time=now(),
            exit_time=now(), amount=13, duration_minutes=120, status="paid",
            billing_detail="首 60 分钟 5.00 元 + 超出 60 分钟 = 8.00 元")
        response = self.client.get(
            reverse("parking:record_detail_view", args=[record.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["record"].pk, record.pk)
        self.assertContains(response, "川A12345")

    def test_detail_view_404(self):
        response = self.client.get(reverse("parking:record_detail_view", args=[999999]))
        self.assertEqual(response.status_code, 404)

    def test_record_print_decorator_redirects(self):
        record = ParkingRecord.objects.create(
            plate_no="川A12345", lot=self.lot, entry_time=now(), status="in")
        self.client.logout()
        response = self.client.get(reverse("parking:record_print", args=[record.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/?next=", response["Location"])

        self.client.force_login(self.admin)
        response = self.client.get(reverse("parking:record_print", args=[record.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "停车出场凭条")