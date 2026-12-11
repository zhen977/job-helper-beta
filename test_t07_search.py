"""T07 业务验收。每项测试使用独立临时库，无需 API。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest
from unittest.mock import patch

from core import storage
from core.excel_importer import parse_excel
from core.models import REQUIRED_FIELDS


class SearchTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(storage, 'DB_PATH', Path(temp.name)/'jobs.db'))
        storage.init_db()
        workbook = Path(__file__).parent/'materials'/'T07_检索挑战_6条.xlsx'
        self.rows = parse_excel(workbook.read_bytes())
        self.assertEqual(storage.import_jobs(self.rows)['added'], 6)
        saved = {row['company']: row for row in storage.list_jobs()}
        self.ids = [saved[row['company']]['id'] for row in self.rows]

    def assert_hits(self, hits, *indexes):
        self.assertEqual([row['id'] for row in hits],
                         sorted((self.ids[i] for i in indexes), reverse=True))

    def test_keyword_and_order(self):
        self.assert_hits(storage.search_jobs('  Python  '), 0, 2, 3, 4)
        self.assert_hits(storage.search_jobs('python'), 0, 2, 3, 4)
        self.assertNotIn('Python', storage.get_job(self.ids[2])['skills'])

    def test_location(self):
        self.assert_hits(storage.search_jobs(location='深圳市南山区'), 0, 1, 3)
        self.assert_hits(storage.search_jobs(location='未提及'), 5)
        self.assert_hits(storage.search_jobs(location=' 深圳 '), 0, 1, 3)
        locations = storage.list_locations()
        self.assertEqual(set(locations), {row['location'] for row in self.rows})
        self.assertEqual(len(locations), len(set(locations)))

    def test_and_including_combined_location_value(self):
        self.assert_hits(storage.search_jobs('Python', '深圳市南山区'), 0, 3)
        # 复合地点命中说明找到了资料，仍需查看北京和深圳各自对应的岗位。
        self.assert_hits(storage.search_jobs('Python', self.rows[3]['location']), 3)
        self.assert_hits(storage.search_jobs('Python', '广州市天河区'), 2)
        self.assert_hits(storage.search_jobs('JavaScript', '深圳市南山区'))

    def test_phrase_and_no_conditions(self):
        self.assertIn('Excel', self.rows[0]['raw_text'])
        self.assert_hits(storage.search_jobs('Python Excel'))
        self.assert_hits(storage.search_jobs('不存在的招聘关键词'))
        self.assert_hits(storage.search_jobs('   '))

    def test_fields_and_literal_symbols(self):
        fields = dict.fromkeys(REQUIRED_FIELDS, '未提及')
        fields.update(company='甲公司', position='乙助理', skills='丙技能',
                      qualifications='仅任职要求藏词', duties='仅职责藏词',
                      salary_text='仅薪资藏词', application_info='仅投递藏词')
        record_id = storage.save_job('丁原文，有 50% 和 job_id', fields, '仅来源藏词')
        for term in ('甲公司','乙助理','丙技能','丁原文','%','_'):
            self.assertEqual([r['id'] for r in storage.search_jobs(term)], [record_id])
        for term in ('仅任职要求藏词','仅职责藏词','仅薪资藏词','仅投递藏词','仅来源藏词'):
            self.assert_hits(storage.search_jobs(term))

    def test_originals_and_read_only(self):
        before = storage.list_jobs()
        for expected, record_id in zip(self.rows, self.ids):
            record = storage.get_job(record_id)
            self.assertEqual({name:record[name] for name in expected}, expected)
        storage.search_jobs('Python')
        storage.list_locations()
        self.assertEqual(storage.list_jobs(), before)

    def test_failure_is_not_empty_result(self):
        # 用不存在的父目录触发真实 SQLite 读取失败，不依赖私有连接函数。
        with patch.object(storage, 'DB_PATH', storage.DB_PATH.parent/'missing'/'jobs.db'):
            with self.assertRaises((storage.StorageError, sqlite3.Error)):
                storage.search_jobs('Python')






class RealDataTests(unittest.TestCase):
    def test_201_records(self):
        with TemporaryDirectory() as tmp, patch.object(storage, 'DB_PATH', Path(tmp)/'test.db'):
            storage.init_db()
            file = next((Path(__file__).parent/'materials').glob('*201条*16字段.xlsx'))
            rows = parse_excel(file.read_bytes())
            self.assertEqual(storage.import_jobs(rows)['added'], 201)
            before = storage.list_jobs()
            for keyword, location, count in [
                ('JAVA','',1), ('java','',1), ('Java开发','',1),
                ('Java 开发','',0), ('Python','',0),
                ('','深圳',1), ('','南山',0), ('南山','',18),
                ('乐有家','深圳',1), ('Java','深圳',0),
                ('','未提及',200), ('','   ',0)
            ]:
                with self.subTest(keyword=keyword, location=location):
                    self.assertEqual(len(storage.search_jobs(keyword, location)), count)
            self.assertIn('乐有家', storage.search_jobs('乐有家','深圳')[0]['company'])
            self.assertIn('高新兴', storage.search_jobs('Java')[0]['company'])
            self.assertEqual(storage.list_jobs(), before)
