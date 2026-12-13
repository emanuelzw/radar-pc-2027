from concurrent.futures import ThreadPoolExecutor
import hashlib
import ipaddress
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

CHANNELS = ['tosemkit', 'PoisonPromos', 'kleitechpromos', 'TalkPC', 'Fraguas84Oficial', 'morcegao_promos']
ARM_PATTERN = r'\b(?:bra[çc]os?|suportes?|f80n?|f100a|g40)\b'
ARM_NAME = 'Braço articulado para monitor'
ARM_LIMIT = 10000
MACH1_LIMIT = 15000
MACH1_BRAND = re.compile(r'\bmach[ \t-]*(?:1|one)\b', re.I)
AIR_COOLER_TYPE = re.compile(r'\b(?:air[ \t-]*cooler|cooler\s+[aà]\s+ar|cooler\s+(?:de\s+)?torre)\b', re.I)
# Families advertised by MACH1 and its Brazilian retailers; the generic rule
# also recognizes new models explicitly described as an air cooler.
MACH1_FAMILIES = (
    ('Wind', r'wind'), ('Echo', r'echo'), ('Boreal', r'boreal'),
    ('Frosty', r'frosty'), ('Iced', r'iced'), ('Storm', r'storm'),
    ('Typhoon', r'typhoon'), ('Vortex Pro', r'vortex(?:\s+pro)?'),
    ('Artic', r'arctic|artic'), ('Astro', r'astro'),
)
MACH1_SKUS = (
    ('Typhoon', r'a60[ _-]*h[ _-]*argb'),
    ('Wind', r'a60[ _-]*argb'),
    ('Echo', r'p50i(?:[ _-]+(?:wh|bk))?[ _-]*dig'),
    ('Iced', r'p50i[ _-]*bk[ _-]*v2'),
    ('Vortex Pro', r'b60t'),
    ('Frosty', r'b60[ _-]*v2'),
    ('Artic', r'b60[ _-]*dig|a40'),
    ('Astro', r'p60t[ _-]*dig'),
    ('Boreal', r'b40s|b50[ _-]*argb'),
)
WATER_COOLER = re.compile(r'\b(?:water[ \t-]*cooler|cooler\s+l[ií]quido|aio|radiador)\b', re.I)
COOLER_ACCESSORY = re.compile(
    r'\b(?:ventoinhas?|fans?|pe[çc]as?|adaptadores?|suportes?|pastas?\s+t[eé]rmicas?|'
    r'parafusos?|cabos?|controladoras?)\s+(?:para|do|da|de)\b', re.I)
OTHER_PRODUCT = re.compile(
    r'^\W*(?:mach[ \t-]*(?:1|one)\s+)?(?:ventoinhas?|fans?|kit|combo|pasta\s+t[eé]rmica|'
    r'adaptador|suporte|gabinete|fonte|ssd|mem[oó]ria|placa)\b', re.I)
MONEY = r'R\$[ \t]*(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{2}))?(?!\d|[.,]\d)'
PROMO_PRICE = re.compile(r'\bde\s+' + MONEY + r'\s*(?:\n\s*|[|→–—-]\s*)?por\s+' + MONEY, re.I)
INSTALLMENT = re.compile(r'\b\d+\s*x\s*(?:de\s*)?' + MONEY, re.I)
PRICE_CONDITION = re.compile(r'\b(?:a partir de|at[eé]|economize|desconto de|cashback de|frete de)\s*' + MONEY, re.I)
NON_PRICE_LINE = re.compile(r'^\W*(?:(?:valor (?:do|de) )?(?:frete|cashback|desconto|cupom|economia)|economize)\b', re.I)
BANNER = re.compile(r'(?im)^.*\b(?:t[oô]\s+sem\s+kit|tosemkit(?:\.com\.br)?)\b.*$')
USED = re.compile(r'\b(?:usado|seminovo|recondicionado|open box)\b', re.I)
BUNDLE = re.compile(r'\b(?:kit|combo)\s+(?:(?:com|de|c/)\s+)?(?:[2-9]\d*\b|dois\b|duas\b|suportes?\b|bra[çc]os?\b|wind\b|mach\s*1\b)|\b(?:suportes?|bra[çc]os?)\s*\+\s*(?:monitor|suporte|bra[çc]o)\b', re.I)
RETENTION = timedelta(days=7)


