"""把「第三条资料」这类简短指令转成候选表中的顺序。"""
import re


NUMBER = r"(?:\d{1,9}|[零〇一二两三四五六七八九十百千]{1,9})"
LIST_ORDER = re.compile(
    rf"(?:(?:我指)?(?P<list>搜索结果|候选资料列表)(?:里|中)?的?)?"
    rf"第(?P<number>{NUMBER})(?P<unit>[份条个])(?P<document>资料)?呢?"
)
POSITION_ORDER = re.compile(rf"(?:我指)?这家公司的第{NUMBER}个岗位")
CHINESE_DIGITS = {char: number for number, char in enumerate("零一二三四五六七八九")}
CHINESE_DIGITS["两"] = 2
CHINESE_NUMBER = re.compile(
    r"(?:([一二两三四五六七八九])千)?"
    r"(?:零?([一二两三四五六七八九])百)?"
    r"(?:零?([一二三四五六七八九]?)十)?"
    r"(?:零?([一二三四五六七八九]))?"
)


def parse_list_order(text):
    """返回（顺序，是否明确指资料）；其余问题交还给原有问答流程。"""
    match = LIST_ORDER.fullmatch(text)
    if match is None:
        return None
    number = match["number"].replace("〇", "零")
    if number.isdecimal():
        value = int(number)
    elif number == "零":
        value = 0
    else:
        digits = CHINESE_NUMBER.fullmatch(number)
        if digits is None or not any(digit is not None for digit in digits.groups()):
            return None
        value = sum(
            place * (1 if digit == "" else CHINESE_DIGITS.get(digit, 0))
            for place, digit in zip((1000, 100, 10, 1), digits.groups())
        )
    explicit = bool(match["list"] or match["document"] or match["unit"] == "份")
    return value, explicit
