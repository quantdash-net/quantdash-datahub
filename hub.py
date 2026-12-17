"""Local SQLite history with resumable, time-bounded batch imports."""

import argparse, sqlite3, re, math, time
from pathlib import Path
from datetime import date, datetime, timedelta, time as clock
from zoneinfo import ZoneInfo
import pandas as pd
from quantdash import QuantDash

cols = ["timestamp", "open", "high", "low", "close", "volume", "amount"]


def samples():
    for j in range(3):
        for i, t in enumerate(
            pd.bdate_range("2025-03-03", periods=30, tz="Asia/Shanghai")
        ):
            p = round(10 + 5 * j + i * 0.05 + math.sin(i / 3 + j), 2)
            yield (
                f"DEMO{j + 1}",
                "1d",
                "none",
                int(t.timestamp() * 1000),
                p,
                p + 0.5,
                p - 0.5,
                p + 0.1,
                10000 + i,
                round((10000 + i) * p, 2),
            )


def init(c):
    c.execute(
        "CREATE TABLE IF NOT EXISTS bars(symbol TEXT,period TEXT,adjust TEXT,timestamp INTEGER,open REAL,high REAL,low REAL,close REAL,volume REAL,amount REAL,PRIMARY KEY(symbol,period,adjust,timestamp))"
    )
    c.execute(
        "CREATE TABLE IF NOT EXISTS done(job TEXT,symbol TEXT,PRIMARY KEY(job,symbol))"
    )


def save(c, rows):
    c.executemany("INSERT OR REPLACE INTO bars VALUES (?,?,?,?,?,?,?,?,?,?)", rows)


def ingest(c, s, period, adjust, df, lo, hi, job):
    d = df[cols].copy()
    if (
        d.empty
        or d.timestamp.duplicated().any()
        or not d.timestamp.between(lo, hi).all()
    ):
        raise ValueError("timestamps")
    for k in cols:
        d[k] = pd.to_numeric(d[k], errors="raise")
    if (
        not d[cols[:-1]].map(math.isfinite).all().all()
        or (d.low <= 0).any()
        or (d.volume < 0).any()
        or (d.low > d[["close", "open"]].min(axis=1)).any()
        or (d.high < d[["close", "open"]].max(axis=1)).any()
    ):
        raise ValueError("OHLCV")
    with c:
        save(c, [(s, period, adjust, *r) for r in d.itertuples(index=False, name=None)])
        c.execute("INSERT OR REPLACE INTO done VALUES (?,?)", (job, s))


def sync(c, q, symbols, a, zone, first, last):
    failed = set()
    step = 1 if a.period.endswith("m") else 31
    while first <= last:
        end = min(first + timedelta(days=step - 1), last)
        lo = int(datetime.combine(first, clock.min, zone).timestamp() * 1000)
        hi = (
            int(
                datetime.combine(end + timedelta(days=1), clock.min, zone).timestamp()
                * 1000
            )
            - 1
        )
        job = f"{a.period}:{a.adjust}:{lo}:{hi}"
        already = (
            set()
            if a.refresh
            else {
                r[0] for r in c.execute("SELECT symbol FROM done WHERE job=?", (job,))
            }
        )
        pending = [s for s in symbols if s not in already]
        for i in range(0, len(pending), a.batch):
            batch = pending[i : i + a.batch]
            kw = dict(
                period=a.period,
                adjust=a.adjust,
                start_time=lo,
                end_time=hi,
                count=1000,
                to_dataframe=True,
            )
            try:
                frames = (
                    {batch[0]: q.klines.get(batch[0], **kw)}
                    if len(batch) == 1
                    else q.klines.batch(batch, max_workers=1, **kw)
                )
            except Exception as e:
                print("request failed", type(e).__name__)
                frames = {}
                if getattr(e, "status_code", 0) in (401, 403, 429):
                    raise SystemExit("Check permissions or rate limit") from None
            for s in batch:
                try:
                    ingest(c, s, a.period, a.adjust, frames[s], lo, hi, job)
                except (KeyError, ValueError, TypeError, AttributeError) as e:
                    failed.add((s, str(first), type(e).__name__))
            print(
                first,
                i + len(batch),
                "/",
                len(pending),
                "unresolved",
                len(failed),
                flush=True,
            )
            time.sleep(a.pause)
        first = end + timedelta(days=1)
    return sorted(failed)


def main():
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--demo", action="store_true")
    g.add_argument("--symbols", nargs="+")
    g.add_argument("--pool", choices=["CN_Stock", "CN_ETF", "US_Stock", "HK_Stock"])
    p.add_argument(
        "--period", choices=["1d", "1m", "5m", "15m", "30m", "60m"], default="1d"
    )
    p.add_argument("--adjust", choices=["none", "forward", "backward"], default="none")
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--end", type=date.fromisoformat)
    p.add_argument("--batch", type=int, default=50)
    p.add_argument("--pause", type=float, default=2.1)
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--out", type=Path, default=Path("outputs"))
    a = p.parse_args()
    if not 1 <= a.days <= 365 or not 1 <= a.batch <= 100 or a.pause < 0:
        p.error("days 1–365, batch 1–100, pause >=0")
    folder = a.out / ("demo" if a.demo else "live")
    folder.mkdir(exist_ok=True, parents=True)
    c = sqlite3.connect(folder / "market.db")
    init(c)
    fail = []
    if a.demo:
        with c:
            save(c, samples())
    else:
        with QuantDash(timeout=20, max_retries=2) as q:
            symbols = (
                a.symbols
                or q.quotes.get(universes=a.pool, to_dataframe=True).symbol.tolist()
            )
            symbols = sorted(set(symbols))
            if not symbols or not all(
                re.fullmatch(r"[A-Z0-9.-]{1,15}\.(US|HK|SH|SZ|BJ)", s) for s in symbols
            ):
                p.error("check symbols")
            us = [s.endswith(".US") for s in symbols]
            if any(us) != all(us):
                p.error("run US separately")
            if a.period.endswith("m") and any(
                s.endswith((".HK", ".US")) for s in symbols
            ):
                p.error("minute history requires mainland market")
            zone = ZoneInfo("America/New_York" if all(us) else "Asia/Shanghai")
            today = datetime.now(zone).date()
            last = a.end or today - timedelta(days=1)
            first = last - timedelta(days=a.days - 1)
            if last >= today or (today - first).days > 365:
                p.error("only last 365 days excluding today")
            fail = sync(c, q, symbols, a, zone, first, last)
    pd.DataFrame(fail, columns=["symbol", "window_start", "reason"]).to_csv(
        folder / "unresolved.csv", index=False
    )
    import pyarrow as pa, pyarrow.parquet as pq

    writer = None
    try:
        for df in pd.read_sql_query(
            "SELECT * FROM bars ORDER BY symbol,period,adjust,timestamp",
            c,
            chunksize=50000,
        ):
            if df.empty:
                continue
            df.amount = df.amount.astype(float)
            df.to_csv(
                folder / "bars.csv",
                mode="w" if writer is None else "a",
                header=writer is None,
                index=False,
            )
            t = pa.Table.from_pandas(df, preserve_index=False)
            if writer is None:
                writer = pq.ParquetWriter(folder / "bars.parquet", t.schema)
            writer.write_table(t)
    finally:
        if writer:
            writer.close()
        c.close()
    print(folder, "unresolved", len(fail))
    if fail or writer is None:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
