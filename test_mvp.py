from pathlib import Path
from unittest.mock import patch
import sqlite3
from contextlib import closing
import tempfile
import unittest
from streamlit.testing.v1 import AppTest
from core import storage
from core.models import REQUIRED_FIELDS

FIELDS = {n: '未提及' for n in REQUIRED_FIELDS}
FIELDS.update(company='信步科技', position='维修员；测试员', headcount='维修员：8人；测试员：4人', location='深圳')
APP = str(Path(__file__).parent/'app.py')


class MVPChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        p = patch.object(storage, 'DB_PATH', Path(temp.name)/'jobs.db')
        p.start()
        self.addCleanup(p.stop)
        storage.init_db()

    def test_save_and_old_database(self):
        row_id = storage.save_job('两岗位原文', FIELDS, '课堂资料')
        row = storage.get_job(row_id)
        self.assertEqual(row['headcount'], FIELDS['headcount'])
        self.assertEqual((row['raw_text'], row['source']), ('两岗位原文','课堂资料'))
        self.assertEqual(len(storage.list_jobs()),1)
        storage.init_db()
        self.assertEqual(len(storage.list_jobs()),1)
        storage.DB_PATH.unlink()
        with closing(sqlite3.connect(storage.DB_PATH)) as conn, conn:
            conn.execute('''CREATE TABLE jobs (id INTEGER PRIMARY KEY, raw_text TEXT NOT NULL,
                company TEXT NOT NULL, position TEXT NOT NULL, education TEXT NOT NULL,
                skills TEXT NOT NULL, location TEXT NOT NULL, source TEXT NOT NULL, saved_at TEXT NOT NULL)''')
            conn.execute("INSERT INTO jobs VALUES (7,'旧原文','旧公司','旧岗位','本科','Python','北京','旧来源','旧时间')")
        storage.init_db()
        self.assertEqual(storage.get_job(7)['salary_text'],'未提及')
        self.assertEqual(storage.get_job(7)['raw_text'],'旧原文')

    def test_page_confirm_save_failure_retry(self):
        with patch('core.extractor.extract_job_info', return_value=FIELDS) as ai:
            page = AppTest.from_file(APP).run()
            page.segmented_control(key="view").set_value("资料管理视图").run()
            page.text_area(key='input_text').set_value('原文').run()
            next(b for b in page.button if b.label=='开始提取').click().run()
            next(b for b in page.button if b.label=='确认结果').click().run()
            page.text_input(key='source_note').set_value('课堂资料').run()
            with patch('core.storage.save_job', side_effect=storage.StorageError('模拟写入失败')):
                page.button(key='save').click().run()
            self.assertIsNone(page.session_state['saved_record_id'])
            self.assertEqual(page.session_state['confirmed'],FIELDS)
            self.assertEqual(storage.list_jobs(),[])
            page.button(key='save').click().run()
            self.assertEqual(len(storage.list_jobs()),1)
            self.assertTrue(page.button(key='save').disabled)
            page.run()
            self.assertEqual(len(storage.list_jobs()),1)
            self.assertEqual(ai.call_count,1)


if __name__=='__main__':
    unittest.main()
