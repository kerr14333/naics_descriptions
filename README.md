# NAICS 2022 descriptions

`naics_2022.csv` lists every NAICS 2022 code from 2 to 6 digits, 2,125 rows in all. Each row has the official title, the level, the parent code, a cleaned description, and two lists of example activities.

The CSV is meant as input to a text embedding model, a program that turns each code's text into numbers so that similar industries get similar numbers. The companion repo `naics_vectors` does that. For an embedding, a text should describe its own code only. So the cleaning removes everything that points the reader to another code instead ("See industry description for…", "…are classified in Subsector 312").

The CSV is committed to this repo, so you can use it without running anything. It is UTF-8, with every field in double quotes. `build_naics.py` rebuilds it from the original sources.

## Columns

| column | meaning |
|---|---|
| `naics_code` | Code as text. Three sectors are ranges: `31-33`, `44-45`, `48-49`. |
| `title` | Official title, without the Census footnote marker `T`. |
| `level` | `Sector` (2 digits), `Subsector` (3), `Industry Group` (4), `NAICS Industry` (5) or `National Industry` (6). |
| `parent_code` | The code one level up. Empty for sectors. A 3-digit code's parent is its sector, so 311's parent is `31-33`. |
| `description` | The Census definition, cleaned, on one line. Never empty. Some rows share text with another level (see below). |
| `index_entries` | Short activity phrases from the Census NAICS index, separated by `; `. For 2- to 4-digit codes this is a sample of up to 100 phrases from the codes underneath. Empty for 4 rows. |
| `canada_examples` | Example activities from Statistics Canada, separated by `; `. Empty for 695 rows, where no Canadian industry matched. |

Counts: 20 sectors, 96 subsectors, 308 industry groups, 689 NAICS industries and 1,012 national industries.

Part of the row for 541511, Custom Computer Programming Services:

- description: "This U.S. industry comprises establishments primarily engaged in writing, modifying, testing, and supporting software to meet the needs of a particular customer."
- index_entries: "Applications software programming services, custom computer; Computer programming services, custom; Industrial robot programming services; Web (i.e., Internet) page design services, custom; …"

## How the description is cleaned

- **Pointers.** Census gives 522 five-digit rows only the text "See industry description for NNNNNN." Each of these now carries the text of the 6-digit code it named.
- **Empty rows.** Census leaves 154 four-digit rows empty. 140 are filled from their only 5-digit child and 14 from their 3-digit parent; in both cases the two codes have the same title. Because the text is copied, it can name another level, such as "This industry comprises…" on an industry group.
- **Cross-references.** The `Cross-References.` section is removed. In the spreadsheet it is cut off mid-sentence anyway.
- **Sector headers.** Sector rows lose their "The Sector as a Whole" header.
- **Cross-code sentences.** Sentences that send the reader to a different code are dropped, for example "…beverages are classified in Subsector 312." This removes 104 sentences from 57 rows. A sentence that names the row's own code or one of its ancestors is kept.
- **Illustrative examples.** These are kept, joined onto one line: `Illustrative Examples: Barley farming; Rye farming; ….`
- **Whitespace.** Runs of spaces and line breaks become single spaces.

Descriptions are not shortened: they run from 74 to 5,941 characters, with a median of 364. Many are longer than some embedding models can read at once; `naics_vectors` handles that by splitting long texts into pieces.

**Shared text.** When a 5-digit code has only one 6-digit code under it, the two are the same industry and have the same description, for example 11111 and 111110. An embedding model will give them almost identical vectors. That is correct, but remember it if you count "distinct" industries.

## How the example columns are filled

**index_entries.**
- A 6-digit code gets its own Census index phrases.
- A 5-digit code gets every phrase from the codes under it.
- A code with 2 to 4 digits would get thousands that way. Instead, it takes one phrase from each 6-digit code under it in turn until it has 100 (`ROLLUP_CAP` in the script), so every industry underneath is represented.

Phrases that use the same words in a different order are kept once, in the first wording found in the Census file. So "Computer programming services, custom" and "Custom computer programming services" count as one.

Two 6-digit codes have no index phrases in the Census file: 112130 (Dual-Purpose Cattle Ranching and Farming) and 541120 (Offices of Notaries). Their 5-digit parents are therefore empty too.

**canada_examples.** This column takes Statistics Canada's "All examples" and "Inclusion(s)" lists. It skips "Exclusion(s)", because those describe other industries. Canada and the US use the same NAICS codes down to 5 digits; below that, each country splits industries its own way. So Canadian entries are attached in two places:

- **At 5 digits**, when the US code exists and its title is similar to Canada's. Similar means the titles share at least half their words, or differ only in spelling ("centres" and "centers", "Non-chocolate" and "Nonchocolate").
- **At 6 digits**, only when the code is the same and the titles share at least 60% of their words. The bar is higher here because a shared 6-digit code doesn't guarantee a shared meaning. For example, Canada's 212114 is "Bituminous coal mining" while the US 212114 is "Surface Coal Mining", so that pair is left out.
- **A US 6-digit code that is the only one under its 5-digit parent** also gets the parent's Canadian entries.

Codes with 2 to 4 digits get a sample of the Canadian entries, chosen the same way as for `index_entries`. Canadian entries that repeat an index phrase in the same row are dropped.

131 Canadian 5-digit codes aren't used because they don't match a US industry. Most belong to Canada's own wholesale sector, 41. The rest are pairs whose titles differ, such as "Universities" against "Colleges, Universities, and Professional Schools".

Canadian entries use Canadian spelling and are mostly lowercase; they are left as published.

## Sources

| file | publisher | used for |
|---|---|---|
| `2022_NAICS_Descriptions.xlsx` | U.S. Census Bureau | code, title, description |
| `2-6 digit_2022_Codes.xlsx` | U.S. Census Bureau | official code list and titles, checked against the descriptions file |
| `2022_NAICS_Index_File.xlsx` | U.S. Census Bureau | about 20,000 short activity phrases, each assigned to a US 6-digit code |
| `naics-scian-2022-element-v1-eng.csv` | Statistics Canada | examples and inclusions for Canadian 6-digit codes |
| `naics-scian-2022-structure-v1-eng.csv` | Statistics Canada | Canadian titles, used to check that a Canadian code means the same thing as the US one |

The Census files come from https://www.census.gov/naics/ (NAICS 2022 edition). The Statistics Canada files are NAICS Canada 2022 version 1.0, from https://www.statcan.gc.ca/en/statistical-programs/document/naics-scian-2022-element-v1-eng.csv and the matching `structure` file. Census files are U.S. government works. Statistics Canada files are published under the Statistics Canada Open Licence.

All five are saved to `data/raw/` when the script runs. That folder is not tracked by git.

## Rebuild

You need [uv](https://docs.astral.sh/uv/), a Python installer. On Windows, install it in PowerShell with `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`. `uv run` installs the packages the script needs (pandas, openpyxl, requests) the first time, into a `.venv` folder inside the project.

```
uv run python build_naics.py            # uses the copies already in data/raw/, downloading any that are missing
uv run python build_naics.py --refresh  # downloads all sources again
```

The script prints row counts and how many rows each cleaning rule changed.

## Checks

The script stops with an error, and writes nothing, if:

- a description is empty;
- any "See industry description" text, cross-reference section, sector header, or sentence pointing to another code is left;
- any column contains a line break;
- a code appears twice;
- a parent code is missing from the dataset;
- more than 5 rows have no index entries.
