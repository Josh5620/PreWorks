"""The run report: facts computed from a stored run, and the AI's short written analysis of
those facts.

Every number on the report is counted here from the run's own rows; nothing is estimated.
The written analysis is one model call that is given only these facts and a sample of the
most upset residents' own words, and must answer in a fixed JSON shape (`ANALYSIS_SCHEMA`),
checked by `parse_analysis` before it is kept.

Street and place names are display data that only the API reads (tests/test_api.py), so it
passes them in: a home belongs to the named street nearest its building. A run on the older
grid town has no streets.
"""

import json
import re
import sqlite3
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from sandbox.domain import burden
from sandbox.domain.routine import TICKS_PER_DAY, day_of
from sandbox.runner import readers

UPSET = 0.5  # a resident counts as upset at this burden, as the viewer counts them
QUOTE_SAMPLE = 8
# The headline counts a disruption in full once it reaches this share of the town (2026-12-01).
FULL_REACH_SHARE = 0.2
ANALYSIS_TEMPERATURE = 0.2
ANALYSIS_MAX_TOKENS = 900
AGENT_REF = re.compile(r"\bA(\d+)\b")
PLACE_REF = re.compile(r"\bP(\d+)\b")
PLACE_KINDS = {
    "home": "a home",
    "work": "a workplace",
    "shop": "a shop",
    "civic": "a public building",
    "park": "a park",
}


@dataclass(frozen=True)
class DisruptionFact:
    disruption_id: int
    kind: str
    severity: float
    where: str | None
    start_tick: int
    end_tick: int  # the last tick it is up
    reached: int
    upset_nearby: int


@dataclass(frozen=True)
class QuoteFact:
    agent_id: int
    street: str | None
    tick: int
    text: str
    peak: float


@dataclass(frozen=True)
class StreetFact:
    name: str
    residents: int
    upset: int
    mean_peak: float  # the residents' average highest upset over the run, 0-1
    quote: QuoteFact | None = None  # its most upset speaker's words; None if nobody spoke


@dataclass(frozen=True)
class RunFacts:
    residents: int
    mean_index: float
    peak_index: float
    peak_tick: int
    upset_at_peak: int
    lost_disrupted: float | None  # steps lost per resident per day
    lost_undisrupted: float | None
    disrupted_days: int
    undisrupted_days: int
    streets: list[StreetFact]
    upset_further: int  # upset residents living beyond every disruption's reach
    disruptions: list[DisruptionFact]
    quotes: list[QuoteFact]
    upset_ever: int = 0  # residents upset at some point in the run
    # The headline (decided 2026-12-01): 100 x the mean burden of the residents a disruption
    # reached, over the ticks it was up; below a fifth of the town reached, the rest of that
    # fifth counts at the everyday level, so a run that reached nobody reads that level.
    hit_index: float = 0.0
    hit_residents: int = 0
    everyday_index: float = 0.0  # 100 x the unreached residents' mean burden over the run


# --- Facts ------------------------------------------------------------------------------


