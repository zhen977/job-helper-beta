"""教师版页面验收，用模拟模型检查搜索与问答状态。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from core import qa, storage
from core.models import REQUIRED_FIELDS


class PageTests(unittest.TestCase):
    def test_answer_does_not_follow_new_selection_or_question(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(storage, "DB_PATH", Path(directory) / "page.db"))
        storage.init_db()
        fields = dict.fromkeys(REQUIRED_FIELDS, "未提及")
        first = storage.save_job("共同岗位，要求 Spring。", fields, "来源甲")
        second = storage.save_job("共同岗位，要求沟通。", fields, "来源乙")
        app = AppTest.from_file(str(Path(__file__).with_name("app.py"))).run()
        app.text_input(key="t07_keyword").set_value("共同岗位")
        app.button(key="t07_search").click().run()
        app.selectbox(key="t08_record").select(first)
        app.text_area(key="t08_question").set_value("需要什么？").run()

        def ask(quote):
            payload = json.dumps({"answer": "回答：" + quote,
                                  "evidence": [quote], "uncertainty": ""})
            with patch.object(qa, "request_answer", return_value=payload):
                app.button(key="t08_ask").click().run()
            self.assertFalse(app.exception)

        def shown(value):
            return any(value == node.value for node in app.text)

        ask("Spring")
        self.assertTrue(shown("回答：Spring"))
        app.selectbox(key="t08_record").select(second).run()
        self.assertFalse(shown("回答：Spring"))
        ask("沟通")
        self.assertTrue(shown("来源：来源乙"))
        app.text_area(key="t08_question").set_value("其他问题").run()
        app.text_area(key="t08_question").set_value("需要什么？").run()
        self.assertFalse(shown("回答：沟通"))
        ask("沟通")
        with patch.object(qa, "request_answer", side_effect=qa.QAError("调用模型失败")):
            app.button(key="t08_ask").click().run()
        self.assertFalse(shown("回答：沟通"))
        self.assertTrue(any("调用模型失败" in node.value for node in app.error))
        self.assertEqual(app.text_area(key="t08_question").value, "需要什么？")
        ask("沟通")
        app.text_input(key="t07_location").set_value("南山").run()
        self.assertFalse(shown("回答：沟通"))
        self.assertFalse(app.selectbox)
