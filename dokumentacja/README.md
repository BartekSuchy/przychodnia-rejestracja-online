# Dokumentacja projektu

Sprawozdania z kolejnych zajęć z inżynierii oprogramowania do projektu
**Przychodnia – rejestracja online**, w kolejności powstawania.

| Plik | Zajęcia | Zawartość |
|------|---------|-----------|
| [1_plan_projektu.pdf](1_plan_projektu.pdf) | 2–3 | Cel i zakres, user stories, wymagania FR i NFR, kryteria akceptacji, aktorzy, diagram przypadków użycia, opisy UC01–UC08 |
| [2_model_domeny_i_implementacja.pdf](2_model_domeny_i_implementacja.pdf) | 4–5 | Pojęcia domenowe, diagram klas, atrybuty i krotności, reguły R1–R8, zgodność z UC, fragment implementacji |
| [3_diagram_sekwencji_i_opis_implementacji.pdf](3_diagram_sekwencji_i_opis_implementacji.pdf) | 6–7 | Diagram sekwencji UC03, architektura, organizacja kodu, decyzje implementacyjne, diagram stanów wizyty |
| [4_testy_wymagan_funkcjonalnych.pdf](4_testy_wymagan_funkcjonalnych.pdf) | 8 | Testy FR-01, FR-05, FR-07: tabela testów, wyniki testów automatycznych, test manualny ze zrzutami |
| 5_github_actions.pdf | 9 | Repozytorium na GitHubie, workflow GitHub Actions uruchamiający testy, wyjaśnienie konfiguracji, zrzuty z zakładki Actions |

## Diagramy (`diagramy/`)

Kody źródłowe diagramów. Pliki `.puml` można wkleić na
[plantuml.com](https://www.plantuml.com/plantuml/uml/), plik `.dbml` na [dbdiagram.io](https://dbdiagram.io).

| Plik | Diagram |
|------|---------|
| `diagram_klas.puml` | Diagram klas (model domeny) |
| `diagram_bazy_danych.puml`, `diagram_bazy_danych.dbml` | Diagram bazy danych |
| `sekwencja_uc03.puml` | Diagram sekwencji UC03 – Zarezerwuj wizytę |
| `stany_wizyty.puml` | Diagram stanów wizyty |
