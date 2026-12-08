"""Premium i reklamy: która to wersja aplikacji, czy kupiono Premium i co z tego wynika.

Wersja ze Sklepu Play (pakiet PAKIET_SKLEPU) bez Premium pokazuje baner reklamowy, prowadzi
jedno własne auto i nie zakłada współdzielenia. APK z WhatsAppa, komputer i testy mają
wszystko odblokowane. Kłódka dotyczy tylko NOWYCH rzeczy: nic, co już wpisane, nie znika."""

from pathlib import PurePath

from .stale import PAKIET_SKLEPU, PRZEDROSTEK_USTAWIEN_PREMIUM, STORAGE_PATH
from .polaczenie import polacz_baze
from .ustawienia import pobierz_ustawienie, zapisz_ustawienie
from .synchronizacja import ROLA_WLASCICIEL
from .pojazd import WARUNEK_AKTYWNE

KLUCZ_PREMIUM = PRZEDROSTEK_USTAWIEN_PREMIUM + "kupione"

# Po co kłódka — klucz w adresie /premium/<powod> i tytuł okna nad listą korzyści.
POWODY_PREMIUM = {
    "pojazd": "Drugi pojazd w Premium",
    "wspoldzielenie": "Udostępnianie auta w Premium",
}


def wersja_sklepowa() -> bool:
    """Instalacja ze Sklepu Play: na Androidzie katalog danych leży w folderze pakietu."""
    return PAKIET_SKLEPU in PurePath(STORAGE_PATH).parts


def czy_premium_kupione() -> bool:
    return pobierz_ustawienie(KLUCZ_PREMIUM, "") == "1"


def zapisz_premium(kupione: bool) -> bool:
    """Zapamiętuje stan zakupu; True, gdy się zmienił (ekran trzeba przerysować)."""
    zmiana = czy_premium_kupione() != bool(kupione)
    zapisz_ustawienie(KLUCZ_PREMIUM, "1" if kupione else "")
    return zmiana


def czy_odblokowane() -> bool:
    """Pełna wersja: poza Sklepem Play zawsze, w nim po zakupie Premium."""
    return not wersja_sklepowa() or czy_premium_kupione()


def czy_pokazywac_reklamy() -> bool:
    return wersja_sklepowa() and not czy_premium_kupione()


def liczba_wlasnych_pojazdow() -> int:
    """Aktywne auta założone na tym telefonie; dołączone kodem i sprzedane się nie liczą."""
    with polacz_baze(zmienia_dane=False) as conn:
        wiersz = conn.execute(
            f"SELECT COUNT(*) FROM samochody WHERE {WARUNEK_AKTYWNE} "
            "AND COALESCE(NULLIF(TRIM(rola_wspoldzielenia), ''), ?) = ?",
            (ROLA_WLASCICIEL, ROLA_WLASCICIEL),
        ).fetchone()
    return int(wiersz[0] or 0)


def wolno_dodac_pojazd() -> bool:
    """Pierwsze auto zawsze; drugie i kolejne własne — z Premium."""
    return czy_odblokowane() or liczba_wlasnych_pojazdow() == 0


def wolno_udostepnic_pojazd() -> bool:
    """Zakładanie współdzielenia; dołączanie kodem i już udostępnione auto działają zawsze."""
    return czy_odblokowane()


__all__ = [
    "KLUCZ_PREMIUM",
    "POWODY_PREMIUM",
    "wersja_sklepowa",
    "czy_premium_kupione",
    "zapisz_premium",
    "czy_odblokowane",
    "czy_pokazywac_reklamy",
    "liczba_wlasnych_pojazdow",
    "wolno_dodac_pojazd",
    "wolno_udostepnic_pojazd",
]
