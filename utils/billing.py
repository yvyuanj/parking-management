"""停车计费核心逻辑（纯函数，不依赖 Django ORM）。

规则（来自需求）：
1. 免费 15 分钟；
2. 首小时 5 元；
3. 之后 2 元/小时，按 15 分钟向上取整；
4. 单日封顶 30 元；
5. 跨天按自然日分别计算，各日独立封顶后求和。

视图层只负责取规则与落库，规则数字全部来自 BillingRule / settings，不写死在视图。
"""
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Tuple

CENT = Decimal("0.01")


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class BillingRule:
    """一条计费规则。单位：分钟 / 元。"""

    name: str = "默认规则"
    free_minutes: int = 15
    first_period_minutes: int = 60
    first_period_price: Decimal = Decimal("5.00")
    unit_minutes: int = 15
    unit_price_per_hour: Decimal = Decimal("2.00")
    daily_cap: Decimal = Decimal("30.00")

    # ---------------- 构造
    @classmethod
    def default(cls) -> "BillingRule":
        return cls()

    @classmethod
    def from_model(cls, obj) -> "BillingRule":
        """由 BillingRule 模型实例构造。"""
        return cls(
            name=obj.name,
            free_minutes=int(obj.free_minutes),
            first_period_minutes=int(obj.first_period_minutes),
            first_period_price=_money(obj.first_period_price),
            unit_minutes=int(obj.unit_minutes),
            unit_price_per_hour=_money(obj.unit_price_per_hour),
            daily_cap=_money(obj.daily_cap),
        )

    # ---------------- 派生值
    @property
    def unit_price(self) -> Decimal:
        """每个计费单元（默认 15 分钟）的单价。"""
        return _money(self.unit_price_per_hour * Decimal(self.unit_minutes) / Decimal(60))

    def describe(self) -> str:
        return (
            f"免费 {self.free_minutes} 分钟；首 {self.first_period_minutes} 分钟 "
            f"{self.first_period_price} 元；之后 {self.unit_price_per_hour} 元/小时，"
            f"按 {self.unit_minutes} 分钟向上取整；单日封顶 {self.daily_cap} 元。"
        )


@dataclass
class DaySegment:
    """一个自然日内的停车片段。"""

    day: object                 # date
    start: datetime
    end: datetime
    minutes: int
    fee: Decimal
    text: str


def _ceil_minutes(seconds: float) -> int:
    """不足 1 分钟按 1 分钟计。"""
    if seconds <= 0:
        return 0
    minutes = int(seconds // 60)
    return minutes + 1 if seconds % 60 else minutes


def split_by_day(entry: datetime, exit_time: datetime) -> List[Tuple[datetime, datetime]]:
    """把一次停车按 00:00 切分成若干自然日片段。"""
    segments = []
    cursor = entry
    while cursor < exit_time:
        next_midnight = datetime.combine(cursor.date() + timedelta(days=1), time.min)
        seg_end = min(exit_time, next_midnight)
        segments.append((cursor, seg_end))
        cursor = seg_end
    return segments


def _day_fee(minutes: int, rule: BillingRule) -> Tuple[Decimal, str]:
    """单日费用与可读说明。"""
    if minutes <= rule.free_minutes:
        return Decimal("0.00"), f"停车 {minutes} 分钟，在免费时长 {rule.free_minutes} 分钟内，0.00 元"

    fee = rule.first_period_price
    parts = [f"首 {min(minutes, rule.first_period_minutes)} 分钟 {rule.first_period_price:.2f} 元"]

    if minutes > rule.first_period_minutes:
        extra_minutes = minutes - rule.first_period_minutes
        units = (extra_minutes + rule.unit_minutes - 1) // rule.unit_minutes
        extra_fee = rule.unit_price * units
        fee += extra_fee
        parts.append(
            f"超出 {extra_minutes} 分钟按 {rule.unit_minutes} 分钟计 {units} 个单位"
            f"×{rule.unit_price:.2f} 元={_money(extra_fee):.2f} 元"
        )

    capped = fee > rule.daily_cap
    fee = min(fee, rule.daily_cap)
    text = " + ".join(parts) + f" = {_money(fee):.2f} 元"
    if capped:
        text += f"（已按单日封顶 {rule.daily_cap:.2f} 元计）"
    return _money(fee), text


def calculate(entry: datetime, exit_time: datetime, rule: BillingRule = None) -> dict:
    """计算停车费。

    返回:
        {
          "amount": Decimal 应收金额,
          "duration_minutes": int 总时长（分钟）,
          "detail": str 计费明细文本,
          "segments": [DaySegment, ...],
          "is_free": bool,
          "rule_text": str 规则说明,
        }
    """
    rule = rule or BillingRule.default()
    if entry is None or exit_time is None:
        raise ValueError("入场时间与出场时间缺一不可")
    if exit_time < entry:
        raise ValueError("出场时间不能早于入场时间")

    segments: List[DaySegment] = []
    total_minutes = 0
    amount = Decimal("0.00")

    for start, end in split_by_day(entry, exit_time):
        minutes = _ceil_minutes((end - start).total_seconds())
        if minutes == 0:
            continue
        fee, text = _day_fee(minutes, rule)
        segments.append(DaySegment(start.date(), start, end, minutes, fee, text))
        total_minutes += minutes
        amount += fee

    amount = _money(amount)
    if not segments:
        detail = "停车时长不足 1 分钟，免收停车费"
    else:
        lines = [
            f"{seg.day.strftime('%m-%d')} {seg.start.strftime('%H:%M')}~{seg.end.strftime('%H:%M')}"
            f"（{seg.minutes} 分钟）：{seg.text}"
            for seg in segments
        ]
        detail = "；".join(lines)
        if len(segments) > 1:
            detail += f"；合计 {amount:.2f} 元（跨天按自然日分别计算）"

    return {
        "amount": amount,
        "duration_minutes": total_minutes,
        "detail": detail,
        "segments": segments,
        "is_free": amount == 0,
        "rule_text": rule.describe(),
    }


def mock_record_amount(entry: datetime, exit_time: datetime, rule: BillingRule = None) -> Decimal:
    """只取金额的便捷函数。"""
    return calculate(entry, exit_time, rule)["amount"]