"""用模拟调用检查 T11 的定位、等待和反馈状态。"""
from contextlib import nullcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from core import qa, qa_page, storage
from core.models import REQUIRED_FIELDS
from core.ordinals import parse_list_order


class T11FeedbackTests(TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(storage, "DB_PATH", Path(folder) / "jobs.db"))
        storage.init_db()
        fields = dict.fromkeys(REQUIRED_FIELDS, "未提及")
        self.third = storage.save_job("课堂资料：实习期薪资为每月 4500 元。", fields, "样例丙")
        self.second = storage.save_job("课堂资料：实习期薪资为每月 5000 元。", fields, "样例甲")
        storage.save_job("课堂资料：实习期薪资为每月 6000 元。", fields, "样例乙")
        self.page = AppTest.from_file(str(Path(__file__).with_name("app.py"))).run()
        self.page.text_input(key="t07_keyword").set_value("课堂资料")
        self.page.button(key="t07_search").click().run()

    def ask(self, question):
        self.page.text_area(key="t08_question").set_value(question).run()
        self.page.button(key="t08_ask").click().run()
        self.assertFalse(self.page.exception)

    def test_locator_does_not_start_model_or_waiting(self):
        self.page.radio(key="scope").set_value("候选资料列表").run()
        payload = json.dumps({"answer": "每月 5000 元", "evidence": ["每月 5000 元"], "uncertainty": ""})
        with (
            patch.object(qa, "request_answer", return_value=payload) as model,
            patch.object(qa_page.st, "spinner", return_value=nullcontext()) as wait,
        ):
            self.ask("第二条资料")
            self.assertEqual(self.page.selectbox(key="t08_record").value, self.second)
            model.assert_not_called()
            wait.assert_not_called()

            self.ask("实习期薪资是多少？")
            model.assert_called_once()
            wait.assert_called_once_with(qa_page.WAITING_TEXT)
            self.assertTrue(any(node.value == "每月 5000 元" for node in self.page.text))

    def test_failure_keeps_question_and_removes_old_answer(self):
        self.page.selectbox(key="t08_record").set_value(self.second).run()
        question = "实习期薪资是多少？"
        payload = json.dumps({"answer": "原答案", "evidence": ["每月 5000 元"], "uncertainty": ""})
        with patch.object(qa, "request_answer", return_value=payload):
            self.ask(question)
        with patch.object(qa, "request_answer", side_effect=qa.QAError("模拟失败")):
            self.page.button(key="t08_ask").click().run()
        self.assertFalse(self.page.exception)
        self.assertEqual(self.page.text_area(key="t08_question").value, question)
        self.assertFalse(any(node.value == "原答案" for node in self.page.text))
        self.assertTrue(any("本次未能生成回答" in node.value for node in self.page.error))
        self.assertIn("查看原文", [node.label for node in self.page.expander])
        self.assertEqual(len(self.page.session_state["history"]), 1)

    def test_third_record_and_out_of_range_are_local(self):
        self.page.radio(key="scope").set_value("候选资料列表").run()
        with patch.object(qa, "request_answer") as model, patch.object(qa_page.st, "spinner") as wait:
            self.ask("第三个呢？")
            self.assertEqual(self.page.selectbox(key="t08_record").value, self.third)

            self.ask("第4条资料")
            self.assertTrue(any("只有 3 份资料" in node.value for node in self.page.info))
            self.assertEqual(self.page.selectbox(key="t08_record").value, self.third)

            self.ask("第二个呢？")
            self.assertTrue(any("岗位" in node.value and "搜索结果" in node.value for node in self.page.info))
            self.ask("第2条资料")
            self.assertEqual(self.page.selectbox(key="t08_record").value, self.second)
            self.ask("我指搜索结果里的第３份资料")
            self.assertEqual(self.page.selectbox(key="t08_record").value, self.third)
            model.assert_not_called()
            wait.assert_not_called()

    def test_position_parser_does_not_consume_salary_question(self):
        self.assertEqual(parse_list_order("第十条资料"), (10, True))
        self.assertEqual(parse_list_order("第二百五十三份资料"), (253, True))
        self.assertEqual(parse_list_order("第一千零二十个"), (1020, False))
        self.assertIsNone(parse_list_order("第三个岗位的薪资是多少"))
