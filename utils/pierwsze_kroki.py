"""Pierwsze uruchomienie (N-17): powitanie w pustym garażu z drzwiami do funkcji, które już
działają (kopia, kod zaproszenia, plik z innej aplikacji), i jednorazowa karta „Co dalej”
na kokpicie auta założonego w trzech krokach (views/pierwsze_auto_view.py)."""

import asyncio
import inspect
import os

import flet as ft

import db
import log

from .stale import FS, KOLOR_STATUS, RADIUS, SPACING
from .typografia import etykieta, podpis, wartosc
from .wyglad import powierzchnia
from .dialogi import odswiez_ekran, pokaz_komunikat, pokaz_ladowanie, przejdz, ukryj_ladowanie
from .start import logo_aplikacji
from .nawigacja import uruchom_akcje

TRASA_PIERWSZEGO_AUTA = "/auto/pierwsze"
KROKI_PIERWSZEGO_AUTA = ("Auto z VIN-u", "OC i przegląd", "Licznik")
ROZSZERZENIA_PLIKOW_INNYCH_APLIKACJI = ["csv", "txt", "tsv", "zip"]

# Karta „Co dalej”: klucz z db.KROKI_CO_DALEJ -> (ikona, tytuł, opis).
OPISY_CO_DALEJ = {
    "tankowanie": (ft.Icons.LOCAL_GAS_STATION, "Pierwsze tankowanie",
                   "Od drugiego tankowania do pełna policzę spalanie i koszt kilometra."),
    "kopia": (ft.Icons.BACKUP, "Kopia poza telefonem",
              "Wyślij kopię na Dysk albo mailem — przyda się przy zmianie telefonu."),
    "domownik": (ft.Icons.PEOPLE, "Zaproś domownika",
                 "Wspólna historia auta na kilku telefonach — kodem, bez zakładania kont."),
    "dane": (ft.Icons.EDIT_NOTE, "Pełne dane auta",
             "Olej, opony, akumulator i polisa — ściągawka do sklepu i na wypadek szkody."),
}
OPIS_LADOWANIA_CO_DALEJ = (ft.Icons.EV_STATION, "Pierwsze ładowanie",
                           "Od drugiego ładowania do pełna policzę zużycie i koszt kilometra.")


# ============================================================ POWITANIE

def _zapowiedz_kroku(numer, tekst):
    return ft.Column([
        ft.Container(
            content=ft.Text(str(numer), size=FS["label"], weight="bold", color=ft.Colors.ON_PRIMARY),
            width=26, height=26, border_radius=13, bgcolor=ft.Colors.PRIMARY, alignment=ft.Alignment.CENTER,
        ),
        ft.Text(tekst, size=FS["caption"], text_align=ft.TextAlign.CENTER, max_lines=2),
    ], spacing=SPACING["xs"], tight=True, expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER)


def _wejscie(page, ikona, tytul, opis, on_click):
    """Jedno „mam już…”: ikona w kółku, tytuł, zdanie, strzałka — cała karta dotykalna."""
    return ft.Container(
        on_click=on_click, ink=True,
        padding=ft.Padding(SPACING["md"], SPACING["md"], SPACING["sm"], SPACING["md"]),
        **powierzchnia(page, "karta"),
        content=ft.Row([
            ft.Container(
                content=ft.Icon(ikona, size=22, color=ft.Colors.PRIMARY), width=40, height=40,
                border_radius=20, bgcolor=ft.Colors.with_opacity(0.10, ft.Colors.PRIMARY),
                alignment=ft.Alignment.CENTER,
            ),
            ft.Column([wartosc(tytul), podpis(opis)], spacing=2, tight=True, expand=True),
            ft.Icon(ft.Icons.CHEVRON_RIGHT, color=ft.Colors.ON_SURFACE_VARIANT),
        ], spacing=SPACING["md"], vertical_alignment=ft.CrossAxisAlignment.CENTER),
    )


