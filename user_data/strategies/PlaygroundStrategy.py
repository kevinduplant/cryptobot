"""
Playground: a long-only spot strategy fully driven by a scenario file.

Run it with an extra config file containing a `scenario` block (see user_data/scenarios/).
Top-level Freqtrade keys in the same file (timeframe, stoploss, minimal_roi, trailing_stop...)
override the strategy defaults. Any scenario key left out falls back to DEFAULT_SCENARIO,
which reproduces IchimokuStrongStrategy.

Entry = every enabled filter is true at the same time, on the candle chosen by `trigger`.
Exit = any enabled exit rule is true (plus stoploss / ROI / trailing from the config).
"""

from copy import deepcopy
from datetime import datetime, timedelta

import talib.abstract as ta
from pandas import DataFrame, Series
from technical import qtpylib

from common_indicators import ichimoku_strength, supertrend
from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, merge_informative_pair
from IchimokuStrategy import add_ichimoku

DEFAULT_SCENARIO = {
    "entry": {
        # Ichimoku: minimum confirmations out of 5 (0 = Ichimoku not used)
        "ichimoku_min_strength": 4,
        "require_above_cloud": True,
        # close above EMA(n) (0 = disabled)
        "ema_trend": 200,
        # "none" | "bullish" (MACD above signal) | "cross" (MACD crosses above signal on this candle)
        "macd": "none",
        # RSI must be inside [rsi_min, rsi_max]
        "rsi_min": 0,
        "rsi_max": 100,
        # RSI crosses above this level on this candle (0 = disabled)
        "rsi_cross_above": 0,
        # ADX at least this value (0 = disabled)
        "adx_min": 0,
        # last closed daily candle above its EMA(n) (0 = disabled). Daily trend regime filter.
        "daily_ema": 0,
        # Supertrend(10, 3) must be in uptrend
        "supertrend": False,
        # volume above its 20-candle average
        "volume_above_avg": False,
        # "fresh_ichimoku" = first candle where the Ichimoku filters become true, other filters
        #                    must hold on that candle (= IchimokuStrongStrategy)
        # "fresh"          = first candle where ALL filters together become true
        # "any"            = every candle where all filters are true
        "trigger": "fresh_ichimoku",
    },
    "exit": {
        # any of: below_cloud, below_kijun, tk_cross_down, macd_cross_down,
        #         rsi_above, supertrend_down, below_ema, below_exit_ema
        "rules": ["below_cloud"],
        "rsi_above": 75,
        # period of the EMA used by below_exit_ema (close below EMA(n) on the strategy timeframe)
        "ema": 20,
    },
    "sizing": {
        # "strength": half stake when Ichimoku strength < 5, full otherwise. "fixed": always full.
        "mode": "strength",
        "full": 100,
        "half": 50,
    },
    # Max one new entry per this many hours (0 = no cooldown)
    "cooldown_hours": 6,
}

EXIT_RULES = {
    "below_cloud", "below_kijun", "tk_cross_down", "macd_cross_down",
    "rsi_above", "supertrend_down", "below_ema", "below_exit_ema",
}


