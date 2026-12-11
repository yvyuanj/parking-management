from django.contrib import admin

from .models import (Anomaly, BillingRule, MonthlyCard, OperationLog, ParkingLot,
                     ParkingRecord, ParkingSpace, Vehicle)


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ("plate_no", "owner_name", "phone", "vehicle_type", "status", "created_at")
    search_fields = ("plate_no", "owner_name", "phone")
    list_filter = ("vehicle_type", "status")


@admin.register(MonthlyCard)
class MonthlyCardAdmin(admin.ModelAdmin):
    list_display = ("vehicle", "start_date", "end_date", "amount", "status")
    search_fields = ("vehicle__plate_no",)
    list_filter = ("status",)


@admin.register(ParkingRecord)
class ParkingRecordAdmin(admin.ModelAdmin):
    list_display = ("plate_no", "entry_time", "exit_time", "duration_minutes", "amount",
                    "status", "operator")
    search_fields = ("plate_no",)
    list_filter = ("status", "entry_source", "exit_source")
    date_hierarchy = "entry_time"


@admin.register(BillingRule)
class BillingRuleAdmin(admin.ModelAdmin):
    list_display = ("name", "free_minutes", "first_period_price", "unit_price_per_hour",
                    "daily_cap", "is_active")


@admin.register(ParkingLot)
class ParkingLotAdmin(admin.ModelAdmin):
    list_display = ("name", "total_spaces", "address")


@admin.register(ParkingSpace)
class ParkingSpaceAdmin(admin.ModelAdmin):
    list_display = ("code", "lot", "status")
    list_filter = ("status",)


@admin.register(Anomaly)
class AnomalyAdmin(admin.ModelAdmin):
    list_display = ("plate_no", "anomaly_type", "handled", "handler", "created_at")
    list_filter = ("anomaly_type", "handled")
    search_fields = ("plate_no",)


@admin.register(OperationLog)
class OperationLogAdmin(admin.ModelAdmin):
    list_display = ("user", "action", "target", "ip", "created_at")
    search_fields = ("action", "target", "detail")