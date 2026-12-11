"""Deterministic momentum-flow paper trader for agent-fun/replay/v2.

Only market events, account snapshots and fills influence decisions. All order
budgets include pending commitments; successful fills own position lifecycles.
"""

from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
import makefun_bot

SOL = 1_000_000_000
TAPE_SLOTS = 300
STALE_SLOTS = 3000
PRUNE_INTERVAL_SLOTS = 300
WINDOW_SLOTS = 40
MIN_AGE_SLOTS = 400
MIN_RESERVE = 2 * SOL
MAX_RESERVE = 60 * SOL
EXIT_COOLDOWN_SLOTS = 150
MAX_ENTRIES_PER_MINT = 2
MAIN_POSITION_CAP = 4
MAX_EXPOSURE = 1 * SOL
MAIN_DRAWDOWN_BRAKE = 0.20
MIN_NET_FLOW_SOL = 1.0
MIN_BUY_TRADES = 3
MIN_DISTINCT_BUYERS = 5
MIN_PRICE_RATIO = 1.05
MAX_PRICE_RATIO = 2.50
MIN_HIGH_RATIO = 0.95
MAX_BUYER_SHARE = 0.60
FIRST_BUY = 50_000_000
MIN_BUY = 10_000_000
PYRAMID_BUY = 50_000_000
MAX_MINT_STAKE = 200_000_000
PYRAMID_VALUE_RATIO = 1.02
PYRAMID_PRICE_RATIO = 1.05
BUY_SLIPPAGE_BPS = 1500
SELL_SLIPPAGE_BPS = 10000
CLOSE_FEE_BPS = 125
STOP_VALUE_RATIO = 0.90
TRAIL_ARM_RATIO = 1.05
TRAIL_VALUE_RATIO = 0.85
MAX_HOLD_SLOTS = 600
PROBE_BUY = 12_000_000
PROBE_MIN_RESERVE = 3 * SOL
PROBE_TARGET_COINS = 25
PROBE_PACING_SLOTS = 40000


@dataclass(slots=True)
class Tape:
    created_slot: int | None
    last_trade_slot: int
    trades: deque = field(default_factory=deque)

    def prune(self, slot):
        while self.trades and self.trades[0][0] < slot - TAPE_SLOTS:
            self.trades.popleft()


@dataclass(slots=True)
class Position:
    invested: int
    entry_slot: int
    peak_value: int
    last_buy_price: float


@dataclass(slots=True)
class Decision:
    mint: str
    kind: str
    amount: int
    price: float
    slot: int


