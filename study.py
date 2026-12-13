"""Nepal silver timing study. All naive timestamps below are Nepal local time."""
import gzip
from pathlib import Path
import numpy as np
import pandas as pd


def load_prices(path, column):
    frame = pd.read_csv(path, index_col=0)
    frame.index = pd.to_datetime(frame.index, format='%Y-%m-%d', errors='coerce')
    values = frame[column].groupby(level=0).last().sort_index()
    return values[values > 0]


def load_bars(path, minutes):
    with gzip.open(path) as stream:
        rows = np.frombuffer(stream.read(), dtype='<i4').reshape(-1, 7)
    ends = pd.to_datetime(rows[:, 0].astype('int64') + minutes, unit='m',
                          origin='2000-01-01', utc=True)
    bars = pd.Series(rows[:, 4] / 1000, index=ends.tz_convert('Asia/Kathmandu').tz_localize(None))
    if not bars.index.is_monotonic_increasing or not bars.index.is_unique or bars.min() <= 0:
        raise ValueError('Check XAGUSD archive format')
    return bars


def label(offset):
    hour, minute = divmod(offset % 1440, 60)
    return ('D-1 ' if offset < 0 else 'D ') + f'{hour:02}:{minute:02}'


def build(local, fx, bars, offset):
    local = local[local.index.weekday != 5]
    times = local.index + pd.Timedelta(minutes=offset)
    pos = bars.index.get_indexer(times, method='ffill', tolerance=pd.Timedelta('72h'))
    d = local.to_frame('actual')
    d['previous'] = local.shift()
    d['change'] = local.diff()
    d['stamp'] = bars.index[pos]
    d['spot'] = bars.values[pos]
    d.loc[pos < 0, ['stamp','spot']] = [pd.NaT, np.nan]
    # Prior calendar day's FX for a morning prediction. Avoid same-evening FX leakage.
    fx_dates = times.normalize() - pd.Timedelta(days=1)
    d['fx'] = fx.reindex(fx_dates, method='ffill', tolerance=pd.Timedelta('3D')).values
    d['dx'] = (0.375 * d.spot * d.fx).diff()
    gap = local.index.to_series().diff().dt.days
    return d[gap.le(7) & (times <= bars.index[-1])].dropna()


def fit(d):
    slope, intercept = np.polyfit(d.dx, d.change, 1)
    return intercept, slope


def error(d, params):
    a, b = params
    return (d.change - a - b*d.dx).abs()


def compare(local, fx, bars, offsets, validation, test, start):
    frames = {m: build(local, fx, bars, m) for m in offsets}
    common = local.loc[start:'2026-12-11'].index
    for frame in frames.values():
        common = common.intersection(frame.index)
    scores = []
    errors = {}
    for m, frame in frames.items():
        d = frame.loc[common]
        train = d[d.index < validation]
        val = d[(d.index >= validation) & (d.index < test)]
        hold = d[d.index >= test]
        a, b = fit(d[d.index < test])
        e = error(hold, (a,b))
        errors[m] = e
        scores.append([m,label(m),len(hold),error(val,fit(train)).mean(),e.mean(),
                       hold.dx.corr(hold.change),hold.change.abs().mean(),a,b])
    report = pd.DataFrame(scores,columns=['minute','NPT','n','val_mae','mae','r','flat_mae','a','b'])
    return report.set_index('minute'), pd.DataFrame(errors), frames


def weekly_interval(errors, other):
    delta = errors[570] - errors[other]
    weeks = delta.groupby(delta.index.to_period('W-SAT')).agg(['sum','count'])
    rng = np.random.default_rng(20261211)
    draw = rng.integers(0,len(weeks),(5000,len(weeks)))
    means = weeks['sum'].values[draw].sum(axis=1) / weeks['count'].values[draw].sum(axis=1)
    return np.quantile(means,[.025,.975])


def run(folder=Path('research')):
    local = load_prices(folder/'silver.csv','price')
    fx = load_prices(folder/'fx.csv','USD')
    for step, first, last, start, val, test in [
            (15,-720,720,'2018-07','2022-01','2024-01'),
            (5,480,675,'2024-03','2025-01','2026-01')]:
        bars = pd.read_csv(folder/f'close_{step}m.csv.gz',index_col=0,parse_dates=True).iloc[:,0]
        report, errors, frames = compare(local,fx,bars,range(first,last+1,step),val,test,start)
        report.to_csv(folder/f'timing_{step}m.csv')
        print(step,'minute bars. Best pre-10 validation and test by MAE')
        for col in ['val_mae','mae']:
            print(col,label(report.loc[:599,col].idxmin()))
        print('09:30 minus 09:45 MAE, 95% weekly bootstrap interval',weekly_interval(errors,585))
        if step==15:
            rows = frames[570].loc[errors.index].copy()
            rows['predicted'] = rows.previous + report.loc[570,'a'] + report.loc[570,'b']*rows.dx
            rows['abs_error'] = errors[570]
            rows.to_csv(folder/'predictions.csv')
            print(errors[[570,585,615,-120]].groupby(errors.index.year).mean())
            print('09:30 minus prior 22:00 interval',weekly_interval(errors,-120))
            print(rows.tail(2).to_string())


if __name__ == '__main__':
    run()
