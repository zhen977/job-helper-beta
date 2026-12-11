"""验证双视图布局与切换状态。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from core import storage
from core.models import REQUIRED_FIELDS


class T10Views(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(storage, "DB_PATH", Path(directory) / "jobs.db"))
        storage.init_db()
        fields = dict.fromkeys(REQUIRED_FIELDS, "未提及")
        fields.update(company="课堂测试企业", position="软件测试实习生", location="深圳")
        self.record_id = storage.save_job("课堂测试原文，实习期薪资为每月 5000 元。", fields, "课堂样例")
        self.page = AppTest.from_file(str(Path(__file__).with_name("app.py"))).run()
        self.assertFalse(self.page.exception)

    def switch(self, view):
        self.page.segmented_control(key="view").set_value(view).run()
        self.assertFalse(self.page.exception)

    def test_default_search_view_and_return_to_selected_record(self):
        self.assertEqual(self.page.segmented_control(key="view").value, "求职者视图")
        self.assertFalse(self.page.tabs)
        self.page.text_input(key="t07_keyword").set_value("课堂测试").run()
        self.page.button(key="t07_search").click().run()
        self.page.selectbox(key="t08_record").set_value(self.record_id).run()
        self.assertIn("查看原文", [item.label for item in self.page.expander])

        self.switch("资料管理视图")
        self.assertEqual([tab.label for tab in self.page.tabs], ["单份录入", "Excel 批量导入", "历史资料"])
        self.switch("求职者视图")
        self.assertEqual(self.page.text_input(key="t07_keyword").value, "课堂测试")
        self.assertEqual(self.page.selectbox(key="t08_record").value, self.record_id)

        self.page.text_input(key="t07_keyword").set_value("改了关键词").run()
        self.assertFalse(self.page.selectbox)
        self.assertTrue(any("请重新搜索" in message.value for message in self.page.info))

    def test_unsaved_input_survives_view_switch(self):
        self.switch("资料管理视图")
        self.page.text_area(key="input_text").set_value("这条原文还没提取。").run()
        self.page.text_input(key="source_note").set_value("课堂通知").run()
        self.switch("求职者视图")
        self.switch("资料管理视图")
        self.assertEqual(self.page.text_area(key="input_text").value, "这条原文还没提取。")
        self.assertEqual(self.page.text_input(key="source_note").value, "课堂通知")
        self.assertEqual(len(storage.list_jobs()), 1)
