"""Quick data quality check script."""
import sys
sys.stdout.reconfigure(encoding='utf-8')
import sqlite3
import json

conn = sqlite3.connect('data/nepal_budget.db')
conn.row_factory = sqlite3.Row

# Budget codes from redbook
print("=== Budget codes from project_name (first 5 chars) ===")
rows = conn.execute(
    "SELECT DISTINCT substr(project_name, 1, 5) AS code, COUNT(*) AS cnt "
    "FROM allocations WHERE extraction_method = 'redbook_economic_line_v1' "
    "GROUP BY code ORDER BY cnt DESC"
).fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]} allocations")

# Fiscal year distribution in allocations
print("\n=== Fiscal year in allocations ===")
rows = conn.execute(
    "SELECT fiscal_year, COUNT(*) AS cnt FROM allocations GROUP BY fiscal_year ORDER BY cnt DESC"
).fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]}")

# Confidence distribution
print("\n=== Confidence distribution ===")
rows = conn.execute(
    "SELECT confidence, COUNT(*) AS cnt FROM allocations GROUP BY confidence ORDER BY cnt DESC"
).fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]}")

# Ministry status
print("\n=== Ministry values ===")
rows = conn.execute(
    "SELECT ministry, COUNT(*) AS cnt FROM allocations GROUP BY ministry ORDER BY cnt DESC"
).fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]}")

# Sector values
print("\n=== Sector values ===")
rows = conn.execute(
    "SELECT sector, COUNT(*) AS cnt FROM allocations GROUP BY sector ORDER BY cnt DESC"
).fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]}")

# extraction methods
print("\n=== Extraction methods ===")
rows = conn.execute(
    "SELECT extraction_method, COUNT(*) AS cnt FROM allocations GROUP BY extraction_method"
).fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]}")

conn.close()
