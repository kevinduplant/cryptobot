"""Random search over indicator families / params. Output: one JSON line per config with yearly results."""
import itertools
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

from sim import PERIODS, Feat, simulate

_F = {}


def feat(pair, tf):
    k = (pair, tf)
    if k not in _F:
        _F[k] = Feat(pair, tf)
    return _F[k]


def prev(a):
    return np.concatenate([[False], a[:-1]])


def fresh(a):
    return a & ~prev(a)


def build(cfg):
    F = feat(cfg.get("pair", "BTC_USDT"), cfg["tf"])
    c = F.cl
    n = len(c)
    fam = cfg["family"]
    size = np.ones(n)
    with np.errstate(invalid="ignore"):
        # ---------- trigger
        if fam == "ichi":
            I = F.ichi(tuple(cfg["ichi"]))
            strong = (I["strength"] >= cfg["min_strength"]) & (c > I["top"])
            trig = fresh(strong)
            if cfg.get("sizing") == "strength":
                size = np.where(I["strength"] == 5, 1.0, 0.5)
        elif fam == "donchian":
            trig = fresh(c > F.donchian_hi(cfg["dc_n"]))
        elif fam == "supertrend":
            st = F.supertrend(cfg["st_n"], cfg["st_m"])
            trig = (st == 1) & (prev(st == -1))
        elif fam == "ema_cross":
            f, s = cfg["ema_fs"]
            up = F.ema(f) > F.ema(s)
            trig = fresh(up)
        elif fam == "macd":
            m, sg, _ = F.macd()
            trig = fresh(m > sg)
            if cfg.get("macd_above_zero"):
                trig &= m > 0
        elif fam == "rsi_dip":
            r = F.rsi(14)
            lvl = cfg["rsi_lvl"]
            trig = (r > lvl) & (np.concatenate([[np.nan], r[:-1]]) <= lvl)
        else:
            raise ValueError(fam)
        # ---------- filters
        filt = np.ones(n, bool)
        if cfg.get("ema", 0):
            e = F.ema(cfg["ema"])
            filt &= c > e
            if cfg.get("ema_slope", 0):
                k = cfg["ema_slope"]
                filt &= e > np.concatenate([np.full(k, np.nan), e[:-k]])
        if cfg.get("adx", 0):
            filt &= F.adx(14) >= cfg["adx"]
        if cfg.get("di"):
            p, m_ = F.pdi_mdi(14)
            filt &= p > m_
        if cfg.get("htf"):
            tf_, kind, nn = cfg["htf"]
            filt &= F.htf(tf_, kind, nn)
        if cfg.get("rsi_max", 100) < 100:
            filt &= F.rsi(14) <= cfg["rsi_max"]
        if cfg.get("vol"):
            filt &= F.df["volume"].to_numpy() > F.vol_avg(20)
        enter = trig & filt
        # ---------- exits
        ex = np.zeros(n, bool)
        chand = None
        for rule in cfg["exit"]:
            if rule == "cloud":
                I = F.ichi(tuple(cfg.get("ichi", (9, 26, 52))))
                ex |= c < I["bot"]
            elif rule == "kijun":
                I = F.ichi(tuple(cfg.get("ichi", (9, 26, 52))))
                ex |= c < I["kijun"]
            elif rule == "tk":
                I = F.ichi(tuple(cfg.get("ichi", (9, 26, 52))))
                ex |= fresh(I["tenkan"] < I["kijun"])
            elif rule == "st":
                ex |= F.supertrend(cfg.get("st_n", 10), cfg.get("st_m", 3.0)) == -1
            elif rule == "dc_lo":
                ex |= c < F.donchian_lo(cfg["dc_lo"])
            elif rule == "ema_x":
                f, s = cfg["ema_fs"]
                ex |= F.ema(f) < F.ema(s)
            elif rule == "ema":
                ex |= c < F.ema(cfg["exit_ema"])
            elif rule == "macd_x":
                m, sg, _ = F.macd()
                ex |= fresh(m < sg)
            elif rule == "rsi_hi":
                ex |= F.rsi(14) > cfg["rsi_exit"]
            elif rule == "htf_off":
                tf_, kind, nn = cfg["htf"]
                ex |= ~F.htf(tf_, kind, nn)
            elif rule.startswith("chand"):
                chand = float(rule[5:])
            else:
                raise ValueError(rule)
    return F, enter, size, ex, chand


