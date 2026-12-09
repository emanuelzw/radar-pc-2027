import os, re, json, hashlib, urllib.request, urllib.parse
from html.parser import HTMLParser
from datetime import datetime, timezone, timedelta
from pathlib import Path
from decimal import Decimal
from urllib.parse import urlsplit

CHANNELS = ['tosemkit','PoisonPromos','kleitechpromos','TalkPC']
TARGETS = [(r'\b14600\s*[- ]?k\b',120000,'Intel Core i5-14600K'),(r'\b14600\s*[- ]?kf\b',120000,'Intel Core i5-14600KF'),(r'\bwind\s*a60\b',15000,'MACH1 Wind A60 ARGB')]
class Parser(HTMLParser):
    def __init__(self):
        super().__init__(); self.posts=[]; self.post=None; self.depth=0
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag=='div':
            if 'tgme_widget_message' in a.get('class','').split() and a.get('data-post'):
                self.post={'id':a['data-post'],'text':[],'links':[],'date':''}; self.depth=1
            elif self.post: self.depth+=1
        if self.post:
            if tag=='a' and a.get('href'): self.post['links'].append(a['href'])
            if tag=='time': self.post['date']=a.get('datetime','')
            if tag=='br': self.post['text'].append('\n')
    def handle_endtag(self,tag):
        if tag=='div' and self.post:
            self.depth-=1
            if self.depth==0: self.posts.append(self.post); self.post=None
    def handle_data(self,data):
        if self.post: self.post['text'].append(data)
def fetch(url):
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'})
    with urllib.request.urlopen(req,timeout=20) as r: return r.read().decode('utf-8','replace')
def send(msg):
    data=urllib.parse.urlencode({'chat_id':os.environ['TELEGRAM_CHAT_ID'],'text':msg,'disable_web_page_preview':'true'}).encode()
    try:
        with urllib.request.urlopen('https://api.telegram.org/bot'+os.environ['TELEGRAM_BOT_TOKEN']+'/sendMessage',data=data,timeout=20) as r:
            if not json.load(r).get('ok'): raise RuntimeError()
    except Exception:
        raise RuntimeError('Falha no envio Telegram') from None
def format_alert(name, price, link, post_id, body, test=False):
    amount=f'{price/100:,.2f}'.translate(str.maketrans(',.','.,'))
    lines=[('🧪 TESTE DE OFERTA' if test else '🚨 OFERTA ENCONTRADA'), '', name, f'💰 R$ {amount}']
    coupon=re.search(r'(?im)cupom\s*[:：]\s*([^\n]+)',body)
    if coupon:
        value=' '.join(coupon.group(1).split())[:100]
        if value: lines.append('🎟 Cupom anunciado: '+value)
    lines.extend(['','🛒 '+link,'📢 https://t.me/'+post_id,'','Preço e estoque não verificados na loja.'])
    return '\n'.join(lines)

STORES = {
    'KaBuM': 'https://www.kabum.com.br/busca/',
    'Pichau': 'https://www.pichau.com.br/search?q=',
    'Terabyte': 'https://www.terabyteshop.com.br/busca?str='
}
def scan_stores(seen, state):
    # Only accept structured product offers, never arbitrary page prices.
    def walk(obj):
        if isinstance(obj, dict):
            yield obj
            for v in obj.values(): yield from walk(v)
        elif isinstance(obj, list):
            for v in obj: yield from walk(v)
    for store, base in STORES.items():
        for pattern, limit, name in TARGETS:
            try:
                query = name.replace('Intel Core ', '')
                html = fetch(base + urllib.parse.quote(query))
                count = 0
                for raw in re.findall(r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.I|re.S):
                    try: data = json.loads(raw)
                    except ValueError: continue
                    for item in walk(data):
                        if item.get('@type') != 'Product': continue
                        title = str(item.get('name',''))
                        if not re.search(pattern,title,re.I): continue
                        if re.search(r'\b(usado|seminovo|recondicionado|open box|kit)\b',title,re.I): continue
                        if name.startswith('MACH1') and not (re.search(r'mach\s*1',title,re.I) and re.search('argb',title,re.I)): continue
                        offers = item.get('offers',[])
                        if isinstance(offers,dict): offers=[offers]
                        for offer in offers:
                            if not isinstance(offer,dict) or offer.get('@type') != 'Offer': continue
                            if offer.get('priceCurrency') != 'BRL' or not str(offer.get('availability','')).endswith('/InStock'): continue
                            try: price=int(Decimal(str(offer['price']))*100)
                            except Exception: continue
                            link=urllib.parse.urljoin(base,offer.get('url') or item.get('url') or '')
                            if not (offer.get('url') or item.get('url')) or urlsplit(link).hostname != urlsplit(base).hostname: continue
                            count+=1
                            if not 0<price<=limit: continue
                            key=hashlib.sha256((name+str(price)+link).encode()).hexdigest()
                            if key in seen: continue
                            amount=f'{price/100:,.2f}'.translate(str.maketrans(',.','.,'))
                            send(f'🚨 OFERTA NA LOJA\n\n{name}\n💰 R$ {amount}\n🏪 {store}\n🛒 {link}\n\nPreço e estoque informados pela página; confirme no checkout.')
                            seen.add(key); state.write_text(json.dumps(sorted(seen)))
                print(store,name,count,'ofertas estruturadas elegíveis para análise')
            except Exception as e:
                print(store,name,type(e).__name__)

def main():
    state=Path('seen.json'); seen=set(json.loads(state.read_text())) if state.exists() else set()
    now=datetime.now(timezone.utc)
    for channel in CHANNELS:
        try:
            p=Parser(); p.feed(fetch('https://t.me/s/'+channel))
            print(channel, len(p.posts), 'publicações')
        except Exception as e:
            print(channel, type(e).__name__); continue
        for post in p.posts:
            try: date=datetime.fromisoformat(post['date'])
            except ValueError: continue
            if now-date>timedelta(hours=24): continue
            body=''.join(post['text'])
            if re.search(r'\b(usado|seminovo|recondicionado|open box|kit)\b',body,re.I): continue
            for pattern,limit,name in TARGETS:
                if not re.search(pattern,body,re.I): continue
                if name.startswith('MACH1') and not (re.search(r'mach\s*1',body,re.I) and re.search(r'argb',body,re.I)): continue
                prices=re.findall(r'R\$\s*(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{2}))?',body)
                values={int(a.replace('.',''))*100+int(b or '0') for a,b in prices}
                if len(values)!=1: continue
                price=values.pop()
                if not 0<price<=limit: continue
                links=[x for x in post['links'] if x.startswith('https://') and 't.me/' not in x]
                if not links: continue
                key=hashlib.sha256((name+str(price)+links[0]).encode()).hexdigest()
                if key in seen: continue
                msg=format_alert(name,price,links[0],post['id'],body)
                send(msg); seen.add(key); state.write_text(json.dumps(sorted(seen)))
    scan_stores(seen, state)
if __name__=='__main__': main()
