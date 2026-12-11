"""Plan powiadomień na telefonie (usługa: utils/powiadomienia_telefonu.py). Termin z osi przyszłości
przypomina na progu, dzień przed i w dniu terminu, a po terminie co 3 dni przez miesiąc; przypomnienie
z dzwonka bez daty (magazyn, licznik, kopia…) — raz, od pierwszego zobaczenia, a po terminie tym samym
rytmem. Drzemka z dzwonka ucisza do swojego dnia. Chwile jednego auta z jednego dnia idą razem."""

import json
import sqlite3
from datetime import date, datetime, time, timedelta
from typing import Any

from .os_przyszlosci import os_przyszlosci
from .pojazd import pobierz_pojazdy
from .polaczenie import polacz_baze
from .powiadomienia import klucz_powiadomienia, pobierz_powiadomienia
from .ustawienia import (
    czy_powiadomienia_telefonu, pobierz_godzine_powiadomien, pobierz_prog_dni, pobierz_rodzaje_powiadomien,
    pobierz_ustawienie, zapisz_ustawienie,
)

KLUCZ_KOTWIC_POWIADOMIEN = "powiadomienia_telefonu_kotwice"
KLUCZ_PODPISU_POWIADOMIEN = "powiadomienia_telefonu_podpis"
KLUCZ_ZGODY_POWIADOMIEN = "powiadomienia_telefonu_zapytano"

HORYZONT_POWIADOMIEN_DNI = 365
CO_ILE_DNI_PO_TERMINIE = 3
DNI_PRZYPOMINANIA_PO_TERMINIE = 30
# Próg bliżej niż tyle dni przed terminem nie ma osobnego powiadomienia — „dzień przed” stoi tuż za nim.
NAJBLIZSZY_OSOBNY_PROG = 3
# Android trzyma ograniczoną liczbę alarmów aplikacji; plan zaczyna się od najbliższych.
MAKS_POWIADOMIEN_TELEFONU = 100

# Rodzaj pozycji osi / typ powiadomienia z dzwonka → rodzaj z RODZAJE_POWIADOMIEN_TELEFONU.
RODZAJE_POZYCJI_OSI = {
    "dokument": "dokumenty", "skarbiec": "dokumenty", "gwarancja_naprawy": "dokumenty", "gwarancja_km": "dokumenty",
    "podzespol": "serwis", "opony": "serwis", "opony_wiek": "serwis", "opony_bieznik": "serwis",
    "cykliczny": "platnosci", "rata": "platnosci", "do_zrobienia": "platnosci",
}
RODZAJE_TYPOW_DZWONKA = {
    "dokument": "dokumenty", "gwarancja": "dokumenty",
    "podzespol": "serwis", "magazyn": "serwis", "plyn": "serwis", "opony": "serwis",
    "cykliczny": "platnosci", "do_zrobienia": "platnosci",
    "licznik": "dane", "szkice": "dane", "kopia": "dane", "ewidencja": "dane", "zdrowie": "dane",
}
# O urządzeniu, nie o aucie: dzwonek każdego auta ma tę samą pozycję — telefon mówi o niej raz.
TYPY_POWIADOMIEN_URZADZENIA = ("kopia",)
# Skończona gwarancja to nie sprawa do załatwienia (jak na osi przyszłości) — bez przypominania.
KLUCZE_BEZ_PRZYPOMINANIA_PO_TERMINIE = ("dokument:gwarancja", "dokument:gwarancja_km")


def rodzaj_powiadomienia(typ, typ_cykliczny=None) -> str:
    """Rodzaj powiadomienia z dzwonka; zmiana opon z wpisu cyklicznego to serwis."""
    if typ == "cykliczny" and typ_cykliczny == "opony":
        return "serwis"
    return RODZAJE_TYPOW_DZWONKA.get(typ, "serwis")


def klucz_dzwonka(klucz_osi) -> str:
    """Klucz pozycji osi w postaci z dzwonka i drzemek: „cykliczny:5:2027-01-10” → „cykliczny:5”,
    rata umowy „rata:7:13” → „cykliczny:7” (umowa to wpis cykliczny)."""
    czesci = str(klucz_osi or "").split(":")
    if czesci[0] == "cykliczny" and len(czesci) >= 3:
        return ":".join(czesci[:2])
    if czesci[0] == "rata" and len(czesci) >= 3:
        return f"cykliczny:{czesci[1]}"
    return str(klucz_osi or "")


def pierwszy_dzien_powiadomien(teraz, godzina) -> date:
    """Najbliższy dzień, którego godzina powiadomień jeszcze nie minęła."""
    dzis = teraz.date()
    return dzis if teraz < datetime.combine(dzis, time(godzina)) else dzis + timedelta(days=1)


