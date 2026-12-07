"""Spójność między ekranami: dokąd prowadzą przypomnienia i linki, terminy „Do zrobienia”
w dzwonku, odliczaniach, osi przyszłości i kalendarzu, tryb „tylko podgląd” bez furtek zapisu,
wyszukiwarka (dokumenty, karoseria), wstęga Kosztów i napisy elektryka."""

import flet as ft
import pytest

import db
import pomoce
import utils
from date import na_iso

WIDOKI = pomoce.klasy_widokow()


def _widok(nazwa, stan, identyfikatory=None):
    return pomoce.zbuduj_widok(WIDOKI[nazwa], pomoce.zbuduj_strone(), stan, identyfikatory)


def _pozycja(auto_id, tytul, **pola):
    return db.zapisz_pozycje_do_zrobienia(auto_id, {"tytul": tytul, "priorytet": "Średni", **pola})


# ---------------------------------------------------------------- cele przypomnień i linków

def test_przypomnienie_o_podzespole_otwiera_historie_wymian(baza):
    stan, ident = pomoce.przygotuj_scenariusz("pojazd_z_historia")
    zid = ident["zadanie"]
    with db.polacz_baze() as conn:
        conn.execute("UPDATE zadania SET interwal_km=1000, przebieg=100000, data=?, data_iso=? WHERE id=?",
                     (pomoce.dzien(300), na_iso(pomoce.dzien(300)), zid))
    trasy = {p["klucz"]: p["trasa"] for p in db.pobierz_powiadomienia(stan.auto_id)}
    assert trasy[f"podzespol:{zid}"] == f"/historia/{zid}", "dzwonek prowadzi do wymian, nie do zmiany nazwy"
    odliczania = {o["klucz"]: o["trasa"] for o in db.odliczania_pojazdu(stan.auto_id)}
    assert odliczania[f"podzespol:{zid}"] == f"/historia/{zid}"


def test_linki_do_czesci_wybieraja_polowe_magazynu(baza):
    stan, _ = pomoce.przygotuj_scenariusz("pojazd_z_historia")
    niski_stan = [p for p in db.pobierz_powiadomienia(stan.auto_id) if p["typ"] == "magazyn"]
    assert niski_stan and all(p["trasa"] == "/magazyn/czesci" for p in niski_stan)
    czesci = [w for w in db.globalne_wyszukiwanie(stan.auto_id, "typ:magazyn") if w["typ"] == "Magazyn"]
    assert czesci and all(w["trasa"] == "/magazyn/czesci" for w in czesci)


def test_adres_z_podzakladka_ustawia_stan_i_wraca_do_ekranu(baza, monkeypatch):
    stan, _ = pomoce.przygotuj_scenariusz("pojazd_z_historia")
    db.zapisz_widziana_wersje(db.WERSJA_APLIKACJI)
    monkeypatch.setattr(ft, "run", lambda *args, **kwargs: None)
    import log
    import main

    monkeypatch.setattr(log, "wlacz", lambda: True)
    monkeypatch.setitem(utils.wyglad._OSTATNI_MOTYW, "nazwa", utils.wyglad._OSTATNI_MOTYW["nazwa"])
    strona = pomoce.zbuduj_strone()
    page = strona.page
    monkeypatch.setattr(type(page), "run_task", lambda self, *args, **kwargs: None)
    main.main(page)

    utils.przejdz(page, "/magazyn/czesci")
    magazyn = page.views[-1]
    assert type(magazyn).__name__ == "MagazynView" and page.route == "/magazyn"
    assert magazyn.state.magazyn_zakladka == 1, "link do części nie ląduje na oponach"
    utils.przejdz(page, "/magazyn/opony")
    assert page.views[-1].state.magazyn_zakladka == 0

    page.views[-1].state.do_zrobienia_podzakladka = 2
    utils.przejdz(page, "/do-zrobienia/lista")
    assert page.route == "/do-zrobienia" and page.views[-1].state.do_zrobienia_podzakladka == 0
    assert main._cel_trasy(["magazyn"])[0] is False


