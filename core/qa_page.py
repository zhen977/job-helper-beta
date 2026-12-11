"""从本次候选资料中选一份查看原文或提问。"""
import streamlit as st
import re

from core import qa, storage
from core.models import FIELD_GROUPS, FIELD_LABELS
from core.ordinals import POSITION_ORDER, parse_list_order

WAITING_TEXT = "正在根据当前资料生成回答，请稍候……"


def clear_turns():
    for key in ("t08_answer", "history", "role_hint", "pending", "notice", "dialog_error", "qa_request_pending"):
        st.session_state.pop(key, None)


def reset_dialogue():
    clear_turns()
    for key in ("t08_record", "t08_question", "scope"):
        st.session_state.pop(key, None)


def new_topic():
    reset_dialogue()
    for key in ("t07_result", "t07_keyword", "t07_location", "t07_changed"):
        st.session_state.pop(key, None)


def submit():
    ss = st.session_state
    for key in ("t08_answer", "notice", "dialog_error", "qa_request_pending"):
        ss.pop(key, None)
    q = ss["t08_question"].strip()
    if not q:
        ss["notice"] = "请输入问题，再点击「提问」。"
        return
    words = re.sub(r"[？?。！!\s]", "", q)
    rows = ss.get("t07_result", (None, []))[1]
    ids = [r["id"] for r in rows]
    rid = ss.get("t08_record")
    order = parse_list_order(words)
    list_scope = ss["scope"] == "候选资料列表"
    try:
        if order is not None and (list_scope or order[1]):
            position = order[0]
            if not 1 <= position <= len(ids):
                ss["notice"] = f"本次搜索只有 {len(ids)} 份资料，序号应在 1 到 {len(ids)} 之间。"
                return
            row = storage.get_job(ids[position - 1])
            if row is None:
                raise qa.QAError("找不到这份资料，请重新搜索。")
            clear_turns()
            ss["t08_record"] = row["id"]
            ss["scope"] = "当前资料"
            ss["notice"] = f'已选中第 {position} 份：#{row["id"]} · {row["company"]}。来源：{row["source"]}'
        elif rid not in ids or list_scope:
            ss["notice"] = "请按候选表的顺序输入「第几条资料」，或选中一份资料后提问。"
        elif order is not None:
            position = order[0]
            ss["pending"] = "指代"
            ss["notice"] = f"你指的是这家公司的第 {position} 个岗位，还是搜索结果中的第 {position} 份资料？"
        elif POSITION_ORDER.fullmatch(words):
            ss["pending"] = "岗位名"
            ss["notice"] = "请说出岗位名称。"
        elif ss.get("pending") == "岗位名":
            row = storage.get_job(rid)
            if row is None:
                raise qa.QAError("找不到这份资料，请重新搜索。")
            roles = [r.strip() for r in re.split(r"[；;、，,\n]", row["position"])]
            if q and q != "未提及" and q in roles and q in row["raw_text"]:
                clear_turns()
                ss["role_hint"] = q
                ss["notice"] = f"当前岗位：{q}。可以继续提问。"
            else:
                ss["notice"] = "请按这份资料中列出的完整岗位名称填写。"
        elif ss.get("pending"):
            ss["notice"] = "请告诉我是候选列表中的第几份资料，还是这家公司里的哪个岗位。"
        else:
            ss["qa_request_pending"] = (rid, q)
    except (qa.QAError, storage.StorageError) as exc:
        ss["dialog_error"] = str(exc)


def show_model_answer(record_id, question, request):
    ss = st.session_state
    history = ss.get("history", [])
    try:
        document, answer = qa.answer_from_document(
            record_id, question, history, ss.get("role_hint", ""),
            during_request=lambda: st.spinner(WAITING_TEXT), request=request,
        )
    except (qa.QAError, storage.StorageError) as exc:
        ss["dialog_error"] = str(exc)
        return

    ss["t08_answer"] = document, answer
    if answer["evidence"]:
        roles = [role.strip() for role in re.split(r"[；;、，,\n]", document["position"])]
        named = [role for role in roles if role and role.replace(" ", "") in question.replace(" ", "")]
        if named:
            ss["role_hint"] = "、".join(named)
        turn = {"question": question, "answer": answer["answer"][:300], "company": document["company"]}
        ss["history"] = (history + [turn])[-2:]


