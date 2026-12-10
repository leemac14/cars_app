"""Rejestr ekranów, szuflada, skróty i paski nawigacji."""

import db
import flet as ft
import inspect
import re

from .stale import FS, IKONY_KOKPITU, KOLOR_STATUS, RADIUS
from .format import bez_ogonkow
from .wyglad import dol_bezpieczny, pasek_przewijany, pasek_zawijany, tlo_karty
from .haptyka import z_wibracja
from .dialogi import otworz_dialog, otworz_dno, pokaz_komunikat, pokaz_menu_grupowane, przejdz, zamknij_dialog, zamknij_dno
from .zalaczniki import abs_zalacznik
from .pojazd import ikona_nadwozia, sprzedaj_auto, usun_auto
from .start import logo_aplikacji
from .plik_pojazdu import wczytaj_pojazd_z_pliku, zapisz_pojazd_do_pliku
from .powiadomienia import pokaz_panel_wydatkow_cyklicznych, przycisk_dzwonka


# ==================== REJESTR EKRANÓW I NAWIGACJA BOCZNA ====================
# JEDEN spis ekranów napędza szufladę (utils.zbuduj_szuflade), skróty na Kokpicie i
# paski sekcji, wyszukiwarkę ekranów i „ostatnio używane” (db.zanotuj_uzycie_ekranu) —
# nowy ekran dopisany tu jest od razu we wszystkich.

GRUPY_EKRANOW = [
    # „Start” (Kokpit i Szukaj) celowo bez nagłówka w szufladzie — to punkty
    # wyjścia, a nie pozycje którejś kategorii; nie zwija się z akordeonem.
    {"id": "start",     "tytul": "Start",            "ikona": ft.Icons.SPACE_DASHBOARD, "kolor": ft.Colors.PRIMARY},
    {"id": "pojazd",    "tytul": "Pojazd",           "ikona": ft.Icons.DIRECTIONS_CAR, "kolor": ft.Colors.INDIGO_400},
    {"id": "serwis",    "tytul": "Serwis i zadania", "ikona": ft.Icons.BUILD_CIRCLE,   "kolor": ft.Colors.ORANGE_700},
    {"id": "koszty",    "tytul": "Koszty",           "ikona": ft.Icons.PAYMENTS,       "kolor": ft.Colors.GREEN_700},
    {"id": "analiza",   "tytul": "Analiza",          "ikona": ft.Icons.INSIGHTS,       "kolor": ft.Colors.PURPLE_400},
    {"id": "garaz",     "tytul": "Garaż i osoby",    "ikona": ft.Icons.GARAGE,         "kolor": ft.Colors.TEAL_600},
    {"id": "dane",      "tytul": "Dane i kopie",     "ikona": ft.Icons.FOLDER_COPY,    "kolor": ft.Colors.BLUE_GREY_500},
    {"id": "aplikacja", "tytul": "Aplikacja",        "ikona": ft.Icons.TUNE,           "kolor": ft.Colors.BLUE_GREY_500},
    # Działania na bieżącym aucie (sprzedaż, usunięcie) na samym dole — z dala od codziennych.
    {"id": "zarzadzaj", "tytul": "Zarządzaj pojazdem", "ikona": ft.Icons.MANAGE_ACCOUNTS, "kolor": ft.Colors.BROWN_400},
]


GRUPY_WG_ID = {g["id"]: g for g in GRUPY_EKRANOW}


