from django.urls import path

from truckwx.api import views

urlpatterns = [
    path("health", views.health, name="health"),
    path("places", views.places, name="places"),
    path("routes", views.routes, name="routes"),
    path("assessments", views.assessments, name="assessments"),
    path("heatmap", views.heatmap, name="heatmap"),
]
