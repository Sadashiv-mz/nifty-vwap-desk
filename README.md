# VWAP Desk

A Windows dashboard for simulated NIFTY futures trading with the FYERS data API. The local Python process runs the strategy and stores its paper journal. FYERS handles authentication, contract discovery, quotes and candle history. The client has no order placement methods.

![Paper trading dashboard](desk.png)

## Daily routine

1. Double-click **Start VWAP Desk.cmd**. The terminal opens the [local desk](http://127.0.0.1:8796/). Keep the terminal running and the PC awake.
2. Choose **Connect FYERS → Open FYERS sign-in**. After signing in, copy the full redirected browser address with Ctrl+L, Ctrl+C. Return to the desk, choose **Paste URL** or press Ctrl+V in the masked field, then **Connect**.
3. Set the playbook, direction, entry rule, target, stop, units, cost and square-off time. **Save settings** stores the setup. **Start bot** also saves it and arms the current IST day. Before 09:15 the status shows **Armed for 09:15**. Verify the contract shown in the heading.
4. The session table shows simulated entry, size, target, stop, exit, reason and net P&L. Use **Journal** for past paper trades and **Export CSV** for the selected table.
5. **Stop bot** pauses a flat session. With an open trade, **Close position & stop** asks for confirmation and uses the latest quote fetched within 12 seconds. A manual exit ends trading for the day.

The browser can close while the Python process runs. Reopen the local URL to reconnect. Each new IST date requires a fresh login and start. A terminal restart also requires login. If a position is open, select **Resume bot** to reconcile completed candles and continue the original plan. A position interrupted across midnight is reconciled from the prior session on login. Keep the desk running through the scheduled close to obtain the final candle.

## First installation

Install Python 3.12 with pip, then run `python -m pip install -r requirements.txt` in the project directory. Copy example-config.json to credentials.json and fill in your non-trading app ID, secret and registered redirect URL.

The desk also supports the existing sibling fyers-candle-body/data/credentials.json when the project has no credentials file. FYERS_APP_ID, FYERS_SECRET_KEY and FYERS_REDIRECT_URI environment variables override file settings. The session token lives in memory. Keep redirect URLs private. The local settings and journal live in data/settings.json and data/sessions.json. Git excludes those files, credentials, archives and exports.

## Strategy and fills

- The nearest unexpired NIFTY future comes from the FYERS NSE F&O master. Regular hours are 09:15–15:30 IST. The desk uses a clock-based session and waits for candles on exchange holidays.
- For each completed five-minute candle, accumulate futures volume times (high + low + close) / 3 and divide by total volume since the open. Up requires the previous close at or below VWAP and the new close above it. Down reverses those inequalities.
- The default takes the first cross only, down direction, 60-point target, 40-point stop, 65 fixed units and ₹60 round trip. First up skips the day. Morning requires that first signal candle to start from 09:30 to 12:00 inclusive. Every cross allows sequential trades while flat, up to the chosen daily limit. It skips the candle that closed an earlier trade.
- Entry fills at the confirmed crossing close. Signals closing before or at start, or received more than 60 seconds late, are skipped. A missing candle blocks evaluation past that gap. Targets and stops apply from the next candle. Hold mode disables the target.
- During market hours the worker requests a last-price snapshot approximately every four seconds plus network time. A sampled touch fills at the configured threshold. Closed five-minute highs and lows catch missed touches. If both thresholds appear in the same completed bar and the position is still open, the stop wins. Quote-driven exits use the observation time. Bar exits use the candle close time. The chart plots closed prices.
- The default time exit is the 15:25 close. Set 15:30 for the last regular bar. Live quote sampling can produce different exits from candle replay. The simulation assumes exact fills and excludes slippage, gaps, margin and market impact. Net P&L is signed points × units less one round-trip fee. Open P&L includes the fee.
- Network errors are retried. Watch the status and quote time. The worker depends on the PC clock, FYERS availability and internet connectivity. The quote timestamp shown is the local receipt time.

## Replay

![Replay of a closed session](replay.png)

Replay reads complete regular sessions from the adjacent nifty-vwap-lab/fyers-only.csv.gz archive when present. A complete session fetched today also becomes available in memory. Choose **Replay**, select a date, edit settings and choose **Run replay**. Replay uses closed bars only and writes no journal entries. Live monitoring continues while the replay tab is open.

## Verification

Run `python -B -m unittest -v` to test simulated polling, exits, sign-in parsing and recovery with an isolated temporary journal. On 30 December 2026, four 15:30 replay configurations matched the VWAP Lab regular-session engine across 2,183 complete sessions. The comparison checked dates, entries, exits, reasons and net P&L for first down 60/40, first down EOD/25, morning both EOD/60 and first down 120/40.

[Official FYERS History API reference](https://support.fyers.in/portal/en/kb/articles/how-can-i-get-historical-data-for-a-symbol-over-a-specific-date-range-using-the-history-api)