def curve_price(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def close_value(holding, curve, tx_fee):
    if curve is None or curve.virtual_token_reserves <= 0:
        return 0
    # Integer arithmetic keeps liquidation estimates stable down to a lamport.
    gross = (holding.token_amount * curve.virtual_quote_reserves
             // (curve.virtual_token_reserves + holding.token_amount))
    return gross * (10000 - CLOSE_FEE_BPS) // 10000 - tx_fee


class MomentumFlow:
    def __init__(self, first_slot):
        self.first_slot = first_slot
        self.last_prune_slot = first_slot
        self.tapes = {}
        self.positions = {}
        self.decisions = {}
        self.entries = {}
        self.exit_slots = {}
        self.bought_coins = set()
        self.qualified_buys = set()
        self.round_trip_coins = set()
        self.probe_mint = None
        self.peak_equity = 0
        self.main_halted = False

    def apply_fills(self, state, batch):
        for fill in batch["fills"]:
            decision = self.decisions.pop(fill["client_id"], None)
            mint = fill["mint"]
            if fill["status"] != "filled":
                continue
            slot = int(fill.get("slot", state.slot))
            if fill["side"] == "sell":
                self.exit_slots[mint] = slot
                if mint in self.qualified_buys and int(fill.get("token_amount", 0)) > 0:
                    self.round_trip_coins.add(mint)
                continue
            amount = int(fill.get("quote_lamports", decision.amount if decision else 0))
            if amount <= 0:
                continue
            self.bought_coins.add(mint)
            if amount >= MIN_BUY:
                self.qualified_buys.add(mint)
            previous = self.positions.get(mint)
            if previous is None:
                self.entries[mint] = self.entries.get(mint, 0) + 1
                self.positions[mint] = Position(
                    amount, slot, 0,
                    decision.price if decision else curve_price(state.curves.get(mint)),
                )
            else:
                previous.invested += amount
                if decision:
                    previous.last_buy_price = decision.price

        for mint in list(self.positions):
            if mint not in state.positions:
                del self.positions[mint]
        for mint, holding in state.positions.items():
            if mint not in self.positions:
                self.positions[mint] = Position(
                    holding.cost_lamports, state.slot, 0, curve_price(state.curves.get(mint)),
                )
            else:
                self.positions[mint].invested = max(
                    self.positions[mint].invested, holding.cost_lamports,
                )
        pending_probe = any(d.kind == "probe" for d in self.decisions.values())
        if self.probe_mint not in state.positions and not pending_probe:
            self.probe_mint = None

    def update_tapes(self, state, batch):
        traded = set()
        for event in batch["events"]:
            kind = event["event"]
            mint = event["mint"]
            if kind == "CreateEvent":
                tape = self.tapes.get(mint)
                if tape is None:
                    self.tapes[mint] = Tape(event["slot"], event["slot"])
                else:
                    tape.created_slot = event["slot"]
            elif kind == "TradeEvent":
                traded.add(mint)
                tape = self.tapes.get(mint)
                if tape is None:
                    tape = Tape(state.curves[mint].created_slot, event["slot"])
                    self.tapes[mint] = tape
                vt = int(event["virtual_token_reserves"])
                price = int(event["virtual_quote_reserves"]) / vt if vt > 0 else 0.0
                tape.trades.append((event["slot"], int(event["sol_amount"]) / SOL,
                                    event["is_buy"], event["user"], price))
                tape.last_trade_slot = event["slot"]
        for mint in sorted(traded | set(state.positions)):
            if mint in self.tapes:
                self.tapes[mint].prune(state.slot)
        if state.slot - self.last_prune_slot >= PRUNE_INTERVAL_SLOTS:
            protected = set(state.positions) | {p.order["mint"] for p in state.pending.values()}
            for mint in list(self.tapes):
                tape = self.tapes[mint]
                if mint not in protected and state.slot - tape.last_trade_slot > STALE_SLOTS:
                    del self.tapes[mint]
                else:
                    tape.prune(state.slot)
            self.last_prune_slot = state.slot
        return sorted(traded)

    def window(self, mint, slot):
        tape = self.tapes.get(mint)
        if tape is None:
            return []
        return [trade for trade in tape.trades if slot - WINDOW_SLOTS <= trade[0] <= slot]

    def entry_signal(self, state, mint):
        curve = state.curves[mint]
        tape = self.tapes[mint]
        created = tape.created_slot
        if curve.complete or not MIN_RESERVE <= curve.real_quote_reserves <= MAX_RESERVE:
            return False
        if created is not None and state.slot - created < MIN_AGE_SLOTS:
            return False
        if state.slot - self.exit_slots.get(mint, -EXIT_COOLDOWN_SLOTS) < EXIT_COOLDOWN_SLOTS:
            return False
        if self.entries.get(mint, 0) >= MAX_ENTRIES_PER_MINT:
            return False
        window = self.window(mint, state.slot)
        if not window or window[0][4] <= 0:
            return False
        buys = {}
        buy_count = 0
        net = older = newer = 0.0
        high = 0.0
        for slot, sol, is_buy, user, price in window:
            flow = sol if is_buy else -sol
            net += flow
            if slot >= state.slot - WINDOW_SLOTS // 2:
                newer += flow
            else:
                older += flow
            high = max(high, price)
            if is_buy:
                buy_count += 1
                buys[user] = buys.get(user, 0.0) + sol
        price = curve_price(curve)
        ratio = price / window[0][4]
        return (net >= MIN_NET_FLOW_SOL and buy_count >= MIN_BUY_TRADES
                and len(buys) >= MIN_DISTINCT_BUYERS
                and MIN_PRICE_RATIO <= ratio <= MAX_PRICE_RATIO
                and price >= MIN_HIGH_RATIO * high and newer >= older
                and max(buys.values(), default=0) <= MAX_BUYER_SHARE * sum(buys.values()))

    def on_batch(self, state, batch):
        self.apply_fills(state, batch)
        traded = self.update_tapes(state, batch)
        orders = []
        tx_fee = state.tx_fee_lamports()
        equity = state.cash + sum(
            max(0, close_value(holding, state.curves.get(mint), tx_fee))
            for mint, holding in state.positions.items()
        )
        self.peak_equity = max(self.peak_equity, int(state.hello["capital"]["lamports"]), equity)
        if equity <= (1 - MAIN_DRAWDOWN_BRAKE) * self.peak_equity:
            self.main_halted = True
        cash = state.free_cash_lamports()
        exposure = sum(p.cost_lamports for p in state.positions.values())
        pending_buys = set()
        pending_sells = set()
        for pending in state.pending.values():
            order = pending.order
            if order["side"] == "buy":
                pending_buys.add(order["mint"])
                exposure += int(order["quote_lamports"])
            else:
                pending_sells.add(order["mint"])
        committed = set(state.positions) | pending_buys
        order_cap = state.hello["caps"]["max_orders_per_batch"]
        position_cap = state.hello["caps"]["max_open_positions"]
        main_cap = min(MAIN_POSITION_CAP, max(0, position_cap - 1))

        def buy(mint, requested, kind):
            nonlocal cash, exposure
            if self.main_halted and kind != "probe":
                return False
            if len(orders) >= order_cap or mint in pending_buys or mint in pending_sells:
                return False
            if mint not in committed and len(committed) >= position_cap:
                return False
            amount = min(requested, state.max_buy_lamports(mint), MAX_EXPOSURE - exposure)
            minimum = MIN_BUY if kind != "add" else 1
            if amount < minimum or cash < amount + tx_fee:
                return False
            cid = state.client_id()
            orders.append({"side": "buy", "client_id": cid, "mint": mint,
                           "quote_lamports": amount, "max_slippage_bps": BUY_SLIPPAGE_BPS})
            self.decisions[cid] = Decision(mint, kind, amount, curve_price(state.curves[mint]), state.slot)
            cash -= amount + tx_fee
            exposure += amount
            pending_buys.add(mint)
            committed.add(mint)
            if kind == "probe":
                self.probe_mint = mint
            return True

        # Exits consume the order budget first, without anticipating sale proceeds.
        for mint in sorted(state.positions):
            holding = state.positions[mint]
            tracking = self.positions[mint]
            curve = state.curves.get(mint)
            value = close_value(holding, curve, tx_fee)
            tracking.peak_value = max(tracking.peak_value, value)
            cost = holding.cost_lamports
            should_sell = (self.main_halted or mint == self.probe_mint or value <= STOP_VALUE_RATIO * cost
                           or (tracking.peak_value >= TRAIL_ARM_RATIO * cost
                               and value <= TRAIL_VALUE_RATIO * tracking.peak_value)
                           or state.slot - tracking.entry_slot >= MAX_HOLD_SLOTS)
            if (not should_sell or mint in pending_sells or len(orders) >= order_cap
                    or cash < tx_fee or (curve is not None and curve.complete)):
                continue
            cid = state.client_id()
            orders.append({"side": "sell", "client_id": cid, "mint": mint,
                           "token_amount": holding.token_amount,
                           "max_slippage_bps": SELL_SLIPPAGE_BPS})
            self.decisions[cid] = Decision(mint, "sell", 0, 0.0, state.slot)
            self.exit_slots[mint] = state.slot
            pending_sells.add(mint)
            cash -= tx_fee

        # Sorted mint addresses make tie-breaking independent of Python hash seeds.
        for mint in traded:
            if len(committed - {self.probe_mint}) >= main_cap:
                break
            if mint not in committed and self.entry_signal(state, mint):
                buy(mint, FIRST_BUY, "entry")

        for mint in traded:
            if (mint not in state.positions or mint == self.probe_mint
                    or mint in pending_buys or mint in pending_sells):
                continue
            curve = state.curves[mint]
            tracking = self.positions[mint]
            holding = state.positions[mint]
            net = sum(sol if is_buy else -sol for _, sol, is_buy, _, _ in self.window(mint, state.slot))
            if (not curve.complete and curve_price(curve) >= PYRAMID_PRICE_RATIO * tracking.last_buy_price
                    and net >= 0 and close_value(holding, curve, tx_fee) >= PYRAMID_VALUE_RATIO * holding.cost_lamports
                    and tracking.invested < MAX_MINT_STAKE):
                buy(mint, min(PYRAMID_BUY, MAX_MINT_STAKE - tracking.invested), "add")

        elapsed = max(0, state.slot - self.first_slot)
        target = min(PROBE_TARGET_COINS, elapsed * PROBE_TARGET_COINS // PROBE_PACING_SLOTS)
        # Pending new coins count only for pacing, never as successful guardrail fills.
        prospective = self.bought_coins | pending_buys
        if target - len(prospective) >= 1 and self.probe_mint is None:
            for mint in traded:
                curve = state.curves[mint]
                if (mint not in committed and mint not in self.bought_coins and not curve.complete
                        and curve.real_quote_reserves >= PROBE_MIN_RESERVE
                        and self.entries.get(mint, 0) < MAX_ENTRIES_PER_MINT
                        and state.slot - self.exit_slots.get(mint, -EXIT_COOLDOWN_SLOTS) >= EXIT_COOLDOWN_SLOTS):
                    if buy(mint, PROBE_BUY, "probe"):
                        break
        return orders


def on_batch(state, batch):
    strategy = getattr(state, "_momentum_flow", None)
    if strategy is None:
        strategy = MomentumFlow(state.slot)
        state._momentum_flow = strategy
    return strategy.on_batch(state, batch)


if __name__ == "__main__":
    makefun_bot.run(on_batch)
