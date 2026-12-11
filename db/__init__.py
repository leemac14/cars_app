"""Warstwa danych: SQLite, logika domenowa, eksport i import. Moduły ułożone od najmniej
zależnych (`stale`, `pamiec`, `polaczenie`) do najbardziej (`migracje`, za nią
`manifest_kopii`, `plik_pojazdu` i `pierwsze_kroki`); całość re-eksportowana tutaj, więc działa `db.cokolwiek(...)`."""

# Ten plik istnieje po to, żeby scalić moduły pakietu w jedną przestrzeń nazw —
# gwiazdki i „nieużywane” importy są tu zamierzone.
# ruff: noqa: F401, F403

from .stale import *
from .pamiec import *
from .polaczenie import *
from .pomocnicze import *
from .daty import *
from .ustawienia import *
from .nowosci import *
from .jednostki import *
from .synchronizacja import *
from .energia import *
from .notatki import *
from .zalaczniki import *
from .dokumenty import *
from .szkice import *
from .karoseria import *
from .kopie import *
from .stan_magazynu import *
from .ceny_czesci import *
from .magazyn import *
from .checklisty import *
from .przebieg import *
from .nazwy import *
from .kosz_wpisow import *
from .koszty import *
from .szablony import *
from .dolewki import *
from .awarie import *
from .do_zrobienia import *
from .opony import *
from .gwarancje import *
from .raty import *
from .ewidencja import *
from .zdrowie_danych import *
from .powiadomienia import *
from .statystyki import *
from .pojazd import *
from .premium import *
from .analiza import *
from .tagi import *
from .rejestry import *
from .wizyty import *
from .usuwanie import *
from .zmiana_opon import *
from .rozliczenia import *
from .kosz import *
from .nawigacja import *
from .odliczania import *
from .os_przyszlosci import *
from .kalendarz import *
from .plan_powiadomien import *
from .flota import *
from .kokpit import *
from .wyszukiwanie import *
from .os_czasu import *
from .eksport import *
from .raporty import *
from .import_csv import *
from .presety_importu import *
from .migracje import *
from .manifest_kopii import *
from .plik_pojazdu import *
from .pierwsze_kroki import *

from . import (
    stale,
    pamiec,
    polaczenie,
    pomocnicze,
    daty,
    ustawienia,
    nowosci,
    jednostki,
    synchronizacja,
    energia,
    notatki,
    zalaczniki,
    dokumenty,
    szkice,
    karoseria,
    kopie,
    stan_magazynu,
    ceny_czesci,
    magazyn,
    checklisty,
    przebieg,
    nazwy,
    kosz_wpisow,
    koszty,
    dolewki,
    awarie,
    do_zrobienia,
    opony,
    gwarancje,
    raty,
    ewidencja,
    zdrowie_danych,
    powiadomienia,
    statystyki,
    pojazd,
    premium,
    analiza,
    tagi,
    rejestry,
    wizyty,
    usuwanie,
    zmiana_opon,
    rozliczenia,
    kosz,
    nawigacja,
    odliczania,
    os_przyszlosci,
    kalendarz,
    plan_powiadomien,
    flota,
    kokpit,
    wyszukiwanie,
    os_czasu,
    eksport,
    raporty,
    import_csv,
    presety_importu,
    migracje,
    manifest_kopii,
    plik_pojazdu,
    pierwsze_kroki,
)

# Widok eksportu pyta wprost `db.FPDF is not None`, żeby wiedzieć, czy
# generowanie PDF jest w ogóle dostępne — nazwa musi więc zostać na wierzchu.
from .raporty import FPDF
