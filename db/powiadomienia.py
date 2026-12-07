"""Przypomnienia, odkładanie i wyciszanie powiadomień."""

import json
import sqlite3
from date import parsuj_date
from datetime import datetime, timedelta
from typing import Any

from .stale import (
    KLUCZE_TERMINOW_Z_OFERTA, PROG_ILOSC_MAGAZYNU_DOMYSLNY, STATUS_POJAZDU_SPRZEDANY, TERMINY_DOKUMENTOW,
)
from .pamiec import z_pamieci
from .polaczenie import polacz_baze
from .pomocnicze import _dodatnia, liczba_z_odmiana, oferta_w_jednej_linii, opis_terminu_dni, zdanie_oferty_oc_ac
from .ustawienia import (
    _klucz_widzianych_powiadomien, pobierz_prog_dni, pobierz_prog_dni_dokumentu, pobierz_prog_km,
    pobierz_ustawienie, usun_ustawienie, zapisz_ustawienie,
)
from .jednostki import slowo_dystansu, tekst_dystansu
from .synchronizacja import czy_moge_dodawac
from .przebieg import (oblicz_sredni_dzienny_przebieg, pobierz_aktualny_przebieg, prognoza_z_tempa,
                       swiezosc_licznika)
from .gwarancje import STATUS_GWARANCJI_BLISKO, gwarancje_pojazdu, linie_przypomnienia_gwarancji
from .szkice import DNI_PRZYPOMNIENIA_SZKICU, podsumowanie_szkicow
from .raty import KOLUMNY_UMOWY, czy_rata, opis_postepu_umowy
from .kopie import stan_kopii_zapasowej
from .ewidencja import nazwa_miesiaca, przypomnienie_ewidencji, tekst_km_przejazdu
from .dokumenty import terminy_skarbca
from .dolewki import sygnaly_plynow
from .do_zrobienia import terminy_do_zrobienia
from .opony import sygnaly_opon
from .zdrowie_danych import przeglad_danych_nalezny


# ============================================================================
# INTERWAŁ PODZESPOŁU — DWA LICZNIKI, JEDEN TERMIN
# ============================================================================
# „15 000 km albo 12 miesięcy” to dwa liczniki naraz; decyduje ten, który skończy się
# PIERWSZY. Liczą się TYLKO tutaj — powiadomienie i karta podzespołu w Serwisie mówią te
# same liczby.

# Miesiąc interwału w dniach. Ta sama wartość, co od zawsze w tym liczeniu —
# zmiana przesunęłaby termin wszystkim podzespołom naraz.
DNI_W_MIESIACU_INTERWALU = 30.5

# Kolejność statusów od najlżejszego. Status podzespołu to najgorszy z jego
# liczników; ta sama skala mówi dzwonkowi, czy powiadomienie się pogorszyło.
WAGA_STATUSU_POWIADOMIENIA = {"ok": 0, "pilne": 1, "przeterminowane": 2}


def _pole(wiersz, nazwa):
    """sqlite3.Row i słownik czytane tak samo: powiadomienia dostają wiersze
    prosto z kursora, zakładka Serwis — słowniki."""
    try:
        return wiersz[nazwa]
    except (KeyError, IndexError):
        return None


def _status_licznika(zostalo, prog):
    if zostalo < 0:
        return "przeterminowane"
    return "pilne" if zostalo <= prog else "ok"


