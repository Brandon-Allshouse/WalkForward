# ruff: noqa
# champion's signal (3/3, no phase, no parameter choice): picks' excess on the old and cleaned top 100
import numpy as np, pandas as pd
from datetime import date
from walkforward.config import load_system_config
from walkforward.data import service
from walkforward.data.bars import NY, Feed, Timeframe
from walkforward.data.universe import tradable_on

A, Z = date(2018, 4, 2), date(2026, 6, 18)
sy = load_system_config()
out = {}
for name, spec in (("old", "universe"), ("clean", "us_broad:large")):
    ctx = service.bind_universe(service.open_data(sy, None, offline=True), spec)
    sym = service.resolve_symbols(ctx, spec)
    days = ctx.calendar.sessions(A, Z)

    def wide(adj, f):
        b = ctx.cache.get_bars(
            sym,
            A,
            Z,
            Timeframe.DAY1,
            feed=Feed.SIP,
            offline=True,
            **({"adjusted": True, "actions": ctx.actions} if adj else {}),
        )
        w = b[b.volume > 0][f].unstack("symbol")
        w.index = pd.DatetimeIndex(w.index).tz_convert(NY).date
        return w.reindex(days)

    o, c, raw = wide(True, "open"), wide(True, "close"), wide(False, "close")
    ex = {}
    a = ctx.actions.read(sym)
    for s, d in zip(a.symbol, a.ex_date):
        ex.setdefault(str(s), set()).add(d)
    uni = pd.read_parquet(service.universe_path(ctx))
    R = {}
    mem = {
        t: [
            s
            for s in tradable_on(uni, t, ctx.calendar, ex, sy.universe.corporate_action_exclusion_days)
            if s in c.columns
        ]
        for t in days
    }
    for L in (1, 3, 5):
        sig = c / c.shift(L) - 1
        for H in (1, 3, 5):
            f = o.shift(-1 - H) / o.shift(-1) - 1
            rows = {}
            for t in days[5:-6]:
                x = sig.loc[t, mem[t]][raw.loc[t, mem[t]] >= 10].dropna()
                p = x.sort_values(kind="stable").index[:10]
                rows[t] = (f.loc[t, p].mean() * 1e4, f.loc[t, x.index].mean() * 1e4, tuple(p))
            R[L, H] = pd.DataFrame(rows, index=["picks", "all", "names"]).T
    out[name] = R
for k in out["old"]:
    x, y = out["old"][k], out["clean"][k]
    ov = np.mean([len(set(a) & set(b)) / 10 for a, b in zip(x.names, y.names)])
    print(
        k,
        "old picks %.1f all %.1f | clean picks %.1f all %.1f | overlap %.2f"
        % (x.picks.mean(), x["all"].mean(), y.picks.mean(), y["all"].mean(), ov),
    )
x, y = out["old"][3, 3], out["clean"][3, 3]
d = (x.picks - y.picks).astype(float).sort_values()
idx = list(d.index[:6]) + list(d.index[-6:])
for t in idx:
    print(
        t,
        round(d[t]),
        "only old",
        sorted(set(x.names[t]) - set(y.names[t])),
        "only clean",
        sorted(set(y.names[t]) - set(x.names[t])),
    )
print(((x.picks - y.picks).astype(float)).groupby([t.year for t in x.index]).mean().round(1).to_dict())
