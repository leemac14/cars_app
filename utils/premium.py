"""Premium w interfejsie: usługa płatności Sklepu Play (rozszerzenia/flet_platnosci), sprawdzenie
zakupu przy starcie, zakup, przywracanie i przejście na ekran Premium z kłódki."""

import json

import flet as ft

import db
import log

from .dialogi import odswiez_ekran, pokaz_komunikat, przejdz
from .stale import KOLOR_STATUS

try:  # lokalne rozszerzenie; w .venv na komputerze zwykle go nie ma — tam nie jest potrzebne
    from flet_platnosci import PlatnosciPlay
except ImportError:
    PlatnosciPlay = None


def _android(page: ft.Page) -> bool:
    return getattr(page, "platform", None) == ft.PagePlatform.ANDROID


def _usluga_platnosci(page: ft.Page):
    """Jedna usługa na stronę, tylko w wersji ze sklepu na Androidzie; None poza nią."""
    if PlatnosciPlay is None or not _android(page) or not db.wersja_sklepowa():
        return None
    usluga = getattr(page, "_platnosci_play", None)
    if usluga is None:
        usluga = PlatnosciPlay(on_zakup=lambda e: obsluz_zakup(page, e.data))
        page.services.append(usluga)
        page._platnosci_play = usluga
    return usluga


def platnosci_dostepne(page: ft.Page) -> bool:
    """Czy na tym telefonie da się kupić Premium (wersja ze sklepu, Android, rozszerzenie)."""
    return _usluga_platnosci(page) is not None


def obsluz_zakup(page: ft.Page, dane):
    """Zdarzenie zakupu ze Sklepu Play (JSON: produkt, stan, komunikat)."""
    try:
        zakup = json.loads(dane) if isinstance(dane, str) else dict(dane or {})
    except (TypeError, ValueError):
        log.polkniety("odczyt zdarzenia zakupu")
        return
    if zakup.get("produkt") not in ("", db.PRODUKT_PREMIUM):
        return
    stan = zakup.get("stan")
    log.zapisz(f"Zakup Premium: {stan}")
    if stan in ("kupione", "przywrocone"):
        if db.zapisz_premium(True):
            pokaz_komunikat(page, "Dziękuję! Premium działa — reklamy znikają.")
            odswiez_ekran(page)
    elif stan == "oczekuje":
        pokaz_komunikat(page, "Płatność czeka na potwierdzenie. Premium włączy się samo, gdy Sklep Play "
                              "ją przyjmie.", KOLOR_STATUS["info"])
    elif stan == "blad":
        log.zapisz(f"Błąd zakupu Premium: {zakup.get('komunikat') or 'bez opisu'}")
        pokaz_komunikat(page, "Zakup się nie udał. Sprawdź internet i konto Google w Sklepie Play.",
                        KOLOR_STATUS["error"])


async def sprawdz_zakup(page: ft.Page):
    """True/False według Sklepu Play; None, gdy nie da się zapytać (bez sieci, inna wersja)."""
    usluga = _usluga_platnosci(page)
    if usluga is None:
        return None
    try:
        wynik = await usluga.posiadane()
    except Exception:
        log.polkniety("odczyt zakupów ze Sklepu Play")
        return None
    if not wynik.get("ok"):
        log.zapisz(f"Sklep Play nie podał zakupów: {wynik.get('blad') or 'bez opisu'}")
        return None
    return db.PRODUKT_PREMIUM in (wynik.get("produkty") or [])


async def sprawdz_premium_po_starcie(page: ft.Page):
    """Przy każdym starcie rozstrzyga Sklep Play: zakup (także na nowym telefonie) włącza
    Premium, zwrot pieniędzy je wyłącza; bez sieci zostaje zapamiętany stan."""
    wynik = await sprawdz_zakup(page)
    if wynik is not None and db.zapisz_premium(wynik):
        log.zapisz(f"Premium po sprawdzeniu w Sklepie Play: {'tak' if wynik else 'nie'}")
        odswiez_ekran(page)


async def cena_premium(page: ft.Page) -> str:
    """Cena w walucie konta Google (np. „24,99 zł”); pusty napis, gdy sklep jej nie podał."""
    usluga = _usluga_platnosci(page)
    if usluga is None:
        return ""
    try:
        wynik = await usluga.produkty([db.PRODUKT_PREMIUM])
    except Exception:
        log.polkniety("cena Premium ze Sklepu Play")
        return ""
    for produkt in wynik.get("produkty") or []:
        if produkt.get("id") == db.PRODUKT_PREMIUM:
            return str(produkt.get("cena") or "")
    log.zapisz(f"Sklep Play nie zna produktu „{db.PRODUKT_PREMIUM}”: {wynik.get('blad') or 'brak w Konsoli Play'}")
    return ""


async def kup_premium(page: ft.Page):
    """Okno zakupu Sklepu Play; wynik wraca zdarzeniem (obsluz_zakup)."""
    usluga = _usluga_platnosci(page)
    if usluga is None:
        pokaz_komunikat(page, "Zakup działa w wersji ze Sklepu Play.", KOLOR_STATUS["info"])
        return
    try:
        otwarte = await usluga.kup(db.PRODUKT_PREMIUM)
    except Exception:
        log.polkniety("rozpoczęcie zakupu Premium")
        otwarte = False
    if not otwarte:
        pokaz_komunikat(page, "Sklep Play nie otworzył okna zakupu. Sprawdź internet i spróbuj za chwilę.",
                        KOLOR_STATUS["warning"])


async def przywroc_premium(page: ft.Page):
    """„Przywróć zakup”: pyta Sklep Play o zakupy konta (nowy telefon, przeinstalowanie)."""
    if _usluga_platnosci(page) is None:
        pokaz_komunikat(page, "Przywracanie działa w wersji ze Sklepu Play.", KOLOR_STATUS["info"])
        return
    wynik = await sprawdz_zakup(page)
    if wynik is None:
        pokaz_komunikat(page, "Nie udało się połączyć ze Sklepem Play. Sprawdź internet.", KOLOR_STATUS["warning"])
        return
    zmiana = db.zapisz_premium(wynik)
    if wynik:
        pokaz_komunikat(page, "Premium przywrócone." if zmiana else "Premium jest już włączone.")
        if zmiana:
            odswiez_ekran(page)
    else:
        pokaz_komunikat(page, "To konto Google nie ma zakupu Premium. Zakup idzie za kontem, którym kupowałeś.",
                        KOLOR_STATUS["info"])


def pokaz_premium(page: ft.Page, powod=None):
    """Ekran Premium; `powod` (db.POWODY_PREMIUM) mówi, która kłódka na niego zaprowadziła."""
    przejdz(page, f"/premium/{powod}" if powod else "/premium")


__all__ = [
    "platnosci_dostepne",
    "obsluz_zakup",
    "sprawdz_zakup",
    "sprawdz_premium_po_starcie",
    "cena_premium",
    "kup_premium",
    "przywroc_premium",
    "pokaz_premium",
]
