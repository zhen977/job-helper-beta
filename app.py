"""招聘资料助手：从右上角切换求职和资料管理视图。"""
from functools import partial
import sys

import streamlit as st  # 第三方库：用几行 Python 代码就能搭出网页

# ModelCallError：调用 AI 失败；ResultFormatError：AI 返回的数据格式不合格
from core.extractor import ModelCallError, extract_job_info
# 十四个必需字段与 T03 的格式检查只在 core/models.py 维护一份，这里直接复用
from core.models import REQUIRED_FIELDS, ResultFormatError, validate_result

from core.models import FIELD_LABELS, FIELD_GROUPS
from core.storage import init_db, save_job, list_jobs, StorageError, search_jobs, get_job
from core.excel_page import show_excel
from core.qa_page import reset_dialogue, show_qa

EDIT_PREFIX = "edit_"  # 编辑框的固定 key 前缀：edit_company、edit_position……

ss = st.session_state  # 简写，后面反复用到

def _clear_result():
    """取消本次结果：清除原文绑定、AI 结果、草稿、确认结果和编辑控件值。"""
    for key in ("source_text", "ai_result", "draft", "confirmed", "extract_blocked", "saved_record_id"):
        ss.pop(key, None)
    ss['source_note'] = ''
    for name in REQUIRED_FIELDS:
        ss.pop(EDIT_PREFIX + name, None)

def show_single_entry(db_ready):
    """复用原有的提取、校对、确认和保存流程。"""
    st.subheader("整理单份招聘资料")
    st.caption("粘贴原文，点击“开始提取”，核对字段后保存。")

    # ---------- 第2步：多行输入框 ----------
    # st.text_area 相当于网页版的"多行 input()"，height 是框的高度（像素）
    text = st.text_area("请粘贴招聘信息：", height=200, key="input_text")

    # ---------- 第3步：只有点击按钮且输入非空才调用 AI ----------
    if st.button("开始提取", type="primary"):
        if not text.strip():
            st.warning("输入为空，请先粘贴招聘信息再点击按钮。")
        else:
            with st.spinner("AI 提取中，请稍候……"):
                try:
                    result = extract_job_info(text)
                except ResultFormatError:
                    # 格式检查只有 core/models.py 一处，这里只负责提示
                    st.error("返回格式不合格")
                    ss["extract_blocked"] = True
                except ModelCallError:
                    # 调用失败单独提示；不展示 SDK 异常全文
                    st.error("调用 AI 失败，请检查网络连接后重试。")
                    ss["extract_blocked"] = True
                except RuntimeError as e:
                    # 我们自己抛的配置错误：提示语里只有配置项名字，不含密钥值
                    st.error(str(e))
                    ss["extract_blocked"] = True
                except Exception:
                    # 兜底：不把 SDK 异常原文显示到网页上
                    st.error("调用 AI 失败，请检查网络连接后重试。")
                    ss["extract_blocked"] = True
                else:
                    # 提取成功：AI 原始结果与待修改结果分别存成两个独立字典
                    ss["ai_result"] = dict(result)
                    ss["draft"] = dict(result)
                    ss["confirmed"] = None        # 新提取成功，撤销上一次确认
                    ss["source_text"] = text      # 记录本次结果对应的原文
                    ss["extract_blocked"] = False
                    ss['saved_record_id'] = None
                    ss['source_note'] = ''
                    for name in REQUIRED_FIELDS:
                        ss[EDIT_PREFIX + name] = result[name]  # 编辑框初值

    # ---------- 第4步：结果区（是否存在结果由会话状态决定）----------
    source_text = ss.get("source_text")

    if source_text is not None:
        # 原文改了却没重新提取：旧结果不能冒充新原文的结果
        stale = text != source_text
        blocked = bool(ss.get("extract_blocked"))

        if stale:
            lock_reason = "招聘原文已更改，当前结果对应的是改动前的原文。请重新点击“开始提取”。"
        elif blocked:
            lock_reason = "上一次提取没有成功，当前显示的是更早的结果。请重新提取成功后再确认。"
        else:
            lock_reason = ""

        if lock_reason:
            st.warning(lock_reason)

        with st.expander("本次结果对应的招聘原文"):
            st.text(source_text)

        confirmed = ss.get("confirmed")
        draft = ss.get("draft")

        if confirmed:
            # ---------- 已确认状态：只展示固定结果，编辑框收起 ----------
            st.subheader("已确认的提取结果")
            for title, names in FIELD_GROUPS:
                with st.expander(title, expanded=True):
                    for name in names:
                        st.write(f"**{FIELD_LABELS[name]}：** {confirmed[name]}")

            col_edit, col_cancel = st.columns(2)
            with col_edit:
                if st.button("继续修改", disabled=bool(lock_reason) or bool(ss.get('saved_record_id'))):
                    # 回到待确认状态；再次修改后必须重新点"确认结果"。
                    # 关键：rerun 前把 confirmed 的值灌回 edit_* 控件的 session_state，
                    # 防止 Streamlit 在"已确认态"跳过渲染这些控件时把它们的内部值清掉。
                    for name in REQUIRED_FIELDS:
                        ss[EDIT_PREFIX + name] = confirmed[name]
                    ss["confirmed"] = None
                    st.rerun()
            with col_cancel:
                st.button("取消本次结果", on_click=_clear_result)

        elif draft:
            # ---------- 待确认状态：14 个带固定 key 的可编辑输入框 ----------
            st.subheader("AI 提取结果（可直接修改）")
            for title, names in FIELD_GROUPS:
                with st.expander(title, expanded=True):
                    for name in names:
                        key = EDIT_PREFIX + name
                        # 控件收起再回来，草稿也不能丢。
                        ss.setdefault(key, draft[name])
                        if name in ("company", "education", "major", "salary_stage"):
                            st.text_input(FIELD_LABELS[name], key=key, disabled=bool(lock_reason) or bool(ss.get('saved_record_id')))
                        else:
                            st.text_area(FIELD_LABELS[name], key=key, height=80, disabled=bool(lock_reason) or bool(ss.get('saved_record_id')))

            # 字段编辑提交后，同步进"当前待修改结果"（不发任何 AI 请求）
            ss["draft"] = {name: ss[EDIT_PREFIX + name] for name in REQUIRED_FIELDS}

            col_confirm, col_cancel = st.columns(2)
            with col_confirm:
                if st.button("确认结果", disabled=bool(lock_reason) or bool(ss.get('saved_record_id'))):
                    candidate = {name: ss[EDIT_PREFIX + name] for name in REQUIRED_FIELDS}
                    try:
                        checked = validate_result(candidate)  # 复用 T03 检查，不补字段
                    except ResultFormatError:
                        st.error("返回格式不合格")  # 失败保留草稿，等用户继续改
                    else:
                        ss["confirmed"] = dict(checked)
                        ss["draft"] = dict(checked)
                        st.rerun()
            with col_cancel:
                st.button("取消本次结果", on_click=_clear_result)
    st.caption("一份企业资料可以有多个岗位；确认后点保存，才会写进资料库。")
    st.text_input('来源说明（选填）', key='source_note', disabled=bool(ss.get('saved_record_id')))
    can_save = (db_ready and ss.get('confirmed') is not None
                and text == ss.get('source_text') and not ss.get('extract_blocked')
                and not ss.get('saved_record_id'))
    if st.button('保存到资料库', key='save', type='primary', disabled=not can_save):
        try:
            ss['saved_record_id'] = save_job(ss['source_text'], ss['confirmed'], ss['source_note'])
        except (StorageError, ValueError, ResultFormatError) as exc:
            st.error(str(exc))
        else:
            st.rerun()
    if ss.get('saved_record_id'):
        st.success(f"保存成功，招聘资料编号：{ss['saved_record_id']}")