# Klucze pozycji:
# - id — stały identyfikator (trafia do bazy: skróty, ostatnio używane);
# - trasa — dokąd prowadzi; brak = zakładka główna albo akcja;
# - zakladka / podzakladka — ekran w zakładce ekranu głównego;
# - akcja — nazwa akcji wymagającej kontekstu (eksport bazy, motyw…);
# - slowa — dodatkowe słowa do wyszukiwania.
EKRANY = [
    {"id": "kokpit", "tytul": "Kokpit", "opis": "Skróty, widżety i stan pojazdu",
     "ikona": ft.Icons.SPACE_DASHBOARD, "grupa": "start", "zakladka": 0,
     "slowa": ["start", "pulpit", "dashboard", "ekran główny", "widżety"]},
    {"id": "pojazd", "tytul": "Karta pojazdu", "opis": "Terminy, wartość, ubezpieczenie, ściągawka",
     "ikona": ft.Icons.BADGE, "grupa": "pojazd", "trasa": "/pojazd",
     "slowa": ["oc", "ac", "przegląd", "polisa", "vin", "dane techniczne", "assistance", "tablica", "ubezpieczenie"]},
    # Skarbiec (N-05): skany dokumentów z datami ważności. Opis i słowa bez „oc”, „olej”,
    # „koszt”, „opon”, „budż” i „rozrz” (tests/test_wyszukiwarka_ekranow.py).
    {"id": "dokumenty", "tytul": "Dokumenty pojazdu", "opis": "Dowód, polisy, umowa kupna, gwarancje i instrukcja ze skanami",
     "ikona": ft.Icons.FOLDER_SHARED, "grupa": "pojazd", "trasa": "/dokumenty",
     "slowa": ["skarbiec", "dokumenty", "dowód rejestracyjny", "polisa", "umowa", "gwarancja", "instrukcja",
               "książka serwisowa", "skan", "pdf", "papiery", "ważność"]},
    # Obok Karty pojazdu, bo odpowiada na pytanie, z którym się tam wchodzi
    # („kiedy przegląd?”) — tylko dla wszystkiego naraz, nie dla samych dokumentów.
    # Opis i słowa świadomie bez „oc”, „olej” i „koszt”: wyszukiwarka ma dla
    # nich swoje ekrany (tests/test_wyszukiwarka_ekranow.py).
    {"id": "ile-zostalo", "tytul": "Ile zostało do…", "opis": "Przegląd, polisy, interwały i okrągły przebieg od najbliższego",
     "ikona": ft.Icons.HOURGLASS_BOTTOM, "grupa": "pojazd", "trasa": "/ile-zostalo",
     "slowa": ["odliczanie", "ile zostało", "do kiedy", "termin", "terminy", "gwarancja", "polisa",
               "interwał", "kamień milowy", "okrągły przebieg", "przyszłość"]},
    # Oś przyszłości (N-02): to samo „do przodu”, co odliczania, ale jako
    # kalendarz z ratami, wpisami cyklicznymi i prognozą miesięcy. Opis i słowa
    # bez „oc”, „olej”, „koszt”, „opon” i „budż” — wyszukiwarka ma dla nich swoje
    # ekrany (tests/test_wyszukiwarka_ekranow.py).
    {"id": "co-przede-mna", "tytul": "Co przede mną", "opis": "Terminy, raty, wymiany i prognoza wydatków na 30, 90 albo 365 dni",
     "ikona": ft.Icons.EVENT_NOTE, "grupa": "pojazd", "trasa": "/co-przede-mna",
     "slowa": ["przyszłość", "plan", "kalendarz", "terminarz", "agenda", "nadchodzące", "do przodu",
               "urlop", "wakacje", "prognoza", "harmonogram", "zaplanowane", "cykliczne",
               "kalendarz telefonu", "ics", "przypomnienie w kalendarzu"]},
    {"id": "przebieg", "tytul": "Historia przebiegu", "opis": "Wszystkie odczyty licznika i ich źródła",
     "ikona": ft.Icons.SPEED, "grupa": "pojazd", "trasa": "/przebieg",
     "slowa": ["licznik", "kilometry", "km", "mile", "odczyt", "stan licznika", "przebiegi"]},
    {"id": "karoseria", "tytul": "Karoseria", "opis": "Zdjęcia lakieru, rys i uszkodzeń",
     "ikona": ft.Icons.PHOTO_CAMERA, "grupa": "pojazd", "trasa": "/karoseria",
     "slowa": ["lakier", "rysy", "wgniecenia", "zdjęcia", "szkody", "blacharka", "obchód", "przed i po"]},
    {"id": "timeline", "tytul": "Dziennik życia auta", "opis": "Oś czasu wszystkich zdarzeń",
     "ikona": ft.Icons.TIMELINE, "grupa": "pojazd", "trasa": "/timeline",
     "slowa": ["oś czasu", "kronika", "historia", "zdarzenia", "chronologia"]},

    {"id": "serwis", "tytul": "Podzespoły i interwały", "opis": "Olej, filtry, rozrząd — co i kiedy wymienić",
     "ikona": ft.Icons.HANDYMAN, "grupa": "serwis", "zakladka": 1,
     "slowa": ["części", "wymiana", "interwał", "olej", "filtr", "rozrząd", "klocki", "serwis"]},
    {"id": "wizyty", "tytul": "Wizyty w warsztacie", "opis": "Zbiorcze naprawy i przeglądy",
     "ikona": ft.Icons.HOME_REPAIR_SERVICE, "grupa": "serwis", "trasa": "/wizyty",
     "slowa": ["warsztat", "mechanik", "naprawa", "przegląd", "wizyta"]},
    # Karta warsztatu stoi przy wizytach: dzwoni się i jedzie tam, gdzie auto się
    # naprawia. Opis i słowa bez „oc”, „olej” i „koszt” — wyszukiwarka ma dla
    # nich swoje ekrany (tests/test_wyszukiwarka_ekranow.py).
    {"id": "warsztaty", "tytul": "Warsztaty", "opis": "Telefon, adres i mapa dojazdu do mechanika",
     "ikona": ft.Icons.CAR_REPAIR, "grupa": "serwis", "trasa": "/warsztaty",
     "slowa": ["mechanik", "wykonawca", "telefon", "zadzwoń", "adres", "mapa", "dojazd",
               "nawigacja", "kontakt"]},
    {"id": "do-zrobienia", "tytul": "Do zrobienia", "opis": "Lista rzeczy do załatwienia w aucie",
     "ikona": ft.Icons.CHECKLIST_RTL, "grupa": "serwis", "trasa": "/do-zrobienia",
     "stan": {"do_zrobienia_podzakladka": 0},
     "slowa": ["todo", "zadania", "lista", "plan", "przypomnienia"]},
    {"id": "wykonane", "tytul": "Wykonane zadania", "opis": "Historia zrobionych rzeczy z dniem i licznikiem",
     "ikona": ft.Icons.TASK_ALT, "grupa": "serwis", "trasa": "/do-zrobienia",
     "stan": {"do_zrobienia_podzakladka": 2},
     "slowa": ["zrobione", "wykonane", "historia zadań", "odhaczone", "dziennik zadań"]},
    # Checklisty i opony mieszkają w PODZAKŁADKACH innych ekranów, więc bez
    # własnego wpisu nie dało się do nich trafić ani z szuflady, ani
    # z wyszukiwarki — a to osobne rzeczy, nie warianty tego samego widoku.
    {"id": "checklisty", "tytul": "Checklisty", "opis": "Listy kontrolne odhaczane przed wyjazdem",
     "ikona": ft.Icons.FACT_CHECK, "grupa": "serwis", "trasa": "/do-zrobienia",
     "stan": {"do_zrobienia_podzakladka": 1},
     "slowa": ["checklista", "przed trasą", "przed wyjazdem", "lista kontrolna", "sprawdzić"]},
    # Magazyn stoi przy serwisie, a nie przy pojeździe: części schodzą z półki
    # na wizytach (patrz tabela wizyta_czesci_magazynu), więc myśli się o nim
    # razem z naprawami, a nie razem z dokumentami auta.
    {"id": "magazyn", "tytul": "Magazyn", "opis": "Opony, części i płyny na półce",
     "ikona": ft.Icons.INVENTORY_2, "grupa": "serwis", "trasa": "/magazyn",
     "stan": {"magazyn_zakladka": 1},
     "slowa": ["części", "płyny", "olej", "zapas", "półka", "stan magazynowy"]},
    # Dolewki (N-12) stoją przy magazynie: z półki idą prosto do silnika. „olej” w opisie i słowach
    # celowo — kto go szuka, chce też tego ekranu (listy w tests/test_wyszukiwarka_ekranow.py).
    {"id": "dolewki", "tytul": "Dolewki płynów", "opis": "Olej i płyny dolewane między wymianami, zużycie i ubytki",
     "ikona": ft.Icons.WATER_DROP, "grupa": "serwis", "trasa": "/dolewki",
     "slowa": ["dolewka", "dolewki", "dolać", "olej", "zużycie oleju", "płyn chłodniczy", "płyn hamulcowy",
               "adblue", "spryskiwacze", "ubytek", "silnik bierze"]},
    {"id": "opony", "tytul": "Opony", "opis": "Zestawy, bieżnik i sezonowa zmiana",
     "ikona": ft.Icons.TIRE_REPAIR, "grupa": "serwis", "trasa": "/magazyn",
     "stan": {"magazyn_zakladka": 0},
     "slowa": ["opony", "koła", "zimowe", "letnie", "bieżnik", "felgi", "sezon", "wymiana opon"]},

    # Skrzynka paragonów sfotografowanych na później (M-08). Opis i słowa bez
    # „koszt” i „oc” — wyszukiwarka ma dla nich swoje ekrany.
    {"id": "do-wpisania", "tytul": "Do wpisania", "opis": "Paragony sfotografowane na później",
     "ikona": ft.Icons.PENDING_ACTIONS, "grupa": "koszty", "trasa": "/do-wpisania",
     "slowa": ["paragon", "paragony", "zdjęcie paragonu", "szkic", "szkice", "kolejka", "na później",
               "aparat", "migawka", "faktura", "rachunek", "galeria"]},
    {"id": "paliwo", "tytul": "Tankowania", "opis": "Paliwo, prąd i spalanie",
     "ikona": ft.Icons.LOCAL_GAS_STATION, "grupa": "koszty", "zakladka": 2, "podzakladka": 0,
     "slowa": ["paliwo", "benzyna", "diesel", "lpg", "prąd", "ładowanie", "stacja", "spalanie", "litry"]},
    {"id": "inne", "tytul": "Inne koszty", "opis": "Myjnia, autostrady, parkingi, opłaty",
     "ikona": ft.Icons.RECEIPT_LONG, "grupa": "koszty", "zakladka": 2, "podzakladka": 1,
     "slowa": ["opłaty", "myjnia", "autostrada", "parking", "mandat", "ubezpieczenie", "wydatki"]},
    {"id": "cykliczne", "tytul": "Wydatki cykliczne", "opis": "Raty, abonamenty, powtarzalne czynności",
     "ikona": ft.Icons.AUTORENEW, "grupa": "koszty", "akcja": "cykliczne",
     "slowa": ["abonament", "rata", "co miesiąc", "powtarzalne", "przypomnienie"]},
    {"id": "budzet", "tytul": "Budżet pojazdu", "opis": "Limity na paliwo, serwis i wszystko razem",
     "ikona": ft.Icons.SAVINGS, "grupa": "koszty", "trasa": "/budzet",
     "slowa": ["limit", "budżet", "oszczędzanie", "próg", "wydatki miesięczne"]},
    {"id": "podzial", "tytul": "Podział kosztów", "opis": "Saldo wspólnego auta: kto komu ile oddaje",
     "ikona": ft.Icons.CALCULATE, "grupa": "koszty", "trasa": "/podzial",
     "slowa": ["rozliczenie", "rozliczone", "saldo", "wspólne", "składka", "kto płacił",
               "kto komu", "dług", "dzielenie"]},
    # Harmonogram rat (M-22): ile jeszcze zostało do spłaty, kiedy ostatnia
    # rata, wykup i odsetki. Opis i słowa bez „oc”, „olej” i „koszt” —
    # wyszukiwarka ma dla nich swoje ekrany (tests/test_wyszukiwarka_ekranow.py).
    {"id": "raty", "tytul": "Leasing i kredyt", "opis": "Harmonogram rat, wykup i ile zostało do spłaty",
     "ikona": ft.Icons.ACCOUNT_BALANCE, "grupa": "koszty", "trasa": "/raty",
     "slowa": ["leasing", "kredyt", "rata", "raty", "harmonogram", "wykup", "odsetki", "spłata",
               "do spłaty", "rata balonowa", "finansowanie", "pożyczka", "bank"]},
    {"id": "kalkulator", "tytul": "Kalkulator podróży", "opis": "Policz koszt trasy przed wyjazdem",
     "ikona": ft.Icons.MAP, "grupa": "koszty", "trasa": "/kalkulator",
     "slowa": ["trasa", "wyjazd", "podróż", "ile spali", "koszt przejazdu"]},
    # Ewidencja przebiegu (N-01): po co były kilometry — podział prywatne /
    # służbowe, kilometrówka i raport miesiąca. Opis i słowa bez „oc”, „olej”,
    # „koszt”, „opon”, „budż” i „rozrz” — wyszukiwarka ma dla nich dokładne
    # listy trafień (tests/test_wyszukiwarka_ekranow.py).
    {"id": "ewidencja", "tytul": "Ewidencja przebiegu",
     "opis": "Przejazdy służbowe i prywatne, kilometrówka i raport miesiąca",
     "ikona": ft.Icons.ALT_ROUTE, "grupa": "koszty", "trasa": "/ewidencja",
     "slowa": ["ewidencja", "kilometrówka", "przejazd", "przejazdy", "służbowe", "prywatne", "delegacja",
               "vat", "epp", "pracodawca", "zwrot", "kierowca", "cel wyjazdu", "skąd dokąd"]},

    {"id": "statystyki", "tytul": "Statystyki", "opis": "Liczby, wykresy, obserwacje i tabele",
     "ikona": ft.Icons.PIE_CHART, "grupa": "analiza", "zakladka": 3,
     "slowa": ["wykres", "średnie", "podsumowanie", "liczby", "tabele", "analiza", "trend", "obserwacje"]},
    {"id": "rok", "tytul": "Rok w pigułce", "opis": "Podsumowanie roku i grafika do wysłania",
     "ikona": ft.Icons.AUTO_AWESOME, "grupa": "analiza", "trasa": "/rok",
     "slowa": ["podsumowanie roku", "rok", "wrapped", "grafika", "roczne", "raport roczny"]},
    {"id": "miesiac", "tytul": "Miesiąc w pigułce", "opis": "Podsumowanie miesiąca i grafika do wysłania",
     "ikona": ft.Icons.CALENDAR_MONTH, "grupa": "analiza", "trasa": "/miesiac",
     "slowa": ["podsumowanie miesiąca", "miesiąc", "miesięczne", "wrapped", "grafika miesiąca",
               "raport miesięczny"]},
    {"id": "porownanie", "tytul": "Porównaj pojazdy", "opis": "Koszty i spalanie obok siebie",
     "ikona": ft.Icons.COMPARE_ARROWS, "grupa": "analiza", "trasa": "/porownanie",
     "slowa": ["porównanie", "które auto", "zestawienie", "werdykt", "radar"]},

    # Flota (N-07): wszystkie auta naraz. Opis i słowa bez „oc”, „olej”, „koszt”, „opon”,
    # „budż” i „rozrz” (tests/test_wyszukiwarka_ekranow.py).
    {"id": "flota", "tytul": "Flota", "opis": "Wszystkie auta naraz: wydatki, terminy i kondycja",
     "ikona": IKONY_KOKPITU["flota"], "grupa": "garaz", "trasa": "/flota",
     "slowa": ["wszystkie auta", "cały garaż", "kilka aut", "dwa auta", "rodzina", "suma", "razem",
               "terminy wszystkich", "najdroższe auto", "ile wydaję", "ile wydajemy"]},
    {"id": "auto-nowy", "tytul": "Dodaj pojazd", "opis": "Nowe auto w garażu",
     "ikona": ft.Icons.ADD_CIRCLE_OUTLINE, "grupa": "garaz", "trasa": "/auto/nowy",
     "kolor": ft.Colors.GREEN_700, "wymaga_pojazdu": False,
     "slowa": ["nowe auto", "dodaj samochód", "garaż"]},
    {"id": "auto-edytuj", "tytul": "Edytuj dane pojazdu", "opis": "Zmień nazwę, zdjęcie, terminy i dane techniczne",
     "ikona": ft.Icons.EDIT_NOTE, "grupa": "zarzadzaj", "akcja": "edytuj_pojazd",
     "slowa": ["edycja", "zmień dane", "popraw", "nazwa auta", "zdjęcie auta"]},
    {"id": "wspoldzielenie", "tytul": "Współdziel pojazd", "opis": "Zaproś domownika i synchronizuj dane",
     "ikona": ft.Icons.PEOPLE, "grupa": "garaz", "trasa": "/wspoldzielenie",
     "slowa": ["udostępnij", "rodzina", "partner", "synchronizacja", "chmura", "wspólne auto",
               "kod qr", "zaproszenie", "dołącz"]},
    {"id": "auto-do-pliku", "tytul": "Zapisz pojazd do pliku",
     "opis": "Auto ze zdjęciami w jednym pliku — na inny telefon albo dla kupującego",
     "ikona": ft.Icons.SAVE_ALT, "grupa": "zarzadzaj", "akcja": "zapisz_pojazd",
     "slowa": ["eksport pojazdu", "przenieś auto", "inny telefon", "kupujący", "przekaż historię", "zip"]},
    {"id": "auto-z-pliku", "tytul": "Wczytaj pojazd z pliku",
     "opis": "Auto z innego telefonu albo od poprzedniego właściciela",
     "ikona": ft.Icons.DRIVE_FOLDER_UPLOAD, "grupa": "garaz", "akcja": "wczytaj_pojazd", "wymaga_pojazdu": False,
     "slowa": ["import pojazdu", "przenieś auto", "nowy telefon", "od sprzedającego", "zip"]},
    {"id": "archiwum", "tytul": "Archiwum pojazdów", "opis": "Sprzedane auta z pełną historią",
     "ikona": ft.Icons.INVENTORY, "grupa": "garaz", "trasa": "/archiwum", "wymaga_pojazdu": False,
     "slowa": ["sprzedane", "archiwum", "byłe auta", "poprzedni samochód", "historia sprzedanych"]},
    {"id": "auto-sprzedaj", "tytul": "Sprzedaj pojazd", "opis": "Auto znika z garażu, historia zostaje",
     "ikona": ft.Icons.SELL, "grupa": "zarzadzaj", "akcja": "sprzedaj_pojazd",
     "slowa": ["sprzedaż", "sprzedane", "zbyłem", "oddałem auto", "archiwizuj"]},
    {"id": "auto-usun", "tytul": "Usuń pojazd", "opis": "Bieżące auto trafi do kosza",
     "ikona": ft.Icons.DELETE_OUTLINE, "grupa": "zarzadzaj", "akcja": "usun_pojazd",
     "kolor": ft.Colors.RED_700, "slowa": ["skasuj auto", "wyrzuć pojazd"]},

    {"id": "kopia", "tytul": "Kopia zapasowa bazy", "opis": "Zapisz całą bazę razem ze zdjęciami",
     "ikona": ft.Icons.BACKUP, "grupa": "dane", "akcja": "kopia", "wymaga_pojazdu": False,
     "slowa": ["backup", "zapisz bazę", "archiwum", "kopia"]},
    {"id": "wczytaj", "tytul": "Wczytaj kopię bazy", "opis": "Podmienia WSZYSTKIE dane w aplikacji",
     "ikona": ft.Icons.SETTINGS_BACKUP_RESTORE, "grupa": "dane", "akcja": "wczytaj",
     "kolor": ft.Colors.ORANGE_800, "wymaga_pojazdu": False,
     "slowa": ["przywróć bazę", "restore", "odtwórz", "wgraj kopię"]},
    {"id": "eksport", "tytul": "Eksport danych (CSV/PDF)", "opis": "Raport z wybranego okresu do wysłania",
     "ikona": ft.Icons.SUMMARIZE, "grupa": "dane", "trasa": "/eksport",
     "slowa": ["csv", "pdf", "raport", "wyślij", "arkusz", "excel"]},
    {"id": "import", "tytul": "Import z pliku CSV", "opis": "Tankowania, koszty i serwis z arkusza albo innej aplikacji",
     "ikona": ft.Icons.INPUT, "grupa": "dane", "trasa": "/import",
     "slowa": ["wczytaj csv", "arkusz", "excel", "migracja", "przenieś dane", "fuelio", "drivvo", "acar",
               "simply auto"]},
    # Zdrowie danych (N-08): nieścisłości z całej aplikacji w jednym miejscu. Opis i słowa bez
    # „oc”, „olej”, „koszt”, „opon”, „budż” i „rozrz” (tests/test_wyszukiwarka_ekranow.py).
    {"id": "zdrowie-danych", "tytul": "Zdrowie danych",
     "opis": "Cofki licznika, dziwne ceny, martwe pliki i duplikaty nazw w jednym miejscu",
     "ikona": ft.Icons.HEALTH_AND_SAFETY, "grupa": "dane", "trasa": "/zdrowie-danych",
     "slowa": ["błędy", "nieścisłości", "cofka", "skok licznika", "literówka", "duplikaty", "martwe pliki",
               "brakujące zdjęcia", "porządki", "sprzątanie", "jakość danych", "weryfikacja", "to nie błąd"]},
    {"id": "kosz", "tytul": "Kosz", "opis": "Przywróć usunięte wpisy i pojazdy",
     "ikona": ft.Icons.DELETE_SWEEP, "grupa": "dane", "trasa": "/kosz", "wymaga_pojazdu": False,
     "slowa": ["usunięte", "przywróć", "odzyskaj", "kosz", "skasowane"]},

    {"id": "szukaj", "tytul": "Szukaj we wszystkim", "opis": "Wpisy, notatki, kwoty i ekrany",
     "ikona": ft.Icons.SEARCH, "grupa": "start", "trasa": "/szukaj",
     "slowa": ["wyszukiwarka", "znajdź", "szukaj"]},
    {"id": "ustawienia", "tytul": "Ustawienia", "opis": "Waluta, progi powiadomień, kokpit, kosz",
     "ikona": ft.Icons.SETTINGS, "grupa": "aplikacja", "trasa": "/ustawienia", "wymaga_pojazdu": False,
     "slowa": ["konfiguracja", "opcje", "waluta", "progi", "powiadomienia", "preferencje",
               "jednostki", "mile", "kilometry", "mpg", "spalanie"]},
    # Historia zmian aplikacji; raz po aktualizacji otwiera się sama (db/nowosci.py,
    # main.py). Opis i słowa bez „oc”, „olej” i „koszt” — wyszukiwarka ma dla
    # nich swoje ekrany (tests/test_wyszukiwarka_ekranow.py).
    {"id": "co-nowego", "tytul": "Co nowego", "opis": "Zmiany w kolejnych wersjach aplikacji",
     "ikona": ft.Icons.NEW_RELEASES, "grupa": "aplikacja", "trasa": "/co-nowego", "wymaga_pojazdu": False,
     "slowa": ["nowości", "nowe funkcje", "zmiany", "historia zmian", "wersja", "aktualizacja",
               "changelog"]},
    {"id": "polityka", "tytul": "Polityka prywatności", "opis": "Jakie dane zostają w telefonie i jak je usunąć",
     "ikona": ft.Icons.PRIVACY_TIP, "grupa": "aplikacja", "trasa": "/polityka", "wymaga_pojazdu": False,
     "slowa": ["prywatność", "dane osobowe", "rodo", "usunięcie danych", "kontakt", "e-mail", "regulamin"]},
    # Premium w wersji ze Sklepu Play (utils/premium.py); poza nią ekran mówi, że wszystko odblokowane.
    {"id": "premium", "tytul": "Premium", "opis": "Bez reklam, więcej aut i udostępnianie",
     "ikona": ft.Icons.WORKSPACE_PREMIUM, "grupa": "aplikacja", "trasa": "/premium", "wymaga_pojazdu": False,
     "slowa": ["reklamy", "bez reklam", "zakup", "kupić", "odblokuj", "pełna wersja", "przywróć zakup",
               "drugie auto"]},
    {"id": "motyw", "tytul": "Motyw aplikacji", "opis": "Jasny, ciemny albo według telefonu",
     "ikona": ft.Icons.BRIGHTNESS_AUTO, "grupa": "aplikacja", "akcja": "motyw", "wymaga_pojazdu": False,
     "slowa": ["ciemny", "jasny", "tryb nocny", "wygląd", "kolory"]},
]


