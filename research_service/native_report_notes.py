"""Explicit report remarks, without reclassifying substantive conclusions."""
_EXPLICIT = ('备注：', '日期说明：', '口径说明：', '阅读范围：', '来源说明：')
_LEGACY = ('研究时间窗口为', '文献元数据校注：')


def mark_report_notes(root):
    """Add a presentation class only; leave text, links and heading anchors intact."""
    count = 0
    for tag in root.find_all(['p', 'blockquote']):
        if tag.find_parent(['table', 'li', 'blockquote', 'figure', 'pre', 'code']):
            continue
        text = tag.get_text().strip()
        prefixes = _EXPLICIT if tag.name == 'blockquote' else _LEGACY
        if text.startswith(prefixes):
            classes = list(tag.get('class', []))
            if 'native-report-note' not in classes:
                tag['class'] = [*classes, 'native-report-note']
            count += 1
    return count


REPORT_NOTE_CSS = '.native-report-note{font-size:.9em;line-height:1.7;color:#6f665d;border-left:1px solid #c9beaa;padding:4px 0 4px 12px;margin:1.2em 0;box-shadow:none;font-style:normal}.native-report-note p{font-size:inherit;color:inherit;margin:.35em 0}.native-report-note a,.native-report-note a.native-citation{font-size:inherit;color:inherit}.native-report-note a:hover,.native-report-note a:focus{color:#433b33;text-decoration:underline}'
