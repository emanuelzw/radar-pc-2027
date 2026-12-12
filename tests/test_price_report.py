import unittest
from datetime import timedelta

from scripts.price_report import summarize
import radar
from test_radar import NOW


class ReportTests(unittest.TestCase):
    def row(self, hours, name, price, link, id, body=''):
        return (NOW - timedelta(hours=hours), (name, price, link, id, body))

    def test_by_model_and_family_without_duplicate_reposts(self):
        rows = [
            self.row(5, 'MACH1 Frosty', 12000, 'https://shop.test/p/a?utm_source=x', 'a/1'),
            self.row(4, 'MACH1 Frosty', 12000, 'https://shop.test/p/a?utm_source=y', 'b/1'),
            self.row(3, 'MACH1 Frosty', 9000, 'https://shop.test/p/a', 'a/2'),
            self.row(2, 'MACH1 Boreal Digital', 8000, 'https://shop.test/p/b', 'a/3'),
            self.row(1, 'MACH1 Boreal Digital ARGB', 10000, 'https://shop.test/p/c', 'a/4'),
            self.row(800, 'MACH1 Frosty', 100, 'https://shop.test/p/z', 'a/5'),
        ]
        variants, families = summarize(rows, NOW)
        f = {row['name']:row for row in families}
        self.assertEqual((f['MACH1 Frosty']['n'], f['MACH1 Frosty']['mean']), (2, 10500))
        self.assertEqual((f['MACH1 Boreal']['n'], f['MACH1 Boreal']['mean']), (2, 9000))
        self.assertEqual(len(variants), 3)

    def test_arm_models_and_distinct_coupons(self):
        variants, _ = summarize([
            self.row(3, 'Braço articulado para monitor', 8900, 'https://shop.test/p/arm', 'a/1', 'F80N para monitor'),
            self.row(2, 'Braço articulado para monitor', 8900, 'https://shop.test/p/arm', 'a/2', 'F80N para monitor\nCupom: PC10'),
        ], NOW)
        self.assertEqual(variants[0]['name'], 'Braço F80N')
        self.assertEqual(variants[0]['n'], 2)

    def test_frosty_is_priority_and_boreal_featured(self):
        for model, marker in (('MACH1 Frosty', 'FOCO PRINCIPAL'), ('MACH1 Boreal Digital', 'MAIS RECORRENTE')):
            message = radar.format_alert(model, 12000, 'https://shop.test/p/a', 'test/1', model, test=True)
            self.assertIn(marker, message)
            self.assertTrue(message.startswith('🧪 TESTE'))
