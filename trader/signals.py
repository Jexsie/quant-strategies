"""Target weights for the paper book: a long-only, unlevered trend filter on 7 ETFs.

Rules (fixed up front, not tuned on the backtest):
  1. Trend: for each ETF, the share of its 1-, 3- and 12-month returns that are positive (0, 1/3, 2/3 or 1).
     This is the long-only half of AQR's "Century of Evidence" trend blend (strategies/aqr-century-trend).
  2. Base weight: inverse 3-month volatility across the whole universe, so a calm bond fund and a
     jumpy emerging-markets fund carry similar risk.
  3. Weight = trend share x base weight, then scaled toward an 8% portfolio volatility target.
     Never above 100% invested (no leverage, no shorts); the rest stays in cash.
  4. Caps: at most 30% in one ETF, and at most what loses 0.5% of the account if the
     2 x ATR(20) stop under it is hit.
"""
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "strategies"))

from _lib import data  # noqa: E402

UNIVERSE = ["SPY", "EFA", "EEM", "IEF", "TLT", "GLD", "DBC"]
NAMES = {
    "SPY": "US large caps", "EFA": "developed ex-US stocks", "EEM": "emerging-market stocks",
    "IEF": "7-10y Treasuries", "TLT": "20y+ Treasuries", "GLD": "gold", "DBC": "commodities",
}
LOOKBACKS = (21, 63, 252)  # trading days: about 1, 3 and 12 months
VOL_DAYS = 63
COV_DAYS = 252
ATR_DAYS = 20


@dataclass(frozen=True)
class Limits:
    risk_per_trade: float = 0.005   # loss if one position's stop is hit, as a share of equity
    stop_atr: float = 2.0           # stop distance in ATRs below the price
    target_vol: float = 0.08        # portfolio volatility target
    max_weight: float = 0.30        # per ETF
    max_gross: float = 1.0          # no leverage
    daily_loss_limit: float = 0.02  # lock the book after a 2% down day


def load(start="2005-01-01"):
    """Daily OHLC for the universe, adjusted for splits and dividends. Raises if any ETF is missing."""
    d = data.prices(UNIVERSE, start, ohlcv=True)
    missing = [t for t in UNIVERSE if t not in d["close"].columns]
    if missing:  # yfinance drops tickers now and then; fetch them on their own (separate cache entry)
        extra = data.prices(missing, start, ohlcv=True)
        d = {k: pd.concat([d[k], extra[k]], axis=1) for k in d}
        missing = [t for t in UNIVERSE if t not in d["close"].columns]
    if missing:
        raise RuntimeError(f"no price data for {', '.join(missing)}; not trading on a partial universe")
    last = d["close"].iloc[-1]
    if last.isna().any():
        raise RuntimeError(f"stale prices: no last close for {', '.join(last[last.isna()].index)}")
    return {k: v[UNIVERSE] for k, v in d.items()}


def atr(d, days=ATR_DAYS):
    prev = d["close"].shift(1)
    tr = pd.concat([d["high"] - d["low"], (d["high"] - prev).abs(), (d["low"] - prev).abs()]).groupby(level=0).max()
    return tr.reindex(d["close"].index).rolling(days).mean()


def targets_at(d, i, lim=Limits(), atr_df=None):
    """Weights decided with data up to row i of d["close"]. Returns a DataFrame, one row per ETF."""
    px = d["close"]
    if i < max(LOOKBACKS + (COV_DAYS,)):
        raise ValueError("not enough history")
    rets = px.pct_change()
    last = px.iloc[i]
    trend = sum((last / px.iloc[i - lb] - 1 > 0).astype(float) for lb in LOOKBACKS) / len(LOOKBACKS)
    vol = rets.iloc[i - VOL_DAYS + 1: i + 1].std() * np.sqrt(252)
    ok = last.notna() & vol.notna() & (vol > 0) & trend.notna()
    inv = (1 / vol[ok])
    base = inv / inv.sum()
    w = (trend[ok] * base)

    cov = rets.iloc[i - COV_DAYS + 1: i + 1][w.index].cov() * 252
    pv = float(np.sqrt(w.values @ cov.values @ w.values)) if w.sum() > 0 else 0.0
    if pv > 0:
        k = min(lim.target_vol / pv, lim.max_gross / w.sum())
        w = w * k

    a = (atr_df if atr_df is not None else atr(d)).iloc[i][w.index]
    stop_dist = lim.stop_atr * a / last[w.index]                     # stop distance as a share of price
    risk_cap = (lim.risk_per_trade / stop_dist).fillna(0.0)          # no ATR, no position
    capped = w.clip(upper=lim.max_weight).combine(risk_cap, min)
    if capped.sum() > lim.max_gross:
        capped *= lim.max_gross / capped.sum()

    out = pd.DataFrame({
        "trend": trend[w.index],
        "vol": vol[w.index],
        "uncapped": w,
        "risk_cap": risk_cap,
        "weight": capped.fillna(0.0),
        "close": last[w.index],
        "atr": a,
        "stop": last[w.index] - lim.stop_atr * a,
    })
    return out.reindex(UNIVERSE).dropna(subset=["close"])


def history(d, dates, lim=Limits()):
    """Target weights on each of `dates` (rows) for the backtest."""
    a = atr(d)
    pos = {t: i for i, t in enumerate(d["close"].index)}
    rows = {}
    for t in dates:
        i = pos[t]
        if i < max(LOOKBACKS + (COV_DAYS,)):
            continue
        rows[t] = targets_at(d, i, lim, a)["weight"]
    return pd.DataFrame(rows).T.fillna(0.0)
