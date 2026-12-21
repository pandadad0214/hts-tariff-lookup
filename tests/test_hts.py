"""Unit tests for HTS Code & US Tariff Lookup (offline, fixture from the official USITC export)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from src import sources
from src.hts import build_schedule, code_lookup, digits, dotted, is_code_query, keyword_search, public_record
from src.lookup import InputError, lookup, normalize_input, query_type
from src.sources import SourceError, fetch_cross, parse_cross

FIX = json.loads((Path(__file__).parent / 'fixture_hts.json').read_text())


@pytest.fixture(scope='module')
def entries():
    return build_schedule(FIX)


def test_code_detection():
    assert is_code_query('8471.30')
    assert is_code_query('6109.10.00')
    assert is_code_query('8471300100')
    assert is_code_query(' 0101 ')
    assert not is_code_query('lithium ion battery')
    assert not is_code_query('8')
    assert not is_code_query('8471.30 laptops')
    assert digits('8471.30.01.00') == '8471300100'
    assert dotted('8471300100') == '8471.30.01.00'
    assert dotted('847130') == '8471.30'


def test_hierarchy_and_inherited_rates(entries):
    by = {e['htsCode']: e for e in entries}
    stat = by['6109.10.00.12']
    assert stat['generalRate'] == '16.5%'
    assert stat['ratesInheritedFrom'] == '6109.10.00'
    assert stat['fullDescription'].startswith('T-shirts, singlets')
    assert "Men's (338)" in stat['fullDescription']
    assert stat['level'] == 'statistical line'
    assert stat['chapter'] == '61' and stat['heading'] == '6109' and stat['subheading'] == '6109.10'
    lap = by['8471.30.01.00']
    assert lap['generalRate'] == 'Free' and lap['column2Rate'] == '35%'
    assert lap['units'] == ['No.']


def test_superior_rows_are_parents_not_results(entries):
    assert all(e['htsCode'] for e in entries)
    cattle = next(e for e in entries if e['htsCode'] == '0102.29.40.62')
    assert 'Cattle:' in cattle['parentDescriptions']
    assert 'For immediate slaughter:' in cattle['parentDescriptions']


def test_code_lookup(entries):
    res = code_lookup(entries, '6109.10.00', 50)
    assert res[0]['htsCode'] == '6109.10.00' and res[0]['matchType'] == 'exact'
    assert all(r['htsCode'].startswith('6109.10.00') for r in res)
    assert len(res) > 5
    res = code_lookup(entries, '8471.30', 10)
    assert [r['htsCode'] for r in res] == ['8471.30.01.00']
    assert res[0]['matchType'] == 'child'
    res = code_lookup(entries, '8471300100', 10)
    assert res[0]['htsCode'] == '8471.30.01.00' and res[0]['matchType'] == 'exact'
    assert code_lookup(entries, '0101', 3)[0]['htsCode'] == '0101'
    assert code_lookup(entries, '9999.99', 5) == []


def test_keyword_search(entries):
    res = keyword_search(entries, 'lithium ion battery', 5)
    assert res and res[0]['htsCode'] == '8507.60.00'
    res = keyword_search(entries, 'lithium-ion battery', 5)
    assert res[0]['htsCode'] == '8507.60.00'
    res = keyword_search(entries, 'cotton t-shirt', 5)
    codes = [r['htsCode'] for r in res]
    assert any(c.startswith('6109.10.00') for c in codes)
    res = keyword_search(entries, 'laptop', 5)
    assert res and res[0]['htsCode'] == '8471.30.01.00'
    assert keyword_search(entries, 'zzqx nonexistent thing', 5) == []
    assert keyword_search(entries, '   ', 5) == []


def test_public_record_fields(entries):
    e = code_lookup(entries, '8507.60.00', 1)[0]
    rec = public_record(e, '8507.60.00', 'code', 'Revision 24 (2026)')
    for k in (
        'query',
        'htsCode',
        'description',
        'indent',
        'units',
        'generalRate',
        'specialRate',
        'column2Rate',
        'footnotes',
        'chapter',
        'heading',
        'subheading',
        'sourceUrl',
    ):
        assert k in rec
    assert rec['sourceUrl'].startswith('https://hts.usitc.gov/search?query=')


def test_input_validation():
    opts, demo = normalize_input({})
    assert demo and len(opts['queries']) == 3
    opts, demo = normalize_input({'query': '8471.30', 'queries': ['8471.30', ' cotton  t-shirt ', '']})
    assert not demo and opts['queries'] == ['8471.30', 'cotton t-shirt']
    opts, _ = normalize_input({'queries': 'laptop'})
    assert opts['queries'] == ['laptop']
    opts, _ = normalize_input({'query': 'laptop', 'maxResultsPerQuery': 9999, 'maxResults': 0})
    assert opts['maxResultsPerQuery'] == 100 and opts['maxResults'] == 1
    with pytest.raises(InputError):
        normalize_input({'queries': [123, {'a': 1}]})
    with pytest.raises(InputError):
        normalize_input({'query': 'x' * 500})
    with pytest.raises(InputError):
        normalize_input({'queries': [f'item {i}' for i in range(101)]})
    with pytest.raises(InputError):
        normalize_input({'query': 'laptop', 'searchMode': 'fuzzy'})
    with pytest.raises(InputError):
        normalize_input({'query': 'laptop', 'maxResults': 'many'})
    assert query_type('8471.30', 'auto') == 'code'
    assert query_type('8471.30', 'keyword') == 'keyword'
    assert query_type('laptop', 'code') == 'code'


def _mock_client(cross_status=403):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if 'exportList' in url:
            return httpx.Response(200, json=FIX)
        if 'releaseList' in url:
            return httpx.Response(
                200, json=[{'status': 'archive'}, {'status': 'current', 'title': 'Revision 24 (2026)'}]
            )
        if 'rulings.cbp.gov/api/search' in url:
            if cross_status == 200:
                return httpx.Response(
                    200,
                    json={
                        'rulings': [
                            {
                                'rulingNumber': 'N123456',
                                'rulingDate': '2024-01-05T00:00:00',
                                'subject': 'The tariff classification of a lithium-ion battery',
                                'collection': 'NY',
                                'tariffs': ['8507.60.0020'],
                            }
                        ]
                    },
                )
            return httpx.Response(403, json={'message': 'Security parameters are missing from this request context.'})
        return httpx.Response(404)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_lookup_batch_and_rulings_blocked():
    async def go():
        async with _mock_client() as http:
            opts, demo = normalize_input(
                {
                    'queries': ['8471.30', 'lithium ion battery', 'zzqx nothing'],
                    'includeRulings': True,
                    'maxResultsPerQuery': 3,
                }
            )
            assert not demo
            return await lookup(http, opts)

    rows, meta = asyncio.run(go())
    assert rows
    assert meta['htsRevision'] == 'Revision 24 (2026)'
    assert meta['queriesWithNoResults'] == ['zzqx nothing']
    assert meta['crossRulingsStatus'] == 'blocked'
    assert 'crossRulingsNote' in meta
    for r in rows:
        assert r['crossRulings'] == [] and r['crossRulingsStatus'] == 'blocked'
        assert r['crossSearchUrl'].startswith('https://rulings.cbp.gov/search?term=')
        assert r['disclaimer']


def test_lookup_rulings_ok_and_total_cap():
    async def go():
        async with _mock_client(200) as http:
            opts, _ = normalize_input({'query': '8507.60', 'includeRulings': True, 'maxResults': 2})
            return await lookup(http, opts)

    rows, meta = asyncio.run(go())
    assert len(rows) == 2
    assert meta['crossRulingsStatus'] == 'ok'
    assert rows[0]['crossRulings'][0]['rulingNumber'] == 'N123456'
    assert rows[0]['crossRulings'][0]['date'] == '2024-01-05'
    assert rows[0]['crossRulings'][0]['url'] == 'https://rulings.cbp.gov/ruling/N123456'


def test_lookup_source_down(monkeypatch):
    async def no_sleep(_):
        return None

    monkeypatch.setattr(sources.asyncio, 'sleep', no_sleep)

    def handler(request):
        return httpx.Response(503, text='down')

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            opts, _ = normalize_input({'query': '8471.30'})
            return await lookup(http, opts)

    with pytest.raises(SourceError):
        asyncio.run(go())


def test_cross_helpers():
    assert parse_cross({}, 5) == []
    assert parse_cross({'rulings': [{'subject': 'no number'}]}, 5) == []

    async def go():
        async with _mock_client() as http:
            return await fetch_cross(http, '8507.60.00')

    rulings, status = asyncio.run(go())
    assert rulings is None and status == 'blocked'
