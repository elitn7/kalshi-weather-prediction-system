import sqlite3
conn = sqlite3.connect('weather.db')
c = conn.cursor()
c.execute('SELECT COUNT(*) FROM trade_decisions WHERE target_date = ?', ('2026-06-14',))
remaining = c.fetchone()[0]
print(f'Remaining June 14 trades: {remaining}')
conn.close()
