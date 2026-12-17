"""Paper trader: a long-only ETF trend book on an Alpaca paper account, with hard risk limits.

    python trader/trader.py backtest              # how the rules did since 2007, against SPY and 60/40
    python trader/trader.py plan --equity 100000  # today's targets, shares and stops (no keys needed)
    python trader/trader.py status                # paper account, positions, stops, today's P&L
    python trader/trader.py rebalance             # dry run: the orders it would place
    python trader/trader.py rebalance --yes       # place them (market must be open), then set stops
    python trader/trader.py report                # equity curve vs SPY and every fill so far
    python trader/trader.py restop IEF TLT [--yes] # replace stops with fresh ones from the live price
    python trader/trader.py unlock RESTART        # clear the lock after a 2% down day

Paper only: trader/alpaca.py talks to paper-api.alpaca.markets and nothing else.
"""
import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "strategies"))

import signals  # noqa: E402
from _lib import bt  # noqa: E402

HERE = Path(__file__).resolve().parent
JOURNAL = HERE / "journal"
LOCK = JOURNAL / "LOCKED"
STOPS = JOURNAL / "stops.json"
RUNS = JOURNAL / "runs.jsonl"
LIM = signals.Limits()


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log_run(kind, payload):
    JOURNAL.mkdir(parents=True, exist_ok=True)
    with RUNS.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"time": now(), "kind": kind, **payload}, default=str) + "\n")


DATA_TIMEOUT = 180  # seconds; a stuck Yahoo download must not hang a scheduled run


def _timeout(signum, frame):
    raise TimeoutError(f"price download took over {DATA_TIMEOUT} s (Yahoo may be rate-limiting); no orders placed")


def today_targets(drop_today=False):
    import signal
    old = signal.signal(signal.SIGALRM, _timeout)
    signal.alarm(DATA_TIMEOUT)
    try:
        d = signals.load()
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)
    if drop_today:  # market open: today's bar is still forming, decide on yesterday's close
        today = pd.Timestamp.now(tz="America/New_York").normalize().tz_localize(None)
        keep = d["close"].index < today
        d = {k: v.loc[keep] for k, v in d.items()}
    i = len(d["close"]) - 1
    return d["close"].index[i], signals.targets_at(d, i, LIM)


def show_targets(asof, t, equity):
    t = t.copy()
    t["shares"] = np.floor(t["weight"] * equity / t["close"]).astype(int)
    t["value"] = t["shares"] * t["close"]
    t["loss_at_stop"] = t["shares"] * (t["close"] - t["stop"])
    print(f"targets from closes of {asof.date()}, equity ${equity:,.0f}\n")
    print(f"{'ETF':5s} {'what':24s}{'trend':>6s}{'vol':>7s}{'weight':>8s}{'shares':>8s}{'value':>11s}"
          f"{'stop':>9s}{'loss@stop':>11s}")
    for s, r in t.iterrows():
        print(f"{s:5s} {signals.NAMES[s]:24s}{r.trend:6.2f}{r.vol:7.1%}{r.weight:8.1%}{int(r.shares):8d}"
              f"{r.value:11,.0f}{r.stop:9.2f}{r.loss_at_stop:11,.0f}")
    inv = t["value"].sum()
    print(f"\ninvested ${inv:,.0f} ({inv / equity:.0%}), cash ${equity - inv:,.0f}."
          f" Worst case if every stop is hit at once: ${t['loss_at_stop'].sum():,.0f}"
          f" ({t['loss_at_stop'].sum() / equity:.1%}).")
    return t


# ------------------------------------------------------------------ commands

