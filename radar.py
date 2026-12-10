import hashlib
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

CHANNELS = ['tosemkit', 'PoisonPromos', 'kleitechpromos', 'TalkPC', 'Fraguas84Oficial', 'morcegao_promos']
ARM_PATTERN = r'\b(?:bra[çc]os?|suportes?|f80n?|f100a|g40)\b'
TARGETS = [
    (r'\bwind\s*a60\b', 15000, 'MACH1 Wind A60 ARGB'),
    (ARM_PATTERN, 10000, 'Braço articulado para monitor'),
]
MONEY = r'R\$\s*(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{2}))?(?![\d.,]\d)'
PROMO_PRICE = re.compile(r'\bde\s+' + MONEY + r'\s*(?:\n\s*|[|→–—-]\s*)?por\s+' + MONEY, re.I)
INSTALLMENT = re.compile(r'\b\d+\s*x\s*(?:de\s*)?' + MONEY, re.I)
BANNER = re.compile(r'(?im)^.*\b(?:t[oô]\s+sem\s+kit|tosemkit(?:\.com\.br)?)\b.*$')
USED = re.compile(r'\b(?:usado|seminovo|recondicionado|open box)\b', re.I)
BUNDLE = re.compile(r'\b(?:kit|combo)\s+(?:(?:com|de|c/)\s+)?(?:[2-9]\d*\b|dois\b|duas\b|suportes?\b|bra[çc]os?\b|wind\b|mach\s*1\b)|\b(?:suportes?|bra[çc]os?)\s*\+\s*(?:monitor|suporte|bra[çc]o)\b', re.I)
RETENTION = timedelta(days=7)


def is_arm(body):
    relevant = re.search(r'\bmonitor(?:es)?\b', body, re.I)
    articulated = re.search(r'\b(?:articulad[oa]s?|articula[çc][aã]o|pist[aã]o|g[aá]s|f80n?|f100a|g40)\b', body, re.I)
    # Reject titles aimed at another device, not a TV mention elsewhere in the post.
    headings = [line for line in body.splitlines() if re.search(ARM_PATTERN, line, re.I)]
    title = headings[0] if headings else ''
    wrong_device = re.search(r'\b(?:para|pra|p/)\s+(?:(?:uma?|o|a)\s+)?(?:tv|celular|tablet|microfone|televis[aã]o)\b', title, re.I)
    return bool(headings and relevant and articulated and not wrong_device)


class Parser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.posts = []
        self.post = None
        self.depth = 0
        self.text_depth = 0
        self.anchor = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get('class', '').split()
        if tag == 'div':
            if self.post is None and 'tgme_widget_message' in classes and attrs.get('data-post'):
                self.post = {'id': attrs['data-post'], 'text': [], 'links': [], 'date': ''}
                self.depth = 1
            elif self.post:
                self.depth += 1
                if 'tgme_widget_message_text' in classes:
                    self.text_depth = self.depth
        if not self.post:
            return
        if tag == 'time' and attrs.get('datetime'):
            self.post['date'] = attrs['datetime']
        if not self.text_depth:
            return
        if tag == 'a' and attrs.get('href'):
            self.anchor = (attrs['href'], [])
        if tag == 'br':
            self.post['text'].append('\n')

    def handle_data(self, data):
        if self.post and self.text_depth:
            self.post['text'].append(data)
            if self.anchor:
                self.anchor[1].append(data)

    def handle_endtag(self, tag):
        if not self.post:
            return
        if tag == 'a' and self.anchor:
            href, label = self.anchor
            self.post['links'].append((href, ''.join(label)))
            self.anchor = None
        if tag == 'div':
            if self.depth == self.text_depth:
                self.text_depth = 0
                self.anchor = None
            self.depth -= 1
            if self.depth == 0:
                self.posts.append(self.post)
                self.post = None


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=7) as response:
        return response.read().decode('utf-8', 'replace')


