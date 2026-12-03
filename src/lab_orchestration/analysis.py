"""Data-analysis tail: reads events, computes Cq, fits standard curve, quantifies the unknowns in a completed run and summarizes each sample over its replicates."""

import math
import statistics
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast

from lab_orchestration.engine import Event, Outcome

if TYPE_CHECKING:
    from lab_orchestration.run_config import WellInfo


@dataclass(frozen=True)
class StandardCurve:
    """Line of Cq against log10 quantity, fitted over the standard wells."""

    slope: float
    intercept: float
    r_squared: float


@dataclass(frozen=True)
class WellResult:
    """One well's result (cq and quantity) with its role, its sample name and an out of range flag."""

    role: Literal["standard", "NTC", "unknown"]
    sample: str
    cq: float | None
    quantity: float | None
    out_of_range: Literal["above", "below"] | None


@dataclass(frozen=True)
class SampleResult:
    """One sample's result over its replicate wells.

    n_crossed of n_total wells crossed the threshold. mean_cq and sd_cq are
    taken over the wells that crossed."""

    sample: str
    role: Literal["standard", "NTC", "unknown"]
    n_crossed: int
    n_total: int
    mean_cq: float | None
    sd_cq: float | None
    quantity: float | None
    out_of_range: Literal["above", "below"] | None


def readings(events: list[Event]) -> dict[str, list[float]]:
    """Return every well reading present in cycle order.

    Cycle number is the position in the well list (index 0 is cycle 1)
    because qPCR protocol only produces one reading per cycle per well.
    Protocol with multiple acquisitions per cycle would return wrong cycle
    numbers rather than error.

    The instrument knows the true cycle number but does not publish it
    through invoke. Carrying it would change the seam.
    """
    results: dict[str, list[float]] = {}
    for event in events:
        if event.reading is not None:
            for well, value in event.reading.items():
                results.setdefault(well, []).append(value)

    return results


def cq(fluorescence: list[float], threshold: float) -> float | None:
    """Return the fractional cycle number at fluorescence threshold.

    Linearly interpolated between the first reading at or above the threshold and
    the one before. Returns None when the curve never crosses. Not an error because
    it signifies no amplification.

    Cycles are 1 based, indices are 0-based. The returned value is i + fraction since
    the 0-based indexing and the previous index lookup offsets cancel themselves.
    """
    for i, reading in enumerate(fluorescence[1:], start=1):
        if reading >= threshold:
            fraction = (threshold - fluorescence[i - 1]) / (
                reading - fluorescence[i - 1]
            )
            return i + fraction
    return None


def subtract_baseline(fluorescence: list[float], baseline_cycles: int) -> list[float]:
    """Return the reading with the background baseline subtracted.

    The baseline is the mean of the first baseline_cycles readings taken at the flat
    beginning of the curve. It is then subtracted from the readings."""

    baseline = sum(fluorescence[:baseline_cycles]) / baseline_cycles
    return [reading - baseline for reading in fluorescence]


def fit_standard_curve(standards: list[tuple[float, float]]) -> StandardCurve:
    """Return a standard curve fitted to the standards' (quantity, Cq) pairs.

    Raises statistics.StatisticsError with fewer than two standards, or when all
    share one quantity, because no line fits either. Every quantity must be
    positive (log10 of zero raises ValueError)."""

    quantities = [math.log10(quantity) for quantity, _ in standards]
    cqs = [cq_value for _, cq_value in standards]
    slope, intercept = statistics.linear_regression(quantities, cqs)
    r_squared = (statistics.correlation(quantities, cqs)) ** 2
    return StandardCurve(slope, intercept, r_squared)


def quantify(cq_value: float, curve: StandardCurve) -> float:
    """Return the quantity the standard curve assigns to a Cq value.

    In the units the standards were declared in. A Cq outside the standards'
    range extrapolates the line rather than raising."""

    return 10 ** ((cq_value - curve.intercept) / curve.slope)


