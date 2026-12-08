"""Przychodnia – rejestracja online. Aplikacja Flask."""
from datetime import date, time, timedelta
from functools import wraps
from itertools import groupby

from flask import (Flask, abort, flash, redirect, render_template, request,
                   url_for)
from flask_login import (LoginManager, current_user, login_required,
                         login_user, logout_user)
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

import poczta

from czas import dzis, teraz as czas_teraz
from logika import (BladOperacji, dodaj_godziny_przyjec, haslo_poprawne, mozna_odwolac,
                    najblizszy_wolny_termin, odblokuj_termin, odwolaj_wizyte,
                    oznacz_odbyte, pesel_poprawny, szukaj_pacjentow, usun_godziny_przyjec,
                    wolne_terminy, wolne_terminy_specjalizacji, zablokuj_terminy, zaloz_konto_w_rejestracji,
                    zarezerwuj_wizyte)
from models import (db, GodzinyPrzyjec, Lekarz, Pacjent, Specjalizacja, StatusWizyty,
                    Termin, Uzytkownik, WiadomoscEmail, Wizyta)

login_manager = LoginManager()
login_manager.login_view = "logowanie"
login_manager.login_message = "Zaloguj się, aby kontynuować."


@login_manager.user_loader
def wczytaj_uzytkownika(uid):
    return db.session.get(Uzytkownik, int(uid))


