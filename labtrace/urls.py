from django.contrib import admin
from django.urls import include, path

from . import views as labtrace_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", labtrace_views.landing_view, name="landing"),
    path("accounts/", include("authentication.urls")),
    path("dashboard/", include("dashboard.urls")),
    
    # Added in later steps:
    path("users/", include("users.urls")),
    path("visits/", include("access_logging.urls")),
    path("equipment/", include("equipment.urls")),
    path("incidents/", include("incidents.urls")),
    # path("incidents/", include("incidents.urls")),
]