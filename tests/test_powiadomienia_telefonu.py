"""Powiadomienia na telefonie (flet-notifications, Android).

1. **Plan** (`db.plan_powiadomien_telefonu`) — termin z osi przypomina na progu, dzień przed i w dniu
   terminu, po terminie co 3 dni przez miesiąc (seria od ostatniego zaległego); przypomnienie bez daty
   raz od pierwszego zobaczenia (kotwica w bazie), po terminie tym samym rytmem; drzemka ucisza do swojego
   dnia; rodzaje i wyłącznik z Ustawień; kopia raz na urządzenie; chwile auta z jednego dnia razem.
2. **Telefon** — treść i stałe id, zastąpienie zaplanowanych, ten sam plan nie idzie drugi raz, odrzucona
   chwila nie zatrzymuje reszty, brak ikony w buildzie → ikona rozszerzenia, zgoda raz i tylko na kokpicie,
   próbne powiadomienie, dotknięcie → auto, kokpit i dzwonek.
3. **Aplikacja** — start, powrót z tła i wyjście planują; karta w Ustawieniach; ustawienia urządzenia;
   ikona w zasobach Androida i zależność w wersji Fleta.
"""

import asyncio
import pathlib
import tomllib
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace

import flet as ft
import pytest
from PIL import Image

import audyty
import db
import pomoce
import utils

KORZEN = pathlib.Path(__file__).resolve().parents[1]
DZIS = date.today()
TERAZ = datetime.combine(DZIS, time(8, 0))


def za_dni(dni):
    return (DZIS + timedelta(days=dni)).strftime("%d.%m.%Y")


def dzien(dni):
    return DZIS + timedelta(days=dni)


def auto(nazwa="Powiadomienia", **pola):
    kolumny = {"nazwa": nazwa, "typ_paliwa": "Benzyna", "status": db.STATUS_POJAZDU_AKTYWNY,
               "rola_wspoldzielenia": db.ROLA_WLASCICIEL}
    kolumny.update(pola)
    return pomoce.wstaw("samochody", **kolumny)


def dni_pozycji(plan, klucz):
    return sorted(c["dzien"] for c in plan for p in c["pozycje"] if p["klucz"] == klucz)


def pozycja(plan, klucz, dzien_chwili):
    (wynik,) = [p for c in plan if c["dzien"] == dzien_chwili for p in c["pozycje"] if p["klucz"] == klucz]
    return wynik


@pytest.fixture
def prog_14(baza):
    db.zapisz_ustawienie("prog_dni_powiadomien", "14")


@pytest.fixture
def same_dokumenty(prog_14):
    """Auto bez stanu licznika ma w dzwonku „Odczyt licznika” — tu liczą się tylko terminy."""
    db.zapisz_rodzaje_powiadomien(["dokumenty"])


# ============================================================================
#  PLAN
# ============================================================================

def test_termin_na_progu_dzien_przed_i_w_dniu(prog_14):
    a = auto(oc_data=za_dni(40))
    plan = db.plan_powiadomien_telefonu(TERAZ)
    assert dni_pozycji(plan, "dokument:oc") == [dzien(26), dzien(39), dzien(40)]
    na_progu = pozycja(plan, "dokument:oc", dzien(26))
    assert (na_progu["dni"], na_progu["termin"], na_progu["po_terminie"], na_progu["rodzaj"]) == \
        (14, dzien(40), False, "dokumenty")
    assert all(c["kiedy"] == datetime.combine(c["dzien"], time(9)) for c in plan)
    assert {c["auto_id"] for c in plan if any(p["klucz"] == "dokument:oc" for p in c["pozycje"])} == {a}
    assert [c["kiedy"] for c in plan] == sorted(c["kiedy"] for c in plan)


def test_prog_tuz_przed_terminem_bez_osobnego_powiadomienia(baza):
    """Wpis co 6 dni ma próg 2 dni — „dzień przed” stoi tuż za nim, więc progu osobno nie ma."""
    a = auto()
    db.dodaj_wydatek_cykliczny(a, "Myjnia", 30.0, 6, za_dni(10))
    (wpis,) = [w[0] for w in db.pobierz_wydatki_cykliczne(a)]
    plan = db.plan_powiadomien_telefonu(TERAZ)
    assert dni_pozycji(plan, f"cykliczny:{wpis}")[:2] == [dzien(9), dzien(10)]


