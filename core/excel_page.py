"""上传、预览、确认三个界面动作。"""
from pathlib import Path
from hashlib import sha256
import streamlit as st
from core import storage
from core.excel_importer import read_excel, validate_rows, ImportValidationError, EXCEL_FIELDS
from core.models import FIELD_LABELS


def show_excel(db_ready):
    st.subheader('Excel 批量导入')
    st.caption('请使用已人工核对的标准 .xlsx 模板。只读取第一张工作表。')
    template = Path(__file__).resolve().parents[1]/'materials/00_空白模板_16列.xlsx'
    st.download_button('下载标准 Excel 模板',template.read_bytes(),file_name=template.name)
    upload = st.file_uploader('上传填好的 Excel 表',type=['xlsx'],on_change=_clear_report)
    if upload is None:
        _clear_report()
        return
    content = upload.getvalue()
    identity = (getattr(upload, 'name', ''), sha256(content).digest())
    if st.session_state.get('excel_identity') != identity:
        _clear_report()
        st.session_state['excel_identity'] = identity
    try:
        title, rows = read_excel(content)
        st.markdown("**导入预览**")
        st.caption(f'工作表「{title}」 · {len(rows)} 条资料')
        if rows:
            labels = {**FIELD_LABELS, 'raw_text': '招聘原文', 'source': '来源说明'}
            first_fields = ('company', 'position', 'location')
            fields = (*first_fields, *(field for field in EXCEL_FIELDS if field not in first_fields))
            # 只转换预览的显示值。校验和保存仍使用 Excel 原值。
            preview = [
                {labels[field]: '' if row[field] is None else str(row[field]) for field in fields}
                for row in rows
            ]
            st.dataframe(preview, hide_index=True)
        validate_rows(rows)
    except ImportValidationError as exc:
        for error in exc.errors:
            st.error(error)
        return
    st.success('检查通过。点击确认后才会写入资料库。')
    if st.button('确认批量导入',type='primary',disabled=not db_ready):
        _clear_report()
        try:
            _, current = read_excel(upload.getvalue())
            result = storage.import_jobs(current)
        except (ImportValidationError,storage.StorageError) as exc:
            st.error(str(exc))
        else:
            st.session_state['excel_report'] = result
            st.rerun()
    if report := st.session_state.get('excel_report'):
        st.success(f"新增 {report['added']} 条，跳过 {report['skipped']} 条。"
                   f"导入前 {report['before']} 条，导入后 {report['after']} 条。")


def _clear_report():
    st.session_state.pop('excel_report',None)
