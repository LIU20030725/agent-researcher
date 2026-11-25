"""Synthetic local PDFs only; no HTTP, OCR, credentials, or user files."""
import io
import unittest
from unittest.mock import patch

from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
from research_service.native_pdf import (
    MAX_BYTES, MAX_DOCUMENT_PAGES, MAX_PAGE_CONTENT_BYTES, PDFTextError, extract_pdf_text,
)


def pdf_bytes(texts, encrypted=False, compress=False):
    writer = PdfWriter()
    for text in texts:
        page = writer.add_blank_page(width=300, height=300)
        if text is not None:
            font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
            page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
            stream = DecodedStreamObject()
            encoded = text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
            stream.set_data(('BT /F1 12 Tf 10 100 Td (' + encoded + ') Tj ET').encode('ascii'))
            page[NameObject('/Contents')] = writer._add_object(stream)
            if compress:
                page.compress_content_streams()
    if encrypted:
        writer.encrypt('synthetic-test-password')
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


class NativePDFTests(unittest.TestCase):
    def test_text_layer_page_numbers_and_no_network(self):
        data = pdf_bytes(['First page evidence', 'Second page evidence'])
        with patch('socket.getaddrinfo', side_effect=AssertionError('No DNS')), patch('urllib.request.urlopen', side_effect=AssertionError('No HTTP')):
            result = extract_pdf_text(data)
        self.assertEqual(result['read_depth'], 'pdf_text_layer')
        self.assertEqual(result['page_count'], 2)
        self.assertEqual([page['page_number'] for page in result['pages']], [1, 2])
        self.assertIn('First page evidence', result['text'])
        self.assertIn('Second page evidence', result['text'])
        self.assertFalse(result['content_truncated'])
        self.assertFalse(result['ocr_performed'])
        self.assertTrue(result['text_layer_complete'])
        self.assertEqual(result['retained_characters'], len(result['content']))

    def test_page_limit_and_available_text_do_not_claim_full_pdf(self):
        result = extract_pdf_text(pdf_bytes(['First', 'Second', 'Third']), max_pages=2)
        self.assertEqual(result['pages_read'], 2)
        self.assertEqual(result['pages_omitted'], 1)
        self.assertTrue(result['content_truncated'])
        self.assertIn('page_limit', result['truncation_reasons'])
        self.assertNotIn('Third', result['content'])

    def test_text_budget_is_explicit(self):
        result = extract_pdf_text(pdf_bytes(['A' * 300, 'B' * 300]), max_characters=120)
        self.assertLessEqual(len(result['text']), 120)
        self.assertTrue(result['content_truncated'])
        self.assertTrue(result['pages'][0]['content_truncated'])
        self.assertEqual(result['pages_read'], 1)
        self.assertGreater(result['extracted_characters'], result['retained_characters'])

    def test_empty_text_pages_are_recorded_no_ocr(self):
        result = extract_pdf_text(pdf_bytes(['Evidence', None]))
        self.assertEqual(result['empty_page_numbers'], [2])
        self.assertFalse(result['text_layer_complete'])
        with self.assertRaises(PDFTextError) as raised:
            extract_pdf_text(pdf_bytes([None]))
        self.assertEqual(raised.exception.code, 'no_text_layer')

    def test_bytes_size_limits_bad_header_and_encryption(self):
        for value, expected in [('https://example.com/report.pdf', 'invalid_pdf_input'), (b'', 'invalid_pdf'), (b'<html>not PDF</html>', 'invalid_pdf'), (b'%PDF-' + b'a' * MAX_BYTES, 'content_too_large'), (pdf_bytes(['private'], encrypted=True), 'encrypted_pdf')]:
            with self.assertRaises(PDFTextError) as raised:
                extract_pdf_text(value)
            self.assertEqual(raised.exception.code, expected)
            self.assertNotIn('synthetic-test-password', str(raised.exception))

    def test_document_page_bound_and_limit_validation(self):
        with self.assertRaises(PDFTextError) as raised:
            extract_pdf_text(pdf_bytes([None] * (MAX_DOCUMENT_PAGES + 1)))
        self.assertEqual(raised.exception.code, 'pdf_page_limit')
        for limits in ({'max_pages': 0}, {'max_pages': True}, {'max_pages': 9999}, {'max_characters': 0}, {'max_characters': 9999999}):
            with self.assertRaises(PDFTextError) as raised:
                extract_pdf_text(pdf_bytes(['valid']), **limits)
            self.assertEqual(raised.exception.code, 'invalid_pdf_limits')

    def test_compressed_content_bound(self):
        data = pdf_bytes(['X' * (MAX_PAGE_CONTENT_BYTES + 1)], compress=True)
        self.assertLess(len(data), MAX_BYTES)
        with self.assertRaises(PDFTextError) as raised:
            extract_pdf_text(data)
        self.assertEqual(raised.exception.code, 'pdf_content_limit')


if __name__ == '__main__':
    unittest.main(verbosity=2)
