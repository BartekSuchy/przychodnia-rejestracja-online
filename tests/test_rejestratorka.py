"""Testy UC06 (grafik), UC07 (rejestracja przez rejestratorkę), UC04.2 i FR-13 (e-maile)."""
from datetime import date, datetime, time, timedelta

import pytest

import poczta
from conftest import zaloguj
from logika import (BladOperacji, dodaj_godziny_przyjec, szukaj_pacjentow,
                    usun_godziny_przyjec, wolne_terminy, zablokuj_terminy,
                    zaloz_konto_w_rejestracji, zarezerwuj_wizyte)
from models import (db, GodzinyPrzyjec, Lekarz, Pacjent, StatusWizyty,
                    WiadomoscEmail, Wizyta)

POJUTRZE = date.today() + timedelta(days=2)


def lekarz(email="lekarz@p.pl"):
    return Lekarz.query.filter_by(email=email).one()


def pacjent(email):
    return Pacjent.query.filter_by(email=email).one()


def wolne(email="lekarz@p.pl"):
    return wolne_terminy(lekarz(email).id, date.today(), date.today() + timedelta(days=14))


def zaloguj_rej(client):
    return zaloguj(client, "rej@p.pl", "rejestracja123")


# ---------- UC06.0: dodawanie godzin przyjęć (AC-10) ----------

def test_uc06_dodane_godziny_daja_wolne_terminy(app):
    przed = len(wolne())
    blok = dodaj_godziny_przyjec(lekarz().id, POJUTRZE, time(12), time(13), 15)
    assert len(blok.terminy) == 4                       # 12:00, 12:15, 12:30, 12:45
    assert len(wolne()) == przed + 4


def test_uc06_e1_godziny_nakladajace_sie_sa_odrzucane(app):
    with pytest.raises(BladOperacji) as e:              # istnieje blok 10:00–11:00
        dodaj_godziny_przyjec(lekarz().id, POJUTRZE, time(10, 30), time(12), 20)
    assert e.value.kod == "NAKLADAJA_SIE"
    assert GodzinyPrzyjec.query.count() == 2            # nic nie dopisano


def test_uc06_godziny_stykajace_sie_sa_dozwolone(app):
    blok = dodaj_godziny_przyjec(lekarz().id, POJUTRZE, time(11), time(12), 20)
    assert len(blok.terminy) == 3


def test_uc06_zla_kolejnosc_godzin(app):
    with pytest.raises(BladOperacji) as e:
        dodaj_godziny_przyjec(lekarz().id, POJUTRZE, time(12), time(11), 20)
    assert e.value.kod == "ZLE_GODZINY"


# ---------- UC06.1: blokowanie terminów (AC-10, R7) ----------

def test_uc06_1_zablokowany_termin_znika_z_wolnych(app):
    n = zablokuj_terminy(lekarz().id, POJUTRZE, POJUTRZE, time(10), time(10, 20))
    assert n == 1
    assert [t.poczatek.time() for t in wolne()] == [time(10, 20), time(10, 40)]


def test_uc06_1_e1_nie_mozna_zablokowac_terminu_z_wizyta(app):
    t = wolne()[0]
    zarezerwuj_wizyte(pacjent("jan@p.pl").id, t.id)
    with pytest.raises(BladOperacji) as e:
        zablokuj_terminy(lekarz().id, POJUTRZE, POJUTRZE)
    assert e.value.kod == "SA_WIZYTY" and len(e.value.wizyty) == 1
    assert not any(x.zablokowany for x in wolne())      # nic nie zablokowano


def test_usuniecie_godzin_z_wizyta_jest_odrzucane(app):
    t = wolne()[0]
    zarezerwuj_wizyte(pacjent("jan@p.pl").id, t.id)
    with pytest.raises(BladOperacji):
        usun_godziny_przyjec(t.godziny_przyjec_id)


# ---------- UC07: rejestracja pacjenta przez rejestratorkę (AC-11) ----------

def test_uc07_szukanie_po_peselu_i_nazwisku(app):
    assert [p.nazwisko for p in szukaj_pacjentow("9001")] == ["Kowalski"]
    assert [p.imie for p in szukaj_pacjentow("Kow")] == ["Jan"]


def test_uc07_rejestratorka_rezerwuje_dla_pacjenta(client):
    zaloguj_rej(client)
    t = wolne()[0]
    jan = pacjent("jan@p.pl")
    r = client.post(f"/rejestratorka/pacjent/{jan.id}/rezerwuj/{t.id}")
    assert r.status_code == 302
    w = Wizyta.query.one()
    assert w.pacjent_id == jan.id and w.rejestratorka_id is not None    # asocjacja „zapisała”
    assert "Anna Nowak" in client.get(f"/rejestratorka/pacjent/{jan.id}").data.decode()


def test_uc07_e2_druga_wizyta_u_lekarza(client):
    zaloguj_rej(client)
    t1, t2, _ = wolne()
    jan = pacjent("jan@p.pl")
    client.post(f"/rejestratorka/pacjent/{jan.id}/rezerwuj/{t1.id}")
    client.post(f"/rejestratorka/pacjent/{jan.id}/rezerwuj/{t2.id}")
    assert Wizyta.query.count() == 1


