# Lead Finder

Config driven Python research scripts for finding B2B companies by region and buyer type. The scripts search the web, inspect company pages, extract public contact details, apply relevance filters, and maintain CSV/JSONL lead lists.

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python lead_research_regions_v11_working.py --help
```

Choose a YAML configuration from `configs/eu`, `configs/global`, or `configs/buyer_types`; inspect its queries and filters before a run. For example:

```bash
python lead_research_regions_v11_working.py --config configs/eu/germany.yaml --provider ddgs --output-prefix runs/germany
```

The repository contains several numbered iterations of the region research script and a separate LinkedIn research script. The checked-in `Instruction.md` describes an older V8 workflow and references files absent from this repository; use the actual filenames above. Search provider availability and result quality vary by region. Review extracted contacts before using them.

## Data

`master_companies.csv`, `master_companies.jsonl`, and the `seen_*.txt` files are checked-in working data. Avoid committing private client data or API keys. The Serper provider requires `SERPER_API_KEY`; the DDGS path may require the `ddgs` package in addition to the current requirements file.

## Status

Research prototype with multiple script versions. No automated test or deployment claim is made here.
