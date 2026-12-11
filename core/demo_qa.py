"""课堂预览专用的慢速问答样例。正式入口默认使用课程模型。"""
import json
import time

from core.qa import QAError, UNKNOWN


def demo_request(raw_text, question, history=(), role="", *, fail=False):
    time.sleep(2.4)
    if fail:
        raise QAError("模拟模型调用失败。")

    quote = "实习期薪资：5000-6000元/月"
    salary_question = "薪资" in question and ("实习期" in question or "实习" in question)
    if salary_question and "牛道科技" in raw_text and quote in raw_text:
        answer = {"answer": "这份资料写明，实习期薪资为 5000–6000 元/月。",
                  "evidence": [quote], "uncertainty": ""}
    else:
        answer = {"answer": UNKNOWN, "evidence": [], "uncertainty": ""}
    return json.dumps(answer, ensure_ascii=False)
