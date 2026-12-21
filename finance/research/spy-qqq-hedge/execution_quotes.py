"""Common executable quote calculations for historical replay and order review.

Inputs are normalized external snapshots. This module never places orders.
"""
import csv
import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
FIELDS = ("session", "phase", "timestamp", "session_close", "symbol", "expiry", "right",
          "strike", "multiplier", "root", "currency", "deliverable", "bid", "ask", "bid_size", "ask_size", "source", "feed", "data_mode")


class CoverageError(ValueError):
    """The required observable execution input is missing or invalid."""


def finite(value, name):
    n = float(value)
    if not math.isfinite(n) or n < 0:
        raise CoverageError(f"Invalid {name}: {value}")
    return n


@dataclass(frozen=True)
class Quote:
    bid: float
    ask: float
    bid_size: float
    ask_size: float
    multiplier: int
    source: str
    timestamp: datetime
    data_mode: str

    @property
    def mid(self):
        return (self.bid + self.ask) / 2

    def require_size(self, side, quantity):
        size = self.ask_size if side == "buy" else self.bid_size
        price = self.ask if side == "buy" else self.bid
        if quantity > size + 1e-8 or (quantity > 0 and price <= 0):
            raise CoverageError(f"Insufficient {side} quote at {self.timestamp.isoformat()}: {quantity:g} vs {size:g}")


@dataclass(frozen=True)
class Spread:
    long: Quote
    short: Quote
    upper: float
    lower: float
    expiry: date

    def __post_init__(self):
        if (self.long.timestamp != self.short.timestamp or self.long.source != self.short.source
                or self.long.data_mode != self.short.data_mode or self.upper <= self.lower
                or self.long.multiplier != 100 or self.short.multiplier != 100):
            raise CoverageError("Mismatched option legs")
        if self.mark < 0 or self.mark > (self.upper - self.lower)*100 + 1e-8:
            raise CoverageError("Inconsistent vertical spread midpoint")

    @property
    def mark(self):
        return (self.long.mid - self.short.mid)*100

    def opening_cost(self, fee):
        fee = finite(fee, "option fee per leg")
        cost = (self.long.ask - self.short.bid)*100 + 2*fee
        if cost <= 0 or cost >= (self.upper - self.lower)*100:
            raise CoverageError("Nonpositive or uneconomic opening debit")
        return cost

    def closing_proceeds(self, fee, quantity):
        self.long.require_size("sell", quantity)
        self.short.require_size("buy", quantity)
        return ((self.long.bid - self.short.ask)*100 - 2*finite(fee, "option fee per leg"))*quantity

    @property
    def opening_size(self):
        if self.long.ask <= 0 or self.short.bid <= 0:
            return 0
        return math.floor(min(self.long.ask_size, self.short.bid_size))

    def quantity(self, budget, equity, spot, fee, coverage=.5):
        budget = finite(budget, "remaining budget")
        equity = finite(equity, "equity market value")
        spot = finite(spot, "QQQ price")
        if spot <= 0 or not 0 <= coverage <= 1:
            raise CoverageError("Invalid spot or coverage")
        return min(math.floor(budget/self.opening_cost(fee)),
                   math.floor(equity*coverage/(100*spot)), self.opening_size)


