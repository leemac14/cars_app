"""Rotujący log błędów — jedyne miejsce, w którym aplikacja zapisuje, co jej nie wyszło.
W korzeniu, nie w `utils/`, bo piszą tu wszystkie warstwy (także `db`, które nie zna
Fleta); zależności tylko ze standardowej biblioteki.

Do pliku trafiają: wyjątki nieobsłużone (`sys.excepthook`, także wątki i `__del__`),
`logging` od WARNING (m.in. „Task exception was never retrieved” z asyncio), wyjątki
połknięte świadomie (`log.polkniety("opis")`) i okruszki (start, zmiana ekranu). NIE
trafiają VIN-y, polisy, telefony ani kwoty. Diagnostyka nie ma prawa wywalić aplikacji:
brak zapisu = działanie bez logu.

Awaria (wyjątek, którego nikt nie złapał) zostawia obok logu znacznik; przy następnym
starcie kokpit prosi o „Wyślij log”, dopóki plik nie pójdzie albo baner nie dostanie ×."""

import json
import logging
import logging.handlers
import os
import re
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime


# Ścieżkę liczymy z tej samej zmiennej co `db/stale.py`, więc log siada obok
# bazy — również na Androidzie, gdzie katalog danych wskazuje Flet.
STORAGE_PATH = os.environ.get("FLET_APP_STORAGE_DATA", "")

PLIK_LOGU = os.path.join(STORAGE_PATH, "flota.log")

# 256 kB razy trzy pliki to około pół megabajta na dysku i kilka tysięcy
# wpisów — dość, żeby sięgnąć kilka dni wstecz, za mało, żeby cokolwiek zająć.
ROZMIAR_PLIKU = 256 * 1024

LICZBA_KOPII = 2

NAZWA_LOGGERA = "flota"

FORMAT = "%(asctime)s  %(levelname)-7s %(message)s"

FORMAT_CZASU = "%Y-%m-%d %H:%M:%S"

# Wpis zaczyna się od znacznika czasu; wiersze śladu wyjątku — nie. Po tym
# rozróżnieniu liczy się wpisy i wyszukuje ostatni błąd.
WZORZEC_WPISU = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s+(\w+)\s+(.*)$")

POZIOMY_BLEDU = ("ERROR", "CRITICAL")


_logger = logging.getLogger(NAZWA_LOGGERA)

_uchwyt = None

_haki_zalozone = False

# Znacznik awarii odczytany przy `wlacz()` — awaria z tej sesji czeka na następny start.
_awaria_przy_starcie = None

# Ostatni okruszek nawigacji; zakładka osobno, bo na „/” o ekranie mówi dopiero ona.
_ostatni_ekran = {"trasa": None, "zakladka": None}


class _FiltrPoziomow(logging.Filter):
    """Nasze wpisy od INFO w górę, cudze dopiero od WARNING.

    Bez tego wystarczyłoby, żeby ktoś podkręcił logowanie Fleta albo httpx na
    DEBUG, a plik zapełniłby się ruchem sieciowym — i wypchnął z rotacji jedyny
    wpis, dla którego log w ogóle powstał."""

    def filter(self, record):
        nasz = record.name == NAZWA_LOGGERA or record.name.startswith(NAZWA_LOGGERA + ".")
        return record.levelno >= (logging.INFO if nasz else logging.WARNING)


class _UchwytAwarii(logging.Handler):
    """Cudza awaria: wpis od ERROR ze śladem wyjątku — Flet (zdarzenie, `main()`), asyncio
    (zadanie), concurrent.futures (`page.run_task`). Wisi tylko na loggerze głównym, więc
    nasze `blad()` go nie mijają; cudzy ERROR bez wyjątku (zerwane połączenie) też nie."""

    def __init__(self):
        super().__init__(logging.ERROR)

    def emit(self, record):
        if record.exc_info and record.exc_info[0] is not None:
            _zanotuj_awarie(record.getMessage(), record.exc_info)


# ============================================================================
#  WŁĄCZENIE
# ============================================================================