EKRANY_WG_ID = {e["id"]: e for e in EKRANY}


# (zakładka, podzakładka) -> id ekranu. Dzięki temu szuflada potrafi podświetlić
# miejsce, w którym użytkownik właśnie stoi, także wtedy, gdy adres to zwykłe "/".
EKRAN_ZAKLADKI = {}

for _e in EKRANY:
    if _e.get("zakladka") is not None:
        EKRAN_ZAKLADKI[(int(_e["zakladka"]), int(_e.get("podzakladka") or 0))] = _e["id"]


def ekran_zakladki(zakladka, podzakladka=0):
    """Id ekranu zakładki głównej. Podzakładka liczy się tylko tam, gdzie jest
    (Koszty) — zapamiętane „Inne koszty” nie gasi podświetlenia na Kokpicie."""
    zakladka = int(zakladka or 0)
    return EKRAN_ZAKLADKI.get((zakladka, int(podzakladka or 0))) or EKRAN_ZAKLADKI.get((zakladka, 0))


# Pierwszy segment adresu -> id ekranu. Adresy wieloczłonowe (np. /auto/nowy)
# są pomijane: to formularze, a nie miejsca, do których się wraca.
EKRANY_WG_SEGMENTU = {}

for _e in EKRANY:
    _trasa = _e.get("trasa")
    if not _trasa:
        continue
    _segmenty = [s for s in _trasa.split("/") if s]
    if len(_segmenty) == 1:
        EKRANY_WG_SEGMENTU.setdefault(_segmenty[0], _e["id"])


