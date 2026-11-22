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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from sandbox.domain import burden
from sandbox.domain.routine import TICKS_PER_DAY
from sandbox.runner import readers

UPSET = 0.5  # a resident counts as upset at this burden, as the viewer counts them
QUOTE_SAMPLE = 8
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


# --- Facts ------------------------------------------------------------------------------


def _nearest_street(tile: int, width: int, streets: Mapping[int, str]) -> str | None:
    if not streets:
        return None
    x, y = tile % width, tile // width
    return min((((t % width) - x) ** 2 + (t // width - y) ** 2, n) for t, n in streets.items())[1]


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
            abs(h % width - t % width) + abs(h // width - t // width)
            <= burden.stimulus_radius(sev, reach)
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
        reached, upset = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(m >= ?), 0) FROM (SELECT MAX(burden) AS m"
            " FROM agent_ticks WHERE run_id = ? AND tick BETWEEN ? AND ? AND agent_id IN"
            " (SELECT agent_id FROM stimuli WHERE run_id = ? AND disruption_id = ?)"
            " GROUP BY agent_id)",
            (UPSET, run_id, start, end, run_id, d_id),
        ).fetchone()
        disruptions.append(
            DisruptionFact(d_id, kind, severity, where, start, end, reached, int(upset))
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

SYSTEM = (
    "You write the short written part of a planning report about road disruptions tried out"
    " on a simulated town of residents. You are given facts counted from the simulation and"
    " a few things residents actually said. Use only these facts and quotes: never invent a"
    " number, a street, a place or a person. Write plain, everyday English for a town planner."
    " Reply with JSON only."
)

TASK = (
    "Write:\n"
    "- headline: one line, under 15 words, the main finding.\n"
    "- summary: 2 or 3 sentences on what residents thought and why, from their words.\n"
    "- suggestions: exactly 3 concrete things the planner could do, one sentence each, each"
    " tied to a street or disruption in the facts.\n"
    "- feasibility: one entry per disruption_id in the facts: rating 1 to 5 for how workable"
    " it is to go ahead with that disruption as planned, given how residents reacted (5 = go"
    " ahead as planned, 1 = rethink it), and a reason under 20 words."
)


def _day(tick: int) -> int:
    return tick // TICKS_PER_DAY + 1


def prompt_facts(facts: RunFacts) -> dict[str, Any]:
    """The facts as the model is shown them: days, not ticks; upset out of 10."""
    return {
        "residents": facts.residents,
        "disruption_index_0_to_100": {
            "average": round(facts.mean_index, 1),
            "peak": round(facts.peak_index, 1),
            "peak_day": _day(facts.peak_tick),
        },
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
                "days": [_day(d.start_tick), _day(d.end_tick)],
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


def write_analysis(facts: RunFacts, ask: Ask) -> tuple[Analysis, float | None]:
    """One call through `ask(messages, schema_name, schema)`, checked."""
    text, cost = ask(messages_for(facts), "run_report", ANALYSIS_SCHEMA)
    return parse_analysis(text, facts), cost


def facts_dict(facts: RunFacts) -> dict[str, Any]:
    return asdict(facts)