def wlacz():
    """Zakłada plik logu i podpina haki wyjątków. Wołane raz, na starcie `main()`.

    Zwraca True, jeśli log faktycznie pisze. Powtórne wywołanie nic nie psuje —
    uchwyt i haki zakładają się tylko za pierwszym razem; znacznik awarii czyta się
    przy każdym (nowa sesja Fleta w tym samym procesie to też start)."""
    global _uchwyt, _awaria_przy_starcie

    if _uchwyt is None:
        try:
            folder = os.path.dirname(PLIK_LOGU)
            if folder:
                os.makedirs(folder, exist_ok=True)

            uchwyt = logging.handlers.RotatingFileHandler(
                PLIK_LOGU,
                maxBytes=ROZMIAR_PLIKU,
                backupCount=LICZBA_KOPII,
                encoding="utf-8",
                delay=True,
            )
            uchwyt.setLevel(logging.INFO)
            uchwyt.setFormatter(logging.Formatter(FORMAT, FORMAT_CZASU))
            uchwyt.addFilter(_FiltrPoziomow())

            _logger.setLevel(logging.INFO)
            # propagate=False, bo TEN SAM uchwyt wisi też na loggerze głównym —
            # bez tego każdy nasz wpis wylądowałby w pliku dwa razy.
            _logger.propagate = False
            _logger.addHandler(uchwyt)

            # Logger główny łapie cudze błędy: asyncio („Task exception was never
            # retrieved"), Fleta, httpx. Poziomu głównego NIE ruszamy — domyślne
            # WARNING jest dokładnie tym, czego chcemy.
            logging.getLogger().addHandler(uchwyt)
            logging.getLogger().addHandler(_UchwytAwarii())

            _uchwyt = uchwyt
        except Exception:
            return False

    _zaloz_haki()
    _awaria_przy_starcie = _wczytaj_awarie()
    return True


def czy_wlaczony():
    return _uchwyt is not None


def _zaloz_haki():
    """Trzy haki na wyjątki, których nikt nie złapał. Każdy woła poprzednika,
    żeby zachowanie Pythona (ślad na konsoli) zostało bez zmian."""
    global _haki_zalozone
    if _haki_zalozone:
        return

    poprzedni_glowny = sys.excepthook

    def _hak_glowny(typ, wartosc, slad):
        _zapisz("Nieobsłużony wyjątek", logging.ERROR, (typ, wartosc, slad))
        _zanotuj_awarie("Nieobsłużony wyjątek", (typ, wartosc, slad))
        poprzedni_glowny(typ, wartosc, slad)

    sys.excepthook = _hak_glowny

    poprzedni_watku = getattr(threading, "excepthook", None)
    if poprzedni_watku is not None:
        def _hak_watku(args):
            nazwa = getattr(getattr(args, "thread", None), "name", "?")
            wyjatek = (args.exc_type, args.exc_value, args.exc_traceback)
            _zapisz(f"Nieobsłużony wyjątek w wątku {nazwa}", logging.ERROR, wyjatek)
            _zanotuj_awarie(f"Nieobsłużony wyjątek w wątku {nazwa}", wyjatek)
            poprzedni_watku(args)

        threading.excepthook = _hak_watku

    poprzedni_niezglaszalny = getattr(sys, "unraisablehook", None)
    if poprzedni_niezglaszalny is not None:
        def _hak_niezglaszalny(args):
            # Wyjątki z `__del__` i z finalizatorów — Python nie ma ich komu
            # zgłosić, więc bez tego haka giną całkowicie.
            _zapisz(f"Błąd nie do zgłoszenia: {getattr(args, 'err_msg', '') or ''}".strip(),
                    logging.WARNING,
                    (args.exc_type, args.exc_value, args.exc_traceback))
            poprzedni_niezglaszalny(args)

        sys.unraisablehook = _hak_niezglaszalny

    _haki_zalozone = True


# ============================================================================
#  PISANIE
# ============================================================================

def _zapisz(wiadomosc, poziom=logging.INFO, wyjatek=None):
    try:
        _logger.log(poziom, str(wiadomosc), exc_info=wyjatek)
    except Exception:
        pass  # log, który wywala aplikację, jest gorszy od braku logu


def zapisz(wiadomosc):
    """Okruszek: start aplikacji, zmiana ekranu, wczytanie kopii. Bez śladu
    wyjątku — to nie jest błąd, tylko kontekst dla błędu, który dopiero będzie."""
    _zapisz(wiadomosc, logging.INFO)


