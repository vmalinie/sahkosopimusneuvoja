import datetime as dt

import pytest

from sahkosopimusneuvoja import consumption

HEADER = "Mittauspisteen tunnus;Tuotteen tyyppi;Resoluutio;Yksikkötyyppi;Lukeman tyyppi;Alkuaika;Määrä;Laatu"

# 2023-06-30T21:00Z = kesäkuuta 23:00 suomen aikaa (UTC+2)
ROWS = [
    "123;8716867000030;PT1H;kWh;BN01;2023-06-30T21:00:00Z;1,500000;OK",
    "123;8716867000030;PT1H;kWh;BN01;2023-06-30T22:00:00Z;2,000000;OK",
    "123;8716867000030;PT1H;kWh;BN01;2023-06-30T23:00:00Z;0,500000;EST",
    "123;8716867000030;PT1H;kWh;BN01;2023-07-01T00:00:00Z;9,000000;ERROR",
]

QUARTER_ROWS = [
    "123;8716867000030;PT15M;kWh;BN01;2023-07-01T21:00:00Z;1,000000;OK",
    "123;8716867000030;PT15M;kWh;BN01;2023-07-01T21:15:00Z;1,000000;OK",
    "123;8716867000030;PT15M;kWh;BN01;2023-07-01T21:30:00Z;1,000000;OK",
    "123;8716867000030;PT15M;kWh;BN01;2023-07-01T21:45:00Z;1,000000;OK",
]


def write_export(tmp_path, rows):
    path = tmp_path / "consumption.csv"
    path.write_text("\n".join([HEADER, *rows]) + "\n", encoding="utf-8-sig")
    return path


def test_parse_skips_error_and_reads_comma_decimals(tmp_path):
    readings = consumption.parse_export(write_export(tmp_path, ROWS))
    assert len(readings) == 3
    assert readings[0].resolution == "PT1H"
    assert [r.kwh for r in readings] == pytest.approx([1.5, 2.0, 0.5])
    # EST-rivi on arvioitu lukema ja kelpaa
    assert readings[2].start == dt.datetime(2023, 6, 30, 23, tzinfo=dt.timezone.utc)


def test_month_is_local_utc_plus_two(tmp_path):
    readings = consumption.parse_export(write_export(tmp_path, ROWS))
    # 21:00Z = 23:00 paikallista (kesäkuuta), 23:00Z = 1.7. klo 01:00 paikallista
    assert [r.month for r in readings] == [(2023, 6), (2023, 7), (2023, 7)]
    totals = consumption.monthly_totals(readings)
    assert totals[(2023, 6)] == pytest.approx(1.5)
    assert totals[(2023, 7)] == pytest.approx(2.5)


def test_filter_period_keeps_both_ends(tmp_path):
    rows = [
        "123;x;PT1H;kWh;BN01;2024-01-31T22:00:00Z;3,0;OK",   # 1.2.2024 00:00 paikallista
        "123;x;PT1H;kWh;BN01;2024-02-29T20:00:00Z;4,0;OK",   # 29.2.2024 22:00
        "123;x;PT1H;kWh;BN01;2024-02-29T21:00:00Z;5,0;OK",   # 29.2.2024 23:00
        "123;x;PT1H;kWh;BN01;2024-02-29T22:00:00Z;6,0;OK",   # 1.3.2024 00:00
    ]
    readings = consumption.parse_export(write_export(tmp_path, rows))
    february = consumption.filter_period(readings, (2024, 2), (2024, 2))
    assert [r.kwh for r in february] == [3.0, 4.0, 5.0]
    assert consumption.filter_period(readings, (2024, 2), None) == february + readings[-1:]


def test_empty_file_is_an_error(tmp_path):
    path = tmp_path / "tyhja.csv"
    path.write_text(HEADER + "\n", encoding="utf-8")
    with pytest.raises(consumption.ConsumptionError):
        consumption.parse_export(path)


def test_resolution_switch_points_to_first_quarter_reading(tmp_path):
    rows = [
        "123;x;PT1H;kWh;BN01;2023-07-01T19:00:00Z;1,0;OK",
        "123;x;PT1H;kWh;BN01;2023-07-01T20:00:00Z;1,0;OK",
        *QUARTER_ROWS,
    ]
    readings = consumption.parse_export(write_export(tmp_path, rows))
    switch = consumption.resolution_switch(readings)
    assert switch is not None
    start, before, after = switch
    assert start == dt.datetime(2023, 7, 1, 21, tzinfo=dt.timezone.utc)
    assert (before, after) == (3600, 900)


def test_single_resolution_has_no_switch(tmp_path):
    readings = consumption.parse_export(write_export(tmp_path, ROWS))
    assert consumption.resolution_switch(readings) is None
