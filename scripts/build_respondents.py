"""Build survey/respondents.csv from the raw survey export.

Usage:  python scripts/build_respondents.py "<path to the survey .csv or .csv.zip>"

The raw export stays outside the repository; only the derived codes are written.
"""

import csv
import io
import sys
import zipfile
from pathlib import Path

from sandbox.domain.survey import build_respondents
from sandbox.tables import REAL_PATH, write_respondents


def read_rows(path: Path) -> list[dict[str, str]]:
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            raw = archive.read(archive.namelist()[0])
    else:
        raw = path.read_bytes()
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    rows = read_rows(Path(sys.argv[1]))
    respondents = build_respondents(rows)
    write_respondents(respondents, REAL_PATH)
    print(f"{len(rows)} responses, {len(respondents)} placed in a survey area -> {REAL_PATH}")


if __name__ == "__main__":
    main()
