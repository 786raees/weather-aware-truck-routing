from django.urls import include, path, re_path

from config.spa import spa_index
from truckwx.api.views import not_found

urlpatterns = [
    path("api/v1/", include("truckwx.api.urls")),
    re_path(r"^api(?:/|$)", not_found),  # any unmatched API path, `/api` too, in DEBUG or not
    re_path(r"^(?!api(?:/|$))", spa_index),
]