def test_po_terminie_co_3_dni_przez_miesiac_seria_od_ostatniego_zaleglego(prog_14):
    a = auto(ac_data=za_dni(-5))
    db.dodaj_wydatek_cykliczny(a, "Garaż", 50.0, 7, za_dni(-10))
    (wpis,) = [w[0] for w in db.pobierz_wydatki_cykliczne(a)]
    plan = db.plan_powiadomien_telefonu(TERAZ)

    assert dni_pozycji(plan, "dokument:ac") == [dzien(-5 + d) for d in range(6, 31, 3)]
    po_terminie = pozycja(plan, "dokument:ac", dzien(1))
    assert po_terminie["po_terminie"] and po_terminie["dni"] == -6
    # Zaległe -10 i -3: przypomina od -3 (dzień 3, 6…), a nie od -10 (dzień 2, 5…).
    dni_serii = dni_pozycji(plan, f"cykliczny:{wpis}")
    assert dzien(3) in dni_serii and dzien(2) not in dni_serii and dzien(5) not in dni_serii


def test_drzemka_ucisza_do_swojego_dnia(prog_14):
    a = auto(oc_data=za_dni(10))
    assert dni_pozycji(db.plan_powiadomien_telefonu(TERAZ), "dokument:oc") == [dzien(9), dzien(10)]
    db.odloz_powiadomienie(a, "dokument:oc", 10)
    assert dni_pozycji(db.plan_powiadomien_telefonu(TERAZ), "dokument:oc") == [dzien(10)]


def test_przypomnienie_bez_daty_raz_od_pierwszego_zobaczenia(baza):
    a = auto()
    czesc = pomoce.wstaw("magazyn_czesci", auto_id=a, nazwa="Olej 5W30", ilosc=1, jednostka="l", prog_ostrzezenia=2)
    klucz = f"magazyn:{czesc}"
    plan = db.plan_powiadomien_telefonu(TERAZ)
    assert dni_pozycji(plan, klucz) == [DZIS]
    assert pozycja(plan, klucz, DZIS)["opis"] == "Zostało 1 l" and pozycja(plan, klucz, DZIS)["rodzaj"] == "serwis"
    assert dni_pozycji(db.plan_powiadomien_telefonu(TERAZ + timedelta(days=1)), klucz) == [], \
        "kotwica zostaje — kolejne planowanie nie przypomina od nowa"

    with db.polacz_baze() as conn:
        conn.execute("UPDATE magazyn_czesci SET ilosc=5 WHERE id=?", (czesc,))
    db.plan_powiadomien_telefonu(TERAZ)
    assert f"{a}|{klucz}" not in db.pobierz_ustawienie(db.KLUCZ_KOTWIC_POWIADOMIEN, "")

    with db.polacz_baze() as conn:
        conn.execute("UPDATE magazyn_czesci SET ilosc=0 WHERE id=?", (czesc,))
    pozno = datetime.combine(DZIS, time(21, 0))
    assert dni_pozycji(db.plan_powiadomien_telefonu(pozno), klucz) == [dzien(d) for d in range(1, 32, 3)], \
        "brak na stanie to „po terminie”: od jutra co 3 dni przez miesiąc"


def test_kopia_raz_na_urzadzenie_a_skonczona_gwarancja_milczy(baza, monkeypatch):
    auto("Pierwsze")
    auto("Drugie")
    kopia = {"typ": "kopia", "tytul": "Kopia zapasowa", "opis": "Ostatnia 20 dni temu", "status": "pilne",
             "klucz": "kopia:brak"}
    gwarancja = {"typ": "dokument", "tytul": "Gwarancja producenta", "opis": "Przekroczono o 3 dni",
                 "status": "przeterminowane", "klucz": "dokument:gwarancja"}
    monkeypatch.setattr(db.plan_powiadomien, "pobierz_powiadomienia", lambda auto_id: [kopia, gwarancja])
    (chwila,) = db.plan_powiadomien_telefonu(TERAZ)
    assert (chwila["auto_id"], chwila["nazwa"], [p["klucz"] for p in chwila["pozycje"]]) == (None, None, ["kopia:brak"])
    assert utils.tresc_powiadomienia(chwila) == ("Kopia zapasowa", "Ostatnia 20 dni temu", None)


