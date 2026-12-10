"""Pierwsze uruchomienie (N-17): zapis auta z trzech kroków i karta „Co dalej” na kokpicie."""

from datetime import datetime
from typing import Any

from date import na_iso

from .polaczenie import polacz_baze
from .ustawienia import pobierz_ustawienie, usun_ustawienie, zapisz_ustawienie
from .kopie import stan_kopii_zapasowej
from .rejestry import dodaj_domyslne_zadania

# Źródło odczytu licznika — to samo co korekta z formularza pojazdu.
ZRODLO_ODCZYTU_POJAZDU = "pojazd"

# Auto, któremu kokpit pokazuje kartę „Co dalej”; brak klucza = karta schowana.
KLUCZ_CO_DALEJ = "co_dalej_pojazd"

KROKI_CO_DALEJ = ("tankowanie", "kopia", "domownik", "dane")

# „Pełne dane auta” — wystarczy jedno z tych pól (VIN wypełnia inne, więc ich tu nie ma).
POLA_PELNYCH_DANYCH = ("olej_typ", "rozmiar_opon", "akumulator", "ubezpieczyciel", "nr_polisy")


def nazwa_pojazdu_zajeta(nazwa, auto_id=None) -> bool:
    """Nazwa auta jest UNIQUE — zajmują ją też auta sprzedane."""
    with polacz_baze(zmienia_dane=False) as conn:
        return conn.execute("SELECT 1 FROM samochody WHERE LOWER(nazwa)=LOWER(?) AND id<>?",
                            (str(nazwa or "").strip(), auto_id or 0)).fetchone() is not None


def dodaj_pojazd(dane, przebieg_km=None, podzespoly=()) -> int:
    """Nowe auto ze słownika kolumn `samochody`; licznik > 0 to odczyt z dzisiaj, potem
    podzespoły na start (nazwa, miesiące, opony). Zwraca id auta."""
    kolumny = list(dane)
    with polacz_baze() as conn:
        auto_id = conn.execute(
            f"INSERT INTO samochody ({', '.join(kolumny)}) VALUES ({', '.join('?' for _ in kolumny)})",
            tuple(dane[k] for k in kolumny),
        ).lastrowid
        if przebieg_km and przebieg_km > 0:
            dzis = datetime.now().strftime("%d.%m.%Y")
            conn.execute(
                "INSERT INTO odczyty_przebiegu (auto_id, data, data_iso, przebieg, zrodlo) VALUES (?, ?, ?, ?, ?)",
                (auto_id, dzis, na_iso(dzis), int(przebieg_km), ZRODLO_ODCZYTU_POJAZDU),
            )
    dodaj_domyslne_zadania(auto_id, list(podzespoly))
    return auto_id


def zacznij_co_dalej(auto_id):
    zapisz_ustawienie(KLUCZ_CO_DALEJ, str(int(auto_id)))


def zamknij_co_dalej():
    usun_ustawienie(KLUCZ_CO_DALEJ)


def auto_co_dalej() -> int | None:
    tekst = str(pobierz_ustawienie(KLUCZ_CO_DALEJ, "") or "").strip()
    return int(tekst) if tekst.isdigit() else None


def kroki_co_dalej(auto_id) -> list[dict[str, Any]] | None:
    """Kroki karty ({"klucz", "zrobione"} w kolejności `KROKI_CO_DALEJ`) albo None: karta
    zamknięta, inne auto, auto usunięte albo wszystko zrobione — wtedy klucz znika na stałe."""
    if not auto_id or auto_co_dalej() != auto_id:
        return None
    with polacz_baze(zmienia_dane=False) as conn:
        auto = conn.execute(f"SELECT wspolny_pojazd_id, {', '.join(POLA_PELNYCH_DANYCH)} FROM samochody WHERE id=?",
                            (auto_id,)).fetchone()
        tankowania = conn.execute("SELECT COUNT(*) FROM tankowania WHERE auto_id=?", (auto_id,)).fetchone()[0]
    if auto is None:
        zamknij_co_dalej()
        return None
    zrobione = {
        "tankowanie": tankowania > 0,
        "kopia": stan_kopii_zapasowej()["ostatnia_reczna"] is not None,
        "domownik": bool(auto[0]),
        "dane": any(str(pole or "").strip() for pole in auto[1:]),
    }
    if all(zrobione.values()):
        zamknij_co_dalej()
        return None
    return [{"klucz": klucz, "zrobione": zrobione[klucz]} for klucz in KROKI_CO_DALEJ]


__all__ = [
    "KLUCZ_CO_DALEJ",
    "KROKI_CO_DALEJ",
    "POLA_PELNYCH_DANYCH",
    "ZRODLO_ODCZYTU_POJAZDU",
    "auto_co_dalej",
    "dodaj_pojazd",
    "kroki_co_dalej",
    "nazwa_pojazdu_zajeta",
    "zacznij_co_dalej",
    "zamknij_co_dalej",
]