def show_qa(hits, *, request=None):
    ss = st.session_state
    st.subheader("查看资料与提问")
    if not hits:
        reset_dialogue()
        st.caption("先搜索招聘资料，再选一份提问。")
        return

    def clear_answer():
        for key in ("t08_answer", "notice", "dialog_error", "qa_request_pending"):
            ss.pop(key, None)

    scope_col, topic_col = st.columns([2, 1], vertical_alignment="bottom")
    with scope_col:
        st.radio("提问范围", ["当前资料", "候选资料列表"], key="scope", on_change=clear_turns, horizontal=True)
    with topic_col:
        with st.container(horizontal=True, horizontal_alignment="right"):
            st.button("开启新话题", key="new_topic", on_click=new_topic)
    if ss["scope"] == "候选资料列表":
        st.caption("按候选表的「顺序」定位，例如「第3条资料」；选中后可以继续问这份资料。")
    labels = {row["id"]: f'#{row["id"]} · {row["company"]}' for row in hits}
    record_id = st.selectbox(
        "选择一份招聘资料", list(labels), format_func=labels.__getitem__,
        index=None, key="t08_record", on_change=clear_turns, disabled=ss["scope"] == "候选资料列表",
    )
    details_before_question = st.empty()
    st.text_area("你想问什么？", height=100, key="t08_question", on_change=clear_answer,
                 placeholder="例如：这份资料里的实习期薪资是多少？")
    st.button("提问", key="t08_ask", on_click=submit, type="primary",
              disabled=record_id is None and ss["scope"] == "当前资料")

    # 固定两个位置，让新请求先替换旧结果，再显示本次等待。
    waiting = st.empty()
    feedback = st.empty()
    pending_request = ss.pop("qa_request_pending", None)
    if pending_request:
        requested_id, question = pending_request
        if requested_id == record_id and ss["scope"] == "当前资料":
            with waiting.container():
                show_model_answer(requested_id, question, request)

    result = ss.get("t08_answer")
    has_answer = result is not None and result[0]["id"] == record_id
    with feedback.container():
        show_feedback_panel(hits, record_id, result if has_answer else None,
                            None if pending_request else details_before_question)


def show_feedback_panel(hits, record_id, result, details):
    ss = st.session_state
    if ss.get("notice"):
        st.info(ss["notice"])
    if ss.get("dialog_error"):
        st.error(f'本次未能生成回答。{ss["dialog_error"]}')
        if record_id is not None:
            st.caption("问题已保留。可再次点击「提问」，或展开「查看原文」核对。")

    if record_id is None or ss["scope"] == "候选资料列表":
        return
    selected = next(row for row in hits if row["id"] == record_id)
    if result:
        document, answer = result
        if answer["evidence"]:
            st.markdown("**回答**")
            st.text(answer["answer"])
        else:
            st.warning("无法从这份原文确认。可查看原文，或向企业核实最新情况。")
        if answer["uncertainty"]:
            st.text(answer["uncertainty"])
    else:
        document, answer = selected, None
    if details is None or result:
        details = st.empty()
    with details.container(), st.container(border=True):
        st.text(f'招聘资料编号 {document["id"]} · {document["company"]}')
        st.text(f'来源：{document["source"]}')
        if answer:
            if answer["evidence"]:
                st.caption("原文依据（请核对是否支持回答）")
                for quote in answer["evidence"]:
                    st.text(quote)
            else:
                st.caption("未找到可核对的证据")
        with st.expander("查看原文"):
            st.text(document["raw_text"])
        with st.expander("查看已确认字段"):
            for title, names in FIELD_GROUPS:
                st.write(f"**{title}**")
                for name in names:
                    st.text(f"{FIELD_LABELS[name]}：{selected[name]}")
