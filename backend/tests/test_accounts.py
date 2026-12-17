import unittest

from backend.app.balances import BalanceCheckError, parse_amount, parse_norsk_tipping_saldo


class AmountTests(unittest.TestCase):
    def test_norsk_tipping_visible_and_spoken_balance_must_agree(self):
        self.assertEqual(parse_norsk_tipping_saldo('50,66\xa0kr', 'Saldo: 50 kroner og 66\xa0 øre'), '50.66')
        self.assertEqual(parse_norsk_tipping_saldo('1 234,05 kr', 'Saldo: 1 234 kroner og 5 øre'), '1234.05')
        for value, speech in [('50,66 kr', 'Saldo: 50 kroner og 67 øre'),
                              ('50,66 kr', 'Saldo: 50 USD'),
                              ('50,66 EUR', 'Saldo: 50 kroner og 66 øre')]:
            with self.subTest(value=value, speech=speech), self.assertRaises(BalanceCheckError):
                parse_norsk_tipping_saldo(value, speech)

    def test_explicit_locales_and_zero(self):
        for text, decimal, group, expected in [
            ('1 234,56 NOK', ',', ' ', '1234.56'),
            ('€1,234.56', '.', ',', '1234.56'),
            ('1.234,56 EUR', ',', '.', '1234.56'),
            ('USDC 5.25', '.', '', '5.25'), ('0', '.', '', '0'), ('0.123456 USDC', '.', '', '0.123456'),
        ]:
            self.assertEqual(parse_amount(text, decimal, group), expected)

    def test_reject_ambiguous_invalid_or_multiple_balances(self):
        for text in ['-1', 'NaN', 'Infinity', '1,23.00', '10 EUR 20 EUR',
                     'Available 10 Bonus 20', '1e5', '', '1/2', '1.1234567']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_amount(text)
