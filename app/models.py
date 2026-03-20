"""
Pydantic models — defines what TradingView must send in the alert JSON.
"""

from pydantic import BaseModel, field_validator
from typing import Optional, Literal


class WebhookPayload(BaseModel):
    # Required
    action: Literal["buy", "sell", "flatten"]
    symbol: str                          # e.g. "MNQH5" or "ESH5"

    # Optional — provided by Pine Script alert message
    quantity: int = 1
    entry_price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None   # TP1
    take_profit2: Optional[float] = None  # TP2
    take_profit3: Optional[float] = None  # TP3
    comment: Optional[str] = None

    @field_validator("symbol")
    @classmethod
    def uppercase_symbol(cls, v: str) -> str:
        return v.upper().strip()

    @field_validator("quantity")
    @classmethod
    def positive_qty(cls, v: int) -> int:
        if v < 1:
            raise ValueError("Quantity must be at least 1")
        return v
