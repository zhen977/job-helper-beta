"""输出格式检查：只判断 AI 返回的数据合不合格，不补字段、不转换类型。"""

# 本课要求的 14 个字段（顺序仅用于报错和展示）
FIELD_LABELS = {'company': '企业名称', 'position': '招聘岗位', 'headcount': '招聘人数', 'location': '工作地点', 'education': '学历要求', 'major': '专业要求', 'skills': '技能要求', 'duties': '岗位职责', 'qualifications': '任职要求', 'salary_text': '薪资说明', 'salary_stage': '薪资适用阶段', 'benefits': '福利待遇', 'notes': '工作安排及备注', 'application_info': '投递及联系方式'}
REQUIRED_FIELDS = tuple(FIELD_LABELS)
FIELD_GROUPS = [('招聘什么', ['company', 'position', 'headcount', 'location']), ('需要什么人', ['education', 'major', 'skills', 'duties', 'qualifications']), ('待遇与投递', ['salary_text', 'salary_stage', 'benefits', 'notes', 'application_info'])]


class ResultFormatError(ValueError):
    """AI 返回的结果格式不合格（缺字段、多字段、空值、类型错误等）。"""


def validate_result(result):
    """检查提取结果，合格就原样返回，不合格抛 ResultFormatError。

    检查项：
    1. 结果必须是字典
    2. 必须包含全部 14 个必需字段
    3. 不能多出约定之外的字段
    4. 每个字段的值都必须是非空字符串（空白、null、数组、数字都不行）
    """
    if not isinstance(result, dict):
        raise ResultFormatError("提取结果不是字典。")

    missing = [field for field in REQUIRED_FIELDS if field not in result]
    if missing:
        raise ResultFormatError("缺少字段：" + "、".join(missing))

    extra = [field for field in result if field not in REQUIRED_FIELDS]
    if extra:
        raise ResultFormatError("存在多余字段：" + "、".join(extra))

    for field in REQUIRED_FIELDS:
        value = result[field]
        if not isinstance(value, str):
            raise ResultFormatError(f"字段 {field} 的值不是字符串。")
        if not value.strip():
            raise ResultFormatError(f"字段 {field} 的值为空。")

    return result
