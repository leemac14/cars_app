"""Serie danych do wykresów i kondycja pojazdu."""

import sqlite3
from date import parsuj_date
from datetime import datetime
from typing import Any

from .stale import (ENERGIA_PALIWO, ENERGIA_PRAD, PRIORYTETY_DO_ZROBIENIA, STATUS_POJAZDU_AKTYWNY,
                    TERMINY_DOKUMENTOW, TERMINY_WYMAGANE_W_KONDYCJI, TYPY_LADOWANIA, TYPY_PALIWA_ELEKTRYCZNE)
from .pamiec import z_pamieci
from .polaczenie import polacz_baze
from .ustawienia import OKNO_1000KM_DOMYSLNE
from .pomocnicze import _liczba_lub_none, liczba_z_odmiana, opis_terminu_dni
from .energia import ETYKIETY_RODZAJU, czy_pojazd_dwuzrodlowy, domyslny_rodzaj_energii, etykiety_energii, rodzaje_energii_pojazdu
from .przebieg import pobierz_aktualny_przebieg, pobierz_historie_przebiegu, podsumowanie_historii_przebiegu
from .jednostki import tekst_dystansu
from .koszty import KATEGORIE_BUDZETU, pobierz_koszty_miesieczne, pobierz_koszty_miesieczne_wg_kategorii, siatka_miesiecy
from .powiadomienia import pobierz_powiadomienia
from .opony import powody_kondycji_opon


# ============================================================================
# KONDYCJA POJAZDU
# ============================================================================
# Jedna liczba 0–100, więc tylko proporcje:
# 1. Waga to konsekwencja: przeterminowane OC lub przegląd −30, filtr kabinowy −10,
# koniec gwarancji — nic.
# 2. Sufit na każdą grupę — długa lista drobiazgów nie zjada całej skali.
# 3. Dane to osobna grupa: cisza i puste pola karzą lekko, ale karzą.

KARY_KONDYCJI = {
    # Podzespoły z interwałem serwisowym (olej, filtry, rozrząd)
    "podzespol_przeterminowany": 10,
    "podzespol_pilny": 4,
    # Zamontowany komplet opon: bieżnik (próg zalecany zależy od sezonu — db/opony.py) i wiek z DOT
    "bieznik_krytyczny": 25,   # poniżej 1,6 mm — minimum prawne
    "bieznik_niski": 8,        # poniżej 3 mm (letnie) albo 4 mm (zimowe, całoroczne) — zalecana wymiana
    "opony_wiek_kontrola": 3,  # od 5 lat od produkcji — kontrola co roku
    "opony_wiek_wymiana": 15,  # od 10 lat — wymiana niezależnie od bieżnika
    # Terminy z teczki auta; o wadze decyduje WAGA_DOKUMENTU
    "dokument_krytyczny_przeterminowany": 30,
    "dokument_krytyczny_pilny": 6,
    "dokument_wazny_przeterminowany": 8,
    "dokument_wazny_pilny": 2,
    "dokument_drobny_przeterminowany": 4,
    "dokument_drobny_pilny": 1,
    # Usterka zgłoszona ręcznie: „Do zrobienia”, najwyższy priorytet, termin minął
    "usterka_po_terminie": 6,
    # Wiarygodność danych
    "anomalia_licznika": 4,
    "cisza_w_danych": 5,
    "cisza_w_danych_dluga": 10,
    "brak_terminu_dokumentu": 5,
    "brak_historii_licznika": 8,
}

# Ile najwyżej może odjąć CAŁA grupa, choćby powodów było w niej dziesięć.
SUFITY_KONDYCJI = {
    "podzespol": 30,
    "opony": 25,
    "dokument": 60,
    "usterka": 12,
    "licznik": 12,
    "dane": 15,
}

ETYKIETY_GRUP_KONDYCJI = {
    "podzespol": "Podzespoły",
    "opony": "Opony",
    "dokument": "Dokumenty i terminy",
    "usterka": "Zgłoszone usterki",
    "licznik": "Historia licznika",
    "dane": "Kompletność danych",
}

# Czym grozi brak ważnego dokumentu — stąd jego waga. Gwarancja ma None: jej
# koniec to normalny bieg rzeczy, a nie usterka, którą da się naprawić.
WAGA_DOKUMENTU = {
    "oc": "krytyczny",
    "przeglad": "krytyczny",
    "ac": "wazny",
    "assistance": "wazny",
    "gasnica": "drobny",
    "apteczka": "drobny",
    "gwarancja": None,
}

# Terminy kondycja liczy STAŁYM wyprzedzeniem, a nie progiem powiadomień
# z ustawień: próg służy do wcześniejszego przypominania, nie do zmieniania
# oceny auta. Inaczej dwa identyczne auta z różnymi progami miałyby różną
# kondycję i porównanie pojazdów przestałoby cokolwiek znaczyć.
HORYZONT_TERMINU_KONDYCJI = 45

# Po ilu dniach bez żadnego nowego wpisu (tankowanie, wizyta, wpis serwisowy,
# odczyt licznika) kondycja opisuje już tylko przeszłość.
DNI_CISZY_W_DANYCH = 120
DNI_DLUGIEJ_CISZY_W_DANYCH = 365

