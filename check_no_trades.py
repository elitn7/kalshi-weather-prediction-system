"""Check whether NO trades are being skipped or never identified."""
import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Check skip reasons
skip_reasons = conn.execute("""
    SELECT skip_reason, COUNT(*) as count
    FROM trade_decisions
    WHERE action = 'skip'
    GROUP BY skip_reason
    ORDER BY count DESC
""").fetchall()

print("Skip reasons (why trades were rejected):")
for row in skip_reasons:
    print(f"  {row['skip_reason']:30s}: {row['count']:4d}")

print()

# Check if there are any attempts at NO side (placed or skipped)
no_attempts = conn.execute("""
    SELECT COUNT(*) as count FROM trade_decisions
    WHERE side = 'no'
""").fetchone()

print(f"Total NO side attempts: {no_attempts['count']}")

# Check edge distribution
edges = conn.execute("""
    SELECT
        COUNT(*) as total,
        SUM(CASE WHEN model_edge < 0 THEN 1 ELSE 0 END) as negative_edges,
        SUM(CASE WHEN model_edge = 0 THEN 1 ELSE 0 END) as zero_edges,
        SUM(CASE WHEN model_edge > 0 THEN 1 ELSE 0 END) as positive_edges
    FROM trade_decisions
    WHERE action != 'skip'
""").fetchone()

print()
print("Edge distribution (placed trades only):")
print(f"  Total placed: {edges['total']}")
print(f"  Positive edge: {edges['positive_edges']}")
print(f"  Negative edge: {edges['negative_edges']}")
print(f"  Zero edge: {edges['zero_edges']}")

# Check if 'negative_edge' is a skip reason
negative_skips = conn.execute("""
    SELECT COUNT(*) as count FROM trade_decisions
    WHERE skip_reason = 'negative_edge'
""").fetchone()

print()
print(f"Trades skipped for 'negative_edge': {negative_skips['count']}")
