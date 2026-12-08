"""Raport po awarii przy następnym starcie (T-14): baner na kokpicie (kiedy, ekran, „Wyślij
log”, ×), nazwy ekranów z okruszków, wysyłka wspólna z Ustawieniami. Znacznik — `test_log.py`."""

import asyncio
import re
from datetime import datetime, timedelta
from pathlib import Path

import flet as ft
import pytest

import audyty
import log
import pomoce
import sync
import utils

KORZEN = Path(__file__).resolve().parent.parent

BANER = "Ostatnio coś poszło nie tak"


def _awaria(dni_temu=1, godzina="21:14", **pola):
    czas = (datetime.now() - timedelta(days=dni_temu)).strftime(f"%Y-%m-%d {godzina}:03")
    return {"czas": czas, "wpis": "Unhandled error in 'on_click' handler", "wyjatek": "KeyError: 'x'",
            "trasa": "/tankowanie/nowe", "zakladka": "0/0", "liczba": 1, **pola}


@pytest.fixture
def awaria(baza, monkeypatch):
    """Start po awarii: znacznik obok logu z `magazyn`, odczytany jak przez `log.wlacz()`."""
    log._zapisz_znacznik(_awaria())
    monkeypatch.setattr(log, "_awaria_przy_starcie", log._wczytaj_awarie())
    return log.awaria_do_zgloszenia()


def _kokpit(szerokosc=None, scenariusz="pojazd_bez_danych"):
    stan, _ = pomoce.przygotuj_scenariusz(scenariusz)
    stan.zakladka = 0
    strona = pomoce.zbuduj_strone()
    if szerokosc:
        strona.page.width = szerokosc
    return pomoce.zbuduj_widok(pomoce.klasy_widokow()["MainView"], strona, stan)


def _kontrolki(korzen, typ):
    wynik, kolejka = [], [korzen]
    while kolejka:
        kontrolka = kolejka.pop(0)
        if isinstance(kontrolka, typ):
            wynik.append(kontrolka)
        for pole in ("content", "controls"):
            dziecko = getattr(kontrolka, pole, None)
            kolejka.extend(dziecko if isinstance(dziecko, list) else [dziecko] if isinstance(dziecko, ft.Control) else [])
    return wynik


def _baner_ze_strona(wynik_wysylki):
    """Baner na stronie, której „Udostępnij” zwraca `wynik_wysylki`; lista tego, co poszło."""
    strona, wyslane = pomoce.zbuduj_strone(), []

    async def zapisz_bajty_pliku(nazwa, dane):
        wyslane.append((nazwa, dane.decode("utf-8")))
        return wynik_wysylki

    strona.page.zapisz_bajty_pliku = zapisz_bajty_pliku
    return strona, utils.baner_awarii(strona.page, log.awaria_do_zgloszenia()), wyslane


# ============================================================ KOKPIT


def test_kokpit_prosi_o_log_po_awarii(awaria):
    napisy = pomoce.napisy(_kokpit())
    assert BANER in napisy and "Wyślij log" in napisy
    assert "Wczoraj, 21:14 · Formularz tankowania" in napisy


def test_bez_awarii_kokpit_milczy(baza):
    assert BANER not in pomoce.napisy(_kokpit())


def test_baner_przechodzi_audyty_drzewa_na_telefonie(awaria, monkeypatch):
    """Najdłuższy opis (kilka awarii, długa nazwa ekranu) na 360 dp."""
    monkeypatch.setattr(log, "_awaria_przy_starcie", _awaria(liczba=12, trasa="/", zakladka="1/0"))
    widok = _kokpit(audyty.SZEROKOSC_TELEFONU, "pojazd_z_historia")
    assert "12 razy, ostatnio wczoraj, 21:14 · Podzespoły i interwały" in pomoce.napisy(widok)
    assert audyty.znajdz_expand_bez_ograniczenia(widok) == []
    assert audyty.znajdz_expand_w_kontenerze(widok) == []
    assert audyty.znajdz_uciete_napisy(widok) == []


