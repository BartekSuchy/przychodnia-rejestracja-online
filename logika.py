"""Logika przypadków użycia: wolne terminy (UC02), rezerwacja (UC03, UC07),
odwołanie (UC04), grafik lekarza (UC06), pacjenci w rejestracji (UC07),
walidacja PESEL i hasła (FR-01)."""
from datetime import datetime, time, timedelta

from sqlalchemy.exc import IntegrityError

import poczta
from czas import teraz as czas_teraz

from models import (db, GodzinyPrzyjec, Lekarz, Pacjent, Rejestratorka,
                    StatusWizyty, Termin, Uzytkownik, Wizyta)


class BladOperacji(Exception):
    """Wyjątek z przypadku użycia; kod odpowiada wyjątkom z opisów UC.
    `wizyta` - wizyta, której dotyczy błąd (np. istniejąca wizyta w UC03.0.E2)."""
    def __init__(self, kod, komunikat, wizyta=None):
        super().__init__(komunikat)
        self.kod = kod
        self.komunikat = komunikat
        self.wizyta = wizyta


# ---------- FR-01: PESEL ----------

def pesel_poprawny(pesel):
    """Sprawdza format (11 cyfr) i sumę kontrolną numeru PESEL."""
    if not pesel or len(pesel) != 11 or not pesel.isdigit():
        return False
    wagi = [1, 3, 7, 9, 1, 3, 7, 9, 1, 3]
    suma = sum(int(c) * w for c, w in zip(pesel[:10], wagi))
    return (10 - suma % 10) % 10 == int(pesel[10])


# ---------- FR-01: hasło ----------

MIN_DLUGOSC_HASLA = 8


def haslo_poprawne(haslo):
    """Hasło musi mieć co najmniej MIN_DLUGOSC_HASLA znaków."""
    return haslo is not None and len(haslo) >= MIN_DLUGOSC_HASLA


# ---------- UC06 (pomocniczo): godziny przyjęć -> terminy ----------

def wyznacz_terminy(blok: GodzinyPrzyjec):
    """Dzieli blok godzin przyjęć na terminy o długości dlugosc_wizyty_min."""
    start = datetime.combine(blok.data, blok.godzina_od)
    koniec_bloku = datetime.combine(blok.data, blok.godzina_do)
    krok = timedelta(minutes=blok.dlugosc_wizyty_min)
    while start + krok <= koniec_bloku:
        blok.terminy.append(Termin(poczatek=start, koniec=start + krok))
        start += krok


# ---------- UC02: wolne terminy ----------

def wolne_terminy(lekarz_id, od, do, teraz=None):
    """Terminy z grafiku lekarza w zakresie [od, do], bez zarezerwowanych,
    zablokowanych i przeszłych (AC-03)."""
    teraz = teraz or czas_teraz()
    zajete = (db.select(Wizyta.termin_id)
              .where(Wizyta.status == StatusWizyty.ZAPLANOWANA))
    return (Termin.query
            .join(GodzinyPrzyjec)
            .filter(GodzinyPrzyjec.lekarz_id == lekarz_id,
                    GodzinyPrzyjec.data >= od,
                    GodzinyPrzyjec.data <= do,
                    Termin.zablokowany.is_(False),
                    Termin.poczatek > teraz,
                    Termin.id.not_in(zajete))
            .order_by(Termin.poczatek)
            .all())


def wolne_terminy_specjalizacji(specjalizacja_id, od, do, teraz=None):
    """UC02.1: wolne terminy wszystkich lekarzy danej specjalizacji, posortowane po czasie."""
    lekarze = Lekarz.query.filter_by(specjalizacja_id=specjalizacja_id).all()
    terminy = [t for l in lekarze for t in wolne_terminy(l.id, od, do, teraz)]
    return sorted(terminy, key=lambda t: (t.poczatek, t.lekarz.nazwisko))


