"""„Ile zostało do…” — wszystko, co w aucie ma koniec, na jednej liście od najbliższego:
dokumenty, limit przebiegu gwarancji, gwarancje napraw, podzespoły z interwałem, okrągły
przebieg, leasing i kredyt. Nic nie liczy się tu po swojemu: `terminy_pojazdu`,
`oblicz_stan_interwalu`, `gwarancje_pojazdu` i ten sam średni przebieg dzienny. Nowy
jest tylko pasek (część minionego okresu):
- dokument — rok przed terminem;
- gwarancja producenta — od pierwszej rejestracji, bez niej od zakupu, bez obu None;
- limit przebiegu — od zera; gwarancja naprawy — od wymiany, tylko trwająca;
- podzespół — licznik, który skończy się pierwszy; okrągły przebieg — od poprzedniej
  okrągłej liczby;
- leasing i kredyt — do ostatniej raty, pasek = część zapłaconych płatności
  (db/raty.py);
- dokument ze skarbca z własną datą — od wystawienia, bez niej rok przed terminem;
- pozycja „Do zrobienia” z terminem — od dnia dodania albo od licznika startowego."""

import sqlite3
from datetime import datetime
from typing import Any

from date import parsuj_date

from .stale import KLUCZE_TERMINOW_Z_OFERTA, KM_W_MILI, STATUS_POJAZDU_AKTYWNY, STATUS_POJAZDU_SPRZEDANY
from .polaczenie import polacz_baze
from .pomocnicze import _dodatnia
from .ustawienia import pobierz_prog_dni, pobierz_prog_km
from .jednostki import dystans_z_km, jednostka_dystansu
from .przebieg import oblicz_sredni_dzienny_przebieg, pobierz_aktualny_przebieg, prognoza_z_tempa
from .gwarancje import STATUS_GWARANCJI_BLISKO, gwarancje_pojazdu
from .raty import pobierz_raty, slowo_wykupu
from .do_zrobienia import terminy_do_zrobienia
from .powiadomienia import oblicz_stan_interwalu
from .pojazd import oferta_oc_ac_pojazdu, pobierz_dane_pojazdu, terminy_pojazdu
from .dokumenty import terminy_skarbca


# Okrągły przebieg: co ile jednostek z Ustawień (km albo mil). 150 000 mil jest
# okrągłe dla kogoś, kto patrzy w mile — przeliczone 241 402 km już nie.
KROK_OKRAGLEGO_PRZEBIEGU = 10000

# Status licznika podzespołu (db.oblicz_stan_interwalu) -> status odliczania.
# Lista mówi językiem terminów dokumentów (terminy_pojazdu), bo te przyszły
# pierwsze i tak liczy je Karta pojazdu.
STATUS_Z_INTERWALU = {"przeterminowane": "po_terminie", "pilne": "blisko", "ok": "ok"}

# Okrągły przebieg nie jest obowiązkiem, więc nie bywa ani „blisko”, ani „po
# terminie” — ma własny status, który ekran maluje kolorem informacji.
STATUS_INFORMACJI = "info"

# Skąd pasek dokumentu bierze początek okresu (pokazuje to podpis wiersza).
POCZATEK_ROK = "rok"
POCZATEK_REJESTRACJA = "rejestracja"
POCZATEK_ZAKUP = "zakup"


def _rok_wczesniej(dzien):
    """Ten sam dzień rok wcześniej; 29 lutego cofa się na 28."""
    try:
        return dzien.replace(year=dzien.year - 1)
    except ValueError:
        return dzien.replace(year=dzien.year - 1, day=28)


def _udzial(poczatek, koniec, dzis):
    """Jaka część okresu [poczatek, koniec] już minęła, przycięta do 0–1.
    None, gdy okres nie ma długości (początek w dniu końca albo po nim)."""
    calosc = (koniec - poczatek).days
    if calosc <= 0:
        return None
    return max(0.0, min(1.0, (dzis - poczatek).days / calosc))


