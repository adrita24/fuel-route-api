"""
Custom Exception Handler for Django REST Framework.
Formats all service and validation exceptions into the uniform schema:
  {
    "error": {
      "code": "<ERROR_CODE>",
      "message": "<Error description>"
    }
  }
"""

from rest_framework import status
from rest_framework.exceptions import MethodNotAllowed, NotFound, ParseError, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

from fuel_route.services.exceptions import ServiceException


def custom_exception_handler(exc, context):
    """
    Standardize all exception responses to {"error": {"code": ..., "message": ...}}.
    """
    if isinstance(exc, ServiceException):
        return Response(
            {
                "error": {
                    "code": exc.error_code,
                    "message": exc.message,
                }
            },
            status=exc.http_status,
        )

    response = exception_handler(exc, context)
    if response is None:
        return None

    data = response.data
    if isinstance(data, dict):
        first_key, first_val = next(iter(data.items()))
        if isinstance(first_val, list) and first_val:
            msg = str(first_val[0])
        elif first_key == "detail":
            msg = str(first_val)
        else:
            msg = f"{first_key}: {first_val}"
    elif isinstance(data, list) and data:
        msg = str(data[0])
    else:
        msg = str(data)

    if isinstance(exc, ParseError):
        err_code = "INVALID_INPUT"
    elif isinstance(exc, MethodNotAllowed):
        err_code = "METHOD_NOT_ALLOWED"
    elif isinstance(exc, NotFound):
        err_code = "NOT_FOUND"
    elif isinstance(exc, ValidationError) or response.status_code == status.HTTP_400_BAD_REQUEST:
        err_code = "MISSING_INPUT"
    else:
        err_code = "SERVICE_ERROR"

    return Response(
        {
            "error": {
                "code": err_code,
                "message": msg,
            }
        },
        status=response.status_code,
    )
