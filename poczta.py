"""Wysyłka e-maili (FR-13): potwierdzenie rezerwacji, przypomnienie 24 h przed wizytą,
link do ustawienia hasła (UC07.1).

Każda wiadomość najpierw trafia do tabeli wiadomosc_email, a potem jest wysyłana.
Gdy serwer pocztowy nie odpowiada, zostaje w kolejce i jest ponawiana (UC03.0.E3).

Tryby (ustawienie MAIL_TRYB):
  "konsola" (domyślny) – wiadomość jest wypisywana w terminalu i oznaczana jako wysłana;
                         wygodne do testów, nic nie trzeba konfigurować,
  "smtp"               – prawdziwa wysyłka przez serwer SMTP (np. Mailtrap, Gmail):
                         MAIL_SERVER, MAIL_PORT, MAIL_USER, MAIL_PASSWORD, MAIL_NADAWCA.
"""
import smtplib
from datetime import timedelta
from email.message import EmailMessage

from flask import current_app

from czas import teraz as czas_teraz
from models import (db, StatusWizyty, Termin, WiadomoscEmail,
                    Wizyta)

DNI = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]


def _opis_wizyty(wizyta):
    t = wizyta.termin
    return (f"Lekarz: {t.lekarz.pelne_imie} ({t.lekarz.specjalizacja.nazwa})\n"
            f"Termin: {DNI[t.poczatek.weekday()]}, {t.poczatek:%d.%m.%Y}, "
            f"godz. {t.poczatek:%H:%M}\n")


def _wyslij_przez_serwer(wiadomosc):
    """Właściwa wysyłka. Zwraca True, gdy się udała."""
    cfg = current_app.config
    if cfg.get("MAIL_TRYB", "konsola") == "konsola":
        print(f"\n=== E-MAIL do {wiadomosc.adresat} ===\nTemat: {wiadomosc.temat}\n"
              f"{wiadomosc.tresc}=================================\n")
        return True
    msg = EmailMessage()
    msg["From"] = cfg["MAIL_NADAWCA"]
    msg["To"] = wiadomosc.adresat
    msg["Subject"] = wiadomosc.temat
    msg.set_content(wiadomosc.tresc)
    try:
        with smtplib.SMTP(cfg["MAIL_SERVER"], cfg.get("MAIL_PORT", 587), timeout=10) as s:
            s.starttls()
            if cfg.get("MAIL_USER"):
                s.login(cfg["MAIL_USER"], cfg["MAIL_PASSWORD"])
            s.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException):
        return False                                   # UC03.0.E3: serwer niedostępny


def wyslij(adresat, temat, tresc):
    """Zapisuje wiadomość w kolejce i próbuje ją od razu wysłać."""
    w = WiadomoscEmail(adresat=adresat, temat=temat, tresc=tresc)
    db.session.add(w)
    db.session.commit()
    _sprobuj(w)
    return w


def _sprobuj(w):
    w.proby += 1
    if _wyslij_przez_serwer(w):
        w.wyslano = czas_teraz()
    db.session.commit()


def wyslij_kolejke():
    """Ponawia wysyłkę wiadomości, które czekają w kolejce (UC03.0.E3)."""
    czekajace = WiadomoscEmail.query.filter(WiadomoscEmail.wyslano.is_(None)).all()
    for w in czekajace:
        _sprobuj(w)
    return sum(1 for w in czekajace if w.wyslano)


# ---------- treści wiadomości ----------

def potwierdzenie_rezerwacji(wizyta):
    """UC03 krok 6 / UC07 krok 8. Pacjent bez e-maila nie dostaje wiadomości."""
    if not wizyta.pacjent.email:
        return None
    return wyslij(wizyta.pacjent.email, "Potwierdzenie rezerwacji wizyty",
                  f"Dzień dobry,\n\npotwierdzamy rezerwację wizyty.\n\n{_opis_wizyty(wizyta)}\n"
                  "Wizytę można odwołać w serwisie najpóźniej 24 h przed terminem.\n")


def link_do_hasla(pacjent, link):
    """UC07.1: konto założone w rejestracji – pacjent ustawia hasło sam."""
    return wyslij(pacjent.email, "Ustaw hasło do konta w przychodni",
                  f"Dzień dobry,\n\nw rejestracji założono dla Pana/Pani konto.\n"
                  f"Aby móc rezerwować wizyty przez internet, ustaw hasło:\n{link}\n\n"
                  "Link jest ważny 3 dni.\n")


def wyslij_przypomnienia(teraz=None):
    """FR-13: przypomnienie o wizytach, które zaczynają się w ciągu najbliższych 24 h.
    Każda wizyta dostaje przypomnienie tylko raz (pole przypomnienie_wyslane)."""
    teraz = teraz or czas_teraz()
    wizyty = (Wizyta.query.join(Termin)
              .filter(Wizyta.status == StatusWizyty.ZAPLANOWANA,
                      Wizyta.przypomnienie_wyslane.is_(False),
                      Termin.poczatek > teraz,
                      Termin.poczatek <= teraz + timedelta(hours=24))
              .all())
    wyslane = 0
    for w in wizyty:
        w.przypomnienie_wyslane = True
        if w.pacjent.email:
            wyslij(w.pacjent.email, "Przypomnienie o jutrzejszej wizycie",
                   f"Dzień dobry,\n\nprzypominamy o wizycie.\n\n{_opis_wizyty(w)}")
            wyslane += 1
    db.session.commit()
    return wyslane