def ekran(trasa=None, zakladka=None):
    """Okruszek nawigacji: trasa routera albo zakładka ekranu głównego `(numer, podzakładka)`.
    Ostatni zostaje w pamięci — awaria zapisuje go w znaczniku („na którym ekranie”)."""
    if zakladka is not None:
        _ostatni_ekran["zakladka"] = "/".join(str(x) for x in zakladka)
        _zapisz(f"zakładka: {_ostatni_ekran['zakladka']}", logging.INFO)
    else:
        _ostatni_ekran["trasa"] = trasa
        _zapisz(f"ekran: {trasa}", logging.INFO)


def ostrzezenie(wiadomosc):
    _zapisz(wiadomosc, logging.WARNING)


def blad(wiadomosc, wyjatek=None):
    """Błąd wraz ze śladem stosu. Wołane z bloku `except` bierze ślad bieżącego
    wyjątku; poza nim można podać wyjątek wprost."""
    if wyjatek is None:
        wyjatek = sys.exc_info()[0] is not None
    _zapisz(wiadomosc, logging.ERROR, wyjatek)


def polkniety(kontekst):
    """Wpis w miejscu, w którym aplikacja ŚWIADOMIE idzie dalej mimo błędu.

    Zamiennik dla `except Exception: pass`. Zachowanie programu się nie zmienia —
    zmienia się tylko to, że da się potem powiedzieć, co zostało połknięte.
    Poziom WARNING, nie ERROR: to nie jest awaria, to jest ślad."""
    typ, wartosc, _ = sys.exc_info()
    if typ is None:
        _zapisz(f"{kontekst}: nie powiodło się", logging.WARNING)
        return
    _zapisz(f"{kontekst}: {typ.__name__}: {wartosc}", logging.WARNING, True)


# ============================================================================
#  AWARIA DO ZGŁOSZENIA (T-14)
# ============================================================================
# Awaria = wyjątek, którego nikt nie złapał: haki (główny, wątki) i `_UchwytAwarii`. Znacznik
# (JSON obok logu): ostatnia awaria, jej ekran i ile ich było od ostatniego zgłoszenia.

def _plik_awarii():
    """Obok logu; liczony przy użyciu, bo testy podmieniają `PLIK_LOGU`."""
    return os.path.splitext(PLIK_LOGU)[0] + ".awaria"


def _wczytaj_awarie():
    try:
        with open(_plik_awarii(), "r", encoding="utf-8") as f:
            dane = json.load(f)
    except (OSError, ValueError):
        return None
    return dane if isinstance(dane, dict) and dane.get("czas") else None


def _zapisz_znacznik(dane):
    """Przez plik tymczasowy — proces potrafi zginąć zaraz po wyjątku."""
    sciezka = _plik_awarii()
    with open(sciezka + ".tmp", "w", encoding="utf-8") as f:
        json.dump(dane, f, ensure_ascii=False)
    os.replace(sciezka + ".tmp", sciezka)


def _zanotuj_awarie(wpis, wyjatek):
    """Ctrl+C i wyjście z programu (spoza `Exception`) awarią nie są."""
    typ, wartosc = wyjatek[0], wyjatek[1]
    if not (isinstance(typ, type) and issubclass(typ, Exception)):
        return
    try:
        liczba = (_wczytaj_awarie() or {}).get("liczba")
        _zapisz_znacznik({
            "czas": datetime.now().strftime(FORMAT_CZASU),
            "wpis": str(wpis)[:200],
            "wyjatek": f"{typ.__name__}: {wartosc}"[:200],
            "trasa": _ostatni_ekran["trasa"],
            "zakladka": _ostatni_ekran["zakladka"],
            "liczba": (liczba if isinstance(liczba, int) else 0) + 1,
        })
    except Exception:
        polkniety("znacznik awarii")


def awaria_do_zgloszenia():
    """Awaria sprzed tego startu, której nikt nie zgłosił: {czas, wpis, wyjatek, trasa,
    zakladka, liczba} albo None."""
    return dict(_awaria_przy_starcie) if _awaria_przy_starcie else None


def potwierdz_awarie(wyslano=False):
    """Koniec prośby o log. Wysłany plik niesie wszystko do tej chwili — znacznik znika;
    × zamyka pokazaną awarię, nowsza z tej sesji czeka na następny start."""
    global _awaria_przy_starcie
    pokazana, _awaria_przy_starcie = _awaria_przy_starcie, None
    if not (wyslano or pokazana) or not os.path.exists(_plik_awarii()):
        return
    obecna = _wczytaj_awarie()
    try:
        if wyslano or obecna is None or obecna == pokazana:
            os.remove(_plik_awarii())
        else:
            # Po pokazanej przyszła nowa: zostaje, a w liczniku bez tych, które × zamknął.
            obecna["liczba"] = max(1, int(obecna.get("liczba") or 1) - int(pokazana.get("liczba") or 0))
            _zapisz_znacznik(obecna)
    except (OSError, TypeError, ValueError):
        polkniety("zamknięcie znacznika awarii")


