import json
import tempfile
import unittest
import urllib.error
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch, MagicMock

import radar
from test_radar import NOW, CHANNEL, post_html, ads


class Improvements(unittest.TestCase):
    def test_price_distinguishes_total_and_discounts(self):
        cases = (
            ('De **R$ 120,00** por **R$ 79,90**\nFrete: R$ 15', 7990),
            ('R$ 79,90\nCupom: R$ 20 de desconto', 7990),
            ('R$ 20 de desconto', None),
            ('Cupom: R$ 20', None),
            ('A partir de R$ 79,90', None),
            ('Até R$ 79,90', None),
            ('12x de R$ 7,50', None),
            ('R$ 100,9', None),
            ('R$ 100.90', None),
            ('R$ 79,90 ou R$ 89,90', None),
            ('~~R$ 120,00~~ R$ 79,90', 7990),
            ('Cupom: PIX10, fica R$ 79,90', 7990),
            ('R$ 79,90 + R$ 20 de frete', 7990),
        )
        for body, expected in cases:
            with self.subTest(body=body):
                self.assertEqual(radar.extract_price(body), expected)

    def test_parser_preserves_struck_price_as_old_price(self):
        parser = radar.Parser()
        parser.feed(post_html(10, 10, 'Braço articulado para monitor<br><s>R$ 120</s><br>R$ 79'))
        self.assertEqual(radar.offer(parser.posts[0])[1], 7900)

    def test_product_heading_and_accessory_false_positives(self):
        for body in (
            'Mouse Gamer R$ 49\nConfira também suporte articulado para monitor',
            'Monitor gamer com braço articulado R$ 49',
            'Adaptador para suporte articulado de monitor R$ 49',
            'Fan para MACH1 Wind A60 ARGB R$ 49',
            'Outro cooler R$ 49\nVeja o MACH1 Wind A60 ARGB',
        ):
            with self.subTest(body=body):
                parser = radar.Parser()
                parser.feed(post_html(10, 10, body.replace('\n', '<br>')))
                self.assertIsNone(radar.offer(parser.posts[0]))
        parser = radar.Parser()
        parser.feed(post_html(10, 10, '🔥 OFERTA\nMACH1 Wind A60 ARGB R$ 149,90'.replace('\n', '<br>')))
        self.assertEqual(radar.offer(parser.posts[0])[:2], ('MACH1 Wind A60 ARGB', 14990))

    def test_coupon_variants_and_expired_codes(self):
        self.assertEqual(radar.coupon_codes('Use o código PC20'), ['PC20'])
        self.assertEqual(radar.coupon_codes('Cupom de desconto: WIN10'), ['WIN10'])
        self.assertEqual(radar.coupon_codes('Cupom: PC20 expirado'), [])
        self.assertIsNone(radar.coupon_line('Cupom: AQUI'))
        self.assertIn('sem código', radar.coupon_line('Cupom automático'))

    def test_retries_transient_read_not_permanent_error(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'<html>ok</html>'
        with patch('radar.urllib.request.urlopen', side_effect=[TimeoutError(), response]) as opener:
            sleeps = []
            self.assertEqual(radar.fetch('https://t.me/s/TalkPC', sleeper=sleeps.append), '<html>ok</html>')
            self.assertEqual(opener.call_count, 2)
            self.assertEqual(sleeps, [1])
        with patch('radar.urllib.request.urlopen', side_effect=urllib.error.HTTPError(
                'https://t.me/s/TalkPC', 403, 'denied', {}, None)) as opener:
            with self.assertRaises(urllib.error.HTTPError):
                radar.fetch('https://t.me/s/TalkPC', sleeper=lambda _: None)
            self.assertEqual(opener.call_count, 1)

    def test_state_tracks_price_even_above_limit_and_channel_progress(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'seen.json'
            body = 'Braço articulado para monitor R$ '
            link = 'https://shop.test/produto/f80'
            pages = ads((10, 40, body+'129', link), (11, 30, body+'89', link)) + post_html(8, 1500)
            sent = []
            def fetch(url):
                if 'bad' in url:
                    raise TimeoutError()
                return pages
            self.assertEqual(radar.run(channels=[CHANNEL, 'bad'], state_path=path, now=NOW,
                                       fetcher=fetch, sender=sent.append, log=lambda _:None), (1, 1))
            state = json.loads(path.read_text())
            self.assertEqual(set(state['channels']), {CHANNEL})
            self.assertEqual([p[1] for p in next(iter(state['prices'].values()))['points']], [12900, 8900])

    def test_changed_coupon_can_trigger_new_alert(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'seen.json'
            body = 'Braço articulado para monitor R$ 49'
            link = 'https://shop.test/produto/f80'
            pages = ads((10, 40, body, link), (11, 30, body+'<br>Cupom: PC10', link),
                        (12, 20, body+'<br>Cupom: PC10', link),
                        (13, 10, body+'<br>Cupom: PC20', link)) + post_html(8, 1500)
            sent = []
            self.assertEqual(radar.run(channels=[CHANNEL], state_path=path, now=NOW, fetcher=lambda _:pages,
                                       sender=sent.append, log=lambda _:None), (0, 3))
            self.assertEqual(radar.run(channels=[CHANNEL], state_path=path, now=NOW, fetcher=lambda _:pages,
                                       sender=sent.append, log=lambda _:None), (0, 0))

    def test_failed_send_does_not_advance_channel_checkpoint(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'seen.json'
            def failed(_):
                raise TimeoutError()
            pages = post_html(10, 10, 'Braço articulado para monitor R$ 49') + post_html(8, 1500)
            self.assertEqual(radar.run(channels=[CHANNEL], state_path=path, now=NOW, fetcher=lambda _:pages,
                                       sender=failed, log=lambda _:None), (1, 0))
            self.assertEqual(json.loads(path.read_text())['channels'], {})

    def test_busy_channel_can_cover_more_than_sixteen_pages(self):
        calls = []
        def fetch(url):
            calls.append(url)
            page = len(calls)
            return post_html(1000-page, page * 65, 'Publicação com texto')
        posts, warning = radar.collect_posts(CHANNEL, NOW-timedelta(hours=24), fetcher=fetch)
        self.assertIsNone(warning)
        self.assertEqual(len(calls), 23)
        self.assertEqual(len(posts), 22)

    def test_checkpoint_uses_overlap_and_reports_unrecoverable_gap(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'seen.json'
            old = NOW - timedelta(hours=25)
            path.write_text(json.dumps({'version':2, 'seen':{}, 'channels':{CHANNEL:old.isoformat()}, 'prices':{}}))
            messages = []
            result = radar.run(channels=[CHANNEL], state_path=path, now=NOW,
                               fetcher=lambda _:post_html(10, 1500), sender=lambda _:None, log=messages.append)
            self.assertEqual(result, (1, 0))
            self.assertTrue(any('lacuna' in msg for msg in messages))
            self.assertEqual(json.loads(path.read_text())['channels'][CHANNEL], NOW.isoformat())

    def test_retention_and_corrupt_state_fail_closed(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'seen.json'
            path.write_text(json.dumps({'version':2, 'seen':{'old':(NOW-timedelta(days=8)).isoformat()},
                                        'channels':{}, 'prices':{'old':{'name':'x','points':[
                                            [(NOW-timedelta(days=31)).isoformat(),1000]]}}}))
            state = radar.load_state(path, NOW)
            self.assertEqual(state['seen'], {})
            self.assertEqual(state['prices'], {})
            path.write_text('{"version": 2, "seen": []}')
            with self.assertRaises(ValueError):
                radar.run(state_path=path, fetcher=lambda _:self.fail('network'), sender=lambda _:self.fail('send'))

    def test_link_rejects_ip_and_nonproduct_ambiguity(self):
        self.assertIsNone(radar.choose_link([('https://127.0.0.1/product/a', 'Comprar')]))
        self.assertIsNone(radar.choose_link([('https://shop.test/produto/a', 'Comprar'),
                                             ('https://shop.test/produto/b', 'Comprar')]))

    def test_no_secrets_no_network(self):
        with patch.dict('radar.os.environ', {}, clear=True), patch('radar.run') as run:
            self.assertEqual(radar.main(), 1)
            run.assert_not_called()