def _poczatek_gwarancji(dane, koniec):
    """(data, skąd) początku gwarancji producenta albo (None, None): pierwsza
    rejestracja, a bez niej data zakupu. Data nie PRZED końcem gwarancji to literówka."""
    for kolumna, skad in (("data_pierwszej_rejestracji", POCZATEK_REJESTRACJA),
                          ("data_zakupu", POCZATEK_ZAKUP)):
        dzien = parsuj_date(dane.get(kolumna))
        if dzien != datetime.min.date() and dzien < koniec:
            return dzien, skad
    return None, None


def _pozycja(**pola):
    """Komplet kluczy pozycji — ekran i kafelek czytają je bez `.get()` na
    każdym kroku. Tytuł None: nazwa zależy od jednostki z Ustawień i składa ją
    dopiero ekran (utils.tytul_odliczania). `prog_dni` — próg przypomnienia w dniach,
    którym liczy się status (alarm wpisu w kalendarzu, db/kalendarz.py)."""
    pozycja = {
        "klucz": None, "rodzaj": None, "ikona": None, "tytul": None,
        "dni": None, "dni_sortowania": None, "data": None, "prognoza": False,
        "zostalo_km": None, "cel_km": None, "od_km": None, "udzial": None,
        "poczatek": None, "poczatek_z": None, "drugi": None, "gwarancja": None,
        "status": "ok", "trasa": None, "opis_oferty": None, "rata": None, "prog_dni": None,
        "do_zrobienia": None,
    }
    pozycja.update(pola)
    if pozycja["dni_sortowania"] is None:
        pozycja["dni_sortowania"] = pozycja["dni"]
    return pozycja


def _dokumenty(auto_id, dane, dzis):
    wynik = []
    # Notatka „najlepsza oferta OC/AC” stoi przy OC i przy AC — tam, gdzie za
    # miesiąc trzeba będzie coś kupić — i nigdzie indziej.
    oferta = oferta_oc_ac_pojazdu(dane)
    for termin in terminy_pojazdu(auto_id, dane, dzis=dzis):
        koniec = termin["data_obj"]
        if termin["klucz"] == "gwarancja":
            poczatek, skad = _poczatek_gwarancji(dane, koniec)
        else:
            poczatek, skad = _rok_wczesniej(koniec), POCZATEK_ROK
        if termin["dni"] < 0:
            udzial = 1.0
        else:
            udzial = _udzial(poczatek, koniec, dzis) if poczatek else None
        wynik.append(_pozycja(
            klucz=f"dokument:{termin['klucz']}", rodzaj="dokument", ikona=termin["klucz"],
            tytul=termin["etykieta"], dni=termin["dni"], data=koniec,
            udzial=udzial, poczatek=poczatek, poczatek_z=skad,
            status=termin["status"], trasa=f"/auto/edytuj/{auto_id}", prog_dni=termin["prog"],
            opis_oferty=oferta["zdanie"] if oferta and termin["klucz"] in KLUCZE_TERMINOW_Z_OFERTA else None,
        ))
    return wynik


def _dokumenty_skarbca(auto_id, dzis):
    wynik = []
    for d in terminy_skarbca(auto_id, dzis):
        koniec = parsuj_date(d["waznosc"])
        poczatek = parsuj_date(d["data_wystawienia"]) if d["data_wystawienia"] else None
        if poczatek is None or poczatek == datetime.min.date() or poczatek >= koniec:
            poczatek = _rok_wczesniej(koniec)
        wynik.append(_pozycja(
            klucz=f"skarbiec:{d['id']}", rodzaj="skarbiec", ikona=d["rodzaj"], tytul=d["tytul_pelny"],
            dni=d["dni"], data=koniec, poczatek=poczatek,
            udzial=1.0 if d["dni"] < 0 else _udzial(poczatek, koniec, dzis),
            status=d["status"], trasa="/dokumenty", prog_dni=d["prog"],
        ))
    return wynik


