"""Dziennik błędów poza kartą w Ustawieniach: wysyłka logu (wspólna dla karty i banera)
i baner po awarii na kokpicie (T-14) — kiedy i na którym ekranie, „Wyślij log” od razu."""

from datetime import datetime

import flet as ft

import db
import log

from .stale import KOLOR_STATUS, RADIUS, SPACING
from .typografia import podpis, wartosc
from .zgodnosc import wersja_fleta
from .dialogi import pokaz_komunikat, przejdz
from .kopie import moment_kopii
from .nawigacja import EKRAN_ZAKLADKI, EKRANY_WG_ID, EKRANY_WG_SEGMENTU


# Trasy spoza spisu EKRANY (formularze, podglądy) → nazwa na banerze. Każdą trasę routera
# zna spis albo ta lista (tests/test_raport_po_awarii.py).
EKRANY_SPOZA_SPISU = {
    "auto": "Formularz pojazdu",
    "historia": "Historia podzespołu",
    "tankowanie": "Formularz tankowania",
    "inne": "Formularz kosztu",
    "wpis": "Wpis serwisowy",
    "interwal": "Interwał podzespołu",
    "zadanie": "Formularz podzespołu",
    "paragon": "Paragon na później",
    "wykres": "Wykres",
    "dolacz": "Dołączanie do pojazdu",
    "licencje": "Licencje",
}


def ekran_awarii(awaria):
    """Nazwa ekranu z okruszka w znaczniku awarii: po trasie, na „/” po zakładce — albo None."""
    trasa = awaria.get("trasa")
    segmenty = [s for s in str(trasa or "").split("/") if s]
    if segmenty:
        ekran_id = EKRANY_WG_SEGMENTU.get(segmenty[0])
        return EKRANY_WG_ID[ekran_id]["tytul"] if ekran_id else EKRANY_SPOZA_SPISU.get(segmenty[0])
    if trasa != "/":
        return None
    try:
        numer, podzakladka = (int(x) for x in str(awaria.get("zakladka")).split("/"))
    except ValueError:
        return "Ekran główny"
    ekran_id = EKRAN_ZAKLADKI.get((numer, podzakladka)) or EKRAN_ZAKLADKI.get((numer, 0))
    return EKRANY_WG_ID[ekran_id]["tytul"] if ekran_id else "Ekran główny"


def kiedy_i_gdzie(awaria):
    """„Wczoraj, 21:14 · Tankowania”, przy kilku: „3 razy, ostatnio wczoraj, 21:14 · …”."""
    try:
        kiedy = moment_kopii(datetime.strptime(awaria["czas"], log.FORMAT_CZASU))
    except (KeyError, TypeError, ValueError):
        kiedy = "niedawno"
    liczba = awaria.get("liczba") or 1
    tekst = (f"{db.liczba_z_odmiana(liczba, 'raz', 'razy', 'razy')}, ostatnio {kiedy}" if liczba > 1
             else kiedy[:1].upper() + kiedy[1:])
    ekran = ekran_awarii(awaria)
    return f"{tekst} · {ekran}" if ekran else tekst


def naglowek_logu(page: ft.Page):
    """Nagłówek wysyłanego pliku: wersje, platforma, schemat, liczba pojazdów i awaria, o którą
    prosi baner — to, o co przy każdym zgłoszeniu i tak trzeba dopytać."""
    dane = {
        "Wersja aplikacji": db.WERSJA_APLIKACJI,
        "Flet": wersja_fleta(),
        "Platforma": str(getattr(page, "platform", "?")),
    }
    try:
        dane["Wersja schematu"] = str(db.pobierz_ustawienie("schema_version", "?"))
        dane["Pojazdy"] = str(len(db.pobierz_pojazdy(tylko_aktywne=False) or []))
    except Exception:
        log.polkniety("odczyt danych do nagłówka logu")

    awaria = log.awaria_do_zgloszenia()
    if awaria:
        gdzie = awaria.get("trasa")
        if gdzie == "/" and awaria.get("zakladka"):
            gdzie = f"/ (zakładka {awaria['zakladka']})"
        dane["Awaria"] = " · ".join(str(x) for x in (
            awaria.get("czas"), f"{awaria.get('liczba') or 1}×", gdzie, awaria.get("wyjatek"), awaria.get("wpis"),
        ) if x)
    return dane


async def wyslij_log(page: ft.Page):
    """„Wyślij log” z karty w Ustawieniach i z banera: nagłówek plus cały log przez
    `page.zapisz_bajty_pliku` (telefon — „Udostępnij”, komputer — zapis). Plik, który
    dotarł, zamyka prośbę o log. True, gdy dotarł."""
    zapisywacz = getattr(page, "zapisz_bajty_pliku", None)
    if zapisywacz is None:
        pokaz_komunikat(page, "Zapis pliku jest niedostępny w tej wersji aplikacji.", KOLOR_STATUS["error"])
        return False

    try:
        raport = log.zbierz_raport(naglowek_logu(page))
    except Exception as ex:
        log.blad("nie udało się zebrać raportu z logu")
        pokaz_komunikat(page, f"Nie udało się przygotować logu: {ex}", KOLOR_STATUS["error"])
        return False

    if not await zapisywacz(log.nazwa_pliku_raportu(), raport.encode("utf-8")):
        return False
    log.potwierdz_awarie(wyslano=True)
    return True


def baner_awarii(page: ft.Page, awaria):
    """„Ostatnio coś poszło nie tak” nad kafelkami kokpitu: kiedy i na którym ekranie,
    „Wyślij log” od razu do „Udostępnij”. Wysłany plik albo × chowają baner na stałe;
    dotknięcie prowadzi do Dziennika błędów w Ustawieniach."""
    kolor = KOLOR_STATUS["warning"]
    baner = ft.Container(
        padding=ft.Padding(SPACING["md"], SPACING["sm"], SPACING["xs"], SPACING["sm"]),
        border_radius=RADIUS["lg"], bgcolor=ft.Colors.with_opacity(0.10, kolor),
        ink=True, tooltip="Dziennik błędów w Ustawieniach",
        on_click=lambda e: przejdz(page, "/ustawienia"),
    )

    def schowaj():
        baner.visible = False
        try:
            baner.update()
        except Exception:
            log.polkniety("schowanie banera po awarii")

    async def wyslij(e):
        if await wyslij_log(page):
            schowaj()

    def zamknij(e):
        log.potwierdz_awarie()
        schowaj()

    baner.content = ft.Row([
        ft.Icon(ft.Icons.BUG_REPORT, size=22, color=kolor),
        ft.Column([
            wartosc("Ostatnio coś poszło nie tak"),
            podpis(kiedy_i_gdzie(awaria)),
            podpis("Log pokaże przyczynę — bez VIN-ów, polis i kwot."),
            ft.FilledTonalButton("Wyślij log", icon=ft.Icons.SHARE, on_click=wyslij),
        ], spacing=SPACING["xs"], tight=True, expand=True),
        ft.IconButton(icon=ft.Icons.CLOSE, tooltip="Zamknij bez wysyłania", on_click=zamknij),
    ], spacing=SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.START)
    return baner


__all__ = [
    "EKRANY_SPOZA_SPISU",
    "baner_awarii",
    "ekran_awarii",
    "kiedy_i_gdzie",
    "naglowek_logu",
    "wyslij_log",
]
