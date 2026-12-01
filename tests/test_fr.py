"""Testy wymagań funkcjonalnych FR-01, FR-05 i FR-07 (zadanie: testowanie wybranych FR).

Dla każdego wymagania: przypadek pozytywny, negatywny i analiza wartości brzegowych (3-BVA).
Identyfikatory T1–T9 odpowiadają wierszom tabeli w dokumentacji testów.
Uruchomienie:  python -m pytest -v tests/test_fr.py
"""
from datetime import date, datetime, timedelta

import pytest

from logika import (BladOperacji, haslo_poprawne, mozna_odwolac, pesel_poprawny,
                    wolne_terminy, zarezerwuj_wizyte)
from models import (db, Lekarz, Pacjent, Rejestratorka, StatusWizyty, Termin,
                    Wizyta)


# =====================================================================
# FR-01: założenie konta (PESEL z poprawną sumą kontrolną, hasło >= 8 znaków)
# Poziom: jednostkowy – testujemy same funkcje z logika.py, bez bazy i bez Flaska.
# =====================================================================

def test_T1_fr01_poprawny_pesel():
    """T1 (pozytywny): poprawny PESEL jest akceptowany."""
    assert pesel_poprawny("90010112349") is True


def test_T2_fr01_pesel_z_bledna_cyfra_kontrolna():
    """T2 (negatywny): PESEL z błędną ostatnią cyfrą (kontrolną) jest odrzucany."""
    assert pesel_poprawny("90010112340") is False


@pytest.mark.parametrize("haslo, oczekiwane", [
    ("a" * 7, False),   # 7 znaków – tuż poniżej granicy -> odrzucenie
    ("a" * 8, True),    # 8 znaków – dokładnie na granicy -> akceptacja
    ("a" * 9, True),    # 9 znaków – tuż powyżej granicy -> akceptacja
], ids=["7_znakow", "8_znakow", "9_znakow"])
def test_T3_fr01_dlugosc_hasla_wartosci_brzegowe(haslo, oczekiwane):
    """T3 (brzegowy, 3-BVA): granica klas równoważności to 8 znaków."""
    assert haslo_poprawne(haslo) is oczekiwane


# =====================================================================
# FR-05: system nie dopuszcza do rezerwacji zajętego lub minionego terminu
# Poziom: integracyjny – logika (zarezerwuj_wizyte) + baza danych SQLite.
# =====================================================================

def _pierwszy_wolny_termin():
    lekarz = Lekarz.query.filter_by(email="lekarz@p.pl").one()
    od = date.today()
    return wolne_terminy(lekarz.id, od, od + timedelta(days=14))[0]


def _pacjent(email):
    return Pacjent.query.filter_by(email=email).one()


def test_T4_fr05_rezerwacja_wolnego_terminu(app):
    """T4 (pozytywny): wolny termin zostaje zarezerwowany i znika z listy wolnych."""
    termin = _pierwszy_wolny_termin()
    jan = _pacjent("jan@p.pl")

    wizyta = zarezerwuj_wizyte(jan.id, termin.id)

    zapisana = db.session.get(Wizyta, wizyta.id)                 # odczyt z bazy
    assert zapisana.status == StatusWizyty.ZAPLANOWANA
    assert zapisana.pacjent_id == jan.id and zapisana.termin_id == termin.id
    assert termin.id != _pierwszy_wolny_termin().id                # termin nie jest już wolny


def test_T5_fr05_zajety_termin_jest_odrzucany(app):
    """T5 (negatywny): drugi pacjent nie może zarezerwować zajętego terminu."""
    termin = _pierwszy_wolny_termin()
    zarezerwuj_wizyte(_pacjent("jan@p.pl").id, termin.id)

    with pytest.raises(BladOperacji) as blad:
        zarezerwuj_wizyte(_pacjent("ewa@p.pl").id, termin.id)

    assert blad.value.kod == "TERMIN_ZAJETY"
    assert Wizyta.query.filter_by(termin_id=termin.id).count() == 1   # w bazie nadal 1 wizyta


@pytest.mark.parametrize("przesuniecie, mozna", [
    (timedelta(minutes=-1), True),    # minutę przed początkiem terminu -> można
    (timedelta(0), False),            # dokładnie w chwili początku   -> nie można
    (timedelta(minutes=1), False),    # minutę po początku             -> nie można
], ids=["minuta_przed", "dokladnie_poczatek", "minuta_po"])
def test_T6_fr05_rezerwacja_wzgledem_poczatku_terminu(app, przesuniecie, mozna):
    """T6 (brzegowy, 3-BVA): termin można zarezerwować tylko przed jego początkiem."""
    termin = _pierwszy_wolny_termin()
    teraz = termin.poczatek + przesuniecie
    jan = _pacjent("jan@p.pl")

    if mozna:
        assert zarezerwuj_wizyte(jan.id, termin.id, teraz=teraz).id is not None
    else:
        with pytest.raises(BladOperacji) as blad:
            zarezerwuj_wizyte(jan.id, termin.id, teraz=teraz)
        assert blad.value.kod == "TERMIN_NIEDOSTEPNY"
        assert Wizyta.query.count() == 0


# =====================================================================
# FR-07: pacjent może odwołać wizytę najpóźniej 24 h przed jej terminem
# Poziom: jednostkowy – funkcja mozna_odwolac() na obiektach w pamięci, bez bazy.
# (Przypadek pozytywny tego wymagania to test manualny T7 przez interfejs.)
# =====================================================================

POCZATEK = datetime(2026, 12, 10, 10, 0)


def _wizyta(status=StatusWizyty.ZAPLANOWANA):
    return Wizyta(status=status, termin=Termin(poczatek=POCZATEK,
                                               koniec=POCZATEK + timedelta(minutes=20)))


def test_T8_fr07_nie_mozna_odwolac_juz_odwolanej_wizyty():
    """T8 (negatywny): wizyty już odwołanej nie można odwołać drugi raz."""
    wizyta = _wizyta(StatusWizyty.ODWOLANA)
    tydzien_wczesniej = POCZATEK - timedelta(days=7)
    assert mozna_odwolac(wizyta, Pacjent(), teraz=tydzien_wczesniej) is False


@pytest.mark.parametrize("przed_wizyta, mozna", [
    (timedelta(hours=23, minutes=59), False),  # 23:59 przed -> poniżej granicy -> odmowa
    (timedelta(hours=24), True),               # dokładnie 24 h przed -> na granicy -> można
    (timedelta(hours=24, minutes=1), True),    # 24:01 przed -> powyżej granicy -> można
], ids=["23h59_przed", "24h00_przed", "24h01_przed"])
def test_T9_fr07_limit_24h_wartosci_brzegowe(przed_wizyta, mozna):
    """T9 (brzegowy, 3-BVA): granica klas równoważności to dokładnie 24 h."""
    assert mozna_odwolac(_wizyta(), Pacjent(), teraz=POCZATEK - przed_wizyta) is mozna
