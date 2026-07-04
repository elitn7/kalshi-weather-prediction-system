#!/usr/bin/env python
"""
Analyze trade performance by model-market disagreement buckets.

Usage:
    python analyze_disagreement.py                    # all trades
    python analyze_disagreement.py --strategy v2026-06-15-frozen    # specific version
"""
from __future__ import annotations

import sys
from argparse import ArgumentParser

import database as db
import config


def format_table(title: str, rows: dict[str, dict]) -> str:
    """Format disagreement analysis as ASCII table."""
    lines = [
        "",
        f"  {title}",
        "  " + "=" * 95,
        "",
    ]

    if not rows:
        lines.append("  (No trades found)")
        return "\n".join(lines)

    # Header
    header = "  {:>12}  {:>6}  {:>5}  {:>5}  {:>8}  {:>12}  {:>12}"
    lines.append(header.format("Disagreement", "Trades", "Wins", "Loss%", "WR%", "Total P&L", "Avg P&L"))
    lines.append("  " + "-" * 95)

    for bucket in [
        "0.00-0.10",
        "0.10-0.20",
        "0.20-0.30",
        "0.30-0.40",
        "0.40-0.50",
        "0.50+",
    ]:
        if bucket not in rows:
            continue

        r = rows[bucket]
        trades = r["trades"]
        wins = r["wins"]
        losses = r["losses"]
        wr = r["win_rate"].rstrip("%")
        pnl_total = r["total_pnl_dollars"].strip("$")
        pnl_avg = r["avg_pnl_dollars"].strip("$")

        loss_pct = f"{100 - float(wr):.1f}%"

        lines.append(
            header.format(
                bucket,
                str(trades),
                str(wins),
                loss_pct,
                f"{wr}%",
                pnl_total,
                pnl_avg,
            )
        )

    lines.append("")
    return "\n".join(lines)


def main():
    parser = ArgumentParser(description="Analyze disagreement bucket performance")
    parser.add_argument(
        "--strategy",
        default="",
        help="Strategy version to analyze (default: all)",
    )
    args = parser.parse_args()

    config.validate()
    db.init_db()

    title = "All Trades" if not args.strategy else f"Strategy: {args.strategy}"
    results = db.analyze_disagreement_buckets(strategy_version=args.strategy)

    print(format_table(title, results))

    # Print summary
    total_trades = sum(r["trades"] for r in results.values())
    total_pnl = sum(r["total_pnl_cents"] for r in results.values())
    total_wins = sum(r["wins"] for r in results.values())

    if total_trades > 0:
        overall_wr = (total_wins / total_trades) * 100
        print(f"  TOTALS: {total_trades} trades | {total_wins} wins | {overall_wr:.1f}% WR | ${total_pnl/100:+.2f} P&L")
    print()


if __name__ == "__main__":
    main()
