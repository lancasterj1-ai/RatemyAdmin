"""Dry run of the Rhode Island adapter: prints a sample of what it finds."""
import sys, collections
sys.path.insert(0, "states")
import adapters
ids = adapters.Ids()
rows = list(adapters.ri(ids))
c = collections.Counter((r[3], bool(r[0])) for r in rows)
print("rows", len(rows), dict(c))
for r in rows[:25] + [r for r in rows if r[3] == "superintendent"][:10]:
    print("ROW", r[:4])
