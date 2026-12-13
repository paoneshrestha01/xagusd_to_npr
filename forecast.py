"""Nepal silver forecast. Standard library only. No network calls during replay."""
import argparse
import csv
import gzip
import io
import json
import os
import re
import struct
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

NPT = ZoneInfo('Asia/Kathmandu')
DAY = timedelta(days=1)
SILVER = 'https://raw.githubusercontent.com/binayabaral/nepal-market-data/main/data/precious-metals/silver.csv'
FX = 'https://raw.githubusercontent.com/zeutonx/NEPSE-Data/main/data/market/forex_wide.csv'
ARCHIVE = 'https://data.forexsb.com/datafeed/data/dukascopy/XAGUSD15.lb.gz'
SPOT = 'https://api.gold-api.com/price/XAG'
INTERCEPT = 0.13162997383901234
SLOPE = 0.9018242679849388


def now():
    return datetime.now(NPT)


def cutoff(day):
    return datetime(day.year, day.month, day.day, 9, 30, tzinfo=NPT)


def get(url, timeout=20):
    with urlopen(Request(url, headers={'User-Agent': 'NepalSilverForecast/1.0'}), timeout=timeout) as response:
        return response.read()


def rates(raw, column):
    result = {}
    for row in csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))):
        try:
            day = date.fromisoformat(row['date' if column == 'USD' else 'published_date'])
            price = float(row[column])
        except (ValueError, TypeError):
            continue
        if 0 < price < 1e6:
            result[day] = price
    return result


def bars(raw):
    epoch = datetime(2000, 1, 1, tzinfo=timezone.utc)
    result = {}
    for minute, _, _, _, close, _, _ in struct.iter_unpack('<7i', gzip.decompress(raw)):
        end = (epoch + timedelta(minutes=minute+15)).astimezone(NPT)
        if 0 < close < 10000000:
            result[end] = close / 1000
    return result


def archive_quote(history, day):
    end = cutoff(day)
    if day.weekday() == 6:
        # Friday's closing bar in UTC falls early Saturday in Kathmandu.
        stamp = max(t for t in history if t <= end)
        if stamp.date() != day-DAY or not 2 <= stamp.hour <= 4:
            raise ValueError('Missing weekend close')
    else:
        stamp = end
    if stamp not in history:
        raise ValueError(f'Missing XAGUSD bar ending {stamp.isoformat()}')
    return stamp, history[stamp]


def live_quote():
    quote = json.loads(get(SPOT, 8))
    stamp = datetime.fromisoformat(quote['updatedAt'].replace('Z', '+00:00'))
    price = float(quote['price'])
    if stamp.tzinfo is None or quote['symbol'] != 'XAG' or quote['currency'] != 'USD' or not 0 < price < 10000:
        raise ValueError('Unexpected XAGUSD quote')
    return stamp.astimezone(NPT), price


def capture(end):
    best = None
    while now() < end:
        seconds = (end-now()).total_seconds()
        if seconds > 40:
            time.sleep(min(30, seconds-40))
            continue
        try:
            stamp, price = live_quote()
            if (end-timedelta(seconds=45) <= stamp <= min(end,now())
                    and (best is None or stamp > best[0])):
                best = stamp,price
        except (OSError, ValueError, KeyError, TypeError):
            print('Live quote unavailable on this attempt')
        time.sleep(max(0,min(4,(end-now()).total_seconds())))
    return best