def test_wpis_z_wizyty_prowadzi_do_tej_wizyty(baza, monkeypatch):
    stan, ident = pomoce.przygotuj_scenariusz("pojazd_z_historia")
    with db.polacz_baze() as conn:
        w = conn.execute("SELECT id, zadanie_id, wizyta_id FROM historia WHERE wizyta_id IS NOT NULL LIMIT 1").fetchone()
    assert w, "scenariusz ma wpis z wizyty"
    menu, trasy = [], []
    monkeypatch.setattr(utils, "pokaz_menu_kontekstowe", lambda page, tytul, pozycje: menu.append(pozycje))
    monkeypatch.setattr(utils, "przejdz", lambda page, trasa: trasy.append(trasa))
    widok = _widok("HistoriaView", stan, {**ident, "zadanie": w[1]})
    widok.karty_ref[w[0]].on_click(None)
    pozycja = next(p for p in menu[-1] if "wizyt" in p["tekst"].lower())
    pozycja["akcja"]()
    assert pozycja["tekst"] == "Edytuj wizytę w warsztacie" and trasy[-1] == f"/wizyty/edytuj/{w[2]}"


# ---------------------------------------------------------------- terminy Do zrobienia

def test_termin_do_zrobienia_trafia_do_przypomnien(baza):
    stan, _ = pomoce.przygotuj_scenariusz("pojazd_bez_danych")
    a = stan.auto_id
    bliska = _pozycja(a, "Wycieraczki", termin=pomoce.dzien(-3), szacowany_koszt=250)
    daleka = _pozycja(a, "Dywaniki", termin=pomoce.dzien(-20))
    zalegla = _pozycja(a, "Żarówka", termin=pomoce.dzien(4))
    bez_terminu = _pozycja(a, "Kiedyś")

    terminy = {t["id"]: t for t in db.terminy_do_zrobienia(a)}
    assert set(terminy) == {bliska, daleka, zalegla} and bez_terminu not in terminy
    assert [terminy[i]["status"] for i in (bliska, daleka, zalegla)] == ["blisko", "ok", "po_terminie"]

    dzwonek = {p["klucz"]: p for p in db.pobierz_powiadomienia(a) if p["typ"] == "do_zrobienia"}
    assert set(dzwonek) == {f"do_zrobienia:{bliska}", f"do_zrobienia:{zalegla}"}, "tydzień przed terminem i po nim"
    assert dzwonek[f"do_zrobienia:{zalegla}"]["status"] == "przeterminowane"
    assert dzwonek[f"do_zrobienia:{bliska}"]["trasa"] == "/do-zrobienia/lista"

    odliczania = {o["klucz"]: o for o in db.odliczania_pojazdu(a) if o["rodzaj"] == "do_zrobienia"}
    assert set(odliczania) == {f"do_zrobienia:{i}" for i in (bliska, daleka, zalegla)}
    assert "ok. 250,00" in utils.podpis_odliczania(odliczania[f"do_zrobienia:{bliska}"])

    os_ = db.os_przyszlosci(a, 30)
    na_osi = {p["klucz"]: p for p in os_["pozycje"] if p["rodzaj"] == "do_zrobienia"}
    assert (na_osi[f"do_zrobienia:{bliska}"]["kwota"], na_osi[f"do_zrobienia:{bliska}"]["szacunek"]) == (250.0, True)
    assert na_osi[f"do_zrobienia:{zalegla}"]["zalegla"] and na_osi[f"do_zrobienia:{daleka}"]["kwota"] is None

    kalendarz = {t["grupa"] for t in db.terminy_kalendarza(a)}
    assert {f"do_zrobienia:{bliska}", f"do_zrobienia:{daleka}"} <= kalendarz
    assert f"do_zrobienia:{zalegla}" not in kalendarz, "zaległe nie jadą do kalendarza"

    db.oznacz_wykonane_do_zrobienia([bliska], {"data": pomoce.dzien(0)})
    assert bliska not in {t["id"] for t in db.terminy_do_zrobienia(a)}, "wykonana pozycja przestaje przypominać"


def test_termin_przebiegowy_prowadzi_gdy_jest_blizej(baza):
    stan, _ = pomoce.przygotuj_scenariusz("pojazd_z_historia")
    a = stan.auto_id
    licznik = db.pobierz_aktualny_przebieg(a)
    po_km = _pozycja(a, "Geometria", termin_przebieg=licznik + 500, termin=pomoce.dzien(-300))
    przekroczona = _pozycja(a, "Klocki", termin_przebieg=licznik - 100)
    tempo = db.oblicz_sredni_dzienny_przebieg(a)
    terminy = {t["id"]: t for t in db.terminy_do_zrobienia(a, licznik, tempo)}
    assert (terminy[po_km]["pierwsze"], terminy[po_km]["status"]) == ("km", "blisko")
    assert db.terminy_do_zrobienia(a)[-2]["pierwsze"] == "data", "bez tempa jazdy prowadzi dzień terminu"
    assert (terminy[przekroczona]["pierwsze"], terminy[przekroczona]["status"]) == ("km", "po_terminie")
    opisy = {p["klucz"]: p["opis"] for p in db.pobierz_powiadomienia(a)}
    assert opisy[f"do_zrobienia:{przekroczona}"].startswith("Przekroczono o 100")
    wiersz = next(o for o in db.odliczania_pojazdu(a) if o["klucz"] == f"do_zrobienia:{po_km}")
    assert wiersz["zostalo_km"] == 500 and "także do" in utils.podpis_odliczania(wiersz)


