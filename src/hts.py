"""HTS schedule parsing, code and keyword lookup (pure functions, no network)."""

from __future__ import annotations

import html
import re

HTS_BASE = 'https://hts.usitc.gov'
EXPORT_URL = HTS_BASE + '/reststop/exportList?from=0100&to=9999&format=JSON&styles=false'
RELEASE_URL = HTS_BASE + '/reststop/releaseList'
CROSS_SEARCH_URL = 'https://rulings.cbp.gov/api/search'

DISCLAIMER = (
    'Official reference data from the USITC Harmonized Tariff Schedule of the United States. '
    "Not legal, customs or classification advice. Rates shown are the schedule's Column 1 General, "
    'Column 1 Special and Column 2 rates for the line; additional duties (for example Chapter 99 '
    'measures), quotas, AD/CVD orders and fees are not calculated. Confirm with a licensed customs broker '
    'or CBP before relying on a classification.'
)

_TAG = re.compile(r'<[^>]+>')
_CODE_RE = re.compile(r'^[\d.\s]+$')


def clean_text(v) -> str:
    if v is None:
        return ''
    v = html.unescape(_TAG.sub('', str(v)))
    return ' '.join(v.split())


def digits(code: str) -> str:
    return re.sub(r'\D', '', code or '')


def is_code_query(q: str) -> bool:
    q = (q or '').strip()
    return bool(q) and bool(_CODE_RE.match(q)) and 2 <= len(digits(q)) <= 10


def dotted(d: str) -> str:
    """Format a digit string as an HTS code: 8471300100 -> 8471.30.01.00."""
    if len(d) <= 4:
        return d
    parts = [d[:4], d[4:6]]
    if len(d) > 6:
        parts.append(d[6:8])
    if len(d) > 8:
        parts.append(d[8:10])
    return '.'.join(p for p in parts if p)


def _indent(v) -> int:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return 0


def build_schedule(rows: list[dict]) -> list[dict]:
    """Turn the flat USITC export into entries with hierarchy: parent chain, full description, inherited rates."""
    entries: list[dict] = []
    stack: list[dict] = []  # ancestors, by indent
    for raw in rows:
        ind = _indent(raw.get('indent'))
        code = clean_text(raw.get('htsno'))
        desc = clean_text(raw.get('description'))
        while stack and stack[-1]['indent'] >= ind:
            stack.pop()
        parents = list(stack)
        node = {'indent': ind, 'code': code, 'description': desc, 'raw': raw}
        stack.append(node)
        if not code:
            continue
        d = digits(code)
        chain = [p['description'] for p in parents if p['description']]
        # rates: statistical lines often carry no rate; inherit from the nearest ancestor line that has one
        rate_src = raw
        inherited_from = None
        if not any(clean_text(raw.get(k)) for k in ('general', 'special', 'other')):
            for p in reversed(parents):
                pr = p['raw']
                if p['code'] and any(clean_text(pr.get(k)) for k in ('general', 'special', 'other')):
                    rate_src, inherited_from = pr, p['code']
                    break
        units = raw.get('units') or []
        if not units:
            for p in reversed(parents):
                if p['code'] and p['raw'].get('units'):
                    units = p['raw']['units']
                    break
        footnotes = []
        for f in raw.get('footnotes') or []:
            if isinstance(f, dict) and clean_text(f.get('value')):
                footnotes.append(
                    {
                        'type': f.get('type'),
                        'marker': f.get('marker'),
                        'columns': f.get('columns') or [],
                        'value': clean_text(f.get('value')),
                    }
                )
        level = {4: 'heading', 6: 'subheading'}.get(len(d))
        if level is None:
            level = 'tariff line' if len(d) == 8 else ('statistical line' if len(d) >= 10 else 'group')
        entries.append(
            {
                'htsCode': code,
                'digits': d,
                'description': desc,
                'parentDescriptions': chain,
                'fullDescription': ' > '.join([*chain, desc]) if chain else desc,
                'indent': ind,
                'level': level,
                'units': [clean_text(u) for u in units if clean_text(u)],
                'generalRate': clean_text(rate_src.get('general')) or None,
                'specialRate': clean_text(rate_src.get('special')) or None,
                'column2Rate': clean_text(rate_src.get('other')) or None,
                'ratesInheritedFrom': inherited_from,
                'additionalDuties': clean_text(raw.get('additionalDuties')) or None,
                'footnotes': footnotes,
                'chapter': d[:2],
                'heading': dotted(d[:4]),
                'subheading': dotted(d[:6]) if len(d) >= 6 else None,
                'chapter99': d.startswith('99'),
            }
        )
    return entries