def estimate(day, local, fx, history, snapshot=None, *, as_of=None):
    previous = max(d for d in local if d < day and d.weekday()!=5)
    if day-previous > 7*DAY:
        raise ValueError('Previous Nepal quote is too old')
    prior_time, prior_spot = archive_quote(history,previous)
    stamp, spot = snapshot or archive_quote(history,day)
    if stamp > (as_of or cutoff(day)) or stamp < prior_time or (as_of is None and stamp == prior_time):
        raise ValueError('Invalid quote timing')
    fx_limit = as_of.date() if as_of else day - DAY
    fx_day = max(d for d in fx if d <= fx_limit)
    prev_fx_day = max(d for d in fx if d < previous)
    if day-fx_day > 4*DAY or previous-prev_fx_day > 4*DAY:
        raise ValueError('USD/NPR history is stale')
    change = INTERCEPT + SLOPE * 0.375 * (spot*fx[fx_day] - prior_spot*fx[prev_fx_day])
    return dict(target=str(day), previous_date=str(previous), previous=local[previous],
                previous_spot=prior_spot, previous_time=prior_time.isoformat(),
                previous_fx=fx[prev_fx_day], previous_fx_date=str(prev_fx_day),
                spot=spot, timestamp=stamp.isoformat(), fx=fx[fx_day], fx_date=str(fx_day),
                source='Gold API live' if snapshot else 'Dukascopy archive',
                prediction=round(local[previous]+change,2), change=round(change,2))


def message(row):
    return (f"**Nepal silver forecast · {row['target']} NPT**\n"
            f"**NPR {row['prediction']:,.0f}/tola** ({row['change']:+,.0f})\n"
            f"Previous · {row['previous_date']} · NPR {row['previous']:,.0f}/tola\n"
            f"XAGUSD · ${row['spot']:.4f}/oz · {row['timestamp']} · {row['source']}\n"
            f"USD/NPR · {row['fx']:.2f} on {row['fx_date']}\n"
            "Estimate for the expected publication. Holiday schedule may vary.")


def manual_update():
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = [pool.submit(get, url, 35) for url in (SILVER, FX, ARCHIVE)]
        local_raw, fx_raw, archive_raw = [job.result() for job in tasks]
    local = rates(local_raw, 'price')
    fx = rates(fx_raw, 'USD')
    history = bars(archive_raw)
    try:
        live = live_quote()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        live = None
    checked = now()
    today = checked.date()
    last = max(d for d in local if d <= today and d.weekday() != 5)
    fx_date = max(d for d in fx if d <= today)
    stamp = max(t for t in history if t <= checked)
    spot = history[stamp]
    source = 'Dukascopy 15m close'
    if live and stamp <= live[0] <= checked:
        stamp, spot = live
        source = 'Gold API update'

    print(f'Checked {checked:%Y-%m-%d %H:%M:%S} NPT')
    print(f'XAGUSD · ${spot:.4f}/oz · {stamp:%Y-%m-%d %H:%M:%S} NPT ({source})')
    print(f'Nepal silver · NPR {local[last]:,.0f}/tola · {last}')
    print(f'USD/NPR · {fx[fx_date]:.2f} · {fx_date}')
    print('Nepal and FX feeds provide dates only.')
    target = last + DAY
    if target.weekday() == 5:
        target += DAY
    if target < today or (target == today and checked.hour >= 12):
        print('Publication status uncertain. Waiting for an updated Nepal rate.')
        return
    if checked - stamp > timedelta(hours=72):
        print('Spot data too old for a forecast.')
        return
    if checked - stamp > timedelta(minutes=15):
        print('Using an older quote. The market may be closed or the feed delayed.')
    try:
        row = estimate(target, local, fx, history, (stamp, spot), as_of=checked)
    except ValueError as error:
        print(f'Estimate unavailable · {error}')
        return
    row.update(source=source, created=checked.isoformat(), mode='manual')
    Path('forecast.json').write_text(json.dumps(row, indent=2))
    print(f"**Provisional estimate for {target} · NPR {row['prediction']:,.0f}/tola ({row['change']:+,.0f})**")
    if target == today and checked >= cutoff(today):
        print('After the scheduled cutoff. Publication may already have occurred.')