def najblizszy_wolny_termin(lekarz_id, po_dniu, teraz=None):
    """UC02.2: pierwszy wolny termin lekarza po końcu szukanego zakresu (albo None)."""
    teraz = teraz or czas_teraz()
    zajete = (db.select(Wizyta.termin_id)
              .where(Wizyta.status == StatusWizyty.ZAPLANOWANA))
    return (Termin.query
            .join(GodzinyPrzyjec)
            .filter(GodzinyPrzyjec.lekarz_id == lekarz_id,
                    GodzinyPrzyjec.data > po_dniu,
                    Termin.zablokowany.is_(False),
                    Termin.poczatek > teraz,
                    Termin.id.not_in(zajete))
            .order_by(Termin.poczatek)
            .first())


def mozna_odwolac(wizyta, uzytkownik, teraz=None):
    """Czy użytkownik może teraz odwołać wizytę (R4: limit 24 h dla pacjenta)."""
    teraz = teraz or czas_teraz()
    if wizyta.status != StatusWizyty.ZAPLANOWANA:
        return False
    if isinstance(uzytkownik, Rejestratorka):
        return True
    return wizyta.termin.poczatek - teraz >= timedelta(hours=24)


def oznacz_odbyte(teraz=None):
    """Przejście stanu ZAPLANOWANA -> ODBYTA: wizyty, których termin już minął.
    Wywoływane przy otwieraniu list wizyt, więc nie potrzeba osobnego zadania w tle."""
    teraz = teraz or czas_teraz()
    minione = db.select(Termin.id).where(Termin.koniec <= teraz)
    zmienione = (Wizyta.query
                 .filter(Wizyta.status == StatusWizyty.ZAPLANOWANA,
                         Wizyta.termin_id.in_(minione))
                 .update({Wizyta.status: StatusWizyty.ODBYTA}, synchronize_session=False))
    if zmienione:
        db.session.commit()
    return zmienione


# ---------- UC03 / UC07: rezerwacja ----------

def zarezerwuj_wizyte(pacjent_id, termin_id, rejestratorka_id=None, teraz=None):
    teraz = teraz or czas_teraz()

    pacjent = db.session.get(Pacjent, pacjent_id)
    if pacjent is None:
        raise BladOperacji("BRAK_PACJENTA", "Nie ma takiego pacjenta.")

    termin = db.session.get(Termin, termin_id)
    if termin is None:
        raise BladOperacji("BRAK_TERMINU", "Nie ma takiego terminu.")

    # R3: nie da się zarezerwować terminu zablokowanego ani przeszłego
    if termin.zablokowany or termin.poczatek <= teraz:
        raise BladOperacji("TERMIN_NIEDOSTEPNY", "Ten termin jest niedostępny.")

    # R1 / UC03.0.E1: termin zajęty przez inną zaplanowaną wizytę
    zajety = Wizyta.query.filter_by(termin_id=termin.id,
                                    status=StatusWizyty.ZAPLANOWANA).first()
    if zajety:
        raise BladOperacji("TERMIN_ZAJETY", "Ten termin został już zarezerwowany. Wybierz inny.")

    # R2 / UC03.0.E2: pacjent ma już nadchodzącą wizytę u tego lekarza (FR-06)
    lekarz_id = termin.godziny_przyjec.lekarz_id
    juz_ma = (Wizyta.query
              .join(Termin).join(GodzinyPrzyjec)
              .filter(Wizyta.pacjent_id == pacjent.id,
                      Wizyta.status == StatusWizyty.ZAPLANOWANA,
                      Termin.poczatek > teraz,
                      GodzinyPrzyjec.lekarz_id == lekarz_id)
              .first())
    if juz_ma:
        raise BladOperacji("WIZYTA_U_LEKARZA_ISTNIEJE",
                           "Masz już zaplanowaną wizytę u tego lekarza.", wizyta=juz_ma)

    wizyta = Wizyta(pacjent_id=pacjent.id, termin_id=termin.id,
                    rejestratorka_id=rejestratorka_id)
    db.session.add(wizyta)
    try:
        db.session.commit()
    except IntegrityError:
        # dwa żądania naraz: oba przeszły sprawdzenie wyżej, ale indeks
        # uq_termin_jedna_zaplanowana w bazie przepuścił tylko pierwsze
        db.session.rollback()
        raise BladOperacji("TERMIN_ZAJETY", "Ten termin został już zarezerwowany. Wybierz inny.")

    # UC03 krok 6 / UC07 krok 8: e-mail z potwierdzeniem (niewysłany czeka w kolejce, E3)
    poczta.potwierdzenie_rezerwacji(wizyta)
    return wizyta