def product_heading(body):
    """Use the first substantive product line, not footer recommendations."""
    for line in body.splitlines():
        line = line.strip()
        if not re.search(r'[A-Za-zÀ-ÿ]{3}', line):
            continue
        if (BANNER.search(line) and not re.search(ARM_PATTERN + r'|\bwind\b|\bmach[ \t-]*(?:1|one)\b', line, re.I)) or re.match(
                r'^\W*(?:oferta(?: rel[aâ]mpago)?|promo(?:[çc][aã]o)?|alerta|imperd[ií]vel|achado|ofert[aã]o)\W*$', line, re.I):
            continue
        return line
    return ''


def is_arm(body):
    title = product_heading(body)
    relevant = re.search(r'\bmonitor(?:es)?\b', title, re.I)
    articulated = re.search(r'\b(?:articulad[oa]s?|articula[çc][aã]o|pist[aã]o|g[aá]s|f80n?|f100a|g40)\b', title, re.I)
    wrong_device = re.search(r'\b(?:para|pra|p/)\s+(?:(?:uma?|o|a)\s+)?(?:tv|celular|tablet|microfone|televis[aã]o)\b', title, re.I)
    accessory = re.search(r'\b(?:adaptador|parafusos?|base|pe[çc]a|hastes?)\s+(?:para|de|do)\b', title, re.I)
    monitor_with_arm = re.search(r'\bmonitor(?:es)?\b.*\b(?:com|acompanha)\s+(?:um\s+)?(?:suporte|bra[çc]o)\b', title, re.I)
    return bool(re.search(ARM_PATTERN, title, re.I) and relevant and articulated
                and not (wrong_device or accessory or monitor_with_arm
                         or re.match(r'^\W*monitor(?:es)?\b', title, re.I)))



def mach1_air_cooler(body):
    """Identify the product independently of price, link or coupon."""
    title = unicodedata.normalize('NFKC', product_heading(body))
    if (not MACH1_BRAND.search(title) or WATER_COOLER.search(title)
            or COOLER_ACCESSORY.search(title) or OTHER_PRODUCT.search(title)):
        return None
    explicit = AIR_COOLER_TYPE.search(title)
    if not explicit and re.search(r'\b(?:gabinete|ssd|fonte|ventoinhas?|fans?|pasta\s+t[eé]rmica)\b', title, re.I):
        return None
    # Known family/SKU in the heading or explicitly an air cooler of the brand.
    for family, pattern in (*MACH1_FAMILIES, *MACH1_SKUS):
        if not re.search(r'\b(?:' + pattern + r')\b', title, re.I):
            continue
        if family == 'Wind' and re.search(r'\ba60\b', title, re.I) and re.search(r'\bargb\b', title, re.I):
            return 'MACH1 Wind A60 ARGB'  # preserve the earlier identity
        name = 'MACH1 ' + family
        if re.search(r'\bdigital\b|\bdig\b', title, re.I):
            name += ' Digital'
        if re.search(r'\bargb\b', title, re.I):
            name += ' ARGB'
        return name
    if explicit:
        return 'MACH1 Air Cooler'
    return None


def identify_product(body):
    body = check_product(body)
    if not body:
        return None
    return mach1_air_cooler(body) or (ARM_NAME if is_arm(body) else None)


def price_limit(name):
    return ARM_LIMIT if name == ARM_NAME else MACH1_LIMIT



def cooler_tdp(name, body):
    """Return known advertised rating; ambiguous models are not assumed eligible."""
    title = unicodedata.normalize('NFKC', product_heading(body))
    if name.startswith('MACH1 Boreal'):
        if re.search(r'\bb50\b', title, re.I) and not re.search(r'\bb40s?\b', title, re.I):
            return 235
        if re.search(r'\bb40s\b', title, re.I):
            return 200
        if re.search(r'\bb40\b', title, re.I):
            return 220
        return None
    if name.startswith('MACH1 Artic'):
        if re.search(r'\ba40\b', title, re.I):
            return 200
        if re.search(r'\bb60\b', title, re.I) or ' Digital' in name:
            return 245
        return None
    for family, tdp in (
        ('Wind', 250), ('Typhoon', 250), ('Frosty', 245),
        ('Echo', 235), ('Iced', 235), ('Vortex Pro', 260),
        ('Astro', 260), ('Storm', 220),
    ):
        if name == 'MACH1 ' + family or name.startswith('MACH1 ' + family + ' '):
            return tdp
    return None