def _limit_gwarancji(auto_id, dane, przebieg, sredni_dzienny, prog_km, dzis):
    """Limit przebiegu gwarancji. Bez znanego przebiegu nie ma czego odliczać:
    „zostało 150 000 km” przy pustym liczniku byłoby liczbą z niczego."""
    limit = _dodatnia(dane.get("gwarancja_przebieg"))
    if not limit or not przebieg:
        return []
    zostalo = limit - przebieg
    dni, data = prognoza_z_tempa(zostalo, sredni_dzienny, dzis)
    status = "po_terminie" if zostalo < 0 else ("blisko" if zostalo <= prog_km else "ok")
    return [_pozycja(
        klucz="dokument:gwarancja_km", rodzaj="gwarancja_km", ikona="gwarancja",
        dni=dni, data=data, prognoza=True, zostalo_km=zostalo, cel_km=limit, od_km=0,
        udzial=max(0.0, min(1.0, przebieg / limit)), status=status,
        trasa=f"/auto/edytuj/{auto_id}",
    )]


def _podzespoly(auto_id, przebieg, sredni_dzienny, prog_km, prog_dni, dzis):
    """Jeden wiersz na podzespół — licznikiem, który skończy się pierwszy, bo to
    on jest terminem (ta sama zasada, co w powiadomieniu i na karcie w Serwisie).
    Drugi licznik jedzie obok jako `drugi`. Podzespół bez interwału albo bez
    pierwszej wymiany nie ma licznika i na liście go nie ma."""
    with polacz_baze() as conn:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute(
            "SELECT id, nazwa, data, przebieg, interwal_km, interwal_miesiace, prog_km, prog_dni FROM zadania "
            "WHERE auto_id=? AND (interwal_km IS NOT NULL OR interwal_miesiace IS NOT NULL) ORDER BY nazwa, id",
            (auto_id,)
        )
        zadania = c.fetchall()

    wynik = []
    for zadanie in zadania:
        stan = oblicz_stan_interwalu(zadanie, przebieg, sredni_dzienny,
                                     prog_km=prog_km, prog_dni=prog_dni, dzis=dzis)
        if not stan["pierwsze"]:
            continue
        licznik = stan[stan["pierwsze"]]
        drugi = stan["czas" if stan["pierwsze"] == "km" else "km"]
        czy_km = licznik["rodzaj"] == "km"
        # Kilometry bez średniego przebiegu nie mają daty. Termin drugiego,
        # czasowego licznika jest wtedy granicą, której podzespół na pewno nie
        # przekroczy (kilometry skończą się PRZED nim) — lepsze miejsce na
        # liście niż sam koniec, gdzie stoją rzeczy bez żadnej daty.
        dni_sortowania = licznik["dni"]
        if dni_sortowania is None and drugi and drugi["zostalo"] >= 0:
            dni_sortowania = drugi["dni"]
        wynik.append(_pozycja(
            klucz=f"podzespol:{zadanie['id']}", rodzaj="podzespol", ikona="podzespol",
            tytul=zadanie["nazwa"], dni=licznik["dni"], dni_sortowania=dni_sortowania,
            data=licznik["data"], prognoza=licznik["prognoza"],
            zostalo_km=licznik["zostalo"] if czy_km else None,
            udzial=max(0.0, min(1.0, licznik["zuzycie"])), drugi=drugi,
            status=STATUS_Z_INTERWALU.get(licznik["status"], "ok"),
            trasa=f"/historia/{zadanie['id']}", prog_dni=_dodatnia(zadanie["prog_dni"]) or int(prog_dni),
        ))
    return wynik


