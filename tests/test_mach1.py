import unittest

import radar
from test_radar import post_html


class Mach1Tests(unittest.TestCase):
    def test_all_known_families_without_price_or_link(self):
        headings = {
            'MACH1 Wind A60 ARGB': 'MACH1 Wind A60 ARGB',
            'Air Cooler MACH1 Echo Digital': 'MACH1 Echo Digital',
            'Air Cooler Mach 1 Boreal B40 Digital ARGB': 'MACH1 Boreal Digital ARGB',
            'MACH-1 Frosty B60V2': 'MACH1 Frosty',
            'MACH1 Iced P50i BK V2': 'MACH1 Iced',
            'MACH ONE Storm Digital': 'MACH1 Storm Digital',
            'MACH1 Typhoon ARGB': 'MACH1 Typhoon ARGB',
            'MACH1 Vortex Pro ARGB': 'MACH1 Vortex Pro ARGB',
            'MACH1 Artic Digital': 'MACH1 Artic Digital',
            'MACH1 Astro Digital': 'MACH1 Astro Digital',
            'Air Cooler MACH1 Modelo Futuro X15': 'MACH1 Air Cooler',
            'Cooler a ar Mach1 Lançamento': 'MACH1 Air Cooler',
        }
        for heading, expected in headings.items():
            with self.subTest(heading=heading):
                self.assertEqual(radar.identify_product(heading), expected)

    def test_known_model_codes(self):
        for heading, family in (
            ('MACH1 A60 ARGB', 'Wind'),
            ('MACH1 A60-H-ARGB', 'Typhoon'),
            ('MACH1 P50i WH DIG ARGB', 'Echo'),
            ('MACH1 B60V2', 'Frosty'),
            ('MACH1 B60T-ARGB V2', 'Vortex Pro'),
            ('MACH1 P60T-DIG', 'Astro'),
            ('MACH1 B40S-DIG-BK-V2', 'Boreal'),
        ):
            with self.subTest(heading=heading):
                self.assertTrue(radar.identify_product(heading).startswith('MACH1 '+family))

    def test_false_positives(self):
        for heading in (
            'Water Cooler MACH1 Logic 240mm',
            'Water Cooler MACH1 Vortex',
            'Cooler líquido MACH1 Astro',
            'MACH1 WINDSTORM Ventoinha 120mm',
            'Ventoinha MACH1 Storm 120mm',
            'Fan para Air Cooler MACH1 Echo',
            'Pasta térmica MACH1 Frosty',
            'Adaptador para MACH1 Wind A60',
            'Kit com 2 Air Coolers MACH1 Boreal',
            'Air Cooler MACH1 Echo seminovo',
            'Cooler DeepCool AG400\nVeja também MACH1 Echo Digital',
            'Air Cooler DeepCool Echo',
            'MACH1 Fonte Storm 600W',
        ):
            with self.subTest(heading=heading):
                self.assertIsNone(radar.identify_product(heading))

    def test_identification_without_price_does_not_send_alert(self):
        parser = radar.Parser()
        parser.feed(post_html(12, 10, 'MACH1 Boreal Digital'))
        self.assertEqual(radar.identify_product(''.join(parser.posts[0]['text'])), 'MACH1 Boreal Digital')
        self.assertIsNone(radar.offer(parser.posts[0]))

    def test_all_models_respect_alert_limit_but_history_accepts_above(self):
        for family, price, expected_alert in (
            ('Echo Digital', 150, True), ('Astro Digital', 300, False),
            ('Vortex Pro', 149, True), ('Boreal', 151, False),
        ):
            with self.subTest(family=family):
                parser = radar.Parser()
                parser.feed(post_html(12, 10, f'Air Cooler MACH1 {family} R$ {price}'))
                item = radar.candidate(parser.posts[0])
                self.assertIsNotNone(item)
                self.assertEqual(item[1], price*100)
                self.assertEqual(radar.offer(parser.posts[0]) is not None, expected_alert)

    def test_alerts_only_at_or_above_boreal_b50_thermal_class(self):
        cases = (
            ('MACH1 Boreal B50 ARGB', True),
            ('MACH1 Boreal Digital ARGB B40-DIG-ARGB V2', False),
            ('MACH1 Boreal Digital B40S', False),
            ('MACH1 Boreal ARGB', False),
            ('MACH1 Echo Digital', True),
            ('MACH1 Iced', True),
            ('MACH1 Frosty B60V2', True),
            ('MACH1 Wind A60 ARGB', True),
            ('MACH1 Typhoon ARGB', True),
            ('MACH1 Vortex Pro ARGB', True),
            ('MACH1 Astro Digital', True),
            ('MACH1 Artic Digital B60', True),
            ('MACH1 Artic Digital ARGB', True),
            ('MACH1 Artic A40 ARGB', False),
            ('MACH1 Storm Digital', False),
            ('Air Cooler MACH1 Novo modelo', False),
            ('Braço articulado para monitor F80N', True),
        )
        for heading, expected in cases:
            with self.subTest(heading=heading):
                parser = radar.Parser()
                parser.feed(post_html(12, 10, heading + ' R$ 95'))
                self.assertIsNotNone(radar.candidate(parser.posts[0]))
                self.assertEqual(radar.offer(parser.posts[0]) is not None, expected)
