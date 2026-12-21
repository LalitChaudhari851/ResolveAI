from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Key = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:-]{1,128}$")]


class RefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    order_id: int = Field(gt=0, le=2147483647, strict=True)
    reason: str = Field(min_length=1, max_length=300)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    currency: Literal["USD", "INR", "EUR"] | None = None

    @field_validator("amount", mode="before")
    @classmethod
    def exact_amount(cls, value):
        if value is not None and not isinstance(value, (Decimal, str)):
            raise ValueError("Supply a decimal string.")
        return value


class RefundResult(BaseModel):
    success: Literal[True] = True
    order_id: int
    refund_id: int
    amount: Decimal
    currency: str
    status: Literal["requested", "completed"]
