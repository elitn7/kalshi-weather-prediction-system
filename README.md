# Kalshi Weather Trading Bot

A real-time decision engine that compares ensemble weather model forecasts against Kalshi prediction market prices, identifies mispriced contracts, and executes trades based on expected value and Kelly-criterion sizing.

Runs in **dry-run mode by default** — no real money is risked until you explicitly set `DRY_RUN=false`.

---

## System Architecture

```
Open-Meteo (31 GFS members)
ECMWF IFS  (51 members, optional)   ──┐
NOAA METAR (real-time observations)   ├──► weather.py ──► analyzer.py ──► trader.py
NWS point forecast                    │    (ensemble)     (EV + Kelly)    (risk controls
Met.no point forecast               ──┘                                    + execution)
                                                                                │
Kalshi API (market prices + order book) ──────────────────────────────────────►│
                                                                                │
                                                                           database.py
                                                                           (SQLite WAL)
                                                                                │
                                                                          dashboard.py
                                                                          (Flask UI)
```

---

## Features

- **82-member hybrid ensemble** — 31 GFS + 51 ECMWF members from two independent modeling systems (enable with `USE_AIGEFS=true`)
- **Multi-source consensus** — NWS and Met.no point forecasts must not contradict the ensemble before a trade fires
- **Composite edge scoring** — weighted combination of model edge, spread quality, volume, and book imbalance
- **Kelly criterion sizing** — fractional Kelly (quarter-Kelly default) with a per-trade cap
- **Risk controls** — daily loss kill switch, per-city position cap, total deployed capital cap, per-ticker dedup
- **Full audit trail** — every market seen each cycle is logged (trade or skip with reason) to SQLite
- **Real-time dashboard** — Flask app with live P&L, decision log, and skip-reason breakdown

---

## Tech Stack

| Layer | Technology |
|---|---|
| Language | Python 3.11+ |
| Weather data | Open-Meteo, NOAA METAR, NWS, Met.no |
| Market data | Kalshi API (`pykalshi`) |
| Database | SQLite (WAL mode) |
| Dashboard | Flask |
| Logging | Loguru (rotating file + stderr) |

---

## How It Works

Each scan cycle (default: every 5 minutes):

1. **Fetch** all active Kalshi weather markets from the API
2. **Forecast** — ensemble weather module pulls GFS + ECMWF predictions and real-time observations (METAR)
3. **Score** each market — analyzer computes model probability, compares to market mid-price, calculates fee-adjusted EV
4. **Filter** — markets must pass edge, spread, volume, book imbalance, and multi-source consensus thresholds
5. **Size** — trader computes fractional Kelly sizing with position caps and risk limits
6. **Execute** — place limit order on Kalshi (or log as dry-run if `DRY_RUN=true`)
7. **Settle** — check resolved markets, record P&L to database, update performance metrics

### Trade decision pipeline

Every market is classified at the first filter it fails:

```
unparseable → no_model_data → no_price_data → zero_price →
edge_too_small → source_disagreement → spread_too_wide →
volume_too_low → composite_too_low → price_too_cheap → TRADE
```

---

## Example Decision

```
Market:      NYC High Temp > 72°F  (KXHIGHNY-21APR26-T72)
Model prob:  71%  (31 GFS members, inflated for underdispersion)
Market mid:  58¢  (yes_bid=54, yes_ask=62)
Edge:        +13%
Fee-adj EV:  +8.4¢ per contract
Side:        BUY YES @ 62¢
Kelly size:  14 contracts  ($8.68 at risk)
Consensus:   3/3 sources agree (GFS ensemble + NWS + Met.no)
Action:      ORDER PLACED
```

---

## Challenges & Learnings

**Low liquidity is the hard ceiling.** Most Kalshi weather markets have 50–500 contracts of daily volume. Large position sizes move the price before you're filled, eating the edge you're trying to capture. The bot enforces a `MAX_TOTAL_DEPLOYED_CENTS` cap and a `MAX_POSITION_VALUE_CENTS` per trade to stay within what the market can absorb.

**GFS underdispersion.** Raw GFS ensemble members cluster too tightly around the mean, producing overconfident probabilities. The bot inflates member spread by 15% (`SPREAD_INFLATION = 1.15`) to correct for this before computing edge.

**Hourly markets need real-time data.** For NYC hourly temperature markets, GFS forecasts are too stale close to resolution. The bot switches to METAR (live airport observations) within 90 minutes of close, using the observed temperature as near-ground-truth and falling back to the ensemble only in the ambiguous band (±3°F of threshold).

**Ticker time zones are a trap.** Kalshi's NYC hourly tickers encode the ET local hour, not UTC. The bot ignores the ticker hour entirely and uses `close_time` from the API (always UTC) as the authoritative target time.

**Missing data is normal.** NOMADS (ECMWF source) has intermittent outages. NWS point forecasts 404 for some grid cells. The bot degrades gracefully — multi-source consensus adjusts to however many sources are available.

---

## Setup

### Prerequisites

- Python 3.11+
- Kalshi account (free) with API key — [elections.kalshi.com](https://elections.kalshi.com)
- `cfgrib` + `eccodes` only required if `USE_AIGEFS=true` (adds 51-member ECMWF)

### Install

```bash
git clone https://github.com/elitn7/kalshi-weather-prediction-.git
cd kalshi-weather-prediction-
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your Kalshi API key
```

### Run

```bash
# Trading bot (dry run by default — no real money)
python main.py

# Dashboard (separate terminal)
python dashboard.py
# Open http://localhost:5000
```

### Configuration

All settings live in `.env`. Key options:

| Variable | Default | Description |
|---|---|---|
| `DRY_RUN` | `true` | Set `false` for live orders |
| `PAPER_BANKROLL_CENTS` | `50000` | Simulated $500 budget in dry-run |
| `KELLY_FRACTION` | `0.25` | Quarter-Kelly sizing |
| `MAX_POSITION_VALUE_CENTS` | `2000` | $20 max per trade |
| `MAX_DAILY_LOSS_CENTS` | `2000` | Kill switch threshold ($20) |
| `MAX_POSITIONS_PER_CITY` | `2` | Concentration limit per city |
| `USE_AIGEFS` | `false` | Enable 51-member ECMWF hybrid |
| `MIN_VOLUME` | `50` | Skip markets below this contract volume |

See `.env.example` for all options with descriptions.

---

## Project Structure

```
main.py          # scan loop, settlement checker, signal handling
analyzer.py      # market parsing, EV calculation, composite scoring
trader.py        # Kelly sizing, risk controls, order execution
weather.py       # ensemble fetch (GFS + ECMWF), METAR, NWS, Met.no
kalshi_client.py # Kalshi API wrapper + MockKalshiClient for testing
database.py      # SQLite schema, cycle/decision/settlement logging
dashboard.py     # Flask dashboard + /api/data endpoint
config.py        # all settings from environment
discover_series.py  # utility to find new Kalshi weather series tickers
```

---

## Disclaimer

This is an educational project. Prediction market trading involves financial risk. Past performance in dry-run mode does not guarantee live trading results. Use at your own risk.
