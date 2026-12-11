"""Build naics_2022.csv: every NAICS 2022 code (2-6 digit) with title, level,
parent, and a self-contained description suitable for a text embedder.

Sources:
  - Census 2022_NAICS_Descriptions.xlsx   Code, Title, Description prose
  - Census 2-6 digit_2022_Codes.xlsx      canonical code/title list (cross-check)
  - Census 2022_NAICS_Index_File.xlsx     ~20k activity phrases on US 6-digit codes
  - Statistics Canada NAICS Canada 2022   examples and inclusions on Canadian
    6-digit codes (structure file gives Canadian titles for matching)

Cleaning:
  - "See industry description for NNNNNN." pointers -> the target's text
  - empty 4-digit rows -> text of the same-titled sole 5-digit child, else the
    same-titled 3-digit parent, else the children's texts joined
  - drop the "Cross-References." tail, the "The Sector as a Whole" header, and
    sentences that send the reader to another code ("...classified in Subsector 312");
    references to the row's own code or its ancestors are kept
  - keep Illustrative Examples, flattened to "Illustrative Examples: a; b; c."
  - strip the trailing footnote "T" from titles; collapse whitespace

Keyword columns (entries joined with "; "):
  - index_entries: Census index phrases. 6-digit codes get their own; 5-digit codes
    get all of their children's; 2-4 digit codes get a round-robin sample across
    their 6-digit descendants, capped at ROLLUP_CAP.
  - canada_examples: StatCan "All examples" + "Inclusion(s)" (Exclusions skipped).
    Canada shares the US structure only to 5 digits, so a Canadian 6-digit code's
    entries go to the US 5-digit code with the same code and a similar title, and
    to a US 6-digit code only when the code and title match (or when the US 5-digit
    code has a single 6-digit child). Levels 2-4 roll up like index_entries.
    Entries that duplicate an index entry in the same row are dropped.

Run: uv run python build_naics.py [--refresh]
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "naics_2022.csv"

SOURCES = {
    "descriptions": (
        "https://www.census.gov/naics/2022NAICS/2022_NAICS_Descriptions.xlsx",
        RAW / "2022_NAICS_Descriptions.xlsx",
    ),
    "codes": (
        "https://www.census.gov/naics/2022NAICS/2-6%20digit_2022_Codes.xlsx",
        RAW / "2-6_digit_2022_Codes.xlsx",
    ),
    "index": (
        "https://www.census.gov/naics/2022NAICS/2022_NAICS_Index_File.xlsx",
        RAW / "2022_NAICS_Index_File.xlsx",
    ),
    "canada_elements": (
        "https://www.statcan.gc.ca/en/statistical-programs/document/naics-scian-2022-element-v1-eng.csv",
        RAW / "naics-scian-2022-element-v1-eng.csv",
    ),
    "canada_structure": (
        "https://www.statcan.gc.ca/en/statistical-programs/document/naics-scian-2022-structure-v1-eng.csv",
        RAW / "naics-scian-2022-structure-v1-eng.csv",
    ),
}
ROLLUP_CAP = 100          # max keyword entries on 2-4 digit rows
TITLE_SIMILARITY_5 = 0.5  # token Jaccard to treat a Canadian 5-digit title as the same industry
TITLE_SIMILARITY_6 = 0.6  # stricter at 6 digits, where the two countries often split differently
SPELLING_RATIO = 0.85     # or: titles nearly identical as letter strings ("sugar cane" ~ "sugarcane")
CANADA_TYPES = {"All examples", "Inclusion(s)"}
USER_AGENT = "naics-descriptions-builder/0.1"

LEVELS = {2: "Sector", 3: "Subsector", 4: "Industry Group", 5: "NAICS Industry", 6: "National Industry"}
SECTOR_RANGES = {"31": "31-33", "32": "31-33", "33": "31-33",
                 "44": "44-45", "45": "44-45", "48": "48-49", "49": "48-49"}

POINTER = re.compile(r"^\s*See industry description for\s+(\d+)\.?\s*$", re.IGNORECASE)
CROSSREF = re.compile(r"\s*Cross-References\..*$", re.IGNORECASE | re.DOTALL)
SECTOR_HEADER = re.compile(r"^\s*The Sector as a Whole\s*", re.IGNORECASE)
ILLUSTRATIVE = re.compile(r"Illustrative Examples:\s*(.*)$", re.IGNORECASE | re.DOTALL)
REFERS_ELSEWHERE = re.compile(
    r"\b(?:classified|included) in (?:Sector|Subsector|Industry Group|Industry|U\.S\. Industry) \d"
)
CODE_REF = re.compile(
    r"\b(?:Sector|Subsector|Industry Group|Industry|U\.S\. Industry) (\d{2}-\d{2}|\d{2,6})\b"
)
# Census puts two spaces between sentences; single spaces follow abbreviations like "U.S.".
SENTENCE_SPLIT = re.compile(r"(?<=[.?!])\s{2,}")


# ---------------------------------------------------------------- download
def fetch(refresh: bool) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    for url, path in SOURCES.values():
        if path.exists() and not refresh:
            continue
        print(f"downloading {url}")
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
        r.raise_for_status()
        path.write_bytes(r.content)


# ---------------------------------------------------------------- helpers
def clean_title(t: str) -> str:
    t = re.sub(r"\s+", " ", str(t)).strip()
    return t[:-1].rstrip() if t.endswith("T") else t


def level_of(code: str) -> int:
    return 2 if "-" in code else len(code)


def parent_of(code: str) -> str:
    n = level_of(code)
    if n == 2:
        return ""
    if n == 3:
        return SECTOR_RANGES.get(code[:2], code[:2])
    return code[:-1]


def sort_key(code: str) -> str:
    # "31-33" sorts with 31x, "44-45" with 44x, etc.
    return code.split("-")[0] if "-" in code else code


def lineage(code: str) -> set[str]:
    """The code itself and all its ancestors."""
    out = set()
    while code:
        out.add(code)
        code = parent_of(code)
    return out


def points_elsewhere(sent: str, own: set[str]) -> bool:
    """True if the sentence sends the reader to a code outside this code's lineage."""
    if not REFERS_ELSEWHERE.search(sent):
        return False
    return any(ref not in own for ref in CODE_REF.findall(sent))


