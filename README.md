# NAICS 2022 descriptions

`naics_2022.csv` lists every NAICS 2022 code from 2 to 6 digits (2,125 rows). Each row has a title, its level, its parent code, and a self-contained description. The text is cleaned for later use as input to a text embedder.

## Rebuild

```
uv run python build_naics.py            # uses cached downloads in data/raw/
uv run python build_naics.py --refresh  # re-download from census.gov
```

## Sources (U.S. Census Bureau)

- `2022_NAICS_Descriptions.xlsx` gives the code, title and description text.
- `2-6 digit_2022_Codes.xlsx` is the official code and title list. The script checks it against the descriptions file and takes its titles from this list.

Both come from https://www.census.gov/naics/ and are saved to `data/raw/`, which git ignores.

## Columns

| column | meaning |
|---|---|
| `naics_code` | Code as a string. Three sectors are ranges: `31-33`, `44-45`, `48-49`. |
| `title` | Official title, with the Census footnote `T` removed. |
| `level` | `Sector` (2 digits), `Subsector` (3), `Industry Group` (4), `NAICS Industry` (5) or `National Industry` (6). |
| `parent_code` | Empty for sectors. A 3-digit code's parent is its sector, so 311's parent is `31-33`. |
| `description` | Cleaned prose on a single line. |

Counts: 20 sectors, 96 subsectors, 308 industry groups, 689 NAICS industries and 1,012 national industries.

## Cleaning

- The 522 five-digit rows that only say "See industry description for NNNNNN." now carry the text of that 6-digit code.
- Census leaves 154 four-digit rows empty. The script fills 140 of them from their only 5-digit child, which has the same title. It fills the other 14 from their 3-digit parent, which also has the same title. Because the text is copied, the wording can name another level, such as "This industry comprises…" on an industry group.
- The `Cross-References.` section is removed. In the xlsx it is truncated anyway, ending at "Establishments primarily engaged in--".
- Sector rows lose their "The Sector as a Whole" header.
- Sentences that send the reader to a different code are dropped, for example "…beverages are classified in Subsector 312." This removes 104 sentences from 57 rows. A sentence that names the row's own code or one of its ancestors is kept.
- Illustrative Examples stay, joined onto one line: `Illustrative Examples: Barley farming; Rye farming; ….`
- Runs of whitespace and newlines become single spaces. Descriptions are not truncated: they run from 74 to 5,941 characters, with a median of 364.

When the 5-digit and 6-digit codes are identical, both rows carry the same description, for example 11111 and 111110.

The script stops with an error if a description is empty, if any pointer, cross-reference or sector header text is left, if a cross-code sentence is left, if a code appears twice, or if a parent code is missing from the dataset.
