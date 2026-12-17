# Gold-fund strategy backtest (independent tool)

This is a standalone research tool. It does not modify the Android application.

## What it does
- Loads the 29 symbol-to-Bourseeye IDs already verified in the app source.
- Discovers current TSETMC instrument codes from the commodity-fund list.
- Downloads historical daily prices/volume/value from TSETMC and historical NAV/close tables from Bourseeye.
- Reconstructs the app's cross-sectional ranking independently for each trading date.
- Measures forward close-to-close returns over 1, 3, 5 and 10 sessions after each signal.
- Writes detailed CSV files and an Excel workbook.

## Important limitations
1. The Android app does not archive past signals. This tool reconstructs historical signals from historical inputs; results are not a log of signals actually shown to the user.
2. The app's current source requires at least 60 paired close/NAV observations for the premium percentile. A date is eligible only when that condition and the other required inputs are available.
3. Historical spread is reconstructed from the last order-book snapshot returned for each day. If an endpoint is unavailable, the date is excluded rather than assigning a fabricated spread.
4. The app's signal uses relative ranks across the eligible universe. The tool therefore ranks the complete eligible universe each day, not only the funds that emit a signal.
5. The app's source has no transaction-cost model. The primary report is signal-forward-return analysis, not a fully executable net-profit simulation. Fees, slippage, queue position, and price limits are not included.
6. Signals are evaluated after day T close; forward returns start at the next trading session. This avoids look-ahead bias.
7. Intraday stop/target order is not inferred from daily OHLC. If both a stop and target fall within the same day's range, this version records ambiguity and applies the conservative stop-first convention in the optional level analysis.
8. TSETMC endpoints are unofficial, undocumented/version-sensitive public endpoints. Access may be blocked or rate-limited outside Iran. Back off and retry; do not treat missing data as zero.
9. Bourseeye page structure may change. The parser stops with a clear error if it cannot identify the expected table columns.

## Strategy faithfully ported from the selected commit
- Medium return = average of NAV returns over 15 and 30 trading sessions.
- Cross-sectional rank score: ascending values receive scores from 0 to 100; ties receive average rank.
- Higher-is-better: medium NAV return, 5-session NAV return, traded value.
- Lower-is-better: spread.
- Premium score: percentile <=10: 30; <=25: 24; <=50: 15; <=75: 7; otherwise 0.
- Performance contribution = rank * 0.25 (max 25).
- Momentum contribution = 5-session NAV rank * 0.20 (max 20).
- Liquidity contribution = average(traded-value rank, inverse-spread rank) * 0.15 (max 15).
- Total = (premium + performance + momentum + liquidity) * 100/90.
- Buy candidate: premium percentile <=25, total >=80, momentum rank >=50, liquidity contribution >=7.5.
- Exit candidate: premium percentile >=75, total <45, performance contribution <10.
- At least five eligible funds are required for daily cross-sectional ranking.

## Run
Python 3.10+ recommended.

```bash
python -m pip install -r requirements.txt
python backtest.py --start 1405-01-01 --end 1405-09-30 --out output
```

Dates are Jalali. Use `--skip-spread` only for a diagnostic run; such results are explicitly marked non-comparable with the app and must not be used as the final result.

## Output
- `daily_signals.csv`: reconstructed daily signals and factor scores.
- `forward_returns.csv`: forward 1/3/5/10-session returns for every signal.
- `fund_data.csv`: joined daily inputs and data-quality flags.
- `backtest_summary.xlsx`: summary by action/horizon plus detailed sheets.
- `run_metadata.json`: source commit, run date, coverage and exclusions.