def clean_text(code: str, raw: str, stats: Counter) -> str:
    """Strip non-definitional parts; return single-line prose ('' if none)."""
    text = raw.replace("\r", "")
    if CROSSREF.search(text):
        stats["cross-references removed"] += 1
        text = CROSSREF.sub("", text)
    if SECTOR_HEADER.search(text):
        stats["sector header removed"] += 1
        text = SECTOR_HEADER.sub("", text)

    examples = ""
    m = ILLUSTRATIVE.search(text)
    if m:
        items = [ln.strip() for ln in m.group(1).split("\n") if ln.strip()]
        if items:
            examples = "Illustrative Examples: " + "; ".join(items) + "."
            stats["illustrative examples flattened"] += 1
        text = text[: m.start()]

    own = lineage(code)
    kept, dropped = [], 0
    for para in re.split(r"\n\s*\n", text):
        para = re.sub(r"\s*\n\s*", "  ", para.strip())
        for sent in SENTENCE_SPLIT.split(para):
            sent = sent.strip()
            if not sent:
                continue
            if points_elsewhere(sent, own):
                dropped += 1
                continue
            kept.append(sent)
    if dropped:
        stats["rows with cross-code sentences removed"] += 1
        stats["cross-code sentences removed"] += dropped

    out = " ".join(kept + ([examples] if examples else []))
    return re.sub(r"\s+", " ", out).strip()


# ---------------------------------------------------------------- keywords
STOPWORDS = {"and", "or", "of", "the", "for", "in", "from", "to", "a", "an", "with", "except", "i", "e"}
SPELLING = {"fibre": "fiber", "jewellery": "jewelry", "flavouring": "flavoring", "colour": "color",
            "centre": "center", "centres": "centers", "harbour": "harbor", "labour": "labor",
            "armoured": "armored", "mould": "mold", "labelling": "labeling", "plastic": "plastics",
            "aluminium": "aluminum", "crematoria": "crematories"}