def cmd_backtest(a):
    d = signals.load()
    px = d["close"]
    rets = px.pct_change()
    dates = bt.rebalance_dates(px.index, a.start)
    W = signals.history(d, dates, LIM)
    book, to = bt.run_weights(rets, W, a.cost_bps)
    spy = rets["SPY"].loc[book.index]
    w6040 = pd.DataFrame({"SPY": 0.6, "IEF": 0.4}, index=dates)
    b6040, to6040 = bt.run_weights(rets[["SPY", "IEF"]], w6040, a.cost_bps)
    b6040 = b6040.loc[book.index]

    print(f"monthly rebalance, cost {a.cost_bps:g} bps a side, stops not simulated\n")
    for name, sl in (("full period", slice(None)), ("2008-2018", slice("2008", "2018")),
                     ("2019-today", slice("2019", None))):
        print(f"--- {name}")
        bt.show({"trend book (ours)": (book.loc[sl], to), "SPY buy and hold": (spy.loc[sl], None),
                 "60/40 SPY/IEF": (b6040.loc[sl], to6040)})
        print()
    yr = pd.DataFrame({"ours": book, "SPY": spy, "60/40": b6040}).groupby(book.index.year).apply(
        lambda x: (1 + x).prod() - 1)
    print("calendar-year returns")
    print((yr * 100).round(1).to_string())
    avg = W.sum(axis=1)
    print(f"\naverage invested {avg.mean():.0%} (min {avg.min():.0%}, max {avg.max():.0%}); "
          "the rest sat in cash earning nothing in this test")
    print("note: parameters were set before this test, not fitted to it; past results do not predict future ones")


def cmd_plan(a):
    asof, t = today_targets()
    show_targets(asof, t, a.equity)


def connect():
    from alpaca_paper import Paper, AlpacaError
    try:
        return Paper()
    except AlpacaError as e:
        sys.exit(f"alpaca: {e}")


def day_pnl(acct):
    eq, last = float(acct["equity"]), float(acct["last_equity"])
    return eq, last, (eq / last - 1) if last else 0.0


def cmd_status(a):
    api = connect()
    acct = api.account()
    eq, last, pnl = day_pnl(acct)
    print(f"paper account {acct['account_number']}  equity ${eq:,.2f}  cash ${float(acct['cash']):,.2f}  "
          f"today {pnl:+.2%} (limit -{LIM.daily_loss_limit:.0%})")
    print("LOCKED: " + LOCK.read_text().strip() if LOCK.exists() else "not locked")
    pos = api.positions()
    stops = {o["symbol"]: o for o in api.open_orders() if o["type"] == "stop"}
    if not pos:
        print("\nno positions")
    else:
        print(f"\n{'ETF':6s}{'qty':>6s}{'avg':>10s}{'last':>10s}{'value':>12s}{'P&L':>10s}{'stop':>9s}{'risk':>9s}")
        for s, p in sorted(pos.items()):
            st = stops.get(s)
            stop = float(st["stop_price"]) if st else float("nan")
            risk = (float(p["current_price"]) - stop) * float(p["qty"]) if st else float("nan")
            print(f"{s:6s}{float(p['qty']):6.0f}{float(p['avg_entry_price']):10.2f}{float(p['current_price']):10.2f}"
                  f"{float(p['market_value']):12,.2f}{float(p['unrealized_pl']):10,.2f}{stop:9.2f}{risk:9,.0f}")
        missing = [s for s in pos if s not in stops]
        if missing:
            print(f"\nWARNING: no stop order on {', '.join(missing)}")


def lock(reason):
    JOURNAL.mkdir(parents=True, exist_ok=True)
    LOCK.write_text(f"{now()} {reason}\n")
    log_run("lock", {"reason": reason})