def _gwarancje_napraw(auto_id, przebieg, sredni_dzienny, prog_km, prog_dni, dzis):
    """Jeden wiersz na gwarancję naprawy, która jeszcze trwa — limitem, który
    skończy się pierwszy (jak podzespół). Pełny stan gwarancji jedzie obok
    w `gwarancja`: podpis wiersza pokazuje oba limity i dzień wymiany."""
    wynik = []
    for g in gwarancje_pojazdu(auto_id, dzis=dzis, aktualny_przebieg=przebieg,
                               sredni_dzienny=sredni_dzienny, prog_dni=prog_dni, prog_km=prog_km):
        po_km = g["pierwsze"] == "przebieg"
        wynik.append(_pozycja(
            klucz=f"gwarancja:{g['historia_id']}", rodzaj="gwarancja_naprawy", ikona="gwarancja_naprawy",
            tytul=f"{g['nazwa']} — gwarancja",
            dni=g["dni_km"] if po_km else g["dni"], dni_sortowania=g["dni_do_konca"],
            data=g["data_km"] if po_km else g["koniec"], prognoza=po_km,
            zostalo_km=g["zostalo_km"] if po_km else None,
            cel_km=g["limit_km"], od_km=g["przebieg_wymiany"],
            udzial=g["udzial"], poczatek=g["data_wymiany"], gwarancja=g,
            status="blisko" if g["status"] == STATUS_GWARANCJI_BLISKO else "ok",
            trasa=f"/historia/{g['zadanie_id']}", prog_dni=prog_dni,
        ))
    return wynik


def _raty(auto_id, prog_dni, dzis):
    """Jedna pozycja na umowę leasingu albo kredytu, która jeszcze trwa: do
    ostatniej raty, a gdy zostaje sam wykup — do wykupu (ten sam termin). Pasek
    to część ZAPŁACONYCH płatności, nie upływ czasu — nieodhaczona rata
    zostaje na nim widoczna. Pełny harmonogram jedzie obok w `rata`."""
    wynik = []
    for umowa in pobierz_raty(auto_id, dzis=dzis):
        h = umowa["harmonogram"]
        if not h["kompletna"] or h["zakonczona"]:
            continue
        koniec = h["data_ostatniej_raty"]
        dni = (koniec - dzis).days
        nazwa = str(umowa["nazwa"] or "").strip()
        cel = slowo_wykupu(umowa["typ"]) if h["zostalo_rat"] == 0 else "ostatnia rata"
        wynik.append(_pozycja(
            klucz=f"rata:{umowa['id']}", rodzaj="rata", ikona=umowa["typ"],
            tytul=f"{nazwa} — {cel}" if nazwa else cel[:1].upper() + cel[1:],
            dni=dni, data=koniec, udzial=h["udzial"], rata=h,
            status="po_terminie" if dni < 0 else ("blisko" if dni <= prog_dni else "ok"),
            trasa="/raty", prog_dni=prog_dni,
        ))
    return wynik


def _do_zrobienia(auto_id, przebieg, sredni_dzienny, prog_dni, dzis):
    """Jeden wiersz na aktywną pozycję „Do zrobienia” z terminem — licznikiem, który skończy
    się pierwszy (dzień albo przebieg, jak podzespół). Cała pozycja jedzie obok w `do_zrobienia`."""
    wynik = []
    for t in terminy_do_zrobienia(auto_id, przebieg or None, sredni_dzienny, prog_dni, dzis):
        po_km = t["pierwsze"] == "km"
        wynik.append(_pozycja(
            klucz=f"do_zrobienia:{t['id']}", rodzaj="do_zrobienia", ikona="do_zrobienia", tytul=t["tytul"],
            dni=t["dni_km"] if po_km else t["dni"],
            # Przebieg bez prognozy staje na liście dniem swojego terminu, gdy pozycja go ma.
            dni_sortowania=t["dni_km"] if po_km and t["dni_km"] is not None else t["dni"],
            data=t["data_km"] if po_km else t["termin"], prognoza=po_km,
            zostalo_km=t["zostalo_km"] if po_km else None, cel_km=t["termin_km"], od_km=t["start_km"],
            udzial=t["udzial"], poczatek=t["utworzono"], do_zrobienia=t, status=t["status"],
            trasa="/do-zrobienia/lista", prog_dni=t["prog_dni"],
        ))
    return wynik


