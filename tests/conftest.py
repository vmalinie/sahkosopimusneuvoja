import pytest


@pytest.fixture(autouse=True)
def oma_valimuisti(tmp_path, monkeypatch):
    """Jokainen testi saa oman välimuistihakemiston."""
    monkeypatch.setenv("SAHKOSOPIMUSNEUVOJA_CACHE", str(tmp_path / "cache"))