def source_url(code: str) -> str:
    return f'{HTS_BASE}/search?query={code}'


# ---------- keyword search ----------

_STOP = {
    'a',
    'an',
    'the',
    'of',
    'for',
    'and',
    'or',
    'with',
    'in',
    'on',
    'to',
    'by',
    'from',
    'other',
    'not',
    'whether',
    'than',
    'more',
    'less',
    'its',
    'their',
    'as',
    'at',
    'is',
    'are',
    'be',
}

# Everyday product words that the legal HTS wording does not use. Used only for searching, never shown as data.
# key phrase -> (replacement words, keep the original words too)
SYNONYMS: dict[str, tuple[list[str], bool]] = {
    'laptop': (['portable', 'automatic', 'data', 'processing', 'machine'], False),
    'laptops': (['portable', 'automatic', 'data', 'processing', 'machine'], False),
    'notebook computer': (['portable', 'automatic', 'data', 'processing', 'machine'], False),
    'cellphone': (['smartphone'], True),
    'cell phone': (['smartphone'], True),
    'mobile phone': (['smartphone'], True),
    'solar panel': (['photovoltaic', 'panel'], False),
    'solar panels': (['photovoltaic', 'panel'], False),
    'coffee bean': (['coffee'], False),
    'coffee beans': (['coffee'], False),
    'tv': (['television'], False),
    'fridge': (['refrigerator'], False),
    'sneakers': (['footwear'], True),
    'electric bicycle': (['electric', 'motor', 'cycle'], False),
    'electric bike': (['electric', 'motor', 'cycle'], False),
    'e bike': (['electric', 'motor', 'cycle'], False),
    'ebike': (['electric', 'motor', 'cycle'], False),
}


def _norm(s: str) -> str:
    s = s.lower().replace('‑', '-').replace('–', '-').replace('’', "'")
    s = re.sub(r'\bt[\s-]?shirts?\b', 'tshirt', s)
    return s.replace('-', ' ')


def _stem(w: str) -> str:
    if len(w) > 4 and w.endswith('ies'):
        return w[:-3] + 'y'
    if len(w) > 4 and w.endswith('es') and w[-3] in 'sxzho':
        return w[:-2]
    if len(w) > 3 and w.endswith('s') and not w.endswith('ss'):
        return w[:-1]
    return w


