from django.urls import path

from parking.decorators import permission_required

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("captcha/", views.captcha_view, name="captcha"),

    # 用户与权限（仅拥有 users 权限的人可见，管理员天然拥有）
    path("users/", permission_required("users")(views.user_page), name="user_page"),
    path("api/users/", permission_required("users")(views.user_list), name="user_list"),
    path("api/users/save/", permission_required("users")(views.user_save), name="user_save"),
    path("api/users/<int:pk>/reset-password/", permission_required("users")(
        views.user_reset_password), name="user_reset_password"),
    path("api/users/<int:pk>/toggle/", permission_required("users")(
        views.user_toggle), name="user_toggle"),

    # 站内消息（所有登录用户可用，只能看自己的会话）
    path("messages/", views.message_page, name="message_page"),
    path("api/messages/", views.message_list, name="message_list"),
    path("api/messages/send/", views.message_send, name="message_send"),
    path("api/messages/threads/", views.message_threads, name="message_threads"),
    path("api/messages/push/", views.message_push, name="message_push"),
]