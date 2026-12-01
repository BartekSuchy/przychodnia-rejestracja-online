"""Aktualny czas w strefie przychodni (Polska).

Serwer może działać w innej strefie (np. GitHub Codespaces i większość hostingów
używa UTC), dlatego cała aplikacja pyta o czas tylko przez te funkcje."""
from datetime import datetime
from zoneinfo import ZoneInfo

STREFA = ZoneInfo("Europe/Warsaw")


def teraz():
    """Bieżąca data i godzina w Polsce (bez informacji o strefie, jak w bazie)."""
    return datetime.now(STREFA).replace(tzinfo=None)


def dzis():
    """Dzisiejsza data w Polsce."""
    return teraz().date()