# Ekrany rozpoznawane po adresie ORAZ po stanie (Checklisty = /do-zrobienia
# z podzakładką 1). Bez tego „Ostatnio” zapisywałoby zawsze pozycję nadrzędną.
EKRANY_ZE_STANEM = [e for e in EKRANY if e.get("stan") and e.get("trasa")]


def _ekran_po_stanie(segment, state):
    """Wariant ekranu pasujący do BIEŻĄCEGO stanu — albo None, jeśli żaden."""
    for ekran in EKRANY_ZE_STANEM:
        segmenty_e = [s for s in ekran["trasa"].split("/") if s]
        if len(segmenty_e) != 1 or segmenty_e[0] != segment:
            continue
        if all(getattr(state, pole, None) == wartosc for pole, wartosc in ekran["stan"].items()):
            return ekran["id"]
    return None


def zanotuj_ekran_dla_trasy(state, segmenty):
    """Jedno miejsce, w którym zapisuje się „byłem tu”. Woła je router (patrz
    main.trasa_zmieniona), więc historia jest kompletna niezależnie od tego,
    czy ekran otwarto z szuflady, z kafelka, czy z linku wewnątrz innego ekranu."""
    try:
        if segmenty:
            ekran_id = _ekran_po_stanie(segmenty[0], state) or EKRANY_WG_SEGMENTU.get(segmenty[0])
        else:
            ekran_id = EKRAN_ZAKLADKI.get(
                (int(getattr(state, "zakladka", 0) or 0),
                 int(getattr(state, "koszty_podzakladka", 0) or 0))
            )
        if ekran_id:
            db.zanotuj_uzycie_ekranu(ekran_id)
    except Exception:
        pass


def kolor_ekranu(ekran):
    """Kolor pozycji: własny, a jak go nie ma — kolor grupy. Dzięki temu ta sama
    rzecz ma ten sam kolor w szufladzie, w skrótach i w wynikach wyszukiwania."""
    if not ekran:
        return ft.Colors.PRIMARY
    if ekran.get("kolor"):
        return ekran["kolor"]
    return (GRUPY_WG_ID.get(ekran.get("grupa"), {}) or {}).get("kolor") or ft.Colors.PRIMARY


def ekrany_grupy(grupa_id, akcje=None, ma_pojazd=True):
    """Pozycje jednej grupy, już odsiane: bez ekranów wymagających pojazdu, gdy
    go nie ma, i bez akcji, dla których wołający nie dostarczył obsługi."""
    wynik = []
    for ekran in EKRANY:
        if ekran.get("grupa") != grupa_id:
            continue
        if ekran.get("wymaga_pojazdu", True) and not ma_pojazd:
            continue
        if ekran.get("akcja") and not (akcje or {}).get(ekran["akcja"]):
            continue
        wynik.append(ekran)
    return wynik


def uruchom_akcje(page: ft.Page, obsluga):
    """Wywołuje akcję z rejestru — zwykłą albo async. Lambdy z `akcje_nawigacji`
    ukrywają `async def`, a nieawaitowana korutyna po cichu nic nie robiła;
    page.run_task wymaga prawdziwego `async def`, więc korutynę opakowuje osobna
    funkcja."""
    wynik = obsluga()
    if not inspect.isawaitable(wynik):
        return

    async def _dokoncz():
        try:
            await wynik
        except Exception as ex:
            pokaz_komunikat(page, f"Nie udało się wykonać akcji: {ex}", KOLOR_STATUS["error"])

    page.run_task(_dokoncz)


def otworz_ekran(page: ft.Page, state, ekran, akcje=None, widok=None):
    """Wejście na ekran z rejestru (po id albo wpisie). „Ostatnio używane” prowadzi
    router (zanotuj_ekran_dla_trasy); tu zapisujemy tylko AKCJE. `widok` — gdy ekran
    główny jest na wierzchu, zakładka przełącza się w miejscu z przejściem."""
    if isinstance(ekran, str):
        ekran = EKRANY_WG_ID.get(ekran)
    if not ekran:
        return

    if ekran.get("akcja"):
        db.zanotuj_uzycie_ekranu(ekran["id"])
        obsluga = (akcje or {}).get(ekran["akcja"])
        if obsluga:
            uruchom_akcje(page, obsluga)
        return

    # Ekrany mieszkające w PODZAKŁADCE innego widoku (Checklisty, Opony) niosą
    # w rejestrze pola stanu, które trzeba ustawić przed nawigacją. Dzięki temu
    # jeden wpis w EKRANY wystarczy, żeby taka pozycja działała w szufladzie,
    # w skrótach, w „Ostatnio” i w wyszukiwarce naraz.
    for pole, wartosc in (ekran.get("stan") or {}).items():
        try:
            setattr(state, pole, wartosc)
        except Exception:
            pass

    if ekran.get("zakladka") is not None:
        podzakladka = int(ekran["podzakladka"]) if ekran.get("podzakladka") is not None else None
        if podzakladka is not None:
            db.zapamietaj_podzakladke_kosztow(podzakladka)

        przelacz = getattr(widok, "przelacz_zakladke", None)
        if przelacz:
            przelacz(int(ekran["zakladka"]), podzakladka)
            return

        state.zakladka = int(ekran["zakladka"])
        if podzakladka is not None:
            state.koszty_podzakladka = podzakladka
        przejdz(page, "/")
        return

    if ekran.get("trasa"):
        przejdz(page, ekran["trasa"])


# Od tej długości fraza trafiająca w treść wpisu może wygrać z ekranem: „rozrząd”,
# „olej” to słowa z DANYCH; krótka fraza („rok”, „oc”) mówi za mało.
DLUGA_FRAZA_OD = 4

# Od tej wagi trafienie nie jest już w tytule, tylko w opisie albo słowach
# pomocniczych — przy długiej frazie z trafieniami we wpisy taki ekran schodzi
# pod wpisy.
WAGA_POMOCNICZA = 2


def _tekst_pomocniczy(ekran):
    """Opis i słowa pomocnicze w jednym tekście. Sklejone znakiem nowej linii,
    którego nie da się wpisać w pole wyszukiwarki — fraza nie łączy się przez
    granicę dwóch różnych słów pomocniczych."""
    czesci = [ekran.get("opis", "")] + list(ekran.get("slowa") or [])
    return bez_ogonkow("\n".join(czesci).lower())


def _zaczyna_slowo(fraza, tekst):
    """Fraza musi ZACZYNAĆ słowo. Fragment ze środka to przypadek: „oc” siedzi
    w „samochód”, „klocki” i „tryb nocny”, a nie jest o żadnym z tych ekranów.
    Fraza wielowyrazowa („wymiana op”) działa tak samo — liczy się jej początek."""
    return re.search(r"(?<!\w)" + re.escape(fraza), tekst) is not None


