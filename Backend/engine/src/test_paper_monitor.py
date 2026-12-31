"""Paper positions are repriced, stopped out and counted into equity without any bot running."""
import paper_monitor as pm


class FakeOM:
    def __init__(self, positions):
        self.positions = {p["position_id"]: dict(p, pnl=0.0) for p in positions}
        self.closed = []

    def get_positions(self, user_id):
        return [p for p in self.positions.values() if p["status"] == "OPEN"]

    def update_position(self, pid, price):
        p = self.positions[pid]
        sign = 1 if p["action"] == "BUY" else -1
        p["current_price"], p["pnl"] = price, sign * (price - p["entry_price"]) * p["lots"]

    def close_position(self, pid, exit_price, reason):
        if self.positions[pid]["status"] != "OPEN":
            return False
        self.positions[pid]["status"] = "CLOSED"
        self.closed.append((pid, reason))
        return True

    @staticmethod
    def total_used_margin(positions):
        return sum(p["lots"] * p["current_price"] / 100 for p in positions)


def _pos(pid, action, entry, sl=None, tp=None, symbol="BTCUSD"):
    return {"position_id": pid, "symbol": symbol, "action": action, "lots": 0.01, "entry_price": entry,
            "current_price": entry, "stop_loss": sl, "take_profit": tp, "status": "OPEN"}


def test_hit_level():
    assert pm.hit_level("BUY", 99, 100, 120) == "SL"
    assert pm.hit_level("BUY", 121, 100, 120) == "TP"
    assert pm.hit_level("SELL", 101, 100, 80) == "SL"
    assert pm.hit_level("SELL", 79, 100, 80) == "TP"
    assert pm.hit_level("BUY", 110, None, None) is None


def test_manual_position_moves_and_equity_updates(monkeypatch):
    om = FakeOM([_pos("a", "BUY", 90000.0), _pos("b", "SELL", 90000.0, sl=90500.0)])
    equity_calls = []
    monkeypatch.setattr(pm, "OrderManager", om)
    monkeypatch.setattr(pm.PaperAccountManager, "update_equity",
                        staticmethod(lambda uid, open_pnl, used: equity_calls.append((uid, open_pnl, used))))
    prices = {"BUY": 90600.0, "SELL": 90610.0}          # closing a BUY = bid, a SELL = ask
    closed = pm.refresh_user(1, price_now=lambda s, side: (prices[side], "t", "mt5_tick"))
    assert om.positions["a"]["current_price"] == 90600.0 and om.positions["a"]["pnl"] == 6.0
    assert [c["position_id"] for c in closed] == ["b"] and closed[0]["reason"] == "SL"
    uid, open_pnl, used = equity_calls[-1]
    assert uid == 1 and open_pnl == 6.0 and used == 0.01 * 90600.0 / 100   # only "a" still open


def test_no_price_leaves_position_alone(monkeypatch):
    om = FakeOM([_pos("a", "BUY", 90000.0, sl=1.0)])
    monkeypatch.setattr(pm, "OrderManager", om)
    monkeypatch.setattr(pm.PaperAccountManager, "update_equity", staticmethod(lambda *a: None))
    assert pm.refresh_user(1, price_now=lambda s, side: (None, None, None)) == []
    assert om.positions["a"]["status"] == "OPEN"