def ekran_powitania(page: ft.Page, state, akcje=None):
    """Pusty garaż: trzy kroki do pierwszego auta (pełny formularz pod linkiem) i drzwi dla tych,
    którzy dane już mają. `akcje` z `akcje_nawigacji` — kopię wczytuje „wczytaj”."""
    akcje = akcje or {}

    def bez_pliku(obsluga):
        """Plik porzucony na „Pierwszym aucie” nie wypełni go drugi raz ani nie wskoczy do importu."""
        def wykonaj(e):
            state.plik_importu = None
            obsluga()
        return wykonaj

    karta_auta = ft.Container(
        padding=SPACING["lg"], **powierzchnia(page, "karta", cien="md"),
        content=ft.Column([
            wartosc("Zacznij od swojego auta", size=FS["title"]),
            ft.Row([_zapowiedz_kroku(i, tekst) for i, tekst in enumerate(KROKI_PIERWSZEGO_AUTA, start=1)],
                   spacing=SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.START),
            podpis("Trzy krótkie kroki. Resztę danych dopiszesz, kiedy zechcesz.", text_align=ft.TextAlign.CENTER),
            ft.Row([ft.FilledButton("Dodaj auto", icon=ft.Icons.ARROW_FORWARD, expand=True,
                                    on_click=bez_pliku(lambda: przejdz(page, TRASA_PIERWSZEGO_AUTA)))]),
            ft.TextButton("Wolę pełny formularz", icon=ft.Icons.EDIT_NOTE,
                          on_click=bez_pliku(lambda: przejdz(page, "/auto/nowy"))),
        ], spacing=SPACING["md"], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
    )

    wczytaj = akcje.get("wczytaj") or akcje.get("wczytaj_pojazd")
    wejscia = [
        _wejscie(page, ft.Icons.SETTINGS_BACKUP_RESTORE, "Mam kopię",
                 "Kopia bazy albo plik pojazdu z innego telefonu.",
                 bez_pliku(lambda: uruchom_akcje(page, wczytaj)) if wczytaj else None),
        _wejscie(page, ft.Icons.QR_CODE_SCANNER, "Mam kod zaproszenia",
                 "Ktoś udostępnił Ci auto? Wpisz kod albo zeskanuj QR aparatem telefonu.",
                 bez_pliku(lambda: przejdz(page, "/wspoldzielenie"))),
        _wejscie(page, ft.Icons.INPUT, "Mam dane z Fuelio",
                 "Także z Drivvo, aCar, Simply Auto albo arkusza CSV — auto i wpisy przejdą razem.",
                 lambda e: page.run_task(_wybierz_plik, page, state)),
    ]
    if db.pobierz_sprzedane_pojazdy():
        wejscia.append(_wejscie(page, ft.Icons.INVENTORY, "Sprzedane auta",
                                "Ich historia czeka w Archiwum.", bez_pliku(lambda: przejdz(page, "/archiwum"))))

    return ft.Container(
        padding=ft.Padding(SPACING["lg"], SPACING["md"], SPACING["lg"], SPACING["lg"]),
        content=ft.Column([
            logo_aplikacji(84, srednica_kola=112),
            ft.Text(f"Witaj w {db.NAZWA_APLIKACJI}!", size=FS["heading"], weight="bold",
                    text_align=ft.TextAlign.CENTER),
            podpis("Tankowania, serwis, terminy i koszty auta w jednym miejscu.", text_align=ft.TextAlign.CENTER),
            ft.Container(height=SPACING["xs"]),
            karta_auta,
            ft.Container(height=SPACING["xs"]),
            ft.Row([ft.Text("Masz już dane?", size=FS["label"], weight="bold", color=ft.Colors.PRIMARY)]),
            *wejscia,
        ], spacing=SPACING["md"], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
    )


def odczytaj_plik_innej_aplikacji(sciezka) -> dict:
    """{"nazwa", "wiersze", "aplikacja", "pojazd"} — wszystko, czego potrzebują „Pierwsze auto”
    i import. Bez interfejsu (puszczane przez asyncio.to_thread)."""
    wiersze = db.wczytaj_wiersze_csv(sciezka)
    aplikacja = db.rozpoznaj_aplikacje(wiersze)
    return {"nazwa": os.path.basename(sciezka), "wiersze": wiersze, "aplikacja": aplikacja,
            "pojazd": db.pojazd_z_pliku_importu(aplikacja, wiersze)}


async def _wybierz_plik(page: ft.Page, state):
    """„Mam dane z Fuelio”: plik → „Pierwsze auto” wypełnione z pliku. Kopia LEEMAC albo plik
    pojazdu idą do okna wczytania kopii — tam ich miejsce."""
    picker = getattr(page, "zalacznik_picker", None)
    if picker is None:
        pokaz_komunikat(page, "Wybór pliku jest niedostępny w tej wersji aplikacji.", KOLOR_STATUS["error"])
        return
    try:
        wynik = await picker.pick_files(file_type=ft.FilePickerFileType.CUSTOM,
                                        allowed_extensions=ROZSZERZENIA_PLIKOW_INNYCH_APLIKACJI,
                                        allow_multiple=False)
    except Exception as ex:
        pokaz_komunikat(page, f"Nie udało się otworzyć menedżera plików: {ex}", KOLOR_STATUS["error"])
        return
    pliki = getattr(wynik, "files", wynik) if wynik is not None else None
    if not isinstance(pliki, list) or not pliki:
        return
    sciezka = getattr(pliki[0], "path", None)
    if not sciezka:
        pokaz_komunikat(page, "Brak dostępu do pliku (uprawnienia telefonu).", KOLOR_STATUS["error"])
        return

    zapytaj_o_kopie = getattr(page, "zapytaj_o_import", None)
    if db.rodzaj_archiwum(sciezka) and zapytaj_o_kopie:
        zapytaj_o_kopie(sciezka)
        return

    dlg = pokaz_ladowanie(page, "Czytam plik…")
    try:
        plik = await asyncio.to_thread(odczytaj_plik_innej_aplikacji, sciezka)
    except Exception as ex:
        pokaz_komunikat(page, f"Nie udało się wczytać pliku: {ex}", KOLOR_STATUS["error"])
        return
    finally:
        ukryj_ladowanie(page, dlg)
    state.plik_importu = plik
    przejdz(page, TRASA_PIERWSZEGO_AUTA)


# ============================================================ KARTA „CO DALEJ”

def karta_co_dalej(page: ft.Page, state, kroki, akcje=None):
    """Kroki z `db.kroki_co_dalej` nad kafelkami kokpitu. × chowa kartę na stałe; zrobiony
    krok dostaje ptaszek, a ostatni zrobiony zabiera kartę sam (db)."""
    akcje = akcje or {}
    elektryczne = db.czy_pojazd_elektryczny(state.auto_id)
    karta = ft.Container(padding=ft.Padding(SPACING["md"], SPACING["sm"], SPACING["xs"], SPACING["md"]),
                         **powierzchnia(page, "karta"))

    def zamknij(e):
        db.zamknij_co_dalej()
        karta.visible = False
        try:
            karta.update()
        except Exception:
            log.polkniety("schowanie karty „Co dalej”")

    async def kopia_poza_telefonem():
        wynik = akcje["kopia"]()
        if inspect.isawaitable(wynik):
            await wynik
        odswiez_ekran(page)  # wysłana kopia odhacza krok od razu

    obsluga = {
        "tankowanie": lambda e: przejdz(page, "/tankowanie/nowe"),
        "kopia": ((lambda e: page.run_task(kopia_poza_telefonem)) if "kopia" in akcje
                  else (lambda e: przejdz(page, "/ustawienia"))),
        "domownik": lambda e: przejdz(page, "/wspoldzielenie"),
        "dane": lambda e: przejdz(page, f"/auto/edytuj/{state.auto_id}"),
    }

    wiersze = []
    for krok in kroki:
        ikona, tytul, opis = (OPIS_LADOWANIA_CO_DALEJ if krok["klucz"] == "tankowanie" and elektryczne
                              else OPISY_CO_DALEJ[krok["klucz"]])
        if krok["klucz"] == "domownik" and not db.wolno_udostepnic_pojazd():
            opis += " Zakładanie współdzielenia jest w Premium."
        zrobione = krok["zrobione"]
        wiersze.append(ft.Container(
            on_click=obsluga[krok["klucz"]], ink=True, border_radius=RADIUS["md"],
            padding=ft.Padding(SPACING["xs"], SPACING["sm"], SPACING["xs"], SPACING["sm"]),
            content=ft.Row([
                ft.Icon(ft.Icons.CHECK_CIRCLE if zrobione else ikona, size=22,
                        color=KOLOR_STATUS["ok"] if zrobione else ft.Colors.PRIMARY),
                ft.Column([etykieta(tytul, size=FS["body"]) if zrobione else wartosc(tytul),
                           podpis("Zrobione" if zrobione else opis)], spacing=2, tight=True, expand=True),
                ft.Icon(ft.Icons.CHEVRON_RIGHT, size=18, color=ft.Colors.ON_SURFACE_VARIANT, visible=not zrobione),
            ], spacing=SPACING["md"], vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ))

    zrobionych = sum(1 for k in kroki if k["zrobione"])
    karta.content = ft.Column([
        ft.Row([
            ft.Icon(ft.Icons.ROCKET_LAUNCH, size=22, color=ft.Colors.PRIMARY),
            ft.Column([wartosc("Co dalej?"), podpis(f"Zrobione {zrobionych} z {len(kroki)}")],
                      spacing=0, tight=True, expand=True),
            ft.IconButton(icon=ft.Icons.CLOSE, tooltip="Schowaj na stałe", on_click=zamknij),
        ], spacing=SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.CENTER),
        *wiersze,
    ], spacing=SPACING["xs"])
    return karta


__all__ = [
    "KROKI_PIERWSZEGO_AUTA",
    "OPISY_CO_DALEJ",
    "ROZSZERZENIA_PLIKOW_INNYCH_APLIKACJI",
    "TRASA_PIERWSZEGO_AUTA",
    "ekran_powitania",
    "karta_co_dalej",
    "odczytaj_plik_innej_aplikacji",
]
