"""A small client for Alpaca's trading API, locked to the paper endpoint.

Keys come from the environment only: APCA_API_KEY_ID and APCA_API_SECRET_KEY.
There is no setting that points this at a live account, and the account number is
checked on every connect: Alpaca paper accounts start with "PA".
"""
import os
import time
import uuid
from pathlib import Path

import requests

PAPER_URL = "https://paper-api.alpaca.markets"
ORDER_PREFIX = "qs-"  # client_order_id prefix for orders this tool placed


class AlpacaError(RuntimeError):
    pass


ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def load_env_file():
    """Fill missing APCA_* variables from the repo's gitignored .env (KEY=value lines)."""
    if not ENV_FILE.is_file():
        return
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k.startswith("APCA_") and not os.environ.get(k):
            os.environ[k] = v


class Paper:
    def __init__(self):
        load_env_file()
        key = os.environ.get("APCA_API_KEY_ID")
        secret = os.environ.get("APCA_API_SECRET_KEY")
        if not key or not secret:
            raise AlpacaError(
                "APCA_API_KEY_ID and APCA_API_SECRET_KEY are not set. Create paper keys at "
                "https://app.alpaca.markets (switch to Paper Trading first) and put them in .env or your shell.")
        base = os.environ.get("APCA_API_BASE_URL", PAPER_URL).rstrip("/")
        if base != PAPER_URL:
            raise AlpacaError(f"APCA_API_BASE_URL is {base!r}; this tool only talks to {PAPER_URL}.")
        self.s = requests.Session()
        self.s.headers.update({"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})
        acct = self.account()
        if not str(acct.get("account_number", "")).startswith("PA"):
            raise AlpacaError("this does not look like a paper account (number does not start with PA); stopping.")

    def _req(self, method, path, **kw):
        r = self.s.request(method, PAPER_URL + path, timeout=30, **kw)
        if r.status_code >= 400:
            raise AlpacaError(f"{method} {path}: {r.status_code} {r.text[:300]}")
        return r.json() if r.text else None

    # reads
    def account(self):
        return self._req("GET", "/v2/account")

    def clock(self):
        return self._req("GET", "/v2/clock")

    def positions(self):
        return {p["symbol"]: p for p in self._req("GET", "/v2/positions")}

    def open_orders(self):
        return self._req("GET", "/v2/orders", params={"status": "open", "limit": 500})

    def order(self, oid):
        return self._req("GET", f"/v2/orders/{oid}")

    def history(self, period="3M"):
        return self._req("GET", "/v2/account/portfolio/history", params={"period": period, "timeframe": "1D"})

    def fills(self, after=None):
        params = {"activity_types": "FILL", "page_size": 100}
        if after:
            params["after"] = after
        return self._req("GET", "/v2/account/activities", params=params)

    # writes
    def cancel(self, oid, seconds=20):
        """Cancel an order and wait until Alpaca confirms it, so the shares it held are free again.

        Returns the final order: status "canceled", or "filled" if it executed before the cancel landed.
        """
        self._req("DELETE", f"/v2/orders/{oid}")
        t0 = time.time()
        while True:
            o = self.order(oid)
            if o["status"] in ("canceled", "filled", "expired", "rejected"):
                return o
            if time.time() - t0 > seconds:
                raise AlpacaError(f"order {oid} still {o['status']} {seconds} s after cancel")
            time.sleep(1)

    def submit(self, symbol, qty, side, type_="market", tif="day", stop_price=None, tag="trade"):
        body = {"symbol": symbol, "qty": str(int(qty)), "side": side, "type": type_, "time_in_force": tif,
                "client_order_id": f"{ORDER_PREFIX}{tag}-{uuid.uuid4().hex[:12]}"}
        if stop_price is not None:
            body["stop_price"] = f"{stop_price:.2f}"
        return self._req("POST", "/v2/orders", json=body)

    def wait(self, oid, seconds=90):
        """Poll an order until it is done or `seconds` pass. Returns the last order state."""
        t0 = time.time()
        while True:
            o = self.order(oid)
            if o["status"] in ("filled", "canceled", "expired", "rejected") or time.time() - t0 > seconds:
                return o
            time.sleep(2)