class QuoteBook:
    def __init__(self, path):
        self.path = Path(path)
        self.quotes = {}
        self.snapshots = {}
        self.sources = set()
        with self.path.open(newline="", encoding="utf-8-sig") as stream:
            rows = csv.DictReader(stream)
            if not rows.fieldnames or set(FIELDS) - set(rows.fieldnames):
                raise CoverageError(f"Quote CSV must contain {', '.join(FIELDS)}")
            for row in rows:
                try:
                    self._add(row)
                except (ValueError, TypeError, KeyError) as exc:
                    raise CoverageError(f"Quote CSV line {rows.line_num}: {exc}") from exc
        if not self.quotes:
            raise CoverageError("Empty quote file")

    def _add(self, row):
        day = date.fromisoformat(row["session"])
        phase = row["phase"]
        close = time.fromisoformat(row["session_close"])
        if close not in (time(16), time(13)) or phase not in ("open", "preclose"):
            raise CoverageError("Expected open/preclose and 16:00 or 13:00 ET session close")
        stamp = datetime.fromisoformat(row["timestamp"])
        if stamp.tzinfo is None:
            raise CoverageError("Timestamp requires UTC offset")
        stamp = stamp.astimezone(NY)
        expected = (datetime.combine(day, time(9, 30), NY) if phase == "open"
                    else datetime.combine(day, close, NY) - timedelta(minutes=5))
        if stamp != expected:
            raise CoverageError(f"Wrong snapshot timestamp: {stamp.isoformat()}, expected {expected.isoformat()}")
        previous = self.snapshots.setdefault((day, phase), (stamp, close))
        if previous != (stamp, close):
            raise CoverageError("Inconsistent session snapshot")
        other = self.snapshots.get((day, "preclose" if phase == "open" else "open"))
        if other and other[1] != close:
            raise CoverageError("Inconsistent shortened-session close")
        symbol = row["symbol"].upper()
        right = row["right"].upper()
        multiplier = int(row["multiplier"])
        if row["root"].upper()!=symbol or row["currency"]!="USD":
            raise CoverageError("Unsupported root or currency")
        mode=row["data_mode"]
        if mode not in ("historical", "real_time"):
            raise CoverageError("Delayed or unknown market data mode")
        if right == "STK":
            if (symbol not in ("SPY", "QQQ") or multiplier != 1 or row["expiry"] or row["strike"]
                    or row["feed"]!="SIP" or row["deliverable"]!=f"1 {symbol}"):
                raise CoverageError("Invalid underlying identity")
            expiry, strike = None, None
        elif right == "P":
            expiry, strike = date.fromisoformat(row["expiry"]), finite(row["strike"], "strike")
            if (phase != "preclose" or symbol != "QQQ" or multiplier != 100 or expiry <= day or strike <= 0
                    or row["feed"]!="OPRA" or row["deliverable"]!="100 QQQ"):
                raise CoverageError("Only standard, unexpired QQQ puts are supported")
        else:
            raise CoverageError("Unsupported right")
        bid, ask = finite(row["bid"], "bid"), finite(row["ask"], "ask")
        bid_size = finite(row["bid_size"], "bid size")
        ask_size = finite(row["ask_size"], "ask size")
        if ask <= 0 or bid > ask or (right == "STK" and bid <= 0):
            raise CoverageError("Invalid/crossed market quote")
        if right == "P" and (bid_size % 1 or ask_size % 1):
            raise CoverageError("Option quote sizes must be whole contracts")
        source = row["source"].strip()
        if not source:
            raise CoverageError("Source required")
        key = day, phase, symbol, expiry, strike
        if key in self.quotes:
            raise CoverageError(f"Duplicate quote {key}")
        self.quotes[key] = Quote(bid, ask, bid_size, ask_size, multiplier, source, stamp, mode)
        self.sources.add(source)

    def get(self, day, phase, symbol, expiry=None, strike=None):
        key = day, phase, symbol, expiry, strike
        try:
            return self.quotes[key]
        except KeyError as exc:
            raise CoverageError(f"Missing exact quote: {key}") from exc

    def spread(self, day, expiry, upper, lower):
        return Spread(self.get(day, "preclose", "QQQ", expiry, upper),
                      self.get(day, "preclose", "QQQ", expiry, lower), upper, lower, expiry)


def strikes(signal_close):
    price = finite(signal_close, "signal close")
    if price <= 0:
        raise CoverageError("Signal close must be positive")
    return math.floor(price*.95+.5), math.floor(price*.85+.5)


