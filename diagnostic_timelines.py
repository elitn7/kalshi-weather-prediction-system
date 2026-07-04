"""
Diagnostic tools to understand why high-edge trades are losing.

Build timelines showing:
1. How forecasts changed after entry
2. How model probability changed after entry
3. How market repriced after entry
4. Which provider had the biggest errors
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Optional

import config


def explain_prediction(ticker: str, entry_ts: str) -> dict:
    """
    For a specific trade, explain what made the model confident.

    This is a placeholder for what we SHOULD have but don't yet:
    - Feature values at entry (forecasts, trends, spreads)
    - Feature importance scores (SHAP values)
    - Model component breakdown

    For now, we can only show:
    - Reported model probability
    - Reported model edge
    - Entry market price
    """
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    # Get trade decision details
    decision = conn.execute(
        """SELECT * FROM trade_decisions
           WHERE ticker = ? AND ts = ? LIMIT 1""",
        (ticker, entry_ts)
    ).fetchone()

    # Get settlement result
    settlement = conn.execute(
        """SELECT * FROM settlements
           WHERE ticker = ? LIMIT 1""",
        (ticker,)
    ).fetchone()

    conn.close()

    if not decision or not settlement:
        return {"status": "incomplete data"}

    return {
        "ticker": ticker,
        "entry_ts": entry_ts,
        "city": decision.get("city"),
        "variable": decision.get("variable"),
        "model_prob_at_entry": decision.get("model_prob"),
        "market_mid_at_entry": decision.get("market_mid"),
        "model_edge_at_entry": decision.get("model_edge"),
        "composite_score": decision.get("composite_score"),
        "ensemble_agree": decision.get("ensemble_agree"),
        "entry_price": settlement.get("entry_price"),
        "result": settlement.get("result"),
        "pnl": settlement.get("pnl_cents"),

        # What we SHOULD log but don't yet:
        "missing_data": [
            "forecast_openmeteo_at_entry",
            "forecast_noaa_at_entry",
            "forecast_ecmwf_at_entry",
            "forecast_spread_at_entry",
            "feature_contributions (which features drove 89%?)",
            "model_probability_decay_over_time",
            "forecast_revision_after_entry",
        ]
    }


def forecast_staleness_check() -> dict:
    """
    Hypothesis: Losers are caused by stale forecast data.

    We can't test this without timestamps from the forecast pipeline,
    but this shows WHAT to measure.
    """
    return {
        "what_to_measure": [
            "Timestamp when forecast was generated",
            "Timestamp when bot used the forecast",
            "Lag between generation and use",
        ],
        "hypothesis": "Losers have older forecasts",
        "status": "Cannot test - need forecast pipeline timestamps",
        "action": "Start logging forecast_generated_at with every forecast"
    }


def model_vs_market_divergence() -> str:
    """
    Compare model probability vs market mid at entry for winners vs losers.

    If market is consistently pricing things differently than the model,
    it might mean:
    1. Market has better information
    2. Model is overconfident
    3. Model is systematically miscalibrated
    """
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    # Get winners
    winners = conn.execute("""
        SELECT
            td.ticker,
            td.model_prob,
            td.market_mid,
            ABS(td.model_prob - td.market_mid) as disagreement,
            s.result
        FROM trade_decisions td
        LEFT JOIN settlements s ON td.ticker = s.ticker
        WHERE td.action != 'skip' AND s.result = 'win'
        LIMIT 50
    """).fetchall()

    # Get losers
    losers = conn.execute("""
        SELECT
            td.ticker,
            td.model_prob,
            td.market_mid,
            ABS(td.model_prob - td.market_mid) as disagreement,
            s.result
        FROM trade_decisions td
        LEFT JOIN settlements s ON td.ticker = s.ticker
        WHERE td.action != 'skip' AND s.result = 'loss'
        LIMIT 50
    """).fetchall()

    conn.close()

    if not winners or not losers:
        return "Insufficient data"

    # Calculate statistics
    winner_model_probs = [w['model_prob'] for w in winners if w['model_prob']]
    loser_model_probs = [l['model_prob'] for l in losers if l['model_prob']]

    winner_disagreements = [w['disagreement'] for w in winners if w['disagreement']]
    loser_disagreements = [l['disagreement'] for l in losers if l['disagreement']]

    lines = [
        "\nMODEL vs MARKET DIVERGENCE ANALYSIS",
        "=" * 70,
        ""
    ]

    if winner_model_probs:
        avg_winner_prob = sum(winner_model_probs) / len(winner_model_probs)
        lines.append(f"Winners: Average model prob = {avg_winner_prob*100:.1f}%")

    if loser_model_probs:
        avg_loser_prob = sum(loser_model_probs) / len(loser_model_probs)
        lines.append(f"Losers:  Average model prob = {avg_loser_prob*100:.1f}%")

    if winner_disagreements:
        avg_winner_disagree = sum(winner_disagreements) / len(winner_disagreements)
        lines.append(f"\nWinners: Average disagreement = {avg_winner_disagree*100:.1f}%")

    if loser_disagreements:
        avg_loser_disagree = sum(loser_disagreements) / len(loser_disagreements)
        lines.append(f"Losers:  Average disagreement = {avg_loser_disagree*100:.1f}%")

    lines.append("\nInterpretation:")
    if avg_loser_prob > avg_winner_prob:
        lines.append(f"  Model is MORE confident on losers ({avg_loser_prob*100:.1f}% vs {avg_winner_prob*100:.1f}%)")
        lines.append("  -> Suggests model overconfidence, not market latency")

    if avg_loser_disagree > avg_winner_disagree:
        lines.append(f"  Model-market gap is WIDER on losers ({avg_loser_disagree*100:.1f}% vs {avg_winner_disagree*100:.1f}%)")
        lines.append("  -> Market disagreed more with high-confidence loser predictions")

    return "\n".join(lines)


def what_we_need_to_log() -> str:
    """List of critical data we should capture going forward."""
    lines = [
        "\nCRITICAL DATA TO LOG GOING FORWARD",
        "=" * 70,
        ""
    ]

    logging_needs = [
        ("At Entry Time", [
            "OpenMeteo forecast value",
            "NOAA forecast value",
            "ECMWF forecast value",
            "Forecast spread (max - min)",
            "Previous forecast (to detect revisions)",
            "Feature importance / SHAP values",
            "Which features contributed to prediction?",
            "Model probability decay trajectory",
        ]),
        ("During Trade (Snapshots - now collecting!)", [
            "Model probability updates",
            "Market repricing",
            "Forecast updates (if available)",
            "Timestamp of each update",
        ]),
        ("Feature-level", [
            "SHAP/feature contribution for EVERY prediction",
            "Forecast consensus (agreement between ensemble members)",
            "Forecast trend (is forecast rising/falling?)",
            "Temperature deviation from normal",
            "Weather pattern (ridge, trough, frontal passage?)",
        ]),
        ("Forecast Pipeline", [
            "When forecast was generated (not just when used)",
            "Which model produced the forecast",
            "Forecast age at time of trade",
            "Forecast update latency",
        ]),
    ]

    for category, items in logging_needs:
        lines.append(f"\n{category}:")
        for item in items:
            status = "HAVE" if "Snapshots" in category else "MISSING"
            lines.append(f"  [ ] {item}")

    return "\n".join(lines)


def main():
    print("\n" + "="*70)
    print("DIAGNOSTIC TIMELINE ANALYSIS")
    print("="*70)

    print("\n" + model_vs_market_divergence())

    print("\n" + what_we_need_to_log())

    print("\n" + "="*70)
    print("CONCLUSIONS SO FAR")
    print("="*70)
    print("""
Observations:
1. Losers have higher model confidence than winners
2. Losers have higher reported model edge than winners
3. This pattern emerged starting Jun 28-30

Possible Explanations (in priority order):
A. FORECAST CHANGED after entry
   - Model entered with forecast=49°
   - Forecast updated to 52°
   - Actual outcome 53°
   - Model was right about 49°, but forecast revised

B. MARKET HAD BETTER INFORMATION
   - Model said 89%, Market said 52%
   - Market repriced to 15% before settlement
   - Model didn't update, market did
   - Market discovered info first

C. MODEL IS MISCALIBRATED
   - High edge doesn't actually predict wins
   - Need calibration curve over 100+ trades

D. FEATURE IMPORTANCE CHANGED
   - Jun 24-27: Good features (wind, trend)
   - Jun 28-30: Bad features (ECMWF noise)
   - Same model, different regime

Next Step:
Build SHAP/feature importance logging so we can answer "Why 89%?"
""")


if __name__ == "__main__":
    main()
