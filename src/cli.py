"""Command-line HTS Code & US Tariff Lookup (same logic as the Apify Actor, runs locally, no Apify account needed).

Examples:
  hts-tariff-lookup 8471.30
  hts-tariff-lookup "lithium ion battery" "cotton t-shirt" --per-query 5
  hts-tariff-lookup --input queries.txt --format csv > results.csv
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys

import httpx

from .hts import DISCLAIMER
from .lookup import InputError, lookup, normalize_input
from .sources import SourceError

CSV_COLS = [
    'query',
    'htsCode',
    'description',
    'fullDescription',
    'generalRate',
    'specialRate',
    'column2Rate',
    'units',
    'level',
    'chapter',
    'heading',
    'subheading',
    'sourceUrl',
    'crossSearchUrl',
]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog='hts-tariff-lookup',
        description='Look up US HTS codes and tariff rates (Column 1 General, Special, Column 2) from the official '
        'USITC schedule, by HTS code or product keywords.',
    )
    p.add_argument('queries', nargs='*', help='HTS codes (8471.30) or product keywords ("cotton t-shirt")')
    p.add_argument('--input', '-i', help='File with one query per line (added to positional queries)')
    p.add_argument('--per-query', type=int, default=10, help='Maximum results per query (default 10)')
    p.add_argument('--max', type=int, default=200, help='Maximum results in total (default 200)')
    p.add_argument('--mode', choices=['auto', 'code', 'keyword'], default='auto', help='Force code or keyword search')
    p.add_argument('--rulings', action='store_true', help='Try to add CBP CROSS rulings (may be unavailable)')
    p.add_argument('--chapter99', action='store_true', help='Include Chapter 99 lines in keyword results')
    p.add_argument('--format', '-f', choices=['json', 'csv', 'table'], default='table', help='Output format')
    return p


async def _run(opts: dict) -> tuple[list[dict], dict]:
    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as http:
        return await lookup(http, opts, log=lambda m: print(m, file=sys.stderr))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    queries = list(args.queries)
    if args.input:
        try:
            with open(args.input, encoding='utf-8') as fh:
                queries += [line.strip() for line in fh if line.strip()]
        except OSError as e:
            print(f'Could not read {args.input}: {e}', file=sys.stderr)
            return 2
    try:
        opts, demo = normalize_input(
            {
                'queries': queries,
                'maxResultsPerQuery': args.per_query,
                'maxResults': args.max,
                'searchMode': args.mode,
                'includeRulings': args.rulings,
                'includeChapter99': args.chapter99,
            }
        )
    except InputError as e:
        print(f'Invalid input: {e}', file=sys.stderr)
        return 2
    if demo:
        print('No query given. Example: hts-tariff-lookup 8471.30 "cotton t-shirt"', file=sys.stderr)
        return 2
    try:
        rows, meta = asyncio.run(_run(opts))
    except SourceError as e:
        print(f'The USITC HTS service did not respond ({e}). Try again later.', file=sys.stderr)
        return 1
    if args.format == 'json':
        json.dump(
            {'results': rows, 'summary': meta, 'disclaimer': DISCLAIMER}, sys.stdout, indent=2, ensure_ascii=False
        )
        print()
    elif args.format == 'csv':
        w = csv.writer(sys.stdout)
        w.writerow(CSV_COLS)
        for r in rows:
            w.writerow(['; '.join(r[c]) if isinstance(r.get(c), list) else (r.get(c) or '') for c in CSV_COLS])
    else:
        print(f'HTS revision: {meta.get("htsRevision") or "current"}')
        for r in rows:
            print(
                f'{r["query"][:24]:24}  {r["htsCode"]:14}  {(r.get("generalRate") or "-"):>10}  '
                f'{r["fullDescription"][:90]}'
            )
        if meta['queriesWithNoResults']:
            print('No match for: ' + ', '.join(meta['queriesWithNoResults']))
        if meta.get('crossRulingsNote'):
            print(meta['crossRulingsNote'], file=sys.stderr)
        print(DISCLAIMER, file=sys.stderr)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
