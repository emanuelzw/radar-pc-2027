import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import radar

NOW = datetime(2026, 12, 10, 15, tzinfo=timezone.utc)
CHANNEL = 'TalkPC'


def post_html(number, age, body='', channel=CHANNEL, link='https://shop.test/produto/f80'):
    date = (NOW - timedelta(minutes=age)).isoformat()
    contents = f'<div class="tgme_widget_message_text">{body}<br><a href="{link}">Comprar</a></div>' if body else ''
    return (f'<div class="tgme_widget_message" data-post="{channel}/{number}">'
            f'<a href="https://shop.test/publicidade">fora do texto</a>{contents}'
            f'<time datetime="{date}">12:00</time></div>')


def ads(*ids, channel=CHANNEL):
    return ''.join(post_html(number, age, body, channel=channel, link=link)
                   for number, age, body, link in ids)


class RadarTests(unittest.TestCase):
    def test_explicit_discount(self):
        self.assertIsNone(radar.extract_price('De R$ 120,90<br>Não'))
        self.assertEqual(radar.extract_price('De R$ 120,90\nPor R$ 79,90 ou 10x de R$ 7,99'), 7990)
        self.assertEqual(radar.extract_price('R$ 1.099,90'), 109990)
        self.assertIsNone(radar.extract_price('R$ 120 ou R$ 79'))
        self.assertIsNone(radar.extract_price('de R$ 120 por R$ 79; outro R$ 59'))
        self.assertIsNone(radar.extract_price('de R$ 79 por R$ 120'))
        self.assertIsNone(radar.extract_price('10x de R$ 7,99'))

    def test_post_banner_is_not_bundle(self):
        text = 'Braço articulado F80N para monitor R$ 49\nTO SEM KIT'
        self.assertIsNotNone(radar.check_product(text))
        self.assertIsNone(radar.check_product('Kit com 2 braços articulados para monitores R$ 60'))
        self.assertIsNone(radar.check_product('Braço articulado seminovo para monitor'))

    def test_arm_filter_uses_title_not_footer(self):
        self.assertTrue(radar.is_arm('Braço articulado para monitor\nVeja também os suportes para TV'))
        self.assertFalse(radar.is_arm('Suporte articulado para TV\nOfertas para monitor'))
        self.assertTrue(radar.is_arm('Suporte para monitores com pistão a gás'))

    def test_message_parser_only_collects_body_links(self):
        parser = radar.Parser()
        parser.feed(post_html(8, 10, 'Braço articulado para monitor<br>De R$ 99 por R$ 49'))
        post = parser.posts[0]
        self.assertNotIn('12:00', ''.join(post['text']))
        self.assertEqual(post['links'], [('https://shop.test/produto/f80', 'Comprar')])
        self.assertEqual(radar.offer(post)[1], 4900)

    def test_product_link_preferred_and_ambiguity_rejected(self):
        nav = ('https://shop.test/promo', 'Página inicial')
        product = ('https://shop.test/produto/a', 'Comprar')
        self.assertEqual(radar.choose_link([nav, product]), product[0])
        self.assertIsNone(radar.choose_link([product, ('https://shop.test/produto/b', 'Comprar')]))
        self.assertIsNone(radar.choose_link([('https://www.tosemkit.com.br/', 'Comprar')]))
        self.assertEqual(radar.canonical_link('https://www.amazon.com.br/Teste/dp/B012345678?tag=x'),
                         radar.canonical_link('https://amazon.com.br/gp/product/B012345678?tag=y'))

    def test_paginates_until_cutoff(self):
        calls = []
        def fetch(url):
            calls.append(url)
            return post_html(9, 10, 'Publicação realista') if len(calls) == 1 else post_html(8, 80) + post_html(7, 150)
        rows, problem = radar.collect_posts(CHANNEL, NOW - timedelta(hours=2), fetcher=fetch)
        self.assertIn('?before=9', calls[1])
        self.assertEqual(set(rows), {'TalkPC/9', 'TalkPC/8'})
        self.assertIsNone(problem)

    def test_unrecognized_html_and_limit_are_not_silent(self):
        _, warning = radar.collect_posts(CHANNEL, NOW - timedelta(hours=1), fetcher=lambda _: '<html>empty</html>')
        self.assertIn('sem publicações', warning)
        rows, warning = radar.collect_posts(CHANNEL, NOW - timedelta(hours=1),
                                           fetcher=lambda _: post_html(9, 10), max_pages=1)
        self.assertIn('limite', warning)
        self.assertIn('TalkPC/9', rows)

    def test_changed_body_markup_does_not_look_healthy(self):
        rows, warning = radar.collect_posts(
            CHANNEL, NOW - timedelta(hours=1),
            fetcher=lambda _: post_html(9, 10) + post_html(8, 90),
        )
        self.assertIn('TalkPC/9', rows)
        self.assertIn('sem texto legível', warning)

    def test_other_channel_continues_after_failure(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root) / 'seen.json'
            def fetch(url):
                if 'bad' in url:
                    raise TimeoutError()
                return post_html(10, 10, 'Braço articulado para monitor R$ 49') + post_html(9, 1500)
            sent = []
            self.assertEqual(radar.run(channels=['bad', CHANNEL], state_path=state, now=NOW,
                                       fetcher=fetch, sender=sent.append, log=lambda _: None), (1, 1))

    def test_saves_partial_delivery_and_retries_only_failed(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root) / 'seen.json'
            pages = ads((10, 30, 'Braço articulado para monitor R$ 49', 'https://shop.test/produto/a'),
                        (11, 20, 'Braço articulado para monitor R$ 59', 'https://shop.test/produto/b'),
                        (12, 10, 'Braço articulado para monitor R$ 69', 'https://shop.test/produto/c'))
            pages += post_html(8, 1500)
            delivered = []
            def flaky(message):
                if 'R$ 59' in message:
                    raise RuntimeError()
                delivered.append(message)
            kwargs = dict(channels=[CHANNEL], state_path=state, now=NOW,
                          fetcher=lambda _: pages, log=lambda _: None)
            self.assertEqual(radar.run(**kwargs, sender=flaky), (1, 2))
            self.assertEqual(len(json.loads(state.read_text())['seen']), 4)
            retry = []
            self.assertEqual(radar.run(**kwargs, sender=retry.append), (0, 1))
            self.assertIn('R$ 59', retry[0])

    def test_dedup_tracking_and_legacy_migration(self):
        body = 'Braço articulado para monitor R$ 49'
        raw = 'https://shop.test/produto/f80?utm_source=old'
        pages = ads((10, 20, body, raw),
                    (11, 10, body, 'https://shop.test/produto/f80?utm_source=new')) + post_html(8, 1500)
        with tempfile.TemporaryDirectory() as root:
            state = Path(root) / 'seen.json'
            sent = []
            kwargs = dict(channels=[CHANNEL], state_path=state, now=NOW,
                          fetcher=lambda _: pages, sender=sent.append, log=lambda _: None)
            self.assertEqual(radar.run(**kwargs), (0, 1))
            self.assertEqual(radar.run(**kwargs), (0, 0))
            legacy = hashlib.sha256(('Braço articulado para monitor4900' + raw).encode()).hexdigest()
            state.write_text(json.dumps([legacy]))
            kwargs['fetcher'] = lambda _: ads((10, 20, body, raw)) + post_html(8, 1500)
            self.assertEqual(radar.run(**kwargs), (0, 0))

    def test_test_message_stays_labeled_below_80(self):
        self.assertTrue(radar.format_alert(
            'Braço articulado para monitor', 4900, 'https://shop.test/p/x',
            'TalkPC/5', '', test=True).startswith('🧪 TESTE'))

    def test_same_price_can_return_on_a_later_day(self):
        body = 'Braço articulado para monitor R$ 49'
        raw = 'https://shop.test/produto/f80'
        with tempfile.TemporaryDirectory() as root:
            state = Path(root) / 'seen.json'
            key = 'product:' + radar.digest('Braço articulado para monitor', 4900, radar.canonical_link(raw))
            state.write_text(json.dumps({key: (NOW - timedelta(hours=25)).isoformat()}))
            delivered = []
            self.assertEqual(radar.run(
                channels=[CHANNEL], state_path=state, now=NOW, sender=delivered.append,
                fetcher=lambda _: ads((10, 20, body, raw)) + post_html(8, 1500),
                log=lambda _: None), (0, 1))


if __name__ == '__main__':
    unittest.main()