def test_rodzaje_i_wylacznik(prog_14):
    a = auto(oc_data=za_dni(40))
    czesc = pomoce.wstaw("magazyn_czesci", auto_id=a, nazwa="Płyn", ilosc=1, jednostka="l", prog_ostrzezenia=2)
    db.zapisz_rodzaje_powiadomien(["serwis"])
    plan = db.plan_powiadomien_telefonu(TERAZ)
    assert dni_pozycji(plan, "dokument:oc") == [] and dni_pozycji(plan, f"magazyn:{czesc}") == [DZIS]

    db.zapisz_powiadomienia_telefonu(False)
    assert db.plan_powiadomien_telefonu(TERAZ) == []
    assert db.pobierz_ustawienie(db.KLUCZ_KOTWIC_POWIADOMIEN) == "{}", "wyłączone — kotwice od nowa"
    db.zapisz_powiadomienia_telefonu(True)
    db.zapisz_rodzaje_powiadomien([])
    assert db.plan_powiadomien_telefonu(TERAZ) == []


def test_sprzedane_auto_milczy(prog_14):
    auto("Sprzedane", oc_data=za_dni(20), status=db.STATUS_POJAZDU_SPRZEDANY)
    assert db.plan_powiadomien_telefonu(TERAZ) == []


def test_chwile_auta_z_jednego_dnia_razem(prog_14):
    a = auto("Wspólne", oc_data=za_dni(40), ac_data=za_dni(40))
    (chwila,) = [c for c in db.plan_powiadomien_telefonu(TERAZ) if c["dzien"] == dzien(40)]
    assert chwila["auto_id"] == a and [p["tytul"] for p in chwila["pozycje"]] == ["Polisa AC", "Polisa OC"]
    tytul, tresc, rozwiniecie = utils.tresc_powiadomienia(chwila)
    assert (tytul, tresc) == ("Wspólne · 2 przypomnienia", "Polisa AC, Polisa OC")
    assert rozwiniecie == "Polisa AC: termin mija dziś\nPolisa OC: termin mija dziś"


def test_godzina_z_ustawien_i_pierwszy_dzien(prog_14):
    auto(oc_data=za_dni(40))
    db.zapisz_godzine_powiadomien(20)
    assert {c["kiedy"].hour for c in db.plan_powiadomien_telefonu(TERAZ)} == {20}
    assert db.pierwszy_dzien_powiadomien(datetime(2026, 1, 1, 19, 59), 20) == date(2026, 1, 1)
    assert db.pierwszy_dzien_powiadomien(datetime(2026, 1, 1, 20, 0), 20) == date(2026, 1, 2)
    db.zapisz_godzine_powiadomien("25")
    assert db.pobierz_godzine_powiadomien() == db.GODZINA_POWIADOMIEN_DOMYSLNA


def test_plan_ma_limit_i_zaczyna_od_najblizszych(baza):
    a = auto()
    for numer in range(12):
        db.dodaj_wydatek_cykliczny(a, f"Wpis {numer}", 10.0, 7, za_dni(numer + 1))
    plan = db.plan_powiadomien_telefonu(TERAZ)
    assert len(plan) == db.MAKS_POWIADOMIEN_TELEFONU
    assert [c["kiedy"] for c in plan] == sorted(c["kiedy"] for c in plan) and plan[0]["dzien"] == DZIS


# ============================================================================
#  TELEFON
# ============================================================================

class Telefon:
    """Atrapa usługi flet-notifications: zapisuje wywołania."""

    def __init__(self, zgoda=True, odrzuc=(), bez_ikony=False):
        self.wywolania, self.zgoda, self.odrzuc, self.bez_ikony = [], zgoda, set(odrzuc), bez_ikony
        self.android_default_icon = utils.IKONA_POWIADOMIEN
        self.aktualizacje = 0

    def _sprawdz_ikone(self):
        if self.bez_ikony and self.android_default_icon == utils.IKONA_POWIADOMIEN:
            raise RuntimeError("invalid_icon: The resource ic_stat_leemac could not be found.")

    async def cancel_all_pending(self):
        self._sprawdz_ikone()
        self.wywolania.append(("cancel_all_pending", None))

    async def schedule(self, **argumenty):
        if argumenty["id"] in self.odrzuc:
            raise RuntimeError("Must be a date in the future")
        self.wywolania.append(("schedule", argumenty))

    async def show(self, **argumenty):
        self.wywolania.append(("show", argumenty))

    async def request_permissions(self, **_argumenty):
        self.wywolania.append(("request_permissions", None))
        if isinstance(self.zgoda, Exception):
            raise self.zgoda
        return self.zgoda

    async def are_notifications_enabled(self):
        return self.zgoda

    async def open_settings(self):
        self.wywolania.append(("open_settings", None))

    def update(self):
        self.aktualizacje += 1

    def zaplanowane(self):
        return [a for nazwa, a in self.wywolania if nazwa == "schedule"]