def notify(content):
    url = os.environ.get('DISCORD_WEBHOOK_URL','').strip()
    if not re.fullmatch(r'https://discord\.com/api/(?:v[0-9]+/)?webhooks/[0-9]+/[A-Za-z0-9._-]+',url):
        raise ValueError('Set DISCORD_WEBHOOK_URL to a Discord channel webhook URL')
    body = json.dumps({'content':content,'allowed_mentions':{'parse':[]}}).encode()
    headers = {
        'Content-Type': 'application/json',
        'User-Agent': 'DiscordBot (https://github.com/paoneshrestha01/xagusd_to_npr, 1.1)',
    }
    request = Request(url + '?wait=true', data=body, headers=headers)
    for attempt in range(3):
        try:
            with urlopen(request, timeout=15) as response:
                raw = response.read()
                status = response.status
        except HTTPError as error:
            with error:
                status = error.code
                raw = error.read(8192)
        except OSError as error:
            raise RuntimeError(f'Discord network error ({type(error).__name__}). Check the channel before retrying.') from None
        try:
            result = json.loads(raw)
        except ValueError:
            result = {}
        if not isinstance(result, dict):
            result = {}
        if status == 200 and result.get('id'):
            return
        code = result.get('code')
        detail = f'Discord HTTP {status}'
        if isinstance(code, int):
            detail += f' (API code {code})'
        if status == 429 and attempt < 2:
            delay = result.get('retry_after')
            if isinstance(delay, (int, float)) and 0 <= delay <= 60:
                time.sleep(delay + 0.5)
                continue
        hint = {
            400: 'Check the message and channel type. Forum channels require a thread.',
            401: 'Check the Discord webhook token.',
            403: 'Request denied. Check channel access or network filtering.',
            404: 'Check whether the webhook still exists and update DISCORD_WEBHOOK_URL.',
            429: 'Discord rate limit reached.',
        }.get(status, 'Delivery unconfirmed. Check the channel before retrying.')
        if b'1010' in raw and status == 403:
            hint = 'Cloudflare rejected the client signature (1010).'
        raise RuntimeError(f'{detail}. {hint}')


def run():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--replay', action='store_true')
    mode.add_argument('--send', action='store_true')
    mode.add_argument('--prepare', action='store_true')
    mode.add_argument('--manual', action='store_true')
    args = parser.parse_args()
    if args.manual:
        manual_update()
        return
    if args.replay:
        data = json.loads(Path('replay.json').read_text())
        local = {date.fromisoformat(k):v for k,v in data['local'].items()}
        fx = {date.fromisoformat(k):v for k,v in data['fx'].items()}
        history = {datetime.fromisoformat(k):v for k,v in data['history'].items()}
        row = estimate(date(2026,12,11),local,fx,history)
        print('DRY RUN · Published',data['actual'])
        print(message(row))
        return
    day = now().date()
    end = cutoff(day)
    if day.weekday()==5 or not end-timedelta(minutes=25) <= now() < end+timedelta(minutes=28):
        raise RuntimeError('Outside 09:05–09:58 NPT Sunday–Friday. No forecast sent.')
    with ThreadPoolExecutor(max_workers=3) as pool:
        pending = [pool.submit(get,url) for url in (SILVER,FX,ARCHIVE)]
        if day.weekday()==6:
            time.sleep(max(0,(end-now()).total_seconds()))
            snapshot = None
        else:
            snapshot = capture(end)
        local_raw, fx_raw, archive_raw = [job.result() for job in pending]
    local = rates(local_raw,'price')
    fx = rates(fx_raw,'USD')
    history = bars(archive_raw)
    if snapshot is None and day.weekday()!=6 and end not in history:
        history = bars(get(ARCHIVE))
    row = estimate(day,local,fx,history,snapshot)
    if day in local or day in rates(get(SILVER),'price'):
        print(f'Nepal silver for {day} is already published. Forecast skipped.')
        return
    if now() >= end+timedelta(minutes=28):
        raise RuntimeError('Past delivery deadline')
    row['created'] = now().isoformat()
    Path('forecast.json').write_text(json.dumps(row,indent=2))
    print(message(row))
    if args.send:
        notify(message(row))


if __name__ == '__main__':
    run()
