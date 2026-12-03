import unittest

from research_service.native_report_quality import assess_report_quality


class LengthContract(unittest.TestCase):
    def check(self, markdown, mode='deep'):
        plan = {'query': '研究', 'outline': ['背景', '术语表'], 'language': 'chinese', 'report_type': mode,
                'outline_tree': [{'title': '背景', 'children': [{'title': '方法'}, {'title': '应用'}]},
                                 {'title': '术语表'}]}
        quality, _ = assess_report_quality(markdown, plan, {})
        return quality.get('prose_length')

    def test_nested_leaves_and_exclusions(self):
        text = """# 标题
摘要很长。
## 背景
父节。
### 方法
数据说明。[资料](https://example.com)
> 引文不计。
### 应用
数据说明。
|字段|值|
|---|---|
|样本|35|

## 术语表
术语不计。
## 参考文献
参考文献不计。
"""
        result = self.check(text)
        self.assertEqual([leaf['units'] for leaf in result['leaves']], [4, 3])
        self.assertEqual(result['units'], 9)
        self.assertFalse(result['met'])
        self.assertEqual(result['minimum'], 5000)
        self.assertIsNone(self.check(text, 'brief'))

    def test_total_and_all_leaves_are_independent_gates(self):
        def body(start, stop):
            return ''.join(f'记录样本{n}对应的观察结果。' for n in range(start, stop))
        draft = '# 标题\n## 背景\n### 方法\n' + body(0, 500) + '\n### 应用\n'
        self.assertFalse(self.check(draft + '资料。')['met'])
        self.assertTrue(self.check(draft + body(500, 600))['met'])
        short = self.check(draft[:70], 'detailed_report')
        self.assertEqual((short['minimum'], short['leaves'][0]['minimum']), (3000, 300))


if __name__ == '__main__':
    unittest.main()