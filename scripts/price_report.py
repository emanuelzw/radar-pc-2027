"""Sample historical public advertisements without sending alerts or changing state."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
import re
from urllib.parse import urlencode

import radar

DAYS = 30
QUERIES = ('MACH1', 'Mach 1', *(f'MACH1 {family}' for family, _ in radar.MACH1_FAMILIES),
           'Wind A60', 'Frosty', 'B60V2', 'B60 V2', 'Iced P50i', 'Vortex Pro', 'Astro P60T',
           'braço articulado', 'suporte articulado', 'F80N', 'F100A', 'G40')


def model_name(item):
    name, _, _, _, body = item
    if name != radar.ARM_NAME:
        return name
    title = radar.product_heading(body)
    for code in ('F80N', 'F80', 'F100A', 'G40'):
        if re.search(r'\b' + code + r'\b', title, re.I):
            return 'Braço ' + code
    return name


def family_name(name):
    for family, _ in radar.MACH1_FAMILIES:
        prefix = 'MACH1 ' + family
        if name == prefix or name.startswith(prefix + ' '):
            return prefix
    return name


def sample(channel, cutoff, fetcher=radar.fetch):
    posts = {}
    errors = 0
    for query in QUERIES:
        before = None
        for _ in range(4 if query in {'Frosty', 'B60V2', 'B60 V2', 'MACH1 Frosty'} else 2):
            params = {'q': query}
            if before is not None:
                params['before'] = before
            try:
                parser = radar.Parser()
                parser.feed(fetcher('https://t.me/s/' + channel + '?' + urlencode(params)))
            except Exception as exc:
                print(f'{channel}: falha na consulta {query!r} ({type(exc).__name__})')
                errors += 1
                break
            ids = []
            for post in parser.posts:
                source, _, number = post['id'].partition('/')
                date = radar.parse_date(post['date'])
                if source.lower() != channel.lower() or not number.isascii() or not number.isdigit() or date is None:
                    continue
                ids.append(int(number))
                if cutoff <= date:
                    posts[post['id'].lower()] = (date, post)
            if not ids or (before is not None and min(ids) >= before):
                break
            before = min(ids)
    rows = []
    recognized = 0
    for date, post in posts.values():
        if radar.identify_product(''.join(post['text'])):
            recognized += 1
        try:
            item = radar.candidate(post)
        except (ValueError, TypeError):
            continue
        if item:
            rows.append((date, item))
    return channel, rows, recognized, errors


def summarize(rows, now):
    """Group model variants and suppress same product/price/coupon within 24h."""
    per_model = defaultdict(list)
    per_family = defaultdict(list)
    seen = {}
    ids = set()
    for date, item in sorted(rows, key=lambda row: row[0]):
        if not now - timedelta(days=DAYS) <= date <= now:
            continue
        name, price, link, pid, body = item
        model = model_name(item)
        key = (family_name(model), price, radar.canonical_link(link),
               tuple(sorted(c.casefold() for c in radar.coupon_codes(body))))
        if pid.lower() in ids or (key in seen and date - seen[key] < timedelta(hours=24)):
            continue
        ids.add(pid.lower())
        seen[key] = date
        record = (date, price, pid)
        per_model[model].append(record)
        per_family[family_name(model)].append(record)

    def stats(groups):
        results = []
        for name, values in groups.items():
            prices = [value[1] for value in values]
            recent = values[-1]
            avg = int((Decimal(sum(prices)) / len(prices)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
            results.append({'name': name, 'n': len(values), 'mean': avg, 'min': min(prices),
                            'max': max(prices), 'last': recent[1], 'date': recent[0].isoformat(),
                            'post': recent[2]})
        return sorted(results, key=lambda record: (-record['n'], record['name']))
    return stats(per_model), stats(per_family)


def main():
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=DAYS)
    rows = []
    recognized = errors = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        for channel, found, detected, failures in pool.map(lambda c: sample(c, cutoff), radar.CHANNELS):
            recognized += detected
            errors += failures
            rows.extend(found)
            print(f'{channel}: {detected} anúncios reconhecidos; {len(found)} com preço e link válidos; {failures} falhas')
    models, families = summarize(rows, now)
    result = {'window_start': cutoff.isoformat(), 'window_end': now.isoformat(),
              'recognized': recognized, 'priced_posts': len(rows), 'errors': errors,
              'models': models, 'families': families}
    print('RADAR_REPORT ' + json.dumps(result, ensure_ascii=False))
    return 0 if models else 1


if __name__ == '__main__':
    raise SystemExit(main())
