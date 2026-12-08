# Historical data import report

Imported **200,000 genuine US-Accidents records** to `project_k_mysql` from the pinned V12 release `us-accidents-last-200k-v1`. The importer checked the raw CSV and immutable analytical snapshot SHA-256 before reading. It used the original ID, geography, dates, descriptions, severity, raw fields and verified split; it compared state, city, coordinates and severity per ID against the pinned snapshot. Case-sensitive city scopes and all severity counts reconciled before commit.

| Metric | Observed |
| --- | ---: |
| Raw source rows | 200,000 |
| Frozen snapshot rows | 200,000 |
| Inserted | 200,000 |
| Duplicate source IDs | 0 |
| Rejected or quarantined | 0 |
| S1 Low, source code 2 | 132,253 |
| S2 Moderate, source code 3 | 37,480 |
| S3 High, source code 4 | 30,267 |
| Unknown | 0 |
| State/DC codes | 49 |
| Named state-city pairs | 9,265 |
| Records with city missing | 7 across 5 state-only groups |
| Initial import duration | 101.471 s |
| Rerun | 0 inserted, 200,000 already present, 1.316 s |

The three normalized severity totals sum to 200,000. Distinct source IDs are retained even when location, time and severity coincide. No artificial rows were added to the operational dataset. State and city counts below are record counts. All 9,270 grouped rows, including the five blank-city groups, are in [historical-city-counts.csv](historical-city-counts.csv). The first two runs' structured reports are in ignored `data/historical-import.json` and `data/historical-rerun.json`, with full state totals and reconciliation detail.

| Example scope | Records | S1 | S2 | S3 | Unknown |
| --- | ---: | ---: | ---: | ---: | ---: |
| Los Angeles, CA | 4,179 | 3,429 | 560 | 190 | 0 |
| Chicago, IL | 3,037 | 985 | 1,760 | 292 | 0 |
| Fort Collins, CO | 49 | 17 | 27 | 5 | 0 |

## Source and licensing

`US_Accidents_Last_200k.csv` has SHA-256 `dd6754879e389a6e4510b7dd2ac07c4c238a834bed16cade6f7963a80bcd77ef`. The raw extract includes ID, provider, original severity, start/end coordinates and timestamps, description, address fields, time zone, road attributes and weather. Start and end represent source local wall time, with the time zone preserved separately. `historical.sqlite3` has SHA-256 `dc6e5f6a573b40a918bce1e354e0b5fa59d8ad6dd4bcbdebdd04c78ed9fbea0d` and exists in the designated V12 Git commit.

Keep the original CSV and snapshot outside Git in this repository. Use the project owner's known copy of the exact 200k CSV. A fresh Kaggle export may differ. The dataset's research/noncommercial terms are described in the upstream distribution. This checkpoint is a local noncommercial development import. [US-Accidents dataset](https://www.kaggle.com/datasets/sobhanmoosavi/us-accidents) · [License and attribution](https://huggingface.co/datasets/nateraw/us-accidents/blob/main/README.md)

## State/DC totals

| Code | Records | Code | Records | Code | Records |
| --- | ---: | --- | ---: | --- | ---: |
| AL | 1,112 | MA | 917 | OK | 720 |
| AR | 538 | MD | 5,564 | OR | 12,849 |
| AZ | 4,053 | ME | 697 | PA | 2,312 |
| CA | 40,134 | MI | 6,963 | RI | 1,003 |
| CO | 4,846 | MN | 3,102 | SC | 2,147 |
| CT | 2,558 | MO | 3,627 | SD | 21 |
| DC | 687 | MS | 407 | TN | 2,665 |
| DE | 444 | MT | 151 | TX | 12,819 |
| FL | 16,183 | NC | 6,253 | UT | 8,405 |
| GA | 7,305 | ND | 16 | VA | 6,336 |
| IA | 610 | NE | 239 | VT | 100 |
| ID | 359 | NH | 1,351 | WA | 5,739 |
| IL | 9,097 | NJ | 5,255 | WI | 1,966 |
| IN | 2,343 | NM | 268 | WV | 568 |
| KS | 1,080 | NV | 344 | WY | 72 |
| KY | 1,168 | NY | 9,459 |  |  |
| LA | 1,054 | OH | 4,094 |  |  |
