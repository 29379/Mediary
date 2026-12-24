# Generic CSV import

One CSV template brings any medium (games, books, films, TV, albums) into Mediary from a site
or list that has no importer of its own. An example is next to this file:
[`generic_csv_example.csv`](generic_csv_example.csv).

```bash
cd backend
uv run mediary import csv ../docs/generic_csv_example.csv --file-id example --dry-run
uv run mediary import csv "<your file>.csv" --file-id goodreads --scale 1-10 [--dry-run] [--verbose]
```

Or on the **Import** page (`/import`, "Generic CSV"): the file's path on the PC running
Mediary (it must sit under one of the import folders, `[imports] roots`), the file id and the
scale; run a dry run first and read the report, then import. Nothing is uploaded.

## The file

- UTF-8 (a BOM is fine), one header row, then one row per item. The delimiter is `,`, `;`
  or a tab (taken from the header row). Quote cells that contain the delimiter.
- Only `medium` and a title are required. Column order doesn't matter; headers ignore case,
  spaces, `_` and `-` (`Original Title` = `original_title`). Unknown columns are ignored and
  listed once in the report.
- A row that breaks any rule below is **skipped as a whole** and listed in the report with
  its row number (the header is row 1) and the reason. Nothing of it is imported.

## Columns

| Column | Also accepted | Meaning |
|---|---|---|
| `key` | `id`, `row key` | Your own key for the row (any text). Without it the key is medium + title + year, so changing a title makes a re-run see a new row. Keys must be unique in the file. |
| `medium` | `type` | `game`, `book`, `film`, `tv` or `album`. Required. |
| `title` | | The title as you have it (e.g. the English title). Required unless `original title` is given. |
| `original title` | | The original-language title. When given it becomes the entry's title, and `title` is used as another title to match on. |
| `polish title` | | The Polish title. |
| `year` | `release year` | Release year (`1999`). Strongly recommended: an exact title + year match is accepted automatically, anything vaguer goes to Import review. |
| `creator` | `author`, `artist`, `director`, `developer` | The maker as the site credits it. Books and albums are searched as "creator title", and a found work must share a maker with the row. |
| `length` | `pages`, `runtime` | LENGTH in the medium's unit: hours (games), pages (books), minutes (films, TV, albums). Fills an empty LENGTH only. |
| `ids` | `external ids` | External IDs as `source:id;source:id`. Each must be well formed, else the row is skipped. A row with IDs is not searched; its work gets those IDs. |
| `status` | | `backlog`, `in progress`, `paused`, `finished`, `dropped` (also `done`, `read`, `watched`, `on hold`, `abandoned`, …). Empty = `finished` when the row has a rating or a finish date, else `backlog`. A backlog row can't have dates or ratings. |
| `start`, `finish` | `start date`, `finish date` | `YYYY-MM-DD`, `YYYY-MM` or `YYYY`; the precision follows the form. The finish can't be before the start. |
| `start precision`, `finish precision` | | Optional: `day`, `month` or `year`. May be coarser than the date (`2023-05-14` + `year` = 2023); finer than the date, or any other word, skips the row. |
| `period` | | The PERIOD of an undated, played row (`Childhood`, `2016-2021`, `2023`, …). A dated row is placed by its dates instead. A year after the fixed buckets is created when missing; an unknown name leaves the row without one (a warning). |
| `quality`, `enjoyment` | `rating` (= quality) | Ratings on the file's scale (below). One value, or both equal, is one score: kept as an IMPORTED SCORE and copied into both ratings, marked unsplit. Two different values set the two ratings separately. Outside the scale skips the row. |
| `note` | `review`, `thoughts` | The THOUGHTS NOTE (private). Fills an empty note only. |
| `priority` | | 1–10, where 1 = most wanted. Fills an empty PRIORITY only. |

### External ID sources

