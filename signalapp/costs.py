"""거래 비용 모델. 수수료, 세금, 슬리피지를 한쪽 거래 비율로 표현한다."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CostModel:
    buy_rate: float
    sell_rate: float

    def net_return(self, entry_price: float, exit_price: float) -> float:
        cost_in = entry_price * (1.0 + self.buy_rate)
        proceeds = exit_price * (1.0 - self.sell_rate)
        return proceeds / cost_in - 1.0


# 미국: 수수료 0.05% 가정 + 슬리피지 0.05%
US_COSTS = CostModel(buy_rate=0.001, sell_rate=0.001)
# 한국: 수수료 0.015% + 슬리피지 0.1%, 매도 시 거래세 0.2% 가정(보수적으로 잡음)
KR_COSTS = CostModel(buy_rate=0.00115, sell_rate=0.00315)
