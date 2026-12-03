"""Normal task finalization with isolated SQLite, child worker and image transport."""
import asyncio
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import uuid

from bs4 import BeautifulSoup
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from offline_transport_guard import deny_external_network
from research_service.native_auto_visuals import collect_report_visuals
from research_service.native_images import NativeImages
from research_service.native_pdf_runner import render_saved_pdf
from research_service.native_project_storage import render_html
from research_service.native_report_visuals import NativeReportVisuals, SaveReportVisuals, report_digest
from research_service.native_visual_render import markdown_with_visuals
from research_service.native_visual_comparison import price_evidence_specs
from research_service.native_research import NativeConflict, NativePlan, NativeResearch, NativeStart
from research_service.source_images import candidates
from research_service.storage import Store


PAGE = 'https://example.org/source'
VIDEO = 'https://www.bilibili.com/video/BV1kh41157Pv'
DENSITY_CASES = {
    'brief_density': ('brief', 3, 3, ['section_end']),
    'normal_density': ('research_report', 5, 5, ['section_end']),
    'detailed_density': ('detailed_report', 6, 7, ['after_intro', 'section_end']),
    'deep_density': ('deep', 7, 8, ['after_heading', 'after_intro', 'section_end']),
}
EXTENDED_CASES = {'extended_detailed': 'detailed_report', 'extended_deep': 'deep'}


class Process:
    def __init__(self, events):
        self.stdout = self.stdin = self
        self.events = iter(events)
        self.returncode = None

    def write(self, payload):
        assert json.loads(payload)['plan']

    async def drain(self):
        pass

    def close(self):
        pass

    async def readline(self):
        event = next(self.events, None)
        return (json.dumps(event) + '\n').encode() if event else b''

    async def wait(self):
        self.returncode = 0
        return self.returncode


def fixture_source(content, image_html='', url=PAGE):
    source = {'url': url, 'title': 'Device assembly source', 'platform': 'web', 'content': content}
    source['document_id'] = 'web:' + hashlib.sha256(url.encode()).hexdigest()
    source['image_candidates'] = candidates(BeautifulSoup(image_html, 'html.parser'), url, source['document_id'])
    return source


