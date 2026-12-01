"""Order errors. Because they are API exceptions, a view needs no extra code to turn them into replies."""
from rest_framework import status
from rest_framework.exceptions import APIException


class OrderError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "The order could not be processed."
    default_code = "order_error"


class OutOfStock(OrderError):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Not enough stock."
    default_code = "out_of_stock"


class InvalidTransition(OrderError):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "That status change is not allowed."
    default_code = "invalid_transition"
