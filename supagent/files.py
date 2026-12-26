"""What leaves the chat: a table of an answer as an Excel file, a report by e-mail."""
from __future__ import annotations

import datetime as dt
import decimal
import math
import os
import re
from typing import Any

from supagent.sources import ToolError

XLSX_SHEET_ROWS = 1_048_575


def write_xlsx(path: str, columns: list[str], rows: list[tuple], info: dict[str, Any]) -> None:
    import xlsxwriter

    wb = xlsxwriter.Workbook(path, {"constant_memory": True, "strings_to_numbers": False,
                                    "strings_to_urls": False, "strings_to_formulas": False})
    head = wb.add_format({"bold": True, "bg_color": "#DDEBF7", "border": 1})
    ts_fmt = wb.add_format({"num_format": "yyyy-mm-dd hh:mm:ss"})
    day_fmt = wb.add_format({"num_format": "yyyy-mm-dd"})
    widths = [min(max(len(c), 8), 60) for c in columns]
    for row in rows[:200]:
        for j, v in enumerate(row):
            widths[j] = min(max(widths[j], len(str(v)) if v is not None else 0), 60)
    sheets = max(1, math.ceil(len(rows) / XLSX_SHEET_ROWS))
    for s in range(sheets):
        ws = wb.add_worksheet("data" if s == 0 else f"data ({s + 1})")
        for j, c in enumerate(columns):
            ws.set_column(j, j, widths[j] + 2)
            ws.write_string(0, j, c, head)
        ws.freeze_panes(1, 0)
        chunk = rows[s * XLSX_SHEET_ROWS:(s + 1) * XLSX_SHEET_ROWS]
        for i, row in enumerate(chunk, start=1):
            for j, v in enumerate(row):
                if v is None:
                    continue
                if isinstance(v, bool):
                    ws.write_boolean(i, j, v)
                elif isinstance(v, dt.datetime):
                    ws.write_datetime(i, j, v.replace(tzinfo=None), ts_fmt)
                elif isinstance(v, dt.date):
                    ws.write_datetime(i, j, dt.datetime.combine(v, dt.time()), day_fmt)
                elif isinstance(v, (int, float, decimal.Decimal)) and math.isfinite(float(v)):
                    ws.write_number(i, j, float(v))
                else:
                    ws.write_string(i, j, str(v)[:32767])
        ws.autofilter(0, 0, max(len(chunk), 1), max(len(columns) - 1, 0))
    about = wb.add_worksheet("query")
    about.set_column(0, 0, 16)
    about.set_column(1, 1, 110)
    for i, (k, v) in enumerate(info.items()):
        about.write_string(i, 0, k, head)
        about.write_string(i, 1, str(v))
    wb.close()


# --------------------------------------------------------------------------------------------- #
# e-mail
# --------------------------------------------------------------------------------------------- #
def check_recipients(to: list[str]) -> list[str]:
    """The addresses, or a ToolError: not an address, a domain that is not allowed (tools.email_allowed_domains)."""
    from supagent import settings

    allowed = [d.strip().lower().lstrip("@") for d in (settings.get("tools.email_allowed_domains")
                                                         or os.environ.get("EMAIL_ALLOWED_DOMAINS", "").split(","))
               if d.strip()]
    out = []
    for addr in to:
        addr = addr.strip()
        if not re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+", addr):
            raise ToolError(f"not an e-mail address: {addr!r}")
        if allowed and addr.rsplit("@", 1)[1].lower() not in allowed:
            raise ToolError(f"{addr}: only these domains are allowed: {', '.join(allowed)}")
        out.append(addr)
    if not out:
        raise ToolError("no recipient")
    return out


def _short_lines(text: str, width: int = 900) -> str:
    """SMTP forbids lines over 998 characters (Superset sends the HTML unencoded)."""
    text = re.sub(r"(</(?:tr|p|li|ul|ol|table|thead|tbody|div|h\d)>)", r"\1\n", text)
    out = []
    for line in text.split("\n"):
        while len(line) > width:
            cut = line.rfind(" ", 0, width)
            cut = cut if cut > 0 else width
            out.append(line[:cut])
            line = line[cut:]
        out.append(line)
    return "\n".join(out)


def _style_tables(text: str) -> str:
    """Inline styles for Markdown tables (e-mail clients ignore style sheets)."""
    text = text.replace("<table>", '<table style="border-collapse:collapse;font-size:13px">')
    text = re.sub(r"<th([^>]*)>", r'<th\1 style="text-align:left;padding:4px 8px;border-bottom:2px solid #999">', text)

    def td(m: re.Match) -> str:
        num = re.fullmatch(r"\s*-?[\d.,\s]+%?\s*", re.sub(r"<[^>]+>", "", m.group(2)))
        align = "right" if num else "left"
        return (f'<td{m.group(1)} style="padding:3px 8px;border-bottom:1px solid #ddd;'
                f'text-align:{align}">{m.group(2)}</td>')

    return re.sub(r"<td([^>]*)>(.*?)</td>", td, text, flags=re.S)


def send_email(to: list[str], subject: str, text: str) -> list[str]:
    """A text (Markdown) sent now with Superset's own mail settings; the addresses it went to."""
    import markdown
    from flask import current_app
    from superset.utils.core import send_email_smtp

    recipients = check_recipients(to)
    body = re.sub(r"<img[^>]*>", "", _style_tables(markdown.markdown(text or "", extensions=["tables"])))
    page = (f'<div style="font-family:Arial,sans-serif;font-size:14px;color:#222">{body}'
            '<p style="color:#888;font-size:11px">Sent by the Superset assistant.</p></div>')
    send_email_smtp(", ".join(recipients), subject, _short_lines(page), current_app.config)
    return recipients
