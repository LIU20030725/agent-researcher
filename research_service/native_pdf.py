"""Bounded extraction of a supplied PDF's text layer with existing local pypdf.

No network, path inputs, credentials, OCR, embedded attachments or external links
are processed. The caller owns transport and source provenance. Text extraction
does not verify figures, tables as images, or the completeness of scanned pages.
"""
import io


MAX_BYTES = 2_000_000
MAX_DOCUMENT_PAGES = 200
MAX_PAGES = 40
MAX_CHARACTERS = 120_000
MAX_PAGE_CHARACTERS = 20_000
MAX_PAGE_CONTENT_BYTES = 4_000_000
MAX_TOTAL_CONTENT_BYTES = 16_000_000


class PDFTextError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.status = code


def extract_pdf_text(data, *, max_pages=MAX_PAGES, max_characters=MAX_CHARACTERS):
    """Return page-numbered available text, with explicit omissions/truncation.

    pypdf's own decoding protections remain in force. Page/content limits below
    bound the extraction accepted by this function; the research worker remains
    responsible for its normal process/time/cancellation controls while parsing.
    """
    if not isinstance(data, bytes):
        raise PDFTextError('invalid_pdf_input', 'PDF extraction accepts bytes only, not paths or URLs.')
    if not data or len(data) > MAX_BYTES:
        raise PDFTextError('content_too_large' if data else 'invalid_pdf', 'PDF bytes are empty or exceed the bounded input size.')
    if not data.startswith(b'%PDF-'):
        raise PDFTextError('invalid_pdf', 'A PDF header is required.')
    if type(max_pages) is not int or not 1 <= max_pages <= MAX_PAGES or type(max_characters) is not int or not 1 <= max_characters <= MAX_CHARACTERS:
        raise PDFTextError('invalid_pdf_limits', 'PDF extraction limits must stay within the fixed local bounds.')
    try:
        from pypdf import PdfReader
    except ImportError:
        raise PDFTextError('unconfigured', 'The local PDF text parser is not installed.') from None

    try:
        reader = PdfReader(io.BytesIO(data), strict=True, root_object_recovery_limit=1000, xref_stream_maximum_entries=50_000)
        if reader.is_encrypted:
            raise PDFTextError('encrypted_pdf', 'Encrypted PDFs are not opened; no password is requested or used.')
        declared = reader.trailer['/Root']['/Pages'].get('/Count')
        if not isinstance(declared, int) or isinstance(declared, bool) or declared < 1 or declared > MAX_DOCUMENT_PAGES:
            raise PDFTextError('pdf_page_limit', 'The document page count is missing or exceeds the fixed bound.')
        page_count = len(reader.pages)
        if page_count < 1 or page_count > MAX_DOCUMENT_PAGES or page_count != declared:
            raise PDFTextError('pdf_page_limit', 'The actual page count is inconsistent or exceeds the fixed bound.')

        pages, empty_pages, reasons = [], [], []
        decoded_bytes = 0
        retained_count = extracted_count = 0
        for index in range(min(page_count, max_pages)):
            page = reader.pages[index]
            contents = page.get_contents()
            content_bytes = len(contents.get_data()) if contents is not None else 0
            if content_bytes > MAX_PAGE_CONTENT_BYTES or decoded_bytes + content_bytes > MAX_TOTAL_CONTENT_BYTES:
                reasons.append('decoded_content_limit')
                break
            decoded_bytes += content_bytes
            value = page.extract_text(extraction_mode='plain')
            if value is None:
                value = ''
            if not isinstance(value, str):
                raise PDFTextError('invalid_pdf_text', 'The PDF parser returned an unsupported text value.')
            value = value.replace('\x00', '').strip()
            separator = 2 if retained_count and value else 0
            extracted_count += len(value) + separator
            remaining = max_characters - retained_count - separator
            retained = value[:max(0, min(remaining, MAX_PAGE_CHARACTERS))]
            truncated = len(retained) < len(value)
            if truncated:
                reasons.append('page_text_limit' if len(value) > MAX_PAGE_CHARACTERS and remaining >= MAX_PAGE_CHARACTERS else 'total_text_limit')
            pages.append({'page_number': index + 1, 'text': retained, 'content_truncated': truncated,
                          'extracted_characters': len(value), 'retained_characters': len(retained)})
            if not value:
                empty_pages.append(index + 1)
            if retained:
                retained_count += len(retained) + separator
            if retained_count >= max_characters or (value and remaining <= len(retained) and truncated):
                if index + 1 < page_count:
                    reasons.append('total_text_limit')
                break

        text = '\n\n'.join(page['text'] for page in pages if page['text'])
        if not text:
            if 'decoded_content_limit' in reasons:
                raise PDFTextError('pdf_content_limit', 'The PDF content stream exceeds the local extraction bound.')
            raise PDFTextError('no_text_layer', 'No readable text layer was found within the inspected pages; OCR was not performed.')
        omitted = page_count - len(pages)
        if omitted and len(pages) >= max_pages:
            reasons.append('page_limit')
        truncated = bool(omitted or reasons)
        return {
            'text': text, 'content': text, 'read_depth': 'pdf_text_layer', 'parser': 'pypdf',
            'page_count': page_count, 'pages': pages, 'pages_read': len(pages), 'pages_omitted': omitted,
            'empty_page_numbers': empty_pages, 'content_truncated': truncated,
            'extracted_characters': extracted_count, 'retained_characters': len(text),
            'truncation_reasons': list(dict.fromkeys(reasons)), 'ocr_performed': False,
            'text_layer_complete': not truncated and not empty_pages,
            'content_scope': 'PDF 文本层；未执行 OCR，未核实扫描图像、图片或版面表格。',
        }
    except PDFTextError:
        raise
    except Exception:
        # Parser exceptions may contain source bytes/metadata. Keep diagnostics fixed.
        raise PDFTextError('invalid_pdf', 'PDF text extraction failed within the local parser.') from None