def _dni_przed_terminem(termin, prog_dni):
    """Próg, dzień przed i dzień terminu, od najdalszego."""
    try:
        prog = max(0, int(prog_dni or 0))
    except (TypeError, ValueError):
        prog = 0
    dni = {1, 0} | ({prog} if prog >= NAJBLIZSZY_OSOBNY_PROG else set())
    return [termin - timedelta(days=d) for d in sorted(dni, reverse=True)]


def _dni_po_terminie(od):
    return [od + timedelta(days=d)
            for d in range(CO_ILE_DNI_PO_TERMINIE, DNI_PRZYPOMINANIA_PO_TERMINIE + 1, CO_ILE_DNI_PO_TERMINIE)]


def _drzemki(auto_id, dzis):
    """{klucz: dzień, w którym drzemka się kończy} — do tego dnia (bez niego) cisza."""
    with polacz_baze() as conn:
        try:
            wiersze = conn.execute(
                "SELECT klucz, do_dnia FROM wyciszone_powiadomienia WHERE auto_id=? AND do_dnia > ?",
                (auto_id, dzis.isoformat())).fetchall()
        except sqlite3.OperationalError:
            return {}
    wynik = {}
    for klucz, do_dnia in wiersze:
        try:
            wynik[klucz] = date.fromisoformat(str(do_dnia)[:10])
        except ValueError:
            continue
    return wynik


def _kotwice():
    """{„<auto>|<klucz>”: dzień pierwszego powiadomienia} przypomnień bez daty."""
    try:
        zapisane = json.loads(pobierz_ustawienie(KLUCZ_KOTWIC_POWIADOMIEN, "") or "{}")
    except (TypeError, ValueError):
        return {}
    return zapisane if isinstance(zapisane, dict) else {}


def _dzien(tekst):
    try:
        return date.fromisoformat(str(tekst))
    except (TypeError, ValueError):
        return None


def _zapisz_kotwice(kotwice, poprzednie):
    if kotwice != poprzednie:
        zapisz_ustawienie(KLUCZ_KOTWIC_POWIADOMIEN, json.dumps(kotwice, sort_keys=True))


def _pozycja_terminu(p, klucz, dzien):
    return {
        "klucz": klucz, "rodzaj": RODZAJE_POZYCJI_OSI[p["rodzaj"]], "tytul": str(p["tytul"] or ""),
        "termin": p["data"], "dni": (p["data"] - dzien).days, "prognoza": bool(p["prognoza"]),
        "najpozniej": bool(p["najpozniej"]), "platnosc": p["platnosc"], "opis": None,
        "po_terminie": p["data"] < dzien,
    }


def _pozycja_przypomnienia(w, klucz, rodzaj):
    return {
        "klucz": klucz, "rodzaj": rodzaj, "tytul": str(w.get("tytul") or ""), "termin": None, "dni": None,
        "prognoza": False, "najpozniej": False, "platnosc": None, "opis": str(w.get("opis") or ""),
        "po_terminie": w.get("status") == "przeterminowane",
    }


def _waga_pozycji(p):
    return (not p["po_terminie"], p["dni"] if p["dni"] is not None else 10 ** 6, p["tytul"])