def tokens(text: str) -> frozenset[str]:
    out = set()
    for w in re.findall(r"[a-z0-9]+", text.lower().replace("-", "")):
        w = SPELLING.get(w, w)
        if w in STOPWORDS:
            continue
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.add(w)
    return frozenset(out)


def similar(a: str, b: str, threshold: float) -> bool:
    ta, tb = tokens(a), tokens(b)
    if not (ta and tb):
        return False
    if len(ta & tb) / len(ta | tb) >= threshold:
        return True
    letters = lambda t: re.sub(r"[^a-z]", "", t.lower())
    return SequenceMatcher(None, letters(a), letters(b)).ratio() >= SPELLING_RATIO


def dedupe(entries) -> list[str]:
    """Keep the first of entries that share a word set ("X services, custom" ~ "custom X services")."""
    seen, out = set(), []
    for e in entries:
        e = re.sub(r"\s+", " ", str(e)).replace(";", ",").strip()
        k = tokens(e)
        if e and k not in seen:
            seen.add(k)
            out.append(e)
    return out


def round_robin(lists: list[list[str]], cap: int) -> list[str]:
    """Take one entry from each list in turn, so every child industry is represented."""
    out, seen, i = [], set(), 0
    while len(out) < cap and any(i < len(l) for l in lists):
        for l in lists:
            if i < len(l) and tokens(l[i]) not in seen:
                seen.add(tokens(l[i]))
                out.append(l[i])
                if len(out) == cap:
                    break
        i += 1
    return out


def load_index() -> dict[str, list[str]]:
    df = pd.read_excel(SOURCES["index"][1], dtype=str).dropna()
    df.columns = ["code", "entry"]
    df["code"] = df["code"].str.strip()
    df = df[df["code"].str.fullmatch(r"\d{6}")]  # drop "******" placeholder rows
    return {c: dedupe(g["entry"]) for c, g in df.groupby("code", sort=False)}


def load_canada() -> tuple[dict[str, list[str]], dict[str, str]]:
    el = pd.read_csv(SOURCES["canada_elements"][1], dtype=str, encoding="utf-8-sig")
    el.columns = [c.strip() for c in el.columns]
    el = el[el["Element Type Label"].isin(CANADA_TYPES)].dropna(subset=["Element Description"])
    el["Code"] = el["Code"].str.strip()
    st = pd.read_csv(SOURCES["canada_structure"][1], dtype=str, encoding="utf-8-sig")
    st.columns = [c.strip() for c in st.columns]
    titles = dict(zip(st["Code"].str.strip(), st["Class title"].str.strip()))
    entries = {c: dedupe(g["Element Description"]) for c, g in el.groupby("Code", sort=False)}
    return entries, titles


def keyword_columns(title: dict[str, str], children: dict[str, list[str]],
                    stats: Counter) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    codes = sorted(title, key=lambda k: (-level_of(k), k))  # deepest first

    # Census index: 6-digit own; 5-digit union of children; 2-4 round-robin sample.
    idx_raw = load_index()
    unknown = set(idx_raw) - set(title)
    if unknown:
        print(f"note: index codes not in NAICS list, skipped: {sorted(unknown)[:10]}")
    us: dict[str, list[str]] = {}
    for c in codes:
        n = level_of(c)
        if n == 6:
            us[c] = idx_raw.get(c, [])
        elif n == 5:
            us[c] = dedupe(e for k in sorted(children.get(c, [])) for e in us[k])
        else:
            six = sorted(k for k in title if level_of(k) == 6 and k in lineage_desc(c, children))
            us[c] = round_robin([us[k] for k in six], ROLLUP_CAP)
    stats["6-digit codes with no index entries"] = sum(
        1 for c in title if level_of(c) == 6 and not us[c])

    # Statistics Canada: attach at the shared 5-digit level, and at 6 digits when it matches.
    ca_raw, ca_title = load_canada()
    ca5: dict[str, list[str]] = {}
    ca6: dict[str, list[str]] = {}
    rejected = set()
    for cc, entries in ca_raw.items():
        c5 = cc[:5]
        if level_of(c5) == 5 and c5 in title and similar(title[c5], ca_title.get(c5, ""), TITLE_SIMILARITY_5):
            ca5.setdefault(c5, []).extend(entries)
            stats["Canadian 6-digit codes attached at 5 digits"] += 1
        else:
            rejected.add(c5)
        if cc in title and similar(title[cc], ca_title.get(cc, ""), TITLE_SIMILARITY_6):
            ca6[cc] = entries
            stats["Canadian 6-digit codes matched at 6 digits"] += 1
    stats["Canadian 5-digit codes not comparable (skipped)"] = len(rejected)

    ca: dict[str, list[str]] = {}
    for c in codes:
        n = level_of(c)
        if n == 6:
            sibs = children.get(parent_of(c), [])
            ca[c] = ca6.get(c) or (ca5.get(parent_of(c), []) if len(sibs) == 1 else [])
        elif n == 5:
            ca[c] = dedupe(ca5.get(c, []))
        else:
            fives = sorted(k for k in title if level_of(k) == 5 and k in lineage_desc(c, children))
            ca[c] = round_robin([ca[k] for k in fives], ROLLUP_CAP)
        have = {tokens(e) for e in us[c]}
        before = len(ca[c])
        ca[c] = [e for e in ca[c] if tokens(e) not in have]
        stats["Canadian entries dropped as duplicates of index"] += before - len(ca[c])
    return us, ca


