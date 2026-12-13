import json
import tempfile
import unittest
from pathlib import Path

import radar
from test_radar import NOW, ads, post_html


class CrossChannelDedupTests(unittest.TestCase):
    def test_cross_channel_same_sku_tracking_name_and_distinct_sellers(self):
        a, b = 'TalkPC', 'PoisonPromos'
        base = 'https://amazon.com.br/dp/B012345678'
        body = 'MACH1 Wind A60 ARGB R$ 129'
        rows = {
            a: ads((10, 40, body, base+'?tag=a&smid=SELLER01'), channel=a) + post_html(8, 1500, channel=a),
            b: ads(
                (20, 35, 'MACH1 Wind R$ 129', base+'?tag=b&smid=SELLER01'),
                (21, 30, body, base+'?tag=b&smid=SELLER02'),
                (22, 25, body.replace('129','119'), base+'?tag=b&smid=SELLER01'),
                (23, 20, body+'<br>Cupom: COOLER10', base+'?tag=b&smid=SELLER01'),
                (24, 15, body, 'https://amazon.com.br/dp/B012345679?tag=b&smid=SELLER01'),
                channel=b) + post_html(9, 1500, channel=b),
        }
        with tempfile.TemporaryDirectory() as root:
            sent, logs = [], []
            kwargs = dict(channels=[a,b], state_path=Path(root)/'seen.json', now=NOW,
                          fetcher=lambda url: rows[next(ch for ch in rows if '/s/'+ch in url)],
                          sender=sent.append, log=logs.append)
            self.assertEqual(radar.run(**kwargs), (0,5))
            self.assertIn('Duplicatas bloqueadas nesta rodada: 1', logs)
            self.assertEqual(radar.run(**kwargs), (0,0))
            # Rewind only the checkpoints to replay the full scan, preserving seen.
            state = json.loads(kwargs['state_path'].read_text())
            state['channels'] = {}
            kwargs['state_path'].write_text(json.dumps(state))
            self.assertEqual(radar.run(**kwargs), (0,0))
            self.assertEqual(logs[-1], 'Duplicatas bloqueadas nesta rodada: 6')

    def test_kabum_stable_product_id_preserves_query(self):
        first = 'https://www.kabum.com.br/produto/912559/wind?utm_source=x'
        same = 'https://kabum.com.br/produto/912559/air-cooler?utm_source=y'
        other = 'https://kabum.com.br/produto/912560/wind'
        self.assertEqual(radar.stable_product_identity(first), radar.stable_product_identity(same))
        self.assertNotEqual(radar.stable_product_identity(first), radar.stable_product_identity(other))
        self.assertNotEqual(radar.stable_product_identity(first), radar.stable_product_identity(same+'&seller=42'))
        self.assertIsNone(radar.stable_product_identity('https://amzn.to/example'))