def _manhattan(a: int, b: int, width: int) -> int:
    return abs(a % width - b % width) + abs(a // width - b // width)


def _nearest_street(tile: int, width: int, streets: Mapping[int, str]) -> str | None:
    if not streets:
        return None
    x, y = tile % width, tile // width
    return min((((t % width) - x) ** 2 + (t // width - y) ** 2, n) for t, n in streets.items())[1]


def hit_index(
    rows: Iterable[tuple[int, int, float]], windows: Mapping[int, Sequence[tuple[int, int]]]
) -> float:
    """100 x the mean burden over every (resident, tick) a disruption reaching that resident
    was up, each pair once. `rows` are (tick, agent, burden); `windows` maps a resident to
    the (first, last) ticks of each disruption that reached them. 0 if none did."""
    values = [
        b for t, a, b in rows if any(first <= t <= last for first, last in windows.get(a, ()))
    ]
    return 100.0 * sum(values) / len(values) if values else 0.0


def reached_residents(conn: sqlite3.Connection, summary: readers.RunSummary) -> dict[int, set[int]]:
    """The residents each disruption reached, by disruption id: by distance from home or work
    within the run's reach, as the engine measures it (the stimuli table keeps only each
    resident's strongest disruption, which hides overlapping ones)."""
    run_id = summary.run_id
    width = int((summary.config.get("map") or {}).get("width") or 1)
    buildings: dict[int, int] = dict(
        conn.execute("SELECT place_id, building FROM places WHERE run_id = ?", (run_id,))
    )
    reach_record = summary.config.get("reach")
    run_reach = burden.Reach(**reach_record) if reach_record else burden.WIDE_REACH
    anchors_of = {
        a: (buildings[h], buildings[w])
        for a, h, w in conn.execute(
            "SELECT agent_id, home_place, work_place FROM agents WHERE run_id = ?", (run_id,)
        )
    }
    out = {}
    for d_id, severity, tiles_json, place_id in conn.execute(
        "SELECT disruption_id, severity, tiles_json, place_id FROM disruptions WHERE run_id = ?",
        (run_id,),
    ):
        site = json.loads(tiles_json) or ([buildings[place_id]] if place_id in buildings else [])
        radius = burden.stimulus_radius(severity, run_reach)
        out[d_id] = {
            a
            for a, anchors in anchors_of.items()
            if any(_manhattan(x, t, width) <= radius for x in anchors for t in site)
        }
    return out


def everyday_level(
    rows: Sequence[tuple[int, int, float]], windows: Mapping[int, Sequence[tuple[int, int]]]
) -> float:
    """100 x the mean burden over the run of the residents no disruption reached (everyday
    traffic); with everyone reached, the whole town's. 0 for no rows."""
    calm = [b for _, a, b in rows if a not in windows] or [b for _, _, b in rows]
    return 100.0 * sum(calm) / len(calm) if calm else 0.0


def reach_weighted(index: float, reached: int, residents: int, everyday: float) -> float:
    """`index` in full once `reached` is a fifth of the `residents`; below that, in
    proportion, with the rest of that fifth at the `everyday` level, so a run that reached
    nobody reads the everyday level."""
    weight = min(1.0, reached / (FULL_REACH_SHARE * residents)) if residents else 0.0
    return weight * index + (1.0 - weight) * everyday


def hit_facts(conn: sqlite3.Connection, summary: readers.RunSummary) -> tuple[float, int, float]:
    """The headline index, how many residents a disruption reached, and the everyday level:
    how upset those residents were while a disruption reaching them was up (`hit_index`),
    weighted by how many they reached against the everyday level (`reach_weighted`). A
    disruption the run never got to counts for nothing."""
    run_id = summary.run_id
    rows = conn.execute(
        "SELECT tick, agent_id, burden FROM agent_ticks WHERE run_id = ?", (run_id,)
    ).fetchall()
    last = max((t for t, _, _ in rows), default=-1)
    reached_by = reached_residents(conn, summary)
    windows: dict[int, list[tuple[int, int]]] = {}
    for d_id, start, duration in conn.execute(
        "SELECT disruption_id, start_tick, duration FROM disruptions WHERE run_id = ?", (run_id,)
    ):
        if start <= last:
            for a in reached_by[d_id]:
                windows.setdefault(a, []).append((start, start + duration - 1))
    everyday = everyday_level(rows, windows)
    headline = reach_weighted(hit_index(rows, windows), len(windows), summary.n_agents, everyday)
    return headline, len(windows), everyday


def run_facts(
    conn: sqlite3.Connection,
    summary: readers.RunSummary,
    streets: Mapping[int, str] | None = None,
    place_names: Mapping[int, str] | None = None,
) -> RunFacts:
    """The report's facts for a stored run. `streets` (road tile to street name) and
    `place_names` (building tile to name) are the map's display names, which only the API
    reads; without them, streets are not ranked and places go by their kind."""
    streets = streets or {}
    place_names = place_names or {}
    run_id = summary.run_id
    series = readers.index_series(conn, run_id)
    index = readers.summarise_index(series)
    at_peak = readers.agent_rows(conn, run_id, index.peak_tick) if series else []
    peaks: dict[int, float] = dict(
        conn.execute(
            "SELECT agent_id, MAX(burden) FROM agent_ticks WHERE run_id = ? GROUP BY agent_id",
            (run_id,),
        )
    )

    width = int((summary.config.get("map") or {}).get("width") or 1)
    place_rows = conn.execute(
        "SELECT place_id, building, kind FROM places WHERE run_id = ?", (run_id,)
    ).fetchall()
    buildings: dict[int, int] = {p: b for p, b, _ in place_rows}
    labels = {p: place_names.get(b) or PLACE_KINDS[k] for p, b, k in place_rows}
    homes: dict[int, int] = dict(
        conn.execute("SELECT agent_id, home_place FROM agents WHERE run_id = ?", (run_id,))
    )
    street_of: dict[int, str | None] = {
        a: _nearest_street(buildings[p], width, streets) if streets else None
        for a, p in homes.items()
    }

    said = _said(conn, run_id, labels)
    quote_of = {
        a: QuoteFact(a, street_of.get(a), tick, text, peaks.get(a, 0.0))
        for a, (tick, text) in said.items()
    }
    ranked = sorted(said, key=lambda a: (-peaks.get(a, 0.0), a))

    # Streets rank only the residents living near a disruption (the near reach, whatever reach
    # the run used); the rest were upset by their work or trips, which their home street would
    # wrongly carry.
    reach = burden.NEAR_REACH
    sites = [
        (sev, json.loads(tiles) or ([buildings[place]] if place in buildings else []))
        for sev, tiles, place in conn.execute(
            "SELECT severity, tiles_json, place_id FROM disruptions WHERE run_id = ?", (run_id,)
        )
    ]

    def lives_near(agent: int) -> bool:
        h = buildings[homes[agent]]
        return any(
            _manhattan(h, t, width) <= burden.stimulus_radius(sev, reach)
            for sev, tiles in sites
            for t in tiles
        )

    near = {a for a in homes if lives_near(a)}
    upset_further = sum(peaks.get(a, 0.0) >= UPSET for a in homes if a not in near)

    by_street: dict[str, list[float]] = {}
    for agent, name in street_of.items():
        if name is not None and agent in near:
            by_street.setdefault(name, []).append(peaks.get(agent, 0.0))
    loudest = {}
    for a in ranked:
        if street_of.get(a) is not None:
            loudest.setdefault(street_of[a], quote_of[a])
    street_facts = sorted(
        (
            StreetFact(name, len(v), sum(p >= UPSET for p in v), sum(v) / len(v), loudest.get(name))
            for name, v in by_street.items()
        ),
        key=lambda s: (-s.upset, -s.upset / s.residents, -s.mean_peak, s.name),
    )

    reached_by = reached_residents(conn, summary)
    disruptions = []
    rows = conn.execute(
        "SELECT disruption_id, kind, severity, start_tick, duration, tiles_json, place_id"
        " FROM disruptions WHERE run_id = ? ORDER BY disruption_id",
        (run_id,),
    ).fetchall()
    for d_id, kind, severity, start, duration, tiles_json, place_id in rows:
        end = start + duration - 1
        tiles = json.loads(tiles_json)
        where = None
        if kind == "construction" and place_id is not None and place_id in buildings:
            b = buildings[place_id]
            where = place_names.get(b) or _nearest_street(b, width, streets)
        elif tiles and streets:
            where = streets.get(tiles[len(tiles) // 2]) or _nearest_street(
                tiles[len(tiles) // 2], width, streets
            )
        reached = reached_by[d_id]
        window = dict(
            conn.execute(
                "SELECT agent_id, MAX(burden) FROM agent_ticks WHERE run_id = ?"
                " AND tick BETWEEN ? AND ? GROUP BY agent_id",
                (run_id, start, end),
            )
        )
        upset = sum(window.get(a, 0.0) >= UPSET for a in reached)
        disruptions.append(
            DisruptionFact(d_id, kind, severity, where, start, end, len(reached), upset)
        )

    # Time lost in traffic, per resident per day, on days with a disruption up and without.
    lost_by_day = dict(
        conn.execute(
            "SELECT tick / ?, SUM(lost) FROM agent_ticks WHERE run_id = ? GROUP BY tick / ?",
            (TICKS_PER_DAY, run_id, TICKS_PER_DAY),
        )
    )
    n = summary.n_agents or 1
    hit, calm = [], []
    for day, lost in lost_by_day.items():
        first, last = day * TICKS_PER_DAY, day * TICKS_PER_DAY + TICKS_PER_DAY - 1
        up = any(d.start_tick <= last and d.end_tick >= first for d in disruptions)
        (hit if up else calm).append(lost / n)

    headline, hit_residents, everyday = hit_facts(conn, summary)
    return RunFacts(
        residents=summary.n_agents,
        mean_index=index.mean,
        peak_index=index.peak,
        peak_tick=index.peak_tick,
        upset_at_peak=sum(r.burden >= UPSET for r in at_peak),
        lost_disrupted=sum(hit) / len(hit) if hit else None,
        lost_undisrupted=sum(calm) / len(calm) if calm else None,
        disrupted_days=len(hit),
        undisrupted_days=len(calm),
        streets=street_facts,
        upset_further=upset_further,
        disruptions=disruptions,
        quotes=[quote_of[a] for a in ranked[:QUOTE_SAMPLE]],
        upset_ever=sum(p >= UPSET for p in peaks.values()),
        hit_index=headline,
        hit_residents=hit_residents,
        everyday_index=everyday,
    )


def _said(
    conn: sqlite3.Connection, run_id: str, labels: Mapping[int, str]
) -> dict[int, tuple[int, str]]:
    """What each resident said aloud at their most upset reply, as (tick, text), with the
    model's ids written out as the viewer writes them ("A12" as "Resident 12", "P301" as
    the place). Empty for a run whose residents never spoke."""
    best: dict[int, tuple[int, str]] = {}
    for agent, tick, text in conn.execute(
        "SELECT agent_id, tick, utterance FROM decisions WHERE run_id = ?"
        " AND utterance IS NOT NULL AND trim(utterance) != ''"
        " AND (failure_reason IS NULL OR failure_reason = 'out_of_range')"
        " ORDER BY agent_id, COALESCE(delta_raw, 0) DESC, tick DESC",
        (run_id,),
    ):
        plain = AGENT_REF.sub(r"Resident \1", text.strip())
        plain = PLACE_REF.sub(lambda m: labels.get(int(m[1]), m[0]), plain)
        best.setdefault(agent, (tick, plain))
    return best


# --- The written analysis ---------------------------------------------------------------


class Rating(BaseModel):
    model_config = ConfigDict(extra="forbid")
    disruption_id: int
    rating: int = Field(ge=1, le=5)
    reason: str = Field(min_length=1, max_length=300)


class Analysis(BaseModel):
    model_config = ConfigDict(extra="forbid")
    headline: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=1200)
    suggestions: list[str] = Field(min_length=3)
    feasibility: list[Rating]


ANALYSIS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["headline", "summary", "suggestions", "feasibility"],
    "properties": {
        "headline": {"type": "string"},
        "summary": {"type": "string"},
        "suggestions": {"type": "array", "items": {"type": "string"}},
        "feasibility": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["disruption_id", "rating", "reason"],
                "properties": {
                    "disruption_id": {"type": "integer"},
                    "rating": {"type": "integer"},
                    "reason": {"type": "string"},
                },
            },
        },
    },
}

WRITING_RULES = (
    " Write short, plain sentences, each under 20 words, in everyday words, with no flourish."
    " Use only the facts and quotes you are given. If the facts do not show something, say"
    ' "the data does not show" it instead of guessing. Reply with JSON only.'
)

SYSTEM = (
    "You write the short written part of a planning report about road disruptions tried out"
    " on a simulated town of residents. You are given facts counted from the simulation and"
    " a few things residents actually said. Use only these facts and quotes: never invent a"
    " number, a street, a place or a person. Write for a town planner." + WRITING_RULES
)

TASK = (
    "Write:\n"
    "- headline: one line, under 15 words, the main finding.\n"
    "- summary: 2 or 3 sentences on what residents thought and why, from their words.\n"
    "- suggestions: exactly 3 concrete things the planner could do, one sentence each, each"
    " tied to a street or disruption in the facts.\n"
    "- feasibility: one entry per disruption_id in the facts: rating 1 to 5 for how workable"
    " it is to go ahead with that disruption as planned, given how residents reacted (5 = go"
    " ahead as planned, 1 = rethink it), and a reason under 20 words.\n"
    "Every sentence under 20 words. Every number and name must come from the facts."
)


def prompt_facts(facts: RunFacts) -> dict[str, Any]:
    """The facts as the model is shown them: days, not ticks; upset out of 10."""
    return {
        "residents": facts.residents,
        "disruption_index_0_to_100": {
            "headline_upset_of_residents_reached_while_it_was_up": round(facts.hit_index, 1),
            "everyday_traffic": round(facts.everyday_index, 1),
            "whole_town_peak": round(facts.peak_index, 1),
            "peak_day": day_of(facts.peak_tick),
        },
        "residents_reached": facts.hit_residents,
        "residents_upset_at_the_worst_moment": facts.upset_at_peak,
        "steps_lost_in_traffic_per_resident_per_day": {
            "days_with_a_disruption": _round(facts.lost_disrupted),
            "days_without": _round(facts.lost_undisrupted),
        },
        "streets_most_upset_first": [
            {"street": s.name, "residents": s.residents, "upset": s.upset}
            for s in facts.streets[:6]
        ],
        "disruptions": [
            {
                "disruption_id": d.disruption_id,
                "kind": d.kind.replace("_", " "),
                "where": d.where,
                "strength_0_to_1": d.severity,
                "days": [day_of(d.start_tick), day_of(d.end_tick)],
                "residents_reached": d.reached,
                "of_them_upset": d.upset_nearby,
            }
            for d in facts.disruptions
        ],
        "what_the_most_upset_residents_said": [
            {"street": q.street, "upset_out_of_10": round(q.peak * 10), "said": q.text}
            for q in facts.quotes
        ],
    }


def _round(v: float | None) -> float | None:
    return None if v is None else round(v, 1)


def messages_for(facts: RunFacts) -> list[dict[str, str]]:
    body = json.dumps(prompt_facts(facts), ensure_ascii=False, indent=1)
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Facts:\n{body}\n\n{TASK}"},
    ]


class AnalysisError(ValueError):
    """The model's reply was not a usable analysis."""


def parse_analysis(text: str, facts: RunFacts) -> Analysis:
    """The reply as an Analysis with 3 suggestions and one rating per disruption, in the
    disruptions' order; else AnalysisError."""
    try:
        analysis = Analysis.model_validate_json(text)
    except ValidationError as e:
        raise AnalysisError(f"the reply did not fit the report ({e.error_count()} problems)") from e
    want = [d.disruption_id for d in facts.disruptions]
    by_id = {r.disruption_id: r for r in analysis.feasibility}
    if sorted(by_id) != sorted(want) or len(analysis.feasibility) != len(want):
        raise AnalysisError("the reply did not rate each disruption once")
    return analysis.model_copy(
        update={
            "suggestions": [s.strip() for s in analysis.suggestions[:3]],
            "feasibility": [by_id[i] for i in want],
        }
    )


Ask = Callable[[Sequence[Mapping[str, str]], str, Mapping[str, Any]], tuple[str, float | None]]


BANNED = (
    "significant significantly notably underscores underscore highlights crucial robust"
    " landscape delve pivotal leverage seamless multifaceted holistic paramount nuanced"
    " tapestry intricate furthermore moreover"
).split()
BANNED_RE = re.compile(r"\b(" + "|".join(BANNED) + r")\b", re.IGNORECASE)
NUMBER_RE = re.compile(r"\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?")
PLACE_SUFFIXES = (
    "Road Street Lane Avenue Close Way Park Hall Works Bakery Green Court Row Square Mill"
    " Church School Library Market Station Gardens Terrace Drive Place Crescent Hill Walk"
    " Parade Centre Center Bridge Circle Wharf Yard Cottages Farm Pub Inn"
).split()
PLACE_RE = re.compile(r"\b((?:[A-Z][\w'\u2019-]*\s+)+(?:" + "|".join(PLACE_SUFFIXES) + r"))\b")
QUALIFIERS = set("Upper Lower Old New North South East West Great Little High Low Back Top".split())
APPROX_RE = re.compile(r"\b(?:about|around|roughly|nearly|almost|over|under)\s+$", re.IGNORECASE)
PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|per ?cent)")


