"""表单与校验（ModelForm 负责字段级错误）。"""
import logging
import re
from io import BytesIO

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile

from .models import BillingRule, MonthlyCard, Vehicle

logger = logging.getLogger(__name__)

MAX_PHOTO_BYTES = 5 * 1024 * 1024

# 中国车牌：省份简称 + 发牌机关字母 + 5~6 位序号，兼容新能源/挂/学/警/港澳
PLATE_PATTERN = re.compile(
    r"^[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼使领]"
    r"[A-HJ-NP-Z]"
    r"(?:[A-HJ-NP-Z0-9]{5}|[A-HJ-NP-Z0-9]{6}|[A-HJ-NP-Z0-9]{4}[挂学警港澳])$"
)
PHONE_PATTERN = re.compile(r"^1[3-9]\d{9}$")


def normalize_plate(value: str) -> str:
    return (value or "").replace(" ", "").replace("·", "").strip().upper()


class VehicleForm(forms.ModelForm):
    class Meta:
        model = Vehicle
        fields = ["plate_no", "owner_name", "phone", "vehicle_type", "status", "photo", "remark",
                  "is_blacklisted", "blacklist_reason", "free_type", "free_reason"]
        widgets = {
            "plate_no": forms.TextInput(attrs={"class": "form-control", "placeholder": "如 川A12345",
                                               "maxlength": "8"}),
            "owner_name": forms.TextInput(attrs={"class": "form-control", "placeholder": "车主姓名"}),
            "phone": forms.TextInput(attrs={"class": "form-control", "placeholder": "11 位手机号"}),
            "vehicle_type": forms.Select(attrs={"class": "form-select"}),
            "status": forms.Select(attrs={"class": "form-select"}),
            "photo": forms.ClearableFileInput(attrs={"class": "form-control", "accept": "image/*"}),
            "remark": forms.TextInput(attrs={"class": "form-control", "placeholder": "选填"}),
            "is_blacklisted": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "blacklist_reason": forms.TextInput(attrs={"class": "form-control",
                                                        "placeholder": "如：欠费逃费、违规停放"}),
            "free_type": forms.Select(attrs={"class": "form-select"}),
            "free_reason": forms.TextInput(attrs={"class": "form-control",
                                                  "placeholder": "如：校长用车、上级视察"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 名单/免费信息属于可选开关，未提交时按"正常收费、非黑名单"处理
        self.fields["free_type"].required = False
        self.fields["is_blacklisted"].required = False

    def clean_free_type(self):
        return self.cleaned_data.get("free_type") or "none"

    def clean_plate_no(self):
        plate = normalize_plate(self.cleaned_data.get("plate_no"))
        if not PLATE_PATTERN.match(plate):
            raise ValidationError("车牌号格式不正确，请输入如 川A12345 的合法车牌")
        qs = Vehicle.objects.filter(plate_no=plate)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError("该车牌已存在档案，请勿重复添加")
        return plate

    def clean_phone(self):
        phone = (self.cleaned_data.get("phone") or "").strip()
        if not PHONE_PATTERN.match(phone):
            raise ValidationError("请输入合法的 11 位手机号")
        return phone

    def clean_owner_name(self):
        name = (self.cleaned_data.get("owner_name") or "").strip()
        if len(name) < 2:
            raise ValidationError("车主姓名至少 2 个字符")
        return name

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if photo and getattr(photo, "size", 0) > MAX_PHOTO_BYTES:
            raise ValidationError("车辆照片不能超过 5MB，请压缩后重新上传")
        return photo

    def save(self, commit=True):
        vehicle = super().save(commit=False)
        if commit:
            vehicle.save()
            self._build_thumbnail(vehicle)
        return vehicle

    def _build_thumbnail(self, vehicle):
        """上传新照片时生成 240px 缩略图，列表页不再下载原图。"""
        if "photo" not in self.files or not vehicle.photo:
            return
        try:
            from PIL import Image

            vehicle.photo.open("rb")
            image = Image.open(vehicle.photo).convert("RGB")
            image.thumbnail((240, 240))
            buffer = BytesIO()
            image.save(buffer, format="JPEG", quality=82)
            vehicle.photo_thumb.save(
                f"thumb-{vehicle.pk}.jpg", ContentFile(buffer.getvalue()), save=True
            )
        except Exception:                       # noqa: BLE001
            # 缩略图失败不影响主流程，列表回退用原图
            logger.warning("车辆照片缩略图生成失败：pk=%s", vehicle.pk, exc_info=True)


class MonthlyCardForm(forms.ModelForm):
    class Meta:
        model = MonthlyCard
        fields = ["vehicle", "card_type", "start_date", "end_date", "amount", "status", "remark"]
        widgets = {
            "vehicle": forms.Select(attrs={"class": "form-select"}),
            "card_type": forms.Select(attrs={"class": "form-select"}),
            "start_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "end_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "amount": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
            "status": forms.Select(attrs={"class": "form-select"}),
            "remark": forms.TextInput(attrs={"class": "form-control", "placeholder": "选填"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["vehicle"].queryset = Vehicle.objects.filter(status="active").order_by("plate_no")
        self.fields["start_date"].input_formats = ["%Y-%m-%d"]
        self.fields["end_date"].input_formats = ["%Y-%m-%d"]

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start_date"), cleaned.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "到期日期不能早于生效日期")
        amount = cleaned.get("amount")
        if amount is not None and amount < 0:
            self.add_error("amount", "金额不能为负数")
        return cleaned


class BillingRuleForm(forms.ModelForm):
    class Meta:
        model = BillingRule
        fields = ["name", "version", "effective_from", "free_minutes", "first_period_minutes",
                  "first_period_price", "unit_minutes", "unit_price_per_hour", "daily_cap",
                  "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "version": forms.TextInput(attrs={"class": "form-control",
                                              "placeholder": "如 v2（留空自动生成）"}),
            "effective_from": forms.DateTimeInput(attrs={"class": "form-control",
                                                         "type": "datetime-local"},
                                                  format="%Y-%m-%dT%H:%M"),
            "free_minutes": forms.NumberInput(attrs={"class": "form-control", "min": "0"}),
            "first_period_minutes": forms.NumberInput(attrs={"class": "form-control", "min": "1"}),
            "first_period_price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "unit_minutes": forms.NumberInput(attrs={"class": "form-control", "min": "1"}),
            "unit_price_per_hour": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "daily_cap": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["effective_from"].input_formats = [
            "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S",
        ]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("first_period_minutes", 0) < cleaned.get("free_minutes", 0):
            self.add_error("first_period_minutes", "首段时长不能小于免费时长")
        if cleaned.get("unit_minutes", 0) > 60:
            self.add_error("unit_minutes", "计费单位不建议大于 60 分钟")
        return cleaned