"""Burden: how bothered an agent is, from 0 (not at all) to 1 (as much as possible).

Burden rises at a disruption's onset (the distance rule) and with time lost in traffic, and
falls only by recovery. The index is 100 x mean burden. Sources: decisions D4 (revised),
D16 (reworded 2026-10-21: clamp, then scale by distance) and D17 in the vault.

Everything here is plain arithmetic on literal constants: no pow, exp or log, so results
are the same on every operating system. Numbers marked provisional are set in Stage 2.
"""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from sandbox.domain.persona import Persona

# --- Reactivity and bands (D16) ---------------------------------------------------------

CALM_MAX_R = 0.35
REACTIVE_MIN_R = 0.65


class Band(StrEnum):
    CALM = "calm"
    MIDDLE = "middle"
    REACTIVE = "reactive"


def reactivity(persona: Persona) -> float:
    """R = 1 - (OPT + 2*CHG + 2*PAT) / 20, from 0 (calm) to 1 (reactive).

    Computed as (20 - k) / 20 so that R is the float nearest the exact fraction, and the
    band edges 0.35 and 0.65 compare equal to their literals.
    """
    k = persona.opt + 2 * persona.chg + 2 * persona.pat
    return (20 - k) / 20


def band(r: float) -> Band:
    """Calm if R <= 0.35, reactive if R >= 0.65, middle otherwise (edges inclusive)."""
    if r <= CALM_MAX_R:
        return Band.CALM
    if r >= REACTIVE_MIN_R:
        return Band.REACTIVE
    return Band.MIDDLE


# --- Recovery (D16) ---------------------------------------------------------------------

# Half-life 12 - TRU ticks: 12 at TRU 0, 8 at TRU 4 (provisional). Each factor is
# 0.5 ** (1 / half-life), written as a literal so no pow runs in the simulation.
RECOVERY_FACTOR: dict[int, float] = {
    0: 0.9438743126816935,
    1: 0.9389309106617063,
    2: 0.9330329915368074,
    3: 0.9258747122872905,
    4: 0.9170040432046712,
}


def half_life(tru: int) -> int:
    return 12 - tru


def recover(burden: float, tru: int) -> float:
    """One tick of recovery: the only way burden falls."""
    return burden * RECOVERY_FACTOR[tru]


# --- Distance rule (Stage 2 decisions; provisional numbers) -----------------------------

# Survey decay: on the street, a few streets away, elsewhere in the area.
DECAY = (1.0, 0.83, 0.64)
STREET_MAX_DISTANCE = 4
NEARBY_MAX_DISTANCE = 10
RADIUS_BASE = 12
RADIUS_PER_SEVERITY = 8

ONSET_SCALE = 0.6
CALM_ONSET_MAX = 0.25
REACTIVE_ONSET_MIN = 0.65
REACTIVE_SEVERITY = 0.7  # the reactive floor applies above this severity
ONSET_CAP = 0.9


@dataclass(frozen=True)
class Reach:
    """How far a disruption's stimulus reaches: radius_base + round(radius_per_severity x
    severity) tiles; the street band up to street_max, nearby up to nearby_max, area beyond."""

    radius_base: int
    radius_per_severity: int
    street_max: int
    nearby_max: int


# Every run before 2026-11-20 (a configuration record with no "reach" key): 12 + 8 x sev.
WIDE_REACH = Reach(RADIUS_BASE, RADIUS_PER_SEVERITY, STREET_MAX_DISTANCE, NEARBY_MAX_DISTANCE)
# New runs from 2026-11-20 (owner's decision): only residents near a disruption at onset.
NEAR_REACH = Reach(4, 4, 2, 4)


@dataclass(frozen=True)
class Tuning:
    """How upset builds while a disruption reaches a resident (decided 2026-12-01).

    hold_while_reached: while a disruption reaches the agent, burden does not recover below
    what that disruption charged; upset on top of it still fades.
    delay_stack: while a disruption reaches the agent, a hold-up reply adds this share of its
    level times the room left below 1, so repeated hold-ups build up without reaching 1; 0,
    or no disruption reaching the agent, raises burden to the level as before.
    reply_on_top: a reply about a disruption adds its level on top of the upset the agent
    already had, instead of only raising burden to that level.
    everyday_stack: the same as delay_stack for a hold-up with no disruption reaching the
    agent (everyday traffic); 0 raises burden to the reply's level as before.
    traffic_scale: the traffic cost of steps lost in a jam is multiplied by this.
    """

    hold_while_reached: bool
    delay_stack: float
    reply_on_top: bool = False
    everyday_stack: float = 0.0
    traffic_scale: float = 1.0


