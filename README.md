# Przychodnia – rejestracja online

[![Testy](https://github.com/BartekSuchy/przychodnia-rejestracja-online/actions/workflows/testy.yml/badge.svg)](https://github.com/BartekSuchy/przychodnia-rejestracja-online/actions/workflows/testy.yml)

Projekt z inżynierii oprogramowania (3. rok informatyki). Aplikacja webowa, w której
pacjent sam sprawdza wolne terminy lekarzy, rezerwuje i odwołuje wizyty, a lekarz widzi
listę pacjentów na dany dzień.

**Technologie:** Python, Flask, Flask-SQLAlchemy, Flask-Login, SQLite, Jinja2, pytest.

## Uruchomienie

Na własnym komputerze (Windows):

```bash
python -m venv venv
venv\Scripts\activate          # Linux/macOS: source venv/bin/activate
pip install -r requirements.txt
python seed.py                 # tworzy bazę z danymi testowymi
python app.py                  # start: http://127.0.0.1:5000
```

W GitHub Codespaces (bez instalowania niczego): zielony przycisk **Code** → **Codespaces** →
**Create codespace on main**, a potem w terminalu:

```bash
pip install -r requirements.txt
python seed.py
python app.py
```

i **Otwórz w przeglądarce** przy porcie 5000.

## Konta testowe

| Rola          | E-mail                       | Hasło          |
|---------------|------------------------------|----------------|
| Pacjent       | jan@test.pl                  | pacjent123     |
| Lekarz        | anna.nowak@przychodnia.pl    | lekarz123      |
| Rejestratorka | rejestracja@przychodnia.pl   | rejestracja123 |

Po zmianie wersji projektu uruchom `python seed.py` jeszcze raz – tworzy bazę od nowa.

## Testy

```bash
python -m pytest -v tests              # wszystkie testy (57)
python -m pytest -v tests/test_fr.py   # testy wymagań FR-01, FR-05, FR-07 (T1–T9)
```

Test obciążeniowy (NFR-01), przy działającej aplikacji:

```bash
pip install locust
locust -f locustfile.py --host http://127.0.0.1:5000 --headless -u 50 -r 5 -t 2m --csv wyniki
```

### Automatyczne testy na GitHubie (GitHub Actions)

Plik [`.github/workflows/testy.yml`](.github/workflows/testy.yml) sprawia, że po każdym
`git push` i każdym pull requeście GitHub sam instaluje Pythona 3.12 i biblioteki
z `requirements.txt`, a potem uruchamia `pytest -v`. Wynik widać w zakładce **Actions**
repozytorium i na znaczku na górze tego pliku.

## E-maile (FR-13)

Domyślnie e-maile są **wypisywane w terminalu** i widoczne u rejestratorki na stronie **Poczta** –
nic nie trzeba konfigurować. Prawdziwą wysyłkę (np. przez Mailtrap) włączają zmienne środowiskowe:

```bash
MAIL_TRYB=smtp MAIL_SERVER=sandbox.smtp.mailtrap.io MAIL_PORT=587 \
MAIL_USER=... MAIL_PASSWORD=... python app.py
```

Przypomnienia 24 h przed wizytą i ponawianie niewysłanych wiadomości uruchamiają się same
(najwyżej co 5 minut, przy korzystaniu z aplikacji). Można je też wywołać ręcznie:
`flask --app app:create_app przypomnienia`.

## Stan realizacji (przypadki użycia z planu projektu)

| UC   | Nazwa                          | Status |
|------|--------------------------------|--------|
| UC01 | Załóż konto                    | gotowe |
| UC02 | Sprawdź wolne terminy          | gotowe (także po specjalizacji) |
| UC03 | Zarezerwuj wizytę              | gotowe (z e-mailem z potwierdzeniem) |
| UC04 | Odwołaj wizytę                 | gotowe (pacjent i rejestratorka) |
| UC05 | Przeglądaj moje wizyty         | gotowe |
| UC06 | Zarządzaj grafikiem lekarza    | gotowe |
| UC07 | Zarejestruj pacjenta na wizytę | gotowe (z zakładaniem konta) |
| UC08 | Wyświetl wizyty na dzień       | gotowe |

Wszystkie wymagania funkcjonalne FR-01–FR-13 są zrealizowane.

## Dokumentacja

Sprawozdania z kolejnych zajęć (PDF) i kody diagramów są w folderze
[`dokumentacja/`](dokumentacja/), opis plików w [`dokumentacja/README.md`](dokumentacja/README.md):

1. Plan projektu – wymagania i przypadki użycia
2. Model domeny i fragment implementacji
3. Diagram sekwencji i opis implementacji
4. Testy wymagań funkcjonalnych
5. Repozytorium i automatyczne testy (GitHub Actions)

## Struktura

```text
przychodnia/
├── app.py            widoki (adresy stron), logowanie i role
├── logika.py         logika przypadków użycia: terminy, rezerwacja, odwołanie, grafik, pacjenci
├── models.py         klasy z modelu domeny (SQLAlchemy)
├── poczta.py         e-maile: potwierdzenia, przypomnienia, kolejka
├── czas.py           aktualny czas w strefie Europe/Warsaw
├── seed.py           dane testowe
├── locustfile.py     test obciążeniowy (NFR-01)
├── requirements.txt  potrzebne biblioteki
├── templates/        strony HTML (Jinja2)
├── static/           styl CSS
├── tests/            testy automatyczne (pytest)
├── .github/workflows/testy.yml  automatyczne testy w GitHub Actions
└── dokumentacja/     sprawozdania PDF i kody diagramów
```