def _name_key(name: str) -> str:
    return re.sub(r"^the\s+", "", name.replace("’", "'").strip(), flags=re.IGNORECASE).lower()


def _fact_strings(obj: Any) -> Iterator[str]:
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, Mapping):
        for k, v in obj.items():
            yield from _fact_strings(k)
            yield from _fact_strings(v)
    elif isinstance(obj, (list, tuple, set)):
        for v in obj:
            yield from _fact_strings(v)


def check_grounded(texts: Sequence[str], facts: Mapping[str, Any]) -> list[str]:
    """Problems with the written text against the facts it was given (empty = fine): a banned
    word, a number the facts do not hold (rounding, a sum, difference or ratio of two facts, a
    percentage of one fact in another, and “about”-style figures within 10% are
    allowed), or a street or place name that is not, as a whole, a name the facts hold."""
    body = json.dumps(facts, ensure_ascii=False)
    # shortcut: names are caught by their ending word only; a name without one is not checked.
    known = set()
    for fact in _fact_strings(facts):
        known.add(_name_key(fact))
        known.update(_name_key(m) for m in PLACE_RE.findall(fact))
    nums = {float(n) for n in NUMBER_RE.findall(body.replace(",", ""))}
    given = sorted(nums)
    nums |= {100.0 * n for n in nums if 0 < n <= 1} | {10.0, 100.0}
    for lo, hi in re.findall(r'"days": \[(\d+), (\d+)\]', body):
        nums |= {float(d) for d in range(int(lo), int(hi) + 1)}
    pool = sorted(nums)
    combos: set[float] = set()  # sums, differences and ratios of two facts, built on first use

    def combined() -> set[float]:
        if not combos:
            for a in given:
                for b in given:
                    combos.update((a + b, abs(a - b)))
                    if b:
                        combos.add(a / b)
        return combos

    def near(n: float, options: Any) -> bool:
        return any(abs(n - f) < 0.051 or (n == int(n) and abs(n - f) <= 0.5) for f in options)

    def percent_ok(n: float) -> bool:
        return any(b and abs(n - a / b * 100) <= 0.5 for a in pool for b in pool if a <= b)

    problems = []
    for text in texts:
        for w in sorted({m.lower() for m in BANNED_RE.findall(text)}):
            problems.append(f"the word \u201c{w}\u201d is not allowed")
        pcts = {float(m) for m in PERCENT_RE.findall(text)}
        seen: set[str] = set()
        for m in NUMBER_RE.finditer(text):
            raw = m.group()
            if raw in seen:
                continue
            seen.add(raw)
            n = float(raw.replace(",", ""))
            hedged = n >= 10 and APPROX_RE.search(text[: m.start()])
            if (
                near(n, pool)
                or (n in pcts and percent_ok(n))
                or (hedged and any(abs(n - f) <= 0.1 * f for f in given))
                or near(n, combined())
            ):
                continue
            problems.append(f"the number {raw} is not in the facts")
        for m in PLACE_RE.finditer(text):
            name = m.group(1)
            first_word = re.match(r"^\S+\s+", name)
            # a capital that only starts the sentence ("Open Mill Lane") is not part of the name
            at_start = not text[: m.start()].strip() or text[: m.start()].rstrip()[-1] in ".!?:"
            ok = _name_key(name) in known or (
                at_start
                and first_word
                and first_word.group().strip() not in QUALIFIERS
                and _name_key(name[first_word.end() :]) in known
            )
            if not ok:
                problems.append(f"the name “{name}” is not in the facts")
    return problems


