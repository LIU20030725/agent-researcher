"""Check separately cited thresholds, literal values and compact rendering."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from research_service.native_report_visuals import VisualItem, _evidence_units, chart_png
from research_service.native_visual_quantity import quantity_specs
from research_service.source_images import raster


SOURCE = 'https://example.org/notice'
OTHER = 'https://example.org/another-notice'
CLAUSE = '2.7 系统效率：高压接入系统效率不低于80.6%，低压接入系统效率不低于81.6%。'
REPORT = f'''# 技术要求

## 接入要求

| 指标 | 门槛 |
| --- | --- |
| 高压接入系统效率 | 不低于80.6%。[公告]({SOURCE}) |
| 低压接入系统效率 | 不低于81.6%。[公告]({SOURCE}) |
'''


class QuantityCharts(unittest.TestCase):
    def specs(self, clause=CLAUSE, report=REPORT):
        task = {'report': report, 'sources': [{'url': SOURCE, 'content': clause},
                                            {'url': OTHER, 'content': '附录另列检测方法。'}]}
        return list(quantity_specs(task))

    def test_saved_source_values_and_rendering(self):
        spec, = self.specs()
        item = VisualItem(**spec).model_dump()
        self.assertEqual(item['title'], '系统效率的最低要求')
        self.assertEqual(item['heading'], '接入要求')
        self.assertEqual(item['source_urls'], [SOURCE])
        self.assertEqual([(row['label'], row['value']) for row in item['rows']], [('高压接入', 80.6), ('低压接入', 81.6)])
        for row in item['rows']:
            self.assertIn(row['evidence_text'], CLAUSE)
            self.assertTrue(_evidence_units(item, row))
        self.assertFalse(_evidence_units(item, dict(item['rows'][0], evidence_text='版本号80.6，效率81.6%。')))
        _, width, height = raster(chart_png(item), 'image/png')
        self.assertEqual((width, height), (885, 366))

    def test_incompatible_or_unbound_values_skip_the_chart(self):
        self.assertEqual(self.specs(CLAUSE.replace('不低于81.6%', '不高于81.6%')), [])
        self.assertEqual(self.specs(CLAUSE.replace('低压接入系统效率', '低压接入组件效率')), [])
        self.assertEqual(self.specs(report=REPORT.replace(f'81.6%。[公告]({SOURCE})', f'81.6%。[公告]({OTHER})')), [])


if __name__ == '__main__':
    unittest.main()