def _trafienia_ekranow(fraza, akcje=None, ma_pojazd=True):
    """[(waga, ekran)] od najlepszego: 0 — tytuł zaczyna się od frazy, 1 — fraza
    gdziekolwiek w tytule, WAGA_POMOCNICZA — fraza zaczyna słowo opisu albo słów
    pomocniczych."""
    fraza = bez_ogonkow((fraza or "").strip().lower())
    if not fraza:
        return []

    trafienia = []
    for ekran in EKRANY:
        if ekran.get("wymaga_pojazdu", True) and not ma_pojazd:
            continue
        if ekran.get("akcja") and not (akcje or {}).get(ekran["akcja"]):
            continue

        tytul = bez_ogonkow(ekran.get("tytul", "").lower())
        if tytul.startswith(fraza):
            waga = 0
        elif fraza in tytul:
            waga = 1
        elif _zaczyna_slowo(fraza, _tekst_pomocniczy(ekran)):
            waga = WAGA_POMOCNICZA
        else:
            continue
        trafienia.append((waga, ekran))

    trafienia.sort(key=lambda p: (p[0], p[1]["tytul"]))
    return trafienia


def znajdz_ekrany(fraza, akcje=None, ma_pojazd=True, limit=6):
    """Dopasowanie ekranów do frazy z wyszukiwarki. Trafienie w TYTUŁ waży więcej
    niż w opis czy słowa pomocnicze — kto wpisuje „rok”, szuka Roku w pigułce, a
    nie każdego ekranu, który ma gdzieś słowo „roczny”."""
    return [e for _, e in _trafienia_ekranow(fraza, akcje, ma_pojazd)[:limit]]


def rozstaw_ekrany(fraza, sa_wpisy, akcje=None, ma_pojazd=True, limit=6):
    """(nad_wpisami, pod_wpisami) — miejsce pasujących ekranów w wyszukiwarce. Wszystkie
    NAD, gdy fraza krótsza niż DLUGA_FRAZA_OD albo bez trafień we wpisach; inaczej
    trafienie w tytuł nad, tylko w opis lub słowa — pod. Limit obejmuje obie grupy."""
    trafienia = _trafienia_ekranow(fraza, akcje, ma_pojazd)[:limit]
    if not sa_wpisy or len((fraza or "").strip()) < DLUGA_FRAZA_OD:
        return [e for _, e in trafienia], []
    nad = [e for waga, e in trafienia if waga < WAGA_POMOCNICZA]
    pod = [e for waga, e in trafienia if waga >= WAGA_POMOCNICZA]
    return nad, pod


def _akcja_pozycji(po_kliknieciu, ekran):
    """Handler pozycji szuflady MUSI być korutyną, bo najpierw trzeba poczekać na
    zasunięcie panelu, a dopiero potem przełączyć ekran. Zwykła lambda zwracająca
    korutynę zostałaby po cichu porzucona — panel zostałby otwarty nad nowym
    ekranem, a nikt nie zobaczyłby żadnego błędu."""
    async def klik(e):
        await po_kliknieciu(ekran)
    return klik


def _wiersz_szuflady(ekran, liczniki, aktywny, po_kliknieciu):
    """Pozycja szuflady: ikona w kolorze grupy, nazwa (do 2 linii) i krótki opis
    pod spodem. Wcięta względem nagłówka sekcji, żeby było widać, do czego należy;
    aktywny ekran dostaje wypełnione tło."""
    kolor = kolor_ekranu(ekran)
    licznik = (liczniki or {}).get(ekran["id"])

    teksty = [ft.Text(
        ekran["tytul"], size=FS["body"], max_lines=2, overflow=ft.TextOverflow.ELLIPSIS,
        weight="bold" if aktywny else "w500", color=kolor if aktywny else ft.Colors.ON_SURFACE,
    )]
    if ekran.get("opis"):
        teksty.append(ft.Text(
            ekran["opis"], size=FS["caption"], max_lines=2, overflow=ft.TextOverflow.ELLIPSIS,
            color=ft.Colors.ON_SURFACE_VARIANT,
        ))

    tresc = [
        ft.Icon(ekran["ikona"], size=20, color=kolor),
        ft.Column(teksty, spacing=1, tight=True, expand=True),
    ]
    if licznik:
        tresc.append(ft.Container(
            padding=ft.Padding(7, 1, 7, 1), border_radius=RADIUS["pill"],
            bgcolor=ft.Colors.with_opacity(0.18, KOLOR_STATUS["warning"]),
            content=ft.Text(str(licznik) if licznik < 100 else "99+", size=10,
                            weight="bold", color=KOLOR_STATUS["warning"]),
        ))

    return ft.Container(
        padding=ft.Padding(22, 8, 12, 8), border_radius=RADIUS["lg"], ink=True,
        bgcolor=ft.Colors.with_opacity(0.13, kolor) if aktywny else None,
        on_click=_akcja_pozycji(po_kliknieciu, ekran),
        content=ft.Row(tresc, spacing=14, vertical_alignment=ft.CrossAxisAlignment.CENTER),
    )


