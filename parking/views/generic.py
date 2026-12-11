"""类视图与通用视图（实验四：视图使用）。

三种视图写法放在同一个模块里，便于对照：
- VehicleListView  ：ListView + 分页，替代手写分页查询；
- RecordDetailView ：DetailView，按主键取单条记录；
- record_print     ：函数视图，用 @login_required 装饰器校验登录状态。
"""
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.views.generic import DetailView, ListView

from accounts.permissions import has_permission
from parking.decorators import is_admin
from parking.models import ParkingRecord, Vehicle


class FunctionalPermissionMixin(LoginRequiredMixin):
    """在类视图上复用项目的功能权限码（permission_required 的类视图版本）。"""

    permission_code = ""

    def dispatch(self, request, *args, **kwargs):
        # LoginRequiredMixin 会先把匿名用户重定向到 /login/?next=...
        if not request.user.is_authenticated:
            return super().dispatch(request, *args, **kwargs)
        if not (is_admin(request.user) or has_permission(request.user, self.permission_code)):
            raise PermissionDenied("没有该功能的访问权限")
        return super().dispatch(request, *args, **kwargs)


class VehicleListView(FunctionalPermissionMixin, ListView):
    """车辆列表：GET 参数 q 搜索，page 分页，每页 10 条。"""

    model = Vehicle
    template_name = "generic/vehicle_list.html"
    context_object_name = "vehicles"
    paginate_by = 10
    permission_code = "vehicles"

    def get_queryset(self):
        qs = Vehicle.objects.order_by("-created_at")
        keyword = (self.request.GET.get("q") or "").strip()
        if keyword:
            from django.db.models import Q
            qs = qs.filter(Q(plate_no__icontains=keyword)
                           | Q(owner_name__icontains=keyword)
                           | Q(phone__icontains=keyword))
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["keyword"] = (self.request.GET.get("q") or "").strip()
        context["total"] = context["paginator"].count if context.get("paginator") else 0
        return context


class RecordDetailView(FunctionalPermissionMixin, DetailView):
    """单条停车记录详情：金额、计费明细、分日台账、车位。"""

    model = ParkingRecord
    template_name = "generic/record_detail.html"
    context_object_name = "record"
    permission_code = "records"

    def get_queryset(self):
        return (ParkingRecord.objects
                .select_related("vehicle", "space", "rule", "operator")
                .prefetch_related("day_fees"))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["day_fees"] = self.object.day_fees.order_by("day")
        return context


@login_required(login_url="/login/")
def record_print(request, pk):
    """函数视图 + 装饰器：未登录访问会被重定向到登录页，登录后回到原地址。"""
    record = get_object_or_404(
        ParkingRecord.objects.select_related("vehicle", "space"), pk=pk)
    return render(request, "generic/record_print.html", {
        "record": record,
        "client_ip": request.META.get("REMOTE_ADDR"),
        "user_agent": request.META.get("HTTP_USER_AGENT", ""),
        "is_ajax": request.headers.get("x-requested-with") == "XMLHttpRequest",
    })