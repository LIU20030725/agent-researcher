"""Source-bound, versioned visual supplements; never rewrites a saved report."""
import hashlib
import io
import json
import math
import re
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .native_research import NativeConflict
from .native_visual_limits import LEGACY_ITEM_LIMIT, MAX_IMAGE, extended_visuals, visual_bundle_bytes
from .storage import now
from .source_images import raster


class ChartRow(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    label: str = Field(min_length=1, max_length=120)
    series: str = Field(default='', max_length=80)
    value: float = Field(ge=0, allow_inf_nan=False)
    source_url: str = Field(min_length=1, max_length=2000)
    evidence_text: str = Field(min_length=1, max_length=2000)


class VisualItem(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    kind: Literal['image', 'bar', 'comparison']
    heading: str = Field(min_length=1, max_length=500)
    position: Literal['after_heading', 'after_intro', 'section_end'] = 'section_end'
    title: str = Field(min_length=1, max_length=180)
    caption: str = Field(default='', max_length=1200)
    source_urls: list[str] = Field(min_length=1, max_length=12)
    image_request_id: str | None = Field(default=None, pattern=r'^[a-f0-9]{32}$')
    crop: list[int] | None = Field(default=None, min_length=4, max_length=4)
    measure: str | None = Field(default=None, min_length=1, max_length=100)
    unit: str | None = Field(default=None, min_length=1, max_length=40)
    comparability_note: str | None = Field(default=None, min_length=1, max_length=1200)
    rows: list[ChartRow] | None = Field(default=None, min_length=1, max_length=24)


class SaveReportVisuals(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    expected_plan_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    expected_report_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(pattern=r'^[a-f0-9]{32}$')
    confirmed: Literal[True]
    items: list[VisualItem]


def report_digest(report):
    return hashlib.sha256(report.encode('utf-8')).hexdigest()


def headings(report):
    import markdown
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(markdown.markdown(report, extensions=['tables', 'fenced_code']), 'html.parser')
    return [tag.get_text().strip() for tag in soup.find_all(re.compile(r'^h[1-6]$'))]


def _numbers(text):
    values = set()
    for value in re.findall(r'(?<![\d.])[-+]?\d+(?:[,.]\d+)*(?:[eE][-+]?\d+)?', text):
        try:
            values.add(Decimal(value.replace(',', '')))
        except InvalidOperation:
            pass
    return values


def _unit_family(unit):
    value = re.sub(r'[\s.·⋅*]', '', unit).lower()
    if value in ('usd', '$', 'us$'): return 'usd'
    if value in ('cny', 'rmb', '元', '￥', '¥'): return 'cny'
    if value in ('nm', '牛米', '牛顿米'): return 'torque'
    if value in ('g', '克'): return 'g'
    if value in ('kg', '千克'): return 'kg'
    if value in ('rpm', 'r/min'): return 'speed'
    return value


def _evidence_units(item, row):
    family = _unit_family(item['unit'])
    if family == '%':
        percentages = re.findall(r'(?<![\d.])([-+]?\d+(?:\.\d+)?)\s*[%％]', row['evidence_text'])
        if Decimal(str(row['value'])) not in {Decimal(value) for value in percentages}:
            return False
    patterns = {'usd': r'USD|US\$|\$', 'cny': r'CNY|RMB|人民币|元|[￥¥]',
                '%': r'[%％]',
                'torque': r'N[\s.·⋅*]*m\b|牛[顿]?米', 'g': r'(?<![A-Za-z])g(?![A-Za-z])|克',
                'kg': r'(?<![A-Za-z])kg(?![A-Za-z])|千克', 'speed': r'rpm|r/min|转/分'}
    if not re.search(patterns.get(family, re.escape(item['unit'])), row['evidence_text'], re.I):
        return False
    measure = item['measure']
    for name, expected in ((r'price|cost|价格|售价|标价', ('usd', 'cny')), (r'torque|扭矩|力矩', ('torque',)),
                           (r'mass|weight|质量|重量', ('g', 'kg')), (r'speed|转速', ('speed',))):
        if re.search(name, measure, re.I) and family not in expected:
            return False
    series = row.get('series') or ''
    if re.search(r'额定|连续|rated|nominal|continuous', series, re.I) and not re.search(r'额定|连续|rated|nominal|continuous', row['evidence_text'], re.I):
        return False
    if re.search(r'峰值|peak', series, re.I) and not re.search(r'峰值|最大|peak|max', row['evidence_text'], re.I):
        return False
    return True


def chart_png(item):
    """Render finite, literal-evidence data with the installed local renderer."""
    import pymupdf
    rows = item['rows']
    if item['unit'] == '%' and all(not row.get('series') and row['value'] <= 100 and len(row['label']) <= 24 for row in rows):
        return _percentage_chart_png(item, pymupdf)
    groups = list(dict.fromkeys(row['label'] for row in rows))
    series = list(dict.fromkeys(row.get('series') or '' for row in rows))
    width, height = 920, 150 + len(groups) * max(48, 25 * len(series))
    colors = [(0.64, .29, .18), (.25, .49, .48), (.62, .51, .31), (.43, .40, .59)]
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    try:
        page.draw_rect(page.rect, color=None, fill=(.98, .96, .91))
        page.insert_text((28, 34), item['title'], fontname='china-s', fontsize=17)
        page.insert_text((28, 59), item['measure'] + ' (' + item['unit'] + ')', fontname='china-s', fontsize=11)
        for index, name in enumerate(series):
            if name:
                x = 275 + index * 155
                page.draw_rect((x, 45, x+12, 57), fill=colors[index % len(colors)], color=None)
                page.insert_text((x+18, 56), name, fontname='china-s', fontsize=10)
        maximum = max(row['value'] for row in rows) or 1
        y = 87
        for group in groups:
            page.insert_textbox((25, y, 225, y+max(40, 25*len(series))), group, fontname='china-s', fontsize=11)
            for index, name in enumerate(series):
                row = next((row for row in rows if row['label'] == group and (row.get('series') or '') == name), None)
                if row is None:
                    continue
                top = y + index * 25
                length = row['value'] / maximum * 550
                page.draw_rect((240, top, 240+max(.2, length), top+17), color=None, fill=colors[index % len(colors)])
                value = format(row['value'], '.2f') if _unit_family(item['unit']) in ('usd', 'cny') else format(row['value'], '.8g')
                page.insert_text((min(805, 248+length), top+14), value, fontsize=10)
            y += max(48, 25*len(series))
        page.insert_textbox((28, height-46, width-28, height-10), '根据已保存来源数据整理；比较条件见图注。', fontname='china-s', fontsize=10)
        return page.get_pixmap(matrix=pymupdf.Matrix(1.15, 1.15), alpha=False).tobytes('png')
    finally:
        doc.close()


def _percentage_chart_png(item, pymupdf):
    rows = item['rows']
    width, height = 590, 120 + 62 * len(rows)
    left, right = 26, width - 26
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    try:
        page.draw_rect(page.rect, color=None, fill=(.98, .96, .91))
        page.insert_textbox((left, 23, right, 72), item['title'], fontname='china-s', fontsize=25)
        y = 77
        for row in rows:
            value = f"{row['value']:.8g}%"
            page.insert_text((left, y+20), row['label'], fontname='china-s', fontsize=16)
            page.insert_text((right-pymupdf.get_text_length(value, fontsize=18), y+20), value, fontsize=18)
            track = (left, y+29, right, y+43)
            page.draw_rect(track, color=None, fill=(.88, .86, .81))
            if row['value']:
                end = left + (right - left) * row['value'] / 100
                page.draw_rect((left, y+29, end, y+43), color=None, fill=(.25, .49, .48))
            y += 62
        page.insert_text((left, y+12), '0%', fontsize=16)
        page.insert_text((right-pymupdf.get_text_length('100%', fontsize=16), y+12), '100%', fontsize=16)
        return page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False).tobytes('png')
    finally:
        doc.close()


class NativeReportVisuals:
    def __init__(self, native, images):
        self.native, self.store, self.images = native, native.store, images
        with self.store.lock, self.store.db:
            self.store.db.execute('CREATE TABLE IF NOT EXISTS native_report_visuals (task_id TEXT NOT NULL, revision INTEGER NOT NULL, request_key TEXT UNIQUE NOT NULL, data TEXT NOT NULL, PRIMARY KEY(task_id,revision))')

    @property
    def cache(self):
        return Path(self.store.path).parent / (Path(self.store.path).name + '.visuals')

    def get(self, task_id):
        task = self.native.get(task_id)
        report_type = task['plan'].get('report_type', 'research_report')
        with self.store.lock:
            row = self.store.db.execute('SELECT data FROM native_report_visuals WHERE task_id=? ORDER BY revision DESC LIMIT 1', (task_id,)).fetchone()
        if not row:
            return {'task_id': task_id, 'plan_hash': task['plan_hash'], 'report_hash': report_digest(task.get('report', '')), 'report_type': report_type, 'revision': 0, 'items': []}
        saved = json.loads(row[0])
        if saved['plan_hash'] != task['plan_hash'] or saved['report_hash'] != report_digest(task.get('report', '')):
            raise NativeConflict('Visual supplement belongs to a different report snapshot.')
        return {**saved, 'report_type': report_type}

    def save(self, task_id, request: SaveReportVisuals):
        return self._save(task_id, request)

    def save_automatic(self, task_id, request: SaveReportVisuals):
        return self._save(task_id, request, finalizing=True)

    def _save(self, task_id, request: SaveReportVisuals, *, finalizing=False):
        signature = {'task_id': task_id, **request.model_dump()}
        with self.store.lock, self.store.db:
            previous = self.store.db.execute('SELECT data FROM native_report_visuals WHERE request_key=?', (request.idempotency_key,)).fetchone()
            if previous:
                prior = json.loads(previous[0])
                if prior['request'] != signature:
                    raise NativeConflict('Visual request key belongs to another request.')
                return prior
            task = self.native.get(task_id)
            report_type = task['plan'].get('report_type', 'research_report')
            if not extended_visuals(report_type) and len(request.items) > LEGACY_ITEM_LIMIT:
                raise NativeConflict('This report type supports at most 16 visual items.')
            byte_limit = visual_bundle_bytes(report_type)
            is_finalizing = finalizing and task.get('visual_completion_pending') and task['status'] in ('running', 'pausing', 'paused')
            if (task['status'] != 'completed' and not is_finalizing) or not task.get('report'):
                raise NativeConflict('A completed saved report is required.')
            if task['plan_hash'] != request.expected_plan_hash or report_digest(task['report']) != request.expected_report_hash:
                raise NativeConflict('Report changed; reload before attaching visuals.')
            current = self.get(task_id)
            if current['revision'] != request.expected_revision:
                raise NativeConflict('Visual supplements changed; reload before saving.')
            names = headings(task['report'])
            lookup = {}
            for source in task['sources']:
                for url in [source['url'], *(source.get('aliases') or []), source.get('representative_url')]:
                    if isinstance(url, str):
                        lookup[url] = source
            items, total = [], 0
            for entry in request.items:
                item = entry.model_dump(exclude_none=True)
                if names.count(entry.heading) != 1 or len(set(entry.source_urls)) != len(entry.source_urls) or any(url not in lookup for url in entry.source_urls):
                    raise NativeConflict('Each visual needs one unique saved heading and saved source URLs.')
                if entry.kind == 'image':
                    if not entry.image_request_id or entry.rows or entry.measure or entry.unit or entry.comparability_note:
                        raise NativeConflict('Invalid source image specification.')
                    image = self.images.get(entry.image_request_id)
                    if image['task_id'] != task_id or image.get('status') != 'cached' or image['source_url'] not in entry.source_urls:
                        raise NativeConflict('Only this report cached source images may be inserted.')
                    data = self.images.content(entry.image_request_id)
                    if entry.crop:
                        from PIL import Image
                        x, y, w, h = entry.crop
                        with Image.open(io.BytesIO(data)) as original:
                            if min(x, y) < 0 or min(w, h) < 1 or x+w > original.width or y+h > original.height:
                                raise NativeConflict('Image crop is outside the cached source.')
                            output = io.BytesIO()
                            original.crop((x, y, x+w, y+h)).save(output, format='PNG')
                            data = output.getvalue()
                    item['original_image_sha256'] = image.get('sha256')
                    item['original_image_url'] = image['candidate']['url']
                elif entry.kind == 'comparison':
                    from itertools import chain
                    from .native_visual_comparison import comparison_png, comparison_specs, price_evidence_specs
                    if entry.image_request_id or entry.crop or entry.rows or entry.measure or entry.unit or entry.comparability_note:
                        raise NativeConflict('Invalid saved comparison specification.')
                    comparison = next((spec for spec in chain(price_evidence_specs(task), comparison_specs(task))
                                       if spec['heading'] == entry.heading and spec['source_urls'] == entry.source_urls and spec['column'] == entry.title), None)
                    if not comparison:
                        raise NativeConflict('Comparison needs a cited table in the saved report section.')
                    data = comparison_png(comparison)
                    if 'evidence_cards' in comparison:
                        item['data_basis'] = 'literal_quotes_from_distinct_cited_sources'
                        item['evidence_cards'] = comparison['evidence_cards']
                    else:
                        item['data_basis'] = 'saved_report_table_with_bound_sources'
                else:
                    if entry.image_request_id or entry.crop or not entry.rows or not entry.measure or not entry.unit or not entry.comparability_note:
                        raise NativeConflict('Charts need one measure, unit and explicit comparability conditions.')
                    pairs = [(row.label, row.series) for row in entry.rows]
                    series = {row.series for row in entry.rows}
                    if len(set(pairs)) != len(pairs) or len(series) > 4 or (len(series) > 1 and '' in series):
                        raise NativeConflict('Chart series must be explicit, unique and bounded.')
                    for row in entry.rows:
                        source = lookup.get(row.source_url)
                        if row.source_url not in entry.source_urls or not source or row.evidence_text not in source.get('content', '') or Decimal(str(row.value)) not in _numbers(row.evidence_text) or not _evidence_units(item, row.model_dump()):
                            raise NativeConflict('Chart data must quote a saved source containing the exact numeric value.')
                    data = chart_png(item)
                    item['data_basis'] = 'literal_saved_evidence_client_selected_not_independent_verification'
                clean, width, height = raster(data, 'image/png')
                if len(clean) > MAX_IMAGE or total + len(clean) > byte_limit:
                    raise NativeConflict('Visual content exceeds the local image budget.')
                total += len(clean)
                digest = hashlib.sha256(clean).hexdigest()
                self.cache.mkdir(parents=True, exist_ok=True)
                path = self.cache / (digest + '.png')
                if not path.exists():
                    path.write_bytes(clean)
                visual_id = uuid.uuid4().hex
                item.update(visual_id=visual_id, sha256=digest, width=width, height=height,
                            bytes=len(clean), mime_type='image/png', content_path=f'/api/native/tasks/{task_id}/visuals/{visual_id}/content',
                            compat_content_path=f'/api/native/images/{visual_id}/content')
                items.append(item)
            result = {'task_id': task_id, 'plan_hash': task['plan_hash'], 'report_hash': report_digest(task['report']),
                      'report_type': report_type, 'revision': current['revision'] + 1, 'created_at': now(), 'request': signature, 'items': items}
            self.store.db.execute('INSERT INTO native_report_visuals VALUES (?,?,?,?)', (task_id, result['revision'], request.idempotency_key, json.dumps(result, ensure_ascii=False)))
            return result

    def content(self, task_id, visual_id):
        task = self.native.get(task_id)
        item = None
        with self.store.lock:
            records = self.store.db.execute('SELECT data FROM native_report_visuals WHERE task_id=? ORDER BY revision DESC', (task_id,)).fetchall()
        for row in records:
            manifest = json.loads(row[0])
            if manifest['plan_hash'] != task['plan_hash'] or manifest['report_hash'] != report_digest(task.get('report', '')):
                continue
            item = next((item for item in manifest['items'] if item['visual_id'] == visual_id), None)
            if item:
                break
        if not item or not re.fullmatch(r'[a-f0-9]{64}', item.get('sha256', '')):
            raise KeyError(visual_id)
        path = self.cache / (item['sha256'] + '.png')
        try:
            data = path.read_bytes()
        except OSError:
            raise KeyError(visual_id) from None
        if len(data) > MAX_IMAGE or hashlib.sha256(data).hexdigest() != item['sha256']:
            raise KeyError(visual_id)
        return data

    def bundle(self, task_id):
        manifest = self.get(task_id)
        return [{**item, 'data': self.content(task_id, item['visual_id'])} for item in manifest['items']]

    def content_by_id(self, visual_id):
        """Read-only compatibility with an already-loaded image tool allowlist."""
        if not re.fullmatch(r'[a-f0-9]{32}', visual_id):
            raise KeyError(visual_id)
        with self.store.lock:
            rows = self.store.db.execute('SELECT task_id,data FROM native_report_visuals ORDER BY revision DESC').fetchall()
        for task_id, data in rows:
            if any(item.get('visual_id') == visual_id for item in json.loads(data)['items']):
                return self.content(task_id, visual_id)
        raise KeyError(visual_id)
