import pytest

from lab_orchestration.analysis import (
    StandardCurve,
    WellResult,
    analyze_run,
    cq,
    fit_standard_curve,
    quantify,
    readings,
    subtract_baseline,
    summarize_samples,
)
from lab_orchestration.engine import Event, Outcome

# A noiseless, offset-free logistic curve.
CURVE = [
    7.484622751061123e-05,
    0.00012339457598623172,
    0.00020342697805520653,
    0.0003353501304664781,
    0.0005527786369235996,
    0.0009110511944006454,
    0.0015011822567369917,
    0.0024726231566347743,
    0.004070137715896128,
    0.0066928509242848554,
    0.01098694263059318,
    0.01798620996209156,
    0.02931223075135632,
    0.04742587317756678,
    0.07585818002124355,
    0.11920292202211755,
    0.18242552380635635,
    0.2689414213699951,
    0.3775406687981454,
    0.5,
    0.6224593312018546,
    0.7310585786300049,
    0.8175744761936437,
    0.8807970779778823,
    0.9241418199787566,
    0.9525741268224334,
    0.9706877692486436,
    0.9820137900379085,
    0.9890130573694068,
    0.9933071490757153,
    0.995929862284104,
    0.9975273768433653,
    0.998498817743263,
    0.9990889488055994,
    0.9994472213630764,
    0.9996646498695336,
    0.9997965730219448,
    0.9998766054240137,
    0.9999251537724895,
    0.9999546021312976,
]


def test_readings_are_returned_filtered_and_in_order() -> None:
    events = [
        Event("toaster", "ramp", 10, {"X1": 1.5, "X2": 0.5}),
        Event("toaster", "heat", 40, {"X1": 2.8, "X2": 0.8}),
        Event("toaster", "hold", 55, None),
        Event("toaster", "stop", 65, {"X1": 3.1, "X2": 1.2}),
    ]
    assert readings(events) == {"X1": [1.5, 2.8, 3.1], "X2": [0.5, 0.8, 1.2]}


def test_crossing_returns_expected_cq_value() -> None:
    threshold = 0.1
    # True crossing is ~15.606. Linear interpolation underestimates.
    # ~15.557 is the correct interpolated answer, not a bug.
    assert cq(CURVE, threshold) == pytest.approx(15.55697)


def test_no_crossing_returns_none() -> None:
    threshold = 0.99999999
    assert cq(CURVE, threshold) is None


def test_baseline_gets_subtracted() -> None:
    values = [2.0, 4.0, 10.0, 20.0]
    baseline_cycles = 2
    assert subtract_baseline(values, baseline_cycles) == [-1.0, 1.0, 7.0, 17.0]


def test_fit_recovers_known_line() -> None:
    standards = [(1000.0, 20.04), (100.0, 23.36), (10.0, 26.68)]
    curve = fit_standard_curve(standards)
    assert curve.slope == pytest.approx(-3.32)
    assert curve.intercept == pytest.approx(30.0)
    assert curve.r_squared == pytest.approx(1.0)


def test_quantify_returns_correct_value() -> None:
    curve = StandardCurve(-3.32, 30.0, 1)
    assert quantify(23.36, curve) == pytest.approx(100)


@pytest.mark.parametrize(
    ("quantity", "message"),
    [
        (None, "X1 declares no quantity"),
        (1000.0, "X1 never crossed the threshold"),
    ],
)
def test_unusable_standard_raises_naming_the_well(
    quantity: float | None, message: str
) -> None:
    outcome = Outcome(
        events=[Event("toaster", "toast", 10, {"X1": 0.0})],
        terminal_state="completed",
        reason=None,
        seed=0,
        run_context={"X1": {"role": "standard", "quantity": quantity, "sample": "S1"}},
    )
    with pytest.raises(ValueError, match=message):
        analyze_run(outcome, threshold=0.1, baseline_cycles=1)


def test_standards_at_one_quantity_raise_naming_the_count() -> None:
    # Replicates of one standard: both cross, so the per-well checks pass.
    outcome = Outcome(
        events=[
            Event("toaster", "toast", 0, {"X1": 0.0, "X2": 0.0}),
            Event("toaster", "toast", 1, {"X1": 1, "X2": 1}),
        ],
        terminal_state="completed",
        reason=None,
        seed=0,
        run_context={
            "X1": {"role": "standard", "quantity": 1000.0, "sample": "S1"},
            "X2": {"role": "standard", "quantity": 1000.0, "sample": "S1"},
        },
    )
    with pytest.raises(
        ValueError,
        match="Standard curve needs standards at two or more quantities; plate has 1",
    ):
        analyze_run(outcome, threshold=0.1, baseline_cycles=1)