def send(msg):
    try:
        token = os.environ['TELEGRAM_BOT_TOKEN']
        body = urllib.parse.urlencode({
            'chat_id': os.environ['TELEGRAM_CHAT_ID'], 'text': msg,
            'disable_web_page_preview': 'true',
        }).encode()
        with urllib.request.urlopen(
            'https://api.telegram.org/bot' + token + '/sendMessage', data=body, timeout=12,
        ) as response:
            if not json.load(response).get('ok'):
                raise RuntimeError()
    except Exception:
        raise RuntimeError('Falha no envio Telegram') from None


COUPON_PREFIX = re.compile(
    r'(?im)\b(?:c[oó]digo\s+(?:d[eo]\s+)?cupom|cupom)(?:[ \t]*\*{1,2})?[ \t]*(?:[:：=][ \t]*(?:\*{1,2}[ \t]*)?(?:\n[ \t]*)?|[ \t]+)'
)
COUPON_CODE = re.compile(
    r'[\x60\x22\x27*“‘]*([A-Za-z0-9][A-Za-z0-9_-]{2,29})(?![\w/-]|\.[A-Za-z0-9])'
)
COUPON_WORDS = {
    'ativo', 'ativa', 'ativado', 'ative', 'aplique', 'automatico', 'consulte',
    'desconto', 'disponivel', 'especial', 'exclusivo', 'indisponivel',
    'limitado', 'loja', 'nenhum', 'oferta', 'para', 'resgate', 'sem',
    'verifique', 'validade', 'vencido', 'expirado', 'esgotado', 'http', 'https', 'pix',
}


def coupon_codes(body):
    """Read coupon codes advertised in text, without interpreting instructions as codes."""
    codes, seen = [], set()
    for prefix in COUPON_PREFIX.finditer(body):
        lead = body[body.rfind('\n', 0, prefix.start()) + 1:prefix.start()]
        if re.search(r'\b(?:sem|n[aã]o\s+(?:tem|use))\s+(?:o\s+)?$', lead, re.I):
            continue
        candidate = COUPON_CODE.match(body, prefix.end())
        if not candidate:
            continue
        code = candidate.group(1)
        if code.casefold() in COUPON_WORDS or not any(char.isalpha() for char in code):
            continue
        tail = body[candidate.end():].partition('\n')[0]
        if not (code.isupper() or any(char.isdigit() for char in code)
                or re.fullmatch(r'[ \t\x60\x22\x27*”’.,;!?)]*', tail)):
            continue
        if code.casefold() not in seen:
            codes.append(code)
            seen.add(code.casefold())
        if len(codes) == 5:
            break
    return codes


def coupon_line(body):
    codes = coupon_codes(body)
    if codes:
        return '🎟 Cupom anunciado: ' + ', '.join(codes)
    if re.search(r'\b(?:ative|resgate|clique para ativar)\s+(?:o\s+)?cupom\b', body, re.I):
        return '🎟 Cupom sem código no post; veja como ativar no anúncio original.'
    return None


def format_alert(name, price, link, post_id, body, test=False):
    amount = f'{price // 100:,}'.replace(',', '.') + f',{price % 100:02d}'
    brace = name.startswith('Braço')
    prefix = '🧪 TESTE DE OFERTA' if test else '🚨 OFERTA ENCONTRADA'
    if brace and price < 8000:
        prefix = ('🧪 TESTE • ' if test else '🔥 ') + 'OFERTA ESPECIAL — ABAIXO DE R$ 80'
    lines = [prefix, '', name, f'💰 R$ {amount}']
    if brace:
        lines.append('Anúncio: ' + ' '.join(body.split())[:220])
    coupon = coupon_line(body)
    if coupon:
        lines.append(coupon)
    lines.extend(['', '🛒 ' + link, '📢 https://t.me/' + post_id, '',
                  'Preço e estoque não verificados na loja.'])
    return '\n'.join(lines)


def cents(reais, centavos):
    return int(reais.replace('.', '')) * 100 + int(centavos or '0')