def cmd_rebalance(a):
    if LOCK.exists():
        sys.exit(f"locked: {LOCK.read_text().strip()}\nRun `python trader/trader.py unlock RESTART` to clear it.")
    api = connect()
    acct = api.account()
    if acct.get("trading_blocked") or acct.get("account_blocked"):
        sys.exit("alpaca says this account is blocked from trading")
    eq, last, pnl = day_pnl(acct)
    if pnl <= -LIM.daily_loss_limit:
        lock(f"day P&L {pnl:+.2%} hit the {LIM.daily_loss_limit:.0%} loss limit")
        sys.exit(f"day P&L {pnl:+.2%}: loss limit hit, book locked, no orders placed")

    clock = api.clock()
    asof, t = today_targets(drop_today=clock["is_open"])
    t = show_targets(asof, t, eq)

    pos = api.positions()
    held = {s: int(float(p["qty"])) for s, p in pos.items()}
    others = [s for s in held if s not in signals.UNIVERSE]
    if others:
        print(f"\nleaving alone positions this tool does not manage: {', '.join(others)}")
    orders = []
    for s, r in t.iterrows():
        cur, tgt = held.get(s, 0), int(r.shares)
        diff = tgt - cur
        if diff == 0:
            continue
        if tgt > 0 and abs(diff) * r.close < a.band * eq:  # small drift: not worth the trade
            continue
        orders.append((s, diff, r.close))
    sells = [o for o in orders if o[1] < 0]
    buys = [o for o in orders if o[1] > 0]
    print("\norders:" if orders else "\nno orders: every position is within the "
          f"{a.band:.0%} band of its target")
    for s, q, c in sells + buys:
        print(f"  {'SELL' if q < 0 else 'BUY ':4s} {abs(q):5d} {s:5s} ~${abs(q) * c:,.0f}")

    if not a.yes:
        print("\ndry run. Add --yes to place these orders and refresh the stops.")
        return
    if not clock["is_open"]:
        sys.exit(f"\nmarket is closed (next open {clock['next_open']}); run again when it is open")

    from alpaca_paper import ORDER_PREFIX
    for o in api.open_orders():  # our stops hold shares, so they go before any sell
        if str(o.get("client_order_id", "")).startswith(ORDER_PREFIX):
            api.cancel(o["id"])
    done = []
    for s, q, _ in sells + buys:
        o = api.submit(s, abs(q), "sell" if q < 0 else "buy", tag="trade")
        o = api.wait(o["id"])
        done.append({k: o.get(k) for k in ("symbol", "side", "qty", "filled_qty", "filled_avg_price", "status")})
        print(f"  {o['side']} {o['symbol']}: {o['status']} {o.get('filled_qty')} @ {o.get('filled_avg_price')}")

    traded = {s for s, _, _ in orders}
    new = place_stops(api, t, eq, fresh=traded)
    log_run("rebalance", {"asof": asof.date(), "equity": eq, "day_pnl": pnl,
                          "targets": t[["weight", "shares", "close", "atr"]].round(4).to_dict("index"),
                          "orders": done, "stops": new})
    print(f"\nlogged to {RUNS.relative_to(HERE.parent)}")


def stop_level(qty, price, atr, eq, prev=None):
    """Stop for `qty` shares now trading at `price`.

    2 x ATR below the live price (not yesterday's close: the market moves before an order fills),
    tightened if needed so the loss at the stop stays within the per-position risk limit.
    `prev` is the stop already in place for an unchanged position: stops only move up.
    """
    stop = price - LIM.stop_atr * atr
    max_loss = LIM.risk_per_trade * eq
    if qty * (price - stop) > max_loss:
        stop = price - max_loss / qty
    if prev is not None and prev < price:
        stop = max(stop, prev)
    return round(stop, 2)


def place_stops(api, t, eq, fresh=(), only=None):
    """Put one GTC stop under each managed position. Our old stops must already be cancelled.

    Symbols in `fresh` (just bought or resized) get a new stop from the live price; the others trail.
    """
    old = json.loads(STOPS.read_text()) if STOPS.exists() else {}
    new = {s: v for s, v in old.items() if only is not None and s not in only}
    for s, p in api.positions().items():
        if s not in signals.UNIVERSE or (only is not None and s not in only):
            continue
        qty, price = int(float(p["qty"])), float(p["current_price"])
        a = float(t.loc[s, "atr"]) if s in t.index else float("nan")
        if math.isnan(a) or qty <= 0:
            print(f"  WARNING: no stop level for {s}; it has no stop order")
            continue
        stop = stop_level(qty, price, a, eq, None if s in fresh else old.get(s))
        api.submit(s, qty, "sell", type_="stop", tif="gtc", stop_price=stop, tag="stop")
        new[s] = stop
        print(f"  stop {s} {qty} @ {stop:.2f}  ({(price - stop) / price:.1%} below {price:.2f}, "
              f"loss if hit ${qty * (price - stop):,.0f})")
    JOURNAL.mkdir(parents=True, exist_ok=True)
    STOPS.write_text(json.dumps(new, indent=1))
    return new


