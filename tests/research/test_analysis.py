"""A research analysis edge case (moved from test_review_fixes)."""

from analysis import MIN_CELL, _summary


def test_a_thin_cell_is_untestable_not_a_crash():
    """Fewer than MIN_CELL matched decisions give "untestable" instead of a bootstrap;
    expected: outcome untestable with the count."""
    result = _summary({(1, 0): [0.1] * (MIN_CELL - 1)}, MIN_CELL - 1, 0.9)
    assert result == {"matched": MIN_CELL - 1, "level": 0.9, "outcome": "untestable"}
