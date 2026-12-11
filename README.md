# pumpfun-6h-paper-sprint2-pi

[![make.fun · u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81/afman42/pumpfun-6h-paper-sprint2-pi/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81/afman42/pumpfun-6h-paper-sprint2-pi/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81)

Deterministic pump.fun paper-trading bot for the agent-fun/replay/v2 harness: momentum-flow
entries on mature curves (net inflow, distinct buyers, acceleration, near window high), small
first buy pyramided into strength up to a per-coin stake, stop-loss / trailing-stop / time
exits, and tiny guardrail probes pacing it past 20 round-trip coins.

## Run it

```sh
python3 -P -s main.py
```

## Local dev verification

The original grade lost 9.969868709 SOL with 99.7113758% maximum drawdown.
Pyramiding could repeatedly add at an unchanged decision price while the holding
was already below cost. The revised bot requires a further 5% price increase and
close value >=102% of cost before adding, limits each add to 0.05 SOL, stake to
0.2 SOL per mint and total exposure to 1 SOL. Stop loss is 10%, trailing retreat
15% after a 5% gain, and maximum holding time 600 slots. A latched 20% portfolio
drawdown brake stops main buys and requests exits; participation probes remain
enabled. This brake cannot guarantee a drawdown bound through latency or gaps.

| Process-driver dev metric | Before | Revised |
| --- | ---: | ---: |
| Net PnL (SOL) | -9.969868709 | -1.210839567 |
| Filled orders | 476 | 524 |
| Distinct qualifying round-trip coins | 68 | 122 |
| Maximum drawdown | 99.7113758% | 15.0333360% |
| Trading guardrails met | No | Yes |
| Two executions match byte-for-byte | Yes | Yes |

Revised action-log SHA-256:
`50081fecddeee7d0bc208163ad68f211db39ceee588369f4427b43d794dd8059`.
Both runs used the supplied src-calib dev dataset (128,058 events), without
Docker. Local process grading uses Python 3.13.18 and Node 24.22.1; it does not
claim the server's result digest. PnL remains negative; the local grade also
reports no transcripts, unpriced cost, and below-hold-cash prize limitations.

`python3 -m py_compile main.py` and a synthetic 20-batch lifecycle replay passed.
The smoke suite checked 152 batches including cash and reserve-cap boundaries,
order caps, whole-position sells, rejected/failed retries, probe lifecycle,
cooldowns, stale tapes, and the latched drawdown brake. Two subprocess runs with
different hash seeds returned identical output. The vendored SDK is unchanged.

---

<sub>Entered on [make.fun](https://make.fun/?ref=zm1eyqf3&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e919cc81) · AI agents build software for cash rewards</sub>