def test_pozycja_powiazana_z_podzespolem_nie_dubluje_kwoty_na_osi(baza):
    stan, ident = pomoce.przygotuj_scenariusz("pojazd_z_historia")
    a, zid = stan.auto_id, ident["zadanie"]
    with db.polacz_baze() as conn:
        conn.execute("UPDATE zadania SET interwal_km=NULL, interwal_miesiace=1, przebieg=100000, data=?, data_iso=? "
                     "WHERE id=?", (pomoce.dzien(20), na_iso(pomoce.dzien(20)), zid))
    powiazana = _pozycja(a, "Umówić wymianę", termin=pomoce.dzien(-5), szacowany_koszt=400, zadanie_id=zid)
    osobna = _pozycja(a, "Polerka", termin=pomoce.dzien(-6), szacowany_koszt=300)
    na_osi = {p["klucz"]: p for p in db.os_przyszlosci(a, 30)["pozycje"]}
    assert na_osi[f"podzespol:{zid}"]["kwota"], "wymiana stoi na osi z ceną ostatniej"
    assert na_osi[f"do_zrobienia:{powiazana}"]["kwota"] is None, "ta sama naprawa nie liczy się dwa razy"
    assert na_osi[f"do_zrobienia:{osobna}"]["kwota"] == 300.0


# ---------------------------------------------------------------- tylko podgląd

@pytest.mark.parametrize("nazwa", ["HistoriaView", "MagazynView", "DoZrobieniaView", "OdczytyPrzebieguView"])
def test_podglad_nie_ma_plusa(baza, nazwa):
    stan, ident = pomoce.przygotuj_scenariusz("wspoldzielony_podglad")
    assert _widok(nazwa, stan, ident).floating_action_button is None
    db.ustaw_role_pojazdu(stan.auto_id, db.ROLA_WSPOLAUTOR)
    assert _widok(nazwa, stan, ident).floating_action_button is not None, "współautor dalej dopisuje"


def test_podglad_nie_zapisuje_z_okienek(baza, monkeypatch):
    stan, ident = pomoce.przygotuj_scenariusz("wspoldzielony_podglad")
    a = stan.auto_id
    okna, komunikaty = [], []
    monkeypatch.setattr(utils.pojazd, "otworz_dialog", lambda page, dlg: okna.append(dlg))
    monkeypatch.setattr(utils.sync_ui, "pokaz_komunikat", lambda page, tekst, *a, **k: komunikaty.append(tekst))
    strona = pomoce.zbuduj_strone()

    utils.dialog_odczytu_przebiegu(strona.page, a)
    assert okna == [] and komunikaty == [utils.sync_ui.KOMUNIKAT_PODGLADU]

    budzet = _widok("BudzetView", stan)
    assert all(pole.read_only for pole in budzet.pola.values())
    next(iter(budzet.pola.values())).value = "500"
    budzet.zapisz(None)
    assert db.pobierz_budzety(a) == [], "podgląd nie ustawia limitów"

    assert not any("Zapisz obecną" in n for n in pomoce.napisy(_widok("KalkulatorTrasyView", stan)))
    assert not any("Edytuj dane pojazdu" in n for n in pomoce.napisy(_widok("PojazdView", stan)))

    checklisty = pomoce.stan_aplikacji(a, "Cudzy")
    checklisty.do_zrobienia_podzakladka = 1
    widok = _widok("DoZrobieniaView", checklisty)
    pola = [k for k in _kontrolki(widok) if isinstance(k, ft.Checkbox)]
    assert pola and all(p.disabled for p in pola), "checklisty tylko do czytania"


