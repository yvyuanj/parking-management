"""账号扩展：角色（管理员 / 收费员）。"""
from django.contrib.auth.models import User
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver


class Profile(models.Model):
    ROLE_ADMIN = "admin"
    ROLE_OPERATOR = "operator"
    ROLE_CHOICES = [(ROLE_ADMIN, "管理员"), (ROLE_OPERATOR, "收费员")]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile",
                                verbose_name="用户")
    role = models.CharField("角色", max_length=16, choices=ROLE_CHOICES, default=ROLE_OPERATOR)
    phone = models.CharField("手机号", max_length=11, blank=True, default="")
    # 功能权限：存权限码列表，空列表时按角色默认值
    permissions = models.JSONField("功能权限", default=list, blank=True)

    class Meta:
        verbose_name = "用户资料"
        verbose_name_plural = "用户资料"

    def __str__(self):
        return f"{self.user.username}({self.get_role_display()})"

    @property
    def is_admin(self) -> bool:
        return self.role == self.ROLE_ADMIN or self.user.is_superuser


@receiver(post_save, sender=User)
def create_profile(sender, instance, created, **kwargs):
    if created:
        role = Profile.ROLE_ADMIN if instance.is_superuser else Profile.ROLE_OPERATOR
        Profile.objects.get_or_create(user=instance, defaults={"role": role})