@pytest.fixture
def telefon(monkeypatch):
    usluga = Telefon()
    monkeypatch.setattr(utils.powiadomienia_telefonu, "_usluga", lambda page, state=None: usluga)
    return usluga


def test_tresc_i_stale_id(prog_14):
    a = auto("Astra", oc_data=za_dni(40))
    plan = db.plan_powiadomien_telefonu(TERAZ)
    opis = utils.opis_pozycji_powiadomienia(pozycja(plan, "dokument:oc", dzien(26)))
    assert opis == f"Zostało 14 dni ({utils.formatuj_date_pl(dzien(40))})"
    assert utils.opis_pozycji_powiadomienia({"termin": DZIS, "dni": -6, "najpozniej": False, "prognoza": True,
                                             "platnosc": "rata 3 z 24", "opis": None}) == \
        f"Przekroczono o 6 dni ({utils.formatuj_date_pl(DZIS)}) · prognoza z przebiegu · rata 3 z 24"
    (chwila,) = [c for c in plan if c["dzien"] == dzien(26)]
    assert utils.tresc_powiadomienia(chwila)[0] == "Astra · Polisa OC"

    powiadomienia = utils.plan_powiadomien(plan)
    assert powiadomienia == utils.plan_powiadomien(db.plan_powiadomien_telefonu(TERAZ)), "te same id i treść"
    identyfikatory = [p["id"] for p in powiadomienia]
    assert len(set(identyfikatory)) == len(identyfikatory) and min(identyfikatory) >= utils.PIERWSZE_ID_PLANU
    assert all(p["cel"] == f"auto:{a}" for p in powiadomienia)
    inny = [dict(p) for p in powiadomienia]
    inny[0]["tresc"] += "!"
    assert utils.podpis_planu(inny) != utils.podpis_planu(powiadomienia)


def test_planowanie_zastepuje_zaplanowane_i_nie_powtarza_planu(same_dokumenty, telefon):
    a = auto(oc_data=za_dni(40))
    strona = pomoce.zbuduj_strone()
    assert asyncio.run(utils.zaplanuj_powiadomienia(strona.page, wymus=True)) == 3
    assert telefon.wywolania[0] == ("cancel_all_pending", None)
    zaplanowane = telefon.zaplanowane()
    assert [z["when"] for z in zaplanowane] == [datetime.combine(dzien(d), time(9)) for d in (26, 39, 40)]
    assert all(z["payload"] == f"auto:{a}" and z["options"].android.channel.id == utils.KANAL_POWIADOMIEN
               and z["options"].android.style.text == z["body"] for z in zaplanowane), "długa treść się rozwija"

    telefon.wywolania.clear()
    assert asyncio.run(utils.zaplanuj_powiadomienia(strona.page)) == 3
    assert telefon.wywolania == [], "ten sam plan nie idzie do telefonu drugi raz"
    with db.polacz_baze() as conn:
        conn.execute("UPDATE samochody SET oc_data=? WHERE id=?", (za_dni(50), a))
    asyncio.run(utils.zaplanuj_powiadomienia(strona.page))
    assert telefon.wywolania[0][0] == "cancel_all_pending" and len(telefon.zaplanowane()) == 3


def test_odrzucona_chwila_nie_zatrzymuje_planu(same_dokumenty, telefon):
    auto(oc_data=za_dni(40))
    strona = pomoce.zbuduj_strone()
    plan = utils.plan_powiadomien(db.plan_powiadomien_telefonu())
    telefon.odrzuc = {plan[0]["id"]}
    assert asyncio.run(utils.zaplanuj_powiadomienia(strona.page)) == len(plan)
    assert len(telefon.zaplanowane()) == len(plan) - 1
    assert db.pobierz_podpis_powiadomien() == "", "pusty odcisk — następna okazja zaplanuje jeszcze raz"