def _checked(
    ask: Ask,
    messages: list[dict[str, str]],
    schema_name: str,
    schema: Mapping[str, Any],
    parse: Callable[[str], Any],
    texts: Callable[[Any], list[str]],
    facts: Mapping[str, Any],
) -> tuple[Any, float | None]:
    """Ask, parse, check; on problems ask once more with the problems listed; else raise."""
    text, cost = ask(messages, schema_name, schema)
    result = parse(text)
    problems = check_grounded(texts(result), facts)
    if problems:
        again = [
            *messages,
            {"role": "assistant", "content": text},
            {
                "role": "user",
                "content": "Fix these problems and reply with the corrected JSON only:\n- "
                + "\n- ".join(problems),
            },
        ]
        text, cost2 = ask(again, schema_name, schema)
        cost = None if cost is None and cost2 is None else (cost or 0) + (cost2 or 0)
        result = parse(text)
        problems = check_grounded(texts(result), facts)
        if problems:
            raise AnalysisError(f"the text did not match the facts: {'; '.join(problems[:3])}")
    return result, cost


def write_analysis(facts: RunFacts, ask: Ask) -> tuple[Analysis, float | None]:
    """One call through `ask(messages, schema_name, schema)`, checked against the facts, with
    one retry if the text names a number or place the facts do not hold."""
    return _checked(
        ask,
        messages_for(facts),
        "run_report",
        ANALYSIS_SCHEMA,
        lambda t: parse_analysis(t, facts),
        lambda a: [a.headline, a.summary, *a.suggestions, *(r.reason for r in a.feasibility)],
        prompt_facts(facts),
    )


