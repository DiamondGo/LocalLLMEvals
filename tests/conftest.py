import pytest


@pytest.fixture(autouse=True)
def isolated_data_dir(monkeypatch, tmp_path):
    """Tests never read or write the user's real results, sources or GPQA section."""
    monkeypatch.setenv("LOCALEVALS_DATA", str(tmp_path / "data"))
