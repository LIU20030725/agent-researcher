"""Explicit, bounded local files. No directory discovery, network, OCR or embeddings.

Reuse boundary: GPT Researcher's PDF loader uses PyMuPDF; this adapter uses that
installed parser on bytes in a cancellable process. It deliberately avoids the
upstream directory walker, eager multi-loader construction and swallowed errors.
"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
from .bilibili import SourceError
from .storage import now

BACKEND_VERSION = 'local-selected-v1'
SUPPORTED = {'.txt', '.md', '.pdf'}


def _absolute_local(value):
    if not isinstance(value, (str, os.PathLike)):
        raise SourceError('invalid_selection', 'Expected an explicit absolute local path.')
    text = os.fspath(value)
    if not isinstance(text, str) or '\x00' in text or text.startswith(('\\\\', '//')) or re.match(r'^[A-Za-z][A-Za-z0-9+.-]*://', text):
        raise SourceError('access_denied', 'Network, device and URI paths are not allowed.')
    path = Path(text)
    if not path.is_absolute() or '..' in path.parts:
        raise SourceError('access_denied', 'Use absolute paths without parent traversal.')
    if os.name == 'nt':
        # Reject alternate data streams, device names and mapped network drives.
        if ':' in text[2:] or any(part.rstrip(' .').split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL', *('COM' + str(i) for i in range(1, 10)), *('LPT' + str(i) for i in range(1, 10))} for part in path.parts[1:]):
            raise SourceError('access_denied', 'Device names and alternate data streams are not allowed.')
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) == 4:
            raise SourceError('access_denied', 'Mapped network drives are not allowed.')
    return path


def _reject_links(path):
    # This includes Windows directory junctions, not just symbolic links.
    for node in (path, *path.parents):
        try:
            info = node.lstat()
        except OSError:
            raise SourceError('not_found', 'Selected local path is unavailable.') from None
        if stat.S_ISLNK(info.st_mode) or (getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)):
            raise SourceError('access_denied', 'Symbolic links and reparse points are not accepted.')


def _handle_path(file):
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        import msvcrt
        function = ctypes.windll.kernel32.GetFinalPathNameByHandleW
        function.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
        function.restype = wintypes.DWORD
        buffer = ctypes.create_unicode_buffer(32768)
        size = function(msvcrt.get_osfhandle(file.fileno()), buffer, len(buffer), 0)
        if not size or size >= len(buffer):
            raise SourceError('access_denied', 'Cannot verify the selected file handle.')
        value = buffer.value
        if value.startswith('\\\\?\\UNC\\'):
            raise SourceError('access_denied', 'Network files are not allowed.')
        return Path(value.removeprefix('\\\\?\\')).resolve(strict=True)
    descriptor = Path('/proc/self/fd') / str(file.fileno())
    if descriptor.exists():
        return descriptor.resolve(strict=True)
    # No unsafe fallback to the requested filename after opening: this platform
    # needs an equivalent handle verification implementation before support.
    raise SourceError('unconfigured', 'Local file handle verification is unavailable on this platform.')


def _within(path, roots):
    for index, root in enumerate(roots):
        try:
            return index, path.relative_to(root)
        except ValueError:
            continue
    raise SourceError('access_denied', 'Selected file is outside the explicitly allowed roots.')


def _read_selected(path, roots, max_bytes):
    """Worker-thread bounded read; verifies the opened handle before reading bytes."""
    _reject_links(path)
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        raise SourceError('not_found', 'Selected local path is unavailable.') from None
    root_index, relative = _within(resolved, roots)
    if resolved.suffix.lower() not in SUPPORTED:
        raise SourceError('unsupported', 'Supported local formats are txt, md and pdf.')
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    try:
        descriptor = os.open(resolved, flags)
        with os.fdopen(descriptor, 'rb') as file:
            actual = _handle_path(file)
            _within(actual, roots)
            if actual != resolved:
                raise SourceError('access_denied', 'Selected file changed during authorization.')
            before = os.fstat(file.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise SourceError('unsupported', 'Only regular selected files may be read.')
            if before.st_size > max_bytes:
                raise SourceError('limit_exceeded', 'Selected local file exceeds the byte limit.')
            content = file.read(max_bytes + 1)
            after = os.fstat(file.fileno())
            if len(content) > max_bytes:
                raise SourceError('limit_exceeded', 'Selected local file exceeds the byte limit.')
            if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino) or _handle_path(file) != actual:
                raise SourceError('changed', 'Selected file changed while being read; retry requires a new read.')
    except SourceError:
        raise
    except (OSError, ValueError):
        raise SourceError('access_denied', 'Selected file could not be read safely.') from None
    return content, {'root_index': root_index, 'relative_path': relative.as_posix(), 'file_name': resolved.name}, resolved.suffix.lower()


def _parse_pdf_bytes(content, max_pages, max_chars):
    try:
        import pymupdf
    except ImportError:
        return {'error': 'unconfigured', 'message': 'Installed PyMuPDF parser is required; no automatic installation.'}
    try:
        with pymupdf.open(stream=content, filetype='pdf') as pdf:
            if pdf.needs_pass:
                return {'error': 'password_required', 'message': 'Encrypted PDF requires user-side decryption; no password extraction.'}
            page_count = len(pdf)
            segments = []
            remaining = max_chars
            reasons = ['page_limit'] if page_count > max_pages else []
            for index in range(min(page_count, max_pages)):
                text = pdf.load_page(index).get_text('text')
                if len(text) > remaining:
                    text = text[:remaining]
                    reasons.append('character_limit')
                segments.append({'page': index + 1, 'text': text})
                remaining -= len(text)
                if remaining <= 0:
                    if index + 1 < min(page_count, max_pages):
                        reasons.append('character_limit')
                    break
            return {'segments': segments, 'page_count': page_count, 'pages_read': len(segments), 'truncation': list(dict.fromkeys(reasons)), 'parser': 'PyMuPDF', 'parser_version': getattr(pymupdf, 'VersionBind', 'unknown')}
    except Exception:
        return {'error': 'parse_failed', 'message': 'PDF text parsing failed; no OCR or remote fallback attempted.'}


def as_langchain_documents(records):
    """Bridge to upstream LangChainDocumentLoader without exporting local paths.

    The GPTR caller must use langchain_documents/static content mode. local://
    references are citation IDs, never URLs to hand to a network scraper.
    """
    try:
        from langchain_core.documents import Document
    except ImportError:
        raise SourceError('unconfigured', 'Installed LangChain document types are required for GPTR integration.') from None
    documents = []
    for record in records:
        if not isinstance(record, dict) or record.get('platform') != 'local':
            raise ValueError('Expected normalized local document records')
        digest = record.get('sha256', '')
        if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
            raise ValueError('Local record must include a valid content hash')
        for segment in record.get('segments', []):
            if not isinstance(segment, dict) or not isinstance(segment.get('text'), str) or not segment['text'].strip():
                continue
            reference = 'local://' + digest
            if isinstance(segment.get('page'), int):
                reference += '#page=' + str(segment['page'])
            elif isinstance(segment.get('line_start'), int) and isinstance(segment.get('line_end'), int):
                reference += f"#lines={segment['line_start']}-{segment['line_end']}"
            documents.append(Document(page_content=segment['text'], metadata={'title': reference, 'source': reference, 'sha256': digest}))
    return documents


class LocalFiles:
    def __init__(self, allowed_roots, *, max_files=10, max_file_bytes=10_000_000, max_total_bytes=25_000_000, max_pages=50, max_chars=100_000, parse_timeout=20):
        if not isinstance(allowed_roots, (list, tuple)) or not allowed_roots or len(allowed_roots) > 20:
            raise SourceError('unconfigured', 'Provide 1 to 20 explicitly authorized local roots.')
        limits = [(max_files, 1, 50), (max_file_bytes, 1, 25_000_000), (max_total_bytes, 1, 100_000_000), (max_pages, 1, 200), (max_chars, 1, 500_000), (parse_timeout, 1, 60)]
        if any(isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high for value, low, high in limits):
            raise ValueError('Invalid bounded local parsing limits')
        self.roots = []
        for value in allowed_roots:
            path = _absolute_local(value)
            _reject_links(path)
            if not path.is_dir():
                raise SourceError('unconfigured', 'An authorized root must be an existing local directory.')
            self.roots.append(path.resolve(strict=True))
        self.max_files, self.max_file_bytes, self.max_total_bytes = max_files, max_file_bytes, max_total_bytes
        self.max_pages, self.max_chars, self.parse_timeout = max_pages, max_chars, parse_timeout

    async def _pdf(self, content):
        try:
            process = await asyncio.create_subprocess_exec(sys.executable, '-m', 'research_service.local', '--pdf-worker', str(self.max_pages), str(self.max_chars), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        except OSError:
            raise SourceError('unconfigured', 'Local PDF worker could not start.') from None
        try:
            stdout, _ = await asyncio.wait_for(process.communicate(content), self.parse_timeout)
        except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
            if process.returncode is None:
                process.kill()
            await process.communicate()
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise SourceError('timeout', 'Local PDF parser exceeded its time limit and was stopped.') from None
        if process.returncode:
            raise SourceError('parse_failed', 'Local PDF parser failed; diagnostic output withheld.')
        try:
            result = json.loads(stdout)
        except (ValueError, UnicodeError):
            raise SourceError('parse_failed', 'Local PDF parser returned an invalid response.') from None
        if not isinstance(result, dict):
            raise SourceError('parse_failed', 'Local PDF parser returned an invalid response.')
        if result.get('error'):
            raise SourceError(result['error'], result['message'])
        return result

    async def read(self, file, query='', *, byte_limit=None):
        path = _absolute_local(file)
        _within(path, self.roots)
        if byte_limit is not None and (isinstance(byte_limit, bool) or not isinstance(byte_limit, int)):
            raise ValueError('Local remaining byte budget must be an integer')
        limit = min(self.max_file_bytes, self.max_total_bytes) if byte_limit is None else min(self.max_file_bytes, self.max_total_bytes, byte_limit)
        if limit <= 0:
            raise SourceError('limit_exceeded', 'The selected-file byte budget is exhausted.')
        # Cancellation is prompt at await; the in-flight local read may finish,
        # but is bounded and cannot trigger parsing or subsequent reads afterward.
        content, location, extension = await asyncio.to_thread(_read_selected, path, self.roots, limit)
        await asyncio.sleep(0)
        digest = hashlib.sha256(content).hexdigest()
        try:
            if extension == '.pdf':
                parsed = await self._pdf(content)
            else:
                try:
                    text = content.decode('utf-8-sig')
                except UnicodeDecodeError:
                    raise SourceError('encoding_error', 'Selected text is not UTF-8; convert explicitly before retrying.') from None
                if '\x00' in text:
                    raise SourceError('parse_failed', 'Selected text contains binary NUL data.')
                reasons = ['character_limit'] if len(text) > self.max_chars else []
                text = text[:self.max_chars]
                parsed = {'segments': [{'line_start': 1, 'line_end': max(1, len(text.splitlines())), 'text': text}], 'page_count': None, 'pages_read': None, 'truncation': reasons, 'parser': 'utf-8-sig', 'parser_version': sys.version.split()[0]}
        except SourceError as exc:
            exc.bytes_read = len(content)  # Failed parsing still consumes read budget.
            raise
        description = '\n\n'.join(segment['text'] for segment in parsed['segments'])
        empty = not description.strip()
        return dict(document_id='local:' + digest, original_id=digest, platform='local',
                    url='local://' + digest, title=location['file_name'], author=None,
                    published_at=None, fetched_at=now(), query=query, description=description,
                    read_depth='no_extractable_text' if empty else 'partial_text' if parsed['truncation'] else 'pdf_text_layer' if extension == '.pdf' else 'full_text',
                    extraction_scope='text_layer_only' if extension == '.pdf' else 'text',
                    extraction_status='no_extractable_text' if empty else 'partial' if parsed['truncation'] else 'success',
                    sha256=digest, bytes_read=len(content), location=location,
                    segments=parsed['segments'], page_count=parsed['page_count'], pages_read=parsed['pages_read'],
                    truncation=parsed['truncation'], parser=parsed['parser'], parser_version=parsed['parser_version'],
                    backend_version=BACKEND_VERSION, raw=None,
                    gaps=['No extractable text; OCR was not attempted.'] if empty else ['Extraction stopped at configured limits.'] if parsed['truncation'] else [])

    async def load(self, files, query=''):
        if not isinstance(files, (list, tuple)) or not 1 <= len(files) <= self.max_files:
            raise SourceError('invalid_selection', 'Provide an explicit nonempty file list within the configured count limit.')
        # Validate all selections before any read. A directory is not a wildcard.
        selected = [_absolute_local(file) for file in files]
        for path in selected:
            _within(path, self.roots)
            if path.is_dir():
                raise SourceError('invalid_selection', 'Select files individually; directory recursion is disabled.')
        docs, failures, consumed = [], [], 0
        seen = set()
        for index, path in enumerate(selected):
            await asyncio.sleep(0)
            key = os.path.normcase(str(path))
            if key in seen:
                continue
            seen.add(key)
            try:
                doc = await self.read(path, query, byte_limit=self.max_total_bytes - consumed)
                docs.append(doc)
                consumed += doc['bytes_read']
            except SourceError as exc:
                consumed += getattr(exc, 'bytes_read', 0)
                failures.append({'selection_index': index, 'status': exc.status, 'error': exc.message})
        return {'documents': docs, 'failures': failures, 'selected_count': len(files), 'bytes_read': consumed, 'network_calls': 0}


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] != '--pdf-worker':
        raise SystemExit(2)
    pages, chars = int(sys.argv[2]), int(sys.argv[3])
    if not 1 <= pages <= 200 or not 1 <= chars <= 500_000:
        raise SystemExit(2)
    data = sys.stdin.buffer.read(25_000_001)
    if len(data) > 25_000_000:
        raise SystemExit(2)
    result = _parse_pdf_bytes(data, pages, chars)
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode('utf-8'))
