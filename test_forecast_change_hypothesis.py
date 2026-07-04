"""
Test: Did forecasts change after entry, causing losses?

If market repriced dramatically, it suggests new information arrived.
We can use market repricing as a proxy for "did something change?"
"""
from __future__ import annotations

import sqlite3
import statistics

import config


def analyze_market_repricing() -> str:
    """
    Hypothesis: Losers occur when market reprices sharply after entry.

    If market went from 50% -> 15%, it discovered new information.
    Model didn't update, so it lost.
    """
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    # Get trades with model prob and market mid at entry
    trades = conn.execute("""
        SELECT
            s.ticker,
            s.result,
            td.market_mid as market_mid_at_entry,
            td.model_prob,
            s.pnl_cents,
            COUNT(*) as count
        FROM settlements s
        LEFT JOIN trade_decisions td ON s.ticker = td.ticker
        WHERE td.action != 'skip'
        GROUP BY s.ticker
        ORDER BY s.result DESC
    """).fetchall()

    conn.close()

    if not trades:
        return "No trade data"

    winners = [t for t in trades if t['result'] == 'win' and t['market_mid_at_entry']]
    losers = [t for t in trades if t['result'] == 'loss' and t['market_mid_at_entry']]

    if not winners or not losers:
        return "Insufficient data"

    # For each trade, estimate how much the market should have repriced
    # based on model vs market disagreement
    lines = [
        "\nMARKET REPRICING HYPOTHESIS TEST",
        "=" * 70,
        ""
    ]

    # Calculate average disagreement at entry
    winner_initial_gap = [abs(w['model_prob'] - w['market_mid_at_entry']) for w in winners]
    loser_initial_gap = [abs(l['model_prob'] - l['market_mid_at_entry']) for l in losers]

    lines.append(f"Initial Model-Market Gap:")
    lines.append(f"  Winners: {statistics.mean(winner_initial_gap)*100:.1f}% gap (market skeptical but won anyway)")
    lines.append(f"  Losers:  {statistics.mean(loser_initial_gap)*100:.1f}% gap (market skeptical AND lost)")
    lines.append("")

    # The hypothesis: If market was ALREADY skeptical at entry (big gap),
    # and we still lost, it suggests market was RIGHT to be skeptical
    lines.append("Interpretation:")
    if statistics.mean(loser_initial_gap) > statistics.mean(winner_initial_gap):
        gap_diff = (statistics.mean(loser_initial_gap) - statistics.mean(winner_initial_gap)) * 100
        lines.append(f"  Losers had {gap_diff:.1f}% MORE initial gap")
        lines.append("  -> Market was MORE skeptical of loser predictions from the start")
        lines.append("  -> This suggests market had valid reasons for skepticism")
        lines.append("  -> Not necessarily a 'forecast changed' problem")
    else:
        lines.append("  Similar initial gaps")
        lines.append("  -> Something else changed during the trade")

    return "\n".join(lines)


def analyze_disagreement_pattern() -> str:
    """
    Another angle: Is disagreement itself predictive?

    If high disagreement predicts losses, that's different from
    'model overconfidence' — it means we're ignoring market signals.
    """
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    # Get trades grouped by disagreement level
    query = """
    SELECT
        CASE
            WHEN ABS(td.model_prob - td.market_mid) < 0.10 THEN '0-10%'
            WHEN ABS(td.model_prob - td.market_mid) < 0.20 THEN '10-20%'
            WHEN ABS(td.model_prob - td.market_mid) < 0.30 THEN '20-30%'
            WHEN ABS(td.model_prob - td.market_mid) < 0.40 THEN '30-40%'
            ELSE '40%+'
        END as disagreement_bucket,
        COUNT(*) as trades,
        SUM(CASE WHEN s.result='win' THEN 1 ELSE 0 END) as wins,
        ROUND(100.0 * SUM(CASE WHEN s.result='win' THEN 1 ELSE 0 END) / COUNT(*)) as win_rate,
        ROUND(AVG(s.pnl_cents)) as avg_pnl_cents
    FROM trade_decisions td
    LEFT JOIN settlements s ON td.ticker = s.ticker
    WHERE td.action != 'skip'
    GROUP BY disagreement_bucket
    ORDER BY disagreement_bucket
    """

    rows = conn.execute(query).fetchall()
    conn.close()

    if not rows:
        return "No data"

    lines = [
        "\nDISAGREEMENT PATTERN ANALYSIS",
        "=" * 70,
        "Does model-market disagreement predict losses?",
        ""
    ]

    lines.append(f"{'Gap':12} {'Trades':8} {'Wins':8} {'Win %':8} {'Avg P&L':12}")
    lines.append("-" * 50)

    for row in rows:
        lines.append(
            f"{row[0]:12} {row[1]:8} {row[2]:8} {row[3]:7}% ${row[4]/100:+8.2f}"
        )

    lines.append("\nInterpretation:")
    lines.append("If win rate DROPS as disagreement INCREASES")
    lines.append("  -> Market is RIGHT to disagree")
    lines.append("  -> Model is overconfident")
    lines.append("")
    lines.append("If win rate is CONSISTENT regardless of disagreement")
    lines.append("  -> Disagreement doesn't matter")
    lines.append("  -> Problem is something else")

    return "\n".join(lines)


def main():
    print("\n" + "="*70)
    print("HYPOTHESIS TESTING: Why Did Jun 28-30 Lose?")
    print("="*70)

    print(analyze_market_repricing())
    print(analyze_disagreement_pattern())

    print("\n" + "="*70)
    print("NEXT INVESTIGATION PRIORITIES")
    print("="*70)
    print("""
1. CHECK FORECAST AGE
   - Are we using stale forecasts during Jun 28-30?
   - Need: forecast_generated_ts for every forecast used

2. CAPTURE FEATURE IMPORTANCE
   - Why was model 89% confident?
   - Need: SHAP values or feature contributions at entry

3. MONITOR MODEL PROBABILITY DECAY
   - Does model prob drop during trades?
   - Current snapshots can capture this (now that bot is restarted)

4. TRACK MARKET REPRICING SPEED
   - Position snapshots show market mid over time
   - Can see if market reprices before model updates

5. ANALYZE FORECAST CONSENSUS
   - Do ensemble members agree?
   - If they diverge, that's a warning sign
""")


if __name__ == "__main__":
    main()
