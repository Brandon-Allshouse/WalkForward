"""Short-term momentum: last month's winners that traded heavily (journal 2026-12-22-short-term-momentum).

Medhat and Schmeling ("Short-term Momentum", Review of Financial Studies 2022): among stocks with high share
turnover last month's return continues, among those with low turnover it reverses. Long side only. The data
has no shares outstanding, so turnover is the last month's volume relative to the stock's own trailing year.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.strategies.close_book import CloseBook, CloseBookParams


class ShortTermMomentumParams(CloseBookParams):
    formation_sessions: int = Field(default=21, ge=1)
    volume_base_sessions: int = Field(default=252, ge=2)  # includes the formation window
    winner_fraction: float = Field(default=0.2, gt=0, le=1)


class ShortTermMomentum(CloseBook[ShortTermMomentumParams]):
    name = "short_term_momentum"
    params_model = ShortTermMomentumParams
    signal_columns = ("stm_return", "stm_turnover")

    def signals(self, close: pd.Series, volume: pd.Series, keys: list[np.ndarray]) -> pd.DataFrame:
        """The formation return, and its mean volume over the base window's (NaN before a full base)."""
        m, base = self.p.formation_sessions, self.p.volume_base_sessions
        by = volume.groupby(keys)
        return pd.DataFrame(
            {
                "stm_return": close / close.groupby(keys).shift(m) - 1,
                "stm_turnover": by.transform(lambda x: x.rolling(m).mean() / x.rolling(base).mean()),
            }
        )

    def pick(self, symbols: np.ndarray, values: dict[str, np.ndarray], free: np.ndarray) -> list[str]:
        """The top `winner_fraction` by return; of those not in the book, the highest relative volume."""
        ret, turnover = values["stm_return"], values["stm_turnover"]
        n = int(len(symbols) * self.p.winner_fraction)
        winners = np.lexsort((symbols.astype(str), -ret))[:n]
        ranked = sorted((-turnover[i], str(symbols[i])) for i in winners if free[i])
        return [s for _, s in ranked[: self.p.n_per_session]]
