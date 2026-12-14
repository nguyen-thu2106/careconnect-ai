import unittest
from normalize_m74_reviews import literal_span

class ReviewFormatTests(unittest.TestCase):
    def test_exact(self):self.assertEqual(literal_span('180.000 VND','Giá: 180.000 VND.'),'180.000 VND')
    def test_whitespace_recovered_as_actual_source_span(self):
        self.assertEqual(literal_span('Thông tin được xác nhận','A. Thông tin\n\nđược xác nhận. B.'),'Thông tin\n\nđược xác nhận')
    def test_number_cannot_change(self):self.assertIsNone(literal_span('190.000 VND','Giá: 180.000 VND.'))
    def test_words_cannot_change(self):self.assertIsNone(literal_span('đã được hoàn tiền','chưa được hoàn tiền'))
    def test_blank_is_not_evidence(self):self.assertIsNone(literal_span('  ','a b'))
    def test_paraphrase_is_not_a_quote(self):self.assertIsNone(literal_span('không có phí','miễn phí'))

if __name__=='__main__':unittest.main()