_DESC_CACHE: dict[str, set[str]] = {}


def lineage_desc(code: str, children: dict[str, list[str]]) -> set[str]:
    """All descendants of a code."""
    if code not in _DESC_CACHE:
        out = set()
        for k in children.get(code, []):
            out.add(k)
            out |= lineage_desc(k, children)
        _DESC_CACHE[code] = out
    return _DESC_CACHE[code]


# ---------------------------------------------------------------- build
def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    desc = pd.read_excel(SOURCES["descriptions"][1], dtype=str)
    desc = desc.rename(columns=str.strip)[["Code", "Title", "Description"]]
    desc["Code"] = desc["Code"].str.strip()

    codes = pd.read_excel(SOURCES["codes"][1], dtype=str)
    codes = codes.rename(columns=lambda c: re.sub(r"\s+", " ", str(c)).strip())
    code_col = next(c for c in codes.columns if "Code" in c)
    title_col = next(c for c in codes.columns if "Title" in c)
    codes = codes[[code_col, title_col]].dropna()
    codes.columns = ["Code", "Title"]
    codes["Code"] = codes["Code"].str.strip()
    codes = codes[codes["Code"].str.fullmatch(r"\d{2,6}|\d{2}-\d{2}")]
    return desc, codes


def build() -> pd.DataFrame:
    desc, codes = load()
    stats: Counter = Counter()

    # 1. cross-check the two Census files
    dset, cset = set(desc["Code"]), set(codes["Code"])
    if dset != cset:
        sys.exit(f"code sets differ: only in descriptions {sorted(dset - cset)[:20]}, "
                 f"only in codes list {sorted(cset - dset)[:20]}")
    official = {c: clean_title(t) for c, t in zip(codes["Code"], codes["Title"])}
    title = {c: clean_title(t) for c, t in zip(desc["Code"], desc["Title"])}
    mismatched = {c for c in title if title[c] != official[c]}
    if mismatched:
        print(f"note: {len(mismatched)} titles differ between files; using the 2-6 digit list")
        for c in sorted(mismatched)[:10]:
            print(f"   {c}: {title[c]!r} vs {official[c]!r}")
    title = official

    raw = {c: (d if isinstance(d, str) else "") for c, d in zip(desc["Code"], desc["Description"])}
    children: dict[str, list[str]] = {}
    for c in raw:
        if level_of(c) > 2:
            children.setdefault(parent_of(c), []).append(c)

    # 2-4. clean own text; pointers resolved afterwards
    text: dict[str, str] = {}
    pointer: dict[str, str] = {}
    for c, r in raw.items():
        m = POINTER.match(r)
        if m:
            pointer[c] = m.group(1)
        else:
            text[c] = clean_text(c, r, stats)

    for c, target in pointer.items():
        if target not in text or not text[target]:
            sys.exit(f"{c}: pointer to {target} has no text")
        text[c] = text[target]
        stats["pointers resolved"] += 1

    # 3. fill empty rows (Census leaves 154 four-digit groups blank)
    for c in sorted(text, key=lambda k: (-level_of(k), k)):
        if text[c]:
            continue
        kids = children.get(c, [])
        same_kid = [k for k in kids if title[k] == title[c]]
        par = parent_of(c)
        if len(kids) == 1 and same_kid and text.get(kids[0]):
            text[c] = text[kids[0]]
            stats["empty filled from same-titled child"] += 1
        elif par and title.get(par) == title[c] and text.get(par):
            text[c] = text[par]
            stats["empty filled from same-titled parent"] += 1
        else:
            parts = []
            for k in sorted(kids):
                if text.get(k) and text[k] not in parts:
                    parts.append(text[k])
            text[c] = " ".join(parts)
            stats["empty filled by joining children"] += 1

    us, ca = keyword_columns(title, children, stats)

    df = pd.DataFrame({
        "naics_code": list(raw),
        "title": [title[c] for c in raw],
        "level": [LEVELS[level_of(c)] for c in raw],
        "parent_code": [parent_of(c) for c in raw],
        "description": [text[c] for c in raw],
        "index_entries": ["; ".join(us[c]) for c in raw],
        "canada_examples": ["; ".join(ca[c]) for c in raw],
    })
    df["_k"] = df["naics_code"].map(sort_key)
    df = df.sort_values("_k", kind="stable").drop(columns="_k").reset_index(drop=True)

    validate(df)
    report(df, stats)
    return df