class Calendar:
    """Known exchange sessions, including the expiry horizon; never inferred from quotes."""
    def __init__(self, path):
        self.path = Path(path)
        with self.path.open(newline="", encoding="utf-8-sig") as stream:
            rows = list(csv.DictReader(stream))
        self.closes = {}
        for row in rows:
            day = date.fromisoformat(row["session"])
            close = time.fromisoformat(row["session_close"])
            if day in self.closes or day.weekday() > 4 or close not in (time(13), time(16)):
                raise CoverageError(f"Invalid calendar session {day}")
            self.closes[day] = close
        self.days = sorted(self.closes)
        if not self.days:
            raise CoverageError("Empty exchange calendar")

    def check(self, book):
        for (day, _), (_, close) in book.snapshots.items():
            if self.closes.get(day) != close:
                raise CoverageError(f"Snapshot disagrees with calendar on {day}")

    def previous(self, day):
        import bisect
        i = bisect.bisect_left(self.days, day)
        if i == 0 or day not in self.closes:
            raise CoverageError(f"Missing previous session for {day}")
        return self.days[i-1]

    def expiry(self, day):
        import bisect
        target = day + timedelta(days=21)
        friday = target + timedelta(days=(4-target.weekday()) % 7)
        if self.days[-1] < friday or day not in self.closes:
            raise CoverageError(f"Calendar does not cover expiry horizon {friday}")
        return self.days[bisect.bisect_right(self.days, friday)-1]

    def exit_due(self, day, expiry):
        return day >= self.previous(expiry)


@dataclass(frozen=True)
class Fees:
    option: float  # per contract per leg, including broker and exchange charges
    stock_per_share: float
    stock_minimum: float

    def __post_init__(self):
        for name in ("option", "stock_per_share", "stock_minimum"):
            finite(getattr(self, name), name)

    def stock(self, shares):
        return max(self.stock_minimum, shares*self.stock_per_share) if shares > 0 else 0.

    def affordable_shares(self, cash, ask):
        return max(0., min((cash-self.stock_minimum)/ask, cash/(ask+self.stock_per_share)))


def proportional_sale(cash_needed, holdings, quotes, fees):
    """Shares and net proceeds from a proportional sale; solve on actual bid and fees."""
    if cash_needed <= 0:
        return (0., 0.), 0., 0.

    def proceeds(fraction):
        return sum(q.bid*n*fraction-fees.stock(n*fraction) for n, q in zip(holdings, quotes))

    if proceeds(1) < cash_needed - 1e-8:
        raise CoverageError("Insufficient equity to fund hedge")
    low, high = 0., 1.
    for _ in range(60):
        mid = (low+high)/2
        if proceeds(mid) >= cash_needed:
            high = mid
        else:
            low = mid
    shares = tuple(n*high for n in holdings)
    mark = sum(n*q.mid for n, q in zip(shares, quotes))
    return shares, proceeds(high), mark


def opening_plan(spread, cash, holdings, equity_quotes, remaining_budget, fees, cash_only=False):
    """Shared order review: same legs, size cap, cash-first funding and annual debit cap."""
    cash = finite(cash, "available cash")
    equity = sum(finite(n, "holding shares")*q.mid for n,q in zip(holdings, equity_quotes))
    cost = spread.opening_cost(fees.option)
    available = min(remaining_budget, cash) if cash_only else remaining_budget
    quantity = spread.quantity(available, equity, equity_quotes[1].mid, fees.option)
    while quantity:
        premium = quantity*cost
        used = min(cash, premium)
        shares, proceeds, mark = proportional_sale(premium-used, holdings, equity_quotes, fees)
        if used+mark <= remaining_budget + 1e-8:
            for n,q in zip(shares, equity_quotes):
                q.require_size("sell", n)
            return dict(contracts=quantity, cost=premium, cash_used=used, sell_shares=shares,
                        sale_proceeds=proceeds, budget_used=used+mark,
                        stock_value=equity, qqq_spot=equity_quotes[1].mid)
        quantity -= 1
    return dict(contracts=0, cost=0., cash_used=0., sell_shares=(0.,0.), sale_proceeds=0.,
                budget_used=0., stock_value=equity, qqq_spot=equity_quotes[1].mid)