def test_uc07_1_konto_bez_hasla_i_bez_emaila(app):
    p = zaloz_konto_w_rejestracji("Zofia", "Lis", "75121512347", "600000000")
    assert p.id and p.email is None and p.haslo_hash is None
    assert not p.sprawdz_haslo("cokolwiek")


def test_uc07_1_zly_pesel(app):
    with pytest.raises(BladOperacji) as e:
        zaloz_konto_w_rejestracji("Zofia", "Lis", "75121512340")
    assert e.value.kod == "ZLY_PESEL"


def test_uc07_1_link_do_hasla(client):
    zaloguj_rej(client)
    client.post("/rejestratorka/pacjenci", data={"imie": "Adam", "nazwisko": "Lis",
                "pesel": "02070803628", "telefon": "", "email": "adam@p.pl"})
    mail = WiadomoscEmail.query.filter_by(adresat="adam@p.pl").one()
    link = next(s for s in mail.tresc.split() if "/ustaw-haslo/" in s)
    client.get("/wyloguj")
    client.post(link.split("localhost", 1)[1], data={"haslo": "noweHaslo1"})
    r = zaloguj(client, "adam@p.pl", "noweHaslo1")
    assert r.status_code == 302 and "/logowanie" not in r.headers["Location"]


def test_pacjent_nie_wejdzie_do_panelu_rejestratorki(client):
    zaloguj(client, "jan@p.pl")
    assert client.get("/rejestratorka/grafik").status_code == 403
    assert client.get("/rejestratorka/pacjenci").status_code == 403


# ---------- UC04.2: odwołanie przez rejestratorkę bez limitu 24 h ----------

def test_uc04_2_rejestratorka_odwoluje_wizyte(client):
    t = wolne()[0]
    w = zarezerwuj_wizyte(pacjent("jan@p.pl").id, t.id)
    zaloguj_rej(client)
    r = client.post(f"/wizyty/{w.id}/odwolaj")
    assert "/rejestratorka/pacjent/" in r.headers["Location"]
    assert db.session.get(Wizyta, w.id).status == StatusWizyty.ODWOLANA


# ---------- FR-13: e-maile (AC-13) ----------

def test_fr13_potwierdzenie_po_rezerwacji(app):
    w = zarezerwuj_wizyte(pacjent("jan@p.pl").id, wolne()[0].id)
    mail = WiadomoscEmail.query.one()
    assert mail.adresat == "jan@p.pl" and mail.wyslano is not None
    assert "Potwierdzenie" in mail.temat and w.termin.poczatek.strftime("%H:%M") in mail.tresc


def test_fr13_przypomnienie_24h_tylko_raz(app):
    t = wolne()[0]
    zarezerwuj_wizyte(pacjent("jan@p.pl").id, t.id)
    assert poczta.wyslij_przypomnienia(teraz=t.poczatek - timedelta(hours=25)) == 0   # za wcześnie
    assert poczta.wyslij_przypomnienia(teraz=t.poczatek - timedelta(hours=23)) == 1
    assert poczta.wyslij_przypomnienia(teraz=t.poczatek - timedelta(hours=22)) == 0   # już wysłane
    assert WiadomoscEmail.query.filter(WiadomoscEmail.temat.like("Przypomnienie%")).count() == 1


def test_uc03_e3_serwer_niedostepny_wizyta_zostaje_a_mail_czeka(app, monkeypatch):
    monkeypatch.setattr(poczta, "_wyslij_przez_serwer", lambda w: False)
    w = zarezerwuj_wizyte(pacjent("jan@p.pl").id, wolne()[0].id)
    assert db.session.get(Wizyta, w.id).status == StatusWizyty.ZAPLANOWANA
    mail = WiadomoscEmail.query.one()
    assert mail.wyslano is None                             # w kolejce
    monkeypatch.setattr(poczta, "_wyslij_przez_serwer", lambda w: True)
    assert poczta.wyslij_kolejke() == 1                     # ponowienie się udało
    assert mail.wyslano is not None


# ---------- UC02.1: wyszukiwanie po specjalizacji ----------

def test_uc02_1_terminy_wszystkich_lekarzy_specjalizacji(client):
    from models import Specjalizacja
    s = Specjalizacja.query.filter_by(nazwa="Internista").one()
    html = client.get(f"/terminy?specjalizacja_id={s.id}").data.decode()
    assert "Internista" in html and "10:00 · Nowak" in html and "· Zieliński" not in html


# ---------- UC03.1: niezalogowany pacjent najpierw się loguje ----------

def test_uc03_1_niezalogowany_widzi_prosbe_o_logowanie(client):
    html = client.get(f"/terminy?lekarz_id={lekarz().id}").data.decode()
    assert "Aby umówić wizytę" in html and "/rezerwuj/" not in html
    zaloguj(client, "jan@p.pl")
    assert "/rezerwuj/" in client.get(f"/terminy?lekarz_id={lekarz().id}").data.decode()
