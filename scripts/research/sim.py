"""Fast event-driven long-only backtester mimicking Freqtrade backtest semantics.

Signal on close of candle i -> fill at open of i+1. Exit signal on close of k -> exit at open k+1.
Stoploss checked on low (exit at stop, or open if the whole candle is below stop).
Order inside a candle: exit signal (at open) -> stoploss -> ROI -> trailing.
"""
import numpy as np
import pandas as pd
import talib.abstract as ta

DATA = "/freqtrade/user_data/data/binance"
FEE = 0.001

PERIODS = {
    "2018": ("2018-01-01", "2019-01-01"),
    "2019": ("2019-01-01", "2020-01-01"),
    "2020": ("2020-01-01", "2021-01-01"),
    "2021": ("2021-01-01", "2022-01-01"),
    "2022": ("2022-01-01", "2023-01-01"),
    "2023": ("2023-01-01", "2024-01-01"),
    "2024": ("2024-01-01", "2025-01-01"),
    "2025": ("2025-01-01", "2026-01-01"),
    "2026": ("2026-01-01", "2027-01-01"),
}

_cache = {}


def load(pair="BTC_USDT", tf="4h"):
    key = ("raw", pair, tf)
    if key not in _cache:
        df = pd.read_feather(f"{DATA}/{pair}-{tf}.feather")
        df["date"] = pd.to_datetime(df["date"], utc=True)
        _cache[key] = df.reset_index(drop=True)
    return _cache[key]


def tf_hours(tf):
    return {"1h": 1, "2h": 2, "4h": 4, "6h": 6, "8h": 8, "12h": 12, "1d": 24}[tf]


def resample(pair, tf):
    """Build tf candles from 1h data (only for tfs not downloaded)."""
    key = ("raw", pair, tf)
    if key in _cache:
        return _cache[key]
    h = load(pair, "1h").set_index("date")
    r = h.resample(f"{tf_hours(tf)}h", origin="epoch").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    ).dropna().reset_index()
    _cache[key] = r
    return r


def frame(pair, tf):
    try:
        return load(pair, tf)
    except FileNotFoundError:
        return resample(pair, tf)


# ---------------------------------------------------------------- indicators (cached)