def validate(df: pd.DataFrame) -> None:
    d = df["description"]
    problems = []
    if (d.str.len() == 0).any():
        problems.append(f"empty descriptions: {df.loc[d.str.len() == 0, 'naics_code'].tolist()}")
    for label, pat in [("pointer", r"See industry description"),
                       ("cross-references", r"Cross-References"),
                       ("sector header", r"The Sector as a Whole"),
                       ]:
        bad = df.loc[d.str.contains(pat, regex=True), "naics_code"].tolist()
        if bad:
            problems.append(f"{label} left in {bad[:10]}")
    for code, desc in zip(df["naics_code"], d):
        own = lineage(code)
        if any(points_elsewhere(s, own) for s in SENTENCE_SPLIT.split(desc) + re.split(r"(?<=\.) ", desc)):
            problems.append(f"cross-code sentence left in {code}")
    for col in ("description", "index_entries", "canada_examples"):
        if df[col].str.contains(r"[\r\n]").any():
            problems.append(f"newlines left in {col}")
    if (df["index_entries"].str.len() == 0).sum() > 5:
        problems.append("more than 5 codes have no index entries")
    if df["naics_code"].duplicated().any():
        problems.append("duplicate codes")
    orphans = set(df["parent_code"]) - set(df["naics_code"]) - {""}
    if orphans:
        problems.append(f"parents not in dataset: {sorted(orphans)}")
    if problems:
        sys.exit("validation failed:\n  " + "\n  ".join(problems))


def report(df: pd.DataFrame, stats: Counter) -> None:
    print(f"rows: {len(df)}")
    for lvl in LEVELS.values():
        print(f"  {lvl:<18}{(df['level'] == lvl).sum():>6}")
    n = df["description"].str.len()
    print(f"description chars: min {n.min()}, median {int(n.median())}, max {n.max()}")
    for col in ("index_entries", "canada_examples"):
        k = df[col].map(lambda s: len(s.split("; ")) if s else 0)
        print(f"{col}: {int((k > 0).sum())} rows filled, entries per row median {int(k.median())}, "
              f"max {k.max()}, total {k.sum()}")
    print("cleaning:")
    for k, v in stats.items():
        print(f"  {k:<50}{v:>6}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--refresh", action="store_true", help="re-download the source files")
    args = ap.parse_args()
    fetch(args.refresh)
    df = build()
    df.to_csv(OUT, index=False, encoding="utf-8", quoting=1)  # csv.QUOTE_ALL
    print(f"written: {OUT}")


if __name__ == "__main__":
    main()
