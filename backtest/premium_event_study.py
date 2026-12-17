#!/usr/bin/env python3
"""Premium-only historical event study. This is NOT the full app strategy backtest."""
from __future__ import annotations
import argparse
from pathlib import Path
import json
import numpy as np
import pandas as pd

HORIZONS = (1, 3, 5, 10)

def summarize(values):
    s = pd.Series(values, dtype="float64").dropna()
    if s.empty:
        return {"n": 0, "mean_pct": None, "median_pct": None, "win_rate_pct": None}
    return {
        "n": int(s.size),
        "mean_pct": float(s.mean()),
        "median_pct": float(s.median()),
        "win_rate_pct": float((s > 0).mean() * 100.0),
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="backtest-output/bourseeye_history.csv")
    ap.add_argument("--out", default="backtest-output")
    ap.add_argument("--min-history", type=int, default=60)
    args = ap.parse_args()
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    raw = pd.read_csv(args.input)
    required = {"symbol", "date", "close", "nav"}
    missing = required - set(raw.columns)
    if missing:
        raise SystemExit(f"Missing columns: {sorted(missing)}")
    raw["close"] = pd.to_numeric(raw["close"], errors="coerce")
    raw["nav"] = pd.to_numeric(raw["nav"], errors="coerce")
    raw["date"] = raw["date"].astype(str).str.replace(r"\.0$", "", regex=True)
    paired = raw.dropna(subset=["close", "nav"]).copy()
    paired = paired[(paired["close"] > 0) & (paired["nav"] > 0)]
    paired = paired.sort_values(["symbol", "date"]).drop_duplicates(["symbol", "date"], keep="last")
    paired["premium_pct"] = (paired["close"] / paired["nav"] - 1.0) * 100.0

    events = []
    coverage = []
    for symbol, g in paired.groupby("symbol", sort=True):
        g = g.sort_values("date").reset_index(drop=True)
        n = len(g)
        coverage.append({"symbol": symbol, "paired_rows": n,
                         "first_date": g["date"].iloc[0] if n else None,
                         "last_date": g["date"].iloc[-1] if n else None})
        if n < args.min_history + max(HORIZONS) + 1:
            continue
        # The percentile window includes the signal day, matching the app's <= current / 60 rule.
        for i in range(args.min_history - 1, n):
            window = g.loc[i - args.min_history + 1:i, "premium_pct"]
            pct = float((window <= g.loc[i, "premium_pct"]).sum() / args.min_history * 100.0)
            if pct > 25.0:
                continue
            entry_i = i + 1  # signal after close T; earliest observable entry is next paired close
            if entry_i >= n:
                continue
            row = {
                "symbol": symbol, "signal_date": g.loc[i, "date"],
                "signal_premium_pct": float(g.loc[i, "premium_pct"]),
                "premium_percentile_60": pct,
                "entry_date": g.loc[entry_i, "date"],
                "entry_close": float(g.loc[entry_i, "close"]),
            }
            for h in HORIZONS:
                exit_i = entry_i + h
                row[f"exit_date_{h}d"] = g.loc[exit_i, "date"] if exit_i < n else None
                row[f"return_{h}d_pct"] = (
                    float((g.loc[exit_i, "close"] / g.loc[entry_i, "close"] - 1.0) * 100.0)
                    if exit_i < n else np.nan
                )
            events.append(row)

    ev = pd.DataFrame(events)
    ev.to_csv(out / "premium_only_events.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(coverage).to_csv(out / "paired_coverage.csv", index=False, encoding="utf-8-sig")

    pooled = {}
    per_fund = []
    for h in HORIZONS:
        col = f"return_{h}d_pct"
        pooled[f"{h}_trading_day"] = summarize(ev[col].tolist() if col in ev else [])
    if not ev.empty:
        for symbol, g in ev.groupby("symbol"):
            row = {"symbol": symbol, "events": int(len(g))}
            for h in HORIZONS:
                s = summarize(g[f"return_{h}d_pct"].tolist())
                for k, v in s.items():
                    row[f"{h}d_{k}"] = v
            per_fund.append(row)
    pd.DataFrame(per_fund).to_csv(out / "premium_only_by_fund.csv", index=False, encoding="utf-8-sig")
    metadata = {
        "study": "premium_only_event_study",
        "signal": "60 paired close/NAV observations; rolling premium percentile <= 25",
        "timing": "signal after close T; enter at next available paired close; exit after h subsequent paired observations",
        "horizons_trading_days": list(HORIZONS),
        "events": int(len(ev)),
        "funds_with_paired_data": int(paired["symbol"].nunique()),
        "funds_with_events": int(ev["symbol"].nunique()) if not ev.empty else 0,
        "pooled_returns": pooled,
        "limitations": [
            "Not the full app strategy: historical volume, spread, flow and all cross-sectional score inputs are unavailable.",
            "Close-to-close event returns are before commissions, slippage, bid-ask spread, queue position and price limits.",
            "Overlapping events are retained; event statistics are not a compounded portfolio return.",
            "Only dates with both valid close and NAV count as paired trading observations.",
            "No OHLC stop/target simulation is possible from this dataset."
        ]
    }
    (out / "premium_only_summary.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(metadata, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