class Feat:
    def __init__(self, pair="BTC_USDT", tf="4h"):
        self.pair, self.tf = pair, tf
        self.df = frame(pair, tf)
        self.c = {}
        d = self.df
        self.o = d["open"].to_numpy(float)
        self.h = d["high"].to_numpy(float)
        self.l = d["low"].to_numpy(float)
        self.cl = d["close"].to_numpy(float)
        self.dates = d["date"].dt.tz_localize(None).to_numpy(dtype="datetime64[ns]")

    def get(self, name, fn):
        if name not in self.c:
            self.c[name] = fn()
        return self.c[name]

    def mid(self, n):
        d = self.df
        return self.get(("mid", n), lambda: ((d["high"].rolling(n).max() + d["low"].rolling(n).min()) / 2).to_numpy())

    def ichi(self, p=(9, 26, 52), disp=None):
        t, k, b = p
        disp = disp or k

        def f():
            ten, kij = self.mid(t), self.mid(k)
            fa = (ten + kij) / 2
            fb = self.mid(b)
            sa = pd.Series(fa).shift(disp).to_numpy()
            sb = pd.Series(fb).shift(disp).to_numpy()
            top = np.where(np.isnan(sa) | np.isnan(sb), np.nan, np.maximum(sa, sb))
            bot = np.where(np.isnan(sa) | np.isnan(sb), np.nan, np.minimum(sa, sb))
            c = self.cl
            chik = pd.Series(c).shift(disp).to_numpy()
            with np.errstate(invalid="ignore"):
                strength = ((c > top).astype(int) + (ten > kij).astype(int) + (c > kij).astype(int)
                            + (fa > fb).astype(int) + (c > chik).astype(int))
            return dict(tenkan=ten, kijun=kij, fa=fa, fb=fb, top=top, bot=bot, strength=strength)
        return self.get(("ichi", p, disp), f)

    def ema(self, n):
        return self.get(("ema", n), lambda: ta.EMA(self.df, timeperiod=n).to_numpy())

    def sma(self, n):
        return self.get(("sma", n), lambda: ta.SMA(self.df, timeperiod=n).to_numpy())

    def adx(self, n=14):
        return self.get(("adx", n), lambda: ta.ADX(self.df, timeperiod=n).to_numpy())

    def pdi_mdi(self, n=14):
        return self.get(("dmi", n), lambda: (ta.PLUS_DI(self.df, timeperiod=n).to_numpy(),
                                             ta.MINUS_DI(self.df, timeperiod=n).to_numpy()))

    def rsi(self, n=14):
        return self.get(("rsi", n), lambda: ta.RSI(self.df, timeperiod=n).to_numpy())

    def atr(self, n=14):
        return self.get(("atr", n), lambda: ta.ATR(self.df, timeperiod=n).to_numpy())

    def macd(self, f=12, s=26, g=9):
        def fn():
            m = ta.MACD(self.df, fastperiod=f, slowperiod=s, signalperiod=g)
            return m["macd"].to_numpy(), m["macdsignal"].to_numpy(), m["macdhist"].to_numpy()
        return self.get(("macd", f, s, g), fn)

    def supertrend(self, n=10, m=3.0):
        def fn():
            import sys
            sys.path.insert(0, "/freqtrade/user_data/strategies")
            from common_indicators import supertrend
            return supertrend(self.df, n, m).to_numpy()
        return self.get(("st", n, m), fn)

    def donchian_hi(self, n):
        return self.get(("dch", n), lambda: self.df["high"].rolling(n).max().shift(1).to_numpy())

    def donchian_lo(self, n):
        return self.get(("dcl", n), lambda: self.df["low"].rolling(n).min().shift(1).to_numpy())

    def vol_avg(self, n=20):
        return self.get(("vavg", n), lambda: self.df["volume"].rolling(n).mean().to_numpy())

    def htf(self, tf, kind, n):
        """Higher-timeframe regime: close(tf) > MA(tf, n), using only closed htf candles."""
        def fn():
            hd = frame(self.pair, tf).copy()
            ma = (ta.EMA if kind == "ema" else ta.SMA)(hd, timeperiod=n)
            hd["ok"] = (hd["close"] > ma).astype(float)
            hd.loc[ma.isna(), "ok"] = np.nan
            hd["avail"] = hd["date"] + pd.Timedelta(hours=tf_hours(tf))
            me = pd.DataFrame({"t": self.df["date"] + pd.Timedelta(hours=tf_hours(self.tf))})
            m = pd.merge_asof(me, hd[["avail", "ok"]].sort_values("avail"), left_on="t", right_on="avail",
                              direction="backward")
            return (m["ok"] == 1).to_numpy()
        return self.get(("htf", tf, kind, n), fn)


# ---------------------------------------------------------------- simulator