def show_search_results(keyword, location, hits):
    st.subheader(f"候选资料（{len(hits)} 条）")
    st.caption(f'关键词：{keyword or "不限"} · 工作地点：{location or "不限"}')
    if not hits:
        st.info('本次搜索已完成，但没有匹配的招聘资料。可以缩短关键词或清空工作地点后再搜。')
        return

    # 固定搜索顺序，和问答中的“第二份资料”一一对应。
    st.table([
        {"顺序": str(index), "编号": f"#{row['id']}", "企业": row["company"],
         "岗位": row["position"], "工作地点": row["location"]}
        for index, row in enumerate(hits, 1)
    ], hide_index=True, border="horizontal", height=320 if len(hits) > 7 else "content")
    st.caption('一份资料可能包含多个岗位。请打开原文核对条件，并另行确认招聘是否仍有效。')

def show_job_search(db_ready):
    if not db_ready:
        ss.pop('t07_result', None)
        st.warning('查询失败，资料库暂时打不开。')
        return

    def clear_search():
        reset_dialogue()
        ss.pop('t07_result', None)
        ss['t07_changed'] = True

    with st.container(border=True):
        st.subheader("搜索招聘资料")
        keyword_col, location_col, action_col = st.columns([2.2, 1.6, 1], vertical_alignment="bottom")
        with keyword_col:
            st.text_input('关键词', key='t07_keyword', placeholder='例如：牛道、硬件测试', on_change=clear_search)
        with location_col:
            location = st.text_input('工作地点', key='t07_location',
                                     placeholder='例如：深圳、南山', on_change=clear_search).strip()
        with action_col:
            search_clicked = st.button('搜索资料', key='t07_search', type='primary', width='stretch')

    keyword = ss['t07_keyword'].strip()
    current = (ss['t07_keyword'], location)
    result = ss.get('t07_result')
    if result is not None and current != result[0]:
        ss.pop('t07_result', None)
        ss['t07_changed'] = True

    if search_clicked:
        reset_dialogue()
        ss.pop('t08_answer', None)
        ss.pop('t08_record', None)
        ss.pop('t07_result', None)
        ss['t07_changed'] = False
        if not keyword and not location:
            st.info('请输入关键词或工作地点。')
            return
        try:
            hits = search_jobs(keyword, location)
        except StorageError:
            st.error('查询失败，请检查资料库后重试。')
            return
        ss['t07_result'] = (current, hits)
    if ss.get('t07_changed'):
        st.info('条件已修改，请重新搜索。')
    if 't07_result' in ss:
        _, hits = ss['t07_result']
        show_search_results(keyword, location, hits)