@pytest.mark.parametrize("trasa, zakladka, nazwa", [
    ("/ustawienia", None, "Ustawienia"),
    ("/tankowanie/edytuj/5", "2/0", "Formularz tankowania"),
    ("/", "2/1", "Inne koszty"),
    ("/", "1/1", "Podzespoły i interwały"),  # podzakładka Kosztów zostaje w stanie przy Serwisie
    ("/", None, "Ekran główny"),
    ("/", "9/0", "Ekran główny"),
    (None, None, None),
    ("/nie-ma-takiej", None, None),
])
def test_nazwa_ekranu_z_okruszkow(trasa, zakladka, nazwa):
    assert utils.ekran_awarii({"trasa": trasa, "zakladka": zakladka}) == nazwa


def test_kazda_trasa_routera_ma_nazwe_na_banerze():
    tresc = (KORZEN / "main.py").read_text(encoding="utf-8")
    segmenty = set(re.findall(r'segmenty\[0\] == "([^"]+)"', tresc))
    if "segmenty[0] == sync.TRASA_DOLACZENIA" in tresc:
        segmenty.add(sync.TRASA_DOLACZENIA)

    bez_nazwy = sorted(s for s in segmenty
                       if s not in utils.EKRANY_WG_SEGMENTU and s not in utils.EKRANY_SPOZA_SPISU)
    assert not bez_nazwy, f"trasy bez nazwy na banerze po awarii — dopisz do EKRANY_SPOZA_SPISU: {bez_nazwy}"
    zbedne = sorted(set(utils.EKRANY_SPOZA_SPISU) - (segmenty - set(utils.EKRANY_WG_SEGMENTU)))
    assert not zbedne, f"EKRANY_SPOZA_SPISU zna trasy spoza routera albo ze spisu EKRANY: {zbedne}"


def test_kilka_awarii_i_awaria_bez_okruszka(baza):
    assert utils.kiedy_i_gdzie(_awaria(liczba=3)) == "3 razy, ostatnio wczoraj, 21:14 · Formularz tankowania"
    assert utils.kiedy_i_gdzie(_awaria(dni_temu=0, godzina="08:05", trasa=None)) == "Dziś, 08:05"


# ============================================================ WYŚLIJ I ×


def test_wyslany_log_niesie_awarie_i_zamyka_prosbe(awaria):
    _strona, baner, wyslane = _baner_ze_strona(True)
    asyncio.run(_kontrolki(baner, ft.FilledTonalButton)[0].on_click(None))

    nazwa, tresc = wyslane[0]
    assert nazwa.startswith("log_flota_") and nazwa.endswith(".txt")
    linia = next(l for l in tresc.splitlines() if l.startswith("Awaria:"))
    for fragment in (awaria["czas"], "1×", "/tankowanie/nowe", "KeyError: 'x'", "Unhandled error"):
        assert fragment in linia, fragment
    assert baner.visible is False
    assert log.awaria_do_zgloszenia() is None and log._wczytaj_awarie() is None


def test_niewyslany_plik_zostawia_prosbe(awaria):
    _strona, baner, wyslane = _baner_ze_strona(False)
    asyncio.run(_kontrolki(baner, ft.FilledTonalButton)[0].on_click(None))
    assert wyslane and baner.visible is not False
    assert log.awaria_do_zgloszenia() and log._wczytaj_awarie()


def test_krzyzyk_chowa_baner_bez_wysylania(awaria):
    _strona, baner, wyslane = _baner_ze_strona(True)
    _kontrolki(baner, ft.IconButton)[0].on_click(None)
    assert not wyslane and baner.visible is False
    assert log.awaria_do_zgloszenia() is None and log._wczytaj_awarie() is None


def test_ustawienia_po_awarii_zaczynaja_od_dziennika(awaria):
    strona = pomoce.zbuduj_strone()
    widok = pomoce.zbuduj_widok(pomoce.klasy_widokow()["UstawieniaView"], strona, pomoce.stan_aplikacji())
    assert "Dziennik błędów" in pomoce.napisy(widok.controls[0])


def test_wyslij_log_z_ustawien_tez_zamyka_prosbe(awaria):
    strona = pomoce.zbuduj_strone()
    wyslane = []

    async def zapisz_bajty_pliku(nazwa, dane):
        wyslane.append(nazwa)
        return True

    strona.page.zapisz_bajty_pliku = zapisz_bajty_pliku
    widok = pomoce.zbuduj_widok(pomoce.klasy_widokow()["UstawieniaView"], strona, pomoce.stan_aplikacji())
    asyncio.run(widok._wyslij_log())
    assert wyslane and log._wczytaj_awarie() is None
