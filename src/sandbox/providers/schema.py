"""The reply check pipeline every provider's text goes through (decision D13).

`check_reply` turns a reply text into a Validation: parse, strip unknown fields, coerce
types with a logged warning, validate the types with Pydantic, then run the domain checks
in `sandbox.domain.validation`. The runner's D7 loop calls it on every attempt, for every
provider, so scripted, rule-based, live and replayed replies meet the same rules.

The steps, in order (the first failure wins):

1. No text, or only whitespace: parse_error.
2. A surrounding ```json ... ``` or ``` ... ``` fence is removed (warning `fenced`); the
   rest must be JSON (else parse_error) and a JSON object (else schema_violation).
3. Fields the schema does not name are dropped (warning `stripped:<name>`, D13 check 4).
4. A missing action, upset or rationale (or reflection) is a schema_violation; a missing
   target or utterance becomes null (warning `missing:<field>`).
5. Coercion (D13 check 3): upset given as a numeric string becomes a number (warning
   `coerced:upset`); a bare integer target becomes the A/P id of the kind the action needs
   (warning `coerced:target`). A boolean upset or a non-string action is a
   schema_violation.
6. Pydantic validates the types strictly: schema_violation on any mismatch.
7. The domain checks: `check_decision` or `check_reflection`.

`parsed_json` is the object after steps 3-5 as canonical JSON (sorted keys, no spaces),
or None when the text never parsed.
"""

import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from sandbox.domain.actions import ACTION_RULES, Action, TargetKind
from sandbox.domain.decision import (
    DECISION_SCHEMA,
    REFLECTION_SCHEMA,
    CallKind,
    CallRequest,
    FailureReason,
    Validation,
    agent_ref,
    place_ref,
)
from sandbox.domain.validation import check_decision, check_reflection


class DecisionReply(BaseModel):
    """The decision reply's types, in DECISION_SCHEMA order. The action enum, the target
    and the text rules are checked in the domain, not here."""

    model_config = ConfigDict(strict=True, extra="forbid")

    action: str
    target: str | None
    utterance: str | None
    upset: float
    rationale: str


class ReflectionReply(BaseModel):
    """The reflection reply's type (REFLECTION_SCHEMA)."""

    model_config = ConfigDict(strict=True, extra="forbid")

    reflection: str


# Per call kind: the Pydantic model, the fields that must be present, and the fields a
# reply may leave out (they become null with a warning).
_DECISION_FIELDS = tuple(DECISION_SCHEMA["properties"])
_REFLECTION_FIELDS = tuple(REFLECTION_SCHEMA["properties"])
_TOLERATED_MISSING = ("target", "utterance")
_ACTIONS = frozenset(action.value for action in Action)

_FENCE_RE = re.compile(r"\A\s*```[ \t]*(?:json)?[ \t]*\r?\n?(.*?)\s*```\s*\Z", re.S | re.I)
# A plain decimal number, as JSON or a person writes it: "0.4", "-1", ".5", "1e-3".
_NUMBER_RE = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def canonical_json(obj: Any) -> str:
    """The canonical text of a parsed object: sorted keys, no spaces."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def strip_fence(text: str) -> tuple[str, bool]:
    """The text inside a surrounding Markdown code fence, and whether there was one."""
    match = _FENCE_RE.match(text)
    if match is None:
        return text, False
    return match.group(1), True


def check_reply(request: CallRequest, text: str | None) -> Validation:
    """Check one reply text against the request it answers. See the module docstring."""
    if text is None or not text.strip():
        return Validation(None, FailureReason.PARSE_ERROR)
    warnings: list[str] = []
    body, fenced = strip_fence(text)
    if fenced:
        warnings.append("fenced")
    try:
        parsed = json.loads(body)
    except (ValueError, RecursionError):
        return Validation(None, FailureReason.PARSE_ERROR, warnings=tuple(warnings))
    if not isinstance(parsed, dict):
        return _failed(FailureReason.SCHEMA_VIOLATION, parsed, warnings, "not_object")

    deciding = request.call_kind == CallKind.DECIDE
    fields = _DECISION_FIELDS if deciding else _REFLECTION_FIELDS
    obj = {name: parsed[name] for name in fields if name in parsed}
    warnings += [f"stripped:{name}" for name in sorted(set(parsed) - set(fields))]

    for name in fields:
        if name in obj:
            continue
        if deciding and name in _TOLERATED_MISSING:
            obj[name] = None
            warnings.append(f"missing:{name}")
        else:
            return _failed(FailureReason.SCHEMA_VIOLATION, obj, warnings, f"absent:{name}")

    if deciding:
        problem = _coerce_decision(obj, warnings)
        if problem is not None:
            return _failed(FailureReason.SCHEMA_VIOLATION, obj, warnings, problem)

    model = DecisionReply if deciding else ReflectionReply
    try:
        typed = model.model_validate(obj).model_dump()
    except ValidationError as exc:
        names = sorted({str(error["loc"][0]) for error in exc.errors() if error["loc"]})
        details = [f"type:{name}" for name in names]
        return _failed(FailureReason.SCHEMA_VIOLATION, obj, warnings, *details)

    if deciding:
        trigger_kind = request.trigger.kind if request.trigger is not None else None
        result, failure, extra = check_decision(typed, request.targets, trigger_kind)
    else:
        result, failure, extra = check_reflection(typed)
    return Validation(result, failure, canonical_json(obj), (*warnings, *extra))


def _coerce_decision(obj: dict[str, Any], warnings: list[str]) -> str | None:
    """Coerce the decision's upset and target in place (D13 check 3), logging each
    coercion. Returns a problem code when the reply cannot be coerced."""
    action = obj["action"]
    if not isinstance(action, str):
        return "type:action"
    upset = obj["upset"]
    if isinstance(upset, bool):
        return "type:upset"
    if isinstance(upset, str):
        if _NUMBER_RE.fullmatch(upset.strip()) is None:
            return "type:upset"
        obj["upset"] = float(upset.strip())
        warnings.append("coerced:upset")
    elif isinstance(upset, int):
        try:
            obj["upset"] = float(upset)  # a JSON number either way; not a coercion
        except OverflowError:
            return "not_finite:upset"
    target = obj["target"]
    if isinstance(target, int) and not isinstance(target, bool):
        kind = ACTION_RULES[Action(action)].target if action in _ACTIONS else None
        if kind == TargetKind.AGENT:
            obj["target"] = agent_ref(target)
            warnings.append("coerced:target")
        elif kind == TargetKind.PLACE:
            obj["target"] = place_ref(target)
            warnings.append("coerced:target")
    return None


def _failed(reason: FailureReason, obj: Any, warnings: list[str], *details: str) -> Validation:
    return Validation(None, reason, canonical_json(obj), (*warnings, *details))
