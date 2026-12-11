"""T08 过关测试。用临时数据库和模拟模型，不调用课程 API。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from core import qa, storage
from core.excel_importer import parse_excel
from core.models import REQUIRED_FIELDS


class QATests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(storage, "DB_PATH", Path(temp) / "qa.db"))
        storage.init_db()
        self.fields = dict.fromkeys(REQUIRED_FIELDS, "未提及")
        self.original = "岗位：开发实习生\n要求：熟悉 Spring。"
        self.record_id = storage.save_job(self.original, self.fields, "第一份来源")
        self.other_id = storage.save_job("要求：沟通能力。", self.fields, "第二份来源")

    def response(self, evidence, answer="需要熟悉 Spring。"):
        return json.dumps({"answer": answer, "evidence": evidence, "uncertainty": ""})

    def test_selected_document_and_model_message(self):
        before = storage.list_jobs()
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.response(["熟悉 Spring"])))])
        with patch.object(qa, "_get_client_and_model", return_value=(client, "mock-model")):
            document, result = qa.answer_from_document(self.record_id, "  有什么要求？  ")
        self.assertEqual(document["id"], self.record_id)
        self.assertEqual(document["source"], "第一份来源")
        self.assertEqual(result["evidence"], ["熟悉 Spring"])
        client.chat.completions.create.assert_called_once()
        messages = client.chat.completions.create.call_args.kwargs["messages"]
        self.assertEqual([msg["role"] for msg in messages], ["system", "user"])
        self.assertEqual(json.loads(messages[1]["content"]),
                         {"raw_text": self.original, "question": "有什么要求？"})
        self.assertEqual(storage.list_jobs(), before)

    def test_switch_document_reads_its_own_source(self):
        with patch.object(qa, "request_answer", return_value=self.response(["沟通能力"], "需要沟通能力。")):
            document, _ = qa.answer_from_document(self.other_id, "有什么要求？")
        self.assertEqual((document["id"], document["source"]), (self.other_id, "第二份来源"))

    def test_no_evidence_masks_unsupported_answer(self):
        result = qa.validate_answer(self.response([], "现在还有八个空缺。"), self.original)
        self.assertEqual(result["answer"], "无法从这份原文确认")
        self.assertEqual(result["evidence"], [])

    def test_invalid_responses(self):
        for payload in (
            "不是 JSON", self.response([""]), self.response(["  "]),
            self.response(["沟通能力"]), self.response(["熟悉 Spring"], "  "),
            self.response("熟悉 Spring"), self.response([17]),
        ):
            with self.subTest(payload=payload), self.assertRaises(qa.QAError):
                qa.validate_answer(payload, self.original)

    def test_invalid_inputs_never_call_model(self):
        with patch.object(qa, "request_answer") as ask:
            for record_id, question in [(self.record_id, "  "), (-1, "问题？")]:
                with self.subTest(record_id=record_id), self.assertRaises(qa.QAError):
                    qa.answer_from_document(record_id, question)
            for text in ["   ", "字" * (qa.MAX_DOC_CHARS + 1)]:
                with patch.object(qa, "get_job", return_value={"raw_text": text}):
                    with self.assertRaises(qa.QAError):
                        qa.answer_from_document(self.record_id, "问题？")
            ask.assert_not_called()

    def test_model_failure_has_plain_message(self):
        with patch.object(qa, "_get_client_and_model", side_effect=RuntimeError("模拟内部配置")):
            with self.assertRaisesRegex(qa.QAError, "调用模型失败") as err:
                qa.answer_from_document(self.record_id, "问题？")
        self.assertNotIn("模拟内部配置", str(err.exception))

    def test_classroom_workbook(self):
        workbook = Path(__file__).parent / "materials" / "招聘资料_地址核实版.xlsx"
        self.assertEqual(storage.import_jobs(parse_excel(workbook.read_bytes()))["added"], 201)
        self.assertEqual(len(storage.search_jobs("南山")), 18)
        self.assertEqual(len(storage.search_jobs(location="南山")), 13)
        hit, = storage.search_jobs("Java", "南山")
        document = qa.prepare_context(hit["id"], "在哪上班？")
        self.assertEqual(document["location"], "广东省深圳市南山区")
        self.assertEqual(len(document["raw_text"]), 2909)
        for quote in ["Spring Boot等Spring家族框架", "深圳高新兴地址：深圳市南山区"]:
            self.assertIn(quote, document["raw_text"])