def alert_eligible(item):
    name, price, _, _, body = item
    if price > price_limit(name):
        return False
    if name == ARM_NAME:
        return True
    tdp = cooler_tdp(name, body)
    return tdp is not None and tdp >= 235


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
        if tag in ('s', 'del', 'strike'):
            self.post['text'].append('~~')

    def handle_data(self, data):
        if self.post and self.text_depth:
            self.post['text'].append(data)
            if self.anchor:
                self.anchor[1].append(data)

    def handle_endtag(self, tag):
        if not self.post:
            return
        if self.text_depth and tag in ('s', 'del', 'strike'):
            self.post['text'].append('~~')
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


def fetch(url, *, attempts=3, sleeper=time.sleep):
    """Retry transient reads only. Never retry a potentially delivered Telegram send."""
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=7) as response:
                content = response.read(2_000_001)
                if len(content) > 2_000_000:
                    raise ValueError('Página maior que o limite')
                return content.decode('utf-8', 'replace')
        except urllib.error.HTTPError as exc:
            if exc.code not in {408, 429, 500, 502, 503, 504} or attempt == attempts - 1:
                raise
            retry_after = exc.headers.get('Retry-After', '') if exc.headers else ''
            delay = min(10, int(retry_after)) if retry_after.isdecimal() else 2 ** attempt
        except (urllib.error.URLError, TimeoutError):
            if attempt == attempts - 1:
                raise
            delay = 2 ** attempt
        sleeper(delay)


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
    r'(?im)\b(?:c[oó]digo\s+(?:d[eo]\s+)?cupom|cupom(?:\s+de\s+desconto)?|(?:use|aplique|digite)\s+o\s+c[oó]digo)(?:[ \t]*\*{1,2})?[ \t]*(?:[:：=][ \t]*(?:\*{1,2}[ \t]*)?(?:\n[ \t]*)?|[ \t]+)'
)
COUPON_CODE = re.compile(
    r'[\x60\x22\x27*“‘]*([A-Za-z0-9][A-Za-z0-9_-]{2,29})(?![\w/-]|\.[A-Za-z0-9])'
)
COUPON_WORDS = {
    'ativo', 'ativa', 'ativado', 'ative', 'aplique', 'automatico', 'consulte',
    'desconto', 'disponivel', 'especial', 'exclusivo', 'indisponivel',
    'limitado', 'loja', 'nenhum', 'oferta', 'para', 'resgate', 'sem',
    'verifique', 'validade', 'vencido', 'expirado', 'esgotado', 'http', 'https', 'pix',
    'abaixo', 'acima', 'aqui', 'agora', 'app', 'auto', 'automaticamente', 'carrinho',
    'clique', 'codigo', 'disponiveis', 'necessario', 'novo', 'selecione', 'utilize', 'valido', 'valida',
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
        tail = body[candidate.end():].partition('\n')[0]
        if re.search(r'\b(?:expirad[oa]|esgotad[oa]|vencid[oa]|inv[aá]lid[oa])\b', tail, re.I):
            continue
        if code.casefold() in COUPON_WORDS or not any(char.isalpha() for char in code):
            continue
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
    if re.search(r'\b(?:ative|resgate|clique para ativar|aplique|selecione)\s+(?:o\s+)?cupom\b|\bcupom\s+autom[aá]tico\b', body, re.I):
        return '🎟 Cupom sem código no post; veja como ativar no anúncio original.'
    return None


def format_alert(name, price, link, post_id, body, test=False):
    amount = f'{price // 100:,}'.replace(',', '.') + f',{price % 100:02d}'
    brace = name.startswith('Braço')
    prefix = '🧪 TESTE DE OFERTA' if test else '🚨 OFERTA ENCONTRADA'
    if name.startswith('MACH1 Frosty'):
        prefix = ('🧪 TESTE • ' if test else '🎯 ') + 'FOCO PRINCIPAL — MACH1 FROSTY'
    elif name.startswith('MACH1 Boreal'):
        prefix = ('🧪 TESTE • ' if test else '⭐ ') + 'MACH1 BOREAL — LINHA MAIS RECORRENTE NA AMOSTRA'
    if brace and price < 8000:
        prefix = ('🧪 TESTE • ' if test else '🔥 ') + 'OFERTA ESPECIAL — ABAIXO DE R$ 80'
    lines = [prefix, '', name, f'💰 R$ {amount}']
    if body:
        lines.append('Anúncio: ' + ' '.join(body.split())[:220])
    coupon = coupon_line(body)
    if coupon:
        lines.append(coupon + ' (não validado na loja)')
    lines.extend(['', '🛒 ' + link, '📢 https://t.me/' + post_id, '',
                  'Preço e estoque não verificados na loja.'])
    return '\n'.join(lines)


def cents(reais, centavos):
    return int(reais.replace('.', '')) * 100 + int(centavos or '0')


def extract_price(body):
    # Ignore only explicit ancillary amounts, not other possible product prices.
    body = unicodedata.normalize('NFKC', body).replace('**', '')
    body = re.sub(r'~~[^~]*~~', '', body)
    body = INSTALLMENT.sub('', body)
    body = re.sub(MONEY + r'\s+(?:de\s+)?(?:desconto|cashback|de cashback|de frete)\b', '', body, flags=re.I)
    lines = []
    for line in body.splitlines():
        if NON_PRICE_LINE.search(line):
            # A coupon line can contain an explicit final price; keep that part.
            final = re.search(r'\b(?:por|fica|pre[çc]o final)\s*[:=]?\s*' + MONEY, line, re.I)
            if final:
                lines.append(final.group(0))
            continue
        lines.append(line)
    body = '\n'.join(lines)
    if PRICE_CONDITION.search(body):
        # A range/starting price is not a confirmed advertised total.
        if re.search(r'\b(?:a partir de|at[eé])\s*' + MONEY, body, re.I):
            return None
        body = PRICE_CONDITION.sub('', body)
    promos = list(PROMO_PRICE.finditer(body))
    values = {cents(*match.groups()) for match in re.finditer(MONEY, body)}
    if promos:
        promo_values = {cents(*match.groups()[2:]) for match in promos}
        old_values = {cents(*match.groups()[:2]) for match in promos}
        if len(promo_values) == 1 and values <= promo_values | old_values:
            price = next(iter(promo_values))
            return price if old_values and price < min(old_values) else None
        return None
    # An old/list price on its own must not generate an alert.
    if re.search(r'\b(?:de|era|pre[çc]o original)\s*[:=]?\s*' + MONEY, body, re.I) and not re.search(
            r'\b(?:por|[àa] vista|pre[çc]o final)\b', body, re.I):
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
        # Explicit seller/offer parameters distinguish legitimate offers of the
        # same ASIN. Ordinary affiliate and navigation parameters do not.
        selectors = {'smid', 'seller', 'sellerid', 'merchant', 'm', 'offerlistingid'}
        identity_query = sorted((key.lower(), value) for key, value in query
                                if key.lower() in selectors)
        suffix = '?' + urllib.parse.urlencode(identity_query) if identity_query else ''
        return host + '/dp/' + amazon.group(1).upper() + suffix
    return urllib.parse.urlunsplit(('', host, parts.path.rstrip('/'), urllib.parse.urlencode(sorted(query)), ''))



def stable_product_identity(link):
    """Strong store product identifiers; never infer identity from short URLs."""
    canonical = canonical_link(link)
    if re.match(r'^amazon\.com(?:\.br)?/dp/[A-Z0-9]{10}(?:\?|$)', canonical):
        return canonical
    parts = urllib.parse.urlsplit(canonical)
    if parts.hostname == 'kabum.com.br':
        match = re.match(r'^/produto/(\d+)(?:/|$)', parts.path)
        if match:
            return urllib.parse.urlunsplit(('', parts.netloc, '/produto/' + match.group(1), parts.query, ''))
    return None


def choose_link(links):
    candidates = {}
    for href, label in links:
        try:
            parts = urllib.parse.urlsplit(href)
            host = parts.hostname or ''
        except ValueError:
            continue
        try:
            ipaddress.ip_address(host)
            continue
        except ValueError:
            pass
        if (parts.scheme != 'https' or not host or '.' not in host or len(href) > 2000
                or parts.username or parts.password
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


def collect_posts(channel, cutoff, *, fetcher=fetch, max_pages=64):
    posts = {}
    before = None
    warning = None
    deadline = time.monotonic() + 150
    for page in range(max_pages):
        if time.monotonic() >= deadline:
            warning = 'tempo máximo de leitura por canal atingido'
            break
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


def candidate(post):
    body = check_product(''.join(post['text']))
    if not body:
        return None
    name = identify_product(body)
    if not name:
        return None
    price = extract_price(body)
    if price is None or price <= 0:
        return None
    link = choose_link(post['links'])
    if not link:
        return None
    return (name, price, link, post['id'], body)


def offer(post):
    item = candidate(post)
    if item and alert_eligible(item):
        return item
    return None


def digest(*parts):
    return hashlib.sha256('|'.join(map(str, parts)).encode()).hexdigest()


HISTORY_RETENTION = timedelta(days=30)
MAX_PRODUCTS = 300
MAX_POINTS = 30
MAX_SEEN = 10000
OVERLAP = timedelta(minutes=15)
SCAN_WINDOW = timedelta(hours=24)


def load_state(path, now):
    data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    if isinstance(data, list):
        if not all(isinstance(key, str) for key in data):
            raise ValueError('Formato inválido em seen.json')
        data = {'legacy:' + key: now.isoformat() for key in data}
    if not isinstance(data, dict):
        raise ValueError('Formato inválido em seen.json')
    if 'version' not in data:
        data = {'version': 2, 'seen': data, 'channels': {}, 'prices': {}}
    if data.get('version') != 2 or any(not isinstance(data.get(key), dict)
                                       for key in ('seen', 'channels', 'prices')):
        raise ValueError('Formato inválido em seen.json')
    for key in ('seen', 'channels'):
        if any(parse_date(value) is None for value in data[key].values()):
            raise ValueError('Data inválida em seen.json')
    for record in data['prices'].values():
        if (not isinstance(record, dict) or not isinstance(record.get('name'), str)
                or not isinstance(record.get('points'), list)
                or any(not isinstance(point, list) or len(point) != 2
                       or parse_date(point[0]) is None
                       or type(point[1]) is not int or point[1] <= 0
                       for point in record['points'])):
            raise ValueError('Histórico de preços inválido')
    prune_state(data, now)
    return data


def prune_state(state, now):
    seen = {key: value for key, value in state['seen'].items()
            if now - RETENTION <= parse_date(value) <= now}
    state['seen'] = dict(sorted(seen.items(), key=lambda row: parse_date(row[1]))[-MAX_SEEN:])
    prices = {}
    for key, record in state['prices'].items():
        points = sorted((point for point in record['points']
                         if now - HISTORY_RETENTION <= parse_date(point[0]) <= now),
                        key=lambda point: parse_date(point[0]))[-MAX_POINTS:]
        if points:
            prices[key] = {'name': record['name'], 'points': points}
    state['prices'] = dict(sorted(prices.items(),
                                  key=lambda row: parse_date(row[1]['points'][-1][0]))[-MAX_PRODUCTS:])


def record_price(state, item, date):
    name, price, link, _, _ = item
    key = digest(name, canonical_link(link))
    record = state['prices'].setdefault(key, {'name': name, 'points': []})
    points = record['points']
    if points and date <= parse_date(points[-1][0]):
        return
    if points and price == points[-1][1] and date.date() == parse_date(points[-1][0]).date():
        return
    points.append([date.isoformat(), price])
    del points[:-MAX_POINTS]


def save_state(path, state):
    temp = path.with_suffix('.tmp')
    with temp.open('w', encoding='utf-8') as stream:
        json.dump(state, stream, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)


def run(*, channels=CHANNELS, state_path=Path('seen.json'), now=None,
        since=None, fetcher=fetch, sender=send, log=print):
    now = now or datetime.now(timezone.utc)
    state = load_state(state_path, now)
    seen = state['seen']
    failures = sent = duplicates = 0
    rows = []
    healthy = {}
    channels = list(dict.fromkeys(channels))

    def scan(channel):
        last = parse_date(state['channels'].get(channel)) or since
        cutoff = now - SCAN_WINDOW
        gap = bool(last and last < cutoff)
        if last and last <= now:
            cutoff = max(cutoff, last - OVERLAP)
        posts, warning = collect_posts(channel, cutoff, fetcher=fetcher)
        return channel, posts, warning, gap

    # Independent channels, bounded parallelism and retries; processing/sending remains serial.
    with ThreadPoolExecutor(max_workers=3) as pool:
        for channel, posts, warning, gap in pool.map(scan, channels):
            log(f'{channel}: {len(posts)} posts' + (f'; AVISO: {warning}' if warning else '')
                + ('; AVISO: lacuna superior a 24h, recuperação limitada' if gap else ''))
            healthy[channel] = not warning
            failures += bool(warning) + bool(gap)
            rows.extend((date, post, channel) for date, post in posts.values())

    for date, post, channel in sorted(rows, key=lambda row: row[0]):
        if date > now:
            continue
        try:
            item = candidate(post)
        except (ValueError, TypeError) as exc:
            failures += 1
            healthy[channel] = False
            log(f'AVISO: anúncio inválido ({type(exc).__name__}) em {post["id"]}')
            continue
        if item is None:
            continue
        record_price(state, item, date)
        name, price, link, post_id, body = item
        if not alert_eligible(item):
            continue
        # Preserve compatibility with previously saved deduplication hashes.
        codes = tuple(sorted(code.casefold() for code in coupon_codes(body)))
        signature = (','.join(codes) if codes else 'no-coupon',)
        product_key = 'product:' + digest(name, price, canonical_link(link), *signature)
        post_key = 'post:' + digest(post_id.lower(), name, price, *signature)
        identity = stable_product_identity(link)
        sku_key = 'sku:' + digest(identity, price, *signature) if identity else None
        old_post_key = 'post:' + digest(post_id, name, price)
        old_product_key = 'product:' + digest(name, price, canonical_link(link))
        legacy_key = 'legacy:' + hashlib.sha256((name + str(price) + link).encode()).hexdigest()
        if (post_key in seen or old_post_key in seen or legacy_key in seen or
                any(key in seen and parse_date(seen[key]) > now - timedelta(hours=24)
                    for key in (product_key, old_product_key, sku_key))):
            duplicates += 1
            continue
        try:
            sender(format_alert(name, price, link, post_id, body))
        except Exception:
            failures += 1
            healthy[channel] = False
            log(f'AVISO: falha no envio do post {post_id}')
            continue
        seen[product_key] = seen[post_key] = now.isoformat()
        if sku_key:
            seen[sku_key] = now.isoformat()
        save_state(state_path, state)
        sent += 1

    for channel, ok in healthy.items():
        if not ok:
            continue
        last = parse_date(state['channels'].get(channel))
        # Checkpoints at 15-minute granularity avoid commits on every empty round.
        if not last or last > now or now - last >= OVERLAP:
            state['channels'][channel] = now.isoformat()
    prune_state(state, now)
    if state_path.exists() or channels:
        save_state(state_path, state)
    log(f'Duplicatas bloqueadas nesta rodada: {duplicates}')
    return failures, sent


def main():
    summary_path = os.environ.get('GITHUB_STEP_SUMMARY')
    lines = ['### Cobertura do Radar PC', f'- Início UTC: {datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}']
    def log(message):
        print(message)
        lines.append('- ' + message)
    try:
        if not all(os.environ.get(key) for key in ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID')):
            log('ERRO: credenciais Telegram ausentes')
            return 1
        failures, sent = run(since=parse_date(os.environ.get('RADAR_SCAN_SINCE')), log=log)
        log(f'Alertas enviados: {sent}; falhas de leitura/envio: {failures}')
    finally:
        if summary_path:
            with open(summary_path, 'a', encoding='utf-8') as file:
                file.write('\n'.join(lines) + '\n')
    return int(bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())