def extract_price(body):
    body = INSTALLMENT.sub('', body)
    promos = list(PROMO_PRICE.finditer(body))
    values = {cents(*match.groups()) for match in re.finditer(MONEY, body)}
    if promos:
        promo_values = {cents(*match.groups()[2:]) for match in promos}
        old_values = {cents(*match.groups()[:2]) for match in promos}
        if len(promo_values) == 1 and values <= promo_values | old_values:
            price = next(iter(promo_values))
            return price if old_values and price < min(old_values) else None
        return None
    return next(iter(values)) if len(values) == 1 else None


def check_product(body):
    # Strip only a banner/credit, not an actual product line mentioning the source.
    body = '\n'.join(
        line for line in body.splitlines()
        if not (BANNER.search(line) and not re.search(ARM_PATTERN + r'|\bwind\b|R\$', line, re.I))
    )
    return body if not (USED.search(body) or BUNDLE.search(body)) else None


def canonical_link(link):
    parts = urllib.parse.urlsplit(link)
    host = (parts.hostname or '').lower()
    if host.startswith('www.'):
        host = host[4:]
    safe_affiliate_keys = {
        'tag', 'ascsubtag', 'linkcode', 'creative', 'creativeasin',
        'gclid', 'fbclid', 'msclkid', 'affid', 'affiliate_id',
    }
    query = [(key, value) for key, value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
             if not key.lower().startswith('utm_') and key.lower() not in safe_affiliate_keys]
    amazon = re.search(r'/(?:dp|gp/product)/([A-Z0-9]{10})(?:/|$)', parts.path, re.I)
    if host in {'amazon.com.br', 'amazon.com'} and amazon:
        return host + '/dp/' + amazon.group(1).upper()
    return urllib.parse.urlunsplit(('', host, parts.path.rstrip('/'), urllib.parse.urlencode(sorted(query)), ''))


def choose_link(links):
    candidates = {}
    for href, label in links:
        try:
            parts = urllib.parse.urlsplit(href)
            host = parts.hostname or ''
        except ValueError:
            continue
        if (parts.scheme != 'https' or not host or parts.username or parts.password
                or any(host == domain or host.endswith('.' + domain)
                       for domain in ('t.me', 'telegram.me', 'tosemkit.com.br'))):
            continue
        if re.search(r'\b(?:grupo|canal|cupom|regulamento|lista de ofertas)\b', label, re.I):
            continue
        product_path = re.search(r'/(?:dp/|gp/product/|produto/|product/|p/|MLB[-\d]|i\.\d+\.\d+)', parts.path, re.I)
        action = re.search(r'\b(?:comprar|ver oferta|pegar oferta|link da oferta)\b', label, re.I)
        score = 2 * bool(product_path) + bool(action)
        key = canonical_link(href)
        if key not in candidates or score > candidates[key][0]:
            candidates[key] = (score, href)
    if not candidates:
        return None
    ordered = sorted(candidates.values(), reverse=True)
    if len(ordered) > 1 and ordered[0][0] == ordered[1][0]:
        return None  # Better no alert than an unrelated checkout link.
    return ordered[0][1]


def parse_date(value):
    try:
        date = datetime.fromisoformat(value)
        return date if date.tzinfo is not None else None
    except (ValueError, TypeError):
        return None