def evaluate(cfg):
    F, enter, size, ex, chand = build(cfg)
    kw = dict(sl=cfg["sl"], roi=cfg.get("roi"), trail=cfg.get("trail"), chand=chand,
              cooldown_h=cfg.get("cooldown", 6))
    out = {"cfg": cfg}
    for name, (a, b) in PERIODS.items():
        r = simulate(F, enter, size, ex, start=a, end=b, **kw)
        out[name] = [r["n"], round(float(r["ret"]), 2), round(float(min(r["pf"], 99)), 2), round(float(r["dd"]), 2)]
    return out


ICHI = [(9, 26, 52), (10, 30, 60), (20, 60, 120)]
HTF = [None, ("1d", "sma", 50), ("1d", "sma", 100), ("1d", "sma", 200), ("1d", "ema", 21)]


def sample(rng):
    fam = rng.choice(["ichi", "ichi", "ichi", "donchian", "supertrend", "ema_cross", "macd", "rsi_dip"])
    tf = rng.choice(["4h", "4h", "8h", "12h", "1d"])
    cfg = {"family": fam, "tf": tf, "sl": rng.choice([0.05, 0.08, 0.12, 0.2])}
    cfg["ema"] = rng.choice([0, 50, 100, 200, 300])
    if cfg["ema"] and rng.random() < 0.4:
        cfg["ema_slope"] = rng.choice([6, 12, 24])
    cfg["adx"] = rng.choice([0, 0, 15, 20, 25, 30])
    if rng.random() < 0.25:
        cfg["di"] = True
    cfg["htf"] = rng.choice(HTF) if tf != "1d" else rng.choice([None, None])
    if rng.random() < 0.15:
        cfg["rsi_max"] = rng.choice([65, 70, 75])
    exits_pool = ["chand2.5", "chand3", "chand4", "st", "ema"]
    if fam == "ichi":
        cfg["ichi"] = rng.choice(ICHI)
        cfg["min_strength"] = rng.choice([3, 4, 5])
        cfg["sizing"] = rng.choice(["strength", "fixed"])
        exits_pool += ["cloud", "cloud", "kijun", "tk"]
    elif fam == "donchian":
        cfg["dc_n"] = rng.choice([20, 30, 55])
        cfg["dc_lo"] = rng.choice([10, 20])
        exits_pool += ["dc_lo", "dc_lo"]
    elif fam == "supertrend":
        cfg["st_n"], cfg["st_m"] = rng.choice([(10, 3.0), (10, 2.0), (14, 4.0)])
        exits_pool += ["st", "st"]
    elif fam == "ema_cross":
        cfg["ema_fs"] = rng.choice([(9, 21), (20, 50), (50, 200)])
        exits_pool += ["ema_x", "ema_x"]
    elif fam == "macd":
        cfg["macd_above_zero"] = rng.random() < 0.5
        exits_pool += ["macd_x", "st"]
    elif fam == "rsi_dip":
        cfg["rsi_lvl"] = rng.choice([30, 35, 40])
        cfg["rsi_exit"] = rng.choice([65, 70, 75])
        exits_pool += ["rsi_hi", "rsi_hi"]
        if rng.random() < 0.5:
            cfg["roi"] = rng.choice([0.04, 0.06, 0.1])
    ex = [rng.choice(exits_pool)]
    if rng.random() < 0.3:
        ex.append(rng.choice(exits_pool))
    cfg["exit"] = sorted(set(ex))
    if "ema" in cfg["exit"]:
        cfg["exit_ema"] = rng.choice([20, 50, 100])
    if cfg.get("htf") and rng.random() < 0.3:
        cfg["exit"].append("htf_off")
    if rng.random() < 0.15:
        cfg["trail"] = rng.choice([(0.05, 0.08), (0.08, 0.12), (0.1, 0.2)])
    return cfg


def safe_eval(cfg):
    try:
        return evaluate(cfg)
    except Exception as e:  # noqa
        return {"cfg": cfg, "error": repr(e)}


if __name__ == "__main__":
    from multiprocessing import Pool
    N = int(sys.argv[1])
    seed = int(sys.argv[2])
    outpath = sys.argv[3]
    rng = random.Random(seed)
    seen, cfgs = set(), []
    while len(cfgs) < N:
        c = sample(rng)
        k = json.dumps(c, sort_keys=True)
        if k not in seen:
            seen.add(k)
            cfgs.append(c)
    with Pool(12) as p, open(outpath, "w") as f:
        for i, r in enumerate(p.imap_unordered(safe_eval, cfgs, chunksize=20)):
            f.write(json.dumps(r) + "\n")
            if i % 2000 == 0:
                print(i, flush=True)
