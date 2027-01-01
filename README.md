# HTS Code & US Tariff Lookup: Duty Rates by HTS Code or Product Keywords

**Free demo:** blank input runs a free demo of up to 5 rows. Demo rows carry `demo: true` and have no per-result charge; the small Apify Actor-start fee can still apply. Enter your own input to run for real.

Look up US Harmonized Tariff Schedule (HTS) codes and import duty rates from the official USITC schedule by HTS code, product keywords, or a batch list, and get clean records with the Column 1 General, Special (FTA) and Column 2 rates, units, footnotes and hierarchy.

> **What it is not:** not a licensed customs broker or binding CBP ruling — this looks up official USITC Harmonized Tariff Schedule rates. **Try it free in your browser:** [pandafederation.com/tools/hts-tariff-lookup/](https://pandafederation.com/tools/hts-tariff-lookup/). **Pricing:** free browser snapshot & MIT CLI; full-schedule [Apify Actor](https://apify.com/pandadad0214/hts-tariff-lookup) is $0.0015/result (+ $0.00005 start).

[![Latest release](https://img.shields.io/github/v/release/pandadad0214/hts-tariff-lookup)](https://github.com/pandadad0214/hts-tariff-lookup/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Download:** [latest release (v1.0.0 package)](https://github.com/pandadad0214/hts-tariff-lookup/releases/latest) · **Run online:** [HTS Code & US Tariff Lookup on Apify](https://apify.com/pandadad0214/hts-tariff-lookup)

**Try it free in your browser (no signup):** [US HTS Tariff & Duty Rate Lookup](https://pandafederation.com/tools/hts-tariff-lookup/)

## How to use this

**One command (local, no account or API key):**

```bash
uvx --from https://github.com/pandadad0214/hts-tariff-lookup/releases/latest/download/hts_tariff_lookup-1.0.0-py3-none-any.whl hts-tariff-lookup 8471.30 "cotton t-shirt"
```

1. Run it on Apify: open the [Apify Store page](https://apify.com/pandadad0214/hts-tariff-lookup), enter HTS codes or product keywords, and click **Start**. Download Excel or CSV from the run's key-value store.
2. Or run it locally with the command above (or install the release package, see below).
3. Or call it from an AI agent through Apify's MCP server (see **For AI agents**).

Next step: read the [official CROSS rulings](https://rulings.cbp.gov/) for a code before relying on a classification.

## For AI agents

| | |
|---|---|
| Purpose | Find US HTS tariff lines and their duty rates for an HTS code or product description, from the official USITC schedule. |
| Use when | You have an HTS code (full or partial) or product words and need the matching HTS lines, descriptions, duty rates, units and footnotes. |
| Do not use when | You need a legally binding classification, landed-cost totals, Chapter 99 additional duties, AD/CVD or country-specific measures. Output is official reference data, not customs advice. |
| Install | Apify Actor `pandadad0214/hts-tariff-lookup`, or `uvx --from <release wheel> hts-tariff-lookup` locally. |
| Entry point | Apify MCP server: `https://mcp.apify.com/?tools=pandadad0214/hts-tariff-lookup`; API: `POST https://api.apify.com/v2/acts/pandadad0214~hts-tariff-lookup/run-sync-get-dataset-items`. |
| Inputs | `query` (string), `queries` (list, up to 100), `maxResultsPerQuery` (default 10), `maxResults` (default 200), `searchMode` (auto, code, keyword), `includeChapter99`, `includeRulings`. |
| Outputs | Dataset rows: `query`, `htsCode`, `description`, `fullDescription`, `indent`, `level`, `units`, `generalRate`, `specialRate`, `column2Rate`, `footnotes`, `chapter`, `heading`, `subheading`, `sourceUrl`, `crossSearchUrl`, `agentSummary`. `SUMMARY` record with `takeaway`. |
| Side effects and cost | Read-only lookups against public USITC data. On Apify: pay per HTS line returned plus Apify's small Actor-start fee; runs with no matches return no charged results. |
| Requirements | Internet access to hts.usitc.gov. No API key. |

## Install / Use

### On Apify (no install)

[Open HTS Code & US Tariff Lookup on Apify](https://apify.com/pandadad0214/hts-tariff-lookup). Input example:

```json
{
  "queries": ["8471.30", "6109.10.00", "lithium ion battery", "cotton t-shirt"],
  "maxResultsPerQuery": 5
}
```

API (returns the dataset items directly):

```bash
curl -X POST "https://api.apify.com/v2/acts/pandadad0214~hts-tariff-lookup/run-sync-get-dataset-items?token=$APIFY_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"queries": ["8471.30", "lithium ion battery"], "maxResultsPerQuery": 5}'
```

### MCP / AI agents

Add Apify's MCP server with this Actor enabled:

```json
{
  "mcpServers": {
    "apify": {
      "url": "https://mcp.apify.com/?tools=pandadad0214/hts-tariff-lookup"
    }
  }
}
```

The agent gets a tool that runs the lookup and returns the structured HTS records.

### Local command line

From the [latest release](https://github.com/pandadad0214/hts-tariff-lookup/releases/latest):

```bash
pip install https://github.com/pandadad0214/hts-tariff-lookup/releases/latest/download/hts_tariff_lookup-1.0.0-py3-none-any.whl
hts-tariff-lookup 8471.30 "lithium ion battery" --per-query 5
hts-tariff-lookup --input queries.txt --format csv > results.csv
hts-tariff-lookup 6109.10.00 --format json
```

Or download `hts-tariff-lookup-1.0.0.zip` from the release, unzip, and run `pip install ./hts_tariff_lookup-1.0.0-py3-none-any.whl`.

## What it returns

| Field | Meaning |
|---|---|
| `query`, `queryType`, `matchType` | Your query, whether it was treated as a code or keywords, and exact / child / nearest prefix / keyword match |
| `htsCode`, `description`, `fullDescription` | The HTS line, its own text, and the text with its parent lines (so "Other" makes sense) |
| `indent`, `level` | Hierarchy indent and level (heading, subheading, tariff line, statistical line) |
| `units` | Units of quantity |
| `generalRate` | Column 1 General duty rate |
| `specialRate` | Column 1 Special rate and the eligible programs / FTAs |
| `column2Rate` | Column 2 rate |
| `ratesInheritedFrom` | Set when a statistical line takes its rates from its parent tariff line |
| `footnotes`, `additionalDuties` | Footnotes/endnotes on the line, and additional duties text where the schedule shows it |
| `chapter`, `heading`, `subheading` | 2-, 4- and 6-digit levels |
| `htsRevision`, `sourceUrl` | The HTS revision used and the USITC page for the code |
| `crossSearchUrl`, `crossRulings` | Link to the CBP CROSS rulings search for the code; rulings list when `includeRulings` is on and CROSS allows automated search |

Example record:

```json
{
  "query": "8507.60",
  "htsCode": "8507.60.00",
  "description": "Lithium-ion batteries",
  "generalRate": "3.4%",
  "specialRate": "Free (A,AU,B,BH,C,CL,CO,D,E,IL,JO,KR,MA,OM,P,PA,PE,S,SG)",
  "column2Rate": "40%",
  "chapter": "85",
  "heading": "8507",
  "subheading": "8507.60",
  "sourceUrl": "https://hts.usitc.gov/search?query=8507.60.00"
}
```

## Data sources and limits

- **USITC HTS**: the full current schedule from the official USITC export (`hts.usitc.gov/reststop/exportList`), downloaded once per run and searched locally. Code lookups match by digits and include statistical breakouts. Keyword search matches the line and its parent descriptions, ranks by how well and how rarely the words match, and understands a few everyday words (laptop, solar panel, smartphone, coffee beans). It is a search aid, not a classifier.
- **CBP CROSS rulings**: the CROSS search API currently requires a browser reCAPTCHA check, so automated requests are refused. With `includeRulings: true` the Actor tries once, and if refused returns an empty `crossRulings` list, `crossRulingsStatus: "blocked"` and a `crossSearchUrl` link for each code, without failing the run.
- **Disclaimer**: official reference data from the USITC Harmonized Tariff Schedule of the United States. Not legal, customs or classification advice. Additional duties (for example Chapter 99 measures), quotas, AD/CVD orders and fees are not calculated. Confirm with a licensed customs broker or CBP before relying on a classification.

## Task examples

Set a maximum charge for each run before starting a larger job.

### Look up a tariff code

```json
{
  "query": "8471.30",
  "maxResultsPerQuery": 3,
  "maxResults": 3
}
```

### Compare products by keyword

```json
{
  "queries": [
    "cotton t-shirt",
    "lithium ion battery"
  ],
  "maxResultsPerQuery": 3,
  "maxResults": 6
}
```

## For developers

```bash
git clone https://github.com/pandadad0214/hts-tariff-lookup.git
cd hts-tariff-lookup
pip install -r requirements.txt
python -m pytest -q tests          # offline unit tests
python -m src.cli 8471.30          # command line
apify run                          # run as an Actor locally
```

Layout: `.actor/` Actor and storage schemas, `src/hts.py` schedule parsing and search, `src/sources.py` USITC/CROSS fetching with retries, `src/lookup.py` input validation and orchestration, `src/main.py` Apify Actor, `src/cli.py` command line, `tests/` offline tests with a fixture from the USITC export.

Lint: `ruff check .` and `ruff format --check .`.

## Links

- Panda Federation: [pandafederation.com](https://pandafederation.com)
- More tools: [Panda Federation Tools on GitHub](https://github.com/pandadad0214/panda-federation-tools)
- Follow on X: [@PandaFedHQ](https://x.com/PandaFedHQ)

## License

MIT

## Rate limits and upstream error handling

- **Retries with `Retry-After`:** USITC schedule fetches retry up to 4 times on transient failures and HTTP `429`/`503`, honoring numeric and HTTP-date `Retry-After` headers (capped at 30s) before falling back to linear backoff.
- **Fail-fast on client errors:** HTTP `400`, `401`, and `404` responses fail immediately without burning retries and surface the upstream status in the run error message.