async def run_case(mode):
    image = Image.new('RGB', (480, 320), 'white')
    if mode != 'blank':
        ImageDraw.Draw(image).rectangle((40, 35, 390, 275), fill='navy')
    output = io.BytesIO()
    image.save(output, format='PNG')
    page_links = f'[Evidence]({PAGE})'
    extra_sources = []
    density_assets = {}
    diagram_count = 0
    if mode in EXTENDED_CASES:
        parts, sources = [], []
        for index in range(20):
            if index % 10 == 0:
                parts.append(f'## Assembly group {index // 10 + 1}\n\nThis parent introduces the topics.')
            url = f'https://example.org/assembly-{index}'
            path = f'/measured-assembly-{index}.png'
            density_assets[path] = 15 + 10 * index
            sources.append(fixture_source('Measured mounting points and drive alignment.',
                f'<figure><img src="{path}"><figcaption>Measured assembly {index} alignment</figcaption></figure>'
                '<figure><img src="/storefront.png"><figcaption>Product catalog exterior</figcaption></figure>', url))
            parts.append(f'### Assembly {index}\n\nThe measured assembly {index} alignment uses the cited mounting points. [Evidence]({url})')
            if mode == 'extended_detailed' and index < 13:
                graph = {'kind': 'flow', 'title': f'Assembly {index} structure', 'nodes': [{'id': 'assembly', 'label': 'Mounting points'}],
                         'edges': [], 'source_urls': [url]}
                parts[-1] += '\n\n```research-diagram\n' + json.dumps(graph) + '\n```'
                diagram_count += 1
        parts.append(f'### Unrelated note\n\nRelease dates are documented by [the linked page]({url}).')
        source, *extra_sources = sources
        report = '# Assembly guide\n\n' + '\n\n'.join(parts)
    elif mode in DENSITY_CASES:
        parts, sources = [], []
        for index, component in enumerate(('Motor', 'Gearbox', 'Clutch', 'Brake', 'Chassis')):
            url = f'https://example.org/source-{index}'
            names = ('a', 'duplicate', 'b', 'c') if index == 0 else ('a',)
            figures = []
            for offset, name in enumerate(names):
                path = f'/device-{index}-{name}.png'
                figures.append(f'<figure><img src="{path}"><figcaption>{component} assembly photo</figcaption></figure>')
                density_assets[path] = 20 + index * 45 + (0 if name == 'duplicate' else offset * 9)
            sources.append(fixture_source(f'{component} assembly details', ''.join(figures), url))
            details = f'{component} assembly details and mounting alignment. ' * (28 if index == 0 else 3)
            if index == 0:
                details += '\n\n' + f'{component} assembly validation and structural inspection. ' * 27
            parts.append(f'## {component} design\n\n{details}[Evidence]({url})')
        source, *extra_sources = sources
        report = '# Device report\n\n' + '\n\n'.join(parts)
    elif mode in ('price_evidence', 'cover_only_sensitive'):
        source = {'url': VIDEO, 'title': '家用录音设备的900元预算指南', 'content': '家用录音设备的900元预算指南。',
                  'platform': 'bilibili', 'original_id': 'BV1kh41157Pv', 'thumbnail_url': 'https://i0.hdslb.com/bfs/archive/cover.jpg'}
        report = f'# 渠道样本对比\n\n预算和成交价格按来源分别说明。[视频原文]({VIDEO})'
        if mode == 'price_evidence':
            extra_sources.append(fixture_source('二手录音笔挂牌价为380元。尚未证实成交金额为300元。'))
            report += f' [原帖]({PAGE})'
        report += '\n\n| 需求 | 观察 |\n| --- | --- |\n| 家用 | 继续调查 |\n'
    elif mode in ('chart', 'fallback'):
        prose = '两类接入条件的系统效率要求见表。'
        if mode == 'chart':
            report = f'# 技术比较\n\n{prose}\n\n| 指标 | 要求 | 来源 |\n| --- | --- | --- |\n| 高压接入系统效率 | 不低于80.6% | {page_links} |\n| 低压接入系统效率 | 不低于81.6% | {page_links} |\n'
        else:
            report = f'# 技术比较\n\n设备适用条件见表。\n\n| 设备 | 场景 | 来源 |\n| --- | --- | --- |\n| 设备 A | 室内 | {page_links} |\n| 设备 B | 室外 | {page_links} |\n| 设备 C | 室内 | {page_links} |\n'
        source = fixture_source('2.7 系统效率：高压接入系统效率不低于80.6%，低压接入系统效率不低于81.6%。', '<img src="/img/jiucuo.png" alt="纠错图标">')
    else:
        report = f'# Device assembly\n\nThe motor drive assembly uses the configuration documented by {page_links}.\n\n| Device | Service |\n| --- | --- |\n| Motor | Joint |\n'
        source = fixture_source('Device assembly with motor drive.', '<main><figure><img src="/bad.png"><figcaption>Device motor drive assembly configuration</figcaption></figure><figure><img src="/working.png"><figcaption>Device assembly photo</figcaption></figure></main>')
        if mode == 'blank':
            source['image_candidates'] = source['image_candidates'][1:]
        elif mode == 'github_direct':
            source = fixture_source('Device assembly with motor drive.', '<main>'
                '<figure><img src="/animation.gif"><figcaption>Device motor drive assembly configuration</figcaption></figure>'
                '<figure><img src="https://github.com/owner/repo/raw/main/images/working.png?raw=true">'
                '<figcaption>Device assembly photo</figcaption></figure></main>')
        elif mode == 'evidence_anchor':
            report = (f'# Executive summary\n\nReview the vendor manual. {page_links}'
                      f'\n\n## Motor mechanism\n\nThis section covers installation.'
                      f'\n\nThe motor drive assembly mounts as shown. {page_links}'
                      '\n\n## Validation\n\nInspect the result.')
            source = fixture_source('Device motor drive assembly', '<figure><img src="/working.png"><figcaption>Device motor drive assembly</figcaption></figure>')

    reads, exports = [], []
    reading, release = asyncio.Event(), asyncio.Event()

    class Web:
        async def _single(self, url):
            reads.append(url)
            if mode in DENSITY_CASES or mode in EXTENDED_CASES:
                raster = Image.new('RGB', (480, 320), 'white')
                ImageDraw.Draw(raster).rectangle((density_assets[url.removeprefix('https://example.org')], 35, 390, 275), fill='navy')
                data = io.BytesIO()
                raster.save(data, format='PNG')
                return 200, {'content-type': 'image/png'}, data.getvalue()
            if url.endswith('/bad.png'):
                reading.set()
                await release.wait()
                return 302, {}, b''
            assert url.endswith('/working.png')
            return 200, {'content-type': 'image/png'}, output.getvalue()

    async def spawn(*args, **kwargs):
        return Process([*({'event': 'source', 'source': item} for item in [source, *extra_sources]), {'event': 'report', 'markdown': report}])

    with tempfile.TemporaryDirectory() as directory:
        store = Store(str(Path(directory) / 'isolated.sqlite'))
        service = NativeResearch(store, spawn=spawn)
        service.images = NativeImages(service, Web)
        service.visuals = NativeReportVisuals(service, service.images)

        class Projects:
            def export_completed(self, task_id):
                task = service.get(task_id)
                assert task['status'] == 'completed'
                bundle = service.visuals.bundle(task_id)
                exports.append(render_html(task['report'], task['plan']['query'], task['sources'], [], visuals=bundle,
                                           report_type=task['plan']['report_type']))

        service.projects = Projects()
        try:
            report_type = EXTENDED_CASES.get(mode, DENSITY_CASES.get(mode, ('research_report',))[0])
            plan = service.create_plan(NativePlan(query='Text only fixture' if mode == 'text_only' else 'Fixture', outline=['Comparison'], sources=['web'],
                                                  include_visuals=False if mode == 'opt_out' else None, report_type=report_type))
            launched = await service.start(plan['plan_id'], NativeStart(expected_hash=plan['plan_hash'], idempotency_key=uuid.uuid4().hex, model='fixture', confirmed=True))
            task_id = launched['task_id']
            worker = service.workers[task_id]
            if mode == 'image':
                await asyncio.wait_for(reading.wait(), 3)
                assert service.get(task_id)['status'] != 'completed' and not exports
                try:
                    service.visuals.save(task_id, SaveReportVisuals(expected_plan_hash=plan['plan_hash'], expected_report_hash=report_digest(report), expected_revision=0, idempotency_key=uuid.uuid4().hex, confirmed=True, items=[]))
                except NativeConflict:
                    pass
                else:
                    raise AssertionError('Public write on a pending automatic report succeeded')
                release.set()
            await asyncio.wait_for(worker, 20 if mode in EXTENDED_CASES else 6)
            task = service.get(task_id)
            assert task['status'] == 'completed' and task['report'] == report
            assert 'visual_completion_pending' not in task
            diagnostic, = [event for event in task['events'] if event['event'] == 'visual_completion']
            manifest = service.visuals.get(task_id)
            assert len(exports) == 1
            figures = BeautifulSoup(exports[0], 'html.parser').select('[data-report-visual]')
            if mode in EXTENDED_CASES:
                assert manifest['report_type'] == report_type
                assert len(figures) == diagnostic['saved_count'] == len(reads) == 20
                assert len({item['original_image_sha256'] for item in manifest['items']}) == 20
                assert {item['heading'] for item in manifest['items']} == {f'Assembly {index}' for index in range(20)}
                assert all(f'Assembly {index}' in figure.find_previous_sibling('h3').get_text() for index, figure in enumerate(figures))
                assert len(BeautifulSoup(exports[0], 'html.parser').select('figure img')) == 20 + diagram_count
                pdf = await render_saved_pdf(task['report'], 'Assembly guide', task['sources'],
                                             visuals=service.visuals.bundle(task_id), report_type=report_type)
                import pymupdf
                with pymupdf.open(stream=pdf, filetype='pdf') as doc:
                    assert sum(len(page.get_image_info()) for page in doc) == 20 + diagram_count
                return
            if mode in DENSITY_CASES:
                _, expected_figures, expected_reads, motor_positions = DENSITY_CASES[mode]
                assert len(figures) == diagnostic['saved_count'] == expected_figures, (diagnostic, reads)
                assert len(reads) == diagnostic['image_get_count'] == expected_reads
                assert len({item['original_image_sha256'] for item in manifest['items']}) == expected_figures
                assert len({item['heading'] for item in manifest['items']}) == min(5, expected_figures)
                motor = [item for item in manifest['items'] if item['heading'] == 'Motor design']
                assert [item['position'] for item in motor] == motor_positions
                assert all(item['source_urls'] == ['https://example.org/source-0'] for item in motor)
                motor_figure_ids = {item['visual_id'] for item in motor}
                assert {figure['data-report-visual'] for figure in figures
                        if 'Motor design' in figure.find_previous_sibling('h2').get_text(strip=True)} == motor_figure_ids
                motor_figures = [figure for figure in figures if figure['data-report-visual'] in motor_figure_ids]
                assert all(figure.find_previous_sibling().name in ('h2', 'p') for figure in motor_figures)
                return
            if mode in ('opt_out', 'text_only'):
                assert not reads and not figures and manifest['revision'] == 0 and diagnostic['outcome'] == 'opted_out'
                return
            if mode == 'blank':
                assert not figures and manifest['revision'] == 0 and diagnostic['outcome'] == 'no_usable_asset'
                assert diagnostic['image_get_count'] == 1 and diagnostic['saved_count'] == 0
                record, = service.images.list(task_id)['requests']
                assert record['origin'] == 'report_automatic'
                return
            if mode == 'cover_only_sensitive':
                assert not reads and not figures and manifest['revision'] == 0
                assert diagnostic['candidate_count'] == 1 and diagnostic['outcome'] == 'no_matching_candidates'
                return
            visual, = manifest['items']
            figure, = figures
            assert figure.find_previous_sibling().name == 'p'
            if mode == 'evidence_anchor':
                assert visual['heading'] == 'Motor mechanism' and visual['position'] == 'section_end'
                assert 'motor drive assembly mounts' in figure.find_previous_sibling().get_text()
                assert 'Validation' in figure.find_next_sibling().get_text()
                return
            assert figure.find_next_sibling().name == 'table'
            assert PAGE in {anchor['href'] for anchor in figure.find_all('a')}
            if mode == 'image':
                assert reads == ['https://example.org/bad.png', 'https://example.org/working.png']
                assert visual['kind'] == 'image' and visual['original_image_url'].endswith('/working.png')
            elif mode == 'github_direct':
                assert reads == ['https://raw.githubusercontent.com/owner/repo/main/images/working.png']
                assert visual['original_image_url'] == 'https://github.com/owner/repo/raw/main/images/working.png?raw=true'
                assert diagnostic['candidate_count'] == 2 and diagnostic['ranked_count'] == 1
            elif mode == 'price_evidence':
                assert not reads and visual['kind'] == 'comparison' and visual['source_urls'] == [VIDEO, PAGE]
                assert visual['data_basis'] == 'literal_quotes_from_distinct_cited_sources'
                assert [(card['kind'], card['quote']) for card in visual['evidence_cards']] == [
                    ('budget', '家用录音设备的900元预算指南'), ('asking', '二手录音笔挂牌价为380元')]
                diagram = {'title': '预算和挂牌口径', 'kind': 'flow', 'nodes': [{'id': 'budget', 'label': '预算'}, {'id': 'ask', 'label': '挂牌价'}],
                           'edges': [], 'source_urls': [VIDEO, PAGE]}
                with_diagram = {**task, 'report': report + '\n```research-diagram\n' + json.dumps(diagram, ensure_ascii=False) + '\n```\n'}
                assert not list(price_evidence_specs(with_diagram))
            else:
                assert not reads and visual['kind'] == ('bar' if mode == 'chart' else 'comparison')
            if mode != 'price_evidence':
                assert visual['source_urls'] == [PAGE]
            assert diagnostic['outcome'] == 'saved' and diagnostic['saved_kinds'] == [visual['kind']]
            assert diagnostic['saved_count'] == 1 and diagnostic['image_get_count'] == len(reads)
            brief = f'# {visual["heading"]}\n\n- 判断\n\n- 条件\n\n- 下一步\n\n## 下一节\n'
            with_brief = markdown_with_visuals(brief, [visual], lambda item: 'image.png')
            assert with_brief.index('- 下一步') < with_brief.index('](image.png)') < with_brief.index('## 下一节')
            await collect_report_visuals(service.visuals, task)
            assert service.visuals.get(task_id) == manifest
        finally:
            release.set()
            for worker in list(service.workers.values()):
                worker.cancel()
            await asyncio.gather(*service.workers.values(), return_exceptions=True)
            store.db.close()


async def main():
    attempts = []
    with deny_external_network(attempts):
        for case in ('image', 'github_direct', 'evidence_anchor', 'chart', 'fallback', 'opt_out', 'text_only', 'blank', 'price_evidence', 'cover_only_sensitive', *DENSITY_CASES, *EXTENDED_CASES):
            await run_case(case)
    assert not attempts
    print('16 normal completion checks passed with no external requests.')


if __name__ == '__main__':
    asyncio.run(main())
