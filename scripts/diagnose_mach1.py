"""Read-only live detection check: no prices, no Telegram send, no state."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

import radar


def sample(channel):
    found = {}
    errors = 0
    for query in ('MACH1', 'Mach 1'):
        try:
            parser = radar.Parser()
            parser.feed(radar.fetch('https://t.me/s/' + channel + '?' + urlencode({'q': query})))
            for post in parser.posts:
                model = radar.identify_product(''.join(post['text']))
                if model and model.startswith('MACH1 '):
                    found[post['id']] = model
        except Exception as exc:
            errors += 1
            print(f'{channel}: consulta falhou ({type(exc).__name__})')
    return channel, found, errors


def main():
    total = Counter()
    errors = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        for channel, found, failed in pool.map(sample, radar.CHANNELS):
            errors += failed
            print(f'{channel}: {len(found)} air coolers detectados sem filtro de preço')
            for post_id, model in sorted(found.items()):
                print(f'  {model} — https://t.me/{post_id}')
                total[model] += 1
    print(f'Total detectado: {sum(total.values())}; modelos: {len(total)}; falhas de consulta: {errors}')
    if not total:
        print('Nenhuma amostra real identificada nesta busca; os testes unitários cobrem a classificação.')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
