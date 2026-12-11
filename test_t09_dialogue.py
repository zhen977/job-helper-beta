"""T09 页面验收：临时数据库，截获真实组装的 API 请求。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest
from core import qa, storage
from core.models import REQUIRED_FIELDS


class DialogueTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(storage, "DB_PATH", Path(folder) / "test.db"))
        storage.init_db()
        self.ids = {}
        for name in ("高新兴", "优特利", "信步", "牛道"):
            roles = "AI产品测试员；硬件测试助理工程师"
            fields = dict.fromkeys(REQUIRED_FIELDS, "未提及")
            fields.update(company=name, position=roles if name != "高新兴" else "JAVA")
            raw = name + (" JAVA" if name == "高新兴" else " AI产品测试员3人，人工智能专业；硬件测试助理工程师2人，计算机专业")
            self.ids[name] = storage.save_job(raw, fields, name + "来源")
        self.client = Mock()
        self.call = self.client.chat.completions.create
        self.requests = []
        self.mode = "ok"

        def reply(**kwargs):
            req = json.loads(kwargs["messages"][1]["content"])
            self.requests.append(req)
            if self.mode == "fail":
                raise RuntimeError("模拟断网")
            clue = req["question"] + req.get("role_hint", "") + str(req.get("history", []))
            quote = "硬件测试助理工程师2人" if "硬件测试助理工程师" in clue else "AI产品测试员3人"
            if "专业" in req["question"]:
                quote = "计算机专业" if "硬件测试助理工程师" in clue else "人工智能专业"
            if "JAVA" in req["raw_text"]:
                quote = "JAVA"
            evidence = {"empty": [], "fake": ["从未出现的引文"]}.get(self.mode, [quote])
            payload = json.dumps(dict(answer=quote, evidence=evidence, uncertainty=""))
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=payload))])

        self.call.side_effect = reply
        self.enterContext(patch.object(qa, "_get_client_and_model", return_value=(self.client, "mock")))
        self.page = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=15).run()

    def button(self, label):
        return next(b for b in self.page.button if b.label == label)

    def search(self, word):
        self.page.text_input(key="t07_keyword").set_value(word).run()
        self.button("搜索资料").click().run()

    def ask(self, words):
        self.page.text_area(key="t08_question").set_value(words).run()
        self.page.button(key="t08_ask").click().run()
        self.assertFalse(self.page.exception)

    def select(self, name):
        self.page.selectbox(key="t08_record").select(self.ids[name]).run()

    def test_same_followup_two_different_roles(self):
        for role, count in (("AI产品测试员", "3"), ("硬件测试助理工程师", "2")):
            self.search("牛道")
            self.select("牛道")
            self.ask(role + "要求什么专业？")
            self.assertFalse(self.requests[-1].get("history"))
            self.ask("那当时招几人？")
            self.assertIn(role, self.requests[-1]["history"][-1]["question"])
            self.assertIn(role + count + "人", [node.value for node in self.page.text])
            self.button("开启新话题").click().run()
            self.assertFalse(self.page.selectbox)

    def test_second_and_clarifications(self):
        self.search("硬件测试")
        self.page.radio(key="scope").set_value("候选资料列表").run()
        self.ask("第二个呢？")
        self.assertEqual(self.page.selectbox(key="t08_record").value, self.ids["信步"])
        self.assertEqual(self.page.radio(key="scope").value, "当前资料")
        self.call.assert_not_called()
        self.ask("这份资料有哪些岗位？")
        self.assertIn("信步", self.requests[-1]["raw_text"])
        self.select("牛道")
        self.ask("第二个呢？")
        self.ask("我指搜索结果里的第二份资料")
        self.assertEqual(self.page.selectbox(key="t08_record").value, self.ids["信步"])
        self.ask("第二个呢？")
        self.ask("我指这家公司的第二个岗位")
        self.ask("硬件测试助理工程师")
        self.assertEqual(self.call.call_count, 1)
        self.ask("这个岗位当时招几人？")
        self.assertEqual(self.requests[-1]["role_hint"], "硬件测试助理工程师")
        self.button("开启新话题").click().run()
        self.search("Java")
        self.page.radio(key="scope").set_value("候选资料列表").run()
        self.ask("第二个呢？")
        self.assertTrue(any("只有 1 份资料" in n.value for n in self.page.info))
        self.page.radio(key="scope").set_value("当前资料").run()
        self.select("高新兴")
        self.ask("什么岗位？")
        self.assertFalse(self.requests[-1].get("history"))
        self.assertIn("高新兴", self.requests[-1]["raw_text"])

    def test_failed_turns_and_history_limit(self):
        self.search("牛道")
        self.select("牛道")
        self.ask("AI产品测试员要求什么专业？")
        for mode in ("fail", "empty", "fake"):
            self.mode = mode
            self.ask("失败问题" + mode)
        self.mode = "ok"
        self.ask("那当时招几人？")
        self.assertEqual([h["question"] for h in self.requests[-1]["history"]], ["AI产品测试员要求什么专业？"])
        self.ask("再核对一次")
        self.ask("再查原文")
        self.assertEqual(len(self.requests[-1]["history"]), 2)
        self.page.text_input(key="t07_keyword").set_value("Java").run()
        self.page.text_input(key="t07_keyword").set_value("牛道").run()
        self.assertFalse(self.page.selectbox)
