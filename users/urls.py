from django.urls import path, reverse_lazy

from . import views
from .forms import LabTracePasswordChangeForm

app_name = "users"

urlpatterns = [
    path("me/", views.ProfileDetailView.as_view(), name="profile"),
    path("me/edit/", views.ProfileUpdateView.as_view(), name="profile_edit"),
    path("manage/", views.user_list_view, name="manage_list"),
    path("manage/<int:pk>/role/", views.change_role_view, name="manage_role"),
    path("manage/<int:pk>/toggle-active/", views.toggle_active_view, name="manage_toggle"),
    path(
        "password-change/",
        views.LabTracePasswordChangeView.as_view(
            form_class=LabTracePasswordChangeForm,
            template_name="users/password_change.html",
            success_url=reverse_lazy("users:profile"),
        ),
        name="password_change",
    ),
]