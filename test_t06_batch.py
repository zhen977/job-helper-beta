"""复制到自己的练习副本根目录运行。所有写入只发生在临时数据库。"""
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from datetime import date
from io import BytesIO
from openpyxl import Workbook
import copy
import sqlite3
import tempfile
import unittest
from core import storage
from core.excel_importer import parse_excel, validate_rows, ImportValidationError
from core.models import REQUIRED_FIELDS

FIELDS = (*REQUIRED_FIELDS, 'raw_text', 'source')


def sample(number):
    result = dict.fromkeys(REQUIRED_FIELDS, '未提及')
    result.update(company=f'测试企业{number}', position='测试助理', raw_text=f'第{number}份测试原文', source='自动测试')
    return result


class BatchChecks(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        binding = patch.object(storage, 'DB_PATH', Path(directory.name)/'jobs.db')
        binding.start()
        self.addCleanup(binding.stop)
        storage.init_db()

    def test_01_twenty_then_repeat(self):
        rows = [sample(i) for i in range(20)]
        first = storage.import_jobs(rows)
        second = storage.import_jobs(rows)
        self.assertEqual((first['added'],first['after']), (20,20))
        self.assertEqual((second['added'],second['skipped'],second['after']), (0,20,20))
        stored = storage.list_jobs()
        self.assertEqual(len({r['id'] for r in stored}),20)
        self.assertEqual({tuple(r[k] for k in FIELDS) for r in stored},
                         {tuple(r[k] for k in FIELDS) for r in rows})

    def test_02_file_duplicates_and_company_batches(self):
        a = sample(1)
        b = dict(a, raw_text='同公司另一招聘批次')
        result = storage.import_jobs([a,a,b])
        self.assertEqual((result['added'],result['skipped']), (2,1))

    def test_03_bad_eighth_blocks_everything(self):
        rows = [sample(i) for i in range(20)]
        rows[7]['raw_text'] = ''
        with self.assertRaises(ImportValidationError) as caught:
            storage.import_jobs(rows)
        self.assertIn('第 8 条资料', str(caught.exception))
        self.assertEqual(storage.list_jobs(), [])

    def test_04_real_rollback_then_retry(self):
        # 先留一条旧记录，再让第二条新资料失败，第一条新资料也必须撤销。
        storage.import_jobs([sample(0)])
        before = storage.list_jobs()
        with closing(sqlite3.connect(storage.DB_PATH)) as conn, conn:
            conn.execute("""CREATE TRIGGER fail_second BEFORE INSERT ON jobs
                WHEN NEW.company = '测试企业2'
                BEGIN SELECT RAISE(ABORT, 'teaching failure'); END""")
        with self.assertRaises(storage.StorageError):
            storage.import_jobs([sample(1),sample(2)])
        after = storage.list_jobs()
        self.assertEqual(after, before)
        print(f'\n回滚检查：导入前{len(before)}条，失败后{len(after)}条；旧资料完整保留。')
        with closing(sqlite3.connect(storage.DB_PATH)) as conn, conn:
            conn.execute('DROP TRIGGER fail_second')
        self.assertEqual(storage.import_jobs([sample(1),sample(2)])['added'],2)
        self.assertEqual(len(storage.list_jobs()),3)

    def test_05_excel_samples(self):
        material = Path(__file__).parent/'materials'
        def read(prefix):
            return parse_excel(next(material.glob(prefix+'*.xlsx')).read_bytes())
        main = validate_rows(read('01'))
        self.assertEqual(len(main),20)
        with self.assertRaisesRegex(ImportValidationError,'第 8 条资料'):
            validate_rows(read('02'))
        for prefix in ('06','09'):
            with self.assertRaises(ImportValidationError):
                read(prefix)
        with self.assertRaises(ImportValidationError):
            validate_rows(read('07'))
        self.assertEqual(storage.import_jobs(main)['added'],20)
        self.assertEqual(storage.import_jobs(main)['added'],0)
        for prefix,expected in [('03',(1,1)),('04',(2,0)),('05',(1,0))]:
            rows = validate_rows(read(prefix))
            result = storage.import_jobs(rows)
            self.assertEqual((result['added'],result['skipped']),expected)
            self.assertEqual(storage.import_jobs(rows)['added'],0)
        sample_row = read('05')[0]
        self.assertTrue(all(c in sample_row['raw_text'] for c in (',','"','\n')))
        self.assertIn(sample_row['raw_text'],[row['raw_text'] for row in storage.list_jobs()])

    def test_06_recheck_after_preview(self):
        rows=[sample(1)]
        validate_rows(rows)  # 预览通过后，另一次单份保存先写进了相同资料。
        storage.save_job(rows[0]['raw_text'], {k:rows[0][k] for k in REQUIRED_FIELDS}, rows[0]['source'])
        result=storage.import_jobs(rows)
        self.assertEqual((result['added'],result['skipped'],result['after']),(0,1,1))

    def test_07_header_and_values(self):
        with self.assertRaises(ImportValidationError):
            parse_excel(b'invalid workbook')
        for key,value in [('skills',' '),('headcount',2),('headcount',2.5),('headcount',True),('headcount',date(2025,1,1)),('source',None),('source','')]:
            bad = dict(sample(1), **{key:value})
            original = copy.deepcopy(bad)
            with self.assertRaises(ImportValidationError):
                validate_rows([bad])
            self.assertEqual(bad,original)
        with self.assertRaises(ImportValidationError):
            validate_rows([])


    def test_first_sheet_and_blank_rows(self):
        wb = Workbook()
        ws = wb.active
        ws.append(FIELDS)
        row = sample(1)
        row['raw_text'] = '  前后空格与换行\n保留  '
        ws.append([row[k] for k in FIELDS])
        ws.append([None]*16)
        ws.append([row[k] for k in FIELDS])
        ws.cell(12,20).number_format = '@'
        wb.create_sheet('忽略').append(['错表头'])
        stream = BytesIO()
        wb.save(stream)
        parsed = parse_excel(stream.getvalue())
        self.assertEqual(len(parsed),3)
        self.assertEqual(parsed[0],row)
        self.assertEqual(parsed[2],row)
        with self.assertRaisesRegex(ImportValidationError,'第 2 条资料'):
            validate_rows(parsed)
        ws.merge_cells('A2:A3')
        stream = BytesIO()
        wb.save(stream)
        with self.assertRaisesRegex(ImportValidationError,'合并'):
            parse_excel(stream.getvalue())
        ws.unmerge_cells('A2:A3')
        ws.cell(1,1,'wrong header')
        stream = BytesIO()
        wb.save(stream)
        with self.assertRaises(ImportValidationError):
            parse_excel(stream.getvalue())


if __name__ == '__main__':
    unittest.main(verbosity=2)
