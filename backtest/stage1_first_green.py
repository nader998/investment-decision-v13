#!/usr/bin/env python3
"""Stage-1 close/NAV-only replay of the user's first-green-after-correction setup.

This is deliberately not the full app ranking/backtest: historical volume, spread,
OHLC intraday execution and verified liquidity are absent from the source dataset.
"""
from __future__ import annotations
import argparse, json
from pathlib import Path
import numpy as np
import pandas as pd

HORIZONS = (1, 3, 5, 7)

def stats(values):
    x = pd.Series(values, dtype="float64").dropna()
    if x.empty:
        return {"n": 0}
    return {
        "n": int(len(x)),
        "mean_pct": round(float(x.mean()), 6),
        "median_pct": round(float(x.median()), 6),
        "win_rate_pct": round(float((x > 0).mean() * 100), 4),
        "p10_pct": round(float(x.quantile(.10)), 6),
        "p90_pct": round(float(x.quantile(.90)), 6),
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", default="backtest-output")
    args = ap.parse_args()
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    raw = pd.read_csv(args.input)
    required = {"symbol", "date", "close", "nav"}
    missing = required - set(raw.columns)
    if missing:
        raise SystemExit(f"Missing columns: {sorted(missing)}")
    df = raw.dropna(subset=["close", "nav"]).copy()
    df = df[(df.close > 0) & (df.nav > 0)]
    df["date"] = df["date"].astype(str).str.replace(r"\\.0$", "", regex=True)
    events = []
    eligible_rows = 0
    for symbol, g in df.groupby("symbol"):
        g = g.sort_values("date").drop_duplicates("date").reset_index(drop=True)
        if len(g) < 60:
            continue
        eligible_rows += len(g)
        g["premium_pct_value"] = (g.close / g.nav - 1.0) * 100.0
        # Rolling 60 paired observations, inclusive of signal day, matching the
        # app's 60-observation premium percentile convention.
        g["bubble_percentile"] = g["premium_pct_value"].rolling(60, min_periods=60).apply(
            lambda a: float(np.mean(a <= a[-1]) * 100.0), raw=True
        )
        g["nav_return_15d"] = g.nav / g.nav.shift(15) - 1.0
        # Today's prior-three-session high: T-3..T-1.
        g["today_prior3_high"] = g.close.shift(1).rolling(3, min_periods=3).max()
        # Yesterday's correction compared with the three sessions before yesterday: T-4..T-2.
        g["correction_prior3_high"] = g.close.shift(2).rolling(3, min_periods=3).max()
        g["yesterday_close"] = g.close.shift(1)
        g["day_before_yesterday_close"] = g.close.shift(2)
        signal = (
            (g.close > g.yesterday_close) &
            (g.yesterday_close < g.day_before_yesterday_close) &
            (g.yesterday_close <= g.correction_prior3_high * 0.985) &
            (g.close <= g.today_prior3_high * 0.985) &
            (g.bubble_percentile <= 25.0) &
            (g.nav_return_15d >= 0.0)
        )
        for i in np.flatnonzero(signal.fillna(False).to_numpy()):
            entry_i = i + 1
            if entry_i >= len(g):
                continue
            entry = float(g.loc[entry_i, "close"])
            event = {
                "symbol": symbol,
                "signal_date": g.loc[i, "date"],
                "entry_date": g.loc[entry_i, "date"],
                "signal_close": float(g.loc[i, "close"]),
                "entry_close_proxy": entry,
                "bubble_percentile": round(float(g.loc[i, "bubble_percentile"]), 4),
                "nav_return_15d_pct": round(float(g.loc[i, "nav_return_15d"] * 100), 4),
            }
            for h in HORIZONS:
                exit_i = entry_i + h
                event[f"return_{h}d_pct"] = (
                    round((float(g.loc[exit_i, "close"]) / entry - 1.0) * 100, 6)
                    if exit_i < len(g) else np.nan
                )
            events.append(event)

    ev = pd.DataFrame(events)
    if ev.empty:
        ev = pd.DataFrame(columns=["symbol", "signal_date", "entry_date", "entry_close_proxy"])
    ev.to_csv(out / "stage1_first_green_events.csv", index=False, encoding="utf-8-sig")
    by_fund = ev.groupby("symbol").size().rename("signals").reset_index() if len(ev) else pd.DataFrame(columns=["symbol", "signals"])
    by_fund.to_csv(out / "stage1_first_green_by_fund.csv", index=False, encoding="utf-8-sig")

    pooled = {f"{h}_sessions_after_entry": stats(ev.get(f"return_{h}d_pct", [])) for h in HORIZONS}
    non_overlapping = {}
    # Portfolio-like de-duplication within each fund: next signal is accepted only
    # after the previous selected event's full holding horizon has elapsed.
    for h in HORIZONS:
        selected = []
        for symbol, g in ev.groupby("symbol"):
            g = g.sort_values("signal_date")
            next_allowed_entry = -1
            source = df[df.symbol == symbol].sort_values("date").drop_duplicates("date").reset_index(drop=True)
            index_by_date = {d: i for i, d in enumerate(source.date.astype(str))}
            for _, row in g.iterrows():
                si = index_by_date.get(str(row.signal_date))
                if si is None:
                    continue
                ei = si + 1
                if ei > next_allowed_entry:
                    selected.append(row.get(f"return_{h}d_pct", np.nan))
                    next_allowed_entry = ei + h
        non_overlapping[f"{h}_sessions_after_entry"] = stats(selected)

    summary = {
        "study": "stage1_first_green_after_correction_close_nav_only",
        "source_rows_with_paired_close_nav": int(len(df)),
        "funds_with_paired_data": int(df.symbol.nunique()),
        "eligible_paired_rows_in_funds_with_60plus": int(eligible_rows),
        "date_min": str(df.date.min()) if len(df) else None,
        "date_max": str(df.date.max()) if len(df) else None,
        "signal_count": int(len(ev)),
        "funds_with_signals": int(ev.symbol.nunique()) if len(ev) else 0,
        "signals_by_fund": {str(k): int(v) for k, v in by_fund.set_index("symbol").signals.items()} if len(by_fund) else {},
        "pooled_overlapping_event_returns": pooled,
        "within_fund_non_overlapping_event_returns": non_overlapping,
        "entry_definition": "next paired trading session closing price used as a proxy; not intraday/open execution",
        "holding_definition": "exit at close after 1, 3, 5 or 7 additional paired observations after entry",
        "signal_rules": [
            "today close > yesterday close",
            "yesterday close < day-before-yesterday close",
            "yesterday close <= highest close of the three sessions before yesterday * 0.985",
            "today close <= highest close of previous three sessions * 0.985",
            "60-paired-observation rolling premium percentile <= 25",
            "15-session NAV return >= 0",
        ],
        "limitations": [
            "Close/NAV-only partial replay; does not reproduce the app's cross-sectional ranking or historical liquidity gates.",
            "No historical OHLC, volume, trade value, spread, order book, flow, stop/target intraday execution, fees or slippage.",
            "Next-session close is only a close-price proxy, not a guaranteed executable entry.",
            "Pooled event statistics include overlapping signals and are not compounded portfolio returns.",
            "The 1/3/5/7 values are sessions after entry; entry itself is next paired session after signal.",
        ],
    }
    (out / "stage1_first_green_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