def test_planowanie_w_trakcie_odklada_sie_na_koniec(prog_14, telefon, monkeypatch):
    strona = pomoce.zbuduj_strone()
    zadania = []
    monkeypatch.setattr(type(strona.page), "run_task", lambda self, f, *a, **k: zadania.append(f))
    strona.page._planuje_powiadomienia = True
    assert asyncio.run(utils.zaplanuj_powiadomienia(strona.page)) is None
    strona.page._planuje_powiadomienia = False
    asyncio.run(utils.zaplanuj_powiadomienia(strona.page))
    assert [f.__name__ for f in zadania] == ["_zaplanuj_odlozone"]


def test_brak_ikony_w_buildzie_przelacza_na_ikone_rozszerzenia(same_dokumenty, telefon):
    auto(oc_data=za_dni(40))
    telefon.bez_ikony = True
    asyncio.run(utils.zaplanuj_powiadomienia(pomoce.zbuduj_strone().page, wymus=True))
    assert telefon.android_default_icon == utils.IKONA_ZAPASOWA and telefon.aktualizacje == 1
    assert len(telefon.zaplanowane()) == 3


def test_zgoda_raz_i_tylko_na_kokpicie(baza, telefon, monkeypatch):
    pytania = []
    monkeypatch.setattr(utils.powiadomienia_telefonu, "potwierdz",
                        lambda page, tytul, tresc, akcja, **k: pytania.append((tytul, k["tekst_potwierdzenia"])))
    strona = pomoce.zbuduj_strone()
    telefon.zgoda = False
    strona.page.route = "/co-nowego"
    asyncio.run(utils.zapytaj_o_zgode_raz(strona.page))
    assert pytania == [] and not db.czy_zapytano_o_powiadomienia(), "„Co nowego” po aktualizacji — później"
    strona.page.route = "/"
    asyncio.run(utils.zapytaj_o_zgode_raz(strona.page))
    asyncio.run(utils.zapytaj_o_zgode_raz(strona.page))
    assert pytania == [("Przypomnienia na telefonie", "Zezwól")] and db.czy_zapytano_o_powiadomienia()


def test_zgoda_po_odmowie_otwiera_ustawienia_telefonu(baza, telefon):
    strona = pomoce.zbuduj_strone()
    telefon.zgoda = False
    assert asyncio.run(utils.popros_o_zgode(strona.page)) is False
    assert [n for n, _ in telefon.wywolania] == ["request_permissions", "open_settings"]


def test_probne_powiadomienie(baza, telefon):
    strona = pomoce.zbuduj_strone()
    assert asyncio.run(utils.wyslij_probne_powiadomienie(strona.page)) == "wyslane"
    ((_, pokazane),) = [w for w in telefon.wywolania if w[0] == "show"]
    assert (pokazane["id"], pokazane["title"]) == (utils.ID_PROBNEGO_POWIADOMIENIA, db.NAZWA_APLIKACJI)
    telefon.zgoda = False
    assert asyncio.run(utils.wyslij_probne_powiadomienie(strona.page)) == "bez_zgody"
    telefon.zgoda = RuntimeError("bridge")
    assert asyncio.run(utils.wyslij_probne_powiadomienie(strona.page)) == "blad"


def test_dotkniecie_otwiera_auto_kokpit_i_dzwonek(baza, monkeypatch):
    a, b = auto("Pierwsze"), auto("Drugie")
    trasy, panele = [], []
    monkeypatch.setattr(utils.powiadomienia_telefonu, "przejdz", lambda page, trasa: trasy.append(trasa))
    monkeypatch.setattr(utils.powiadomienia_telefonu, "pokaz_panel_powiadomien",
                        lambda page, state: panele.append(state.auto_id))
    strona = pomoce.zbuduj_strone()
    stan = pomoce.stan_aplikacji(a, "Pierwsze")
    stan.zakladka = 2
    strona.page._stan_powiadomien = stan
    dotknij = utils.powiadomienia_telefonu._po_dotknieciu

    dotknij(strona.page, SimpleNamespace(payload=f"auto:{b}"))
    assert (stan.auto_id, stan.auto_nazwa, stan.zakladka, trasy, panele) == (b, "Drugie", 0, ["/"], [b])
    dotknij(strona.page, SimpleNamespace(payload="auto:999"))
    assert stan.auto_id == b and panele == [b, b], "auta już nie ma — zostaje bieżące"

    strona.page.views.append(SimpleNamespace(_czy_zmieniono=lambda: True))
    dotknij(strona.page, SimpleNamespace(payload=f"auto:{a}"))
    assert stan.auto_id == b and len(trasy) == 2, "formularz z niezapisanymi zmianami zostaje"