def _okragly_przebieg(przebieg, sredni_dzienny, dzis):
    """Najbliższa wielokrotność KROK_OKRAGLEGO_PRZEBIEGU w jednostce z Ustawień.
    Stan dokładnie na okrągłej liczbie celuje już w następną."""
    if not przebieg:
        return []
    j = jednostka_dystansu()
    teraz = dystans_z_km(przebieg, j)
    krok = KROK_OKRAGLEGO_PRZEBIEGU
    cel = (int(teraz // krok) + 1) * krok
    na_km = KM_W_MILI if j == "mi" else 1
    cel_km = cel * na_km
    zostalo = cel_km - przebieg
    dni, data = prognoza_z_tempa(zostalo, sredni_dzienny, dzis)
    return [_pozycja(
        klucz="przebieg", rodzaj="przebieg", ikona="przebieg",
        dni=dni, data=data, prognoza=True, zostalo_km=zostalo,
        cel_km=cel_km, od_km=(cel - krok) * na_km,
        udzial=max(0.0, min(1.0, (teraz - (cel - krok)) / krok)),
        status=STATUS_INFORMACJI, trasa="/przebieg",
    )]


def _klucz_kolejnosci(pozycja):
    """Po terminie na górze (najdawniej przeterminowane pierwsze), dalej od
    najbliższej daty, na końcu to, czego nie da się umieścić w kalendarzu. Przy
    remisie wyżej staje to, co zjadło większą część swojego okresu."""
    dni = pozycja["dni_sortowania"]
    zjedzone = -(pozycja["udzial"] or 0.0)
    if pozycja["status"] == "po_terminie":
        return (0, dni if dni is not None else 0, zjedzone)
    if dni is not None:
        return (1, dni, zjedzone)
    return (2, 0, zjedzone)


def odliczania_pojazdu(auto_id, dzis=None) -> list[dict[str, Any]]:
    """Odliczania pojazdu od najbliższego; sprzedane auto — pusta lista. Klucze pozycji:
    - klucz, rodzaj
      („dokument”/„skarbiec”/„gwarancja_km”/„gwarancja_naprawy”/„podzespol”/„przebieg”/„rata”/
      „do_zrobienia”),
      ikona, tytul (None, gdy nazwa zależy od jednostki), trasa;
    - dni (ujemne: po terminie; None: nie wiadomo), data, prognoza;
    - zostalo_km, cel_km, od_km; udzial (0–1, None bez początku), poczatek, poczatek_z;
    - drugi (drugi licznik podzespołu), gwarancja (stan gwarancji naprawy), status
      („po_terminie”/„blisko”/„ok”/„info”), opis_oferty (OC i AC), rata (harmonogram
      umowy), prog_dni (próg przypomnienia, None przy kilometrach), do_zrobienia (pozycja
      z db.terminy_do_zrobienia)."""
    if not auto_id:
        return []
    dane = pobierz_dane_pojazdu(auto_id)
    if not dane or str(dane.get("status") or STATUS_POJAZDU_AKTYWNY) == STATUS_POJAZDU_SPRZEDANY:
        return []

    dzis = dzis or datetime.now().date()
    przebieg = pobierz_aktualny_przebieg(auto_id) or 0
    sredni_dzienny = oblicz_sredni_dzienny_przebieg(auto_id) if przebieg else None
    prog_km = pobierz_prog_km()
    prog_dni = pobierz_prog_dni()

    wynik = (
        _dokumenty(auto_id, dane, dzis)
        + _dokumenty_skarbca(auto_id, dzis)
        + _limit_gwarancji(auto_id, dane, przebieg, sredni_dzienny, prog_km, dzis)
        + _gwarancje_napraw(auto_id, przebieg, sredni_dzienny, prog_km, prog_dni, dzis)
        + _podzespoly(auto_id, przebieg, sredni_dzienny, prog_km, prog_dni, dzis)
        + _raty(auto_id, prog_dni, dzis)
        + _do_zrobienia(auto_id, przebieg, sredni_dzienny, prog_dni, dzis)
        + _okragly_przebieg(przebieg, sredni_dzienny, dzis)
    )
    wynik.sort(key=_klucz_kolejnosci)
    return wynik


__all__ = [
    "KROK_OKRAGLEGO_PRZEBIEGU",
    "POCZATEK_REJESTRACJA",
    "POCZATEK_ROK",
    "POCZATEK_ZAKUP",
    "STATUS_INFORMACJI",
    "STATUS_Z_INTERWALU",
    "odliczania_pojazdu",
]
