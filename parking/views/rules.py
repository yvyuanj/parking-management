"""计费规则维护（版本化）。

改价不覆盖历史规则：已被停车记录引用的规则只读，修改时会生成新版本，
新版本从"生效时间"开始适用，历史账单仍指向旧版本。
"""
from django.db import transaction
from django.db.models import Count
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_POST

from parking.forms import BillingRuleForm
from parking.models import BillingRule, log_action
from utils.response import fail, form_errors, ok


def rule_page(request):
    return render(request, "rule/list.html", {"active": "rule"})


def _serialize(rule: BillingRule) -> dict:
    return {
        "id": rule.id,
        "name": rule.name,
        "version": rule.version,
        "effective_from": rule.effective_from.strftime("%Y-%m-%d %H:%M"),
        "free_minutes": rule.free_minutes,
        "first_period_minutes": rule.first_period_minutes,
        "first_period_price": str(rule.first_period_price),
        "unit_minutes": rule.unit_minutes,
        "unit_price_per_hour": str(rule.unit_price_per_hour),
        "daily_cap": str(rule.daily_cap),
        "is_active": rule.is_active,
        "used_count": getattr(rule, "used_count", 0),
    }


def rule_list(request):
    rules = (BillingRule.objects.annotate(used_count=Count("records"))
             .order_by("-effective_from", "-id"))
    return ok({
        "results": [_serialize(rule) for rule in rules],
        "active_rule": BillingRule.get_active().describe(),
        "now": timezone.now().strftime("%Y-%m-%dT%H:%M"),
    })


def _next_version() -> str:
    return f"v{BillingRule.objects.count() + 1}"


@require_POST
def rule_save(request):
    pk = request.POST.get("id")
    instance = BillingRule.objects.filter(pk=pk).first() if pk else None
    form = BillingRuleForm(request.POST, instance=instance)
    if not form.is_valid():
        return fail("请检查规则填写", errors=form_errors(form))

    with transaction.atomic():
        if instance is not None and instance.records.exists():
            # 已被账单引用 → 不覆盖，按表单值生成新版本
            old = instance
            rule = BillingRule.objects.create(
                name=form.cleaned_data["name"],
                version=form.cleaned_data.get("version") or _next_version(),
                effective_from=form.cleaned_data["effective_from"] or timezone.now(),
                free_minutes=form.cleaned_data["free_minutes"],
                first_period_minutes=form.cleaned_data["first_period_minutes"],
                first_period_price=form.cleaned_data["first_period_price"],
                unit_minutes=form.cleaned_data["unit_minutes"],
                unit_price_per_hour=form.cleaned_data["unit_price_per_hour"],
                daily_cap=form.cleaned_data["daily_cap"],
                is_active=form.cleaned_data["is_active"],
            )
            action = "计费规则改价（新版本）"
            detail = f"由「{old.name} {old.version or ''}」生成新版本 {rule.version}"
        else:
            rule = form.save(commit=False)
            if not rule.version:
                rule.version = _next_version()
            rule.save()
            action = "编辑计费规则" if pk else "新增计费规则"
            detail = (f"生效 {rule.effective_from:%Y-%m-%d %H:%M}，"
                      f"免费 {rule.free_minutes} 分钟，首段 {rule.first_period_price} 元，"
                      f"后续 {rule.unit_price_per_hour} 元/小时，封顶 {rule.daily_cap} 元")

        if rule.is_active:
            BillingRule.objects.exclude(pk=rule.pk).update(is_active=False)

    log_action(request, action, f"{rule.name} {rule.version}".strip(), detail)
    return ok({"id": rule.id, "message": "保存成功"})


@require_POST
def rule_activate(request, pk: int):
    rule = BillingRule.objects.filter(pk=pk).first()
    if rule is None:
        return fail("规则不存在")
    with transaction.atomic():
        BillingRule.objects.update(is_active=False)
        rule.is_active = True
        if rule.effective_from > timezone.now():
            rule.effective_from = timezone.now()
        rule.save(update_fields=["is_active", "effective_from"])
    log_action(request, "启用计费规则", f"{rule.name} {rule.version}".strip(),
               f"生效时间 {rule.effective_from:%Y-%m-%d %H:%M}")
    return ok({"message": f"已启用「{rule.name}」"})