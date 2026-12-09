"""Boczna szuflada: akordeon sekcji, zwijanie sekcji bieżącego ekranu, „Zwiń / Rozwiń
wszystko”, podświetlenie zakładki niezależne od zapamiętanej podzakładki i układ grup."""

import itertools

import flet as ft

import db
import pomoce
import utils


_NUMER = itertools.count(1)


def _szuflada(aktywny=None, auto=True):
    nazwa = f"Szufladowe {next(_NUMER)}"
    auto_id = pomoce.wstaw("samochody", nazwa=nazwa, status=db.STATUS_POJAZDU_AKTYWNY) if auto else None
    stan = pomoce.stan_aplikacji(auto_id, "Szufladowe" if auto else "Brak pojazdów")
    strona = pomoce.zbuduj_strone()
    akcje = {e["akcja"]: (lambda: None) for e in utils.EKRANY if e.get("akcja")}
    return utils.zbuduj_szuflade(strona.page, stan, akcje, aktywny_ekran=aktywny), strona


def _naglowki(szuflada):
    """{tytuł sekcji: kontener nagłówka} — nagłówki poznajemy po podpowiedzi."""
    wynik = {}
    for k in pomoce.kontrolki(szuflada, ft.Container):
        if k.tooltip in ("Zwiń sekcję", "Rozwiń sekcję"):
            tytul = next(t.value for t in pomoce.kontrolki(k, ft.Text) if t.value.isupper())
            wynik[tytul] = k
    return wynik


def _rozwiniete(szuflada):
    return {t for t, k in _naglowki(szuflada).items() if k.tooltip == "Zwiń sekcję"}


def _klik(kontener):
    kontener.on_click(None)


def test_nowa_szuflada_startuje_zwinieta_a_akordeon_otwiera_jedna(baza):
    szuflada, _strona = _szuflada("kokpit")
    assert _rozwiniete(szuflada) == set()
    assert "Kokpit" in pomoce.napisy(szuflada) and "Szukaj we wszystkim" in pomoce.napisy(szuflada)

    _klik(_naglowki(szuflada)["KOSZTY"])
    assert _rozwiniete(szuflada) == {"KOSZTY"}
    assert "Budżet pojazdu" in pomoce.napisy(szuflada)
    _klik(_naglowki(szuflada)["SERWIS I ZADANIA"])
    assert _rozwiniete(szuflada) == {"SERWIS I ZADANIA"}

    # Układ przeżywa przebudowę szuflady (np. zmianę zakładki na Kokpit).
    druga, _s = _szuflada("kokpit")
    assert _rozwiniete(druga) == {"SERWIS I ZADANIA"}


def test_sekcja_biezacego_ekranu_rozwinieta_i_daje_sie_zwinac(baza):
    szuflada, _strona = _szuflada("inne")
    assert _rozwiniete(szuflada) == {"KOSZTY"}

    # Dawniej sekcja z bieżącym ekranem była wymuszenie otwarta: dotknięcie
    # zmieniało zapis, ale nie ekran.
    _klik(_naglowki(szuflada)["KOSZTY"])
    naglowek = _naglowki(szuflada)["KOSZTY"]
    assert _rozwiniete(szuflada) == set() and "Budżet pojazdu" not in pomoce.napisy(szuflada)
    assert naglowek.bgcolor is not None, "zwinięta sekcja z bieżącym ekranem ma tło"
    _klik(naglowek)
    assert _rozwiniete(szuflada) == {"KOSZTY"}


def test_zwin_i_rozwin_wszystko(baza):
    szuflada, _strona = _szuflada("kokpit")

    def przycisk():
        return next(p for p in pomoce.kontrolki(szuflada, ft.TextButton)
                    if {"Zwiń wszystko", "Rozwiń wszystko"} & set(pomoce.napisy(p)))

    assert "Rozwiń wszystko" in pomoce.napisy(przycisk())
    przycisk().on_click(None)
    assert _rozwiniete(szuflada) == set(_naglowki(szuflada)) - {"OSTATNIO"}
    assert "Zwiń wszystko" in pomoce.napisy(przycisk())
    przycisk().on_click(None)
    assert _rozwiniete(szuflada) == set()


def test_podswietlenie_zakladki_nie_zalezy_od_podzakladki_kosztow():
    assert utils.ekran_zakladki(0, 1) == "kokpit"
    assert utils.ekran_zakladki(2, 1) == "inne"
    assert utils.ekran_zakladki(2, 0) == "paliwo"
    assert utils.ekran_zakladki(3, 1) == "statystyki"


def test_uklad_grup():
    grupa = {e["id"]: e["grupa"] for e in utils.EKRANY}
    assert grupa["szukaj"] == "start" and grupa["cykliczne"] == "koszty" and grupa["kosz"] == "dane"
    assert {i for i, g in grupa.items() if g == "zarzadzaj"} == {
        "auto-edytuj", "auto-do-pliku", "auto-sprzedaj", "auto-usun"}
    assert [g["id"] for g in utils.GRUPY_EKRANOW][-1] == "zarzadzaj"
    koszty = [e["id"] for e in utils.ekrany_grupy("koszty", {"cykliczne": lambda: None})]
    assert koszty.index("cykliczne") == koszty.index("inne") + 1


def test_bez_pojazdu_szuflada_ma_tylko_ekrany_bez_auta(baza):
    szuflada, _strona = _szuflada(None, auto=False)
    tytuly = set(_naglowki(szuflada))
    assert "ZARZĄDZAJ POJAZDEM" not in tytuly and "KOSZTY" not in tytuly
    assert {"GARAŻ I OSOBY", "DANE I KOPIE", "APLIKACJA"} <= tytuly