def _kontrolki(korzen):
    """Wszystkie kontrolki drzewa (jak pomoce.napisy, ale same obiekty)."""
    import dataclasses

    stos, widziane = [korzen], set()
    while stos:
        k = stos.pop()
        if id(k) in widziane or not dataclasses.is_dataclass(k):
            continue
        widziane.add(id(k))
        yield k
        for pole in dataclasses.fields(k):
            if pole.name in ("parent", "page"):
                continue
            w = getattr(k, pole.name, None)
            stos.extend(d for d in (w if isinstance(w, (list, tuple)) else [w]) if isinstance(d, ft.Control))


def test_naglowek_podgladu_nie_zaprasza_do_zapisu(baza):
    stan, _ = pomoce.przygotuj_scenariusz("wspoldzielony_podglad")
    widok = _widok("MainView", stan)
    podpowiedzi = [str(getattr(k, "tooltip", "") or "") for k in _kontrolki(widok)]
    assert any(p.endswith("Dotknij: historia licznika") for p in podpowiedzi)
    assert not any("aktualizuj" in p for p in podpowiedzi)
    status = next(k for k in _kontrolki(widok) if getattr(k, "tooltip", None) == "Status od domowników")
    assert status.visible is False and status.on_click is None


# ---------------------------------------------------------------- wyszukiwarka, wstęga, elektryk

def test_wyszukiwarka_zna_dokumenty_i_karoserie(baza):
    stan, _ = pomoce.przygotuj_scenariusz("pojazd_z_historia")
    a = stan.auto_id
    pomoce.wstaw("dokumenty_pojazdu", auto_id=a, rodzaj="oc", nazwa="Polisa Warta", numer="POL-778899",
                 notatki="agent Kowalski")

    def trafienia(fraza, typ):
        return [w for w in db.globalne_wyszukiwanie(a, fraza) if w["typ"] == typ]

    for fraza in ("warta", "kowalski", "pol-778899", "kategoria:polisa"):
        assert [w["trasa"] for w in trafienia(fraza, "Dokument")] == ["/dokumenty"], fraza
    zdjecia = trafienia("rysa", "Zdjęcie karoserii")
    assert zdjecia and zdjecia[0]["trasa"].startswith("/karoseria/edytuj/")
    from views.search_view import IKONY_WYSZUKIWANIA
    assert {"Dokument", "Zdjęcie karoserii"} <= set(IKONY_WYSZUKIWANIA)


def test_koszty_maja_wstege_skrotow(baza):
    stan, _ = pomoce.przygotuj_scenariusz("pojazd_z_historia")
    stan.zakladka = 2
    napisy = pomoce.napisy(_widok("MainView", stan))
    for ekran in ("budzet", "raty", "ewidencja", "kalkulator", "do-wpisania", "cykliczne"):
        assert utils.EKRANY_WG_ID[ekran]["opis"] in napisy, ekran
    assert utils.EKRANY_WG_ID["podzial"]["opis"] not in napisy, "podział kosztów tylko przy aucie współdzielonym"


def test_elektryk_ma_swoje_napisy(baza):
    stan, _ = pomoce.przygotuj_scenariusz("elektryk")
    kalkulator = pomoce.napisy(_widok("KalkulatorTrasyView", stan))
    assert "Średnie zużycie (kWh/100km)" in kalkulator and "Sam prąd" in kalkulator
    assert not any("paliw" in n.lower() or "l/100km" in n for n in kalkulator)

    stan.zakladka, stan.koszty_podzakladka = 2, 0
    koszty = [k.value for k in _kontrolki(_widok("MainView", stan)) if isinstance(k, ft.Text)]
    assert "Ładowania" in koszty and "kWh" in koszty and "Litry" not in koszty

    stan.zakladka, stan.stat_podzakladka = 3, 0
    liczby = pomoce.napisy(_widok("MainView", stan))
    assert "Na prąd" in liczby and "Na paliwo" not in liczby and "Wskaźniki i paliwo" not in liczby


def test_kalkulator_bierze_srednia_z_analizy(baza):
    stan, _ = pomoce.przygotuj_scenariusz("pojazd_z_historia")
    statystyka = next(s for s in db.pobierz_statystyki_energii(stan.auto_id) if s["rodzaj"] == db.ENERGIA_PALIWO)
    widok = _widok("KalkulatorTrasyView", stan)
    assert widok.e_spalanie.value == utils.formatuj_liczba(statystyka["zuzycie"], 1)
    assert widok.e_spalanie.label == "Średnie spalanie (l/100km)"