def plan_powiadomien_telefonu(teraz=None) -> list[dict[str, Any]]:
    """Chwile powiadomień od najbliższej (najwyżej MAKS_POWIADOMIEN_TELEFONU): auto_id i nazwa (None —
    o urządzeniu), dzien, kiedy (godzina z Ustawień) i pozycje od najpilniejszej: klucz, rodzaj, tytul,
    termin, dni (od dnia chwili do terminu, po terminie ujemne), prognoza, najpozniej, platnosc,
    opis (przypomnienie bez daty) i po_terminie. Wyłączone powiadomienia — pusta lista."""
    teraz = teraz or datetime.now()
    poprzednie = _kotwice()
    rodzaje = pobierz_rodzaje_powiadomien() if czy_powiadomienia_telefonu() else set()
    if not rodzaje:
        _zapisz_kotwice({}, poprzednie)
        return []
    godzina, dzis = pobierz_godzine_powiadomien(), teraz.date()
    pierwszy, prog_domyslny = pierwszy_dzien_powiadomien(teraz, godzina), pobierz_prog_dni()
    kotwice, chwile = {}, {}

    def dodaj(auto_id, nazwa, dzien, pozycja, drzemka=None):
        kiedy = datetime.combine(dzien, time(godzina))
        if kiedy <= teraz or (drzemka and dzien < drzemka):
            return
        chwila = chwile.setdefault((auto_id, dzien), {"auto_id": auto_id, "nazwa": nazwa, "dzien": dzien,
                                                      "kiedy": kiedy, "pozycje": []})
        if all(p["klucz"] != pozycja["klucz"] for p in chwila["pozycje"]):
            chwila["pozycje"].append(pozycja)

    for auto_id, nazwa in pobierz_pojazdy():
        drzemki, z_data, zalegle = _drzemki(auto_id, dzis), set(), {}
        for p in os_przyszlosci(auto_id, dni=HORYZONT_POWIADOMIEN_DNI, dzis=dzis)["pozycje"]:
            if p["zakladana"] or p["sugestia"] or p["data"] is None or p["rodzaj"] not in RODZAJE_POZYCJI_OSI:
                continue
            klucz = klucz_dzwonka(p["klucz"])
            z_data.add(klucz)
            if RODZAJE_POZYCJI_OSI[p["rodzaj"]] not in rodzaje:
                continue
            if p["zalegla"]:
                # Seria z kilkoma zaległymi wystąpieniami przypomina od ostatniego.
                if klucz not in zalegle or p["data"] > zalegle[klucz]["data"]:
                    zalegle[klucz] = p
                continue
            for dzien in _dni_przed_terminem(p["data"], p["prog_dni"] or prog_domyslny):
                dodaj(auto_id, nazwa, dzien, _pozycja_terminu(p, klucz, dzien), drzemki.get(klucz))
        for klucz, p in zalegle.items():
            for dzien in _dni_po_terminie(p["data"]):
                dodaj(auto_id, nazwa, dzien, _pozycja_terminu(p, klucz, dzien), drzemki.get(klucz))

        for w in pobierz_powiadomienia(auto_id):
            klucz = klucz_powiadomienia(w)
            rodzaj = rodzaj_powiadomienia(w.get("typ"), w.get("typ_cykliczny"))
            po_terminie = w.get("status") == "przeterminowane"
            if (klucz in z_data or rodzaj not in rodzaje
                    or (po_terminie and klucz in KLUCZE_BEZ_PRZYPOMINANIA_PO_TERMINIE)):
                continue
            urzadzenie = w.get("typ") in TYPY_POWIADOMIEN_URZADZENIA
            klucz_kotwicy = f"{0 if urzadzenie else auto_id}|{klucz}"
            if klucz_kotwicy in kotwice:
                continue
            kotwica = _dzien(poprzednie.get(klucz_kotwicy)) or pierwszy
            kotwice[klucz_kotwicy] = kotwica.isoformat()
            for dzien in [kotwica] + (_dni_po_terminie(kotwica) if po_terminie else []):
                dodaj(None if urzadzenie else auto_id, None if urzadzenie else nazwa, dzien,
                      _pozycja_przypomnienia(w, klucz, rodzaj))

    _zapisz_kotwice(kotwice, poprzednie)
    wynik = sorted(chwile.values(), key=lambda c: (c["kiedy"], c["auto_id"] or 0))[:MAKS_POWIADOMIEN_TELEFONU]
    for chwila in wynik:
        chwila["pozycje"].sort(key=_waga_pozycji)
    return wynik


def pobierz_podpis_powiadomien() -> str:
    """Odcisk ostatnio zaplanowanego planu — ten sam plan nie idzie do telefonu drugi raz."""
    return str(pobierz_ustawienie(KLUCZ_PODPISU_POWIADOMIEN, "") or "")


def zapisz_podpis_powiadomien(podpis):
    zapisz_ustawienie(KLUCZ_PODPISU_POWIADOMIEN, str(podpis or ""))


def czy_zapytano_o_powiadomienia() -> bool:
    return (pobierz_ustawienie(KLUCZ_ZGODY_POWIADOMIEN, "0") or "0") == "1"


def zapisz_zapytano_o_powiadomienia():
    zapisz_ustawienie(KLUCZ_ZGODY_POWIADOMIEN, "1")


__all__ = [
    "CO_ILE_DNI_PO_TERMINIE",
    "DNI_PRZYPOMINANIA_PO_TERMINIE",
    "HORYZONT_POWIADOMIEN_DNI",
    "KLUCZE_BEZ_PRZYPOMINANIA_PO_TERMINIE",
    "KLUCZ_KOTWIC_POWIADOMIEN",
    "KLUCZ_PODPISU_POWIADOMIEN",
    "KLUCZ_ZGODY_POWIADOMIEN",
    "MAKS_POWIADOMIEN_TELEFONU",
    "NAJBLIZSZY_OSOBNY_PROG",
    "RODZAJE_POZYCJI_OSI",
    "RODZAJE_TYPOW_DZWONKA",
    "TYPY_POWIADOMIEN_URZADZENIA",
    "czy_zapytano_o_powiadomienia",
    "klucz_dzwonka",
    "pierwszy_dzien_powiadomien",
    "plan_powiadomien_telefonu",
    "pobierz_podpis_powiadomien",
    "rodzaj_powiadomienia",
    "zapisz_podpis_powiadomien",
    "zapisz_zapytano_o_powiadomienia",
]
