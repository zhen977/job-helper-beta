"""模拟模型返回，不花额度；真正的课程接口请课前另测。"""
import json
import unittest
from pathlib import Path
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from core.models import REQUIRED_FIELDS, validate_result, ResultFormatError
from core.extractor import ModelCallError, extract_job_info

GOOD = dict.fromkeys(REQUIRED_FIELDS, '未提及')
GOOD.update(company='测试企业', position='维修员；测试员', headcount='维修员：8人；测试员：4人')


class Checks(unittest.TestCase):
    def setUp(self):
        p = patch('core.extractor.request_model', return_value=json.dumps(GOOD))
        self.ai = p.start()
        self.addCleanup(p.stop)
        self.page = AppTest.from_file(str(Path(__file__).with_name('app.py'))).run()
        self.page.segmented_control(key="view").set_value("资料管理视图").run()

    def click(self, label):
        next(b for b in self.page.button if b.label == label).click().run()
        self.assertFalse(self.page.exception)

    def extract(self):
        self.page.text_area(key='input_text').set_value('一份企业招聘原文').run()
        self.click('开始提取')

    def test_edit_confirm_resume_cancel(self):
        self.extract()
        self.page.text_area(key='edit_headcount').set_value('维修员：9人；测试员：4人').run()
        self.click('确认结果')
        self.assertEqual(len(self.page.session_state['confirmed']), 14)
        self.assertEqual(self.page.session_state['ai_result']['headcount'], GOOD['headcount'])
        self.page.run()
        self.click('继续修改')
        self.assertEqual(self.page.text_area(key='edit_headcount').value,'维修员：9人；测试员：4人')
        self.click('取消本次结果')
        self.assertIsNone(self.page.session_state.get('confirmed') if hasattr(self.page.session_state, 'get') else self.page.session_state.filtered_state.get('confirmed'))
        self.assertEqual(self.ai.call_count,1)

    def test_blank_and_invalid(self):
        self.click('开始提取')
        self.ai.assert_not_called()
        self.extract()
        self.page.text_input(key='edit_company').set_value(' ').run()
        self.click('确认结果')
        self.assertTrue(self.page.error)
        self.assertIsNone(self.page.session_state['confirmed'])
        with self.assertRaises(ValueError):
            extract_job_info(' ')

    def test_stale_failure_recovery(self):
        self.extract()
        self.click('确认结果')
        self.page.text_area(key='input_text').set_value('另一份原文').run()
        self.assertTrue(next(b for b in self.page.button if b.label=='继续修改').disabled)
        self.ai.side_effect = ModelCallError('模拟失败')
        self.click('开始提取')
        self.assertTrue(self.page.session_state['extract_blocked'])
        self.assertEqual(self.page.session_state['source_text'],'一份企业招聘原文')
        self.ai.side_effect = None
        self.click('开始提取')
        self.assertFalse(self.page.session_state['extract_blocked'])
        self.assertIsNone(self.page.session_state['confirmed'])
        self.assertEqual(self.page.session_state['source_text'],'另一份原文')

    def test_schema_and_parser(self):
        self.assertIs(validate_result(GOOD), GOOD)
        invalid = [[], {**GOOD,'extra':'x'}, {**GOOD,'headcount':12}, {**GOOD,'skills':' '},
                   {k:v for k,v in GOOD.items() if k!='major'}]
        for value in invalid:
            with self.assertRaises(ResultFormatError):
                validate_result(value)
        self.ai.return_value = '```json\n'+json.dumps(GOOD)+'\n```'
        self.assertEqual(extract_job_info('原文'), GOOD)
        self.ai.return_value = '不是JSON'
        with self.assertRaises(ResultFormatError):
            extract_job_info('原文')


if __name__ == '__main__':
    unittest.main()
