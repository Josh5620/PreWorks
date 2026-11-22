"""Calibrate the D13 garble checks on the v8 DeepSeek T9 logs (stage-3-plan, council fix:
garble false positives are the main gate risk, so calibrate to at least 7 of 9 caught with
about 0 false positives, or downgrade the check to a warning).

Reads test_09_seed_<n>.jsonl from a v8 run directory (read-only: this script writes
nothing), takes each decision's rationale and utterance, and counts the decisions each
check flags against the hand labels in scripts/garble_labels.json. The thresholds are the
ones in sandbox.domain.validation; this script never changes them. The "what if" lines
show what other checks would catch, and at what false-positive cost, for the lead to
decide.

Usage:
  python scripts/calibrate_garble.py [RUN_DIR] [--labels PATH]
"""

import argparse
import json
import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from sandbox.domain.validation import (
    FUNCTION_WORD_MIN_WORDS,
    RATIONALE_MAX_WORDS,
    UTTERANCE_MAX_WORDS,
    function_word_share,
    garble_issues,
    language_warnings,
    non_latin_share,
    word_count,
)

DEFAULT_RUN_DIR = Path(
    r"C:\Users\User\Desktop\My Repos\FYPTesting\runs\v8_deepseek-v4.1-flash_2026-10-07"
)
DEFAULT_LABELS = Path(__file__).resolve().with_name("garble_labels.json")
LOG_RE = re.compile(r"test_09_seed_([0-9]+)\.jsonl")


@dataclass(frozen=True)
class Texts:
    """One logged decision's free text."""

    rationale: str
    utterance: str | None

    @property
    def all(self) -> tuple[str, ...]:
        return tuple(t for t in (self.rationale, self.utterance) if t)


def load_decisions(run_dir: Path) -> dict[str, Texts]:
    """Every decision in the run's T9 logs, keyed "s<seed>:t<tick>:<agent_id>"."""
    logs = sorted(
        (int(m.group(1)), path)
        for path in run_dir.glob("test_09_seed_*.jsonl")
        if (m := LOG_RE.fullmatch(path.name))
    )
    if not logs:
        raise SystemExit(f"no test_09_seed_*.jsonl files in {run_dir}")
    decisions: dict[str, Texts] = {}
    for seed, path in logs:
        with path.open(encoding="utf-8") as lines:
            for line in lines:
                event = json.loads(line)
                if event.get("event") != "decision":
                    continue
                key = f"s{seed}:t{event['tick']}:{event['agent_id']}"
                if key in decisions:
                    raise SystemExit(f"decision {key} is logged twice")
                action = event["action"]
                decisions[key] = Texts(action.get("rationale") or "", action.get("utterance"))
    return decisions


def load_labels(path: Path, decisions: dict[str, Texts]) -> frozenset[str]:
    """The ids labelled garbled; every one must name a logged decision."""
    garbled = frozenset(json.loads(path.read_text(encoding="utf-8"))["garbled"])
    unknown = sorted(garbled - set(decisions))
    if unknown:
        raise SystemExit(f"labels name decisions not in the logs: {', '.join(unknown)}")
    return garbled


# --- The checks as built ----------------------------------------------------------------


def flags_garble(t: Texts) -> bool:
    return any(garble_issues(text) for text in t.all)


def flags_length(t: Texts) -> bool:
    long_utterance = t.utterance is not None and word_count(t.utterance) > UTTERANCE_MAX_WORDS
    return word_count(t.rationale) > RATIONALE_MAX_WORDS or long_utterance


def flags_language(t: Texts) -> bool:
    return any(language_warnings(text) for text in t.all)


CHECKS: dict[str, Callable[[Texts], bool]] = {
    "hard (as built): garble_issues (character set, repetition)": flags_garble,
    "warning (as built): length (rationale > 100 or utterance > 80 words)": flags_length,
    "both together": lambda t: flags_garble(t) or flags_length(t),
    "soft: language_warnings (function words < 10%)": flags_language,
}