def tokens(s: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9']+", _norm(s)) if w not in _STOP and len(w) > 1]


def expand_query(query: str) -> str:
    q = ' '.join(_norm(query).split())
    for k, (vals, keep) in SYNONYMS.items():
        pat = r'\b' + re.escape(k) + r'\b'
        if re.search(pat, q):
            q = re.sub(pat, (' ' + k + ' ' if keep else ' ') + ' '.join(vals) + ' ', q)
    return ' '.join(q.split())


def _words(s: str) -> set[str]:
    return set(tokens(s))


_DF_CACHE: dict[int, dict[str, int]] = {}


def _idf(entries: list[dict]) -> dict[str, float]:
    import math

    key = id(entries)
    df = _DF_CACHE.get(key)
    if df is None:
        df = {}
        for e in entries:
            for w in _words(e['fullDescription']):
                df[w] = df.get(w, 0) + 1
        _DF_CACHE.clear()
        _DF_CACHE[key] = df
    n = max(1, len(entries))
    return {w: math.log(1 + n / c) for w, c in df.items()}


def keyword_search(entries: list[dict], query: str, limit: int, include_chapter99: bool = False) -> list[dict]:
    q_tokens = list(dict.fromkeys(tokens(expand_query(query)))) or list(dict.fromkeys(tokens(query)))
    if not q_tokens:
        return []
    idf = _idf(entries)
    default_idf = max(idf.values()) if idf else 1.0
    weights = {t: idf.get(t, default_idf) for t in q_tokens}
    total_w = sum(weights.values()) or 1.0
    phrase = ' '.join(re.findall(r"[a-z0-9']+", _norm(query)))
    scored = []
    for i, e in enumerate(entries):
        if e['chapter99'] and not include_chapter99:
            continue
        own = _words(e['description'])
        full = _words(e['fullDescription'])
        hit = [t for t in q_tokens if t in full]
        if not hit:
            continue
        coverage = sum(weights[t] for t in hit) / total_w
        own_share = sum(weights[t] for t in q_tokens if t in own) / total_w
        score = 100 * coverage + 15 * own_share
        if phrase and phrase in ' '.join(re.findall(r"[a-z0-9']+", _norm(e['fullDescription']))):
            score += 20
        if e['parentDescriptions']:
            head = _words(e['parentDescriptions'][0])
            score += 10 * sum(weights[t] for t in q_tokens if t in head) / total_w
        if e['level'] in ('tariff line', 'statistical line'):
            score += 4
        if e['level'] == 'statistical line':
            score -= 1  # prefer the duty-bearing 8-digit line slightly over its statistical breakouts
        if e['generalRate']:
            score += 2
        scored.append((coverage, score, -len(e['digits']), -i, e))
    if not scored:
        return []
    best_cov = max(t[0] for t in scored)
    floor = best_cov - 0.001 if best_cov >= 0.999 else max(0.5, best_cov - 0.2)
    scored = [t for t in scored if t[0] >= floor]
    if not scored:
        return []
    scored.sort(key=lambda t: (t[1], t[2], t[3]), reverse=True)
    best = scored[0][1]
    out = []
    for _, score, _, _, e in scored:
        if score < best * 0.6:
            break
        out.append({**e, 'matchScore': round(score, 1)})
        if len(out) >= limit:
            break
    return out


def code_lookup(entries: list[dict], query: str, limit: int) -> list[dict]:
    d = digits(query)
    exact = [e for e in entries if e['digits'] == d]
    children = [e for e in entries if e['digits'].startswith(d) and e['digits'] != d]
    out: list[dict] = []
    for e in exact:
        out.append({**e, 'matchType': 'exact'})
    for e in children:
        out.append({**e, 'matchType': 'child'})
    if not out and len(d) > 4:
        # fall back to the longest existing prefix (e.g. a retired statistical suffix)
        for n in range(len(d) - 1, 3, -1):
            pre = [e for e in entries if e['digits'].startswith(d[:n])]
            if pre:
                out = [{**e, 'matchType': 'nearest prefix'} for e in pre]
                break
    return out[:limit]


def public_record(e: dict, query: str, query_type: str, revision: str | None) -> dict:
    return {
        'query': query,
        'queryType': query_type,
        'matchType': e.get('matchType') or 'keyword',
        'htsCode': e['htsCode'],
        'description': e['description'],
        'fullDescription': e['fullDescription'],
        'indent': e['indent'],
        'level': e['level'],
        'units': e['units'],
        'generalRate': e['generalRate'],
        'specialRate': e['specialRate'],
        'column2Rate': e['column2Rate'],
        'ratesInheritedFrom': e['ratesInheritedFrom'],
        'additionalDuties': e['additionalDuties'],
        'footnotes': e['footnotes'],
        'chapter': e['chapter'],
        'heading': e['heading'],
        'subheading': e['subheading'],
        'htsRevision': revision,
        'sourceUrl': source_url(e['htsCode']),
    }