# --- Comparing runs ---------------------------------------------------------------------

COMPARE_MAX_TOKENS = 900


def overlap_ticks(disruptions: Sequence[DisruptionFact]) -> list[int]:
    """The ticks at which two or more of a run's disruptions were up at once."""
    if len(disruptions) < 2:
        return []
    ticks = range(min(d.start_tick for d in disruptions), max(d.end_tick for d in disruptions) + 1)
    return [t for t in ticks if sum(d.start_tick <= t <= d.end_tick for d in disruptions) >= 2]


def _days(ticks: Sequence[int]) -> str:
    a, b = day_of(ticks[0]), day_of(ticks[-1])
    return f"day {a}" if a == b else f"days {a} to {b}"


def compare_reasons(runs: Sequence[tuple[str, RunFacts]]) -> list[str]:
    """Plain sentences counted from the runs' facts, no AI: the highest run against the lowest
    on each measure, whether each run's disruptions overlapped, and whom they reached."""
    out = []

    def gap(what: str, value: Callable[[RunFacts], float | None], fmt: str) -> None:
        known = [(n, value(f)) for n, f in runs if value(f) is not None]
        if len(known) < 2:
            return
        (hi, a), (lo, b) = max(known, key=lambda x: x[1]), min(known, key=lambda x: x[1])
        if f"{a:{fmt}}" == f"{b:{fmt}}":
            out.append(f"{what}: {a:{fmt}} in every run.")
        else:
            out.append(
                f"{what}: {a:{fmt}} in “{hi}” against {b:{fmt}} in “{lo}”, {a - b:{fmt}} more."
            )

    # the app shows the index out of 10 (it is scored out of 100)
    gap("Disruption index (of 10)", lambda f: f.hit_index / 10, ".1f")
    gap("Whole-town peak index (of 10)", lambda f: f.peak_index / 10, ".1f")
    gap("Residents upset at the worst moment", lambda f: f.upset_at_peak, "d")
    gap("Residents upset at some point", lambda f: f.upset_ever, "d")
    gap("Time lost on disrupted days (steps per resident a day)", lambda f: f.lost_disrupted, ".1f")
    for name, f in runs:
        both = overlap_ticks(f.disruptions)
        if both:
            out.append(
                f"In “{name}”, disruptions were up at the same time for {len(both)}"
                f" quarter-days ({_days(both)})."
            )
        elif len(f.disruptions) > 1:
            out.append(f"In “{name}”, the disruptions never overlapped in time.")
    for name, f in runs:
        if f.disruptions:
            each = [str(d.reached) for d in f.disruptions]
            each_text = each[0] if len(each) == 1 else ", ".join(each[:-1]) + " and " + each[-1]
            s = "" if len(each) == 1 else "s"
            out.append(f"In “{name}”, {len(each)} disruption{s} reached {each_text} residents.")
    return out