# Every run before 2026-12-01 (a configuration record with no "tuning" key).
LEGACY_TUNING = Tuning(False, 0.0, False)
# New runs from 2026-12-01 (docs/research/index-retune.md).
TUNED = Tuning(True, 1.5, True, everyday_stack=1.0, traffic_scale=1.5)


def stimulus_radius(severity: float, reach: Reach = WIDE_REACH) -> int:
    """Manhattan radius a disruption's stimulus reaches: 12 + round(8 x severity) on the
    wide reach, 4 + round(4 x severity) on the near one."""
    return reach.radius_base + round(reach.radius_per_severity * severity)


def distance_band(distance: int, severity: float, reach: Reach = WIDE_REACH) -> int | None:
    """Index into DECAY for a Manhattan distance, or None beyond the stimulus radius.

    Wide reach: band 0 up to 4 tiles, band 1 from 5 to 10, band 2 from 11 to the radius.
    Near reach: band 0 up to 2, band 1 from 3 to 4, band 2 from 5 to the radius.
    """
    if distance < 0:
        raise ValueError(f"distance cannot be negative, got {distance}")
    if distance > stimulus_radius(severity, reach):
        return None
    if distance <= reach.street_max:
        return 0
    if distance <= reach.nearby_max:
        return 1
    return 2


def _raw_onset(persona: Persona, severity: float, r: float) -> float:
    """0.6 x sev x (1.2 - 0.1 x TRU) x (0.5 + R), before any clamp or decay."""
    trust_factor = (12 - persona.tru) / 10  # 1.2 - 0.1 x TRU, exact to the float
    return ONSET_SCALE * severity * trust_factor * (0.5 + r)


def raw_increase(
    persona: Persona, severity: float, distance: int, reach: Reach = WIDE_REACH
) -> float:
    """The distance rule without the band clamp and the cap: the raw onset increase
    multiplied by DECAY for the distance band; 0 beyond the stimulus radius."""
    dband = distance_band(distance, severity, reach)
    if dband is None:
        return 0.0
    return _raw_onset(persona, severity, reactivity(persona)) * DECAY[dband]


def onset_increase(
    persona: Persona, severity: float, distance: int, reach: Reach = WIDE_REACH
) -> float:
    """Burden added when a disruption reaches an agent (D16 reworded: clamp, then decay).

    raw = 0.6 x sev x (1.2 - 0.1 x TRU) x (0.5 + R); calm agents get at most 0.25;
    reactive agents on a severity above 0.7 get at least 0.65; the result is capped at
    0.9 and only then multiplied by DECAY for the distance band. 0 beyond the radius.
    """
    dband = distance_band(distance, severity, reach)
    if dband is None:
        return 0.0
    r = reactivity(persona)
    value = _raw_onset(persona, severity, r)
    b = band(r)
    if b == Band.CALM:
        value = min(value, CALM_ONSET_MAX)
    elif b == Band.REACTIVE and severity > REACTIVE_SEVERITY:
        value = max(value, REACTIVE_ONSET_MIN)
    return min(value, ONSET_CAP) * DECAY[dband]


def clamp_level(persona: Persona, level: float, severity: float, dband: int) -> float:
    """A decision's level for a disruption, held to D16's bounds scaled by distance.

    Stage 3 (council verdict 2026-10-28): the model's `upset` replaces the distance rule's
    number, under the same bounds the rule meets after its own clamp and decay: calm agents
    at most 0.25 x DECAY, reactive agents on a severity above 0.7 at least 0.65 x DECAY,
    everyone at most 0.9 x DECAY, and never outside [0, 1]. The rule caps before DECAY
    (onset_increase), so the cap here is scaled too; a flat 0.9 would not reproduce it.
    Clamping onset_increase's own result changes nothing, bit for bit, which makes the
    rule-based provider through the decision pipeline identical to the Stage 2 rule.
    """
    decay = DECAY[dband]
    value = max(0.0, min(1.0, level))
    b = band(reactivity(persona))
    if b == Band.CALM:
        value = min(value, CALM_ONSET_MAX * decay)
    elif b == Band.REACTIVE and severity > REACTIVE_SEVERITY:
        value = max(value, REACTIVE_ONSET_MIN * decay)
    return min(value, ONSET_CAP * decay)