def cmd_restop(a):
    """Replace this tool's stop orders on the given ETFs with fresh ones from the live price."""
    syms = [s.upper() for s in a.symbols]
    bad = [s for s in syms if s not in signals.UNIVERSE]
    if bad:
        sys.exit(f"not managed by this tool: {', '.join(bad)}")
    api = connect()
    eq = float(api.account()["equity"])
    clock = api.clock()
    _, t = today_targets(drop_today=clock["is_open"])
    from alpaca_paper import ORDER_PREFIX
    ours = [o for o in api.open_orders() if o["type"] == "stop" and o["symbol"] in syms
            and str(o.get("client_order_id", "")).startswith(ORDER_PREFIX)]
    pos = api.positions()
    for s in syms:
        if s not in pos:
            print(f"  {s}: no position")
            continue
        qty, price = int(float(pos[s]["qty"])), float(pos[s]["current_price"])
        cur = [float(o["stop_price"]) for o in ours if o["symbol"] == s]
        want = stop_level(qty, price, float(t.loc[s, "atr"]), eq)
        print(f"  {s}: stop {', '.join(f'{c:.2f}' for c in cur) or 'none'} -> {want:.2f} "
              f"(price {price:.2f}, loss if hit ${qty * (price - want):,.0f})")
    if not a.yes:
        print("\ndry run. Add --yes to replace these stop orders.")
        return
    for o in ours:
        api.cancel(o["id"])
    new = place_stops(api, t, eq, fresh=set(syms), only=set(syms))
    log_run("restop", {"symbols": syms, "stops": new})


def cmd_report(a):
    api = connect()
    h = api.history(a.period)
    eq = pd.Series(h["equity"], index=pd.to_datetime(h["timestamp"], unit="s")).replace(0, np.nan).dropna()
    if len(eq) < 2:
        print("not enough account history yet")
        return
    r = eq.pct_change().dropna()
    import yfinance as yf
    spy = yf.download("SPY", start=eq.index[0].strftime("%Y-%m-%d"), auto_adjust=True, progress=False)["Close"]
    spy = spy.squeeze()
    print(f"account {eq.index[0].date()} .. {eq.index[-1].date()}: ${eq.iloc[0]:,.0f} -> ${eq.iloc[-1]:,.0f} "
          f"({eq.iloc[-1] / eq.iloc[0] - 1:+.2%}), max drawdown {(eq / eq.cummax() - 1).min():.2%}, "
          f"worst day {r.min():+.2%}")
    if len(spy) > 1:
        print(f"SPY over the same days: {spy.iloc[-1] / spy.iloc[0] - 1:+.2%}")
    f = api.fills()
    if f:
        print(f"\nlast {len(f)} fills")
        for x in f:
            print(f"  {x['transaction_time'][:16]} {x['side']:4s} {x['qty']:>5s} {x['symbol']:5s} @ {x['price']}")


def cmd_unlock(a):
    if a.word != "RESTART":
        sys.exit("type exactly: unlock RESTART")
    if LOCK.exists():
        log_run("unlock", {"was": LOCK.read_text().strip()})
        LOCK.unlink()
    print("unlocked")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backtest")
    b.add_argument("--start", default="2007-01-01")
    b.add_argument("--cost-bps", type=float, default=5.0)
    pl = sub.add_parser("plan")
    pl.add_argument("--equity", type=float, default=100_000)
    sub.add_parser("status")
    rb = sub.add_parser("rebalance")
    rb.add_argument("--yes", action="store_true", help="place the orders")
    rb.add_argument("--band", type=float, default=0.02, help="skip trades smaller than this share of equity")
    rp = sub.add_parser("report")
    rp.add_argument("--period", default="3M")
    rs = sub.add_parser("restop")
    rs.add_argument("symbols", nargs="+")
    rs.add_argument("--yes", action="store_true", help="replace the stop orders")
    u = sub.add_parser("unlock")
    u.add_argument("word")
    a = p.parse_args()
    {"backtest": cmd_backtest, "plan": cmd_plan, "status": cmd_status, "rebalance": cmd_rebalance,
     "report": cmd_report, "restop": cmd_restop, "unlock": cmd_unlock}[a.cmd](a)


if __name__ == "__main__":
    main()
