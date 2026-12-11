# NAICS 2022 descriptions

`naics_2022.csv` lists every NAICS 2022 code from 2 to 6 digits, 2,125 rows in all. Each row has the official title, the level, the parent code, a cleaned description, and two lists of example activities. The text is meant to be fed to a text embedder later, so every field describes its own code and doesn't send the reader somewhere else.

`build_naics.py` downloads the sources and rebuilds the CSV from them.

## Rebuild

You need [uv](https://docs.astral.sh/uv/).

```
uv run python build_naics.py            # uses cached downloads in data/raw/
uv run python build_naics.py --refresh  # downloads the sources again
```

The script prints row counts and how many rows each cleaning rule changed. It stops with an error if any check below fails.

## Sources

| file | publisher | used for |
|---|---|---|
| `2022_NAICS_Descriptions.xlsx` | U.S. Census Bureau | code, title, description prose |
| `2-6 digit_2022_Codes.xlsx` | U.S. Census Bureau | official code list and titles, checked against the descriptions file |
| `2022_NAICS_Index_File.xlsx` | U.S. Census Bureau | about 20,000 short activity phrases, each assigned to a US 6-digit code |
| `naics-scian-2022-element-v1-eng.csv` | Statistics Canada | examples and inclusions for Canadian 6-digit codes |
| `naics-scian-2022-structure-v1-eng.csv` | Statistics Canada | Canadian titles, used to check that a Canadian code means the same thing as the US one |

Census files come from https://www.census.gov/naics/. Statistics Canada files come from the NAICS Canada 2022 v1.0 page. All five are saved to `data/raw/`, which git ignores.

## Columns

| column | meaning |
|---|---|
| `naics_code` | Code as a string. Three sectors are ranges: `31-33`, `44-45`, `48-49`. |
| `title` | Official title, without the Census footnote marker `T`. |
| `level` | `Sector` (2 digits), `Subsector` (3), `Industry Group` (4), `NAICS Industry` (5) or `National Industry` (6). |
| `parent_code` | Empty for sectors. A 3-digit code's parent is its sector, so 311's parent is `31-33`. |
| `description` | Cleaned Census prose on one line. |
| `index_entries` | Census index phrases, separated by `; `. |
| `canada_examples` | Statistics Canada examples and inclusions, separated by `; `. |

Counts: 20 sectors, 96 subsectors, 308 industry groups, 689 NAICS industries and 1,012 national industries.

Here is part of the row for 541511, Custom Computer Programming Services:

- description: "This U.S. industry comprises establishments primarily engaged in writing, modifying, testing, and supporting software to meet the needs of a particular customer."
- index_entries: "Applications software programming services, custom computer; Computer programming services, custom; Industrial robot programming services; Web (i.e., Internet) page design services, custom; …"

## How the description is cleaned

- Census gives 522 five-digit rows only the text "See industry description for NNNNNN." Each now carries the text of the 6-digit code it named.
- Census leaves 154 four-digit rows empty. 140 are filled from their only 5-digit child and 14 from their 3-digit parent; in both cases the two codes have the same title. Because the text is copied, it can name another level, such as "This industry comprises…" on an industry group.
- The `Cross-References.` section is removed. In the spreadsheet it is cut off mid-sentence anyway.
- Sector rows lose their "The Sector as a Whole" header.
- Sentences that send the reader to a different code are dropped, for example "…beverages are classified in Subsector 312." This removes 104 sentences from 57 rows. A sentence that names the row's own code or one of its ancestors is kept.
- Illustrative Examples are kept and joined onto one line: `Illustrative Examples: Barley farming; Rye farming; ….`
- Runs of whitespace become single spaces. Descriptions are not shortened: they run from 74 to 5,941 characters, with a median of 364.

When a 5-digit code has only one 6-digit code under it, both rows have the same description, for example 11111 and 111110.

## How the example columns are filled

**index_entries.** A 6-digit code gets its own Census index phrases. A 5-digit code gets every phrase from the codes under it. A code with 2 to 4 digits would get thousands this way, so it gets a sample instead: one phrase from each 6-digit code under it in turn, until it reaches 100 (`ROLLUP_CAP` in the script). That way every industry underneath is represented. Phrases that use the same words in a different order are kept only once, so "Computer programming services, custom" and "Custom computer programming services" count as one. Two 6-digit codes have no index phrases: 112130 (Dual-Purpose Cattle Ranching and Farming) and 541120 (Offices of Notaries). Their 5-digit parents have none either.

**canada_examples.** This column uses Statistics Canada's "All examples" and "Inclusion(s)" lists. It skips "Exclusion(s)", because those describe other industries. Canada and the US share the same NAICS codes only down to 5 digits, and below that each country splits industries its own way. So Canadian entries are attached in two places:

- At 5 digits, when the US code exists and its title is similar to the Canadian title. Similar means the titles share at least half their words, or they differ only in spelling ("centres" and "centers", "Non-chocolate" and "Nonchocolate").
- At 6 digits, only when the code is the same and the titles share at least 60% of their words. Example: Canada's 212114 is "Bituminous coal mining" and the US 212114 is "Surface Coal Mining", so that pair is left out. A US 6-digit code that is the only one under its 5-digit parent also gets the parent's Canadian entries.

Codes with 2 to 4 digits get a sample of the Canadian entries in the same way as index_entries. Canadian entries that repeat an index phrase in the same row are dropped. 131 Canadian 5-digit codes aren't used because they don't match a US industry. These are mostly Canada's own wholesale sector 41, plus a few pairs whose titles differ, such as "Universities" and "Colleges, Universities, and Professional Schools". 1,402 rows have Canadian entries.

Canadian entries use Canadian spelling and are mostly lowercase. They are left as published.

## Checks

The script stops with an error if:

- a description is empty;
- any pointer, cross-reference, sector header or cross-code sentence is left;
- any column contains a newline;
- a code appears twice;
- a parent code is missing from the dataset;
- more than 5 rows have no index entries.