# ---------- UC04: odwołanie ----------

def odwolaj_wizyte(wizyta_id, uzytkownik, teraz=None):
    teraz = teraz or czas_teraz()
    wizyta = db.session.get(Wizyta, wizyta_id)
    if wizyta is None:
        raise BladOperacji("BRAK_WIZYTY", "Nie ma takiej wizyty.")

    jest_rejestratorka = isinstance(uzytkownik, Rejestratorka)

    # R5 / UC04.0.E2: pacjent odwołuje tylko własne wizyty
    if not jest_rejestratorka and wizyta.pacjent_id != uzytkownik.id:
        raise BladOperacji("BRAK_DOSTEPU", "To nie jest twoja wizyta.")

    if wizyta.status != StatusWizyty.ZAPLANOWANA:
        raise BladOperacji("NIE_DO_ODWOLANIA", "Tej wizyty nie można już odwołać.")

    # R4 / UC04.0.E1: limit 24 h (nie dotyczy rejestratorki, UC04.2)
    if not mozna_odwolac(wizyta, uzytkownik, teraz):
        raise BladOperacji("ZA_POZNO",
                           "Wizytę można odwołać najpóźniej 24 h przed terminem. "
                           "Zadzwoń do rejestracji.", wizyta=wizyta)

    wizyta.status = StatusWizyty.ODWOLANA
    wizyta.data_odwolania = teraz
    db.session.commit()
    return wizyta


# ---------- UC06: Zarządzaj grafikiem lekarza ----------

def dodaj_godziny_przyjec(lekarz_id, data, godzina_od, godzina_do, dlugosc_wizyty_min):
    """UC06.0: zapisuje blok godzin przyjęć i dzieli go na terminy."""
    lekarz = db.session.get(Lekarz, lekarz_id)
    if lekarz is None:
        raise BladOperacji("BRAK_LEKARZA", "Nie ma takiego lekarza.")
    if godzina_od >= godzina_do:
        raise BladOperacji("ZLE_GODZINY", "Godzina końcowa musi być późniejsza niż początkowa.")
    if not dlugosc_wizyty_min or dlugosc_wizyty_min <= 0:
        raise BladOperacji("ZLA_DLUGOSC", "Długość wizyty musi być większa od zera.")
    dl_bloku = (datetime.combine(data, godzina_do) - datetime.combine(data, godzina_od))
    if dl_bloku < timedelta(minutes=dlugosc_wizyty_min):
        raise BladOperacji("ZA_KROTKI_BLOK", "W podanych godzinach nie mieści się ani jedna wizyta.")

    # R6 / UC06.0.E1: godziny przyjęć jednego lekarza nie mogą na siebie nachodzić
    kolizja = (GodzinyPrzyjec.query
               .filter(GodzinyPrzyjec.lekarz_id == lekarz_id,
                       GodzinyPrzyjec.data == data,
                       GodzinyPrzyjec.godzina_od < godzina_do,
                       GodzinyPrzyjec.godzina_do > godzina_od)
               .first())
    if kolizja:
        raise BladOperacji("NAKLADAJA_SIE",
                           f"Godziny nakładają się na istniejące przyjęcia "
                           f"{kolizja.godzina_od:%H:%M}–{kolizja.godzina_do:%H:%M}.")

    blok = GodzinyPrzyjec(lekarz_id=lekarz_id, data=data, godzina_od=godzina_od,
                          godzina_do=godzina_do, dlugosc_wizyty_min=dlugosc_wizyty_min)
    wyznacz_terminy(blok)
    db.session.add(blok)
    db.session.commit()
    return blok


def _zaplanowane_w(terminy):
    ids = [t.id for t in terminy]
    if not ids:
        return []
    return (Wizyta.query.filter(Wizyta.termin_id.in_(ids),
                                Wizyta.status == StatusWizyty.ZAPLANOWANA).all())


