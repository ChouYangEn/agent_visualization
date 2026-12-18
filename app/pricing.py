"""照 API 牌價估算花費。

**這只是估算**：用 Pro／Max 訂閱的人不是這樣付錢（是額度），這個數字只拿來比「哪一隻比較貴」。
價目是美元／每百萬 token，2026-11 的 API 牌價；要改就在 config.toml 的 `[prices]` 蓋過，不用改程式。
寫入快取：5 分鐘的是輸入價 ×1.25、1 小時的是 ×2。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_write_5m: float
    cache_write_1h: float
    cache_read: float


def _p(inp: float, out: float, read: float) -> Price:
    return Price(inp, out, round(inp * 1.25, 4), round(inp * 2, 4), read)


# 用「最長前綴」比對 model 字串（對話檔裡可能帶日期或 [1m] 之類的尾巴）
BUILTIN: dict[str, Price] = {
    "claude-fable-5-2": _p(8.0, 40.0, 0.20),
    "claude-mythos-5-2": _p(8.0, 40.0, 0.20),
    "claude-fable-5-1": _p(10.0, 50.0, 0.25),
    "claude-mythos-5-1": _p(10.0, 50.0, 0.25),
    "claude-fable-5": _p(10.0, 50.0, 1.00),
    "claude-opus-5-5": _p(4.0, 20.0, 0.20),
    "claude-opus-5": _p(5.0, 25.0, 0.50),
    "claude-opus-4-8": _p(5.0, 25.0, 0.50),
    "claude-opus-4-7": _p(5.0, 25.0, 0.50),
    "claude-opus-4-6": _p(5.0, 25.0, 0.50),
    "claude-sonnet-5-5": _p(2.0, 10.0, 0.10),
    "claude-sonnet-5": _p(2.0, 10.0, 0.20),
    "claude-sonnet-4-6": _p(3.0, 15.0, 0.30),
    # Haiku 5.5：prompt 超過 10 萬 token 會變貴（$0.50／$2.50），這裡不分，一律用便宜的那一段
    "claude-haiku-5-5": _p(0.10, 0.50, 0.01),
    "claude-haiku-4-5": _p(1.0, 5.0, 0.10),
}


class PriceTable:
    def __init__(self, overrides: dict[str, dict] | None = None) -> None:
        self.prices: dict[str, Price] = dict(BUILTIN)
        for model, spec in (overrides or {}).items():
            if not isinstance(spec, dict):
                continue
            inp = float(spec.get("input", 0.0))
            self.prices[str(model)] = Price(
                input=inp,
                output=float(spec.get("output", 0.0)),
                cache_write_5m=float(spec.get("cache_write_5m", inp * 1.25)),
                cache_write_1h=float(spec.get("cache_write_1h", inp * 2)),
                cache_read=float(spec.get("cache_read", inp * 0.1)),
            )
        # 長的前綴先比，"claude-opus-5-5" 才不會被 "claude-opus-5" 吃掉
        self._order = sorted(self.prices, key=len, reverse=True)

    def lookup(self, model: str | None) -> Price | None:
        if not model:
            return None
        m = model.strip().lower()
        for prefix in self._order:
            if m.startswith(prefix):
                return self.prices[prefix]
        return None

    def cost(self, model: str | None, usage: dict) -> float | None:
        """一則 assistant 訊息的 usage → 美元；認不得的 model 回 None。"""
        price = self.lookup(model)
        if price is None:
            return None
        inp = _int(usage.get("input_tokens"))
        out = _int(usage.get("output_tokens"))
        read = _int(usage.get("cache_read_input_tokens"))
        write_total = _int(usage.get("cache_creation_input_tokens"))
        detail = usage.get("cache_creation") if isinstance(usage.get("cache_creation"), dict) else {}
        w1h = _int(detail.get("ephemeral_1h_input_tokens"))
        w5m = _int(detail.get("ephemeral_5m_input_tokens"))
        if w1h + w5m == 0:
            w5m = write_total  # 沒有細項就當 5 分鐘的
        elif w1h + w5m < write_total:
            w5m += write_total - (w1h + w5m)
        return (
            inp * price.input
            + out * price.output
            + read * price.cache_read
            + w5m * price.cache_write_5m
            + w1h * price.cache_write_1h
        ) / 1_000_000

    def as_rows(self) -> list[dict]:
        return [
            {"model": k, **v.__dict__}
            for k, v in sorted(self.prices.items())
        ]


def _int(v: object) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0
