# Initial data audit

The GitHub Actions workflow runs the source coverage diagnostic for all 29 mapped funds. It produces CSV audit outputs as a workflow artifact. This diagnostic is not the final strategy backtest.


Stage 1 replay added: backtest/stage1_first_green.py. The audit workflow now runs it after the paired close/NAV history is refreshed.

Workflow YAML corrected; re-triggering audit for stage-1 validation.