def show_history(db_ready):
    st.subheader("历史资料")
    if not db_ready:
        return
    try:
        rows = list_jobs()
    except StorageError as exc:
        st.error(str(exc))
        return

    st.caption(f"共 {len(rows)} 条招聘资料。请另行确认招聘是否仍有效。")
    if not rows:
        return
    labels = {
        row["id"]: f'#{row["id"]} · {row["company"]} · {row["position"]} · {row["location"]}'
        for row in rows
    }
    record_id = st.selectbox("找到一份历史资料", list(labels), format_func=labels.__getitem__, index=None)
    if record_id is None:
        return
    try:
        row = get_job(record_id)
    except StorageError as exc:
        st.error(str(exc))
        return
    if row is None:
        st.info("未找到这份资料，请重新选择。")
        return
    st.caption(f'资料 #{row["id"]} · 来源：{row["source"]} · 保存时间（UTC）：{row["saved_at"]}')
    with st.expander("查看原文"):
        st.text(row["raw_text"])
    with st.expander("查看已确认字段"):
        for title, names in FIELD_GROUPS:
            st.write(f"**{title}**")
            for name in names:
                st.text(f"{FIELD_LABELS[name]}：{row[name]}")


st.set_page_config(page_title="招聘资料助手", page_icon=":material/work_outline:", layout="wide")
qa_request = None
if "--demo-qa" in sys.argv[1:]:
    from core.demo_qa import demo_request

    st.sidebar.caption("教学预览：问答使用离线模拟")
    fail = st.sidebar.checkbox("模拟模型调用失败")
    qa_request = partial(demo_request, fail=fail)
with st.container(horizontal_alignment="center"):
    page = st.container(width=1040, horizontal_alignment="left")
header, navigation = page.columns([1.65, 1], vertical_alignment="center")
with header:
    st.title("招聘资料助手", anchor=False)
with navigation:
    with st.container(horizontal=True, horizontal_alignment="right"):
        view = st.segmented_control("选择视图", ["求职者视图", "资料管理视图"],
                                    default="求职者视图", required=True, key="view",
                                    label_visibility="collapsed")

# 视图切换会卸载旧控件。渲染前重新绑定这些值，浏览器切回时也能恢复。
for key in ("input_text", "source_note", "t07_keyword", "t07_location",
            "t08_record", "t08_question", "scope"):
    if key in ss:
        ss[key] = ss[key]

with page:
    db_ready = True
    try:
        init_db()
    except StorageError as exc:
        db_ready = False
        st.error(str(exc))

    if view == "求职者视图":
        show_job_search(db_ready)
        search_result = ss.get("t07_result")
        if search_result and search_result[1]:
            with st.container(border=True):
                if qa_request is not None:
                    st.caption("问答为离线模拟，适合观察等待和结束反馈。")
                show_qa(search_result[1], request=qa_request)
        else:
            reset_dialogue()
            if db_ready and not search_result and not ss.get("t07_changed"):
                st.caption("找到资料后，可以选一份提问，并对照原文核实回答。")
    else:
        single_tab, batch_tab, history_tab = st.tabs(["单份录入", "Excel 批量导入", "历史资料"])
        with single_tab:
            with st.container(border=True):
                show_single_entry(db_ready)
        with batch_tab:
            with st.container(border=True):
                show_excel(db_ready)
        with history_tab:
            with st.container(border=True):
                show_history(db_ready)