class PlanRating(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str
    rating: int = Field(ge=1, le=5)
    reason: str = Field(min_length=1, max_length=300)


class CompareAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")
    headline: str = Field(min_length=1, max_length=250)
    what_differed: str = Field(min_length=1, max_length=1500)
    suggestions: list[str] = Field(min_length=3)
    ratings: list[PlanRating]


COMPARE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["headline", "what_differed", "suggestions", "ratings"],
    "properties": {
        "headline": {"type": "string"},
        "what_differed": {"type": "string"},
        "suggestions": {"type": "array", "items": {"type": "string"}},
        "ratings": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["run_id", "rating", "reason"],
                "properties": {
                    "run_id": {"type": "string"},
                    "rating": {"type": "integer"},
                    "reason": {"type": "string"},
                },
            },
        },
    },
}

COMPARE_SYSTEM = (
    "You write the short written part of a planning report that compares plans of road"
    " disruptions, each tried out on a simulated town of residents. You are given facts"
    " counted from each simulation and a few things residents actually said. Use only these"
    " facts and quotes: never invent a number, a street, a place or a person. Write for a"
    " town planner." + WRITING_RULES
)

COMPARE_TASK = (
    "Write:\n"
    "- headline: one sentence naming the plan that did better and by how much, from the"
    " numbers.\n"
    "- what_differed: 2 to 4 sentences on why the plans differed, from the facts: where the"
    " disruptions were and how many residents they reached, whether they overlapped in time,"
    " time lost in traffic, and what residents said.\n"
    "- suggestions: exactly 3 short, concrete things the planner could do, one sentence each.\n"
    "- ratings: one entry per plan's run_id: rating 1 to 5 for how acceptable the plan is to"
    " residents (5 = residents would accept it, 1 = residents would not), and a reason under"
    " 20 words.\n"
    "Call each plan by its name. Every sentence under 20 words. Every number and name must"
    " come from the facts."
)