def oblicz_stan_interwalu(zadanie, aktualny_przebieg, sredni_dzienny_przebieg=None,
                          prog_km=None, prog_dni=None, dzis=None) -> dict[str, Any]:
    """Oba liczniki interwału podzespołu (`zadanie` — wiersz `zadania`) i który
    nadejdzie pierwszy.
    - „km”, „czas” — licznik albo None: rodzaj, zostalo (ujemne: po terminie), interwal,
      zuzycie, prog, status, dni, data, prognoza;
    - „pierwsze” — „km”, „czas” albo None; „status” — najgorszy albo None.
    Progi są dwa, ale rozstrzygają RAZEM: pilny, gdy KTÓRYKOLWIEK licznik wszedł w swoje
    okno."""
    dzis = dzis or datetime.now().date()
    if prog_km is None:
        prog_km = pobierz_prog_km()
    if prog_dni is None:
        prog_dni = pobierz_prog_dni()
    prog_km_z = _dodatnia(_pole(zadanie, "prog_km")) or int(prog_km)
    prog_dni_z = _dodatnia(_pole(zadanie, "prog_dni")) or int(prog_dni)

    km = None
    interwal_km = _dodatnia(_pole(zadanie, "interwal_km"))
    przebieg_wymiany = _dodatnia(_pole(zadanie, "przebieg"))
    przebieg_teraz = _dodatnia(aktualny_przebieg)
    if interwal_km and przebieg_wymiany and przebieg_teraz:
        zostalo_km = przebieg_wymiany + interwal_km - przebieg_teraz
        # Prognoza tylko przed terminem i jednym wzorem w całej aplikacji (prognoza_z_tempa) —
        # inaczej karta i powiadomienie rozjechałyby się o dzień.
        dni_km, data_km = prognoza_z_tempa(zostalo_km, sredni_dzienny_przebieg, dzis)
        km = {
            "rodzaj": "km", "zostalo": zostalo_km, "interwal": interwal_km,
            "zuzycie": (interwal_km - zostalo_km) / interwal_km,
            "prog": prog_km_z, "status": _status_licznika(zostalo_km, prog_km_z),
            "dni": dni_km, "data": data_km, "prognoza": True,
        }

    czas = None
    try:
        interwal_dni = int(float(_pole(zadanie, "interwal_miesiace") or 0) * DNI_W_MIESIACU_INTERWALU)
    except (TypeError, ValueError):
        interwal_dni = 0
    data_wymiany = parsuj_date(_pole(zadanie, "data"))
    if interwal_dni > 0 and data_wymiany != datetime.min.date():
        termin = data_wymiany + timedelta(days=interwal_dni)
        zostalo_dni = (termin - dzis).days
        czas = {
            "rodzaj": "czas", "zostalo": zostalo_dni, "interwal": interwal_dni,
            "zuzycie": (interwal_dni - zostalo_dni) / interwal_dni,
            "prog": prog_dni_z, "status": _status_licznika(zostalo_dni, prog_dni_z),
            "dni": zostalo_dni, "data": termin, "prognoza": False,
        }

    if km is None and czas is None:
        return {"km": None, "czas": None, "pierwsze": None, "status": None}

    if km is None or czas is None:
        pierwsze = "km" if km is not None else "czas"
    elif km["zostalo"] < 0 or czas["zostalo"] < 0:
        # Licznik po terminie wyprzedza każdy, który jeszcze biegnie. Oba po
        # terminie: kiedy dokładnie skończyły się kilometry, nie wiadomo (średnia
        # mówi o dzisiejszym tempie, nie o tamtym), więc rozstrzyga to, który
        # interwał przekroczono o większą część.
        if km["zostalo"] >= 0:
            pierwsze = "czas"
        elif czas["zostalo"] >= 0:
            pierwsze = "km"
        else:
            pierwsze = "km" if km["zuzycie"] > czas["zuzycie"] else "czas"
    elif km["dni"] is not None:
        # Kilometry przełożone na dni: porównujemy te same dni, które widać
        # w prognozie. Remis rozstrzyga większa zużyta część interwału.
        pierwsze = "km" if (km["dni"], -km["zuzycie"]) < (czas["dni"], -czas["zuzycie"]) else "czas"
    else:
        # Bez średniego przebiegu nie ma prognozy daty. Porównanie zużytych
        # części interwału to wtedy ta sama prognoza, tylko liczona tempem jazdy
        # od ostatniej wymiany: kilometry skończą się pierwsze dokładnie wtedy,
        # gdy zjadły większą część swojego interwału niż czas swojego.
        pierwsze = "km" if km["zuzycie"] > czas["zuzycie"] else "czas"

    liczniki = [licznik for licznik in (km, czas) if licznik is not None]
    status = max((licznik["status"] for licznik in liczniki), key=WAGA_STATUSU_POWIADOMIENIA.get)
    return {"km": km, "czas": czas, "pierwsze": pierwsze, "status": status}


def pobierz_powiadomienia(auto_id, prog_km=None, prog_dni=None, pomin_wyciszone=True) -> list[dict[str, Any]]:
    """Każde powiadomienie ma 'klucz' — stabilny identyfikator (typ + ID źródła), nie
    treść. pomin_wyciszone=False zwraca też odłożone (sekcja „Odkładane”). Z progami z
    Ustawień wynik żyje w pamięci do zapisu (db/pamiec.py); jawny próg to podgląd
    liczony zawsze od nowa."""
    if not auto_id:
        return []
    if prog_km is None and prog_dni is None:
        klucz = "powiadomienia" if pomin_wyciszone else "powiadomienia:z_odlozonymi"
        return z_pamieci(klucz, auto_id, lambda: _policz_powiadomienia(auto_id, None, None, pomin_wyciszone))
    return _policz_powiadomienia(auto_id, prog_km, prog_dni, pomin_wyciszone)


