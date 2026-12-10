import os, re, json, hashlib, urllib.request, urllib.parse
from html.parser import HTMLParser
from datetime import datetime, timezone, timedelta
from pathlib import Path

CHANNELS = ['tosemkit','PoisonPromos','kleitechpromos','TalkPC','Fraguas84Oficial']
TARGETS = [(r'\bwind\s*a60\b',15000,'MACH1 Wind A60 ARGB')]
ARM_PATTERN = r'\b(?:bra[çc]os?|suportes?)\b|\b(?:f80n?|f100a|g40)\b'
TARGETS.append((ARM_PATTERN,10000,'Braço articulado para monitor'))
def is_arm(body):
    return bool(re.search(ARM_PATTERN,body,re.I) and re.search(r'\bmonitor(?:es)?\b',body,re.I) and re.search(r'\b(?:articulad[oa]s?|articula[çc][aã]o|pist[aã]o|g[aá]s|f80n?|f100a|g40)\b',body,re.I) and not re.search(r'\b(?:tv|celular|tablet|microfone|televis[aã]o)\b',body,re.I))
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
    if name.startswith('Braço') and price<8000: lines[0]='🔥 OFERTA ESPECIAL — ABAIXO DE R$ 80'
    if name.startswith('Braço'):
        lines.append('Anúncio: '+ ' '.join(body.split())[:220])
    coupon=re.search(r'(?im)cupom\s*[:：]\s*([^\n]+)',body)
    if coupon:
        value=' '.join(coupon.group(1).split())[:100]
        if value: lines.append('🎟 Cupom anunciado: '+value)
    lines.extend(['','🛒 '+link,'📢 https://t.me/'+post_id,'','Preço e estoque não verificados na loja.'])
    return '\n'.join(lines)

def extract_price(body):
    prices=re.findall(r'R\$\s*(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{2}))?',body)
    values={int(a.replace('.',''))*100+int(b or '0') for a,b in prices}
    if len(values)!=1: return None
    return values.pop()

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
            price=extract_price(body)
            if price is None: continue
            for pattern,limit,name in TARGETS:
                if name.startswith('Braço'):
                    if not is_arm(body): continue
                elif not re.search(pattern,body,re.I): continue
                if name.startswith('MACH1') and not (re.search(r'mach\s*1',body,re.I) and re.search(r'argb',body,re.I)): continue
                if not 0<price<=limit: continue
                links=[x for x in post['links'] if x.startswith('https://') and 't.me/' not in x]
                if not links: continue
                key=hashlib.sha256((name+str(price)+links[0]).encode()).hexdigest()
                if key in seen: continue
                msg=format_alert(name,price,links[0],post['id'],body)
                send(msg); seen.add(key); state.write_text(json.dumps(sorted(seen)))
if __name__=='__main__': main()
