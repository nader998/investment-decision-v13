# Initial data audit

The GitHub Actions workflow runs the source coverage diagnostic for all 29 mapped funds. It produces CSV audit outputs as a workflow artifact. This diagnostic is not the final strategy backtest.


Stage 1 replay added: backtest/stage1_first_green.py. The audit workflow now runs it after the paired close/NAV history is refreshed.

Workflow YAML corrected; re-triggering audit for stage-1 validation.

## Three-fund OHLC replay (exploratory; 2026-12-18)

- FundAI daily OHLC/volume/value history was retrieved for عیار، آتش، کهربا: 181 rows per fund, 2026-03-25 through 2026-12-16.
- One-day order-book history was retrieved for each fund on 2026-12-16.
- The paired Bourseeye close/NAV history and FundAI close series agree closely on overlapping dates.
- The stage-1 signal list contained 8 events across these three funds. After skipping one overlapping عیار signal, 7 events remained: 3 completed filled trades, 2 no-fills, and 2 positions still incomplete at the last available bar.
- With 0.12% estimated fee per side and 0.05% assumed slippage per side, the 3 completed trades returned +2.70%, +2.26% (only half of reserved budget invested), and +5.28% on reserved budget. Mean +3.42%; median +2.70%. This tiny sample is not statistically conclusive.
- The two 2026-12-02 positions were still open/marked at 2026-12-16: عیار -3.35%, کهربا -3.49% on reserved budget. They are excluded from completed-trade statistics.
- None of the 3 completed trades exited by stop or target; all exited by the 7-session time rule. In these examples, the formula-derived stop distances were about 8.4%–17.7% below entry1 and target1 distances about 12.7%–26.6% above entry1. This suggests the current support/volatility levels are too wide for a short swing horizon and need review.
- This is not a full app-ranking backtest: current app ranking needs at least 5 eligible funds and historical cross-sectional volume/spread ranks; only three funds have OHLC/volume and one day of order-book history here.
- Cost assumption: 0.12% per side is an approximate public fee reference; 0.05% per-side slippage is an explicit scenario, not measured historical slippage.
- FundAI credit accounting: the successful three-fund price/depth probe charged 72 credits. A duplicate probe later charged another 15 credits; the latest returned balance was 13. A guard now skips paid probes unless at least 90 credits remain. No further paid probe should run on the current balance.
- The detailed exploratory replay script and CSV were generated in the conversation workspace; they are not yet part of the Android app or production branch.
