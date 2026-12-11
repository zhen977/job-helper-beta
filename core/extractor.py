"""AI 提取模块：负责和大模型打交道，把招聘信息变成 Python 字典"""
# 这个文件是"后厨"：
#   - 读取 .env 配置（密钥）
#   - 创建 AI 客户端（遥控器）
#   - 发送请求、解析 JSON、检查格式
# 提示词放在 core/prompts.py，格式检查放在 core/models.py。
# 入口文件 app.py 只需要调用本文件的 extract_job_info(text) 这一个函数。

import os  # 读取环境变量
import json  # 把 AI 返回的 JSON 字符串解析成 Python 字典
from pathlib import Path  # 处理文件路径
from dotenv import load_dotenv  # 从 .env 文件读取密钥配置
from openai import OpenAI  # OpenAI 官方 SDK，和 AI 模型通信

from core.prompts import EXTRACT_JOB_PROMPT
from core.models import ResultFormatError, validate_result

# ---------- 第1步：加载配置（密钥）----------
# ★ 特别注意路径！本文件在 core/ 子文件夹里，而 .env 在项目根目录：
#     Path(__file__).resolve()   -> .../zpzsV1/core/extractor.py （本文件）
#     .parent                    -> .../zpzsV1/core              （core 文件夹）
#     .parent.parent             -> .../zpzsV1                   （项目根目录，.env 在这里）
# 如果只写一个 .parent，就会去找 core/.env —— 那里没有文件，配置会全部"缺失"。
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(ENV_PATH, override=False)

# 三项必须有的配置，名字保持不变
required = ("COURSE_API_KEY", "COURSE_BASE_URL", "COURSE_MODEL")

# ---------- 第2步：创建 AI 客户端（遥控器）----------
# 改成"用到时才创建"（懒加载），不再在 import 本文件时就检查并退出。
# 这样网页端可以用 try/except 捕获错误、友好提示，而不是整个程序直接死掉。
_client = None   # 创建好的客户端会存在这里，下次直接用（只创建一次）
_model = None    # 模型名称也会存起来


def _get_client_and_model():
    """检查配置并创建客户端；缺配置时抛出 RuntimeError（可被 try/except 捕获）。"""
    global _client, _model
    if _client is None:
        # 找出缺失的配置项：读不到或只有空白都算缺失
        missing = [name for name in required if not os.environ.get(name, "").strip()]
        if missing:
            raise RuntimeError("缺少配置：" + "、".join(missing) + "。请检查项目根目录的 .env 文件。")
        _client = OpenAI(
            api_key=os.environ["COURSE_API_KEY"],   # 密钥：从环境变量读取，绝不硬编码
            base_url=os.environ["COURSE_BASE_URL"], # 接口地址
            timeout=30.0,   # 超过 30 秒没回复就认定连接失败
            max_retries=0,  # 失败后不自动重试，便于看到真实错误
        )
        _model = os.environ["COURSE_MODEL"]
    return _client, _model


class ModelCallError(Exception):
    """调用大模型失败（网络、平台报错等）。对外只给简短提示，不暴露 SDK 异常全文。"""


# ---------- 第3步：请求、解析、检查 ----------
def request_model(text: str) -> str:
    """发送招聘信息给 AI，返回 AI 的原始文字输出。"""
    client, model = _get_client_and_model()

    # 组装消息列表：第1条是系统指令（提示词），第2条是用户输入（招聘信息）
    messages = [
        {"role": "system", "content": EXTRACT_JOB_PROMPT},
        {"role": "user", "content": text},
    ]

    try:
        response = client.chat.completions.create(model=model, messages=messages)
        output_text = response.choices[0].message.content
    except Exception as e:
        # 不把 SDK 异常原文继续往上抛，避免网页上出现密钥、URL 等内部信息
        raise ModelCallError("调用大模型失败。") from e

    # 打印 AI 原始输出（调试用）——出问题时能看到 AI 到底回了什么
    print("—— AI 原始输出 ——")
    print(output_text)
    print()

    return output_text


def parse_result(raw_text: str) -> dict:
    """把 AI 返回的文字解析成 Python 对象（这里应当是字典）。

    容错：只处理 AI 额外包了一层 ``` 或 ```json 代码块的情况。
    """
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise ResultFormatError("AI 返回内容为空。")

    text = raw_text.strip()
    # 去掉 ```json / ``` 外壳
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1]).strip() if len(lines) >= 2 else ""

    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise ResultFormatError("AI 返回内容不是合法 JSON。") from e


# ---------- 第4步：对外提供的唯一函数 ----------
def extract_job_info(text: str) -> dict:
    """把一段招聘信息发给 AI，返回通过格式检查的 Python 字典。

    参数：
        text —— 用户粘贴的招聘信息原文
    返回：
        一个字典，包含 5 个键：company、position、education、skills、location
        （原文没提到的字段，值会是"未提及"）
    异常：
        ModelCallError      —— 调用大模型失败
        ResultFormatError   —— AI 返回的数据格式不合格
    """
    if not text.strip():
        raise ValueError("先输入招聘资料，空格不算哦。")
    raw_text = request_model(text)
    result = parse_result(raw_text)
    return validate_result(result)
