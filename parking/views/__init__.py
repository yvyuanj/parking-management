"""视图包：按业务模块拆分。"""
from . import (  # noqa: F401
    anomaly, arrears, blacklist, card, dashboard, find, gate, generic, record, rules, space,
    vehicle,
)
from .anomaly import anomaly_handle, anomaly_list, anomaly_page, log_list, log_page
from .arrears import arrears_list, arrears_page, arrears_settle
from .blacklist import blacklist_add, blacklist_list, blacklist_page, blacklist_save
from .card import (
    card_expiring, card_extend, card_import, card_list, card_page, card_remind,
    card_renew, card_save, card_template, card_void,
)
from .dashboard import api_day_detail, api_stats, dashboard_page
from .find import api_find, find_page
from .gate import api_entry, api_exit, api_recognize, entry_page, exit_page
from .generic import RecordDetailView, VehicleListView, record_print
from .record import record_correct, record_export, record_list, record_page, record_void
from .rules import rule_activate, rule_list, rule_page, rule_save
from .space import space_list, space_page, space_toggle
from .vehicle import vehicle_delete, vehicle_list, vehicle_page, vehicle_save

__all__ = [
    "anomaly_handle", "anomaly_list", "anomaly_page", "log_list", "log_page",
    "arrears_list", "arrears_page", "arrears_settle",
    "blacklist_add", "blacklist_list", "blacklist_page", "blacklist_save",
    "card_expiring", "card_extend", "card_import", "card_list", "card_page",
    "card_remind", "card_renew", "card_save", "card_template", "card_void",
    "api_day_detail", "api_stats", "dashboard_page",
    "api_find", "find_page",
    "api_entry", "api_exit", "api_recognize", "entry_page", "exit_page",
    "RecordDetailView", "VehicleListView", "record_print",
    "record_correct", "record_export", "record_list", "record_page", "record_void",
    "rule_activate", "rule_list", "rule_page", "rule_save",
    "space_list", "space_page", "space_toggle",
    "vehicle_delete", "vehicle_list", "vehicle_page", "vehicle_save",
]