def collect_posts(channel, cutoff, *, fetcher=fetch, max_pages=6):
    posts = {}
    before = None
    warning = None
    for page in range(max_pages):
        url = 'https://t.me/s/' + channel + (f'?before={before}' if before else '')
        try:
            parser = Parser()
            parser.feed(fetcher(url))
        except Exception as exc:
            warning = f'falha de leitura na página {page + 1} ({type(exc).__name__})'
            break
        ids, dates = [], []
        for post in parser.posts:
            name, slash, number = post['id'].partition('/')
            date = parse_date(post['date'])
            if not slash or not number.isascii() or not number.isdigit() or name.lower() != channel.lower() or date is None:
                continue
            ids.append(int(number))
            dates.append(date)
            if date >= cutoff:
                posts[post['id']] = (date, post)
        if not ids:
            warning = f'página {page + 1} sem publicações válidas'
            break
        if min(dates) <= cutoff:
            break
        if before is not None and min(ids) >= before:
            warning = 'paginação não avançou'
            break
        before = min(ids)
    else:
        warning = f'limite de {max_pages} páginas antes de cobrir o período'
    if not warning and posts and not any("".join(post["text"]).strip() for _, post in posts.values()):
        warning = "publicações recentes sem texto legível"
    return posts, warning


def offer(post):
    body = check_product(''.join(post['text']))
    if not body:
        return None
    price = extract_price(body)
    if price is None or price <= 0:
        return None
    link = choose_link(post['links'])
    if not link:
        return None
    for pattern, limit, name in TARGETS:
        if price > limit:
            continue
        if name.startswith('Braço'):
            match = is_arm(body)
        else:
            match = all(re.search(rule, body, re.I) for rule in (pattern, r'mach\s*1', r'\bargb\b'))
        if match:
            return (name, price, link, post['id'], body)
    return None


def digest(*parts):
    return hashlib.sha256('|'.join(map(str, parts)).encode()).hexdigest()


def load_state(path, now):
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if isinstance(data, list):  # Preserve the old hash format during migration.
        return {'legacy:' + key: now.isoformat() for key in data}
    if not isinstance(data, dict) or any(parse_date(value) is None for value in data.values()):
        raise ValueError('Formato inválido em seen.json')
    return {key: value for key, value in data.items() if parse_date(value) >= now - RETENTION}


def save_state(path, state):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(state, sort_keys=True) + '\n')
    temp.replace(path)


def run(*, channels=CHANNELS, state_path=Path('seen.json'), now=None,
        since=None, fetcher=fetch, sender=send, log=print):
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=24)
    if since and since <= now:
        cutoff = max(cutoff, since - timedelta(minutes=15))
    state = load_state(state_path, now)
    failures = sent = 0
    rows = []
    for channel in channels:
        posts, warning = collect_posts(channel, cutoff, fetcher=fetcher)
        log(f'{channel}: {len(posts)} posts' + (f'; AVISO: {warning}' if warning else ''))
        rows.extend(posts.values())
        failures += bool(warning)
    for date, post in sorted(rows, key=lambda row: row[0]):
        if date > now + timedelta(minutes=5):
            continue
        item = offer(post)
        if item is None:
            continue
        name, price, link, post_id, body = item
        product_key = 'product:' + digest(name, price, canonical_link(link))
        post_key = 'post:' + digest(post_id, name, price)
        legacy_key = 'legacy:' + hashlib.sha256((name + str(price) + link).encode()).hexdigest()
        if (post_key in state or legacy_key in state or
                (product_key in state and parse_date(state[product_key]) > now - timedelta(hours=24))):
            continue
        try:
            sender(format_alert(name, price, link, post_id, body))
        except Exception:
            failures += 1
            log(f'AVISO: falha no envio do post {post_id}')
            continue
        state[product_key] = state[post_key] = now.isoformat()
        save_state(state_path, state)
        sent += 1
    return failures, sent


def main():
    summary_path = os.environ.get('GITHUB_STEP_SUMMARY')
    lines = ['### Cobertura do Radar PC', f'- Início UTC: {datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}']
    def log(message):
        print(message)
        lines.append('- ' + message)
    try:
        failures, sent = run(since=parse_date(os.environ.get('RADAR_SCAN_SINCE')), log=log)
        log(f'Alertas enviados: {sent}; falhas de leitura/envio: {failures}')
    finally:
        if summary_path:
            with open(summary_path, 'a', encoding='utf-8') as file:
                file.write('\n'.join(lines) + '\n')
    return int(bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())