def simulate(F, enter, size, exit_sig, sl=0.08, roi=None, trail=None, chand=None, cooldown_h=6,
             start=None, end=None, wallet0=100.0, max_stake=100.0, return_trades=False):
    """enter/exit_sig: bool arrays (signal on candle close). size: fraction of max_stake per entry."""
    o, h, l, c = F.o, F.h, F.l, F.cl
    n = len(c)
    dates = F.dates
    s_idx = 0 if start is None else int(np.searchsorted(dates, np.datetime64(start, "ns")))
    e_idx = n if end is None else int(np.searchsorted(dates, np.datetime64(end, "ns")))
    # exit signal at close of k, also blocks entry on same candle
    ex = exit_sig.copy()
    # next exit-signal index >= j
    idx = np.where(ex, np.arange(n), n)
    next_ex = np.minimum.accumulate(idx[::-1])[::-1]
    cand = np.flatnonzero(enter & ~ex)
    cand = cand[(cand + 1 >= s_idx) & (cand + 1 < e_idx)]
    tfh = tf_hours(F.tf)
    wallet = wallet0
    free_from = s_idx
    last_entry = -10 ** 9
    trades = []
    peak, maxdd = wallet0, 0.0
    atr = F.atr(14) if chand else None
    for i in cand:
        e = i + 1
        if e < free_from:
            continue
        if (e - last_entry) * tfh < cooldown_h:
            continue
        ep = o[e]
        stake = min(max_stake * size[i], wallet * 0.99)
        if stake < 10:
            continue
        stop = ep * (1 - sl)
        # candidate exits
        k = next_ex[e]  # signal at close of k >= e -> exit at open k+1
        xsig = k + 1 if k < n else n
        last = min(xsig, e_idx)  # scan candles e .. last-1 for intrabar exits
        exit_j, exit_p, reason = None, None, None
        seg_l = l[e:last]
        seg_h = h[e:last]
        if trail is None:
            lvl = np.full(len(seg_l), stop)
        else:
            t_pct, t_off = trail
            prevmax = np.maximum.accumulate(np.concatenate([[ep], seg_h[:-1]])) if len(seg_h) else np.array([])
            tl = prevmax * (1 - t_pct)
            active = prevmax >= ep * (1 + t_off)
            lvl = np.where(active, np.maximum(stop, tl), stop)
        hit = np.flatnonzero(seg_l <= lvl)
        j_stop = e + hit[0] if len(hit) else None
        j_roi = None
        if roi is not None:
            rh = np.flatnonzero(seg_h >= ep * (1 + roi))
            j_roi = e + rh[0] if len(rh) else None
        j_ch = None
        if chand is not None:
            # chandelier: close < highest high since entry - k*ATR -> exit next open
            hh = np.maximum.accumulate(h[e:last])
            chl = hh - chand * atr[e:last]
            ch = np.flatnonzero(c[e:last] < chl)
            j_ch = e + ch[0] + 1 if len(ch) else None
        events = []
        if xsig < e_idx and xsig < n:
            events.append((xsig, 0, "signal"))
        if j_ch is not None and j_ch < e_idx:
            events.append((j_ch, 0, "chand"))
        if j_stop is not None:
            events.append((j_stop, 1, "stop"))
        if j_roi is not None:
            events.append((j_roi, 2, "roi"))
        if events:
            j, _, reason = min(events)
            if reason == "stop":
                lv = lvl[j - e]
                exit_p = o[j] if h[j] < lv else min(lv, o[j])
            elif reason == "roi":
                exit_p = max(o[j], ep * (1 + roi))
            else:
                exit_p = o[j]
        else:
            j, exit_p, reason = e_idx - 1, c[e_idx - 1], "force"
        amount = stake / ep
        pnl = amount * (exit_p * (1 - FEE) - ep * (1 + FEE))
        wallet += pnl
        peak = max(peak, wallet)
        maxdd = max(maxdd, (peak - wallet) / peak)
        trades.append((e, j, ep, exit_p, stake, pnl, reason))
        last_entry = e
        free_from = j if reason != "force" else e_idx
    res = summarize(trades, wallet0, maxdd)
    if return_trades:
        res["trades"] = trades
    return res


def summarize(trades, wallet0, maxdd):
    pnls = np.array([t[5] for t in trades]) if trades else np.array([])
    gp = pnls[pnls > 0].sum() if len(pnls) else 0
    gl = -pnls[pnls < 0].sum() if len(pnls) else 0
    return dict(n=len(trades), ret=pnls.sum() / wallet0 * 100 if len(pnls) else 0.0,
                pf=(gp / gl) if gl > 0 else (np.inf if gp > 0 else 0), dd=maxdd * 100,
                win=(pnls > 0).mean() * 100 if len(pnls) else 0)


def by_period(F, sig, periods=PERIODS, **kw):
    out = {}
    for name, (a, b) in periods.items():
        out[name] = simulate(F, *sig, start=a, end=b, **kw)
    return out
