"""T06：解析结构，再检查内容。"""
from io import BytesIO
from openpyxl import load_workbook
from core.models import REQUIRED_FIELDS, validate_result

EXCEL_FIELDS = (*REQUIRED_FIELDS, 'raw_text', 'source')


class ImportValidationError(ValueError):
    def __init__(self, errors):
        self.errors = errors
        super().__init__('；'.join(errors))


def read_excel(content):
    """返回首张表名称与原值记录。"""
    try:
        book = load_workbook(BytesIO(content), data_only=False, read_only=False, keep_links=False)
    except Exception as exc:
        raise ImportValidationError(['文件打不开，请上传有效的 .xlsx 工作簿。']) from exc
    try:
        if not book.worksheets:
            raise ImportValidationError(['文件没有工作表。'])
        sheet = book.worksheets[0]
        errors = []
        cells = {}
        # 仅以有值单元格确定实际数据范围，避免格式撑大范围。
        for row in sheet.iter_rows():
            for cell in row:
                if cell.value is None:
                    continue
                cells[cell.row, cell.column] = cell.value
                if cell.data_type == 'f':
                    label = f'第 {cell.row - 1} 条资料' if cell.row > 1 else '表头'
                    errors.append(f'{label}（{cell.coordinate}）：请用文本替换公式。')
        last = max((r for r,c in cells), default=1)
        for span in sheet.merged_cells.ranges:
            if span.min_row <= last and span.min_col <= 16:
                errors.append(f'数据区域 {span} 含合并单元格，请取消合并。')
        header = tuple(cells.get((1,c)) for c in range(1,17))
        if header != EXCEL_FIELDS or any(c > 16 for r,c in cells):
            errors.append('表头须按模板顺序填写16列，不得缺列、重名或有多余内容。')
        if errors:
            raise ImportValidationError(errors)
        rows = [dict(zip(EXCEL_FIELDS, (cells.get((r,c)) for c in range(1,17))))
                for r in range(2,last+1)]
        return sheet.title, rows
    finally:
        book.close()


def parse_excel(content):
    return read_excel(content)[1]


def validate_rows(rows):
    errors = [] if rows else ['表格没有资料，请先填写数据。']
    for n,row in enumerate(rows,1):
        label = f'第 {n} 条资料（工作表第 {n+1} 行）'
        if set(row) != set(EXCEL_FIELDS):
            errors.append(f'{label}：字段必须恰好为模板16列。')
            continue
        try:
            validate_result({key:row[key] for key in REQUIRED_FIELDS})
        except ValueError as exc:
            errors.append(f'{label}：{exc}')
        for key,title in [('raw_text','招聘原文'),('source','来源说明')]:
            value = row[key]
            if not isinstance(value,str) or not value.strip():
                errors.append(f'{label}：{title}不能为空，且须为文本。')
    if errors:
        raise ImportValidationError(errors)
    return rows