def cap_level(level: float, dband: int) -> float:
    """A model's level for a disruption with only the distance cap: within [0, 1] and at most
    0.9 x DECAY (the same cap the rule meets). U8 (2026-10-29): the D16 calm and reactive
    bounds are not applied to the model's number. The live gate showed them overriding the
    model on 93-97% of calm and 67-70% of reactive decisions, so the model's own judgement
    counts and the rule-based baseline keeps D16. Capping onset_increase's own result
    changes nothing, so the rule through the pipeline still equals the Stage 2 rule.
    """
    return min(max(0.0, min(1.0, level)), ONSET_CAP * DECAY[dband])


def delay_level(upset: float) -> float:
    """A model's level for a hold-up the agent was caught in (2026-11-06): within [0, 1] and
    at most the street cap, 0.9, since the agent was in it itself."""
    return cap_level(upset, 0)


def delay_increase(upset: float, current: float) -> float:
    """Burden a reply about a hold-up adds: up to the reply's level, never down, so an
    agent already more bothered than that keeps its burden."""
    return max(0.0, delay_level(upset) - current)


# --- Charging with several disruptions --------------------------------------------------


@dataclass(frozen=True)
class Stimulus:
    """A disruption as one agent feels it: its severity and its distance from the agent."""

    disruption_id: int
    severity: float
    distance: int


def leader(stimuli: Iterable[Stimulus]) -> Stimulus | None:
    """The stimulus that leads: most severe, then nearer, then lower disruption id.

    Callers pass the active disruptions that reach the agent. None if there are none.
    """
    return min(stimuli, key=lambda s: (-s.severity, s.distance, s.disruption_id), default=None)


def charge(previous_charged: float, new_increase: float) -> tuple[float, float]:
    """Burden to add when the leading disruption changes, and the new charged record.

    `previous_charged` is the largest onset increase already charged while disruptions
    have been active; `new_increase` is the new leader's onset increase. The agent pays
    only the excess, max(0, new - previous), and the record keeps the larger of the two,
    so a weaker leader that follows a stronger one adds nothing. When nothing reaches the
    agent any more, the caller (core.effects.distance_charge) resets the record to 0.
    Returns (delta, new_charged).
    """
    delta = max(0.0, new_increase - previous_charged)
    return delta, max(previous_charged, new_increase)


# --- Traffic (D17) ----------------------------------------------------------------------

TRAFFIC_COST_PER_STEP = 0.005
# Raised from 0.03 on 2026-11-06 so a long hold-up costs more than a short one.
TRAFFIC_COST_CAP = 0.10


def traffic_cost(lost_steps: int, pat: int) -> float:
    """min(0.10, 0.005 x lost x (1.5 - 0.25 x PAT)): patience softens the cost."""
    if lost_steps < 0:
        raise ValueError(f"lost steps cannot be negative, got {lost_steps}")
    patience_factor = (6 - pat) / 4  # 1.5 - 0.25 x PAT, exact to the float
    return min(TRAFFIC_COST_CAP, TRAFFIC_COST_PER_STEP * lost_steps * patience_factor)


# --- Burden updates and the index (D4 revised) ------------------------------------------


def add(burden: float, delta: float) -> float:
    """Add a non-negative increase and clamp to [0, 1]; only recover() lowers burden."""
    if delta < 0:
        raise ValueError(f"burden only rises by add(), got delta {delta}")
    return max(0.0, min(1.0, burden + delta))


def burden_index(burdens: Sequence[float]) -> float:
    """100 x mean burden. Higher is worse.

    Callers pass burdens in agent-id order. The sum is math.fsum, which is exactly
    rounded, so the result does not depend on order or Python version.
    """
    if not burdens:
        raise ValueError("the index needs at least one agent")
    return 100.0 * math.fsum(burdens) / len(burdens)
