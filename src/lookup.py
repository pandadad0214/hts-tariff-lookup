"""Query validation and lookup orchestration shared by the Apify Actor and the command-line tool."""

from __future__ import annotations

from .hts import DISCLAIMER, build_schedule, code_lookup, is_code_query, keyword_search, public_record
from .sources import CROSS_BLOCKED_NOTE, cross_search_link, fetch_cross, fetch_schedule

MAX_QUERIES = 100
MAX_QUERY_LEN = 200
DEFAULT_PER_QUERY = 10
MAX_PER_QUERY = 100
DEFAULT_TOTAL = 200
MAX_TOTAL = 5000

DEMO_QUERIES = ['8471.30', 'lithium ion battery', 'cotton t-shirt']


class InputError(ValueError):
    pass


def _as_list(v, name: str) -> list:
    if v is None or v == '':
        return []
    if isinstance(v, str):
        return [v]
    if isinstance(v, list):
        return v
    raise InputError(f'"{name}" must be a list of text queries.')


def _int(v, default: int, lo: int, hi: int, name: str) -> int:
    if v is None or v == '':
        return default
    if isinstance(v, bool):
        raise InputError(f'"{name}" must be a whole number.')
    try:
        n = int(v)
    except (TypeError, ValueError) as e:
        raise InputError(f'"{name}" must be a whole number.') from e
    return max(lo, min(n, hi))


def normalize_input(inp: dict | None) -> tuple[dict, bool]:
    """Validate input. Returns (options, demo) where demo is True when no query was given."""
    inp = inp or {}
    if not isinstance(inp, dict):
        raise InputError('Input must be a JSON object.')
    raw = []
    if inp.get('query') not in (None, ''):
        if not isinstance(inp['query'], str):
            raise InputError('"query" must be text.')
        raw.append(inp['query'])
    raw += _as_list(inp.get('queries'), 'queries')
    queries: list[str] = []
    seen = set()
    for q in raw:
        if isinstance(q, (int, float)) and not isinstance(q, bool):
            q = str(q)
        if not isinstance(q, str):
            raise InputError('Each query must be text (an HTS code or product keywords).')
        q = ' '.join(q.split())
        if not q:
            continue
        if len(q) > MAX_QUERY_LEN:
            raise InputError(f'Query is too long (over {MAX_QUERY_LEN} characters): {q[:40]}...')
        key = q.lower()
        if key not in seen:
            seen.add(key)
            queries.append(q)
    if len(queries) > MAX_QUERIES:
        raise InputError(f'Too many queries ({len(queries)}); maximum is {MAX_QUERIES} per run.')
    mode = inp.get('searchMode') or 'auto'
    if mode not in ('auto', 'code', 'keyword'):
        raise InputError('"searchMode" must be auto, code or keyword.')
    opts = {
        'queries': queries,
        'searchMode': mode,
        'maxResultsPerQuery': _int(
            inp.get('maxResultsPerQuery'), DEFAULT_PER_QUERY, 1, MAX_PER_QUERY, 'maxResultsPerQuery'
        ),
        'maxResults': _int(inp.get('maxResults'), DEFAULT_TOTAL, 1, MAX_TOTAL, 'maxResults'),
        'includeRulings': bool(inp.get('includeRulings', False)),
        'maxRulingsPerResult': _int(inp.get('maxRulingsPerResult'), 5, 1, 20, 'maxRulingsPerResult'),
        'includeChapter99': bool(inp.get('includeChapter99', False)),
        'statisticalLinesOnly': False,
    }
    demo = not queries
    if demo:
        opts['queries'] = list(DEMO_QUERIES)
        opts['maxResultsPerQuery'] = min(opts['maxResultsPerQuery'], 5)
    return opts, demo


def query_type(q: str, mode: str) -> str:
    if mode == 'code':
        return 'code'
    if mode == 'keyword':
        return 'keyword'
    return 'code' if is_code_query(q) else 'keyword'


async def lookup(http, opts: dict, log=None) -> tuple[list[dict], dict]:
    rows, revision = await fetch_schedule(http, log=log)
    entries = build_schedule(rows)
    results: list[dict] = []
    per_query = []
    rulings_status = None
    cross_cache: dict[str, tuple[list[dict] | None, str]] = {}
    for q in opts['queries']:
        qt = query_type(q, opts['searchMode'])
        if qt == 'code':
            hits = code_lookup(entries, q, opts['maxResultsPerQuery'])
        else:
            hits = keyword_search(entries, q, opts['maxResultsPerQuery'], opts['includeChapter99'])
        per_query.append({'query': q, 'queryType': qt, 'results': len(hits)})
        for h in hits:
            rec = public_record(h, q, qt, revision)
            if h.get('matchScore') is not None:
                rec['matchScore'] = h['matchScore']
            rec['crossSearchUrl'] = cross_search_link(h['htsCode'])
            if opts['includeRulings']:
                if rulings_status in (None, 'ok'):
                    key = h['htsCode']
                    if key not in cross_cache:
                        cross_cache[key] = await fetch_cross(http, key, opts['maxRulingsPerResult'])
                    rulings, st = cross_cache[key]
                else:
                    rulings, st = None, rulings_status
                rulings_status = st if rulings_status in (None, 'ok') else rulings_status
                rec['crossRulings'] = rulings or []
                rec['crossRulingsStatus'] = st
            rec['agentSummary'] = summarize_record(rec)
            rec['disclaimer'] = DISCLAIMER
            results.append(rec)
            if len(results) >= opts['maxResults']:
                break
        if len(results) >= opts['maxResults']:
            break
    meta = {
        'htsRevision': revision,
        'scheduleLines': len(entries),
        'queriesRun': per_query,
        'queriesWithNoResults': [p['query'] for p in per_query if p['results'] == 0],
        'source': 'USITC Harmonized Tariff Schedule (hts.usitc.gov reststop exportList, current release)',
    }
    if opts['includeRulings']:
        meta['crossRulingsStatus'] = rulings_status or 'not requested'
        if rulings_status and rulings_status != 'ok':
            meta['crossRulingsNote'] = CROSS_BLOCKED_NOTE
    return results, meta


def summarize_record(r: dict) -> str:
    rate = r.get('generalRate') or 'no rate on this line'
    s = f'{r["htsCode"]}: {r["description"]}. General duty {rate}'
    if r.get('specialRate'):
        s += f'; special {r["specialRate"]}'
    if r.get('column2Rate'):
        s += f'; column 2 {r["column2Rate"]}'
    return s[:400]
