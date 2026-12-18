"""
DRF Serializers for Route Optimization Endpoint.
"""

import math
from rest_framework import serializers


class RouteRequestSerializer(serializers.Serializer):
    """
    Validates origin ('start'), destination ('finish'), and optional vehicle/corridor overrides.
    """
    start = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
        max_length=255,
        error_messages={
            'required': 'Parameter "start" is required.',
            'blank': 'Parameter "start" cannot be empty.',
            'max_length': 'Parameter "start" cannot exceed 255 characters.'
        }
    )
    finish = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
        max_length=255,
        error_messages={
            'required': 'Parameter "finish" is required.',
            'blank': 'Parameter "finish" cannot be empty.',
            'max_length': 'Parameter "finish" cannot exceed 255 characters.'
        }
    )
    mpg = serializers.FloatField(
        required=False,
        min_value=0.1,
        max_value=200.0,
        error_messages={
            'invalid': 'Parameter "mpg" must be a valid number.',
            'min_value': 'Parameter "mpg" must be at least 0.1.',
            'max_value': 'Parameter "mpg" cannot exceed 200.0.',
        },
    )
    max_range_miles = serializers.FloatField(
        required=False,
        min_value=1.0,
        max_value=5000.0,
        error_messages={
            'invalid': 'Parameter "max_range_miles" must be a valid number.',
            'min_value': 'Parameter "max_range_miles" must be at least 1.0.',
            'max_value': 'Parameter "max_range_miles" cannot exceed 5000.0.',
        },
    )
    corridor_miles = serializers.FloatField(
        required=False,
        min_value=0.5,
        max_value=50.0,
        error_messages={
            'invalid': 'Parameter "corridor_miles" must be a valid number.',
            'min_value': 'Parameter "corridor_miles" must be at least 0.5.',
            'max_value': 'Parameter "corridor_miles" cannot exceed 50.0.',
        },
    )

    def _reject_non_scalar_location(self, field_name: str, value: str) -> str:
        raw_val = self.initial_data.get(field_name) if isinstance(self.initial_data, dict) else None
        if isinstance(raw_val, (bool, dict, list)):
            raise serializers.ValidationError(f'Parameter "{field_name}" must be a location string.')
        return value

    def validate_start(self, value: str) -> str:
        return self._reject_non_scalar_location("start", value)

    def validate_finish(self, value: str) -> str:
        return self._reject_non_scalar_location("finish", value)

    def validate(self, attrs):
        for field in ('mpg', 'max_range_miles', 'corridor_miles'):
            if field in attrs and not math.isfinite(attrs[field]):
                raise serializers.ValidationError({field: f'Parameter "{field}" must be a finite number.'})
        return attrs
