import os, re, json, hashlib, urllib.request, urllib.parse
from html.parser import HTMLParser
from datetime import datetime, timezone, timedelta
from pathlib import Path
from decimal import Decimal
from urllib.parse import urlsplit

CHANNELS = ['tosemkit','PoisonPromos','kleitechpromos']
TARGETS = [(r'\b14600\s*[- ]?kf\b',120000,'Intel Core i5-14600KF'),(r'\bwind\s*a60\b',15000,'MACH1 Wind A60 ARGB')]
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
STORES = ('kabum.com.br','pichau.com.br','terabyteshop.com.br','amazon.com.br','mercadolivre.com.br','gkinfostore.com.br')
class Structured(HTMLParser):
    def __init__(self):
        super().__init__(); self.active=False; self.buf=[]; self.docs=[]
    def handle_starttag(self,tag,attrs):
        if tag=='script' and dict(attrs).get('type','').lower()=='application/ld+json':
            self.active=True; self.buf=[]
    def handle_data(self,data):
        if self.active: self.buf.append(data)
    def handle_endtag(self,tag):
        if tag=='script' and self.active:
            self.active=False
            try: self.docs.append(json.loads(''.join(self.buf)))
            except ValueError: pass
def nodes(obj):
    if isinstance(obj,dict):
        yield obj
        for v in obj.values(): yield from nodes(v)
    elif isinstance(obj,list):
        for v in obj: yield from nodes(v)
def kind(obj,t):
    v=obj.get('@type',[])
    return t in (v if isinstance(v,list) else [v])
def verify(url,pattern,name,limit):
    try:
        req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'})
        with urllib.request.urlopen(req,timeout=15) as r:
            final=r.geturl(); host=urlsplit(final).hostname or ''
            if not any(host==s or host.endswith('.'+s) for s in STORES): return
            page=r.read(3000000).decode('utf-8','replace')
        p=Structured(); p.feed(page)
        for product in nodes(p.docs):
            if not kind(product,'Product'): continue
            title=str(product.get('name',''))
            if not re.search(pattern,title,re.I): continue
            if name.startswith('MACH1') and not (re.search(r'mach\s*1',title,re.I) and re.search('argb',title,re.I)): continue
            if re.search(r'\b(usado|seminovo|recondicionado|open box|kit)\b',title,re.I): continue
            offers=product.get('offers',[])
            for offer in (offers if isinstance(offers,list) else [offers]):
                if not isinstance(offer,dict) or not kind(offer,'Offer'): continue
                if offer.get('priceCurrency')!='BRL': continue
                if str(offer.get('availability','')).split('/')[-1]!='InStock': continue
                if str(offer.get('itemCondition','')).split('/')[-1]!='NewCondition': continue
                expiry=offer.get('priceValidUntil')
                if expiry and str(expiry)[:10]<datetime.now(timezone.utc).date().isoformat(): continue
                try: price=Decimal(str(offer['price']))*100
                except Exception: continue
                if price.is_finite() and 0<price<=limit and price==int(price):
                    return int(price),final,host
    except Exception as e:
        print('Loja não verificável:',type(e).__name__)
def send(msg):
    data=urllib.parse.urlencode({'chat_id':os.environ['TELEGRAM_CHAT_ID'],'text':msg,'disable_web_page_preview':'true'}).encode()
    try:
        with urllib.request.urlopen('https://api.telegram.org/bot'+os.environ['TELEGRAM_BOT_TOKEN']+'/sendMessage',data=data,timeout=20) as r:
            if not json.load(r).get('ok'): raise RuntimeError()
    except Exception:
        raise RuntimeError('Falha no envio Telegram') from None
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
                for link in links[:8]:
                    verified=verify(link,pattern,name,limit)
                    if not verified: continue
                    actual,final,store=verified
                    if actual>price: continue
                    canonical=urlsplit(final)
                    key=hashlib.sha256((name+str(actual)+canonical.netloc+canonical.path).encode()).hexdigest()
                    if key in seen: continue
                    msg=f'Oferta confirmada na página da loja\n{name}\nPreço: R$ {actual/100:.2f}\nLoja: {store}\nPagamento e cupom: não confirmados\nFrete Manaus: não verificado\nVerificado: {now.isoformat()}\n{final}\nFonte: https://t.me/{post["id"]}'
                    send(msg); seen.add(key); state.write_text(json.dumps(sorted(seen)))
                    break
if __name__=='__main__': main()
