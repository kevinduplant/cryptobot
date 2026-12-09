"""Rank a results file: configs positive in 2025 and 2026, then most robust over 2018-2024.
Usage: python3 scripts/research/analyze.py <results.jsonl> [worst|old] [top_n]"""
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1])]
rows = [r for r in rows if "error" not in r]
OLD = ["2018","2019","2020","2021","2022","2023","2024"]
def stats(r):
    old = [r[y][1] for y in OLD]
    return dict(r25=r["2025"][1], r26=r["2026"][1], n25=r["2025"][0], n26=r["2026"][0],
                old=sum(old), neg=sum(1 for x in old if x < 0), worst=min(old + [r["2025"][1], r["2026"][1]]),
                dd=max(r[y][3] for y in OLD+["2025","2026"]))
for r in rows: r["s"] = stats(r)
print("total", len(rows))
ok = [r for r in rows if r["s"]["r25"] > 0 and r["s"]["r26"] > 0]
print("positive 2025 & 2026:", len(ok))
ok2 = [r for r in ok if r["s"]["n25"] >= 6 and r["s"]["n26"] >= 6 and r["s"]["old"] > 0]
print("+ >=6 trades/yr + 2018-24 positive:", len(ok2))
from collections import Counter
print(Counter((r["cfg"]["family"], r["cfg"]["tf"]) for r in ok2).most_common(20))
key = sys.argv[2] if len(sys.argv) > 2 else "worst"
ok2.sort(key=lambda r: (-r["s"]["neg"], r["s"][key]), reverse=True)
for r in ok2[:int(sys.argv[3]) if len(sys.argv) > 3 else 25]:
    s = r["s"]; c = dict(r["cfg"])
    yrs = " ".join(f"{r[y][1]:+6.1f}" for y in OLD + ["2025", "2026"])
    print(f"neg={s['neg']} worst={s['worst']:+5.1f} old={s['old']:+6.1f} dd={s['dd']:4.1f} n={s['n25']}/{s['n26']} | {yrs} | {json.dumps(c, separators=(',',':'))}")