# ============================================================================
# POMIAR CZASU
# ============================================================================
# Pomiar startu w logu jedzie z „Wyślij log” — mówi, ile to trwało NA TYM telefonie i
# przy TYCH danych.

_pomiary = {}


@contextmanager
def zmierz(nazwa):
    """Mierzy czas bloku, zapisuje do logu i zapamiętuje do podsumowania.

    `finally`, nie `except`: wyjątek z mierzonego bloku ma polecieć dalej
    nietknięty. Pomiar jest obserwatorem, nie uczestnikiem."""
    poczatek = time.perf_counter()
    try:
        yield
    finally:
        milisekundy = (time.perf_counter() - poczatek) * 1000
        _pomiary[nazwa] = round(milisekundy, 1)
        _zapisz(f"czas: {nazwa} {milisekundy:.0f} ms", logging.INFO)


def pomiary() -> dict:
    """Kopia zebranych pomiarów: {nazwa: milisekundy}."""
    return dict(_pomiary)


def wyczysc_pomiary():
    _pomiary.clear()


def podsumowanie_pomiarow() -> str:
    """Jedna linijka: „init_db 2 ms · motyw 0 ms · pierwszy ekran 31 ms (razem 33 ms)"."""
    if not _pomiary:
        return "brak pomiarów"
    czesci = " · ".join(f"{nazwa} {ms:.0f} ms" for nazwa, ms in _pomiary.items())
    return f"{czesci} (razem {sum(_pomiary.values()):.0f} ms)"



# ============================================================================
#  CZYTANIE
# ============================================================================

def sciezki_logu():
    """Istniejące pliki logu, od najstarszego do najnowszego."""
    kandydaci = [f"{PLIK_LOGU}.{i}" for i in range(LICZBA_KOPII, 0, -1)] + [PLIK_LOGU]
    return [s for s in kandydaci if os.path.exists(s)]


def rozmiar():
    suma = 0
    for sciezka in sciezki_logu():
        try:
            suma += os.path.getsize(sciezka)
        except OSError:
            pass
    return suma


def tresc():
    """Cały log jako jeden tekst, najstarsze wpisy na górze."""
    czesci = []
    for sciezka in sciezki_logu():
        try:
            with open(sciezka, "r", encoding="utf-8", errors="replace") as f:
                czesci.append(f.read())
        except OSError:
            pass
    return "".join(czesci)


def ostatnie_linie(ile=150):
    linie = tresc().splitlines()
    return "\n".join(linie[-ile:])


def podsumowanie():
    """Liczby na kartę w Ustawieniach: ile wpisów, ile błędów, kiedy ostatni.

    Ostatni błąd jest tu najważniejszy — to jedyna rzecz, którą warto pokazać
    zanim ktokolwiek otworzy podgląd."""
    wpisy = bledy = ostrzezenia = 0
    ostatni_blad = None

    for linia in tresc().splitlines():
        dopasowanie = WZORZEC_WPISU.match(linia)
        if not dopasowanie:
            continue
        czas, poziom, wiadomosc = dopasowanie.groups()
        wpisy += 1
        if poziom in POZIOMY_BLEDU:
            bledy += 1
            ostatni_blad = (czas, wiadomosc)
        elif poziom == "WARNING":
            ostrzezenia += 1

    return {
        "rozmiar": rozmiar(),
        "pliki": len(sciezki_logu()),
        "wpisy": wpisy,
        "bledy": bledy,
        "ostrzezenia": ostrzezenia,
        "ostatni_blad": ostatni_blad,
    }


