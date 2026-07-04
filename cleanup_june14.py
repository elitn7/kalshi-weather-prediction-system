#!/usr/bin/env python3
"""Remove all trades from June 14 (2026-06-14)."""
import sqlite3
import os
from datetime import datetime

DB_PATH = os.environ.get("DB_PATH", "weather.db")

if not os.path.exists(DB_PATH):
    print(f"Database not found at {DB_PATH}")
    exit(1)

conn = sqlite3.connect(DB_PATH)
c = conn.cursor()

# Delete trade_decisions targeting June 14
c.execute("DELETE FROM trade_decisions WHERE target_date = '2026-06-14'")
removed_decisions = c.rowcount
print(f"Deleted {removed_decisions} trade_decisions targeting 2026-06-14")

# Delete settlements for June 14 markets
c.execute("DELETE FROM settlements WHERE ticker LIKE '%26JUN14%'")
removed_settlements = c.rowcount
print(f"Deleted {removed_settlements} settlements for 2026-06-14 markets")

# Delete orphaned scan_cycles (cycles with no remaining trade_decisions)
c.execute("""
    DELETE FROM scan_cycles
    WHERE id NOT IN (SELECT DISTINCT cycle_id FROM trade_decisions WHERE cycle_id IS NOT NULL)
""")
removed_cycles = c.rowcount
print(f"Deleted {removed_cycles} orphaned scan_cycles")

conn.commit()
conn.close()

print("\nCleanup complete. Bot can now take new trades.")
