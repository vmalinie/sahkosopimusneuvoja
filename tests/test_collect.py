from sahkosopimusneuvoja import collect


def test_fixed_command_reads_the_shipped_history(capsys):
    assert collect.main(["kiinteat"]) == 0
    output = capsys.readouterr().out
    assert "kiinteät:" in output and "c/kWh" in output


def test_spot_command_requires_start_month(capsys):
    try:
        collect.main(["spot"])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("--alku pitäisi olla pakollinen")
