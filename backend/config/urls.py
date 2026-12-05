from django.urls import include, path, re_path

from config.spa import spa_index

urlpatterns = [
    path("api/v1/", include("truckwx.api.urls")),
    re_path(r"^(?!api/)", spa_index),
]
