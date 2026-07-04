"""Monitor impact of temperature_high disable and NO-side fixes."""
import sqlite3
from datetime import datetime, timezone, timedelta
import config
import sys

def get_last_analysis_time():
    """Get timestamp from last monitoring run."""
    try:
        with open(".monitor_checkpoint", "r") as f:
            return f.read().strip()
    except FileNotFoundError:
        # Default to 2 hours ago
        return (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()

def save_checkpoint():
    """Save current timestamp for next run."""
    with open(".monitor_checkpoint", "w") as f:
        f.write(datetime.now(timezone.utc).isoformat())

def analyze_new_trades():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    last_check = get_last_analysis_time()

    # Get all trades placed since last check
    query = """
    SELECT
        td.ticker,
        td.variable,
        td.side,
        td.model_edge,
        td.composite_score,
        td.ensemble_agree,
        td.ts,
        s.pnl_cents,
        s.result
    FROM trade_decisions td
    LEFT JOIN settlements s ON td.ticker = s.ticker
    WHERE td.action != 'skip'
      AND td.ts > ?
    ORDER BY td.ts DESC
    """

    rows = conn.execute(query, (last_check,)).fetchall()
    trades = [dict(r) for r in rows]

    settled = [t for t in trades if t['pnl_cents'] is not None]
    unsettled = [t for t in trades if t['pnl_cents'] is None]

    print("=" * 100)
    print(f"MONITORING UPDATE — {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print(f"Since: {last_check}")
    print("=" * 100)

    if not trades:
        print("[OK] No new trades since last check")
        save_checkpoint()
        return

    print(f"New trades placed: {len(trades)}")
    print(f"  Settled: {len(settled)}")
    print(f"  Unsettled: {len(unsettled)}")
    print()

    # Check for temperature_high (should be zero)
    high_temp = [t for t in trades if t['variable'] == 'temperature_high']
    if high_temp:
        print(f"[ALERT] {len(high_temp)} temperature_high trades found (should be 0)")
        print()
    else:
        print("[OK] No temperature_high trades (good)")

    # Check for NO side
    yes_trades = [t for t in trades if t['side'] == 'yes']
    no_trades = [t for t in trades if t['side'] == 'no']

    print(f"Side distribution: {len(yes_trades)} YES, {len(no_trades)} NO")

    if no_trades:
        print(f"  [OK] NO-side fixed! Generated {len(no_trades)} NO trades")
    else:
        print(f"  [PENDING] Still no NO-side trades yet")
    print()

    # Win rate
    if settled:
        winners = [t for t in settled if t['pnl_cents'] > 0]
        losers = [t for t in settled if t['pnl_cents'] < 0]
        wr = len(winners) / len(settled) * 100
        total_pnl = sum(t['pnl_cents'] for t in settled) / 100
        avg_edge = sum(t['model_edge'] for t in settled) / len(settled)

        print(f"Settled trades performance:")
        print(f"  Win rate: {wr:.1f}% ({len(winners)}/{len(settled)})")
        print(f"  Total PnL: ${total_pnl:.2f}")
        print(f"  Avg edge: {avg_edge:+.4f}")
        print()

        # By side
        if yes_trades:
            yes_settled = [t for t in yes_trades if t['pnl_cents'] is not None]
            if yes_settled:
                yes_wr = len([t for t in yes_settled if t['pnl_cents'] > 0]) / len(yes_settled) * 100
                yes_pnl = sum(t['pnl_cents'] for t in yes_settled) / 100
                print(f"  YES side: {yes_wr:.1f}% WR, ${yes_pnl:.2f} PnL ({len(yes_settled)} settled)")

        if no_trades:
            no_settled = [t for t in no_trades if t['pnl_cents'] is not None]
            if no_settled:
                no_wr = len([t for t in no_settled if t['pnl_cents'] > 0]) / len(no_settled) * 100
                no_pnl = sum(t['pnl_cents'] for t in no_settled) / 100
                print(f"  NO side:  {no_wr:.1f}% WR, ${no_pnl:.2f} PnL ({len(no_settled)} settled)")
        print()

    # By variable
    if settled:
        by_var = {}
        for t in settled:
            var = t['variable']
            if var not in by_var:
                by_var[var] = []
            by_var[var].append(t)

        print(f"By variable:")
        for var in sorted(by_var.keys()):
            trades_var = by_var[var]
            wr = len([t for t in trades_var if t['pnl_cents'] > 0]) / len(trades_var) * 100
            pnl = sum(t['pnl_cents'] for t in trades_var) / 100
            avg_edge = sum(t['model_edge'] for t in trades_var) / len(trades_var)
            print(f"  {var:20s}: {wr:5.1f}% WR, ${pnl:7.2f} PnL, edge={avg_edge:+.4f} ({len(trades_var)} trades)")
        print()

    print("=" * 100)
    save_checkpoint()

if __name__ == "__main__":
    try:
        analyze_new_trades()
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