def analyze_run(
    outcome: Outcome, threshold: float, baseline_cycles: int
) -> dict[str, WellResult]:
    """Return every well's role, sample, Cq and quantity from a completed run's outcome.

    Fits a standard curve over the standard wells and uses it to quantify the
    unknown wells. Standard wells report the quantity declared in the run
    context, not one recovered from the curve. The dict is in the order
    readings() yields wells. Unknowns outside the standards' Cq range are
    quantified by extrapolation and flagged, not raised. NTC wells are never
    quantified or range-flagged. Their Cq is kept, so an NTC that amplified
    shows in the result rather than raising.

    Raises ValueError when a standard declares no quantity or never crosses the
    threshold, since no curve can be fit without it, or when the standards
    declare fewer than two distinct quantities, since no line fits a single point.
    """
    # pylint cannot see through cast() and reads the run context as object.
    # pylint: disable=no-member,unsubscriptable-object
    context = cast("dict[str, WellInfo]", outcome.run_context)

    cq_values: dict[str, float | None] = {}
    for well, curve in readings(outcome.events).items():
        cq_values[well] = cq(subtract_baseline(curve, baseline_cycles), threshold)

    standard_pairs: list[tuple[float, float]] = []
    for well, info in context.items():
        if info["role"] == "standard":
            quantity = info["quantity"]
            value = cq_values[well]
            if quantity is None:
                msg = f"Standard {well} declares no quantity"
                raise ValueError(msg)
            if value is None:
                msg = f"Standard {well} never crossed the threshold"
                raise ValueError(msg)
            standard_pairs.append((quantity, value))
    quantity_count = len({quantity for quantity, _ in standard_pairs})
    if quantity_count < 2:
        msg = (
            "Standard curve needs standards at two or more quantities; "
            f"plate has {quantity_count}"
        )
        raise ValueError(msg)
    standard_curve = fit_standard_curve(standard_pairs)
    standard_cqs = [cq_value for _, cq_value in standard_pairs]
    lowest_cq, highest_cq = min(standard_cqs), max(standard_cqs)

    results: dict[str, WellResult] = {}
    out_of_range: Literal["above", "below"] | None
    for well, value in cq_values.items():
        info = context[well]
        role = info["role"]
        if role == "standard":
            quantity = info["quantity"]
            out_of_range = None
        elif role == "NTC" or value is None:
            quantity = None
            out_of_range = None
        else:
            quantity = quantify(value, standard_curve)
            if value < lowest_cq:
                out_of_range = "above"
            elif value > highest_cq:
                out_of_range = "below"
            else:
                out_of_range = None
        results[well] = WellResult(role, info["sample"], value, quantity, out_of_range)

    return results


def summarize_samples(wells: dict[str, WellResult]) -> dict[str, SampleResult]:
    """Return one result per sample from its replicate wells, in first-seen order.

    A sample's role is its first well's. Refits the standard curve from the
    standard wells, the same fit analyze_run makes. Unknowns are quantified from
    their mean Cq, never by averaging well quantities, and flagged when it falls
    outside the standards' mean Cqs. Standards report their declared quantity.
    NTCs keep their mean Cq and are never quantified or flagged.

    Raises ValueError naming the sample when replicates of one standard declare
    different quantities.
    """

    groups: dict[str, list[WellResult]] = {}
    for result in wells.values():
        groups.setdefault(result.sample, []).append(result)

    for sample, group in groups.items():
        if group[0].role == "standard" and len({w.quantity for w in group}) > 1:
            msg = f"Standard {sample} declares conflicting quantities"
            raise ValueError(msg)

    standard_pairs = [
        (w.quantity, w.cq)
        for w in wells.values()
        if w.role == "standard" and w.quantity is not None and w.cq is not None
    ]
    standard_curve = fit_standard_curve(standard_pairs)

    mean_cqs: dict[str, float | None] = {}
    for sample, group in groups.items():
        crossed = [w.cq for w in group if w.cq is not None]
        mean_cqs[sample] = statistics.mean(crossed) if crossed else None
    standard_means = [
        value
        for sample, value in mean_cqs.items()
        if groups[sample][0].role == "standard" and value is not None
    ]
    lowest_cq, highest_cq = min(standard_means), max(standard_means)

    results: dict[str, SampleResult] = {}
    out_of_range: Literal["above", "below"] | None
    for sample, group in groups.items():
        role = group[0].role
        crossed = [w.cq for w in group if w.cq is not None]
        mean_cq = mean_cqs[sample]
        sd_cq = statistics.stdev(crossed) if len(crossed) >= 2 else None
        quantity: float | None
        if role == "standard":
            quantity = group[0].quantity
            out_of_range = None
        elif role == "NTC" or mean_cq is None:
            quantity = None
            out_of_range = None
        else:
            quantity = quantify(mean_cq, standard_curve)
            if mean_cq < lowest_cq:
                out_of_range = "above"
            elif mean_cq > highest_cq:
                out_of_range = "below"
            else:
                out_of_range = None
        results[sample] = SampleResult(
            sample,
            role,
            len(crossed),
            len(group),
            mean_cq,
            sd_cq,
            quantity,
            out_of_range,
        )

    return results
