"""车位一致性：修复在场车辆无车位、释放僵尸占用。"""
from io import StringIO

from django.core.management import call_command

from parking.models import ParkingRecord, ParkingSpace
from parking.services import now
from parking.tests.test_new_features import Base


class RepairSpaceTests(Base):
    def test_repair_binds_missing_space(self):
        ParkingRecord.objects.create(plate_no="川C99999", lot=self.lot, entry_time=now(),
                                     status=ParkingRecord.STATUS_IN, entry_source="manual")
        call_command("repair_spaces", "--apply", stdout=StringIO())
        record = ParkingRecord.objects.get(plate_no="川C99999")
        self.assertIsNotNone(record.space)
        self.assertEqual(record.space.status, "used")
        self.assertEqual(record.space.current_record_id, record.id)

    def test_repair_releases_stale_space(self):
        space = ParkingSpace.objects.get(code="A-01")
        space.status = "used"
        space.save(update_fields=["status"])
        call_command("repair_spaces", "--apply", stdout=StringIO())
        space.refresh_from_db()
        self.assertEqual(space.status, "free")
        self.assertIsNone(space.current_record_id)

    def test_dry_run_changes_nothing(self):
        ParkingRecord.objects.create(plate_no="川C99998", lot=self.lot, entry_time=now(),
                                     status=ParkingRecord.STATUS_IN, entry_source="manual")
        call_command("repair_spaces", stdout=StringIO())
        record = ParkingRecord.objects.get(plate_no="川C99998")
        self.assertIsNone(record.space)
        self.assertEqual(ParkingSpace.objects.filter(status="used").count(), 0)