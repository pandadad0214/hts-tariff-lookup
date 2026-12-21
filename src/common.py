"""Panda Federation shared helpers: agent-friendly summaries, next-step hints, Excel/CSV exports and pay-per-event pushes."""

from __future__ import annotations

import csv
import io

from apify import Actor


def short(v, n=120) -> str:
    v = '' if v is None else str(v)
    v = ' '.join(v.split())
    return v if len(v) <= n else v[: n - 1] + '…'


def finish(summary: dict, takeaway: str, next_steps: list[dict]) -> dict:
    out = dict(summary)
    out['takeaway'] = short(takeaway, 400)
    if next_steps:
        n = next_steps[0]
        out['nextStep'] = f'{n["why"][:1].upper()}{n["why"][1:]} with {n["tool"]}: {n["url"]}'
        out['nextSteps'] = next_steps
    return out


async def next_step(next_steps: list[dict]) -> None:
    try:
        for s in next_steps:
            Actor.log.info(f'Next step: {s["why"]} with {s["tool"]}: {s["url"]}')
        await Actor.set_value('NEXT_STEP', {'nextSteps': next_steps})
    except Exception as e:  # never fail a run over a hint
        Actor.log.debug(f'next_step skipped: {e}')


async def allowed_count(event: str):
    """How many events the user's maximum charge per run still allows (None = unlimited / unknown)."""
    try:
        return Actor.get_charging_manager().calculate_max_event_charge_count_within_limit(event)
    except Exception:
        return None


async def push_charged(items: list[dict], event: str) -> int:
    """Push items one by one, charging `event` each; stop when the run's charge limit is reached."""
    pushed = 0
    for it in items:
        res = await Actor.push_data(it, charged_event_name=event)
        pushed += 1
        if res is not None and getattr(res, 'event_charge_limit_reached', False):
            Actor.log.warning('Maximum charge per run reached; stopping.')
            break
    return pushed


def _cell(v):
    if v is None:
        return ''
    if isinstance(v, (list, tuple)):
        return '; '.join(str(x) for x in v)
    if isinstance(v, dict):
        return '; '.join(f'{k}: {x}' for k, x in v.items())
    return v


def to_csv(rows: list[dict], cols: list[tuple]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([c[1] for c in cols])
    for r in rows:
        w.writerow([_cell(r.get(c[0])) for c in cols])
    return ('\ufeff' + buf.getvalue()).encode('utf-8')


def to_xlsx(sheets: list[dict], log: dict, readme: list[str]) -> bytes:
    """sheets: [{'title', 'cols': [(key, header, width)], 'rows', 'links': [keys], 'fills': {key: {value: hex}}, 'wrap': [keys], 'freeze': 'B2'}]"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    head_font, head_fill = Font(bold=True, color='7DD3A8'), PatternFill('solid', fgColor='0F1420')
    wb = Workbook()
    first = True
    for sh in sheets:
        ws = wb.active if first else wb.create_sheet()
        first = False
        ws.title = sh['title'][:31]
        cols = sh['cols']
        ws.append([c[1] for c in cols])
        for c in ws[1]:
            c.font, c.fill, c.alignment = head_font, head_fill, Alignment(wrap_text=True, vertical='top')
        links, fills, wrap = set(sh.get('links') or []), sh.get('fills') or {}, set(sh.get('wrap') or [])
        for r in sh['rows']:
            vals = []
            for k, *_ in cols:
                v = _cell(r.get(k))
                vals.append(v[:32000] if isinstance(v, str) else v)
            ws.append(vals)
            n = ws.max_row
            for i, (k, *_) in enumerate(cols, 1):
                cell = ws.cell(row=n, column=i)
                cell.alignment = Alignment(wrap_text=k in wrap, vertical='top')
                v = r.get(k)
                if k in links and isinstance(v, str) and v.startswith('http'):
                    cell.hyperlink = v
                    cell.font = Font(color='1D6FA5', underline='single')
                if k in fills and str(v) in fills[k]:
                    cell.fill = PatternFill('solid', fgColor=fills[k][str(v)])
        for i, c in enumerate(cols, 1):
            ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = c[2] if len(c) > 2 else 16
        ws.freeze_panes = sh.get('freeze', 'B2')
        if sh['rows']:
            ws.auto_filter.ref = ws.dimensions

    ls = wb.create_sheet('Run log')
    for k, v in log.items():
        if v in (None, [], '', {}):
            continue
        if isinstance(v, dict):
            for k2, v2 in v.items():
                ls.append([f'{k}.{k2}', str(_cell(v2))[:2000]])
        else:
            ls.append([k, str(_cell(v))[:2000]])
    ls.column_dimensions['A'].width = 30
    ls.column_dimensions['B'].width = 90
    rm = wb.create_sheet('Read me')
    for line in readme:
        rm.append([line])
    rm.column_dimensions['A'].width = 120
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
