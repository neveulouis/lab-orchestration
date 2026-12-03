# lab-orchestration

<!-- prettier-ignore-start -->
[![CI][ci-badge]][ci-link]
[![Coverage][coverage-badge]][coverage-link]
[![Python][python-badge]][python-link]
[![License: MIT][license-badge]][license-link]

[ci-badge]: https://github.com/neveulouis/lab-orchestration/actions/workflows/ci.yml/badge.svg
[ci-link]: https://github.com/neveulouis/lab-orchestration/actions/workflows/ci.yml
[coverage-badge]: https://codecov.io/gh/neveulouis/lab-orchestration/graph/badge.svg?token=RU3ETJKZ34
[coverage-link]: https://codecov.io/gh/neveulouis/lab-orchestration
[python-badge]: https://img.shields.io/badge/python-3.12-blue
[python-link]: https://www.python.org/downloads/
[license-badge]: https://img.shields.io/badge/license-MIT-green
[license-link]: LICENSE
<!-- prettier-ignore-end -->

Orchestration software that runs instrument workflows, keeps a record of what
took place and computes analyses, using qPCR as the reference workflow.

## Description

The engine runs a protocol by following steps and repeated sequences. It drives
the instruments through them and records one event for each completed step. The
run is then saved to a JSON file and a stand-alone analysis step reads it again
to produce a Cq value for each well, subtracting a baseline from the recorded
fluorescence first. It then fits a standard curve over the standards and uses it
to quantify each unknown sample from the mean Cq of its replicates, flagging any
that falls outside the standards' range. An NTC that crosses the threshold is
reported as failed.

Two instruments are built in: a thermocycler written from scratch, and a liquid
handler running through an Opentrons simulation. The liquid handler prepares the
master mix, dilutes the standard series and fills the plate, which the operator
then moves off the deck to the thermocycler. The engine dispatches to both by
name so it never imports the vendor library. There is no actual hardware and the
qPCR signal is a synthetic noisy curve so the process can take place on a
machine with nothing connected to it.

## Installation

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

## Usage

```bash
uv run -m lab_orchestration
```

Output:

```
Loading sheet produced at loading_sheet.csv
Run completed, record produced at run.json
Sample  Role      n    Cq     SD    Quantity
S1      standard  3/3  12.26  0.11  10000.00
S2      standard  3/3  15.68  0.29  1000.00
S3      standard  3/3  18.79  0.08  100.00
S4      standard  3/3  22.28  0.10  10.00
S5      standard  3/3  25.54  0.11  1.00
S6      standard  3/3  28.79  0.19  0.10
S7      standard  3/3  32.27  0.05  0.01
N1      NTC       0/3  —      —     —
U1      unknown   4/4  14.21  0.21  2610.22
U2      unknown   4/4  16.90  0.24  401.78
U3      unknown   4/4  22.11  0.16  10.90
U4      unknown   4/4  27.36  0.14  0.29
```

Before the run, a loading sheet is written to `loading_sheet.csv`: each tube’s
rack, position, content and volume to load, with robot-filled tubes left blank.
The record is written to `run.json`. Both go in the working directory.

## Documentation

- [`docs/design.md`](docs/design.md) contains the details of the architecture:
  the engine/workflow seam, the instrument interface, what the run record holds
  and why.
- `docs/decisions/` summarizes architecture decisions in records with one per
  major choice.
- [`CLAUDE.md`](CLAUDE.md) defines the contract this repository hands to the AI
  coding agent, and also describes how the project was built.

## Scope

Deferred decisions:

- **No automated plate handoff.** The liquid handler has the operator move the
  prepared plate off its deck to the thermocycler by hand, and nothing checks
  that the plate arrived.
- **No command line.** The demo accepts no arguments and writes to only one
  location.

## License

MIT.
