"""
Risk Manager — enforces daily loss limits and R:R minimums server-side.
Acts as a second layer of protection on top of the Pine Script filters.
"""

import logging
from datetime import date
from typing import Optional

log = logging.getLogger(__name__)


class RiskManager:
    def __init__(
        self,
        max_risk_per_trade: float = 35.0,
        max_daily_loss: float = 105.0,
        min_rr: float = 3.0,
    ):
        self.max_risk_per_trade = max_risk_per_trade
        self.max_daily_loss     = max_daily_loss
        self.min_rr             = min_rr

        self._daily_pnl:   float = 0.0
        self._trade_count: int   = 0
        self._last_reset:  date  = date.today()

    def _reset_if_new_day(self) -> None:
        today = date.today()
        if today != self._last_reset:
            log.info(f"New trading day — resetting PnL. "
                     f"Yesterday: {self._daily_pnl:+.2f} over {self._trade_count} trades.")
            self._daily_pnl   = 0.0
            self._trade_count = 0
            self._last_reset  = today

    # ── Public API ──────────────────────────────────────────────────────────
    def daily_limit_breached(self) -> bool:
        self._reset_if_new_day()
        breached = self._daily_pnl <= -self.max_daily_loss
        if breached:
            log.warning(f"Daily loss limit breached: {self._daily_pnl:.2f}")
        return breached

    def validate_rr(
        self,
        action: str,
        entry: Optional[float],
        stop_loss: Optional[float],
        take_profit: Optional[float],
    ) -> bool:
        """Return True if the trade meets the minimum R:R ratio."""
        if not all([entry, stop_loss, take_profit]):
            # Can't validate without prices — allow through (Pine Script already filtered)
            return True

        if action == "buy":
            risk   = entry - stop_loss
            reward = take_profit - entry
        else:
            risk   = stop_loss - entry
            reward = entry - take_profit

        if risk <= 0:
            log.warning(f"Invalid risk (≤0): entry={entry} sl={stop_loss}")
            return False

        rr = reward / risk
        valid = rr >= self.min_rr
        log.info(f"R:R check: {rr:.2f} (min {self.min_rr}) → {'PASS' if valid else 'FAIL'}")
        return valid

    def record_trade(
        self,
        action: str,
        entry: Optional[float],
        stop_loss: Optional[float],
    ) -> None:
        """
        Record a submitted trade for daily tracking.
        Actual PnL is updated when the trade closes (see update_pnl).
        """
        self._trade_count += 1
        log.info(f"Trade #{self._trade_count} recorded. Daily PnL so far: {self._daily_pnl:+.2f}")

    def update_pnl(self, realized_pnl: float) -> None:
        """Call this when a position closes to update daily PnL tracking."""
        self._reset_if_new_day()
        self._daily_pnl += realized_pnl
        log.info(f"PnL updated: {realized_pnl:+.2f} | Daily total: {self._daily_pnl:+.2f}")

    @property
    def daily_pnl(self) -> float:
        return self._daily_pnl

    @property
    def trade_count(self) -> int:
        return self._trade_count
