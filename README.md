# Przychodnia – rejestracja online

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

## Testy

```bash
python -m pytest -v tests              # wszystkie testy (37)
python -m pytest -v tests/test_fr.py   # testy wymagań FR-01, FR-05, FR-07 (T1–T9)
```

Test obciążeniowy (NFR-01), przy działającej aplikacji:

```bash
pip install locust
locust -f locustfile.py --host http://127.0.0.1:5000 --headless -u 50 -r 5 -t 2m --csv wyniki
```

## Stan realizacji (przypadki użycia z planu projektu)

| UC   | Nazwa                          | Status           |
|------|--------------------------------|------------------|
| UC01 | Załóż konto                    | gotowe           |
| UC02 | Sprawdź wolne terminy          | gotowe           |
| UC03 | Zarezerwuj wizytę              | gotowe           |
| UC04 | Odwołaj wizytę                 | gotowe (pacjent) |
| UC05 | Przeglądaj moje wizyty         | gotowe           |
| UC06 | Zarządzaj grafikiem lekarza    | planowane (grafik na razie z `seed.py`) |
| UC07 | Zarejestruj pacjenta na wizytę | planowane        |
| UC08 | Wyświetl wizyty na dzień       | gotowe           |

E-maile z potwierdzeniem i przypomnieniem (FR-13) – planowane.

## Dokumentacja

Sprawozdania z kolejnych zajęć (PDF) i kody diagramów są w folderze
[`dokumentacja/`](dokumentacja/), opis plików w [`dokumentacja/README.md`](dokumentacja/README.md):

1. Plan projektu – wymagania i przypadki użycia
2. Model domeny i fragment implementacji
3. Diagram sekwencji i opis implementacji
4. Testy wymagań funkcjonalnych

## Struktura

```text
przychodnia/
├── app.py            widoki (adresy stron), logowanie i role
├── logika.py         logika przypadków użycia: terminy, rezerwacja, odwołanie, PESEL, hasło
├── models.py         klasy z modelu domeny (SQLAlchemy)
├── czas.py           aktualny czas w strefie Europe/Warsaw
├── seed.py           dane testowe
├── locustfile.py     test obciążeniowy (NFR-01)
├── requirements.txt  potrzebne biblioteki
├── templates/        strony HTML (Jinja2)
├── static/           styl CSS
├── tests/            testy automatyczne (pytest)
└── dokumentacja/     sprawozdania PDF i kody diagramów
```
