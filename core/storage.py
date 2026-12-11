"""招聘资料的文件柜。旧五字段表会原位补列，不删旧记录。"""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from core.models import REQUIRED_FIELDS, validate_result

DB_PATH = Path(__file__).resolve().parent.parent / 'data' / 'jobs.db'
SYSTEM = {'id', 'raw_text', 'source', 'saved_at'}


class StorageError(RuntimeError):
    pass


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    try:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        with closing(_connect()) as conn, conn:
            columns = ', '.join(f'{name} TEXT NOT NULL' for name in REQUIRED_FIELDS)
            conn.execute(f'''CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT, raw_text TEXT NOT NULL,
                {columns}, source TEXT NOT NULL, saved_at TEXT NOT NULL)''')
            existing = {r['name'] for r in conn.execute('PRAGMA table_info(jobs)')}
            needed = SYSTEM | set(REQUIRED_FIELDS)
            # 认识的旧五字段表才升级。陌生表先停，免得悄悄弄坏旧账本。
            old = {'id','raw_text','company','position','education','skills','location','source','saved_at'}
            if not needed <= existing and not old <= existing:
                raise StorageError('旧资料库结构不认识，请先备份并请老师检查。')
            for name in REQUIRED_FIELDS:
                if name not in existing:
                    conn.execute(f"ALTER TABLE jobs ADD COLUMN {name} TEXT NOT NULL DEFAULT '未提及'")
    except (OSError, sqlite3.Error) as exc:
        raise StorageError('资料库暂时打不开，请检查目录和数据库。') from exc


def save_job(raw_text, confirmed, source_note=''):
    validate_result(confirmed)
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise ValueError('招聘原文不能为空。')
    source = source_note.strip() or '未注明（手工粘贴）'
    names = ('raw_text', *REQUIRED_FIELDS, 'source', 'saved_at')
    values = (raw_text, *(confirmed[n] for n in REQUIRED_FIELDS), source,
              datetime.now(timezone.utc).isoformat(timespec='seconds'))
    sql = f"INSERT INTO jobs ({', '.join(names)}) VALUES ({', '.join('?' for _ in names)})"
    try:
        with closing(_connect()) as conn, conn:
            return conn.execute(sql, values).lastrowid
    except sqlite3.Error as exc:
        raise StorageError('保存失败，确认稿还在，可以重试。') from exc


def list_jobs():
    try:
        with closing(_connect()) as conn:
            return [dict(r) for r in conn.execute('SELECT * FROM jobs ORDER BY id DESC')]
    except sqlite3.Error as exc:
        raise StorageError('读取资料失败。') from exc


def get_job(record_id):
    try:
        with closing(_connect()) as conn:
            row = conn.execute('SELECT * FROM jobs WHERE id = ?', (record_id,)).fetchone()
            return dict(row) if row else None
    except sqlite3.Error as exc:
        raise StorageError('读取资料失败。') from exc


def import_jobs(rows):
    """第四关：先重新验收，再把整批资料放进同一个事务。"""
    from core.excel_importer import EXCEL_FIELDS, validate_rows
    # 固定本次内容；不沿用网页上可能已过时的“校验通过”。
    rows = [dict(row) for row in rows]
    validate_rows(rows)
    added, skipped = 0, 0
    try:
        with closing(_connect()) as conn:
            conn.execute('BEGIN IMMEDIATE')  # 查重到写完之间，其他写入先等一等。
            try:
                before = conn.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]
                names = ', '.join(EXCEL_FIELDS)
                known = {tuple(r) for r in conn.execute(f'SELECT {names} FROM jobs')}
                sql = f"INSERT INTO jobs ({names}, saved_at) VALUES ({', '.join('?' for _ in range(17))})"
                saved_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
                for row in rows:
                    values = tuple(row[name] for name in EXCEL_FIELDS)
                    if values in known:
                        skipped += 1
                        continue
                    conn.execute(sql, (*values, saved_at))
                    known.add(values)
                    added += 1
                after = conn.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return {'added':added, 'skipped':skipped, 'before':before, 'after':after}
    except sqlite3.Error as exc:
        raise StorageError('整批导入失败，已回滚；没有保存半批资料。') from exc


def search_jobs(keyword='', location=None):
    """读取候选资料，关键词是字面子串，地点是完整字段值。"""
    keyword = keyword.strip()
    location = (location or '').strip()
    conditions, params = [], []
    if keyword:
        fields = ('company', 'position', 'skills', 'raw_text')
        matches = [f"instr(lower(coalesce({field}, '')), lower(?)) > 0" for field in fields]
        conditions.append('(' + ' OR '.join(matches) + ')')
        params.extend([keyword] * len(fields))
    if location:
        conditions.append("instr(lower(coalesce(location, '')), lower(?)) > 0")
        params.append(location)
    if not conditions:
        return []
    sql = 'SELECT * FROM jobs WHERE ' + ' AND '.join(conditions) + ' ORDER BY id DESC'
    try:
        with closing(_connect()) as conn:
            return [dict(row) for row in conn.execute(sql, params)]
    except sqlite3.Error as exc:
        raise StorageError('查询失败，请检查资料库。') from exc


def list_locations():
    """保留地点字段原值，包括复合地点及「未提及」。"""
    try:
        with closing(_connect()) as conn:
            return [row[0] for row in conn.execute(
                "SELECT DISTINCT location FROM jobs WHERE location IS NOT NULL AND trim(location) <> '' ORDER BY location"
            )]
    except sqlite3.Error as exc:
        raise StorageError('读取地点失败，请检查资料库。') from exc
