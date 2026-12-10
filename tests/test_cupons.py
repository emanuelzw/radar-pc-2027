import unittest

import radar


class CouponTests(unittest.TestCase):
    def test_label_and_instructions(self):
        for body, expected in (
            ('🏷 Cupom: PIX10', ['PIX10']),
            ('Use o cupom WIND-20 no carrinho', ['WIND-20']),
            ('Código do cupom:\n"FRETEGRATIS"', ['FRETEGRATIS']),
            ('Cupom: getpromo', ['getpromo']),
            ('Oferta com cupom PC_10', ['PC_10']),
            ('**Cupom:** "BRACO20", válido até amanhã', ['BRACO20']),
        ):
            with self.subTest(body=body):
                self.assertEqual(radar.coupon_codes(body), expected)

    def test_deduplicates_and_keeps_distinct_codes(self):
        body = 'Cupom: PIX10\nUse o cupom pix10\nCódigo do cupom: FRETEGRATIS'
        self.assertEqual(radar.coupon_codes(body), ['PIX10', 'FRETEGRATIS'])

    def test_plain_promo_text_is_not_a_code(self):
        for body in ('Cupom de desconto no app', 'Sem cupom: NENHUM', 'Cupom: desconto especial',
                     'Cupom: R$ 10', 'Cupom: 20%', 'Cupom: https://loja.test/abc'):
            with self.subTest(body=body):
                self.assertIsNone(radar.coupon_line(body))

    def test_activate_coupon_without_code(self):
        self.assertIn('sem código', radar.coupon_line('Resgate o cupom no app.'))

    def test_parser_to_manual_or_live_message(self):
        html = ('<div class="tgme_widget_message" data-post="TalkPC/2">'
                '<div class="tgme_widget_message_text">Suporte articulado para monitor R$ 79,90'
                '<br>Use o cupom <b>MONITOR10</b><br><a href="https://loja.test/produto/f80">Comprar</a>'
                '</div><time datetime="2026-12-10T12:00:00Z">12:00</time></div>')
        parser = radar.Parser()
        parser.feed(html)
        item = radar.offer(parser.posts[0])
        self.assertIsNotNone(item)
        for test in (True, False):
            self.assertIn('🎟 Cupom anunciado: MONITOR10', radar.format_alert(*item, test=test))
