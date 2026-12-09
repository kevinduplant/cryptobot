"""Grid around IchimokuTrendStrategy (BTC and ETH). Usage: see README, section IchimokuTrendStrategy."""
import itertools, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from search import safe_eval
from multiprocessing import Pool

def cfgs():
    for pair, ms, ema, adx, htf, xe, ex, sl, sz in itertools.product(
        ["BTC_USDT", "ETH_USDT"], [4, 5], [0, 200], [0, 10, 15, 20],
        [("1d", "ema", 14), ("1d", "ema", 21), ("1d", "ema", 30), ("1d", "ema", 40), ("1d", "sma", 20), ("1d", "sma", 50)],
        [10, 15, 20, 30, 50], [["ema"], ["ema", "htf_off"], ["ema", "cloud"]], [0.05, 0.08], ["fixed", "strength"]):
        yield {"pair": pair, "family": "ichi", "tf": "4h", "ichi": (9, 26, 52), "min_strength": ms, "ema": ema,
               "adx": adx, "htf": htf, "exit": ex, "exit_ema": xe, "sl": sl, "sizing": sz}

if __name__ == "__main__":
    with Pool(12) as p, open(sys.argv[1], "w") as f:
        for r in p.imap_unordered(safe_eval, list(cfgs()), chunksize=50):
            f.write(json.dumps(r) + "\n")
