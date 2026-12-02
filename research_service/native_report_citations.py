"""Bind writer citation references to the original URLs in this run's evidence."""
from hashlib import sha256
import re

REFERENCE_PREFIX = 'research-source:'
REFERENCE_MARKER = re.compile(re.escape(REFERENCE_PREFIX), re.IGNORECASE)
REFERENCE_LINK = re.compile(
    r'(?<!!)\[(?P<label>[^\[\]\r\n]+)\]\((?P<angle><)?'
    r'(?P<reference>research-source:[a-f0-9]{16})(?(angle)>)\)'
)
MARKDOWN_ENTITY = re.compile(r'&(?=(?:[A-Za-z][A-Za-z0-9]+|#[xX]?[0-9a-fA-F]+);)')
CITATION_INSTRUCTIONS = (
    'Cite evidence beside each claim. Prefer the citation_reference value from the source metadata as the '
    'Markdown link destination: [source title](citation_reference value). Copy that value exactly, including '
    'its research-source: prefix. The report renderer will link it to the saved original. If an evidence '
    'entry has only a URL, copy the exact supplied URL. Use only these references and URLs in the report. '
)


def citation_reference(url):
    """Derive the reference from the saved URL so input order and retries cannot renumber it."""
    return REFERENCE_PREFIX + sha256(url.encode('utf-8')).hexdigest()[:16]


def report_urls(report):
    """Keep balanced URL parentheses; remove only closing Markdown delimiters."""
    urls = set()
    for match in re.finditer(r'https?://[^\s<>\]"\u3002]+', report):
        value = match.group(0)
        # A link destination may itself contain balanced parentheses. Stop at
        # its first unmatched ')' even when the next Markdown link is adjacent.
        depth = 0
        for index, char in enumerate(value):
            if char == '(':
                depth += 1
            elif char == ')':
                if depth == 0:
                    value = value[:index]
                    break
                depth -= 1
        urls.add(value)
    return urls


def resolve_report_citations(report, sources):
    """Resolve verified references and retain the legacy check for literal URLs."""
    known_urls = set(sources) | {alias for source in sources.values() for alias in source.get('aliases', [])}
    urls = report_urls(report)
    resolved = set()
    markdown = report
    if REFERENCE_MARKER.search(report):
        from markdown_it import MarkdownIt

        references = {}
        for url in sources:
            reference = citation_reference(url)
            references[reference] = None if reference in references else url
        parser = MarkdownIt('commonmark', {'html': False}).enable('table')
        link_destinations = {child.attrGet('href') for token in parser.parse(report)
                             for child in token.children or [] if child.type == 'link_open'}

        def replace(match):
            reference = match['reference']
            url = references.get(reference)
            if url is None or reference not in link_destinations:
                return match[0]
            resolved.add(url)
            url = MARKDOWN_ENTITY.sub('&amp;', url)
            # Angle delimiters preserve punctuation that would split an inline destination.
            if re.search(r'[()<>]', url):
                url = '<' + url.replace('<', '%3C').replace('>', '%3E') + '>'
            return f'[{match["label"]}]({url})'

        markdown = REFERENCE_LINK.sub(replace, report)
        if REFERENCE_MARKER.search(markdown):
            return markdown, 'report_unknown_source_citations'
    if not resolved and not urls.intersection(known_urls):
        return markdown, 'report_missing_source_citations'
    if urls.difference(known_urls):
        return markdown, 'report_unknown_source_citations'
    return markdown, None
