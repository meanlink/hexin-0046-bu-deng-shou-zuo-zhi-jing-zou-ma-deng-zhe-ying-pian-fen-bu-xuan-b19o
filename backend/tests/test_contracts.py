from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from domain.contracts import SegmentReading, Signoff
from domain.readback import _drift_correct

T0 = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)


def segment_payload(**overrides):
    payload = {
        "client_key": "seg-1",
        "monitor_window": 3,
        "cells": [0, 1],
        "observed": [95.0, 94.0],
        "measured_at": [T0 + timedelta(minutes=5), T0 + timedelta(minutes=6)],
        "window_start": 100.0,
        "window_start_at": T0,
        "window_end": 90.0,
        "window_end_at": T0 + timedelta(minutes=10),
    }
    payload.update(overrides)
    return payload


def test_valid_segment_is_accepted():
    segment = SegmentReading(**segment_payload())
    assert segment.supersedes is None


def test_lengths_must_match():
    with pytest.raises(ValidationError, match="one reading and one measurement time"):
        SegmentReading(**segment_payload(observed=[95.0]))


def test_cells_cannot_repeat_inside_a_segment():
    with pytest.raises(ValidationError, match="same cell twice"):
        SegmentReading(**segment_payload(cells=[1, 1], observed=[95.0, 94.0],
                                         measured_at=[T0 + timedelta(minutes=5)] * 2))


def test_monitor_window_needs_two_distinct_reads():
    with pytest.raises(ValidationError, match="after the segment starts"):
        SegmentReading(**segment_payload(window_end_at=T0))


def test_cells_are_measured_between_window_reads():
    with pytest.raises(ValidationError, match="between the two monitor window readings"):
        SegmentReading(**segment_payload(measured_at=[T0 - timedelta(minutes=1),
                                                      T0 + timedelta(minutes=5)]))


def test_measurement_times_must_be_timezone_aware():
    with pytest.raises(ValidationError):
        SegmentReading(**segment_payload(measured_at=[datetime(2026, 12, 2, 9, 5),
                                                      datetime(2026, 12, 2, 9, 6)]))


def test_segment_cannot_replace_itself():
    with pytest.raises(ValidationError, match="replace itself"):
        SegmentReading(**segment_payload(supersedes="seg-1"))


def test_signoff_lists_each_segment_once():
    with pytest.raises(ValidationError, match="once"):
        Signoff(segments=["seg-1", "seg-1"])


def test_drift_correction_interpolates_lamp_by_measurement_time():
    body = SimpleNamespace(
        window_start=100.0, window_start_at=T0,
        window_end=50.0, window_end_at=T0 + timedelta(minutes=10),
        measured_at=[T0 + timedelta(minutes=2), T0 + timedelta(minutes=8)],
        observed=[90.0, 60.0],
    )
    corrected = _drift_correct(100.0, body)
    # lamp falls 100 -> 50 over 10 min: 90 at minute 2, 60 at minute 8
    assert corrected == pytest.approx([100.0, 100.0])


def test_drift_correction_scales_to_paperless_baseline():
    body = SimpleNamespace(
        window_start=80.0, window_start_at=T0,
        window_end=80.0, window_end_at=T0 + timedelta(minutes=4),
        measured_at=[T0 + timedelta(minutes=2)],
        observed=[40.0],
    )
    assert _drift_correct(100.0, body) == pytest.approx([50.0])
