"""业务路由。"""
from django.urls import path

from . import views
from .decorators import permission_required

app_name = "parking"


def perm(code):
    return permission_required(code)


urlpatterns = [
    # 看板
    path("", perm("dashboard")(views.dashboard_page), name="dashboard"),
    path("api/stats/", views.api_stats, name="api_stats"),
    path("api/stats/day/", views.api_day_detail, name="api_day_detail"),

    # 车辆档案
    path("vehicles/", perm("vehicles")(views.vehicle_page), name="vehicle_page"),
    path("api/vehicles/", views.vehicle_list, name="vehicle_list"),
    path("api/vehicles/save/", perm("vehicles")(views.vehicle_save), name="vehicle_save"),
    path("api/vehicles/<int:pk>/delete/", perm("vehicles")(views.vehicle_delete),
         name="vehicle_delete"),

    # 卡管理（月卡/周卡/季卡/年卡）
    path("cards/", perm("cards")(views.card_page), name="card_page"),
    path("api/cards/", views.card_list, name="card_list"),
    path("api/cards/save/", perm("cards")(views.card_save), name="card_save"),
    path("api/cards/<int:pk>/void/", perm("cards")(views.card_void), name="card_void"),
    path("api/cards/import/", perm("cards")(views.card_import), name="card_import"),
    path("api/cards/expiring/", views.card_expiring, name="card_expiring"),
    path("api/cards/renew/", perm("cards")(views.card_renew), name="card_renew"),
    path("api/cards/extend/", perm("cards")(views.card_extend), name="card_extend"),
    path("api/cards/remind/", perm("cards")(views.card_remind), name="card_remind"),
    path("cards/template/", perm("cards")(views.card_template), name="card_template"),

    # 进出场
    path("gate/entry/", perm("gate")(views.entry_page), name="entry_page"),
    path("gate/exit/", perm("gate")(views.exit_page), name="exit_page"),
    path("api/gate/recognize/", perm("gate")(views.api_recognize), name="api_recognize"),
    path("api/gate/entry/", perm("gate")(views.api_entry), name="api_entry"),
    path("api/gate/exit/", perm("gate")(views.api_exit), name="api_exit"),

    # 停车记录
    path("records/", perm("records")(views.record_page), name="record_page"),
    path("api/records/", views.record_list, name="record_list"),
    path("records/export/", perm("records")(views.record_export), name="record_export"),
    path("api/records/void/", perm("records")(views.record_void), name="record_void"),
    path("api/records/<int:pk>/correct/", perm("records")(views.record_correct),
         name="record_correct"),

    # 反向寻车
    path("find/", perm("find")(views.find_page), name="find_page"),
    path("api/find/", perm("find")(views.api_find), name="api_find"),

    # 黑白名单与免费用车
    path("blacklist/", perm("blacklist")(views.blacklist_page), name="blacklist_page"),
    path("api/blacklist/", views.blacklist_list, name="blacklist_list"),
    path("api/blacklist/save/", perm("blacklist")(views.blacklist_save),
         name="blacklist_save"),
    path("api/blacklist/add/", perm("blacklist")(views.blacklist_add),
         name="blacklist_add"),

    # 欠费逃费清单
    path("arrears/", perm("arrears")(views.arrears_page), name="arrears_page"),
    path("api/arrears/", views.arrears_list, name="arrears_list"),
    path("api/arrears/<int:pk>/settle/", perm("arrears")(views.arrears_settle),
         name="arrears_settle"),

    # 异常台账
    path("anomalies/", perm("anomaly")(views.anomaly_page), name="anomaly_page"),
    path("api/anomalies/", views.anomaly_list, name="anomaly_list"),
    path("api/anomalies/<int:pk>/handle/", perm("anomaly")(views.anomaly_handle),
         name="anomaly_handle"),

    # 车位管理
    path("spaces/", perm("spaces")(views.space_page), name="space_page"),
    path("api/spaces/", views.space_list, name="space_list"),
    path("api/spaces/<int:pk>/toggle/", perm("spaces")(views.space_toggle),
         name="space_toggle"),

    # 计费规则（版本化）
    path("rules/", perm("rules")(views.rule_page), name="rule_page"),
    path("api/rules/", views.rule_list, name="rule_list"),
    path("api/rules/save/", perm("rules")(views.rule_save), name="rule_save"),
    path("api/rules/<int:pk>/activate/", perm("rules")(views.rule_activate),
         name="rule_activate"),

    # 操作日志
    path("logs/", perm("logs")(views.log_page), name="log_page"),
    path("api/logs/", perm("logs")(views.log_list), name="log_list"),

    # 类视图与通用视图（实验四：视图使用）
    path("class/vehicles/", views.VehicleListView.as_view(), name="vehicle_list_view"),
    path("class/records/<int:pk>/", views.RecordDetailView.as_view(), name="record_detail_view"),
    path("class/records/<int:pk>/print/", views.record_print, name="record_print"),
]