# Priorytet, przy którym pozycja z „Do zrobienia” jest traktowana jak usterka.
PRIORYTET_USTERKI = PRIORYTETY_DO_ZROBIENIA[0]


def pobierz_rozbicie_kondycji(auto_id):
    """Kondycja z ROZPISKĄ powodów. Liczy: podzespoły po interwale, bieżnik
    zamontowanych opon, terminy dokumentów, zaległe usterki z „Do zrobienia”,
    nieścisłości licznika, braki i ciszę w danych; magazyn i wydatki cykliczne NIE.
    Zwraca {"wynik": int|None, "odjete", "powody": [{typ, kategoria, opis, szczegol,
    punkty, trasa, waga}] malejąco, "grupy": {etykieta, sufit, surowe, punkty,
    przyciete}}. Powiadomienia z pomin_wyciszone=False (drzemka nie naprawia auta).
    Wynik w pamięci do zapisu (db/pamiec.py)."""
    if not auto_id:
        return {"wynik": None, "odjete": 0, "powody": [], "grupy": {}}
    return z_pamieci("rozbicie_kondycji", auto_id, lambda: _policz_rozbicie_kondycji(auto_id))


def _policz_rozbicie_kondycji(auto_id):
    dzis = datetime.now().date()
    powody = []

    def dodaj(kategoria, punkty, opis, szczegol="", trasa=None, waga="ostrzezenie"):
        powody.append({
            "typ": kategoria, "kategoria": kategoria, "opis": opis,
            "szczegol": szczegol, "punkty": punkty, "trasa": trasa, "waga": waga,
        })

    for p in pobierz_powiadomienia(auto_id, pomin_wyciszone=False):
        # Z powiadomień bierzemy WYŁĄCZNIE podzespoły. Dokumenty liczymy niżej
        # samodzielnie, bo potrzebują własnego wyprzedzenia i wykrywają też
        # pustą datę, której powiadomienie z definicji nie zgłosi.
        if p["typ"] != "podzespol":
            continue

        if p["status"] == "przeterminowane":
            punkty, etykieta, waga = KARY_KONDYCJI["podzespol_przeterminowany"], "przeterminowany", "krytyczna"
        elif p["status"] == "pilne":
            punkty, etykieta, waga = KARY_KONDYCJI["podzespol_pilny"], "termin się zbliża", "ostrzezenie"
        else:
            continue

        dodaj("podzespol", punkty, f"{p['tytul']} — {etykieta}",
              szczegol=p.get("opis") or "", trasa=p.get("trasa"), waga=waga)

    aktywny = True
    with polacz_baze() as conn:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        # Ostatni pomiar zamontowanego kompletu (najpłytsze koło) i wiek z kodu DOT.
        for p in powody_kondycji_opon(auto_id):
            dodaj("opony", KARY_KONDYCJI[p["klucz"]], p["opis"], szczegol=p["szczegol"], trasa=p["trasa"],
                  waga=p["waga"])

        # ---- Dokumenty i terminy ----
        # Auto z przeterminowanym OC potrafiło mieć 100/100, bo kondycja patrzyła
        # tylko na podzespoły. Polisa i przegląd to zakaz jazdy, więc ważą tu
        # najwięcej ze wszystkiego.
        kolumny_terminow = ", ".join(kol for _, kol, _ in TERMINY_DOKUMENTOW)
        c.execute(f"SELECT status, {kolumny_terminow} FROM samochody WHERE id=?", (auto_id,))
        auto = c.fetchone()
        if auto:
            # Sprzedanemu autu nie wypominamy ciszy w dzienniku ani pustych pól —
            # po sprzedaży nikt już nic nie wpisuje i to jest normalne.
            aktywny = str(auto["status"] or STATUS_POJAZDU_AKTYWNY) == STATUS_POJAZDU_AKTYWNY

            for klucz, kolumna, etykieta in TERMINY_DOKUMENTOW:
                waga_dokumentu = WAGA_DOKUMENTU.get(klucz)
                if waga_dokumentu is None:
                    continue

                txt = str(auto[kolumna] or "").strip()
                d_w = parsuj_date(txt) if txt else datetime.min.date()
                if d_w == datetime.min.date():
                    # Pusta data to nie „wszystko w porządku”, tylko brak wiedzy.
                    if aktywny and klucz in TERMINY_WYMAGANE_W_KONDYCJI:
                        dodaj("dane", KARY_KONDYCJI["brak_terminu_dokumentu"],
                              f"{etykieta} — brak wpisanej daty",
                              szczegol="Bez daty nie ma przypomnienia ani oceny tego terminu",
                              trasa=f"/auto/edytuj/{auto_id}")
                    continue

                zostalo = (d_w - dzis).days
                if zostalo < 0:
                    dodaj("dokument", KARY_KONDYCJI[f"dokument_{waga_dokumentu}_przeterminowany"],
                          f"{etykieta} — po terminie",
                          szczegol=opis_terminu_dni(zostalo),
                          trasa=f"/auto/edytuj/{auto_id}",
                          waga="krytyczna" if waga_dokumentu == "krytyczny" else "ostrzezenie")
                elif zostalo <= HORYZONT_TERMINU_KONDYCJI:
                    dodaj("dokument", KARY_KONDYCJI[f"dokument_{waga_dokumentu}_pilny"],
                          f"{etykieta} — termin się zbliża",
                          szczegol=opis_terminu_dni(zostalo),
                          trasa=f"/auto/edytuj/{auto_id}")

        # ---- Usterki zgłoszone ręcznie ----
        # Tylko najwyższy priorytet i tylko po terminie: reszta listy „Do
        # zrobienia” to plany, a nie stan auta.
        c.execute(
            "SELECT tytul, termin, termin_przebieg FROM do_zrobienia "
            "WHERE auto_id=? AND wykonane=0 AND priorytet=?",
            (auto_id, PRIORYTET_USTERKI)
        )
        usterki = c.fetchall()
        licznik = pobierz_aktualny_przebieg(auto_id) if any(u["termin_przebieg"] for u in usterki) else None
        for u in usterki:
            d_u = parsuj_date(str(u["termin"] or "").strip())
            if d_u != datetime.min.date() and d_u < dzis:
                przekroczenie = liczba_z_odmiana((dzis - d_u).days, 'dzień', 'dni', 'dni')
            elif u["termin_przebieg"] and licznik and licznik >= u["termin_przebieg"]:
                przekroczenie = tekst_dystansu(licznik - u["termin_przebieg"])
            else:
                continue
            dodaj("usterka", KARY_KONDYCJI["usterka_po_terminie"],
                  f"{u['tytul']} — zaległa usterka",
                  szczegol=f"Priorytet {PRIORYTET_USTERKI.lower()} • przekroczono o {przekroczenie}",
                  trasa="/do-zrobienia/lista")

    # ---- Wiarygodność danych ----
    # Tym samym wywołaniem co ekran „Historia licznika”, żeby rozpiska i lista mówiły to
    # samo.
    podsumowanie = podsumowanie_historii_przebiegu(auto_id)
    if podsumowanie is None:
        if aktywny:
            dodaj("dane", KARY_KONDYCJI["brak_historii_licznika"],
                  "Brak jakiegokolwiek stanu licznika",
                  szczegol="Bez przebiegu nie ma interwałów, spalania ani kosztu na kilometr",
                  trasa="/przebieg")
    else:
        anomalie = podsumowanie["anomalie"]
        if anomalie:
            dodaj("licznik",
                  min(anomalie * KARY_KONDYCJI["anomalia_licznika"], SUFITY_KONDYCJI["licznik"]),
                  f"Historia licznika — {anomalie} "
                  + ("nieścisłość" if anomalie == 1 else "nieścisłości"),
                  szczegol="Cofki i skoki przebiegu podważają wszystko, co z niego liczymy",
                  trasa="/zdrowie-danych")

        cisza = podsumowanie["dni_od_ostatniego"]
        if aktywny and cisza >= DNI_CISZY_W_DANYCH:
            dluga = cisza >= DNI_DLUGIEJ_CISZY_W_DANYCH
            dodaj("dane",
                  KARY_KONDYCJI["cisza_w_danych_dluga"] if dluga else KARY_KONDYCJI["cisza_w_danych"],
                  f"Brak nowych danych od {cisza} dni",
                  szczegol="Ostatni wpis: " + podsumowanie["ostatni"]["data_obj"].strftime("%d.%m.%Y")
                           + " — kondycja opisuje stan z tamtego dnia",
                  trasa="/przebieg", waga="krytyczna" if dluga else "ostrzezenie")

    # ---- Sufity ----
    grupy = {}
    for p in powody:
        grupa = grupy.setdefault(p["kategoria"], {
            "etykieta": ETYKIETY_GRUP_KONDYCJI.get(p["kategoria"], p["kategoria"]),
            "sufit": SUFITY_KONDYCJI.get(p["kategoria"], 100),
            "surowe": 0, "punkty": 0, "przyciete": False,
        })
        grupa["surowe"] += p["punkty"]

    odjete = 0
    for grupa in grupy.values():
        grupa["punkty"] = min(grupa["surowe"], grupa["sufit"])
        grupa["przyciete"] = grupa["punkty"] < grupa["surowe"]
        odjete += grupa["punkty"]

    powody.sort(key=lambda p: -p["punkty"])
    return {
        "wynik": max(0, min(100, 100 - odjete)),
        "odjete": odjete,
        "powody": powody,
        "grupy": grupy,
    }