def merge(defaults: dict, overrides: dict) -> dict:
    result = deepcopy(defaults)
    for key, value in (overrides or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = value
    return result


def all_true(conditions: list[Series], index) -> Series:
    combined = Series(True, index=index)
    for condition in conditions:
        combined = combined & condition.fillna(False).astype(bool)
    return combined


def fresh(condition: Series) -> Series:
    return condition & ~condition.shift(1, fill_value=False)


def entry_condition(df: DataFrame, entry: dict) -> Series:
    ichimoku = []
    if entry["ichimoku_min_strength"] > 0:
        ichimoku.append(df["strength"] >= entry["ichimoku_min_strength"])
    if entry["require_above_cloud"]:
        ichimoku.append(df["close"] > df["cloud_top"])

    conditions = []
    if entry["ema_trend"] > 0:
        conditions.append(df["close"] > df["ema_trend"])
    if entry["macd"] == "bullish":
        conditions.append(df["macd"] > df["macdsignal"])
    elif entry["macd"] == "cross":
        conditions.append(qtpylib.crossed_above(df["macd"], df["macdsignal"]))
    elif entry["macd"] != "none":
        raise ValueError(f"entry.macd must be none|bullish|cross, got {entry['macd']}")
    if entry["rsi_min"] > 0:
        conditions.append(df["rsi"] >= entry["rsi_min"])
    if entry["rsi_max"] < 100:
        conditions.append(df["rsi"] <= entry["rsi_max"])
    if entry["rsi_cross_above"] > 0:
        conditions.append(qtpylib.crossed_above(df["rsi"], entry["rsi_cross_above"]))
    if entry["adx_min"] > 0:
        conditions.append(df["adx"] >= entry["adx_min"])
    if entry["daily_ema"] > 0:
        conditions.append(df["daily_trend_up"])
    if entry["supertrend"]:
        conditions.append(df["st_dir"] == 1)
    if entry["volume_above_avg"]:
        conditions.append(df["volume"] > df["volume_avg"])
    if not ichimoku and not conditions:
        raise ValueError("scenario.entry enables no filter at all")

    trigger = entry["trigger"]
    if trigger == "fresh_ichimoku":
        if not ichimoku:
            raise ValueError("trigger fresh_ichimoku needs ichimoku_min_strength > 0 or require_above_cloud")
        return fresh(all_true(ichimoku, df.index)) & all_true(conditions, df.index)
    combined = all_true(ichimoku + conditions, df.index)
    if trigger == "fresh":
        return fresh(combined)
    if trigger == "any":
        return combined
    raise ValueError(f"entry.trigger must be fresh_ichimoku|fresh|any, got {trigger}")


def exit_condition(df: DataFrame, exit_: dict) -> Series:
    unknown = set(exit_["rules"]) - EXIT_RULES
    if unknown:
        raise ValueError(f"unknown exit rules {sorted(unknown)}, allowed: {sorted(EXIT_RULES)}")
    rules = {
        "below_cloud": lambda: df["close"] < df["cloud_bottom"],
        "below_kijun": lambda: df["close"] < df["kijun"],
        "tk_cross_down": lambda: qtpylib.crossed_below(df["tenkan"], df["kijun"]),
        "macd_cross_down": lambda: qtpylib.crossed_below(df["macd"], df["macdsignal"]),
        "rsi_above": lambda: df["rsi"] > exit_["rsi_above"],
        "supertrend_down": lambda: df["st_dir"] == -1,
        "below_ema": lambda: df["close"] < df["ema_trend"],
        "below_exit_ema": lambda: df["close"] < df["ema_exit"],
    }
    result = Series(False, index=df.index)
    for name in exit_["rules"]:
        result = result | rules[name]().fillna(False).astype(bool)
    return result


class PlaygroundStrategy(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "4h"
    can_short = False
    startup_candle_count = 600
    process_only_new_candles = True

    minimal_roi = {"0": 100}
    stoploss = -0.08
    use_exit_signal = True

    @property
    def scenario(self) -> dict:
        if not hasattr(self, "_scenario"):
            self._scenario = merge(DEFAULT_SCENARIO, self.config.get("scenario", {}))
        return self._scenario

    def informative_pairs(self):
        if self.scenario["entry"]["daily_ema"] <= 0:
            return []
        return [(pair, "1d") for pair in self.dp.current_whitelist()]

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        df = add_ichimoku(dataframe)
        df["strength"] = ichimoku_strength(df)
        df["ema_trend"] = ta.EMA(df, timeperiod=max(int(self.scenario["entry"]["ema_trend"]), 2))
        df["rsi"] = ta.RSI(df, timeperiod=14)
        df["adx"] = ta.ADX(df, timeperiod=14)
        macd = ta.MACD(df, fastperiod=12, slowperiod=26, signalperiod=9)
        df["macd"] = macd["macd"]
        df["macdsignal"] = macd["macdsignal"]
        df["st_dir"] = supertrend(df)
        df["volume_avg"] = df["volume"].rolling(20).mean()
        df["ema_exit"] = ta.EMA(df, timeperiod=max(int(self.scenario["exit"]["ema"]), 2))
        daily_ema = int(self.scenario["entry"]["daily_ema"])
        if daily_ema > 0:
            daily = self.dp.get_pair_dataframe(pair=metadata["pair"], timeframe="1d")
            daily = daily[["date", "close"]].copy()
            daily["ema"] = ta.EMA(daily["close"], timeperiod=daily_ema)
            # merge_informative_pair only exposes a daily candle once it is closed (no lookahead)
            df = merge_informative_pair(df, daily, self.timeframe, "1d", ffill=True)
            df["daily_trend_up"] = df["close_1d"] > df["ema_1d"]
        return df

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        entry = entry_condition(dataframe, self.scenario["entry"]) & (dataframe["volume"] > 0)
        uses_strength = (
            self.scenario["sizing"]["mode"] == "strength"
            and self.scenario["entry"]["ichimoku_min_strength"] > 0
        )
        full = entry & (dataframe["strength"] == 5) if uses_strength else entry
        half = entry & ~full
        dataframe.loc[full, ["enter_long", "enter_tag"]] = (1, "full")
        dataframe.loc[half, ["enter_long", "enter_tag"]] = (1, "half")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        exit_ = exit_condition(dataframe, self.scenario["exit"]) & (dataframe["volume"] > 0)
        dataframe.loc[exit_, ["exit_long", "exit_tag"]] = (1, "scenario_exit")
        return dataframe

    def custom_stake_amount(
        self, pair: str, current_time: datetime, current_rate: float, proposed_stake: float,
        min_stake: float | None, max_stake: float, leverage: float, entry_tag: str | None,
        side: str, **kwargs,
    ) -> float:
        sizing = self.scenario["sizing"]
        desired = sizing["half"] if entry_tag == "half" else sizing["full"]
        return min(float(desired), max_stake)

    def confirm_trade_entry(
        self, pair: str, order_type: str, amount: float, rate: float, time_in_force: str,
        current_time: datetime, entry_tag: str | None, side: str, **kwargs,
    ) -> bool:
        hours = self.scenario["cooldown_hours"]
        if hours <= 0:
            return True
        since = current_time - timedelta(hours=hours)
        return len(Trade.get_trades_proxy(open_date=since)) == 0
