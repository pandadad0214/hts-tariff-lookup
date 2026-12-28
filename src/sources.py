"""Fetch the official USITC HTS schedule and (optionally) CBP CROSS rulings, with retries and polite pacing."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

from .hts import CROSS_SEARCH_URL, EXPORT_URL, RELEASE_URL

# hts.usitc.gov (Akamai) answers 403 to browser-style and custom User-Agent strings from server IPs,
# but accepts plain client User-Agents such as curl or python-httpx. Verified from the build box on 2026-12-20.
HTS_HEADERS = {'User-Agent': 'curl/8.5.0', 'Accept': 'application/json, */*', 'Accept-Encoding': 'gzip'}
CROSS_HEADERS = {'User-Agent': 'curl/8.5.0', 'Accept': 'application/json', 'Accept-Encoding': 'gzip'}

CROSS_BLOCKED_NOTE = (
    'CBP CROSS rulings search requires a browser reCAPTCHA check ("Security parameters are missing"), so rulings '
    'cannot be pulled automatically. Each record includes crossSearchUrl, a link to the official CROSS search for '
    'that HTS code, where you can read the rulings yourself.'
)


class SourceError(RuntimeError):
    pass


def _parse_retry_after(raw: str | None, cap: float = 30.0) -> float | None:
    if not raw:
        return None
    s = raw.strip()
    if not s:
        return None
    try:
        secs = float(s)
    except ValueError:
        try:
            dt = parsedate_to_datetime(s)
        except (TypeError, ValueError, IndexError):
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        secs = (dt - datetime.now(UTC)).total_seconds()
    if secs < 0:
        return None
    return min(secs, cap)


async def _get(http: httpx.AsyncClient, url: str, headers: dict, tries: int = 4, log=None) -> httpx.Response:
    last = ''
    for i in range(tries):
        retry_after = None
        try:
            r = await http.get(url, headers=headers)
            if r.status_code == 200:
                return r
            last = f'HTTP {r.status_code}'
            if r.status_code in (429, 503):
                retry_after = _parse_retry_after(r.headers.get('Retry-After'))
                if retry_after is not None:
                    last = f'{last} (Retry-After {round(retry_after)}s)'
            if r.status_code in (400, 401, 404):
                break
        except httpx.HTTPError as e:
            last = f'{type(e).__name__}: {e}'[:160]
        if i < tries - 1:
            wait = retry_after if retry_after is not None else (2 + 3 * i)
            if log:
                log(f'{url.split("?")[0]} failed ({last}); retrying in {wait:.1f}s')
            await asyncio.sleep(wait)
    raise SourceError(last or 'no response')


async def fetch_schedule(http: httpx.AsyncClient, log=None) -> tuple[list[dict], str | None]:
    """Download the full current HTS (about 0.7 MB compressed) and the current revision name."""
    r = await _get(http, EXPORT_URL, HTS_HEADERS, log=log)
    try:
        rows = json.loads(r.content)
    except ValueError as e:
        raise SourceError(f'USITC export was not valid JSON ({e})') from e
    if not isinstance(rows, list) or len(rows) < 100:
        raise SourceError('USITC export did not contain the tariff schedule')
    revision = None
    try:
        rr = await _get(http, RELEASE_URL, HTS_HEADERS, tries=2, log=log)
        rel = json.loads(rr.content)
        cur = next((x for x in rel if isinstance(x, dict) and x.get('status') == 'current'), None)
        if cur:
            revision = cur.get('title') or cur.get('description') or cur.get('name')
    except (SourceError, ValueError):
        revision = None
    return rows, revision


def cross_search_link(term: str) -> str:
    from urllib.parse import quote

    return f'https://rulings.cbp.gov/search?term={quote(term)}'


def parse_cross(payload: dict, limit: int) -> list[dict]:
    out = []
    for r in (payload or {}).get('rulings') or []:
        num = r.get('rulingNumber')
        if not num:
            continue
        date = (r.get('rulingDate') or '')[:10] or None
        out.append(
            {
                'rulingNumber': num,
                'date': date,
                'subject': r.get('subject'),
                'collection': r.get('collection'),
                'tariffNumbers': r.get('tariffs') or [],
                'url': f'https://rulings.cbp.gov/ruling/{num}',
            }
        )
        if len(out) >= limit:
            break
    return out


async def fetch_cross(http: httpx.AsyncClient, term: str, limit: int = 5) -> tuple[list[dict] | None, str]:
    """Try the CROSS search API. Returns (rulings or None, status). Never raises: rulings are optional enrichment."""
    try:
        r = await http.get(
            CROSS_SEARCH_URL,
            params={
                'term': term,
                'collection': 'ALL',
                'pageSize': str(max(1, min(limit, 30))),
                'page': '1',
                'sortBy': 'RELEVANCE',
            },
            headers=CROSS_HEADERS,
            timeout=20,
        )
    except httpx.HTTPError as e:
        return None, f'unavailable ({type(e).__name__})'
    if r.status_code == 403:
        return None, 'blocked'
    if r.status_code != 200:
        return None, f'unavailable (HTTP {r.status_code})'
    try:
        return parse_cross(r.json(), limit), 'ok'
    except ValueError:
        return None, 'unavailable (invalid JSON)'