def oblicz_kondycje_pojazdu(auto_id):
    """Sam wskaźnik 0-100 (100 = wzorowo) — cienkie opakowanie na
    pobierz_rozbicie_kondycji, dla miejsc, którym wystarczy liczba."""
    return pobierz_rozbicie_kondycji(auto_id)["wynik"]


def pobierz_serie_spalania(auto_id, limit=12, rodzaj=None) -> list[tuple[str, float]]:
    """Spalanie ODCINKAMI między tankowaniami „do pełna” (jak trend w Statystykach, bez
    uśredniania) dla sparkline „Śr. spalanie”: [(data końca odcinka, l/100km)]
    chronologicznie, ostatnie `limit` punktów (None — wszystkie). `rodzaj` — jedno
    źródło energii (konieczne przy plug-in); brak = wszystkie wpisy."""
    return [(data, litry / km * 100) for data, litry, km in pobierz_odcinki_spalania(auto_id, limit, rodzaj)]


def srednie_spalanie(odcinki) -> float | None:
    """Średnie zużycie odcinków (na 100 km): suma litrów przez sumę kilometrów — zwykła średnia
    wyników dawała krótkiemu odcinkowi tę samą wagę, co długiemu. `odcinki` z pobierz_odcinki_spalania."""
    litry = sum(o[1] for o in odcinki)
    km = sum(o[2] for o in odcinki)
    return (litry / km * 100) if km > 0 and litry > 0 else None


