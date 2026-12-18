"""
URL patterns for the fuel_route application.
"""

from django.urls import path
from fuel_route.views import HealthCheckView, RoutePlanView

urlpatterns = [
    path("health/", HealthCheckView.as_view(), name="health-check"),
    path("route/", RoutePlanView.as_view(), name="route-plan"),
]