def wyczysc():
    """Kasuje log razem z plikami z rotacji. Zwraca liczbę skasowanych plików.

    Strumień zamykamy na chwilę, bo skasowanie pliku otwartego do zapisu na
    Windowsie po prostu się nie udaje. `delay=True` otworzy go z powrotem przy
    następnym wpisie, więc nie trzeba niczego przestawiać."""
    if _uchwyt is not None:
        try:
            _uchwyt.acquire()
            try:
                if _uchwyt.stream is not None:
                    _uchwyt.stream.close()
                    _uchwyt.stream = None
            finally:
                _uchwyt.release()
        except Exception:
            pass

    usuniete = 0
    for sciezka in sciezki_logu():
        try:
            os.remove(sciezka)
            usuniete += 1
        except OSError:
            pass

    # Pusty log nie powie, co się stało — prośba o niego znika razem z nim.
    global _awaria_przy_starcie
    _awaria_przy_starcie = None
    try:
        if os.path.exists(_plik_awarii()):
            os.remove(_plik_awarii())
    except OSError:
        polkniety("usunięcie znacznika awarii")
    return usuniete


# ============================================================================
#  RAPORT DO WYSŁANIA
# ============================================================================

def formatuj_rozmiar(bajty):
    """Rozmiar w bajtach po ludzku. ŚWIADOMA kopia `db.formatuj_rozmiar` (ten moduł nie
    importuje nic z projektu); zgodność pilnuje test."""
    if bajty < 1024:
        return f"{bajty} B"
    if bajty < 1024 * 1024:
        return f"{bajty / 1024:.1f} kB".replace(".", ",")
    return f"{bajty / (1024 * 1024):.1f} MB".replace(".", ",")


def odmien(liczba, jeden, dwa, wiele):
    """Polska odmiana przez liczbę: 1 wpis, 2 wpisy, 5 wpisów.

    Własna, choć drobna: `utils/format.py` jest po drugiej stronie granicy,
    której ten moduł świadomie nie przekracza."""
    liczba = abs(int(liczba))
    if liczba == 1:
        return jeden
    if 2 <= liczba % 10 <= 4 and not 12 <= liczba % 100 <= 14:
        return dwa
    return wiele


def nazwa_pliku_raportu(teraz=None):
    teraz = teraz or datetime.now()
    return f"log_flota_{teraz.strftime('%Y-%m-%d_%H%M')}.txt"


def zbierz_raport(dodatkowe=None):
    """Nagłówek diagnostyczny plus treść logu („Wyślij log”). `dodatkowe` — {etykieta:
    wartość} od wołającego (np. wersja Fleta i schematu)."""
    dane = podsumowanie()

    wiersze = {
        "Zebrano": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "Python": sys.version.split()[0],
        "System": sys.platform,
    }
    wiersze.update(dodatkowe or {})
    wiersze["Log"] = (
        f"{formatuj_rozmiar(dane['rozmiar'])} w {dane['pliki']} "
        f"{odmien(dane['pliki'], 'pliku', 'plikach', 'plikach')}, "
        f"{dane['wpisy']} {odmien(dane['wpisy'], 'wpis', 'wpisy', 'wpisów')} "
        f"(błędy: {dane['bledy']}, ostrzeżenia: {dane['ostrzezenia']})"
    )

    szerokosc = max((len(k) for k in wiersze), default=0) + 2
    naglowek = [
        "=" * 72,
        " LEEMAC APP — log diagnostyczny",
        "=" * 72,
    ]
    naglowek += [f"{k + ':':<{szerokosc}}{w}" for k, w in wiersze.items()]
    naglowek += [
        "",
        "W logu nie ma VIN-ów, numerów polis, telefonów ani kwot — wyłącznie",
        "komunikaty błędów i nazwy otwieranych ekranów.",
        "-" * 72,
        "",
    ]

    return "\n".join(naglowek) + (tresc() or "(log jest pusty)\n")


__all__ = [
    "FORMAT",
    "FORMAT_CZASU",
    "LICZBA_KOPII",
    "NAZWA_LOGGERA",
    "PLIK_LOGU",
    "POZIOMY_BLEDU",
    "ROZMIAR_PLIKU",
    "STORAGE_PATH",
    "WZORZEC_WPISU",
    "awaria_do_zgloszenia",
    "blad",
    "czy_wlaczony",
    "ekran",
    "formatuj_rozmiar",
    "odmien",
    "nazwa_pliku_raportu",
    "ostatnie_linie",
    "ostrzezenie",
    "podsumowanie",
    "podsumowanie_pomiarow",
    "polkniety",
    "pomiary",
    "potwierdz_awarie",
    "rozmiar",
    "sciezki_logu",
    "tresc",
    "wlacz",
    "wyczysc",
    "wyczysc_pomiary",
    "zmierz",
    "zapisz",
    "zbierz_raport",
]