def _policz_powiadomienia(auto_id, prog_km, prog_dni, pomin_wyciszone):
    if prog_km is None: prog_km = pobierz_prog_km()
    prog_dni_wymuszony = prog_dni is not None
    if prog_dni is None: prog_dni = pobierz_prog_dni()

    wyniki = []
    dzis = datetime.now().date()
    aktualny_przebieg = pobierz_aktualny_przebieg(auto_id) or 0
    sredni_dzienny_przebieg = oblicz_sredni_dzienny_przebieg(auto_id)

    with polacz_baze() as conn:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()

        c.execute(
            "SELECT id, nazwa, data, przebieg, interwal_km, interwal_miesiace, prog_km, prog_dni FROM zadania "
            "WHERE auto_id=? AND (interwal_km IS NOT NULL OR interwal_miesiace IS NOT NULL)",
            (auto_id,)
        )
        for z in c.fetchall():
            # Jedno powiadomienie na podzespół i JEDEN termin wynikowy: najpierw
            # licznik, który skończy się pierwszy, pod nim drugi — nawet jeśli
            # sam jeszcze nie wszedł w swój próg (patrz oblicz_stan_interwalu).
            stan = oblicz_stan_interwalu(z, aktualny_przebieg, sredni_dzienny_przebieg,
                                         prog_km=prog_km, prog_dni=prog_dni, dzis=dzis)
            if stan["status"] not in ("pilne", "przeterminowane"):
                continue
            import utils
            linie = utils.linie_opisu_interwalu(stan)
            wyniki.append({
                "typ": "podzespol", "tytul": z["nazwa"], "opis": utils.polacz_linie_opisu(linie),
                # Te same zdania osobno — panel powiadomień stawia je w dwóch
                # wierszach, żeby licznik, który przyjdzie pierwszy, stał na górze.
                "linie_opisu": linie,
                "status": stan["status"], "trasa": f"/historia/{z['id']}",
                "klucz": f"podzespol:{z['id']}",
            })

        kolumny_terminow = ", ".join(kol for _, kol, _ in TERMINY_DOKUMENTOW)
        c.execute(
            f"SELECT {kolumny_terminow}, gwarancja_przebieg, status, oferta_oc_ac, oferta_oc_ac_data "
            "FROM samochody WHERE id=?",
            (auto_id,)
        )
        w = c.fetchone()
        if w:
            # Każdy termin ma własny próg wyprzedzenia (Ustawienia → „Progi
            # powiadomień”); nieruszony termin dziedziczy wspólny prog_dni.
            # prog_dni podany jawnie w wywołaniu nadal wygrywa ze wszystkim —
            # służy do podglądu „co by było, gdyby” bez ruszania ustawień.
            for klucz, kolumna, etykieta in TERMINY_DOKUMENTOW:
                txt = w[kolumna]
                if not txt:
                    continue
                d_w = parsuj_date(txt)
                if d_w == datetime.min.date():
                    continue
                prog_terminu = prog_dni if prog_dni_wymuszony else pobierz_prog_dni_dokumentu(klucz)
                zost_dni = (d_w - dzis).days
                if zost_dni <= prog_terminu:
                    s = "przeterminowane" if zost_dni < 0 else "pilne"
                    opis = opis_terminu_dni(zost_dni)
                    powiadomienie = {
                        "typ": "dokument", "tytul": etykieta, "opis": opis,
                        "status": s, "trasa": f"/auto/edytuj/{auto_id}",
                        "klucz": f"dokument:{klucz}",
                    }
                    # Kończąca się polisa przypomina ofertę z poprzedniego porównania:
                    # `oferta` w jednej linii (kafel „Termin”), `opis_oferty` z datą
                    # (panel). Sygnatura „widziane” ze statusu — zmiana notatki nie
                    # zapala odznaki.
                    if klucz in KLUCZE_TERMINOW_Z_OFERTA:
                        oferta = oferta_w_jednej_linii(w["oferta_oc_ac"])
                        if oferta:
                            powiadomienie["oferta"] = oferta
                            powiadomienie["opis_oferty"] = zdanie_oferty_oc_ac(
                                w["oferta_oc_ac"], w["oferta_oc_ac_data"])
                    wyniki.append(powiadomienie)

            # Dokumenty skarbca z własną datą (gwarancja akumulatora, karta parkingowa) — próg
            # „Inne dokumenty pojazdu”. Te z datą Karty pojazdu przypomniały się wyżej.
            if w["status"] != STATUS_POJAZDU_SPRZEDANY:
                for d in terminy_skarbca(auto_id, dzis):
                    if d["dni"] > (prog_dni if prog_dni_wymuszony else d["prog"]):
                        continue
                    wyniki.append({
                        "typ": "dokument", "tytul": d["tytul_pelny"], "opis": opis_terminu_dni(d["dni"]),
                        "status": "przeterminowane" if d["dni"] < 0 else "pilne",
                        "trasa": "/dokumenty", "klucz": f"skarbiec:{d['id']}",
                    })

            # Gwarancja ma dwa niezależne limity — datę i przebieg. Kilometry
            # potrafią się skończyć długo przed datą, więc liczymy je osobno.
            limit_km = w["gwarancja_przebieg"]
            if limit_km:
                zost_km_gw = int(limit_km) - aktualny_przebieg
                if zost_km_gw <= prog_km:
                    s = "przeterminowane" if zost_km_gw < 0 else "pilne"
                    opis = (f"Przekroczono limit o {tekst_dystansu(abs(zost_km_gw))}" if zost_km_gw < 0
                            else f"Zostało {tekst_dystansu(zost_km_gw)} do końca gwarancji")
                    wyniki.append({
                        "typ": "dokument", "tytul": f"Gwarancja (limit {slowo_dystansu()})", "opis": opis,
                        "status": s, "trasa": f"/auto/edytuj/{auto_id}",
                        "klucz": "dokument:gwarancja_km",
                    })

            # Gwarancje napraw w progu przypomnienia (te same progi, co podzespoły):
            # „sprawdź część, zanim minie”. Po końcu gwarancji nie ma już czego
            # zrobić, więc powiadomienie znika, zamiast wisieć jako „po terminie”.
            # Sprzedane auto nie przypomina — gwarancja pojechała z kupującym.
            if w["status"] != STATUS_POJAZDU_SPRZEDANY:
                for g in gwarancje_pojazdu(auto_id, dzis=dzis, aktualny_przebieg=aktualny_przebieg,
                                           sredni_dzienny=sredni_dzienny_przebieg,
                                           prog_dni=prog_dni, prog_km=prog_km):
                    if g["status"] != STATUS_GWARANCJI_BLISKO:
                        continue
                    linie = linie_przypomnienia_gwarancji(g)
                    wyniki.append({
                        "typ": "gwarancja", "tytul": f"Gwarancja: {g['nazwa']}",
                        "opis": " • ".join([linie[0]] + [linia[:1].lower() + linia[1:] for linia in linie[1:]]),
                        "linie_opisu": linie,
                        "status": "pilne", "trasa": f"/historia/{g['zadanie_id']}",
                        "klucz": f"gwarancja:{g['historia_id']}",
                    })
        # Wydatki cykliczne (raty, abonamenty, ubezpieczenia ratalne) — termin
        # liczy się jak dla dokumentów, ale akcją jest "Zapłacone", nie przejście
        # do formularza (stąd "trasa": None).
        c.execute(
            "SELECT id, nazwa, kwota, nastepna_data, okres_dni, czy_koszt, typ, "
            f"{', '.join(KOLUMNY_UMOWY)} FROM wydatki_cykliczne WHERE auto_id=?",
            (auto_id,)
        )
        for wc in c.fetchall():
            d_wc = parsuj_date(wc["nastepna_data"])
            if d_wc == datetime.min.date():
                continue
            zost_dni = (d_wc - dzis).days
            # Próg wydatku cyklicznego ograniczony częścią jego WŁASNEGO okresu —
            # inaczej pozycja co 30 dni przy progu 30 dni byłaby pilna przez cały cykl,
            # a „Zapłacone” od razu wracałoby jako to samo powiadomienie.
            wlasny_prog = max(1, int(wc["okres_dni"] or 30) // 3)
            prog_efektywny = min(prog_dni, wlasny_prog)
            if zost_dni <= prog_efektywny:
                s = "przeterminowane" if zost_dni < 0 else "pilne"
                opis = opis_terminu_dni(zost_dni)
                if czy_rata(wc["typ"]):
                    # Rata z umowy mówi, KTÓRA to płatność: „rata 13 z 48”
                    # albo „wykup” — przy ostatniej to różnica kilkunastu tysięcy.
                    opis = f"{opis} • {opis_postepu_umowy(dict(wc))}"
                # "typ_cykliczny" niesie rodzaj wpisu (wydatek / opony), żeby panel
                # mógł dać sezonowej zmianie opon własną ikonę i własny podpis
                # przycisku ("Zmieniono") zamiast "Zapłacone".
                wyniki.append({
                    "typ": "cykliczny", "tytul": wc["nazwa"], "opis": opis,
                    "status": s, "trasa": None, "wydatek_id": wc["id"],
                    "czy_koszt": bool(wc["czy_koszt"]),
                    "typ_cykliczny": str(wc["typ"] or "wydatek").strip() or "wydatek",
                    "klucz": f"cykliczny:{wc['id']}",
                })

        # Niski stan magazynu (części i płyny) — indywidualny próg per pozycja,
        # z fallbackiem na wspólną wartość domyślną dla starszych wpisów bez własnego progu.
        import utils
        c.execute(
            "SELECT id, nazwa, ilosc, jednostka, prog_ostrzezenia FROM magazyn_czesci WHERE auto_id=?",
            (auto_id,)
        )
        for m in c.fetchall():
            prog_wlasny = m["prog_ostrzezenia"]
            prog_magazynu = float(prog_wlasny) if prog_wlasny is not None else PROG_ILOSC_MAGAZYNU_DOMYSLNY
            ilosc_m = float(m["ilosc"] or 0)
            if ilosc_m <= prog_magazynu:
                s = "przeterminowane" if ilosc_m <= 0 else "pilne"
                jednostka_m = m["jednostka"] or "szt"
                opis = "Brak na stanie" if ilosc_m <= 0 else f"Zostało {utils.tekst_ilosci(ilosc_m)} {jednostka_m}"
                wyniki.append({
                    "typ": "magazyn", "tytul": m["nazwa"], "opis": opis,
                    "status": s, "trasa": "/magazyn/czesci",
                    "klucz": f"magazyn:{m['id']}",
                })

    # Zużycie oleju (wysokie albo rosnące) i ubytek płynu w układzie zamkniętym — o stanie auta,
    # więc przed przypomnieniami o danych. Sprzedane auto już nie przypomina.
    if not (w and w["status"] == STATUS_POJAZDU_SPRZEDANY):
        wyniki.extend(_powiadomienia_do_zrobienia(auto_id, aktualny_przebieg, sredni_dzienny_przebieg, prog_dni, dzis))
        wyniki.extend(sygnaly_plynow(auto_id, dzis))
        # Bieżnik zamontowanych opon poniżej progu sezonu i opony po 10 latach od produkcji.
        wyniki.extend(sygnaly_opon(auto_id))

    # Stan licznika na końcu: przy tym samym statusie prawdziwe terminy stoją
    # nad nim (sortowanie niżej jest stabilne), więc kafel „Termin” pokaże go
    # dopiero wtedy, gdy nic innego nie goni.
    przypomnienie = _powiadomienie_o_odczycie(auto_id, dzis, aktualny_przebieg, sredni_dzienny_przebieg)
    if przypomnienie:
        wyniki.append(przypomnienie)
    # Paragony do wpisania — też o danych, nie o aucie, więc na samym końcu.
    szkice = _powiadomienie_o_szkicach(auto_id)
    if szkice:
        wyniki.append(szkice)
    # Ewidencja przebiegu za poprzedni miesiąc czeka na stan licznika z jego
    # ostatniego dnia — o danych, więc obok paragonów.
    ewidencja = _powiadomienie_o_ewidencji(auto_id, dzis)
    if ewidencja:
        wyniki.append(ewidencja)
    # Przegląd zdrowia danych raz na kwartał — o danych, więc też na końcu.
    zdrowie = None if w and w["status"] == STATUS_POJAZDU_SPRZEDANY else _powiadomienie_o_zdrowiu_danych(auto_id, dzis)
    if zdrowie:
        wyniki.append(zdrowie)
    # Kopia zapasowa — o urządzeniu, nie o aucie ani o danych pojazdu.
    kopia = _powiadomienie_o_kopii(auto_id)
    if kopia:
        wyniki.append(kopia)

    kolejnosc = {"przeterminowane": 0, "pilne": 1}

    wyniki.sort(key=lambda w: kolejnosc.get(w["status"], 2))

    if pomin_wyciszone:
        wyciszone = pobierz_wyciszone_klucze(auto_id)
        wyniki = [w for w in wyniki if klucz_drzemki(w) not in wyciszone]
    return wyniki


# ============================================================================
# PRZYPOMNIENIE O ODCZYCIE LICZNIKA
# ============================================================================
# Prognozy kilometrowe liczą się z ostatniego znanego przebiegu. `klucz` ma numer okresu
# ciszy („licznik:2026-08-20:2”) — odznaka raz na okres; `klucz_drzemki` to cały cykl od
# ostatniego wpisu („licznik:2026-08-20”) — drzemka trwa mimo nowego okresu, a nowy wpis
# zaczyna cykl od nowa.


def klucz_drzemki(powiadomienie):
    """Klucz, pod którym powiadomienie się odkłada — zwykle ten sam co
    'klucz'. Inny ma tylko przypomnienie o liczniku (patrz wyżej)."""
    return powiadomienie.get("klucz_drzemki") or powiadomienie.get("klucz")


def _powiadomienie_o_odczycie(auto_id, dzis, aktualny_przebieg=None, sredni_dzienny_przebieg=None):
    """Powiadomienie „Odczyt licznika” albo None. Rola „tylko podgląd” go nie
    dostaje: niczego nie wpisze, a licznik dostarcza jej właściciel."""
    if not czy_moge_dodawac(auto_id):
        return None
    swiezosc = swiezosc_licznika(auto_id, dzis=dzis, aktualny_przebieg=aktualny_przebieg or None,
                                 sredni_dzienny=sredni_dzienny_przebieg)
    if not swiezosc or not swiezosc["nieswiezy"]:
        return None

    import utils
    linie = utils.linie_opisu_odczytu(swiezosc)
    if swiezosc["data"] is None:
        klucz_cyklu = klucz = "licznik:brak"
    else:
        klucz_cyklu = f"licznik:{swiezosc['data'].isoformat()}"
        klucz = f"{klucz_cyklu}:{swiezosc['okres']}"
    return {
        "typ": "licznik", "tytul": "Odczyt licznika",
        "opis": utils.polacz_linie_opisu(linie), "linie_opisu": linie,
        "status": "pilne", "trasa": "/przebieg",
        "klucz": klucz, "klucz_drzemki": klucz_cyklu,
    }


# ============================================================================
# PARAGONY DO WPISANIA (kolejka szkiców, db/szkice.py)
# ============================================================================
# Baner na kokpicie od pierwszego szkicu, dzwonek dopiero, gdy najstarszy leży
# DNI_PRZYPOMNIENIA_SZKICU dni. Klucz = id najstarszego szkicu (nowy paragon nie zapala
# odznaki drugi raz); drzemka trzyma się tego szkicu.

def _powiadomienia_do_zrobienia(auto_id, przebieg, sredni_dzienny, prog_dni, dzis):
    """Pozycje „Do zrobienia” po terminie albo blisko niego (dzień lub przebieg) — te same,
    które lista maluje na ostrzegawczo (db.terminy_do_zrobienia)."""
    wyniki = []
    for t in terminy_do_zrobienia(auto_id, przebieg or None, sredni_dzienny, prog_dni, dzis):
        if t["status"] == "ok":
            continue
        if t["pierwsze"] == "km":
            zostalo = t["zostalo_km"]
            zdanie = (f"Zostało {tekst_dystansu(zostalo)}" if zostalo > 0
                      else f"Przekroczono o {tekst_dystansu(-zostalo)}" if zostalo < 0 else "Przebieg terminu osiągnięty")
        else:
            zdanie = opis_terminu_dni(t["dni"])
        wyniki.append({
            "typ": "do_zrobienia", "tytul": t["tytul"], "opis": zdanie,
            "status": "przeterminowane" if t["status"] == "po_terminie" else "pilne",
            "trasa": "/do-zrobienia/lista", "klucz": f"do_zrobienia:{t['id']}",
        })
    return wyniki


# Powiadomienia o DANYCH, nie o aucie — porównanie pojazdów ich nie liczy.
TYPY_POWIADOMIEN_O_DANYCH = ("licznik", "szkice", "kopia", "ewidencja", "zdrowie")


def _powiadomienie_o_szkicach(auto_id):
    if not czy_moge_dodawac(auto_id):
        return None
    stan = podsumowanie_szkicow(auto_id)
    if not stan["liczba"] or stan["dni"] < DNI_PRZYPOMNIENIA_SZKICU:
        return None
    import utils
    ile = liczba_z_odmiana(stan["liczba"], "paragon", "paragony", "paragonów")
    return {
        "typ": "szkice", "tytul": "Paragony do wpisania",
        "opis": f"{ile} w kolejce, najstarszy sprzed {utils.formatuj_dni_dopelniacz(stan['dni'])}",
        "status": "pilne", "trasa": "/do-wpisania",
        "klucz": f"szkice:{stan['najstarszy_id']}",
    }


# ============================================================================
# EWIDENCJA PRZEBIEGU (db/ewidencja.py)
# ============================================================================
# Przypomnienie stoi, dopóki poprzedni miesiąc z przejazdami nie ma stanu licznika z
# ostatniego dnia (z dowolnego źródła). Klucz to miesiąc.


def _powiadomienie_o_ewidencji(auto_id, dzis):
    stan = przypomnienie_ewidencji(auto_id, dzis=dzis)
    if not stan:
        return None
    ile = liczba_z_odmiana(stan["liczba"], "przejazd", "przejazdy", "przejazdów")
    return {
        "typ": "ewidencja", "tytul": f"Ewidencja: {nazwa_miesiaca(stan['rok'], stan['miesiac'])}",
        "opis": (f"{ile}, {tekst_km_przejazdu(stan['km'])} — wpisz stan licznika na "
                 f"{stan['koniec'].strftime('%d.%m.%Y')} i zapisz raport miesiąca"),
        "status": "pilne", "trasa": f"/ewidencja/{stan['rok']}/{stan['miesiac']}",
        "klucz": stan["klucz"],
    }


# ============================================================================
# ZDROWIE DANYCH (db/zdrowie_danych.py)
# ============================================================================
# Raz na DNI_PRZEGLADU_DANYCH dni od ostatniego otwarcia ekranu na tym telefonie, o ile jest
# co sprawdzić. Klucz = dzień przeglądu: otwarcie ekranu zaczyna nowy cykl, a drzemka trzyma
# się starego.


def _powiadomienie_o_zdrowiu_danych(auto_id, dzis):
    if not czy_moge_dodawac(auto_id):
        return None
    stan = przeglad_danych_nalezny(auto_id, dzis)
    if not stan:
        return None
    import utils
    return {
        "typ": "zdrowie", "tytul": "Zdrowie danych",
        "opis": (f"{liczba_z_odmiana(stan['razem'], 'rzecz', 'rzeczy', 'rzeczy')} do sprawdzenia — "
                 f"ostatni przegląd {utils.formatuj_dni(stan['dni'])} temu"),
        "status": "pilne", "trasa": "/zdrowie-danych",
        "klucz": f"zdrowie:{stan['przejrzane'].isoformat()}",
    }


# ============================================================================
# KOPIA ZAPASOWA (db/kopie.py)
# ============================================================================
# Razem z banerem kokpitu: N dni od kopii, a automatyczna się nie udała albo jest
# wyłączona. Dotyczy urządzenia, więc stoi przy każdym pojeździe, a odłożona milknie we
# wszystkich. Klucz = dzień ostatniej kopii.


def _odlozone_w_innym_pojezdzie(klucz, auto_id):
    with polacz_baze() as conn:
        try:
            return bool(conn.execute(
                "SELECT EXISTS(SELECT 1 FROM wyciszone_powiadomienia "
                "WHERE klucz=? AND auto_id<>? AND do_dnia > ?)",
                (klucz, auto_id, datetime.now().date().strftime("%Y-%m-%d")),
            ).fetchone()[0])
        except sqlite3.OperationalError:
            return False


def _powiadomienie_o_kopii(auto_id):
    stan = stan_kopii_zapasowej()
    if not stan["zalegla"]:
        return None
    klucz = f"kopia:{stan['ostatnia'].date().isoformat() if stan['ostatnia'] else 'brak'}"
    if _odlozone_w_innym_pojezdzie(klucz, auto_id):
        return None
    import utils
    linie = utils.linie_stanu_kopii(stan)
    return {
        "typ": "kopia", "tytul": "Kopia zapasowa",
        "opis": utils.polacz_linie_opisu(linie), "linie_opisu": linie,
        "status": "pilne", "trasa": "/ustawienia",
        "klucz": klucz,
    }


# ============================================================================
# ODKŁADANIE POWIADOMIEŃ („drzemka”)
# ============================================================================
# Wyciszenie JEDNEGO przypomnienia na wybraną liczbę dni, bez oznaczania wykonania i bez
# ruszania terminu.

DNI_ODLOZENIA_OPCJE = [3, 7, 14, 30]


def odloz_powiadomienie(auto_id, klucz, dni, tytul=None):
    """Wycisza powiadomienie o danym kluczu na `dni` dni. Ponowne odłożenie tego
    samego powiadomienia nadpisuje termin (stąd UNIQUE na auto_id+klucz)."""
    if not auto_id or not klucz:
        return None
    try:
        dni = max(1, int(dni))
    except (TypeError, ValueError):
        dni = 7
    do_dnia = (datetime.now().date() + timedelta(days=dni)).strftime("%Y-%m-%d")
    with polacz_baze() as conn:
        conn.execute(
            "INSERT INTO wyciszone_powiadomienia (auto_id, klucz, do_dnia, tytul, utworzono) "
            "VALUES (?,?,?,?,?) "
            "ON CONFLICT(auto_id, klucz) DO UPDATE SET do_dnia=excluded.do_dnia, "
            "tytul=excluded.tytul, utworzono=excluded.utworzono",
            (auto_id, klucz, do_dnia, tytul, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        )
    return do_dnia


def przywroc_powiadomienie(auto_id, klucz):
    """Zdejmuje drzemkę — powiadomienie wraca na listę od razu."""
    if not auto_id or not klucz:
        return
    with polacz_baze() as conn:
        conn.execute("DELETE FROM wyciszone_powiadomienia WHERE auto_id=? AND klucz=?", (auto_id, klucz))


def _posprzataj_wygasle_wyciszenia(conn, auto_id):
    """Kasuje drzemki, których termin już minął — dzięki temu tabela nie rośnie,
    a powiadomienie wraca bez żadnej dodatkowej logiki."""
    conn.execute(
        "DELETE FROM wyciszone_powiadomienia WHERE auto_id=? AND do_dnia <= ?",
        (auto_id, datetime.now().date().strftime("%Y-%m-%d"))
    )


def pobierz_wyciszone_klucze(auto_id):
    """Zbiór kluczy powiadomień AKTUALNIE odłożonych (drzemka jeszcze trwa)."""
    if not auto_id:
        return set()
    with polacz_baze() as conn:
        c = conn.cursor()
        try:
            _posprzataj_wygasle_wyciszenia(conn, auto_id)
            c.execute("SELECT klucz FROM wyciszone_powiadomienia WHERE auto_id=?", (auto_id,))
        except sqlite3.OperationalError:
            return set()
        return {r[0] for r in c.fetchall()}


# ============================================================================
# WIDZIANE — PER POWIADOMIENIE, NIE PER ZESTAW
# ============================================================================
# Każde powiadomienie ma własną sygnaturę pod swoim kluczem („podzespol:12”,
# „dokument:oc” — jak przy drzemce). Sygnaturą jest STATUS, nie treść: odznaka zapala
# się przy pogorszeniu, nie przy codziennej zmianie opisu. Zapis w ustawieniach per
# pojazd (przeżywa zimny start); świadomie NIE synchronizowany.


def klucz_powiadomienia(powiadomienie):
    """Klucz powiadomienia. Źródło bez klucza dostaje zastępczy z typu i tytułu —
    bez niego obejrzenia nie dałoby się zapamiętać i odznaka nie gasłaby nigdy."""
    return powiadomienie.get("klucz") or f"{powiadomienie.get('typ')}:{powiadomienie.get('tytul')}"


def _sygnatura_powiadomienia(powiadomienie):
    """To, czego zmiana robi z obejrzanego powiadomienia znowu nowe: status."""
    return str(powiadomienie.get("status"))


def _waga_statusu(status):
    return WAGA_STATUSU_POWIADOMIENIA.get(status, 0)


def pobierz_widziane_powiadomienia(auto_id) -> dict[str, str]:
    """{klucz powiadomienia: status, w jakim użytkownik ostatnio je widział}."""
    if not auto_id:
        return {}
    surowe = pobierz_ustawienie(_klucz_widzianych_powiadomien(auto_id))
    if not surowe:
        return {}
    try:
        dane = json.loads(surowe)
    except (TypeError, ValueError):
        # Uszkodzony zapis nie może zablokować dzwonka — najwyżej wszystko
        # będzie raz jeszcze nowe.
        return {}
    if not isinstance(dane, dict):
        return {}
    return {str(k): v for k, v in dane.items() if isinstance(v, str)}


def _zapisz_widziane_powiadomienia(auto_id, widziane):
    klucz = _klucz_widzianych_powiadomien(auto_id)
    if widziane:
        zapisz_ustawienie(klucz, json.dumps(dict(sorted(widziane.items())), ensure_ascii=False))
    else:
        usun_ustawienie(klucz)


def niewidziane_powiadomienia(powiadomienia, widziane) -> list[dict[str, Any]]:
    """Powiadomienia, na które odznaka ma zwrócić uwagę: jeszcze nieoglądane
    albo takie, których status pogorszył się od ostatniego obejrzenia."""
    widziane = widziane or {}
    nowe = []
    for p in powiadomienia:
        klucz = klucz_powiadomienia(p)
        if klucz not in widziane or _waga_statusu(_sygnatura_powiadomienia(p)) > _waga_statusu(widziane[klucz]):
            nowe.append(p)
    return nowe


def przytnij_widziane_powiadomienia(auto_id, powiadomienia) -> dict[str, str]:
    """Zapomina obejrzenia powiadomień, których na liście już nie ma, i zwraca
    resztę. Powód zniknął (wymiana zapisana, polisa odnowiona, drzemka) — a kiedy
    wróci, ma wrócić jako nowy, nie jako coś, co już raz widziano."""
    widziane = pobierz_widziane_powiadomienia(auto_id)
    obecne = {klucz_powiadomienia(p) for p in powiadomienia}
    przyciete = {k: v for k, v in widziane.items() if k in obecne}
    if auto_id and przyciete != widziane:
        _zapisz_widziane_powiadomienia(auto_id, przyciete)
    return przyciete


def oznacz_powiadomienia_jako_widziane(auto_id, powiadomienia) -> set[str]:
    """Zapamiętuje stan, w jakim użytkownik właśnie zobaczył KAŻDE powiadomienie
    z listy, i zapomina te, których na niej nie ma. Zwraca klucze powiadomień,
    które do tej chwili były nowe — panel je oznacza, żeby nie ginęły wśród
    już znanych."""
    if not auto_id:
        return set()
    widziane = pobierz_widziane_powiadomienia(auto_id)
    nowe = {klucz_powiadomienia(p) for p in niewidziane_powiadomienia(powiadomienia, widziane)}
    biezace = {klucz_powiadomienia(p): _sygnatura_powiadomienia(p) for p in powiadomienia}
    if biezace != widziane:
        _zapisz_widziane_powiadomienia(auto_id, biezace)
    return nowe


def pobierz_odlozone_powiadomienia(auto_id) -> list[dict[str, Any]]:
    """Lista odłożonych powiadomień do sekcji „Odkładane” w panelu:
    [{klucz, tytul, do_dnia, data_tekst, dni_do_powrotu}] posortowana po dacie
    powrotu. Tytuł bierzemy z żywego powiadomienia, jeśli nadal istnieje —
    a z zapamiętanego, gdy powód wyciszenia zdążył sam zniknąć."""
    if not auto_id:
        return []

    with polacz_baze() as conn:
        c = conn.cursor()
        try:
            _posprzataj_wygasle_wyciszenia(conn, auto_id)
            c.execute(
                "SELECT klucz, do_dnia, tytul FROM wyciszone_powiadomienia "
                "WHERE auto_id=? ORDER BY do_dnia",
                (auto_id,)
            )
        except sqlite3.OperationalError:
            return []
        wiersze = c.fetchall()

    if not wiersze:
        return []

    zywe = {klucz_drzemki(p): p for p in pobierz_powiadomienia(auto_id, pomin_wyciszone=False)}
    dzis = datetime.now().date()
    pozycje = []
    for klucz, do_dnia, tytul in wiersze:
        try:
            data_obj = datetime.strptime(str(do_dnia), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        zrodlo = zywe.get(klucz)
        pozycje.append({
            "klucz": klucz,
            "tytul": (zrodlo or {}).get("tytul") or tytul or "Powiadomienie",
            "opis": (zrodlo or {}).get("opis") or "",
            "status": (zrodlo or {}).get("status"),
            "trasa": (zrodlo or {}).get("trasa"),
            "do_dnia": do_dnia,
            "data_tekst": data_obj.strftime("%d.%m.%Y"),
            "dni_do_powrotu": max(0, (data_obj - dzis).days),
            "nadal_aktualne": zrodlo is not None,
        })
    return pozycje


__all__ = [
    "DNI_ODLOZENIA_OPCJE",
    "DNI_W_MIESIACU_INTERWALU",
    "TYPY_POWIADOMIEN_O_DANYCH",
    "WAGA_STATUSU_POWIADOMIENIA",
    "_posprzataj_wygasle_wyciszenia",
    "klucz_drzemki",
    "klucz_powiadomienia",
    "niewidziane_powiadomienia",
    "oblicz_stan_interwalu",
    "odloz_powiadomienie",
    "oznacz_powiadomienia_jako_widziane",
    "pobierz_odlozone_powiadomienia",
    "pobierz_powiadomienia",
    "pobierz_widziane_powiadomienia",
    "pobierz_wyciszone_klucze",
    "przytnij_widziane_powiadomienia",
    "przywroc_powiadomienie",
]
