"""
Tradovate REST API client.
Handles authentication (access token + auto-renew) and order execution.
Docs: https://api.tradovate.com
"""

import asyncio
import logging
import time
from typing import Optional

import httpx

log = logging.getLogger(__name__)

LIVE_URL  = "https://live.tradovateapi.com/v1"
DEMO_URL  = "https://demo.tradovateapi.com/v1"


class TradovateClient:
    def __init__(
        self,
        username: str,
        password: str,
        app_id: str,
        app_version: str = "1.0",
        live: bool = False,
    ):
        self.username    = username
        self.password    = password
        self.app_id      = app_id
        self.app_version = app_version
        self.live        = live
        self.base_url    = LIVE_URL if live else DEMO_URL

        self._access_token:    Optional[str] = None
        self._token_expiry:    float = 0
        self._account_id:      Optional[int] = None
        self._client = httpx.AsyncClient(timeout=10.0)

    # ── Auth ────────────────────────────────────────────────────────────────
    async def authenticate(self) -> None:
        """Obtain access token from Tradovate."""
        url = f"{self.base_url}/auth/accesstokenrequest"
        payload = {
            "name":       self.username,
            "password":   self.password,
            "appId":      self.app_id,
            "appVersion": self.app_version,
            "cid":        0,
            "sec":        "",
        }
        resp = await self._client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()

        if "errorText" in data:
            raise RuntimeError(f"Tradovate auth failed: {data['errorText']}")

        self._access_token = data["accessToken"]
        # Token valid for ~80 min — renew at 70 min
        self._token_expiry = time.time() + 70 * 60
        self._account_id   = data.get("userId")
        log.info(f"Authenticated. Account ID: {self._account_id} | "
                 f"Mode: {'LIVE' if self.live else 'DEMO'}")

        # Fetch actual account id
        await self._fetch_account_id()

    async def _fetch_account_id(self) -> None:
        accounts = await self._get("/account/list")
        if accounts:
            self._account_id = accounts[0]["id"]
            log.info(f"Using account ID: {self._account_id}")

    async def _ensure_auth(self) -> None:
        """Re-authenticate if token is expired."""
        if time.time() >= self._token_expiry:
            log.info("Token expired — re-authenticating...")
            await self.authenticate()

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self._access_token}",
            "Content-Type":  "application/json",
        }

    # ── HTTP helpers ────────────────────────────────────────────────────────
    async def _get(self, path: str) -> dict:
        await self._ensure_auth()
        resp = await self._client.get(
            f"{self.base_url}{path}", headers=self._headers()
        )
        resp.raise_for_status()
        return resp.json()

    async def _post(self, path: str, body: dict) -> dict:
        await self._ensure_auth()
        resp = await self._client.post(
            f"{self.base_url}{path}", json=body, headers=self._headers()
        )
        resp.raise_for_status()
        return resp.json()

    # ── Contract lookup ─────────────────────────────────────────────────────
    async def get_contract_id(self, symbol: str) -> int:
        """Resolve symbol string (e.g. MNQH5) to Tradovate contract ID."""
        data = await self._get(f"/contract/find?name={symbol}")
        if not data or "id" not in data:
            raise ValueError(f"Contract not found: {symbol}")
        return data["id"]

    # ── Order placement ─────────────────────────────────────────────────────
    async def place_order(
        self,
        symbol: str,
        action: str,           # "buy" or "sell"
        quantity: int = 1,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
        take_profit2: Optional[float] = None,
        take_profit3: Optional[float] = None,
    ) -> dict:
        contract_id = await self.get_contract_id(symbol)
        side = "Buy" if action == "buy" else "Sell"

        # Split quantity across 3 partials if TPs are set
        if take_profit2 and take_profit3 and quantity >= 3:
            qty1 = round(quantity * 0.34)
            qty2 = round(quantity * 0.33)
            qty3 = quantity - qty1 - qty2
            results = await asyncio.gather(
                self._place_bracket(contract_id, side, qty1, stop_loss, take_profit),
                self._place_bracket(contract_id, side, qty2, stop_loss, take_profit2),
                self._place_bracket(contract_id, side, qty3, stop_loss, take_profit3),
            )
            return {"partial_orders": results}
        else:
            # Single order (1 contract) with SL + TP1
            return await self._place_bracket(
                contract_id, side, quantity, stop_loss, take_profit
            )

    async def _place_bracket(
        self,
        contract_id: int,
        side: str,
        quantity: int,
        stop_loss: Optional[float],
        take_profit: Optional[float],
    ) -> dict:
        """Place a market order with optional bracket (SL + TP)."""
        body: dict = {
            "accountId":  self._account_id,
            "contractId": contract_id,
            "action":     side,
            "orderQty":   quantity,
            "orderType":  "Market",
            "isAutomated": True,
        }

        # Attach bracket orders if prices provided
        if stop_loss or take_profit:
            bracket = {}
            if stop_loss:
                bracket["stopLoss"] = {
                    "orderType": "Stop",
                    "stopPrice": stop_loss,
                }
            if take_profit:
                bracket["takeProfit"] = {
                    "orderType": "Limit",
                    "price":     take_profit,
                }
            body["bracket"] = bracket

        result = await self._post("/order/placeorder", body)
        log.info(f"Bracket order placed: {side} {quantity}x | "
                 f"SL={stop_loss} TP={take_profit} → {result}")
        return result

    # ── Flatten ─────────────────────────────────────────────────────────────
    async def flatten_positions(self, symbol: str) -> dict:
        """Close all open positions for a given symbol."""
        contract_id = await self.get_contract_id(symbol)
        body = {
            "accountId":  self._account_id,
            "contractId": contract_id,
            "isAutomated": True,
        }
        result = await self._post("/order/liquidateposition", body)
        log.warning(f"FLATTEN executed for {symbol}: {result}")
        return result
