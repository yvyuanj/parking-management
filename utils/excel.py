"""Excel 导入导出（openpyxl）。"""
import io
from datetime import date, datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
HEADER_FONT = Font(color="FFFFFF", bold=True)


def _style_header(ws, headers):
    ws.append(headers)
    for col, _ in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(col)].width = 20
    ws.freeze_panes = "A2"


def _to_date(value):
    """兼容 datetime / date / '2026-01-01' / '2026/1/1'。"""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip().replace("/", "-").replace(".", "-")
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------- 月卡导入
CARD_HEADERS = ["车牌号", "生效日期", "到期日期", "金额", "备注"]


def build_card_template() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "月卡导入"
    _style_header(ws, CARD_HEADERS)
    ws.append(["川A12345", "2026-12-01", "2026-12-31", 300, "示例数据，导入前请删除"])
    for row in ws.iter_rows(min_row=2, max_row=2):
        for cell in row:
            cell.font = Font(color="999999", italic=True)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def parse_card_rows(file_obj):
    """读取上传的 xlsx，返回 [(行号, dict)]。"""
    wb = load_workbook(file_obj, data_only=True)
    ws = wb.active
    rows = []
    for index, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if not row or all(cell in (None, "") for cell in row):
            continue
        plate = str(row[0]).strip().upper() if row[0] else ""
        rows.append((index, {
            "plate_no": plate.replace(" ", ""),
            "start_date": _to_date(row[1]) if len(row) > 1 else None,
            "end_date": _to_date(row[2]) if len(row) > 2 else None,
            "amount": row[3] if len(row) > 3 else None,
            "remark": str(row[4]).strip() if len(row) > 4 and row[4] else "",
        }))
    return rows


# ---------------------------------------------------------------- 停车台账导出
RECORD_HEADERS = ["车牌号", "车主", "入场时间", "出场时间", "时长(分钟)", "金额(元)",
                  "状态", "计费明细", "识别置信度", "来源", "操作员"]


def build_records_workbook(records) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "停车记录"
    _style_header(ws, RECORD_HEADERS)

    total_amount = 0
    for record in records:
        ws.append([
            record.plate_no,
            record.vehicle.owner_name if record.vehicle else "",
            record.entry_time.strftime("%Y-%m-%d %H:%M:%S") if record.entry_time else "",
            record.exit_time.strftime("%Y-%m-%d %H:%M:%S") if record.exit_time else "",
            record.duration_minutes or "",
            float(record.amount or 0),
            record.get_status_display(),
            record.billing_detail,
            f"{record.exit_confidence:.2f}" if record.exit_confidence else "",
            record.get_exit_source_display() if record.exit_time else record.get_entry_source_display(),
            record.operator.username if record.operator else "",
        ])
        total_amount += float(record.amount or 0) if record.status == "paid" else 0
        ws.row_dimensions[ws.max_row].height = 18

    ws.append([])
    ws.append(["合计（仅已收费）", "", "", "", "", round(total_amount, 2)])
    ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
    ws.cell(row=ws.max_row, column=6).font = Font(bold=True)

    widths = [14, 12, 20, 20, 12, 10, 10, 60, 12, 10, 12]
    for col, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width
    for row in ws.iter_rows(min_row=2, min_col=8, max_col=8):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()