"""Wspólne elementy interfejsu. Moduły od `stale`, `format` do `nawigacja`; całość
re-eksportowana, więc działa `utils.cokolwiek(...)`."""

# Ten plik istnieje po to, żeby scalić moduły pakietu w jedną przestrzeń nazw —
# gwiazdki i „nieużywane” importy są tu zamierzone.
# ruff: noqa: F401, F403

from .stale import *
from .format import *
from .kod_qr import *
from .typografia import *
from .animacje import *
from .wyglad import *
from .szkielet import *
from .pozycja import *
from .miesiace import *
from .zgodnosc import *
from .haptyka import *
from .dialogi import *
from .zdrowie_danych import *
from .listy import *
from .filtry import *
from .sync_ui import *
from .formularze import *
from .magazyn import *
from .koszt_naprawy import *
from .gwarancja import *
from .notatki import *
from .zalaczniki import *
from .wykresy import *
from .pojazd import *
from .start import *
from .system import *
from .komponenty import *
from .reklamy import *
from .premium import *
from .warsztaty import *
from .ceny_czesci import *
from .awarie import *
from .wizyty import *
from .dolewki import *
from .opony import *
from .szkice import *
from .szablony import *
from .karoseria import *
from .kopie import *
from .plik_pojazdu import *
from .zaproszenia import *
from .powiadomienia import *
from .powiadomienia_telefonu import *
from .przyszlosc import *
from .kalendarz import *
from .flota import *
from .do_zrobienia import *
from .wykresy_analizy import *
from .nawigacja import *
from .zaznaczanie import *
from .dziennik_bledow import *
from .pierwsze_kroki import *

from . import (
    stale,
    format,
    kod_qr,
    typografia,
    animacje,
    wyglad,
    szkielet,
    pozycja,
    miesiace,
    zgodnosc,
    haptyka,
    dialogi,
    zdrowie_danych,
    listy,
    filtry,
    sync_ui,
    formularze,
    magazyn,
    koszt_naprawy,
    gwarancja,
    notatki,
    zalaczniki,
    wykresy,
    pojazd,
    start,
    system,
    komponenty,
    reklamy,
    premium,
    warsztaty,
    ceny_czesci,
    awarie,
    wizyty,
    dolewki,
    opony,
    szkice,
    szablony,
    karoseria,
    kopie,
    plik_pojazdu,
    zaproszenia,
    powiadomienia,
    powiadomienia_telefonu,
    przyszlosc,
    kalendarz,
    flota,
    do_zrobienia,
    wykresy_analizy,
    nawigacja,
    zaznaczanie,
    dziennik_bledow,
    pierwsze_kroki,
)
