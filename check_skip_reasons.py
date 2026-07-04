import sqlite3
conn = sqlite3.connect('weather.db')
c = conn.cursor()

# Get skip reasons for June 14 trades from recent cycles
c.execute('''
SELECT skip_reason, COUNT(*) as count
FROM trade_decisions
WHERE target_date = '2026-06-14' AND action = 'skip'
GROUP BY skip_reason
ORDER BY count DESC
LIMIT 20
''')

rows = c.fetchall()
print("Top skip reasons for June 14:")
for reason, count in rows:
    print(f"  {reason}: {count}")

conn.close()
