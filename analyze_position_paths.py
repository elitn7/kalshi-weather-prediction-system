"""
Analyze historical price paths from position snapshots.

After 50+ trades have settled, run this to see:
- Complete price evolution for each trade
- Maximum Favorable & Adverse Excursion (MFE/MAE)
- Whether stop-loss rules would have helped or hurt

Usage:
    python analyze_position_paths.py
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from collections import defaultdict
import statistics

import config
import position_tracker


def get_all_settled_tickers() -> list[str]:
    """Get all tickers that have been settled."""
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.execute(
        "SELECT DISTINCT ticker FROM settlements ORDER BY ts DESC"
    )
    tickers = [row[0] for row in cursor.fetchall()]
    conn.close()
    return tickers


def simulate_exit_rule(
    snapshots: list[dict],
    rule_name: str,
    rule_fn,
) -> tuple[int, str]:
    """
    Simulate an exit rule on a trade's price path.

    rule_fn: takes (snapshot_list, index) and returns True if should exit
    Returns: (exit_pnl_cents, exit_reason)
    """
    for i, snap in enumerate(snapshots):
        should_exit, reason = rule_fn(snapshots, i)
        if should_exit:
            return snap.get("unrealized_pnl_cents", 0), reason

    # Held to settlement
    return snapshots[-1].get("unrealized_pnl_cents", 0), "settlement"


def main():
    settled_tickers = get_all_settled_tickers()

    if not settled_tickers:
        print("No settled trades found. Trades need to settle before analysis.")
        return

    print(f"\n{'='*80}")
    print(f"POSITION PATH ANALYSIS ({len(settled_tickers)} settled trades)")
    print(f"{'='*80}\n")

    all_analyses = []

    for ticker in settled_tickers[:10]:  # Show first 10 settled trades
        analysis = position_tracker.analyze_trade_path(ticker)

        if "error" in analysis:
            continue

        all_analyses.append(analysis)

        # Get the actual snapshots for detailed display
        conn = sqlite3.connect(config.DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.execute(
            "SELECT ts, current_mid_cents, unrealized_pnl_cents FROM position_snapshots "
            "WHERE ticker = ? ORDER BY ts",
            (ticker,),
        )
        snapshots = [dict(row) for row in cursor.fetchall()]
        conn.close()

        if not snapshots:
            continue

        # Display trade
        outcome = "WIN" if analysis["is_winner"] else "LOSS"
        print(f"{ticker} [{outcome}]")
        print(f"  Final P&L: ${analysis['final_pnl_cents']/100:+.2f}")
        print(f"  MFE (best unrealized): ${analysis['mfe_cents']/100:+.2f}")
        print(f"  MAE (worst unrealized): ${analysis['mae_cents']/100:+.2f}")
        if analysis['max_drawdown_cents'] != 0:
            print(f"  Max drawdown: ${analysis['max_drawdown_cents']/100:+.2f}")
        if analysis['max_recovery_cents'] > 0:
            print(f"  Recovery from worst: ${analysis['max_recovery_cents']/100:+.2f}")
        print(f"  Snapshots: {analysis['snapshots_count']}")

        # Show price timeline
        print("  Timeline:")
        for i, snap in enumerate(snapshots):
            ts = snap.get("ts", "")
            price = snap.get("current_mid_cents", 0)
            pnl = snap.get("unrealized_pnl_cents", 0)

            # Parse and format time
            try:
                dt = datetime.fromisoformat(ts.replace('Z', '+00:00'))
                time_str = dt.strftime("%H:%M")
            except:
                time_str = "??:??"

            marker = ""
            if pnl == analysis['mfe_cents']:
                marker = " <- MFE"
            elif pnl == analysis['mae_cents']:
                marker = " <- MAE"

            print(f"    {time_str} {price:3d}¢ P&L=${pnl/100:+.2f}{marker}")

        print()

    # Summary statistics
    if all_analyses:
        print(f"\n{'='*80}")
        print("AGGREGATE STATISTICS")
        print(f"{'='*80}\n")

        winners = [a for a in all_analyses if a["is_winner"]]
        losers = [a for a in all_analyses if not a["is_winner"]]

        print(f"Trades analyzed: {len(all_analyses)}")
        print(f"  Winners: {len(winners)}")
        print(f"  Losers: {len(losers)}")

        if winners:
            winner_maes = [a["mae_cents"] for a in winners]
            winner_mfes = [a["mfe_cents"] for a in winners]
            print(f"\nWINNERS:")
            print(f"  Min MAE (worst loss during trade): ${min(winner_maes)/100:+.2f}")
            print(f"  Max MAE: ${max(winner_maes)/100:+.2f}")
            print(f"  Avg MFE: ${statistics.mean(winner_mfes)/100:+.2f}")

        if losers:
            loser_maes = [a["mae_cents"] for a in losers]
            loser_finals = [a["final_pnl_cents"] for a in losers]
            print(f"\nLOSERS:")
            print(f"  Min MAE: ${min(loser_maes)/100:+.2f}")
            print(f"  Max MAE: ${max(loser_maes)/100:+.2f}")
            print(f"  Avg final loss: ${statistics.mean(loser_finals)/100:+.2f}")

        print(f"\n💡 INSIGHT:")
        print(f"   Look for patterns: Do winners have distinct MAE profiles?")
        print(f"   Do losers dip early or gradually decline?")
        print(f"   Could you separate them with a stop loss?")


if __name__ == "__main__":
    main()