| Source | Medium | Example | Where to find it |
|---|---|---|---|
| `steam` | game | `steam:753640` | `store.steampowered.com/app/753640/` |
| `rawg` | game | `rawg:<slug or number>` | `rawg.io/games/<slug>` |
| `hltb` | game | `hltb:<number>` | `howlongtobeat.com/game/<number>` |
| `igdb` | game | `igdb:<slug>` | `igdb.com/games/<slug>` |
| `tmdb_movie` | film | `tmdb_movie:603` | `themoviedb.org/movie/603` |
| `tmdb_tv` | tv | `tmdb_tv:<number>` | `themoviedb.org/tv/<number>` |
| `tvmaze` | tv | `tvmaze:<number>` | `tvmaze.com/shows/<number>/…` |
| `imdb` | film, tv | `imdb:tt0133093` | `imdb.com/title/tt0133093/` |
| `filmweb` | film, tv | `filmweb:film/<Title-Year-number>` | the path after `filmweb.pl/` |
| `openlibrary` | book | `openlibrary:OL27482W` | the **work** ID from `openlibrary.org/works/OL27482W` (an edition `OL…M` is refused) |
| `musicbrainz_release_group` | album | `musicbrainz_release_group:b1392450-…` | `musicbrainz.org/release-group/<id>` |
| `wikidata` | any | `wikidata:Q<number>` | the `Q…` number of the item on wikidata.org |

## Rating scale

Declared once per file: `--scale` on the command line, the scale picker on the Import page.

| Scale | 7 becomes | Notes |
|---|---|---|
| `0.5-5` (default) | off the scale | Stars, half steps. |
| `1-5` | off the scale | Whole stars. |
| `1-10` | 3.5 ★ | Half stars × 2 (Filmweb, RYM, IMDb). |
| `1-100` | 0.5 ★ (70 → 3.5 ★) | Percent-style scores. |

Every score is turned into half stars (0.5–5) and rounded half up.

## Re-runs and matching

- Rows are keyed on **(file id, row key)**. The file id is any stable name you choose
  (letters, digits, `_`, `.`, `-`; e.g. `goodreads`). Re-running the same file with the same
  file id updates the rows it imported before and adds nothing twice. A different file id is a
  different file.
- A row without a `key` is known by medium + title + year: if you later fix its title or year
  in the file, the next run sees a new row. The report counts such rows ("rows without a key");
  fill the `key` column for rows you expect to edit.
- A `backlog` row for something you have already played or watched queues a replay: a new
  Backlog session is added once (a re-run doesn't add another).
- A row is matched, in order: its earlier import; a library entry of that medium that has one
  of the row's IDs; your decision in Import review; an exact title (original, Polish or the
  other title) + year in the library; then the medium's metadata sources (exact title + year).
  New entries get their metadata and cover in the background, like a Quick-add.
- Several library entries with the same title, an unsure search result, and a score that
  differs from an unsplit rating already there go to **Import review**.
- Every medium has metadata sources (TV: TMDB, TVmaze, Wikidata). TV `length` is the show's
  total runtime in minutes; how many episodes you've watched is entered on the entry's Sessions
  tab, not in the CSV. A TV row with only an `imdb` ID is still found: TVmaze looks shows up by
  their IMDb ID.
- A medium that ever has no metadata sources is imported **unmatched**: the entry keeps only the
  CSV's IDs, and the report lists it.
- What you changed in Mediary stays: imports never replace your split ratings, notes,
  PRIORITY, LENGTH, dates, a played status, or a field you edited on the Details tab.

## Limits

A file over 20 MB or 20,000 rows is refused. A text cell over 500 characters, a note over
50,000 characters, or more than 20 IDs in a row skips that row. (Settings in
`backend/src/mediary/imports/generic_csv/defaults/generic_csv.toml`.)

Like every text in Mediary, a note that starts with `=`, `+`, `-` or `@` is written with a
leading `'` in the FULL EXPORT's CSV files, so a spreadsheet never runs it as a formula.