# ============================================================================
#  APLIKACJA
# ============================================================================

@pytest.fixture
def aplikacja(baza, monkeypatch):
    monkeypatch.setattr(ft, "run", lambda *args, **kwargs: None)
    import log
    import main

    monkeypatch.setattr(log, "wlacz", lambda: True)
    monkeypatch.setitem(utils.wyglad._OSTATNI_MOTYW, "nazwa", utils.wyglad._OSTATNI_MOTYW["nazwa"])
    strona = pomoce.zbuduj_strone()
    zadania = []
    monkeypatch.setattr(type(strona.page), "run_task", lambda self, f, *a, **k: zadania.append(f))
    auto()
    main.main(strona.page)
    return SimpleNamespace(page=strona.page, zadania=zadania)


def _nazwy(zadania):
    return [getattr(f, "__name__", "") for f in zadania]


def test_start_powrot_i_wyjscie_planuja(aplikacja):
    assert "_powiadomienia_po_starcie" in _nazwy(aplikacja.zadania)
    for stan, zadanie in ((ft.AppLifecycleState.RESUME, "_powiadomienia_po_powrocie"),
                          (ft.AppLifecycleState.PAUSE, "_powiadomienia_przy_wyjsciu")):
        aplikacja.zadania.clear()
        aplikacja.page.on_app_lifecycle_state_change(SimpleNamespace(state=stan))
        assert zadanie in _nazwy(aplikacja.zadania)
    aplikacja.zadania.clear()
    aplikacja.page.on_app_lifecycle_state_change(SimpleNamespace(state=ft.AppLifecycleState.INACTIVE))
    assert not [n for n in _nazwy(aplikacja.zadania) if n.startswith("_powiadomienia")]


def _ustawienia(monkeypatch, platforma):
    from views.settings_view import UstawieniaView

    strona = pomoce.zbuduj_strone()
    strona.page.platform = platforma
    strona.page.width = audyty.SZEROKOSC_TELEFONU
    zadania = []
    monkeypatch.setattr(type(strona.page), "run_task", lambda self, f, *a, **k: zadania.append(f))
    widok = pomoce.zbuduj_widok(UstawieniaView, strona, pomoce.stan_aplikacji())
    strona.page.views.append(widok)
    strona.page.update()
    return strona, widok, zadania


def test_karta_w_ustawieniach_na_telefonie(baza, telefon, monkeypatch):
    komunikaty = []
    monkeypatch.setattr(utils, "pokaz_komunikat", lambda page, tekst, *a, **k: komunikaty.append(tekst))
    _strona, widok, zadania = _ustawienia(monkeypatch, ft.PagePlatform.ANDROID)
    napisy = pomoce.napisy(widok)
    for napis in ["Powiadomienia na telefonie", "Przypominaj o terminach", "Godzina przypomnień",
                  "Wyślij próbne powiadomienie"] + [f"{e} — {o}" for _, e, o in db.RODZAJE_POWIADOMIEN_TELEFONU]:
        assert napis in napisy, napis
    assert audyty.znajdz_uciete_napisy(widok) == []

    assert "_odswiez_zgode" in _nazwy(zadania)
    asyncio.run(widok._odswiez_zgode())
    assert widok.opis_zgody.value == "Telefon pokazuje powiadomienia aplikacji." and not widok.btn_zgody.visible
    telefon.zgoda = False
    asyncio.run(widok._odswiez_zgode())
    assert widok.btn_zgody.visible

    widok.e_godzina_powiadomien.value = "20"
    widok.e_rodzaje_powiadomien["dane"].value = False
    widok._zmien_powiadomienia()
    assert db.pobierz_godzine_powiadomien() == 20
    assert db.pobierz_rodzaje_powiadomien() == {"dokumenty", "serwis", "platnosci"}
    assert "_po_zmianie_ustawien" in _nazwy(zadania)

    widok.e_powiadomienia.value = False
    widok._przelacz_powiadomienia()
    assert db.czy_powiadomienia_telefonu() is False and "_po_przelaczeniu_powiadomien" in _nazwy(zadania)

    telefon.zgoda = True
    asyncio.run(widok._probne_powiadomienie())
    assert komunikaty == ["Wysłane — powiadomienie powinno pojawić się u góry ekranu."]


