"""Write survey/respondents.synthetic.csv: made-up respondents with the real table's shape.

Usage:  python scripts/build_synthetic_respondents.py
"""

from sandbox.domain.synthetic import synthetic_respondents
from sandbox.tables import SYNTHETIC_PATH, write_respondents


def main() -> None:
    respondents = synthetic_respondents()
    write_respondents(respondents, SYNTHETIC_PATH)
    print(f"{len(respondents)} synthetic respondents -> {SYNTHETIC_PATH}")


if __name__ == "__main__":
    main()
