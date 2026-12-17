---
name: paper-trader
description: Runs the long-only ETF trend book in trader/ on an Alpaca paper account, with hard risk limits. Use when the user asks to backtest the book, see today's targets, check the paper account, rebalance, or review how the paper trades are doing. Paper only.
---

# Paper trader

A long-only, unlevered trend book on 7 ETFs: SPY, EFA, EEM, IEF, TLT, GLD, DBC.
Rules are in `trader/signals.py`. It is the long-only half of `strategies/aqr-century-trend`,
with inverse-volatility weights, an 8% volatility target and per-position stops.

## Limits (enforced in code)

| limit | value | where |
|---|---|---|
| risk per position | 0.5% of equity if its 2 x ATR(20) stop is hit | `signals.targets_at` caps the weight; `trader.stop_level` checks it again at the live price |
| per ETF | 30% max | `signals.Limits.max_weight` |
| leverage | none: total weight at most 100%, no shorts | `signals.Limits.max_gross` |
| daily loss | -2% on the day locks the book until `unlock RESTART` | `trader.cmd_rebalance` |
| account | paper only: fixed paper URL, account number must start with `PA` | `trader/alpaca_paper.py` |

## Commands

Run from the repo root with the venv: `.venv/bin/python trader/trader.py <command>`.

1. `backtest`: the rules since 2007 against SPY and 60/40, split 2008-2018 and 2019-today.
2. `plan --equity 100000`: today's targets, shares, stops and worst-case loss. No keys needed.
3. `status`: paper equity, today's P&L, positions, stops, lock state.
4. `rebalance`: dry run. Shows the orders. `rebalance --yes` places them (market must be open),
   then cancels and replaces this tool's GTC stop orders. Stops only move up.
5. `report`: equity curve against SPY and the latest fills.
6. `restop IEF TLT`: dry run of fresh stops from the live price; `--yes` replaces this tool's stop orders.

Stops are set from the live price after the fills, not from yesterday's close: the market moves before
an order fills, and a stop measured from a stale price can end up far too tight or too loose.
A position that was just bought or resized gets a fresh stop; one left alone keeps trailing (stops only move up).
Price downloads time out after 180 s so a stuck Yahoo request cannot hang a scheduled run.

Keys: `APCA_API_KEY_ID` and `APCA_API_SECRET_KEY` (paper keys) come from the shell or from the repo's
`.env` file, which is gitignored. Never commit it, print it or copy the keys anywhere else.

## Rules for an agent

- Never run `rebalance --yes` unless the user asked for it in this session.
- Never edit the limits to loosen them. Tightening is fine if the user asks.
- If `plan` or `rebalance` fails on missing or stale data, report it. Do not trade around it.
- Every rebalance is logged in `trader/journal/runs.jsonl`. Read it when asked how the book is doing.
