from pathlib import Path

import pytest

from lab_orchestration.__main__ import main


def test_demo_prints_a_row_per_sample(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # main() writes to a relative path, so run it somewhere disposable.
    monkeypatch.chdir(tmp_path)
    main()
    out = capsys.readouterr().out
    # These lines are quoted in the README. Change one, change both.
    expected = [
        "Loading sheet produced at loading_sheet.csv",
        "Run completed, record produced at run.json",
        "Sample  Role      n    Cq     SD    Quantity",
        "S1      standard  3/3  12.26  0.11  10000.00",
        "S2      standard  3/3  15.68  0.29  1000.00",
        "S3      standard  3/3  18.79  0.08  100.00",
        "S4      standard  3/3  22.28  0.10  10.00",
        "S5      standard  3/3  25.54  0.11  1.00",
        "S6      standard  3/3  28.79  0.19  0.10",
        "S7      standard  3/3  32.27  0.05  0.01",
        "N1      NTC       0/3  —      —     —",
        "U1      unknown   4/4  14.21  0.21  2610.22",
        "U2      unknown   4/4  16.90  0.24  401.78",
        "U3      unknown   4/4  22.11  0.16  10.90",
        "U4      unknown   4/4  27.36  0.14  0.29",
    ]
    assert out.splitlines() == expected