def pobierz_odcinki_spalania(auto_id, limit=12, rodzaj=None) -> list[tuple[str, float, float]]:
    """Odcinki z pobierz_serie_spalania z ilością i dystansem: [(data końca, litry, km)]."""
    if not auto_id:
        return []

    with polacz_baze() as conn:
        c = conn.cursor()
        if rodzaj:
            # COALESCE, bo wpisy sprzed migracji 33 mają rodzaj_energii NULL
            # — traktujemy je zgodnie z typem pojazdu, tak jak backfill.
            c.execute(
                "SELECT data, przebieg, litry, do_pelna FROM tankowania "
                "WHERE auto_id=? AND COALESCE(rodzaj_energii, ?) = ?",
                (auto_id, domyslny_rodzaj_energii(auto_id), rodzaj)
            )
        else:
            c.execute(
                "SELECT data, przebieg, litry, do_pelna FROM tankowania WHERE auto_id=?",
                (auto_id,)
            )
        wiersze = c.fetchall()

    # Sortujemy po dacie, a przy remisie po przebiegu — tak jak reszta aplikacji,
    # żeby dwa tankowania tego samego dnia nie dały ujemnego dystansu.
    tankowania = sorted(
        ((parsuj_date(r[0]), r[0], int(r[1] or 0), float(r[2] or 0), bool(r[3])) for r in wiersze),
        key=lambda t: (t[0], t[2])
    )

    # Granicą odcinka jest tylko pełny bak ZE STANEM LICZNIKA; ilość z wpisu bez
    # przebiegu wchodzi do najbliższego zamkniętego odcinka.
    pelne = [i for i, t in enumerate(tankowania) if t[4] and t[2] > 0]
    seria = []
    for a, b in zip(pelne, pelne[1:]):
        dystans = tankowania[b][2] - tankowania[a][2]
        litry = sum(tankowania[k][3] for k in range(a + 1, b + 1))
        if dystans > 0 and litry > 0:
            seria.append((tankowania[b][1], litry, dystans))

    if limit and len(seria) > limit:
        return seria[-limit:]
    return seria


def pobierz_ciag_do_pelna(auto_id, data_str, przebieg=None, rodzaj=None, wyklucz_id=None) -> dict[str, Any]:
    """Ciąg tankowań bez „do pełna”, do którego trafi wpis z dnia `data_str` (licznik
    `przebieg`) — ostrzeżenie w formularzu (niepełne czekają na NASTĘPNY pełny bak).
    Kolejność i źródło jak w pobierz_serie_spalania; `przebieg` None = koniec dnia;
    `wyklucz_id` — edytowany wpis. Zwraca:
    - niepelnych — ile INNYCH niepełnych w tym ciągu;
    - pelny_data, pelny_przebieg — ostatni pełny bak przed wpisem albo None;
    - najdalej — najwyższy licznik wśród tych niepełnych albo None;
    - zamkniety — po wpisie jest już pełny bak."""
    wynik = {"niepelnych": 0, "pelny_data": None, "pelny_przebieg": None,
             "najdalej": None, "zamkniety": False}
    if not auto_id:
        return wynik

    with polacz_baze() as conn:
        c = conn.cursor()
        if rodzaj:
            c.execute(
                "SELECT id, data, przebieg, do_pelna FROM tankowania "
                "WHERE auto_id=? AND COALESCE(rodzaj_energii, ?) = ?",
                (auto_id, domyslny_rodzaj_energii(auto_id), rodzaj)
            )
        else:
            c.execute("SELECT id, data, przebieg, do_pelna FROM tankowania WHERE auto_id=?", (auto_id,))
        wiersze = [w for w in c.fetchall() if w[0] != wyklucz_id]

    # Remis (ten sam dzień i licznik) liczy się jako „przed” — nowy wpis ląduje
    # za tymi, które już są.
    klucz_wpisu = (parsuj_date(data_str), przebieg if przebieg is not None else float("inf"))
    przed, po = [], []
    for _, data, prz, pelny in sorted(wiersze, key=lambda w: (parsuj_date(w[1]), int(w[2] or 0))):
        wpis = (data, int(prz or 0), bool(pelny))
        (przed if (parsuj_date(data), wpis[1]) <= klucz_wpisu else po).append(wpis)

    # Pełny bak bez stanu licznika nie zamyka odcinka — tak samo jak
    # w pobierz_serie_spalania, żeby obietnica „policzy się po pełnym baku”
    # dotyczyła tego samego baku, który naprawdę zamknie odcinek.
    niepelne = []
    for data, prz, pelny in reversed(przed):
        if pelny and prz > 0:
            wynik["pelny_data"], wynik["pelny_przebieg"] = data, prz
            break
        niepelne.append(prz)
    for data, prz, pelny in po:
        if pelny and prz > 0:
            wynik["zamkniety"] = True
            break
        niepelne.append(prz)

    wynik["niepelnych"] = len(niepelne)
    wynik["najdalej"] = max(niepelne) if niepelne else None
    return wynik