# --- What else would catch them (not built; for the lead) -------------------------------


def min_function_share(t: Texts) -> float:
    """The lowest function-word share over the texts long enough to judge (1.0 if none)."""
    shares = [function_word_share(text) for text in t.all]
    return min((s for s, counted in shares if counted >= FUNCTION_WORD_MIN_WORDS), default=1.0)


def has_non_latin_letter(t: Texts) -> bool:
    return any(
        ch.isalpha() and not unicodedata.name(ch, "").startswith("LATIN ")
        for text in t.all
        for ch in text
    )


def _share_below(limit: float) -> Callable[[Texts], bool]:
    return lambda t: min_function_share(t) < limit


def _built_plus(limit: float) -> Callable[[Texts], bool]:
    """The built hard checks, plus function-word share < limit and any non-Latin letter."""
    return lambda t: (
        flags_garble(t) or flags_length(t) or has_non_latin_letter(t) or _share_below(limit)(t)
    )


WHAT_IF: dict[str, Callable[[Texts], bool]] = {
    **{
        f"function-word share < {x:.2f} as a hard check": _share_below(x)
        for x in (0.15, 0.2, 0.25, 0.3)
    },
    "any letter outside the Latin script": has_non_latin_letter,
    "rationale > 60 words": lambda t: word_count(t.rationale) > 60,
    "utterance > 60 words (the prompt's own cap)": lambda t: (
        t.utterance is not None and word_count(t.utterance) > 60
    ),
    **{
        f"built hard checks + non-Latin letter + function-word share < {x:.2f}": _built_plus(x)
        for x in (0.2, 0.25)
    },
}


def score(
    checks: dict[str, Callable[[Texts], bool]],
    decisions: dict[str, Texts],
    garbled: frozenset[str],
) -> dict[str, dict[str, list[str]]]:
    out = {}
    for name, check in checks.items():
        flagged = {key for key, texts in decisions.items() if check(texts)}
        out[name] = {
            "caught": sorted(flagged & garbled),
            "false_positives": sorted(flagged - garbled),
        }
    return out


def main(argv: Sequence[str] | None = None) -> dict:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", nargs="?", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS)
    args = parser.parse_args(argv)

    decisions = load_decisions(args.run_dir)
    garbled = load_labels(args.labels, decisions)
    clean = len(decisions) - len(garbled)
    summary = {
        "decisions": len(decisions),
        "garbled": sorted(garbled),
        "checks": score(CHECKS, decisions, garbled),
        "what_if": score(WHAT_IF, decisions, garbled),
    }

    print(f"{len(decisions)} decisions, {len(garbled)} labelled garbled, {clean} clean")
    print("\nlabelled decision      rat.words utt.words min.fw.share non-latin issues")
    for key in sorted(garbled):
        t = decisions[key]
        issues = sorted({issue for text in t.all for issue in garble_issues(text)})
        utterance_words = word_count(t.utterance) if t.utterance else 0
        non_latin = max(non_latin_share(text) for text in t.all)
        print(
            f"  {key:<20} {word_count(t.rationale):>9} {utterance_words:>9} "
            f"{min_function_share(t):>12.3f} {non_latin:>9.4f} {','.join(issues) or '-'}"
        )
    for title, block in (("Checks as built", "checks"), ("What if (not built)", "what_if")):
        print(f"\n{title}:")
        for name, result in summary[block].items():
            caught, fps = result["caught"], result["false_positives"]
            print(f"  {name}")
            print(f"    caught {len(caught)}/{len(garbled)}, false positives {len(fps)}/{clean}")
            missed = sorted(garbled - set(caught))
            if missed:
                print(f"    missed: {', '.join(missed)}")
            if fps:
                print(f"    false positives: {', '.join(fps)}")
    return summary


if __name__ == "__main__":
    main()