def usun_godziny_przyjec(blok_id):
    """Usuwa blok godzin przyjęć razem z terminami – tylko gdy nie ma w nim wizyt."""
    blok = db.session.get(GodzinyPrzyjec, blok_id)
    if blok is None:
        raise BladOperacji("BRAK_BLOKU", "Nie ma takich godzin przyjęć.")
    if any(t.wizyty for t in blok.terminy):
        raise BladOperacji("SA_WIZYTY", "W tych godzinach są (lub były) wizyty – "
                           "zamiast usuwać, zablokuj wolne terminy.")
    db.session.delete(blok)
    db.session.commit()


def zablokuj_terminy(lekarz_id, data_od, data_do, godzina_od=None, godzina_do=None):
    """UC06.1: blokuje terminy lekarza w zakresie dat (i opcjonalnie godzin), np. na urlop."""
    godzina_od = godzina_od or time(0, 0)
    godzina_do = godzina_do or time(23, 59)
    if data_do < data_od or godzina_do <= godzina_od:
        raise BladOperacji("ZLY_ZAKRES", "Niepoprawny zakres dat lub godzin.")
    terminy = (Termin.query.join(GodzinyPrzyjec)
               .filter(GodzinyPrzyjec.lekarz_id == lekarz_id,
                       GodzinyPrzyjec.data >= data_od,
                       GodzinyPrzyjec.data <= data_do)
               .all())
    terminy = [t for t in terminy
               if t.poczatek.time() < godzina_do and t.koniec.time() > godzina_od]
    if not terminy:
        raise BladOperacji("BRAK_TERMINOW", "W tym zakresie lekarz nie ma terminów.")

    # R7 / UC06.1.E1: nie można zablokować terminu z zaplanowaną wizytą
    wizyty = _zaplanowane_w(terminy)
    if wizyty:
        blad = BladOperacji("SA_WIZYTY", "W tym zakresie są zarezerwowane wizyty. "
                            "Najpierw je odwołaj (UC04.2), potem zablokuj terminy.")
        blad.wizyty = wizyty
        raise blad
    for t in terminy:
        t.zablokowany = True
    db.session.commit()
    return len(terminy)


def odblokuj_termin(termin_id):
    termin = db.session.get(Termin, termin_id)
    if termin is None:
        raise BladOperacji("BRAK_TERMINU", "Nie ma takiego terminu.")
    termin.zablokowany = False
    db.session.commit()
    return termin


# ---------- UC07: pacjenci w rejestracji ----------

def szukaj_pacjentow(fraza):
    """UC07.0 krok 2 / UC04.2 krok 1: wyszukiwanie po PESEL lub nazwisku."""
    fraza = (fraza or "").strip()
    if len(fraza) < 2:
        return []
    if fraza.isdigit():
        return Pacjent.query.filter(Pacjent.pesel.startswith(fraza)).order_by(Pacjent.nazwisko).all()
    return (Pacjent.query.filter(Pacjent.nazwisko.ilike(f"{fraza}%"))
            .order_by(Pacjent.nazwisko, Pacjent.imie).all())


def zaloz_konto_w_rejestracji(imie, nazwisko, pesel, telefon=None, email=None):
    """UC07.1: konto bez hasła; pacjent ustawi je sam z linku w e-mailu."""
    imie, nazwisko, pesel = (imie or "").strip(), (nazwisko or "").strip(), (pesel or "").strip()
    email = (email or "").strip().lower() or None
    if not imie or not nazwisko:
        raise BladOperacji("BRAK_DANYCH", "Podaj imię i nazwisko pacjenta.")
    if not pesel_poprawny(pesel):
        raise BladOperacji("ZLY_PESEL", "Niepoprawny numer PESEL.")
    if Pacjent.query.filter_by(pesel=pesel).first():
        raise BladOperacji("PESEL_ZAJETY", "Pacjent z tym numerem PESEL już istnieje.")
    if email and Uzytkownik.query.filter_by(email=email).first():
        raise BladOperacji("EMAIL_ZAJETY", "Konto z tym adresem e-mail już istnieje.")
    p = Pacjent(imie=imie, nazwisko=nazwisko, pesel=pesel,
                telefon=(telefon or "").strip() or None, email=email)
    db.session.add(p)
    db.session.commit()
    return p
