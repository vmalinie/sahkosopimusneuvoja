import pytest

from sahkosopimusneuvoja.sources import fixed_offers


def test_history_has_the_energy_authority_classes():
    history = fixed_offers.load_history()
    assert set(fixed_offers.CLASS_CONSUMPTION_KWH) == {"K1", "K2", "L1", "L2", "M1", "M2"}
    assert fixed_offers.latest_month(history) == "2026-10"
    assert len(history) > 200


def test_one_row_can_be_looked_up():
    history = fixed_offers.load_history()
    value = fixed_offers.price(history, "2026-10", "2v määräaikainen", "L2")
    assert value is not None and 1.0 < value < 100.0
    # tuntematon luokka tai kuukausi -> None, ei poikkeusta
    assert fixed_offers.price(history, "2026-10", "2v määräaikainen", "Z9") is None
    assert fixed_offers.price(history, "1999-01", "2v määräaikainen", "L2") is None


def test_missing_file_raises(tmp_path):
    with pytest.raises(fixed_offers.HistoryError):
        fixed_offers.load_history(tmp_path / "olematon.csv")