def pobierz_serie_dziennego_przebiegu(auto_id, limit=12, min_dni=7) -> list[tuple[str, float]]:
    """Średni przebieg dzienny w kolejnych odcinkach (sparkline „Śr. dzienny”); odcinki
    sklejane do co najmniej `min_dni` dni (inaczej szum). [(data końca odcinka,
    km_na_dzien)] chronologicznie."""
    if not auto_id:
        return []

    punkty = pobierz_historie_przebiegu(auto_id)
    if len(punkty) < 2:
        return []

    seria = []
    baza_data = parsuj_date(punkty[0][0])
    baza_przebieg = punkty[0][1]

    for data_str, przebieg in punkty[1:]:
        d = parsuj_date(data_str)
        dni = (d - baza_data).days
        km = przebieg - baza_przebieg
        if dni < min_dni:
            continue                      # za krótki odcinek — zbieramy dalej
        if km > 0:
            seria.append((data_str, km / dni))
        baza_data, baza_przebieg = d, przebieg

    if limit and len(seria) > limit:
        return seria[-limit:]
    return seria


def pobierz_przebieg_miesieczny(auto_id, liczba_miesiecy=6) -> list[tuple[int, int, int]]:
    """Kilometry przejechane w kolejnych miesiącach — liczone z tych samych
    źródeł, co pobierz_historie_przebiegu(). Zwraca [(rok, miesiac, km)] w tej
    samej siatce miesięcy, co pobierz_koszty_miesieczne(), więc obie listy da
    się zestawić pozycja w pozycję. Miesiąc bez odczytu dostaje km = 0."""
    if not auto_id:
        return []

    punkty = pobierz_historie_przebiegu(auto_id)
    if len(punkty) < 2:
        return []

    # Najwyższy stan licznika zanotowany w danym miesiącu.
    wg_miesiaca = {}
    for data_str, przebieg in punkty:
        d = parsuj_date(data_str)
        klucz = (d.year, d.month)
        if klucz not in wg_miesiaca or przebieg > wg_miesiaca[klucz]:
            wg_miesiaca[klucz] = przebieg

    klucze = siatka_miesiecy(liczba_miesiecy)

    def stan_na_koniec(klucz):
        """Ostatni znany stan licznika NIE PÓŹNIEJ niż koniec danego miesiąca —
        dzięki temu miesiąc bez odczytu nie generuje ujemnego dystansu."""
        wczesniejsze = [wg_miesiaca[k] for k in wg_miesiaca if k <= klucz]
        return max(wczesniejsze) if wczesniejsze else None

    wynik = []
    for y, m in klucze:
        poprz_m, poprz_y = (m - 1, y) if m > 1 else (12, y - 1)
        koniec = stan_na_koniec((y, m))
        poczatek = stan_na_koniec((poprz_y, poprz_m))
        km = (koniec - poczatek) if (koniec is not None and poczatek is not None) else 0
        wynik.append((y, m, max(0, km)))
    return wynik


def pobierz_serie_kosztu_km(auto_id, liczba_miesiecy=6) -> list[tuple[int, int, float]]:
    """Koszt eksploatacji na kilometr w kolejnych miesiącach — punkty do
    sparkline przy kafelku „Koszt / km”. Miesiące bez przejechanych kilometrów
    są pomijane (dzielenie przez zero, a i tak nic nie mówią o koszcie jazdy).
    Zwraca [(rok, miesiac, koszt_na_km)] chronologicznie."""
    if not auto_id:
        return []

    koszty = pobierz_koszty_miesieczne(auto_id, liczba_miesiecy)
    kilometry = pobierz_przebieg_miesieczny(auto_id, liczba_miesiecy)
    if not koszty or not kilometry:
        return []

    km_wg_klucza = {(y, m): km for y, m, km in kilometry}
    seria = []
    for rok, mies, suma in koszty:
        km = km_wg_klucza.get((rok, mies), 0)
        if km > 0:
            seria.append((rok, mies, suma / km))
    return seria


# ============================================================================
# KOSZT NA 1000 KM W OKNIE KROCZĄCYM
# ============================================================================
# Koszt na dystans mówi, czy auto DROŻEJE (suma roczna rośnie też od samego jeżdżenia).
# Okno kroczące, nie rok kalendarzowy; na 1000 km, bo na kilometr zmiany są na drugim
# miejscu po przecinku.

