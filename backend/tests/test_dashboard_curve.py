"""The smoothed Token chart retains every measured bucket and its range."""

import pytest

from gui.views.dashboard_interface import _smooth_curve_points


@pytest.mark.parametrize(
    "values",
    [[], [0.0], [0.0, 12.0], [0.0, 12.0, 0.0, 0.0, 5.0, 18.0, 1.0], [5.0, 5.0, 5.0]],
)
def test_smooth_curve_preserves_original_points_and_stays_in_range(values):
    points = _smooth_curve_points(values)
    assert [(point.x(), point.y()) for point in points if point.x().is_integer()] == list(enumerate(values))
    assert all(left.x() < right.x() for left, right in zip(points, points[1:]))
    for point in points:
        index = int(point.x())
        if index < len(values) - 1:
            assert min(values[index : index + 2]) <= point.y() <= max(values[index : index + 2])
    if len(values) > 2:
        assert len(points) > len(values)


def test_smooth_curve_has_curved_transitions_instead_of_linear_segments():
    points = {point.x(): point.y() for point in _smooth_curve_points([0.0, 12.0, 0.0])}
    assert points[0.75] > 9.0
    assert points[1.25] > 9.0
