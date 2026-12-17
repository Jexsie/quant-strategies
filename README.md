# quant-strategies (fork)

A fork of [Carm1ne6/quant-strategies](https://github.com/Carm1ne6/quant-strategies) (MIT), trimmed down for paper trading.

- **`trader/`**: a long-only, unlevered ETF trend book that trades an **Alpaca paper account**, with hard risk limits.
- **`strategies/`**: 14 published quant strategies, each with a backtest on free data.
- **`bots/`**: 10 data bots on public feeds (SEC, CFTC, FINRA, FRED, Cboe, Yahoo, crypto exchanges).
- **`astra/`**: the upstream overnight research agent for Codex or the OpenAI API. It never places orders.

Removed from upstream: the 10 firm-branded "desk" skills (they wrapped outside repos, one of them unreviewed), firm logos, the banner and the contest-code list.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r strategies/requirements.txt -r bots/requirements.txt
```

## Paper trader

Rules (`trader/signals.py`), fixed before any backtest:

1. **Trend**: per ETF, the share of its 1-, 3- and 12-month returns that are positive (0, 1/3, 2/3, 1).
2. **Weight**: trend share x inverse 3-month volatility, scaled toward 8% portfolio volatility.
3. **Caps**: 30% per ETF, 100% total (no leverage, no shorts). Each position is sized so a stop
   2 x ATR(20) below the price loses at most **0.5% of equity**. A GTC stop order sits under every position,
   set from the live price once the order has filled.
4. **Daily loss limit**: a day down 2% or more locks the book until you run `unlock RESTART`.

Universe: SPY, EFA, EEM, IEF, TLT, GLD, DBC.

```bash
.venv/bin/python trader/trader.py backtest               # 2007-today vs SPY and 60/40
.venv/bin/python trader/trader.py plan --equity 100000   # today's targets, no keys needed

# Alpaca *paper* keys: in your shell, or in .env at the repo root (gitignored)
#   APCA_API_KEY_ID=...
#   APCA_API_SECRET_KEY=...
.venv/bin/python trader/trader.py status
.venv/bin/python trader/trader.py rebalance              # dry run
.venv/bin/python trader/trader.py rebalance --yes        # place orders (market open), set stops
.venv/bin/python trader/trader.py report                 # equity vs SPY, fills
.venv/bin/python trader/trader.py restop IEF TLT --yes    # replace stops with fresh ones from the live price
```

The client is locked to `paper-api.alpaca.markets` and checks that the account number starts with `PA`.
Every rebalance is logged to `trader/journal/runs.jsonl` (gitignored).

**What the backtest says** (monthly rebalance, 5 bps costs, stops not simulated): about 5% a year at
6-7% volatility with a worst drawdown near -13%, against SPY's 10% a year with -55%. It gives up most of
the upside in strong equity years to keep losses small. Past results do not predict future ones.

## Strategies

Each folder holds the rules exactly as the source states them, a script that downloads free data, runs the strategy with costs and prints today's positions, and a skill your agent can call.

| Firm | Strategy | In their own words |
|---|---|---|
| WorldQuant | **[worldquant-101-alphas](strategies/worldquant-101-alphas/SKILL.md)** <br><sub>86 of the 101 formulas, run on 65 large US stocks</sub> | *"the 101 alphas we present here are not "toy" alphas but real-life trading alphas used in production"* <sub>[paper](https://arxiv.org/abs/1601.00991)</sub> |
| AQR | **[aqr-tsmom](strategies/aqr-tsmom/SKILL.md)** <br><sub>time series momentum, sized to volatility</sub> | *"We document significant 'time series momentum' in equity index, currency, commodity, and bond futures for each of the 58 liquid instruments we consider."* <sub>[paper](https://www.aqr.com/library/journal-articles/time-series-momentum)</sub> |
| AQR | **[aqr-century-trend](strategies/aqr-century-trend/SKILL.md)** <br><sub>1, 3 and 12-month trend blend</sub> | *"we construct an equal-weighted combination of 1-month, 3-month, and 12-month time-series momentum strategies for the 67 markets"* <sub>[paper](https://www.aqr.com/Insights/Research/Journal-Article/A-Century-of-Evidence-on-Trend-Following-Investing)</sub> |
| AQR | **[aqr-betting-against-beta](strategies/aqr-betting-against-beta/SKILL.md)** <br><sub>long low beta, short high beta</sub> | *"A betting-against-beta (BAB) factor, which is long leveraged low-beta assets and short high-beta assets"* <sub>[paper](https://www.aqr.com/Insights/Research/Journal-Article/Betting-Against-Beta)</sub> |
| AQR | **[aqr-momentum-rank](strategies/aqr-momentum-rank/SKILL.md)** <br><sub>cross-sectional momentum, rank-weighted</sub> | *"We find consistent value and momentum return premia across eight diverse markets and asset classes"* <sub>[paper](https://www.aqr.com/Insights/Research/Journal-Article/Value-and-Momentum-Everywhere)</sub> |
| AQR | **[aqr-carry-currency](strategies/aqr-carry-currency/SKILL.md)** <br><sub>FX carry on 9 currencies</sub> | *"A security's expected return can be decomposed into its "carry" and its expected price appreciation"* <sub>[paper](https://w4.stern.nyu.edu/facdir/lpederse/papers/Carry.pdf)</sub> |
| Bridgewater | **[bridgewater-all-weather](strategies/bridgewater-all-weather/SKILL.md)** <br><sub>equal risk across four economic seasons</sub> | *"It is as simple as holding four different portfolios each with the same risk"* <sub>[Bridgewater](https://www.bridgewater.com/resources/all-weather-story.pdf)</sub> |
| The Turtles | **[turtle-trading](strategies/turtle-trading/SKILL.md)** <br><sub>Dennis and Eckhardt's original breakout rules</sub> | Both breakout systems, N-based units, pyramiding and 2N stops, from the original rules <sub>[rules](https://www.tradingblox.com/originalturtles/originalturtlerules.pdf)</sub> |
| Edward Thorp | **[thorp-kelly-sizing](strategies/thorp-kelly-sizing/SKILL.md)** <br><sub>how much to bet on each trade</sub> | *"the optimal fraction of current capital which should be wagered on each play"* <sub>[paper](https://www.Gwern.net/doc/statistics/decision/2006-thorp.pdf)</sub> |
| Gatev, Goetzmann, Rouwenhorst | **[pairs-trading-gatev](strategies/pairs-trading-gatev/SKILL.md)** <br><sub>distance-method pairs</sub> | *"Find two stocks whose prices have moved together historically. When the spread between them widens, short the winner and buy the loser."* <sub>[paper](https://www.nber.org/papers/w7032)</sub> |
| Avellaneda, Lee | **[avellaneda-lee-stat-arb](strategies/avellaneda-lee-stat-arb/SKILL.md)** <br><sub>mean-reverting residuals, s-score entries</sub> | *"we consider the residuals, or idiosyncratic components of stock returns, and model them as a mean-reverting process"* <sub>[paper](https://math.nyu.edu/~avellane/AvellanedaLeeStatArb071108.pdf)</sub> |
| Fama, French | **[fama-french-factors](strategies/fama-french-factors/SKILL.md)** <br><sub>size and value, plus your tickers' factor exposure</sub> | *"the average return on the three small portfolios minus the average return on the three big portfolios"* <sub>[data library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/Data_Library/f-f_factors.html)</sub> |
| Bollerslev, Tauchen, Zhou | **[bollerslev-variance-risk-premium](strategies/bollerslev-variance-risk-premium/SKILL.md)** <br><sub>implied minus realised variance</sub> | *"the difference between implied and realized variances, or the variance risk premium"* <sub>[paper](https://www.federalreserve.gov/econres/feds/expected-stock-returns-and-variance-risk-premia.htm)</sub> |
| Almgren, Chriss | **[almgren-chriss-execution](strategies/almgren-chriss-execution/SKILL.md)** <br><sub>how a big order gets sliced</sub> | *"We consider the execution of portfolio transactions with the aim of minimizing a combination of volatility risk and transaction costs"* <sub>[paper](https://www.smallake.kr/wp-content/uploads/2016/03/optliq.pdf)</sub> |

## Data bots

Each bot pulls one official feed, prints a short report and saves a file your agent can read. No keys, no logins.

| Bot | What it tells you | Source |
|---|---|---|
| **[sec-13f-tracker](bots/sec-13f-tracker/SKILL.md)** | What Citadel, Bridgewater, Renaissance, Two Sigma, D. E. Shaw, Millennium, AQR, Point72, Jane Street, Elliott and Man Group bought, added, cut and sold last quarter, and what most of them added | SEC EDGAR |
| **[cftc-hedge-fund-positioning](bots/cftc-hedge-fund-positioning/SKILL.md)** | Where hedge funds ("Leveraged Funds") sit in S&P, Nasdaq, Treasuries, euro, yen, VIX and Bitcoin futures, the weekly change and the 3-year percentile | CFTC |
| **[insider-buys](bots/insider-buys/SKILL.md)** | The biggest open-market insider purchases and companies where several insiders bought | SEC Form 4 |
| **[short-volume](bots/short-volume/SKILL.md)** | Today's short ratio on your tickers against their 20-day average | FINRA |
| **[macro-regime](bots/macro-regime/SKILL.md)** | Yield curve, credit spreads, financial conditions, Sahm rule, inflation and the fed funds rate in one regime table | FRED |
| **[factor-monitor](bots/factor-monitor/SKILL.md)** | How value, size, momentum, quality and betting-against-beta did over 1M, 3M, YTD and 1Y | Ken French library, AQR datasets |
| **[vix-term-structure](bots/vix-term-structure/SKILL.md)** | VIX9D, VIX, VIX3M, VIX6M and VVIX: contango or backwardation, and how rare today's shape is | Cboe |
| **[crypto-funding-oi](bots/crypto-funding-oi/SKILL.md)** | Funding and open interest on BTC, ETH, SOL and the top 20 perpetuals, with the extremes | Binance, Bybit, OKX |
| **[options-positioning](bots/options-positioning/SKILL.md)** | SPY and QQQ put/call ratios, the strikes with the most open interest and near-dated skew | Yahoo Finance |
| **[earnings-calendar-drift](bots/earnings-calendar-drift/SKILL.md)** | Who reports next, the estimate, the last surprise and how the stock moved after it | Yahoo Finance |

## Astra agent (Codex / OpenAI API)

OpenAI shipped GPT-6.3 Astra on December 11, and in Persistent mode it keeps working on one task for up to 24 hours. This repo gives it a desk to run. Astra reads [`AGENTS.md`](AGENTS.md), finds all 25 skills and works the night alone:

| Step | What it runs |
|---|---|
| 1. Reads the regime | `macro-regime` · `vix-term-structure` · `cftc-hedge-fund-positioning` |
| 2. Checks what the funds bought | `sec-13f-tracker` (Citadel, Jane Street, Renaissance, Bridgewater and 7 more) · `insider-buys` |
| 3. Runs every strategy | the 14 in `strategies/`, and kills what fails |
| 4. Sizes a paper book | `thorp-kelly-sizing`, capped like `bridgewater-all-weather` |
| 5. Leaves you one memo | `out/astra/<date>/memo.md`, every number copied from a file it made that night |

**In Codex**, on any ChatGPT plan with GPT-6.3 Astra:

```bash
npm install -g @openai/codex
git clone https://github.com/Jexsie/quant-strategies && cd quant-strategies
./astra/setup.sh     # Windows: .\astra\setup.ps1
./astra/night.sh     # the whole desk, headless, memo by morning
./astra/desk.sh      # or talk to it
```

For a run of up to 24 hours, turn on Persistent mode in Codex settings and start it with `ASTRA_EFFORT=persistent ./astra/night.sh`. Put `night.sh` in cron and it runs every night.

**On the API**, the same agent without Codex:

```bash
pip install -r astra/requirements.txt
OPENAI_API_KEY=sk-... python astra/agent.py
python astra/agent.py --dry-run    # every step on real data, no key needed
```

## Claude Code

```text
/plugin marketplace add Jexsie/quant-strategies
/plugin install quant-strategies@quant-strategies
```

## License

MIT, as upstream. See [LICENSE](LICENSE).
