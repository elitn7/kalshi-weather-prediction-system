"""
Systematic comparison of winners vs losers to identify causal factors.

This answers: What actually separates winning trades from losing ones?
"""
from __future__ import annotations

import sqlite3
import statistics

import config


def get_all_trades_summary() -> list[dict]:
    """Get summary data for all settled trades."""
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    query = """
    SELECT
        s.ticker,
        s.result,
        s.pnl_cents,
        td.model_prob as entry_model_prob,
        td.market_mid as entry_market_mid,
        td.model_edge,
        td.composite_score,
        td.ensemble_agree,
        td.spread_cents,
        td.volume,
        ABS(td.model_prob - td.market_mid) as disagreement,
        COUNT(ps.id) as snapshot_count
    FROM settlements s
    LEFT JOIN trade_decisions td ON s.ticker = td.ticker
    LEFT JOIN position_snapshots ps ON s.ticker = ps.ticker
    GROUP BY s.ticker
    """

    rows = conn.execute(query).fetchall()
    conn.close()

    return [dict(row) for row in rows]


def calculate_metrics(trades: list[dict]) -> dict:
    """Calculate statistics for a group of trades."""
    if not trades:
        return {}

    pnls = [t['pnl_cents'] for t in trades if t['pnl_cents']]
    model_probs = [t['entry_model_prob'] for t in trades if t['entry_model_prob']]
    edges = [t['model_edge'] for t in trades if t['model_edge']]
    composites = [t['composite_score'] for t in trades if t['composite_score']]
    disagreements = [t['disagreement'] for t in trades if t['disagreement']]
    ensembles = [t['ensemble_agree'] for t in trades if t['ensemble_agree']]

    return {
        'count': len(trades),
        'avg_pnl': statistics.mean(pnls) if pnls else 0,
        'median_pnl': statistics.median(pnls) if pnls else 0,
        'min_pnl': min(pnls) if pnls else 0,
        'max_pnl': max(pnls) if pnls else 0,
        'avg_model_prob': statistics.mean(model_probs) if model_probs else 0,
        'avg_edge': statistics.mean(edges) if edges else 0,
        'avg_composite': statistics.mean(composites) if composites else 0,
        'avg_disagreement': statistics.mean(disagreements) if disagreements else 0,
        'avg_ensemble_agree': statistics.mean(ensembles) if ensembles else 0,
    }


def main():
    trades = get_all_trades_summary()

    if not trades:
        print("No trades found")
        return

    winners = [t for t in trades if t['result'] == 'win']
    losers = [t for t in trades if t['result'] == 'loss']

    winner_metrics = calculate_metrics(winners)
    loser_metrics = calculate_metrics(losers)

    print("\n" + "="*80)
    print("WINNERS vs LOSERS: COMPREHENSIVE COMPARISON")
    print("="*80)

    print(f"\nSample size: {winner_metrics['count']} winners, {loser_metrics['count']} losers\n")

    # Comparison table
    print(f"{'Metric':30} {'Winners':20} {'Losers':20} {'Difference':15}")
    print("-" * 85)

    metrics_to_show = [
        ('Avg P&L', 'avg_pnl', lambda x: f"${x/100:+.2f}"),
        ('Min/Max P&L', None, None),  # Special handling
        ('Model Prob at Entry', 'avg_model_prob', lambda x: f"{x*100:.1f}%"),
        ('Model Edge', 'avg_edge', lambda x: f"{x*100:.1f}%"),
        ('Disagreement', 'avg_disagreement', lambda x: f"{x*100:.1f}%"),
        ('Ensemble Agreement', 'avg_ensemble_agree', lambda x: f"{x*100:.1f}%"),
        ('Composite Score', 'avg_composite', lambda x: f"{x:.3f}"),
    ]

    for label, key, fmt in metrics_to_show:
        if key is None:
            # Special case for min/max
            w_min = f"${winner_metrics['min_pnl']/100:.2f}"
            w_max = f"${winner_metrics['max_pnl']/100:.2f}"
            l_min = f"${loser_metrics['min_pnl']/100:.2f}"
            l_max = f"${loser_metrics['max_pnl']/100:.2f}"
            print(f"{label:30} {w_min} to {w_max:12} {l_min} to {l_max:12}")
        else:
            w_val = winner_metrics.get(key, 0)
            l_val = loser_metrics.get(key, 0)
            diff = w_val - l_val
            w_str = fmt(w_val) if fmt else str(w_val)
            l_str = fmt(l_val) if fmt else str(l_val)
            diff_str = f"{diff:+.2f}" if isinstance(diff, float) else str(diff)
            print(f"{label:30} {w_str:20} {l_str:20} {diff_str:15}")

    # Analysis
    print("\n" + "="*80)
    print("ANALYSIS: Which variables predict outcomes?")
    print("="*80)

    print("\nModel Probability:")
    prob_diff = winner_metrics['avg_model_prob'] - loser_metrics['avg_model_prob']
    if abs(prob_diff) > 0.05:
        print(f"  Difference: {prob_diff*100:+.1f}%")
        if prob_diff > 0:
            print(f"  -> Winners have HIGHER model confidence")
        else:
            print(f"  -> Losers have HIGHER model confidence (overconfidence?)")
    else:
        print(f"  Difference: {prob_diff*100:+.1f}% (negligible)")

    print("\nDisagreement (Model-Market Gap):")
    disagree_diff = winner_metrics['avg_disagreement'] - loser_metrics['avg_disagreement']
    if abs(disagree_diff) > 0.03:
        print(f"  Difference: {disagree_diff*100:+.1f}%")
        if disagree_diff > 0:
            print(f"  -> Winners have MORE disagreement (contrarian bets work)")
        else:
            print(f"  -> Losers have MORE disagreement (avoid contrarian?)")
    else:
        print(f"  Difference: {disagree_diff*100:+.1f}% (not predictive)")

    print("\nEnsemble Agreement:")
    ensemble_diff = winner_metrics['avg_ensemble_agree'] - loser_metrics['avg_ensemble_agree']
    if abs(ensemble_diff) > 0.03:
        print(f"  Difference: {ensemble_diff*100:+.1f}%")
        if ensemble_diff > 0:
            print(f"  -> Winners have MORE ensemble agreement (consensus wins)")
        else:
            print(f"  -> Losers have MORE agreement (disagreement wins?)")
    else:
        print(f"  Difference: {ensemble_diff*100:+.1f}% (not predictive)")

    print("\n" + "="*80)
    print("KEY INSIGHT")
    print("="*80)

    if prob_diff > 0:
        print("\nWinners have HIGHER model confidence than losers.")
        print("This contradicts the 'model overconfidence' hypothesis.")
    else:
        print("\nLosers have HIGHER model confidence than winners.")
        print("This supports the 'model overconfidence' hypothesis.")

    if abs(disagree_diff) > 0.05:
        if disagree_diff > 0:
            print("\nWinners trade when model DISAGREES with market (contrarian works).")
            print("Losers trade when model AGREES with market (consensus fails).")
        else:
            print("\nWinners trade when model AGREES with market (consensus works).")
            print("Losers trade when model DISAGREES with market (contrarian fails).")
    else:
        print("\nDisagreement doesn't clearly separate winners from losers.")
        print("Need to investigate other factors (forecast changes, timing, etc.)")

    print("\nNEXT: Position snapshots will show whether forecasts changed after entry.")
    print("      This is likely the real differentiator between wins and losses.")


if __name__ == "__main__":
    main()