def compare_prompt(runs: Sequence[tuple[str, str, RunFacts]], reasons: Sequence[str]) -> dict:
    """The runs' facts as the model is shown them: each plan's report facts, plus the
    counted differences."""
    return {
        "plans": [
            {
                "run_id": run_id,
                "name": name,
                **prompt_facts(f),
                "residents_upset_at_some_point": f.upset_ever,
                "what_the_most_upset_residents_said": [
                    {"street": q.street, "upset_out_of_10": round(q.peak * 10), "said": q.text}
                    for q in f.quotes[:4]
                ],
            }
            for run_id, name, f in runs
        ],
        "differences_counted": list(reasons),
    }


def write_comparison(
    runs: Sequence[tuple[str, str, RunFacts]], reasons: Sequence[str], ask: Ask
) -> tuple[CompareAnalysis, float | None]:
    """One call through `ask(messages, schema_name, schema)`, checked: 3 suggestions and one
    rating per run, in the runs' order; else AnalysisError."""
    body = json.dumps(compare_prompt(runs, reasons), ensure_ascii=False, separators=(",", ":"))
    messages = [
        {"role": "system", "content": COMPARE_SYSTEM},
        {"role": "user", "content": f"Facts:\n{body}\n\n{COMPARE_TASK}"},
    ]
    want = [run_id for run_id, _, _ in runs]

    def parse(text: str) -> CompareAnalysis:
        try:
            analysis = CompareAnalysis.model_validate_json(text)
        except ValidationError as e:
            raise AnalysisError(
                f"the reply did not fit the report ({e.error_count()} problems)"
            ) from e
        by_id = {r.run_id: r for r in analysis.ratings}
        if sorted(by_id) != sorted(want) or len(analysis.ratings) != len(want):
            raise AnalysisError("the reply did not rate each plan once")
        return analysis.model_copy(
            update={
                "suggestions": [s.strip() for s in analysis.suggestions[:3]],
                "ratings": [by_id[i] for i in want],
            }
        )

    return _checked(
        ask,
        messages,
        "compare_report",
        COMPARE_SCHEMA,
        parse,
        lambda a: [a.headline, a.what_differed, *a.suggestions, *(r.reason for r in a.ratings)],
        compare_prompt(runs, reasons),
    )
