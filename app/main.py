"""
OTE + FVG Trading Bot — Webhook Server
Receives alerts from TradingView and executes orders via Tradovate REST API.
"""

import os
import logging
from fastapi import FastAPI, Request, HTTPException, Header
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
import uvicorn

from app.tradovate import TradovateClient
from app.models import WebhookPayload
from app.risk import RiskManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
log = logging.getLogger(__name__)

# ── Startup / shutdown ──────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Bot starting — authenticating with Tradovate...")
    await app.state.tradovate.authenticate()
    log.info("Tradovate authenticated. Bot is live.")
    yield
    log.info("Bot shutting down.")

app = FastAPI(title="OTE+FVG Bot", lifespan=lifespan)

# Singletons attached to app state
app.state.tradovate = TradovateClient(
    username=os.environ["TRADOVATE_USERNAME"],
    password=os.environ["TRADOVATE_PASSWORD"],
    app_id=os.environ["TRADOVATE_APP_ID"],
    app_version=os.environ.get("TRADOVATE_APP_VERSION", "1.0"),
    live=os.environ.get("TRADOVATE_LIVE", "false").lower() == "true"
)
app.state.risk = RiskManager(
    max_risk_per_trade=float(os.environ.get("MAX_RISK_PER_TRADE", "35")),
    max_daily_loss=float(os.environ.get("MAX_DAILY_LOSS", "105")),
)

WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "")


# ── Health check ────────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok", "live_mode": app.state.tradovate.live}


# ── Main webhook endpoint ───────────────────────────────────────────────────
@app.post("/webhook")
async def webhook(
    payload: WebhookPayload,
    request: Request,
    x_webhook_secret: str = Header(default="")
):
    # Verify secret token (set in TradingView alert → Message header)
    if WEBHOOK_SECRET and x_webhook_secret != WEBHOOK_SECRET:
        log.warning("Unauthorized webhook attempt")
        raise HTTPException(status_code=401, detail="Invalid secret")

    tv = app.state.tradovate
    risk = app.state.risk

    log.info(f"Signal received: {payload.action} {payload.symbol} | "
             f"SL={payload.stop_loss} TP={payload.take_profit}")

    # ── Daily loss circuit breaker ──────────────────────────────────────────
    if risk.daily_limit_breached():
        log.warning("Daily loss limit hit — rejecting signal")
        return JSONResponse({"status": "rejected", "reason": "daily_loss_limit"})

    # ── Flatten (emergency close all) ──────────────────────────────────────
    if payload.action == "flatten":
        result = await tv.flatten_positions(payload.symbol)
        log.info(f"Flatten executed: {result}")
        return JSONResponse({"status": "flattened", "result": result})

    # ── Validate R:R before sending ─────────────────────────────────────────
    if payload.stop_loss and payload.take_profit:
        if not risk.validate_rr(payload.action, payload.entry_price,
                                payload.stop_loss, payload.take_profit):
            log.warning("Signal rejected — R:R below minimum threshold")
            return JSONResponse({"status": "rejected", "reason": "rr_too_low"})

    # ── Place order ─────────────────────────────────────────────────────────
    try:
        order = await tv.place_order(
            symbol=payload.symbol,
            action=payload.action,
            quantity=payload.quantity,
            stop_loss=payload.stop_loss,
            take_profit=payload.take_profit,
            take_profit2=payload.take_profit2,
            take_profit3=payload.take_profit3,
        )
        risk.record_trade(payload.action, payload.entry_price, payload.stop_loss)
        log.info(f"Order placed: {order}")
        return JSONResponse({"status": "filled", "order": order})

    except Exception as e:
        log.error(f"Order failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