# Sufit długości osi. Dziesięć lat miesięcznych punktów to i tak więcej, niż
# da się pokazać na telefonie, a pętla musi się kończyć.
MAKS_MIESIECY_1000KM = 120


def koszt_na_1000km(auto_id, okno_miesiecy=OKNO_1000KM_DOMYSLNE, dzis=None) -> dict[str, Any]:
    """Koszt eksploatacji na 1000 km w oknie kroczącym, miesiąc po miesiącu. Punkt
    dopiero, gdy CAŁE okno mieści się w danych (bez fałszywego szczytu na starcie).
    Zwraca też `srednia_zyciowa`, `szczyt`, `zmiana_rdr` (wobec okna sprzed roku) i
    `iskra` dla kokpitu."""
    okno = max(1, int(okno_miesiecy or OKNO_1000KM_DOMYSLNE))
    pusty = {
        "punkty": [], "iskra": [], "okno": okno, "biezacy": None,
        "srednia_zyciowa": None, "szczyt": None, "zmiana_rdr": None,
    }
    if not auto_id:
        return pusty

    koszty = pobierz_koszty_miesieczne_wg_kategorii(auto_id, MAKS_MIESIECY_1000KM)
    kilometry = pobierz_przebieg_miesieczny(auto_id, MAKS_MIESIECY_1000KM)
    if not koszty or len(kilometry) != len(koszty):
        return pusty

    km_mies = [km for _y, _m, km in kilometry]
    # Pierwszy miesiąc z POLICZONYM dystansem. Wcześniejsze mają zero nie
    # dlatego, że auto stało, tylko dlatego, że nie ma jeszcze dwóch odczytów
    # licznika, z których da się cokolwiek odjąć.
    pierwszy = next((i for i, km in enumerate(km_mies) if km > 0), None)
    if pierwszy is None:
        return pusty

    kategorie = [k for k in KATEGORIE_BUDZETU if k != "razem"]
    punkty = []
    for i in range(max(okno - 1, pierwszy + okno - 1), len(koszty)):
        okien = range(i - okno + 1, i + 1)
        km_okna = sum(km_mies[j] for j in okien)
        if km_okna <= 0:
            continue
        sumy = {kat: sum(koszty[j][2][kat] for j in okien) for kat in kategorie}
        razem = sum(sumy.values())
        rok, miesiac, _ = koszty[i]
        punkt = {
            "rok": rok, "miesiac": miesiac, "klucz": f"{rok}-{miesiac:02d}",
            "km": km_okna, "razem": razem,
            "koszt": razem / km_okna * 1000,
        }
        punkt.update({kat: sumy[kat] / km_okna * 1000 for kat in kategorie})
        punkty.append(punkt)

    if not punkty:
        return pusty

    # Średnia życiowa liczona z TEJ SAMEJ historii, co krzywa — inaczej linia
    # odniesienia leżałaby wobec wykresu krzywo i nic by nie znaczyła.
    km_calosc = sum(km_mies[pierwszy:])
    koszt_calosc = sum(koszty[j][2]["razem"] for j in range(pierwszy, len(koszty)))
    srednia_zyciowa = (koszt_calosc / km_calosc * 1000) if km_calosc > 0 else None

    szczyt = max(punkty, key=lambda p: p["koszt"])
    ostatni = punkty[-1]

    # Rok do roku bierzemy po KLUCZU miesiąca, nie po pozycji w liście: punkt
    # bez kilometrów wypada z krzywej, więc „dwanaście pozycji wstecz” bywa
    # czymś innym niż „dwanaście miesięcy wstecz”.
    rok_temu_klucz = f"{ostatni['rok'] - 1}-{ostatni['miesiac']:02d}"
    rok_temu = next((p for p in punkty if p["klucz"] == rok_temu_klucz), None)
    zmiana_rdr = (((ostatni["koszt"] - rok_temu["koszt"]) / rok_temu["koszt"] * 100)
                  if rok_temu and rok_temu["koszt"] > 0 else None)

    krok = max(1, -(-len(punkty) // 24))
    iskra = [p["koszt"] for p in punkty[::krok]]
    if iskra and iskra[-1] != ostatni["koszt"]:
        iskra.append(ostatni["koszt"])

    return {
        "punkty": punkty,
        "iskra": iskra,
        "okno": okno,
        "biezacy": ostatni["koszt"],
        "srednia_zyciowa": srednia_zyciowa,
        "szczyt": szczyt,
        "zmiana_rdr": zmiana_rdr,
    }


def pobierz_statystyki_energii(auto_id) -> list[dict[str, Any]]:
    """Zużycie i koszty NA KAŻDE ŹRÓDŁO ENERGII osobno (auta jednoźródłowe — jedna
    sekcja). Lista w kolejności rodzajow_energii_pojazdu: {rodzaj, etykieta, jednostka,
    ilosc, koszt, liczba_wpisow, zuzycie (l/100km albo kWh/100km), dystans (odcinki
    między pełnymi TEGO źródła), koszt_km, cena_jednostkowa, ceny_ladowania}."""
    if not auto_id:
        return []

    domyslny = domyslny_rodzaj_energii(auto_id)
    wyniki = []

    with polacz_baze() as conn:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        for rodzaj in rodzaje_energii_pojazdu(auto_id):
            c.execute(
                "SELECT data, przebieg, litry, kwota, do_pelna, typ_ladowania FROM tankowania "
                "WHERE auto_id=? AND COALESCE(rodzaj_energii, ?) = ?",
                (auto_id, domyslny, rodzaj)
            )
            wiersze = c.fetchall()

            ilosc = sum(float(r["litry"] or 0) for r in wiersze)
            koszt = sum(float(r["kwota"] or 0) for r in wiersze)

            # Dystans i zużycie liczymy tą samą metodą, co pobierz_serie_spalania:
            # wyłącznie odcinki zamknięte dwoma tankowaniami „do pełna”.
            posortowane = sorted(
                ((parsuj_date(r["data"]), int(r["przebieg"] or 0), float(r["litry"] or 0), bool(r["do_pelna"]),
                  float(r["kwota"] or 0)) for r in wiersze),
                key=lambda t: (t[0], t[1])
            )
            pelne = [i for i, t in enumerate(posortowane) if t[3] and t[1] > 0]
            dystans_licz, ilosc_licz, koszt_licz = 0.0, 0.0, 0.0
            for a, b in zip(pelne, pelne[1:]):
                odcinek = posortowane[b][1] - posortowane[a][1]
                zuzyte = sum(posortowane[k][2] for k in range(a + 1, b + 1))
                if odcinek > 0 and zuzyte > 0:
                    dystans_licz += odcinek
                    ilosc_licz += zuzyte
                    koszt_licz += sum(posortowane[k][4] for k in range(a + 1, b + 1))

            zuzycie = (ilosc_licz / dystans_licz * 100) if dystans_licz > 0 else 0.0
            # Koszt tych samych tankowań, co litry: pierwszy pełny bak i dolewki po ostatnim
            # paliły się na kilometrach spoza odcinków (koszt/km nie zgadzał się ze spalaniem × ceną).
            koszt_km = (koszt_licz / dystans_licz) if dystans_licz > 0 else 0.0

            # Średnia cena za jednostkę — dla prądu dodatkowo w rozbiciu AC/DC,
            # bo szybkie ładowanie na trasie potrafi być kilka razy droższe.
            cena_jednostkowa = (koszt / ilosc) if ilosc > 0 else 0.0
            ceny_ladowania = {}
            if rodzaj == ENERGIA_PRAD:
                for typ in TYPY_LADOWANIA:
                    pasujace = [r for r in wiersze if str(r["typ_ladowania"] or "").upper() == typ]
                    suma_kwh = sum(float(r["litry"] or 0) for r in pasujace)
                    suma_kosztu = sum(float(r["kwota"] or 0) for r in pasujace)
                    if suma_kwh > 0:
                        ceny_ladowania[typ] = {
                            "cena": suma_kosztu / suma_kwh,
                            "ilosc": suma_kwh,
                            "koszt": suma_kosztu,
                            "liczba": len(pasujace),
                        }

            etykiety = etykiety_energii(rodzaj)
            # Przy dwóch źródłach zużycie jest liczone po CAŁYM przebiegu (tak
            # samo podaje je WLTP dla plug-inów) — nie po kilometrach
            # przejechanych na tym jednym źródle, bo tych nie da się wydzielić.
            wyniki.append({
                "rodzaj": rodzaj,
                "etykieta": ETYKIETY_RODZAJU[rodzaj],
                "jednostka": etykiety["jednostka"],
                "etykiety": etykiety,
                "ilosc": ilosc,
                "koszt": koszt,
                "liczba_wpisow": len(wiersze),
                "zuzycie": zuzycie,
                "dystans": dystans_licz,
                "koszt_km": koszt_km,
                "cena_jednostkowa": cena_jednostkowa,
                "ceny_ladowania": ceny_ladowania,
                "laczony_cykl": len(rodzaje_energii_pojazdu(auto_id)) > 1,
            })

    return wyniki


def pobierz_udzial_energii(auto_id):
    """Udział paliwa i prądu w WYDATKU na energię (plug-in). Świadomie koszt, nie
    kilometry — tych nie da się rozdzielić z samego licznika."""
    if not czy_pojazd_dwuzrodlowy(auto_id):
        return None
    statystyki = {s["rodzaj"]: s for s in pobierz_statystyki_energii(auto_id)}
    koszt_prad = statystyki.get(ENERGIA_PRAD, {}).get("koszt", 0.0)
    koszt_paliwo = statystyki.get(ENERGIA_PALIWO, {}).get("koszt", 0.0)
    razem = koszt_prad + koszt_paliwo
    if razem <= 0:
        return None
    return {
        "procent_prad": koszt_prad / razem * 100,
        "procent_paliwo": koszt_paliwo / razem * 100,
        "koszt_prad": koszt_prad,
        "koszt_paliwo": koszt_paliwo,
        "razem": razem,
    }


def pobierz_zasieg_ev(auto_id):
    """Szacowany REALNY zasięg na prądzie: pojemność baterii podzielona przez
    Twoje faktyczne zużycie. Katalogowy zasięg (WLTP) podajemy obok do porównania,
    bo w praktyce prawie zawsze jest wyższy od osiąganego.

    Zwraca None, gdy nie ma pojemności baterii albo policzonego zużycia."""
    if not auto_id:
        return None

    with polacz_baze() as conn:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute("SELECT pojemnosc_baterii, zasieg_ev, typ_paliwa FROM samochody WHERE id=?", (auto_id,))
        w = c.fetchone()
    if not w:
        return None

    typ = str(w["typ_paliwa"] or "")
    # WYŁĄCZNIE czysty elektryk. Przy hybrydzie plug-in „kWh/100km” liczy się po
    # CAŁYM przebiegu — także po kilometrach przejechanych na paliwie — więc
    # bateria podzielona przez tę wartość dałaby zasięg kilkukrotnie zawyżony.
    if typ not in TYPY_PALIWA_ELEKTRYCZNE:
        return None

    pojemnosc = _liczba_lub_none(w["pojemnosc_baterii"])
    deklarowany = _liczba_lub_none(w["zasieg_ev"])

    zuzycie = 0.0
    for s in pobierz_statystyki_energii(auto_id):
        if s["rodzaj"] == ENERGIA_PRAD:
            zuzycie = s["zuzycie"]
            break

    szacowany = None
    if pojemnosc and zuzycie > 0:
        # kWh / (kWh/100km) * 100 = km
        szacowany = pojemnosc / zuzycie * 100

    if szacowany is None and deklarowany is None:
        return None

    return {
        "pojemnosc": pojemnosc,
        "deklarowany": deklarowany,
        "szacowany": szacowany,
        "zuzycie": zuzycie,
        # Ile procent katalogowego zasięgu faktycznie osiągasz — liczba, której
        # nie da się wyczytać z żadnej broszury.
        "procent_deklarowanego": (szacowany / deklarowany * 100)
                                  if (szacowany and deklarowany and deklarowany > 0) else None,
    }


def podsumowanie_do_zrobienia(auto_id):
    """Ile rzeczy czeka na zrobienie, ile z nich jest pilnych i co wypada
    najbliżej. „Pilne” liczymy po TERMINIE (dacie albo przebiegu), a nie po
    priorytecie: zaległy termin jest faktem, priorytet tylko deklaracją."""
    if not auto_id:
        return None
    with polacz_baze() as conn:
        c = conn.cursor()
        c.execute(
            "SELECT tytul, priorytet, termin, szacowany_koszt, termin_przebieg FROM do_zrobienia "
            "WHERE auto_id=? AND wykonane=0",
            (auto_id,)
        )
        wiersze = c.fetchall()
    if not wiersze:
        return {"otwarte": 0, "po_terminie": 0, "najblizsze": None, "szacowany_koszt": 0.0}

    dzis = datetime.now().date()
    licznik = pobierz_aktualny_przebieg(auto_id) if any(w[4] for w in wiersze) else None
    po_terminie = 0
    z_terminem = []
    koszt = 0.0
    for tytul, priorytet, termin, szacunek, termin_km in wiersze:
        koszt += float(szacunek or 0.0)
        po_przebiegu = bool(termin_km and licznik and licznik >= termin_km)
        d = parsuj_date(termin)
        if d == datetime.min.date():
            po_terminie += po_przebiegu
            continue
        if d < dzis or po_przebiegu:
            po_terminie += 1
        z_terminem.append((d, str(tytul or ""), str(priorytet or "")))

    z_terminem.sort(key=lambda p: p[0])
    najblizsze = None
    if z_terminem:
        d, tytul, priorytet = z_terminem[0]
        najblizsze = {
            "tytul": tytul, "priorytet": priorytet,
            "data": d.strftime("%d.%m.%Y"), "dni": (d - dzis).days,
        }
    return {
        "otwarte": len(wiersze), "po_terminie": po_terminie,
        "najblizsze": najblizsze, "szacowany_koszt": koszt,
    }


__all__ = [
    "DNI_CISZY_W_DANYCH",
    "MAKS_MIESIECY_1000KM",
    "DNI_DLUGIEJ_CISZY_W_DANYCH",
    "ETYKIETY_GRUP_KONDYCJI",
    "HORYZONT_TERMINU_KONDYCJI",
    "KARY_KONDYCJI",
    "PRIORYTET_USTERKI",
    "SUFITY_KONDYCJI",
    "WAGA_DOKUMENTU",
    "koszt_na_1000km",
    "oblicz_kondycje_pojazdu",
    "pobierz_ciag_do_pelna",
    "pobierz_odcinki_spalania",
    "pobierz_przebieg_miesieczny",
    "pobierz_rozbicie_kondycji",
    "pobierz_serie_dziennego_przebiegu",
    "pobierz_serie_kosztu_km",
    "pobierz_serie_spalania",
    "pobierz_statystyki_energii",
    "pobierz_udzial_energii",
    "pobierz_zasieg_ev",
    "podsumowanie_do_zrobienia",
    "srednie_spalanie",
]
