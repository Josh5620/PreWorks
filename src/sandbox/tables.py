"""Read and write respondent tables under `survey/`.

Two tables can exist:
- `respondents.synthetic.csv`: made-up respondents, committed, used by tests and by default.
- `respondents.csv`: the real survey codes, built locally and never committed until the
  survey data is cleared for publication.
"""

import csv
from collections.abc import Sequence
from pathlib import Path

from sandbox.domain.survey import Respondent

SURVEY_DIR = Path(__file__).resolve().parents[2] / "survey"
REAL_PATH = SURVEY_DIR / "respondents.csv"
SYNTHETIC_PATH = SURVEY_DIR / "respondents.synthetic.csv"
FIELDS = ("respondent_id", "code", "zone")


def write_respondents(respondents: Sequence[Respondent], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FIELDS)
        for r in respondents:
            writer.writerow((r.respondent_id, r.code, r.zone))


def load_respondents(path: Path = SYNTHETIC_PATH) -> list[Respondent]:
    with path.open(newline="", encoding="utf-8") as f:
        return [
            Respondent(row["respondent_id"], row["code"], int(row["zone"]))
            for row in csv.DictReader(f)
        ]
