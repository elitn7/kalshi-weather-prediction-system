"""
Build comprehensive trade replay reports answering the seven key questions.

For every settled trade, generate a detailed report showing:
1. Why did we enter? (edge, features, model vs market)
2. Which features created the edge?
3. Did forecasts change after entry?
4. Did market move before our model?
5. Maximum unrealized gain/loss?
6. Time underwater?
7. Earliest warning point?
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Optional

import config


def get_trade_entry_details(ticker: str) -> Optional[dict]:
    """Get the trade decision that led to this entry."""
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    row = conn.execute(
        """SELECT * FROM trade_decisions
           WHERE ticker = ? AND action != 'skip'
           ORDER BY ts DESC LIMIT 1""",
        (ticker,)
    ).fetchone()

    conn.close()
    return dict(row) if row else None


def get_settlement_details(ticker: str) -> Optional[dict]:
    """Get the settlement result."""
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    row = conn.execute(
        "SELECT * FROM settlements WHERE ticker = ? ORDER BY ts DESC LIMIT 1",
        (ticker,)
    ).fetchone()

    conn.close()
    return dict(row) if row else None


def get_position_snapshots(ticker: str) -> list[dict]:
    """Get all position snapshots for this trade."""
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    rows = conn.execute(
        "SELECT * FROM position_snapshots WHERE ticker = ? ORDER BY ts",
        (ticker,)
    ).fetchall()

    conn.close()
    return [dict(row) for row in rows]


def estimate_feature_importance(entry: dict) -> dict:
    """
    Estimate which features drove the prediction.

    This is a rough approximation without actual SHAP values.
    Real implementation would log actual feature importance at entry time.
    """
    model_prob = entry.get('model_prob', 0)
    market_mid = entry.get('market_mid', 0.5)
    composite_score = entry.get('composite_score', 0)
    ensemble_agree = entry.get('ensemble_agree', 0)
    spread_cents = entry.get('spread_cents', 0)
    volume = entry.get('volume', 0)
    book_imbalance = entry.get('book_imbalance', 0)
    disagreement = abs(model_prob - market_mid)

    # Rough feature importance estimation
    features = {
        "Model confidence": {
            "value": f"{model_prob*100:.1f}%",
            "contribution": f"+{(model_prob - 0.5) * 100:.0f}%" if model_prob > 0.5 else f"{(model_prob - 0.5) * 100:.0f}%"
        },
        "Ensemble agreement": {
            "value": f"{ensemble_agree*100:.1f}%",
            "contribution": "supports high confidence" if ensemble_agree > 0.7 else "low agreement"
        },
        "Market disagreement": {
            "value": f"{disagreement*100:.1f}%",
            "contribution": "high (contrarian bet)" if disagreement > 0.30 else "low (consensus)"
        },
        "Composite score": {
            "value": f"{composite_score:.3f}",
            "contribution": "high quality" if composite_score > 0.35 else "lower quality"
        },
        "Spread": {
            "value": f"{spread_cents}¢",
            "contribution": "tight (good)" if spread_cents < 5 else "wide (risky)"
        },
        "Volume": {
            "value": f"{volume} contracts",
            "contribution": "liquid" if volume > 100 else "illiquid"
        },
    }

    return features


def analyze_forecast_evolution(snapshots: list[dict], entry: dict) -> dict:
    """
    Analyze how forecasts changed during the trade.

    This shows whether forecast revisions contributed to losses.
    """
    if not snapshots:
        return {"status": "no_snapshots"}

    entry_forecast_temp = entry.get('forecast_temp', 0) if entry else 0

    # Extract forecast temps from snapshots
    forecast_temps = [s.get('forecast_temp', 0) for s in snapshots if s.get('forecast_temp')]

    if not forecast_temps:
        return {"status": "no_forecast_data"}

    # Analyze revisions
    revisions = []
    for i in range(1, len(forecast_temps)):
        change = forecast_temps[i] - forecast_temps[i-1]
        if abs(change) > 0.1:  # Only count meaningful revisions
            revisions.append({
                "from": forecast_temps[i-1],
                "to": forecast_temps[i],
                "change": change,
                "index": i
            })

    return {
        "status": "analyzed",
        "entry_forecast": forecast_temps[0] if forecast_temps else None,
        "final_forecast": forecast_temps[-1] if forecast_temps else None,
        "total_revision": (forecast_temps[-1] - forecast_temps[0]) if forecast_temps else 0,
        "revisions": revisions,
        "number_of_updates": len(forecast_temps)
    }


def analyze_market_repricing(snapshots: list[dict], entry: dict) -> dict:
    """
    Analyze whether market repriced faster than model updated.
    """
    if not snapshots:
        return {"status": "no_snapshots"}

    entry_market_mid = entry.get('market_mid', 0.5)
    entry_model_prob = entry.get('model_prob', 0.5)

    # Extract model and market data from snapshots
    updates = []
    for snap in snapshots:
        updates.append({
            "ts": snap.get('ts'),
            "model_prob": snap.get('current_model_prob', snap.get('entry_model_prob')),
            "market_mid": snap.get('market_mid'),
            "seconds_since_entry": snap.get('seconds_since_entry', 0)
        })

    if not updates:
        return {"status": "no_data"}

    # Find first major market repricing
    first_market_move = None
    for update in updates:
        market_move = abs(update['market_mid'] - entry_market_mid) if update['market_mid'] else 0
        if market_move > 0.10:  # 10% repricing
            first_market_move = {
                "seconds": update['seconds_since_entry'],
                "old_market": f"{entry_market_mid*100:.1f}%",
                "new_market": f"{update['market_mid']*100:.1f}%" if update['market_mid'] else "?",
                "move": f"{market_move*100:+.1f}%"
            }
            break

    # Find first model update
    first_model_update = None
    for update in updates:
        model_move = abs(update['model_prob'] - entry_model_prob) if update['model_prob'] else 0
        if model_move > 0.05:  # 5% model shift
            first_model_update = {
                "seconds": update['seconds_since_entry'],
                "old_model": f"{entry_model_prob*100:.1f}%",
                "new_model": f"{update['model_prob']*100:.1f}%",
                "move": f"{model_move*100:+.1f}%"
            }
            break

    return {
        "status": "analyzed",
        "first_market_repricing": first_market_move,
        "first_model_update": first_model_update,
        "market_faster": (
            first_market_move and first_model_update and
            first_market_move['seconds'] < first_model_update['seconds']
        )
    }


def analyze_mfe_mae(snapshots: list[dict]) -> dict:
    """
    Maximum Favorable Excursion and Maximum Adverse Excursion.
    """
    if not snapshots:
        return {"status": "no_snapshots"}

    pnls = [s.get('unrealized_pnl_cents', 0) for s in snapshots]

    if not pnls:
        return {"status": "no_pnl_data"}

    mfe = max(pnls) if pnls else 0
    mae = min(pnls) if pnls else 0

    # Find when they occurred
    mfe_idx = pnls.index(mfe) if mfe in pnls else 0
    mae_idx = pnls.index(mae) if mae in pnls else 0

    mfe_time = snapshots[mfe_idx].get('ts', '') if mfe_idx < len(snapshots) else ''
    mae_time = snapshots[mae_idx].get('ts', '') if mae_idx < len(snapshots) else ''

    # Time metrics
    underwater_seconds = 0
    above_entry_seconds = 0
    for snap in snapshots:
        pnl = snap.get('unrealized_pnl_cents', 0)
        if pnl < 0:
            underwater_seconds += 1  # Rough estimate (1 snapshot per cycle)
        elif pnl > 0:
            above_entry_seconds += 1

    return {
        "status": "analyzed",
        "mfe_cents": mfe,
        "mfe_dollars": f"${mfe/100:+.2f}",
        "mae_cents": mae,
        "mae_dollars": f"${mae/100:+.2f}",
        "mfe_time": mfe_time,
        "mae_time": mae_time,
        "underwater_snapshots": underwater_seconds,
        "above_entry_snapshots": above_entry_seconds
    }


def generate_trade_report(ticker: str) -> dict:
    """Generate the complete seven-question report for a trade."""
    entry = get_trade_entry_details(ticker)
    settlement = get_settlement_details(ticker)
    snapshots = get_position_snapshots(ticker)

    if not entry or not settlement:
        return {"status": "incomplete_data", "ticker": ticker}

    report = {
        "ticker": ticker,
        "city": entry.get('city'),
        "variable": entry.get('variable'),
        "side": entry.get('side'),
        "result": settlement.get('result'),
        "pnl_cents": settlement.get('pnl_cents'),
        "pnl_dollars": f"${settlement.get('pnl_cents', 0)/100:+.2f}",

        # The seven questions
        "q1_why_entered": {
            "model_prob": f"{entry.get('model_prob', 0)*100:.1f}%",
            "market_mid": f"{entry.get('market_mid', 0)*100:.1f}%",
            "model_edge": f"{entry.get('model_edge', 0)*100:+.1f}%",
            "composite_score": f"{entry.get('composite_score', 0):.3f}",
            "ensemble_agree": f"{entry.get('ensemble_agree', 0)*100:.1f}%"
        },

        "q2_features": estimate_feature_importance(entry),

        "q3_forecast_change": analyze_forecast_evolution(snapshots, entry),

        "q4_market_repricing": analyze_market_repricing(snapshots, entry),

        "q5_mfe_mae": analyze_mfe_mae(snapshots),

        # Q6 and Q7 derived from above
        "q6_max_loss_and_time": f"${analyze_mfe_mae(snapshots).get('mae_dollars', 'N/A')} (MAE)",

        "q7_earliest_warning": determine_earliest_warning(snapshots, settlement)
    }

    return report


def determine_earliest_warning(snapshots: list[dict], settlement: dict) -> dict:
    """
    For losing trades, determine the earliest point we could have known.
    """
    if not snapshots or settlement.get('result') != 'loss':
        return {"status": "not_applicable"}

    # For losers, find the first moment of significant adverse move
    for i, snap in enumerate(snapshots):
        pnl = snap.get('unrealized_pnl_cents', 0)
        if pnl < -25:  # Lost 25¢ or more
            return {
                "status": "identified",
                "at_seconds": snap.get('seconds_since_entry', 0),
                "pnl_at_warning": f"${pnl/100:.2f}",
                "market_mid": f"{snap.get('market_mid', 0)*100:.1f}%",
                "model_prob": f"{snap.get('current_model_prob', 0)*100:.1f}%"
            }

    return {"status": "no_early_warning"}


def main():
    """Generate reports for all settled trades."""
    conn = sqlite3.connect(config.DB_PATH)
    tickers = conn.execute(
        "SELECT DISTINCT ticker FROM settlements ORDER BY ts DESC"
    ).fetchall()
    conn.close()

    print("\n" + "="*80)
    print("COMPREHENSIVE TRADE REPLAY REPORTS")
    print("="*80)

    for ticker_row in tickers[:5]:  # Show first 5 for now
        ticker = ticker_row[0]
        report = generate_trade_report(ticker)

        print(f"\n{ticker} [{report.get('result', '?').upper()}] {report.get('pnl_dollars', '?')}")
        print("-" * 80)

        print(f"\nQ1: Why did we enter?")
        q1 = report.get('q1_why_entered', {})
        print(f"  Model: {q1.get('model_prob')}  Market: {q1.get('market_mid')}  Edge: {q1.get('model_edge')}")

        print(f"\nQ2: Which features drove the edge?")
        q2 = report.get('q2_features', {})
        for feature, data in list(q2.items())[:3]:
            print(f"  {feature}: {data.get('value')} ({data.get('contribution')})")

        print(f"\nQ3: Did forecasts change after entry?")
        q3 = report.get('q3_forecast_change', {})
        if q3.get('status') == 'analyzed':
            print(f"  Entry forecast: {q3.get('entry_forecast')}°F")
            print(f"  Final forecast: {q3.get('final_forecast')}°F")
            print(f"  Total revision: {q3.get('total_revision'):+.1f}°F")
            if q3.get('revisions'):
                print(f"  Number of revisions: {len(q3.get('revisions'))}")

        print(f"\nQ4: Did market move before model?")
        q4 = report.get('q4_market_repricing', {})
        if q4.get('first_market_repricing'):
            print(f"  Market: {q4['first_market_repricing']}")
        if q4.get('first_model_update'):
            print(f"  Model: {q4['first_model_update']}")
        if q4.get('market_faster'):
            print(f"  >>> Market moved FIRST")

        print(f"\nQ5-Q6: MFE/MAE")
        q5 = report.get('q5_mfe_mae', {})
        if q5.get('status') == 'analyzed':
            print(f"  MFE: {q5.get('mfe_dollars')}")
            print(f"  MAE: {q5.get('mae_dollars')}")

        print(f"\nQ7: Earliest warning?")
        q7 = report.get('q7_earliest_warning', {})
        if q7.get('status') == 'identified':
            print(f"  At {q7.get('at_seconds')}s: {q7.get('pnl_at_warning')}")


if __name__ == "__main__":
    main()