@pytest.mark.parametrize(
    ("unknown_reading", "flag"),
    [
        (20.0, "above"),
        (0.5, "below"),
        (0.05, None),
    ],
)
def test_unknown_outside_standards_is_flagged_with_direction(
    unknown_reading: float, flag: str | None
) -> None:
    # Cq = 1 + 0.1 / second reading
    outcome = Outcome(
        events=[
            Event("toaster", "toast", 0, {"X1": 0.0, "X2": 0.0, "X3": 0.0}),
            Event("toaster", "toast", 1, {"X1": 1, "X2": 10, "X3": unknown_reading}),
        ],
        terminal_state="completed",
        reason=None,
        seed=0,
        run_context={
            "X1": {"role": "standard", "quantity": 10.0, "sample": "S1"},
            "X2": {"role": "standard", "quantity": 1000.0, "sample": "S2"},
            "X3": {"role": "unknown", "quantity": None, "sample": "U1"},
        },
    )
    results = analyze_run(outcome, threshold=0.1, baseline_cycles=1)
    assert results["X3"].out_of_range == flag


def test_amplified_ntc_keeps_cq_and_is_never_quantified() -> None:
    # Cq = 1 + 0.1 / second reading. X3 crosses at 1.2, past the standards' range.
    outcome = Outcome(
        events=[
            Event("toaster", "toast", 0, {"X1": 0.0, "X2": 0.0, "X3": 0.0}),
            Event("toaster", "toast", 1, {"X1": 1, "X2": 10, "X3": 0.5}),
        ],
        terminal_state="completed",
        reason=None,
        seed=0,
        run_context={
            "X1": {"role": "standard", "quantity": 10.0, "sample": "S1"},
            "X2": {"role": "standard", "quantity": 1000.0, "sample": "S2"},
            "X3": {"role": "NTC", "quantity": None, "sample": "N1"},
        },
    )
    results = analyze_run(outcome, threshold=0.1, baseline_cycles=1)
    assert results["X3"].cq == pytest.approx(1.2)
    assert results["X3"].quantity is None
    assert results["X3"].out_of_range is None


def _standards() -> dict[str, WellResult]:
    # Two single-well standards on the line Cq = 30 - 3 * log10(quantity).
    return {
        "X1": WellResult("standard", "S1", cq=21.0, quantity=1000.0, out_of_range=None),
        "X2": WellResult("standard", "S2", cq=27.0, quantity=10.0, out_of_range=None),
    }


def _unknowns(*cqs: float | None) -> dict[str, WellResult]:
    return {
        f"Y{i}": WellResult("unknown", "U1", cq=value, quantity=None, out_of_range=None)
        for i, value in enumerate(cqs, start=1)
    }


def test_unknown_is_quantified_from_mean_cq() -> None:
    # Per-well quantities are 215.44 and 46.42: their mean is ~130.9.
    # The mean Cq of 24 sits on the curve at exactly 100.
    wells = _standards() | {
        "Y1": WellResult("unknown", "U1", cq=23.0, quantity=215.44, out_of_range=None),
        "Y2": WellResult("unknown", "U1", cq=25.0, quantity=46.42, out_of_range=None),
    }
    result = summarize_samples(wells)["U1"]
    assert result.quantity == pytest.approx(100.0)
    assert result.out_of_range is None


@pytest.mark.parametrize(
    ("cq_value", "flag"),
    [(20.0, "above"), (28.0, "below"), (24.0, None)],
)
def test_sample_outside_standards_is_flagged_with_direction(
    cq_value: float, flag: str | None
) -> None:
    result = summarize_samples(_standards() | _unknowns(cq_value))["U1"]
    assert result.out_of_range == flag


def test_dropout_counts_crossings_and_leaves_sd_none() -> None:
    result = summarize_samples(_standards() | _unknowns(23.0, None))["U1"]
    assert result.mean_cq == pytest.approx(23.0)
    assert result.n_crossed == 1
    assert result.n_total == 2
    assert result.sd_cq is None


def test_no_crossing_leaves_mean_sd_and_quantity_none() -> None:
    result = summarize_samples(_standards() | _unknowns(None, None))["U1"]
    assert result.mean_cq is None
    assert result.sd_cq is None
    assert result.quantity is None


def test_conflicting_standard_quantities_raise_naming_the_sample() -> None:
    wells = _standards() | {
        "X3": WellResult("standard", "S1", cq=24.0, quantity=100.0, out_of_range=None),
    }
    with pytest.raises(ValueError, match="S1"):
        summarize_samples(wells)
