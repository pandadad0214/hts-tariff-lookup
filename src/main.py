"""HTS Code & US Tariff Lookup: Apify Actor entry point."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
from apify import Actor

from .common import allowed_count, finish, next_step, push_charged, to_csv, to_xlsx
from .hts import DISCLAIMER
from .lookup import DEMO_QUERIES, InputError, lookup, normalize_input
from .sources import SourceError

EVENT = 'hts-result-returned'
STORE_URL = 'https://apify.com/pandadad0214/hts-tariff-lookup'

COLS = [
    ('query', 'Query', 22),
    ('htsCode', 'HTS code', 15),
    ('description', 'Description', 40),
    ('fullDescription', 'Full description (with parents)', 80),
    ('generalRate', 'General rate (Col. 1)', 16),
    ('specialRate', 'Special rate (Col. 1 FTAs)', 36),
    ('column2Rate', 'Column 2 rate', 14),
    ('units', 'Units', 10),
    ('level', 'Level', 14),
    ('chapter', 'Chapter', 8),
    ('heading', 'Heading', 9),
    ('subheading', 'Subheading', 11),
    ('ratesInheritedFrom', 'Rates inherited from', 14),
    ('footnotes', 'Footnotes', 30),
    ('sourceUrl', 'USITC link', 36),
    ('crossSearchUrl', 'CROSS rulings search', 40),
    ('agentSummary', 'Agent summary', 80),
]

NEXT = [
    {
        'why': 'find official customs rulings for a code',
        'tool': 'CBP CROSS',
        'url': 'https://rulings.cbp.gov/',
    },
    {
        'why': 'browse the full schedule',
        'tool': 'USITC HTS search',
        'url': 'https://hts.usitc.gov/',
    },
]


def _xlsx_rows(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        x = dict(r)
        x['footnotes'] = [f.get('value') for f in r.get('footnotes') or []]
        out.append(x)
    return out


async def main() -> None:
    async with Actor:
        raw = await Actor.get_input() or {}
        try:
            opts, demo = normalize_input(raw)
        except InputError as e:
            await Actor.fail(status_message=f'Invalid input: {e}')
            return
        if demo:
            Actor.log.warning(
                'No query given: running a demo (' + ', '.join(DEMO_QUERIES) + '; up to 5 results in total).'
            )
            Actor.log.warning(
                'Free demo: up to 5 sample rows, no per-result charge '
                '(the small Apify Actor-start fee can still apply). '
                'To run for real, enter your own input and start again.'
            )
        cap = opts['maxResults']
        allowed = await allowed_count(EVENT)
        if allowed is not None and not demo:
            if allowed <= 0:
                await Actor.set_status_message('Maximum charge per run is too low for one HTS result.')
                return
            cap = min(cap, allowed)
        opts['maxResults'] = cap

        async with httpx.AsyncClient(timeout=120, follow_redirects=True) as http:
            try:
                rows, meta = await lookup(http, opts, log=Actor.log.warning)
            except SourceError as e:
                await Actor.fail(
                    status_message=f'The USITC HTS service did not respond ({e}). Nothing was charged; try again later.'
                )
                return

        now = datetime.now(UTC).isoformat(timespec='seconds')
        for r in rows:
            r['checkedAt'] = now
        log = {
            'checkedAt': now,
            'input': {k: v for k, v in opts.items()},
            'demo': demo,
            'disclaimer': DISCLAIMER,
            **meta,
        }
        if not rows:
            msg = 'No HTS lines matched; nothing was charged. Try fewer or different keywords, or an HTS code.'
            await Actor.set_value('SUMMARY', finish({**log, 'returned': 0, 'charged': 0}, msg, NEXT))
            await Actor.set_status_message(msg)
            return
        if demo:
            rows = rows[:5]  # blank-input demo is capped at 5 rows
            for r in rows:
                r['demo'] = True
            await Actor.push_data(rows)  # free demo: no per-result charge
            pushed = len(rows)
        else:
            pushed = await push_charged(rows, EVENT)
            rows = rows[:pushed]
        xrows = _xlsx_rows(rows)
        sheets = [
            {
                'title': 'HTS results',
                'cols': COLS,
                'rows': xrows,
                'links': ['sourceUrl', 'crossSearchUrl'],
                'wrap': ['fullDescription', 'specialRate', 'agentSummary', 'footnotes'],
            }
        ]
        readme = [
            f'HTS Code & US Tariff Lookup by Panda Federation ({STORE_URL})',
            'One row per HTS line returned for a query. Rates are the schedule rates for that line.',
            DISCLAIMER,
        ]
        await Actor.set_value(
            'HTS_XLSX',
            to_xlsx(sheets, log, readme),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        await Actor.set_value('HTS_CSV', to_csv(xrows, COLS), content_type='text/csv; charset=utf-8')
        missed = meta['queriesWithNoResults']
        take = (
            f'{len(rows)} HTS line{"s" if len(rows) != 1 else ""} returned for '
            f'{len(opts["queries"])} quer{"ies" if len(opts["queries"]) != 1 else "y"}'
            f' ({meta.get("htsRevision") or "current HTS"}).'
        )
        if missed:
            take += f' No match for: {", ".join(missed[:5])}.'
        if meta.get('crossRulingsNote'):
            take += ' CROSS rulings could not be fetched automatically; use crossSearchUrl.'
        take += ' Excel: HTS_XLSX record.'
        await Actor.set_value('SUMMARY', finish({**log, 'returned': len(rows), 'charged': pushed}, take, NEXT))
        await next_step(NEXT)
        await Actor.set_status_message(f'Done: {len(rows)} HTS results. Excel: HTS_XLSX in the key-value store.')