def _naglowek_grupy_szuflady(grupa, liczba=None, zwinieta=False, on_click=None, ikona=None,
                             kolor=None, ma_aktywny=False):
    """Nagłówek sekcji szuflady w kolorze grupy. Z `on_click` zwija i rozwija
    sekcję (strzałka, licznik pozycji); `ma_aktywny` — w środku jest bieżący
    ekran, więc zwinięty nagłówek dostaje tło, żeby nie zgubić „gdzie jestem”."""
    kolor = kolor or ft.Colors.ON_SURFACE_VARIANT
    tresc = []
    if ikona:
        tresc.append(ft.Icon(ikona, size=18, color=kolor))
    tresc.append(ft.Text(
        grupa["tytul"].upper(), size=FS["label"], weight="bold", expand=True,
        max_lines=2, overflow=ft.TextOverflow.ELLIPSIS, color=kolor,
        style=ft.TextStyle(letter_spacing=0.6),
    ))
    if liczba and zwinieta:
        tresc.append(ft.Container(
            padding=ft.Padding(7, 1, 7, 1), border_radius=RADIUS["pill"],
            bgcolor=ft.Colors.with_opacity(0.12, kolor),
            content=ft.Text(str(liczba), size=FS["caption"], color=kolor),
        ))
    if on_click:
        tresc.append(ft.Icon(
            ft.Icons.EXPAND_MORE if zwinieta else ft.Icons.EXPAND_LESS,
            size=20, color=kolor,
        ))

    return ft.Container(
        padding=ft.Padding(14, 11, 10, 11),
        border_radius=RADIUS["md"],
        ink=bool(on_click),
        bgcolor=ft.Colors.with_opacity(0.08, kolor) if (ma_aktywny and zwinieta) else None,
        on_click=(lambda e: on_click()) if on_click else None,
        tooltip=("Rozwiń sekcję" if zwinieta else "Zwiń sekcję") if on_click else None,
        content=ft.Row(tresc, spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
    )


def _kreska_szuflady():
    return ft.Container(padding=ft.Padding(16, 2, 16, 2),
                        content=ft.Divider(height=1, thickness=1, color=ft.Colors.OUTLINE_VARIANT))


def zbuduj_szuflade(page: ft.Page, state, akcje=None, aktywny_ekran=None, on_pojazdy=None, widok=None):
    """Boczna szuflada — GŁÓWNA mapa aplikacji: wszystkie ekrany pogrupowane, zawsze w
    tej samej kolejności. Sekcje działają jak akordeon (rozwinięcie jednej zwija
    pozostałe); przy budowie rozwinięta jest sekcja bieżącego ekranu, na Kokpicie —
    ostatni zapisany układ (`szuflada_zwiniete`). `widok` — widok szuflady (do
    zasunięcia), podawany, bo przy budowie nie ma go jeszcze w page.views."""
    akcje = akcje or {}
    ma_pojazd = bool(state.auto_id)
    liczniki = db.liczniki_nawigacji(state.auto_id) if ma_pojazd else {}

    # Szufladę tworzymy PUSTĄ i wypełniamy w odbuduj(): zwinięcie sekcji podmienia
    # jej zawartość w miejscu, bez przeładowania całego ekranu i bez zamykania
    # panelu, w którym użytkownik właśnie szuka.
    szuflada = ft.NavigationDrawer(
        controls=[],
        bgcolor=ft.Colors.SURFACE,
        tile_padding=ft.Padding(4, 0, 4, 0),
    )
    grupa_aktywnego = (EKRANY_WG_ID.get(aktywny_ekran) or {}).get("grupa")
    sekcje = [(g, ekrany_grupy(g["id"], akcje, ma_pojazd)) for g in GRUPY_EKRANOW if g["id"] != "start"]
    sekcje = [(g, pozycje) for g, pozycje in sekcje if pozycje]
    grupy_sekcji = {g["id"] for g, _ in sekcje}

    # Stan zwinięcia żyje w zbiorze (a nie tylko w bazie): dawniej sekcja bieżącego
    # ekranu była wymuszenie rozwinięta, więc dotknięcie jej nagłówka zmieniało
    # zapis, ale nie ekran.
    zapisane = db.pobierz_zwiniete_grupy_szuflady()
    zwiniete = set(grupy_sekcji) if zapisane is None else set(zapisane)
    if grupa_aktywnego in grupy_sekcji:
        zwiniete = (zwiniete - grupy_sekcji) | (grupy_sekcji - {grupa_aktywnego})

    async def przejdz_do(ekran):
        # Najpierw zasuwamy panel, DOPIERO potem przełączamy ekran. Odwrotna
        # kolejność zostawia szufladę wysuniętą nad świeżo zbudowanym widokiem,
        # bo zamknięcie trafia już w kontrolkę, której nie ma w drzewie.
        await _zamknij_szuflade(widok)
        otworz_ekran(page, state, ekran, akcje)

    def wiersz(ekran):
        return _wiersz_szuflady(
            ekran, liczniki,
            aktywny=(ekran["id"] == aktywny_ekran), po_kliknieciu=przejdz_do,
        )

    def zapisz_i_odbuduj():
        db.zapisz_zwiniete_grupy_szuflady(sorted(zwiniete))
        odbuduj()

    def przelacz(grupa_id):
        if grupa_id in zwiniete:
            if grupa_id in grupy_sekcji:
                zwiniete.update(grupy_sekcji)   # akordeon: otwarta tylko jedna
            zwiniete.discard(grupa_id)
        else:
            zwiniete.add(grupa_id)
        zapisz_i_odbuduj()

    def przelacz_wszystkie(e):
        if grupy_sekcji <= zwiniete:
            zwiniete.difference_update(grupy_sekcji)
        else:
            zwiniete.update(grupy_sekcji)
        zapisz_i_odbuduj()

    def odbuduj():
        elementy = [_naglowek_szuflady(page, state, on_pojazdy, widok)]

        # Kokpit i Szukaj stoją zaraz pod nagłówkiem — punkty wyjścia, nie kategoria.
        elementy.extend(wiersz(e) for e in ekrany_grupy("start", akcje, ma_pojazd))

        if ma_pojazd:
            # Zakładki są odległe o jedno dotknięcie dolnego paska, więc trzymanie
            # ich w „Ostatnio” tylko zapychałoby miejsce ekranom, które NAPRAWDĘ
            # trudno znaleźć.
            ostatnie = [
                EKRANY_WG_ID[eid] for eid in db.pobierz_ostatnie_ekrany(8)
                if eid in EKRANY_WG_ID
                and EKRANY_WG_ID[eid]["id"] != aktywny_ekran
                and EKRANY_WG_ID[eid].get("zakladka") is None
                and EKRANY_WG_ID[eid].get("grupa") != "start"
            ][:4]
            ostatnie = [e for e in ostatnie if not (e.get("akcja") and not akcje.get(e["akcja"]))]
            if len(ostatnie) >= 2:
                zwinieta_ost = "ostatnio" in zwiniete
                elementy.append(_kreska_szuflady())
                elementy.append(_naglowek_grupy_szuflady(
                    {"tytul": "Ostatnio"}, liczba=len(ostatnie), zwinieta=zwinieta_ost,
                    on_click=lambda: przelacz("ostatnio"), ikona=ft.Icons.HISTORY,
                ))
                if not zwinieta_ost:
                    # Chipy ZAWIJAJĄ się do drugiej linijki zamiast jechać w bok —
                    # przewijania w poziomie nie było jak zauważyć.
                    elementy.append(ft.Container(
                        padding=ft.Padding(16, 0, 12, 6),
                        content=pasek_zawijany(
                            [_chip_ekranu(e, przejdz_do) for e in ostatnie], spacing=6),
                    ))

        if len(sekcje) > 1:
            wszystkie_zwiniete = grupy_sekcji <= zwiniete
            elementy.append(_kreska_szuflady())
            elementy.append(ft.Row([ft.TextButton(
                content=ft.Row([
                    ft.Icon(ft.Icons.UNFOLD_MORE if wszystkie_zwiniete else ft.Icons.UNFOLD_LESS, size=18),
                    ft.Text("Rozwiń wszystko" if wszystkie_zwiniete else "Zwiń wszystko", size=FS["label"]),
                ], spacing=6, tight=True),
                on_click=przelacz_wszystkie,
            )], alignment=ft.MainAxisAlignment.END))

        for i, (grupa, pozycje) in enumerate(sekcje):
            zwinieta = grupa["id"] in zwiniete
            if i:
                elementy.append(_kreska_szuflady())
            elementy.append(_naglowek_grupy_szuflady(
                grupa, liczba=len(pozycje), zwinieta=zwinieta,
                on_click=lambda gid=grupa["id"]: przelacz(gid), ikona=grupa.get("ikona"),
                kolor=grupa.get("kolor"), ma_aktywny=(grupa["id"] == grupa_aktywnego),
            ))
            if not zwinieta:
                elementy.extend(wiersz(ekran) for ekran in pozycje)

        elementy.append(dol_bezpieczny(16))

        szuflada.controls = elementy
        try:
            szuflada.update()
        except Exception:
            # Szuflada nie jest jeszcze w drzewie strony (pierwsze budowanie) —
            # przy otwarciu i tak pokaże aktualny stan.
            pass

    odbuduj()
    return szuflada


def _chip_ekranu(ekran, po_kliknieciu):
    kolor = kolor_ekranu(ekran)
    return ft.Container(
        padding=ft.Padding(10, 6, 12, 6), border_radius=RADIUS["pill"], ink=True,
        bgcolor=ft.Colors.with_opacity(0.10, kolor),
        on_click=_akcja_pozycji(po_kliknieciu, ekran),
        content=ft.Row([
            ft.Icon(ekran["ikona"], size=14, color=kolor),
            ft.Text(ekran["tytul"], size=FS["caption"], weight="w500", color=kolor, no_wrap=True),
        ], spacing=6, tight=True),
    )


async def _zamknij_szuflade(widok):
    """Zasuwa szufladę KONKRETNEGO widoku — tego, w którym ją otwarto. Sięganie
    po page.views[-1] w tym momencie trafiałoby czasem w widok już podmieniony
    przez nawigację."""
    try:
        if widok is not None and getattr(widok, "drawer", None) is not None:
            await widok.close_drawer()
    except Exception:
        pass


def _naglowek_szuflady(page: ft.Page, state, on_pojazdy=None, widok=None):
    """Nagłówek pokazuje, CZYJE dane się właśnie ogląda. Bez tego szuflada
    otwarta na drugim aucie wyglądałaby identycznie jak na pierwszym, a większość
    pozycji dotyczy konkretnego pojazdu."""
    dane = db.pobierz_dane_pojazdu(state.auto_id) if state.auto_id else None
    dane = dane or {}
    zdjecie = dane.get("zdjecie_glowne")

    if zdjecie:
        miniatura = ft.Image(src=abs_zalacznik(zdjecie), width=44, height=44,
                             fit="cover", border_radius=RADIUS["md"])
    else:
        miniatura = ft.Container(
            width=44, height=44, border_radius=RADIUS["md"],
            bgcolor=ft.Colors.with_opacity(0.14, ft.Colors.PRIMARY),
            alignment=ft.Alignment.CENTER,
            content=ft.Icon(ikona_nadwozia(dane.get("nadwozie")), size=22, color=ft.Colors.PRIMARY),
        )

    podpis = dane.get("nr_rej") or " ".join(
        str(dane.get(k) or "") for k in ("marka", "model")
    ).strip() or "Brak danych pojazdu"

    async def klik(e):
        await _zamknij_szuflade(widok)
        if on_pojazdy:
            on_pojazdy()

    return ft.Container(
        padding=ft.Padding(16, 20, 16, 12), ink=bool(on_pojazdy), on_click=klik if on_pojazdy else None,
        content=ft.Row([
            miniatura,
            ft.Column([
                ft.Text(str(state.auto_nazwa or "Brak pojazdów"), size=FS["body"], weight="bold",
                        no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS),
                ft.Text(podpis, size=FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                        no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS),
            ], spacing=1, tight=True, expand=True),
            ft.Icon(ft.Icons.SWAP_HORIZ, size=20, color=ft.Colors.PRIMARY) if on_pojazdy else ft.Container(),
        ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
    )


def pokaz_nawigacje_awaryjna(page: ft.Page, state, akcje=None):
    """Zapasowa postać szuflady: to samo drzewo ekranów, ale jako rozwijane menu
    od dołu (patrz pokaz_menu_grupowane)."""
    akcje = akcje or {}
    ma_pojazd = bool(state.auto_id)
    liczniki = db.liczniki_nawigacji(state.auto_id) if ma_pojazd else {}

    grupy = []
    for grupa in GRUPY_EKRANOW:
        pozycje = []
        for ekran in ekrany_grupy(grupa["id"], akcje, ma_pojazd):
            pozycje.append({
                "ikona": ekran["ikona"], "tekst": ekran["tytul"], "opis": ekran.get("opis"),
                "kolor": ekran.get("kolor"), "odznaka": liczniki.get(ekran["id"]),
                "akcja": (lambda ek=ekran: otworz_ekran(page, state, ek, akcje)),
            })
        grupy.append({"tytul": grupa["tytul"], "ikona": grupa["ikona"],
                      "otwarta": grupa["id"] == "pojazd", "pozycje": pozycje})

    pokaz_menu_grupowane(page, "Nawigacja", grupy,
                         podtytul=state.auto_nazwa if state.auto_id else "Brak pojazdów")


def kafel_skrotu(page: ft.Page, state, ekran, akcje=None, liczniki=None, szerokosc=None, col=None):
    """Kafelek w siatce skrótów na Kokpicie.

    `col` podaje się przy układzie ResponsiveRow — wtedy szerokość wylicza Flet
    z faktycznej szerokości okna, a nie my z wartości zgadniętej przed pierwszym
    pomiarem ekranu (patrz MiksinKokpitu._buduj_skroty)."""
    kolor = kolor_ekranu(ekran)
    licznik = (liczniki or {}).get(ekran["id"])

    ikona = ft.Container(
        width=38, height=38, border_radius=RADIUS["md"], alignment=ft.Alignment.CENTER,
        bgcolor=ft.Colors.with_opacity(0.14, kolor),
        content=ft.Icon(ekran["ikona"], size=20, color=kolor),
    )
    warstwy = [ikona]
    if licznik:
        warstwy.append(ft.Container(
            right=0, top=0, padding=ft.Padding(5, 1, 5, 1), border_radius=RADIUS["pill"],
            bgcolor=KOLOR_STATUS["critical"],
            content=ft.Text(str(licznik) if licznik < 100 else "99+", size=9,
                            weight="bold", color=ft.Colors.WHITE),
        ))

    return ft.Container(
        width=szerokosc, col=col,
        padding=ft.Padding(10, 12, 10, 12), border_radius=RADIUS["lg"],
        bgcolor=tlo_karty(page, poziom=1), ink=True, tooltip=ekran.get("opis"),
        on_click=lambda e, ek=ekran: otworz_ekran(page, state, ek, akcje),
        content=ft.Column([
            ft.Stack(warstwy, width=38, height=38),
            ft.Text(ekran["tytul"], size=FS["caption"], weight="w500",
                    max_lines=2, text_align=ft.TextAlign.CENTER,
                    overflow=ft.TextOverflow.ELLIPSIS),
        ], spacing=8, horizontal_alignment=ft.CrossAxisAlignment.CENTER, tight=True),
    )


def karta_sekcji(page: ft.Page, state, ekran, akcje=None, liczniki=None, szerokosc=190):
    """Szeroka karta „wejście do sekcji” — używana na paskach nad listami
    (Serwis, Analiza). W odróżnieniu od kafelka skrótu niesie też opis, bo stoi
    tam, gdzie trzeba wyjaśnić, co jest w środku."""
    kolor = kolor_ekranu(ekran)
    licznik = (liczniki or {}).get(ekran["id"])

    naglowek = [
        ft.Container(
            width=30, height=30, border_radius=RADIUS["sm"], alignment=ft.Alignment.CENTER,
            bgcolor=ft.Colors.with_opacity(0.14, kolor),
            content=ft.Icon(ekran["ikona"], size=17, color=kolor),
        ),
        ft.Text(ekran["tytul"], size=FS["label"], weight="bold", expand=True,
                no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS),
    ]
    if licznik:
        naglowek.append(ft.Container(
            padding=ft.Padding(6, 1, 6, 1), border_radius=RADIUS["pill"], bgcolor=KOLOR_STATUS["critical"],
            content=ft.Text(str(licznik) if licznik < 100 else "99+", size=9,
                            weight="bold", color=ft.Colors.WHITE),
        ))

    return ft.Container(
        width=szerokosc, padding=ft.Padding(12, 12, 12, 12), border_radius=RADIUS["lg"],
        bgcolor=tlo_karty(page, poziom=1), ink=True,
        on_click=lambda e, ek=ekran: otworz_ekran(page, state, ek, akcje),
        content=ft.Column([
            ft.Row(naglowek, spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Text(ekran.get("opis") or "", size=FS["caption"],
                    color=ft.Colors.ON_SURFACE_VARIANT, max_lines=2),
        ], spacing=8, tight=True),
    )


def pasek_sekcji(page: ft.Page, state, identyfikatory, akcje=None, liczniki=None, szerokosc=190):
    """Wstęga kart sekcji. PRZEWIJA się w bok — przy szerokości karty (190 px)
    na telefonie i tak mieści się najwyżej jedna w rzędzie, więc zawijanie
    (wrap) zamieniało pasek w kolumnę pojedynczych kart zamiast rzędu obok
    siebie. Ten sam wzorzec co mapa cieplna aktywności (pasek_przewijany)."""
    karty = [
        karta_sekcji(page, state, EKRANY_WG_ID[eid], akcje, liczniki, szerokosc)
        for eid in identyfikatory if eid in EKRANY_WG_ID
    ]
    if not karty:
        return ft.Container()
    # Karty różnej wysokości (opis w jednej albo dwóch linijkach) — równo od góry.
    return pasek_przewijany(karty, spacing=10, wyrownanie=ft.CrossAxisAlignment.START, page=page)


def pokaz_edytor_skrotow(page: ft.Page, state, po_zapisie=None):
    """Wybór kafelków na Kokpicie. Świadomie NIE jest to przeciąganie: skróty
    dobiera się raz na kilka miesięcy, a lista z zaznaczeniami jest czytelna od
    razu i działa tak samo dobrze jednym kciukiem."""
    wybrane = list(db.pobierz_przypiete_ekrany())
    dostepne = [e for e in EKRANY if not e.get("akcja") and e["id"] != "kokpit"]

    licznik_txt = ft.Text("", size=FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT)
    bs = ft.BottomSheet(ft.Container(padding=ft.Padding(16, 16, 16, 8), bgcolor=ft.Colors.SURFACE))

    def odswiez_licznik():
        licznik_txt.value = f"Wybrano {len(wybrane)} z {db.MAKS_PRZYPIETYCH}"
        try:
            page.update()
        except Exception:
            pass

    def przelacz(ekran, pole):
        if ekran["id"] in wybrane:
            wybrane.remove(ekran["id"])
            pole.value = False
        elif len(wybrane) >= db.MAKS_PRZYPIETYCH:
            pole.value = False
            pokaz_komunikat(page, f"Skróty mieszczą {db.MAKS_PRZYPIETYCH} pozycji — odznacz coś najpierw.",
                            KOLOR_STATUS["warning"])
        else:
            wybrane.append(ekran["id"])
            pole.value = True
        odswiez_licznik()

    wiersze = []
    for grupa in GRUPY_EKRANOW:
        pozycje = [e for e in dostepne if e.get("grupa") == grupa["id"]]
        if not pozycje:
            continue
        wiersze.append(ft.Container(
            padding=ft.Padding(4, 10, 4, 2),
            # Wersaliki wystarczą za wyróżnienie — pogrubienie na dokładkę
            # robiło z nazwy grupy rzecz ważniejszą niż ekrany pod nią.
            content=ft.Text(grupa["tytul"].upper(), size=10,
                            color=ft.Colors.ON_SURFACE_VARIANT),
        ))
        for ekran in pozycje:
            pole = ft.Checkbox(value=ekran["id"] in wybrane)
            pole.on_change = lambda e, ek=ekran, p=pole: przelacz(ek, p)
            wiersze.append(ft.Row([
                pole,
                ft.Icon(ekran["ikona"], size=18, color=kolor_ekranu(ekran)),
                ft.Text(ekran["tytul"], size=FS["body"], expand=True),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER))

    def zapisz(e):
        db.ustaw_przypiete_ekrany(wybrane)
        zamknij_dno(page, bs)
        pokaz_komunikat(page, "Zapisano skróty na Kokpicie.")
        if po_zapisie:
            po_zapisie()

    def domyslne(e):
        db.przywroc_domyslne_skroty()
        zamknij_dno(page, bs)
        pokaz_komunikat(page, "Przywrócono domyślne skróty.")
        if po_zapisie:
            po_zapisie()

    odswiez_licznik()
    bs.content.content = ft.Column([
        ft.Row([
            ft.Icon(ft.Icons.DASHBOARD_CUSTOMIZE, size=20, color=ft.Colors.PRIMARY),
            ft.Column([
                ft.Text("Skróty na Kokpicie", weight="bold", size=18, color=ft.Colors.PRIMARY),
                licznik_txt,
            ], spacing=0, tight=True, expand=True),
        ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ft.Divider(height=12),
        ft.Column(wiersze, spacing=2, tight=True),
        ft.Divider(height=12),
        ft.Row([
            ft.TextButton("Domyślne", icon=ft.Icons.RESTART_ALT, on_click=domyslne),
            ft.Container(expand=True),
            ft.TextButton("Anuluj", on_click=lambda e: zamknij_dno(page, bs)),
            ft.FilledButton("Zapisz", icon=ft.Icons.CHECK, on_click=zapisz),
        ], spacing=8),
    ], tight=True, spacing=0)
    otworz_dno(page, bs)


def akcje_nawigacji(page: ft.Page, state, cb_export=None, cb_import=None, cb_theme=None):
    """Obsługa pozycji rejestru, które nie są zwykłym przejściem pod adres —
    kopia bazy, plik pojazdu, motyw, usunięcie pojazdu. Wołający, który tych rzeczy nie może
    wykonać (np. ekran wyszukiwania), po prostu ich nie przekazuje i znikają
    z listy zamiast prowadzić donikąd."""
    akcje = {
        "usun_pojazd": (lambda: usun_auto(page, state)) if state.auto_id else None,
        "sprzedaj_pojazd": (lambda: sprzedaj_auto(
            page, state, plik_dla_kupujacego=lambda auto_id: zapisz_pojazd_do_pliku(
                page, auto_id, db.ZESTAW_DLA_KUPUJACEGO))) if state.auto_id else None,
        "zapisz_pojazd": (lambda: zapisz_pojazd_do_pliku(page, state.auto_id)) if state.auto_id else None,
        "wczytaj_pojazd": lambda: wczytaj_pojazd_z_pliku(page, state),
        "cykliczne": (lambda: pokaz_panel_wydatkow_cyklicznych(page, state)) if state.auto_id else None,
        "edytuj_pojazd": (lambda: przejdz(page, f"/auto/edytuj/{state.auto_id}")) if state.auto_id else None,
    }
    if cb_export:
        akcje["kopia"] = lambda: cb_export(None)
    if cb_import:
        akcje["wczytaj"] = lambda: cb_import(None)
    if cb_theme:
        akcje["motyw"] = lambda: cb_theme(None)
    return {k: v for k, v in akcje.items() if v}


SZEROKOSC_LOGO_PASKA = 48  # z plakietką 64 dp — obok hamburgera, nazwy i dwóch akcji mieści się na 360 dp


def zbuduj_pasek_glowny(page: ft.Page, state, cb_export, cb_import, cb_theme, on_menu=None):
    """Pasek górny ekranu głównego: hamburger po lewej wysuwa szufladę z pełnym spisem
    ekranów (utils.EKRANY, zbuduj_szuflade); menu ⋮ zniknęło."""

    def awaryjne_menu(e):
        pokaz_nawigacje_awaryjna(page, state, akcje_nawigacji(page, state, cb_export, cb_import, cb_theme))

    # Logo i nazwa te same, co na starcie i w „O aplikacji” (claude/nazwa-i-logo.md).
    nowoczesny_naglowek = ft.Row([
        logo_aplikacji(SZEROKOSC_LOGO_PASKA),
        ft.Text(db.NAZWA_APLIKACJI, weight="bold", size=FS["title"], no_wrap=True),
    ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)

    # Tło paska z motywu (zbuduj_motyw): kolor ekranu, podbarwiony pod przewijaną treścią.
    return ft.AppBar(
        title=nowoczesny_naglowek,
        center_title=False,
        leading=ft.IconButton(
            icon=ft.Icons.MENU,
            icon_size=22,
            tooltip="Nawigacja — wszystkie ekrany",
            on_click=on_menu or awaryjne_menu,
        ),
        actions=[
            ft.IconButton(
                icon=ft.Icons.SEARCH,
                icon_size=22,
                tooltip="Szukaj wpisów i ekranów",
                on_click=lambda e: przejdz(page, "/szukaj"),
            ),
            przycisk_dzwonka(page, state),
        ]
    )


def zbuduj_pasek_z_powrotem(page: ft.Page, tytul, trasa_powrotu, on_save=None, akcje_dodatkowe=None, czy_zmieniono=None, ikona=None):
    """`ikona` zastąpiła emoji doklejane wcześniej do tytułu ekranu — ikona
    Material dziedziczy kolor motywu i ma ten sam ciężar, co reszta oznaczeń."""
    def wroc(e):
        if czy_zmieniono and czy_zmieniono():
            def wykonaj(e2):
                zamknij_dialog(page, dlg)
                przejdz(page, trasa_powrotu)
            dlg = ft.AlertDialog(
                title=ft.Text("Niezapisane zmiany"),
                content=ft.Text("Masz niezapisane zmiany w formularzu. Wyjść bez zapisywania?"),
                actions=[
                    ft.TextButton("Anuluj", on_click=lambda e2: zamknij_dialog(page, dlg)),
                    ft.TextButton("Wyjdź bez zapisywania", on_click=wykonaj, style=ft.ButtonStyle(color=KOLOR_STATUS["destructive"])),
                ]
            )
            otworz_dialog(page, dlg)
        else:
            przejdz(page, trasa_powrotu)

    actions = []
    if on_save:
        actions.append(
            ft.IconButton(
                icon=ft.Icons.SAVE,
                icon_color=ft.Colors.PRIMARY,
                tooltip="Zapisz formularz",
                on_click=z_wibracja(page, on_save, "zapis")
            )
        )
        actions.append(
            ft.PopupMenuButton(
                items=[
                    ft.PopupMenuItem(
                        content=ft.Row([
                            ft.Icon(ft.Icons.SAVE, color=ft.Colors.PRIMARY, size=20), 
                            ft.Text("Zapisz")
                        ]), 
                        on_click=on_save
                    ),
                    ft.PopupMenuItem(
                        content=ft.Row([
                            ft.Icon(ft.Icons.CANCEL, color=KOLOR_STATUS["destructive"], size=20), 
                            ft.Text("Anuluj i wróć")
                        ]), 
                        on_click=wroc
                    )
                ],
                tooltip="Opcje formularza"
            )
        )
    if akcje_dodatkowe:
        actions.extend(akcje_dodatkowe)

    # Dwie linie zamiast wielokropka: tytuł z nazwą podzespołu („Interwał: Olej
    # silnikowy i filtr”) nie mieści się obok przycisków paska.
    etykieta = ft.Text(tytul, weight="bold", size=18, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS)
    tytul_kontrolka = etykieta if not ikona else ft.Row([
        ft.Icon(ikona, size=20, color=ft.Colors.PRIMARY),
        ft.Container(etykieta, expand=True),
    ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)

    return ft.AppBar(
        title=tytul_kontrolka,
        center_title=False,
        leading=ft.IconButton(
            icon=ft.Icons.ARROW_BACK,
            tooltip="Wróć",
            on_click=wroc
        ),
        actions=actions
    )


def pilnuj_gestu_wstecz(widok):
    """Gest „wstecz” na formularzu idzie tą samą drogą co strzałka paska — przy niezapisanych
    zmianach pyta, zamiast zamknąć formularz bez słowa. Inne ekrany cofają się gestem jak dotąd."""
    czy_zmieniono = getattr(widok, "_czy_zmieniono", None)
    wroc = getattr(getattr(getattr(widok, "appbar", None), "leading", None), "on_click", None)
    if not callable(czy_zmieniono) or not callable(wroc):
        return

    async def _przy_cofnieciu(e):
        # Stos ekranów buduje router, więc Flutter niczego nie zdejmuje sam.
        await widok.confirm_pop(False)
        wroc(None)

    widok.can_pop = False
    widok.on_confirm_pop = _przy_cofnieciu


def jest_formularzem(widok):
    """Formularz = ekran z wykrywaniem niezapisanych zmian (`_czy_zmieniono`), jak w `pilnuj_gestu_wstecz`."""
    return callable(getattr(widok, "_czy_zmieniono", None))


def powrot_formularza(state, domyslny=None, wlasny=None):
    """Ekran, z którego otwarto formularz (`state.powrot_formularza` z routera) — tam wracają zapis,
    „Anuluj”, strzałka i gest. Bez niego albo z własnej sekcji (`wlasny`, np. „/dolewki”) — `domyslny`."""
    zrodlo = getattr(state, "powrot_formularza", None)
    if not zrodlo or (wlasny and (zrodlo == wlasny or zrodlo.startswith(wlasny + "/"))):
        return domyslny
    return zrodlo


__all__ = [
    "ekran_zakladki",
    "EKRANY",
    "EKRANY_WG_ID",
    "EKRANY_WG_SEGMENTU",
    "EKRAN_ZAKLADKI",
    "GRUPY_EKRANOW",
    "GRUPY_WG_ID",
    "_akcja_pozycji",
    "DLUGA_FRAZA_OD",
    "SZEROKOSC_LOGO_PASKA",
    "WAGA_POMOCNICZA",
    "_chip_ekranu",
    "_naglowek_grupy_szuflady",
    "_naglowek_szuflady",
    "_tekst_pomocniczy",
    "_trafienia_ekranow",
    "_wiersz_szuflady",
    "_zaczyna_slowo",
    "_zamknij_szuflade",
    "akcje_nawigacji",
    "ekrany_grupy",
    "jest_formularzem",
    "kafel_skrotu",
    "karta_sekcji",
    "kolor_ekranu",
    "otworz_ekran",
    "uruchom_akcje",
    "pasek_sekcji",
    "pilnuj_gestu_wstecz",
    "pokaz_edytor_skrotow",
    "pokaz_nawigacje_awaryjna",
    "powrot_formularza",
    "rozstaw_ekrany",
    "zanotuj_ekran_dla_trasy",
    "zbuduj_pasek_glowny",
    "zbuduj_pasek_z_powrotem",
    "zbuduj_szuflade",
    "znajdz_ekrany",
]
