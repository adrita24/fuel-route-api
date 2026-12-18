"""
API Views for Fuel Route Optimization.
"""

from django.db import DatabaseError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from fuel_route.models import FuelStation
from fuel_route.serializers import RouteRequestSerializer
from fuel_route.services.planner import plan_fuel_route


class HealthCheckView(APIView):
    """
    GET /api/v1/health/
    Reports service and database readiness along with loaded station count.
    """

    def get(self, request, *args, **kwargs):
        try:
            station_count = FuelStation.objects.count()
            return Response(
                {
                    "status": "ok",
                    "database": "connected",
                    "stations_loaded": station_count,
                },
                status=status.HTTP_200_OK,
            )
        except DatabaseError:
            return Response(
                {
                    "status": "degraded",
                    "database": "unavailable",
                    "stations_loaded": 0,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )


class RoutePlanView(APIView):
    """
    POST /api/v1/route/
    Calculates the optimal fuel stops along a driving route between two US locations.
    """

    def post(self, request, *args, **kwargs):
        serializer = RouteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        result = plan_fuel_route(
            start_query=data["start"],
            finish_query=data["finish"],
            mpg=data.get("mpg"),
            max_range_miles=data.get("max_range_miles"),
            corridor_miles=data.get("corridor_miles"),
        )
        return Response(result, status=status.HTTP_200_OK)