def wymaga_roli(rola):
    """Dekorator: dostęp tylko dla użytkownika o danej roli (pacjent/lekarz/rejestratorka)."""
    def dekorator(f):
        @wraps(f)
        @login_required
        def opakowanie(*args, **kwargs):
            if current_user.typ != rola:
                abort(403)
            return f(*args, **kwargs)
        return opakowanie
    return dekorator


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY="zmien-mnie-na-produkcji",
        SQLALCHEMY_DATABASE_URI="sqlite:///przychodnia.db",
        TELEFON_REJESTRACJI="22 100 20 30",   # przykładowy numer (UC04.0.E1)
        MAIL_TRYB="konsola",                  # "smtp" = prawdziwa wysyłka (poczta.py)
        MAIL_NADAWCA="rejestracja@przychodnia.pl",
    )
    import os
    for klucz in ("MAIL_TRYB", "MAIL_SERVER", "MAIL_USER", "MAIL_PASSWORD", "MAIL_NADAWCA"):
        if os.environ.get(klucz):
            app.config[klucz] = os.environ[klucz]
    if os.environ.get("MAIL_PORT"):
        app.config["MAIL_PORT"] = int(os.environ["MAIL_PORT"])
    if config:
        app.config.update(config)

    db.init_app(app)
    login_manager.init_app(app)

    @app.context_processor
    def dane_dla_szablonow():
        return {"telefon_rejestracji": app.config["TELEFON_REJESTRACJI"]}

    # FR-13: przypomnienia i ponawianie kolejki e-maili – najwyżej co 5 minut,
    # przy okazji zwykłych żądań, więc nie trzeba osobnego programu w tle.
    ostatnio = {"czas": None}

    @app.before_request
    def zadania_poczty():
        if app.config.get("TESTING"):
            return
        teraz = czas_teraz()
        if ostatnio["czas"] and teraz - ostatnio["czas"] < timedelta(minutes=5):
            return
        ostatnio["czas"] = teraz
        poczta.wyslij_przypomnienia(teraz)
        poczta.wyslij_kolejke()

    @app.cli.command("przypomnienia")
    def cli_przypomnienia():
        """Wysyła przypomnienia o wizytach w ciągu 24 h i ponawia kolejkę e-maili."""
        print("Przypomnienia:", poczta.wyslij_przypomnienia(), "| z kolejki:", poczta.wyslij_kolejke())

    def tokeny():
        return URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="ustaw-haslo")

    @app.template_filter("dzien")
    def format_dnia(d):
        dni = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
        return f"{dni[d.weekday()]}, {d.strftime('%d.%m.%Y')}"

    @app.template_filter("status_pl")
    def status_po_polsku(status):
        return {"ZAPLANOWANA": "zaplanowana", "ODWOLANA": "odwołana",
                "ODBYTA": "odbyta"}[status.value]

    # ---------- strona główna ----------
    @app.route("/")
    def start():
        if current_user.is_authenticated and current_user.typ == "lekarz":
            return redirect(url_for("lekarz_dzien"))
        if current_user.is_authenticated and current_user.typ == "rejestratorka":
            return redirect(url_for("rej_pacjenci"))
        return redirect(url_for("szukaj_terminu"))

    # ---------- logowanie ----------
    @app.route("/logowanie", methods=["GET", "POST"])
    def logowanie():
        if request.method == "POST":
            u = Uzytkownik.query.filter_by(email=request.form["email"].strip().lower()).first()
            if u and u.sprawdz_haslo(request.form["haslo"]):
                login_user(u)
                nastepna = request.args.get("next", "")
                if not nastepna.startswith("/") or nastepna.startswith("//"):
                    nastepna = url_for("start")
                return redirect(nastepna)
            # UC03.1: bez konta rezerwacja jest niemożliwa – odnośnik do UC01 jest pod formularzem
            flash("Nieprawidłowy e-mail lub hasło. Jeśli nie masz konta, załóż je.", "blad")
        return render_template("logowanie.html")

    @app.route("/wyloguj")
    def wyloguj():
        logout_user()
        return redirect(url_for("logowanie"))

    # ---------- UC01: Załóż konto ----------
    @app.route("/rejestracja", methods=["GET", "POST"])
    def rejestracja():
        dane = request.form
        if request.method == "POST":
            bledy = []
            email = dane["email"].strip().lower()
            if not all(dane.get(p, "").strip() for p in ("imie", "nazwisko", "email", "pesel", "haslo")):
                bledy.append("Wypełnij wszystkie wymagane pola.")
            if not pesel_poprawny(dane["pesel"].strip()):
                bledy.append("Niepoprawny numer PESEL.")                       # UC01.0.E2
            if Uzytkownik.query.filter_by(email=email).first():
                bledy.append("Konto z tym adresem e-mail już istnieje. Zaloguj się.")  # UC01.0.E1
            elif Pacjent.query.filter_by(pesel=dane["pesel"].strip()).first():
                bledy.append("Konto z tym numerem PESEL już istnieje.")
            if not haslo_poprawne(dane["haslo"]):
                bledy.append("Hasło musi mieć co najmniej 8 znaków.")
            if bledy:
                for b in bledy:
                    flash(b, "blad")
                return render_template("rejestracja.html", dane=dane), 400
            p = Pacjent(imie=dane["imie"].strip(), nazwisko=dane["nazwisko"].strip(),
                        email=email, telefon=dane.get("telefon", "").strip(),
                        pesel=dane["pesel"].strip())
            p.ustaw_haslo(dane["haslo"])
            db.session.add(p)
            db.session.commit()
            flash("Konto zostało utworzone. Możesz się zalogować.", "ok")
            return redirect(url_for("logowanie"))
        return render_template("rejestracja.html", dane={})

    # ---------- UC02: Sprawdź wolne terminy ----------
    @app.route("/terminy")
    def szukaj_terminu():
        lekarze = Lekarz.query.order_by(Lekarz.nazwisko).all()
        specjalizacje = Specjalizacja.query.order_by(Specjalizacja.nazwa).all()
        lekarz_id = request.args.get("lekarz_id", type=int)
        spec_id = request.args.get("specjalizacja_id", type=int)
        od = request.args.get("od", type=date.fromisoformat) or dzis()
        do = request.args.get("do", type=date.fromisoformat) or od + timedelta(days=14)
        lekarz = specjalizacja = najblizszy = None
        dni = []
        if lekarz_id:
            lekarz = db.session.get(Lekarz, lekarz_id) or abort(404)
        elif spec_id:                                                          # UC02.1
            specjalizacja = db.session.get(Specjalizacja, spec_id) or abort(404)
        if lekarz or specjalizacja:
            if do < od:                                                        # UC02.0.E1
                flash("Data końcowa nie może być wcześniejsza niż początkowa.", "blad")
            else:
                if lekarz:
                    terminy = wolne_terminy(lekarz.id, od, do)
                else:
                    terminy = wolne_terminy_specjalizacji(specjalizacja.id, od, do)
                dni = [(d, list(t)) for d, t in groupby(terminy, key=lambda t: t.poczatek.date())]
                if not dni:                                                    # UC02.2
                    ids = [lekarz.id] if lekarz else [l.id for l in specjalizacja.lekarze]
                    kandydaci = [t for t in (najblizszy_wolny_termin(i, do) for i in ids) if t]
                    najblizszy = min(kandydaci, key=lambda t: t.poczatek, default=None)
        dla_pacjenta = None                                                    # UC07: UC02 <<include>>
        if current_user.is_authenticated and current_user.typ == "rejestratorka":
            pid = request.args.get("pacjent_id", type=int)
            dla_pacjenta = db.session.get(Pacjent, pid) if pid else None
        return render_template("terminy.html", lekarze=lekarze, lekarz=lekarz,
                               specjalizacje=specjalizacje, specjalizacja=specjalizacja,
                               dni=dni, od=od, do=do, najblizszy=najblizszy,
                               dla_pacjenta=dla_pacjenta)

    # ---------- UC03: Zarezerwuj wizytę ----------
    @app.route("/rezerwuj/<int:termin_id>", methods=["GET", "POST"])
    @wymaga_roli("pacjent")
    def rezerwuj(termin_id):
        termin = db.session.get(Termin, termin_id) or abort(404)
        if request.method == "POST":
            try:
                zarezerwuj_wizyte(current_user.id, termin.id)
            except BladOperacji as e:
                if e.kod == "WIZYTA_U_LEKARZA_ISTNIEJE":                       # UC03.0.E2
                    return render_template("juz_masz_wizyte.html", wizyta=e.wizyta,
                                           mozna_odwolac=mozna_odwolac(e.wizyta, current_user)), 409
                flash(e.komunikat, "blad")                                     # UC03.0.E1
                return redirect(url_for("szukaj_terminu", lekarz_id=termin.lekarz.id))
            flash("Wizyta zarezerwowana.", "ok")
            return redirect(url_for("moje_wizyty"))
        return render_template("potwierdz.html", termin=termin)

    # ---------- UC05: Przeglądaj moje wizyty ----------
    @app.route("/moje-wizyty")
    @wymaga_roli("pacjent")
    def moje_wizyty():
        oznacz_odbyte()
        wizyty = (Wizyta.query.join(Termin)
                  .filter(Wizyta.pacjent_id == current_user.id)
                  .order_by(Termin.poczatek).all())
        teraz = czas_teraz()
        nadchodzace = [w for w in wizyty
                       if w.termin.poczatek >= teraz and w.status == StatusWizyty.ZAPLANOWANA]
        przeszle = [w for w in reversed(wizyty) if w not in nadchodzace]
        return render_template("moje_wizyty.html", nadchodzace=nadchodzace,
                               przeszle=przeszle,
                               mozna_odwolac=lambda w: mozna_odwolac(w, current_user))

    # ---------- UC04: Odwołaj wizytę ----------
    @app.route("/wizyty/<int:wizyta_id>/odwolaj", methods=["GET", "POST"])
    @login_required
    def odwolaj(wizyta_id):
        if request.method == "GET":                                           # UC04.0 krok 3
            wizyta = db.session.get(Wizyta, wizyta_id) or abort(404)
            if current_user.typ != "rejestratorka" and wizyta.pacjent_id != current_user.id:
                abort(403)                                                    # AC-08
            if not mozna_odwolac(wizyta, current_user):
                flash(f"Wizytę można odwołać najpóźniej 24 h przed terminem. "
                      f"Zadzwoń do rejestracji: {app.config['TELEFON_REJESTRACJI']}.", "blad")
                return redirect(url_for("moje_wizyty"))
            powrot = (url_for("rej_pacjent", pacjent_id=wizyta.pacjent_id)
                      if current_user.typ == "rejestratorka" else url_for("moje_wizyty"))
            return render_template("odwolaj.html", wizyta=wizyta, powrot=powrot)
        try:
            odwolaj_wizyte(wizyta_id, current_user)
        except BladOperacji as e:
            if e.kod == "BRAK_DOSTEPU":
                abort(403)                                                    # AC-08
            if e.kod == "BRAK_WIZYTY":
                abort(404)
            komunikat = e.komunikat
            if e.kod == "ZA_POZNO":                                           # UC04.0.E1
                komunikat = komunikat.replace(
                    "Zadzwoń do rejestracji.",
                    f"Zadzwoń do rejestracji: {app.config['TELEFON_REJESTRACJI']}.")
            flash(komunikat, "blad")
        else:
            flash("Wizyta została odwołana. Termin jest znowu wolny.", "ok")
        if current_user.typ == "rejestratorka":                              # UC04.2
            w = db.session.get(Wizyta, wizyta_id)
            return redirect(url_for("rej_pacjent", pacjent_id=w.pacjent_id))
        return redirect(url_for("moje_wizyty"))

    # ---------- UC08: Wyświetl wizyty na dzień ----------
    @app.route("/lekarz/dzien")
    @wymaga_roli("lekarz")
    def lekarz_dzien():
        dzien = request.args.get("data", type=date.fromisoformat) or dzis()
        oznacz_odbyte()
        wizyty = (Wizyta.query.join(Termin).join(GodzinyPrzyjec)
                  .filter(GodzinyPrzyjec.lekarz_id == current_user.id,
                          GodzinyPrzyjec.data == dzien,
                          Wizyta.status != StatusWizyty.ODWOLANA)
                  .order_by(Termin.poczatek).all())
        return render_template("lekarz_dzien.html", dzien=dzien, wizyty=wizyty,
                               timedelta=timedelta)

    # ---------- UC07.1: ustawienie hasła z linku ----------
    @app.route("/ustaw-haslo/<token>", methods=["GET", "POST"])
    def ustaw_haslo(token):
        try:
            uid = tokeny().loads(token, max_age=3 * 24 * 3600)
        except SignatureExpired:
            return render_template("blad.html", kod=410, opis="Link wygasł. Poproś rejestrację o nowy."), 410
        except BadSignature:
            abort(404)
        u = db.session.get(Pacjent, uid) or abort(404)
        if request.method == "POST":
            if not haslo_poprawne(request.form["haslo"]):
                flash("Hasło musi mieć co najmniej 8 znaków.", "blad")
            else:
                u.ustaw_haslo(request.form["haslo"])
                db.session.commit()
                flash("Hasło ustawione. Możesz się zalogować.", "ok")
                return redirect(url_for("logowanie"))
        return render_template("ustaw_haslo.html", pacjent=u)

    # ---------- Rejestratorka: pacjenci (UC07, UC04.2) ----------
    @app.route("/rejestratorka/pacjenci", methods=["GET", "POST"])
    @wymaga_roli("rejestratorka")
    def rej_pacjenci():
        fraza = request.args.get("q", "")
        dane = request.form
        if request.method == "POST":                                          # UC07.1
            try:
                p = zaloz_konto_w_rejestracji(dane.get("imie"), dane.get("nazwisko"),
                                              dane.get("pesel"), dane.get("telefon"),
                                              dane.get("email"))
            except BladOperacji as e:
                flash(e.komunikat, "blad")
                return render_template("rej_pacjenci.html", fraza=fraza, wyniki=None,
                                       dane=dane, pokaz_formularz=True), 400
            if p.email:
                link = url_for("ustaw_haslo", token=tokeny().dumps(p.id), _external=True)
                poczta.link_do_hasla(p, link)
                flash(f"Konto pacjenta utworzone. Link do ustawienia hasła wysłano na {p.email}.", "ok")
            else:
                flash("Konto pacjenta utworzone (bez e-maila – pacjent rezerwuje przez rejestrację).", "ok")
            return redirect(url_for("rej_pacjent", pacjent_id=p.id))
        wyniki = szukaj_pacjentow(fraza) if fraza else None
        return render_template("rej_pacjenci.html", fraza=fraza, wyniki=wyniki, dane={},
                               pokaz_formularz=wyniki == [])

    @app.route("/rejestratorka/pacjent/<int:pacjent_id>")
    @wymaga_roli("rejestratorka")
    def rej_pacjent(pacjent_id):
        p = db.session.get(Pacjent, pacjent_id) or abort(404)
        oznacz_odbyte()
        teraz = czas_teraz()
        wizyty = (Wizyta.query.join(Termin).filter(Wizyta.pacjent_id == p.id)
                  .order_by(Termin.poczatek).all())
        nadchodzace = [w for w in wizyty
                       if w.termin.poczatek >= teraz and w.status == StatusWizyty.ZAPLANOWANA]
        przeszle = [w for w in reversed(wizyty) if w not in nadchodzace]
        lekarze = Lekarz.query.order_by(Lekarz.nazwisko).all()
        return render_template("rej_pacjent.html", pacjent=p, nadchodzace=nadchodzace,
                               przeszle=przeszle, lekarze=lekarze)

    @app.route("/rejestratorka/pacjent/<int:pacjent_id>/rezerwuj/<int:termin_id>",
               methods=["GET", "POST"])
    @wymaga_roli("rejestratorka")
    def rej_rezerwuj(pacjent_id, termin_id):                                  # UC07.0
        p = db.session.get(Pacjent, pacjent_id) or abort(404)
        termin = db.session.get(Termin, termin_id) or abort(404)
        if request.method == "POST":
            try:
                zarezerwuj_wizyte(p.id, termin.id, rejestratorka_id=current_user.id)
            except BladOperacji as e:
                if e.kod == "WIZYTA_U_LEKARZA_ISTNIEJE":                      # UC07.0.E2
                    flash(f"Pacjent ma już wizytę u tego lekarza "
                          f"({e.wizyta.termin.poczatek:%d.%m.%Y %H:%M}). "
                          f"Możesz ją odwołać poniżej.", "blad")
                    return redirect(url_for("rej_pacjent", pacjent_id=p.id))
                flash(e.komunikat, "blad")                                    # UC07.0.E1
                return redirect(url_for("szukaj_terminu", lekarz_id=termin.lekarz.id,
                                        pacjent_id=p.id))
            flash(f"Wizyta zarezerwowana dla: {p.pelne_imie}.", "ok")
            return redirect(url_for("rej_pacjent", pacjent_id=p.id))
        return render_template("potwierdz.html", termin=termin, dla_pacjenta=p)

    # ---------- Rejestratorka: grafik lekarzy (UC06) ----------
    @app.route("/rejestratorka/grafik")
    @wymaga_roli("rejestratorka")
    def rej_grafik():
        lekarze = Lekarz.query.order_by(Lekarz.nazwisko).all()
        lekarz_id = request.args.get("lekarz_id", type=int)
        lekarz = db.session.get(Lekarz, lekarz_id) if lekarz_id else None
        od = request.args.get("od", type=date.fromisoformat) or dzis()
        do = od + timedelta(days=6)
        dni = []
        if lekarz:
            bloki = (GodzinyPrzyjec.query
                     .filter(GodzinyPrzyjec.lekarz_id == lekarz.id,
                             GodzinyPrzyjec.data >= od, GodzinyPrzyjec.data <= do)
                     .order_by(GodzinyPrzyjec.data, GodzinyPrzyjec.godzina_od).all())
            dni = [(d, list(b)) for d, b in groupby(bloki, key=lambda b: b.data)]
        return render_template("rej_grafik.html", lekarze=lekarze, lekarz=lekarz, dni=dni,
                               od=od, do=do, timedelta=timedelta,
                               zaplanowana=StatusWizyty.ZAPLANOWANA)

    def _godzina(tekst):
        return time.fromisoformat(tekst) if tekst else None

    @app.post("/rejestratorka/grafik/<int:lekarz_id>/dodaj")
    @wymaga_roli("rejestratorka")
    def rej_dodaj_godziny(lekarz_id):                                         # UC06.0
        f = request.form
        try:
            blok = dodaj_godziny_przyjec(lekarz_id, date.fromisoformat(f["data"]),
                                         _godzina(f["od"]), _godzina(f["do"]),
                                         int(f.get("dlugosc") or 0))
            flash(f"Dodano godziny przyjęć: {len(blok.terminy)} terminów.", "ok")
        except (BladOperacji, ValueError) as e:
            flash(getattr(e, "komunikat", "Niepoprawne dane formularza."), "blad")
        return redirect(url_for("rej_grafik", lekarz_id=lekarz_id, od=f.get("data") or None))

    @app.post("/rejestratorka/grafik/<int:lekarz_id>/zablokuj")
    @wymaga_roli("rejestratorka")
    def rej_zablokuj(lekarz_id):                                              # UC06.1
        f = request.form
        try:
            n = zablokuj_terminy(lekarz_id, date.fromisoformat(f["data_od"]),
                                 date.fromisoformat(f["data_do"] or f["data_od"]),
                                 _godzina(f.get("od")), _godzina(f.get("do")))
            flash(f"Zablokowano terminów: {n}.", "ok")
        except BladOperacji as e:
            if e.kod == "SA_WIZYTY":                                          # UC06.1.E1
                lista = "; ".join(f"{w.termin.poczatek:%d.%m %H:%M} – {w.pacjent.pelne_imie}"
                                  for w in e.wizyty)
                flash(f"{e.komunikat} Wizyty: {lista}.", "blad")
            else:
                flash(e.komunikat, "blad")
        except ValueError:
            flash("Niepoprawne dane formularza.", "blad")
        return redirect(url_for("rej_grafik", lekarz_id=lekarz_id, od=f.get("data_od") or None))

    @app.post("/rejestratorka/termin/<int:termin_id>/odblokuj")
    @wymaga_roli("rejestratorka")
    def rej_odblokuj(termin_id):
        t = odblokuj_termin(termin_id)
        flash(f"Termin {t.poczatek:%d.%m %H:%M} odblokowany.", "ok")
        return redirect(url_for("rej_grafik", lekarz_id=t.lekarz.id,
                                od=t.poczatek.date().isoformat()))

    @app.post("/rejestratorka/godziny/<int:blok_id>/usun")
    @wymaga_roli("rejestratorka")
    def rej_usun_godziny(blok_id):
        blok = db.session.get(GodzinyPrzyjec, blok_id) or abort(404)
        lekarz_id, data = blok.lekarz_id, blok.data.isoformat()
        try:
            usun_godziny_przyjec(blok_id)
            flash("Godziny przyjęć usunięte.", "ok")
        except BladOperacji as e:
            flash(e.komunikat, "blad")
        return redirect(url_for("rej_grafik", lekarz_id=lekarz_id, od=data))

    # ---------- Rejestratorka: wysłane e-maile (FR-13) ----------
    @app.route("/rejestratorka/poczta")
    @wymaga_roli("rejestratorka")
    def rej_poczta():
        wiadomosci = WiadomoscEmail.query.order_by(WiadomoscEmail.id.desc()).limit(50).all()
        return render_template("poczta.html", wiadomosci=wiadomosci)

    @app.errorhandler(403)
    def brak_dostepu(e):
        return render_template("blad.html", kod=403,
                               opis="Nie masz dostępu do tej strony."), 403

    @app.errorhandler(500)
    def blad_serwera(e):                                                      # UC05.0.E1
        db.session.rollback()
        return render_template("blad.html", kod=500,
                               opis="Chwilowy błąd systemu. Spróbuj ponownie za chwilę.",
                               ponow=True), 500

    @app.errorhandler(404)
    def nie_znaleziono(e):
        return render_template("blad.html", kod=404,
                               opis="Nie znaleziono strony."), 404

    with app.app_context():
        db.create_all()
    return app


if __name__ == "__main__":
    create_app().run(debug=True)