def test_karta_poza_telefonem_tylko_odsyla(baza, monkeypatch):
    _strona, widok, _zadania = _ustawienia(monkeypatch, ft.PagePlatform.WINDOWS)
    napisy = pomoce.napisy(widok)
    assert "Powiadomienia na telefonie" in napisy and "Przypominaj o terminach" not in napisy
    assert not hasattr(widok, "e_powiadomienia")


def test_ustawienia_powiadomien_naleza_do_urzadzenia(baza):
    assert db.PRZEDROSTEK_USTAWIEN_POWIADOMIEN in db.PRZEDROSTKI_USTAWIEN_URZADZENIA
    klucze = [db.KLUCZ_POWIADOMIEN_TELEFONU, db.KLUCZ_GODZINY_POWIADOMIEN, db.KLUCZ_RODZAJOW_POWIADOMIEN,
              db.KLUCZ_KOTWIC_POWIADOMIEN, db.KLUCZ_PODPISU_POWIADOMIEN, db.KLUCZ_ZGODY_POWIADOMIEN]
    assert all(k.startswith(db.PRZEDROSTEK_USTAWIEN_POWIADOMIEN) for k in klucze)
    assert {db.KLUCZ_KOTWIC_POWIADOMIEN, db.KLUCZ_PODPISU_POWIADOMIEN, db.KLUCZ_ZGODY_POWIADOMIEN} <= \
        db.USTAWIENIA_INTERFEJSU, "stan planowania nie unieważnia pamięci metryk"
    assert db.czy_powiadomienia_telefonu() and db.pobierz_godzine_powiadomien() == 9
    assert db.pobierz_rodzaje_powiadomien() == {k for k, _, _ in db.RODZAJE_POWIADOMIEN_TELEFONU}
    assert set(db.RODZAJE_POZYCJI_OSI.values()) | set(db.RODZAJE_TYPOW_DZWONKA.values()) == \
        {k for k, _, _ in db.RODZAJE_POWIADOMIEN_TELEFONU}


def test_ikona_w_zasobach_androida_i_zaleznosc(baza):
    with open(KORZEN / "pyproject.toml", "rb") as plik:
        pyproject = tomllib.load(plik)
    katalog = pyproject["tool"]["flet"]["android"]["res_dir"]
    assert katalog in pyproject["tool"]["flet"]["app"]["exclude"], "zasoby Androida nie jadą do paczki Pythona"
    for gestosc, bok in (("mdpi", 24), ("hdpi", 36), ("xhdpi", 48), ("xxhdpi", 72), ("xxxhdpi", 96)):
        obraz = Image.open(KORZEN / katalog / f"drawable-{gestosc}" / f"{utils.IKONA_POWIADOMIEN}.png")
        assert obraz.size == (bok, bok) and obraz.mode == "RGBA", gestosc
        dane = obraz.tobytes()
        widoczne = {tuple(dane[i:i + 3]) for i in range(0, len(dane), 4) if dane[i + 3]}
        assert widoczne == {(255, 255, 255)}, "Android rysuje małą ikonę z samej przezroczystości"
    zaleznosci = pyproject["project"]["dependencies"]
    wersja = next(z.split("==")[1] for z in zaleznosci if z.startswith("flet=="))
    assert f"flet-notifications=={wersja}" in zaleznosci


def test_usluga_tylko_na_androidzie_i_nie_rzuca(baza, monkeypatch):
    strona = pomoce.zbuduj_strone()
    assert utils.powiadomienia_telefonu._usluga(strona.page) is None, "komputer — bez usługi"
    strona.page.platform = ft.PagePlatform.ANDROID

    class Zepsuta:
        def __init__(self, **_argumenty):
            raise RuntimeError("bez części w Darcie")

    monkeypatch.setattr(utils.powiadomienia_telefonu.ftn, "Notifications", Zepsuta)
    utils.przygotuj_powiadomienia(strona.page, pomoce.stan_aplikacji())
    assert asyncio.run(utils.zaplanuj_powiadomienia(strona.page)) is None
