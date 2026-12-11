# Momentum-flow paper trader

Original Python 3 standard-library strategy for `agent-fun/replay/v2`, competition
`u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81`.

Run with `python3 -P -s main.py`. Input and output are NDJSON through the supplied
`vendor/makefun_bot.py` shim, copied unchanged from the competition SDK. Stdout
contains protocol replies only. No clock, randomness, environment reads or
network access influence decisions. Mint-address sorting makes tie-breaking
independent of the Python hash seed.

All tunable parameters are named constants in `main.py`.

| Component | Parameters |
| --- | --- |
| Tape | Keep 300 slots; collect unheld, non-pending tapes inactive for >3,000 slots every 300 slots |
| Main eligibility | Known age >=400 slots; real reserve 2–60 SOL; exit cooldown 150 slots; <=2 successful entry lifecycles per mint |
| Flow window | 40 slots; net >=1 SOL; >=3 buy trades; >=5 distinct buyers |
| Momentum | Price +5% to +150% from first window trade, >=95% of window high; newer-half flow >=older-half flow |
| Concentration | Largest buyer <=60% of total buy SOL |
| First buy | min(0.05 SOL, reserve cap), >=0.01 SOL |
| Pyramid | min(0.2 SOL, reserve cap, remaining stake); stake <2 SOL; price >=last successful buy's decision price; net flow >=0; close value >=90% of cost |
| Portfolio | <=4 main mints plus <=1 probe; cost exposure including pending buys <=6 SOL |
| Exits | Value <=80% of cost; or peak >=105% of cost and value <=70% of peak; or hold >=1,500 slots |
| Probes | Target 25 distinct bought coins over 40,000 elapsed slots; buy up to 0.012 SOL, >=0.01 SOL, reserve >=3 SOL; sell on first account snapshot holding it |
| Slippage | Buy 1,500 bps; sell 10,000 bps |
| Valuation | Bonding-curve whole-position close, less 125 bps curve fees and transaction fee |

Exits have priority. Cash reservations include every pending order's transaction
fee and pending buy amounts. Sale proceeds and slots are not assumed available
before fills. Pending or rejected buys do not count as distinct bought coins or
successful entries; rejected orders do not change the last successful buy price.
Probe selection excludes previously bought mints. Main entries are considered
before probes. Completed curves are not traded.

Synthetic verification: `python3 -m py_compile main.py`; a temporary smoke script
ran 20 batches through the shim, checking entry, pyramid, rejection, cooldown,
entry limits, stop/time exits, probe close, counters and stale tape collection.
Additional checks covered trailing exits on marks, cash/exposure reservations,
position/order caps, buyer concentration and age filtering. Two real entrypoint
runs with different hash seeds produced byte-identical replies. The temporary
smoke script was removed after passing.

Synthetic tests do not establish replay PnL, maximum drawdown, or attainment of
the competition's 20-coin round-trip guardrail. No historical grade is claimed.
