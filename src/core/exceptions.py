"""Stable public errors. Never expose persistence or provider exceptions."""


class BusinessError(Exception):
    status = 409
    message = "Operation rejected."

    def __init__(self, message: str | None = None):
        super().__init__(message or self.message)


class ResourceNotFoundError(BusinessError):
    status = 404
    message = "Resource not found."


class OwnershipError(ResourceNotFoundError):
    pass


class RefundNotEligibleError(BusinessError):
    message = "Only delivered orders are refund-eligible."


class DuplicateRefundError(RefundNotEligibleError):
    message = "A refund is already requested or completed."


class InvalidPaymentStateError(BusinessError):
    message = "Invalid payment state."


class InsufficientRefundBalanceError(RefundNotEligibleError):
    message = "Insufficient refundable balance."


class IdempotencyConflictError(BusinessError):
    message = "Idempotency key has a different request."


class InvalidRequestError(BusinessError):
    status = 422
    message = "Invalid request."


class DatabaseOperationError(BusinessError):
    status = 503
    message = "Storage unavailable."


class OrchestrationError(BusinessError):
    status = 502
    message = "Support service unavailable."


class WorkflowConflict(BusinessError):
    message = "Workflow busy or transition not permitted."
