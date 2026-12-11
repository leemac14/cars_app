"""„Co nowego” — wydania aplikacji i to, które z nich ten telefon już pokazał; po
aktualizacji aplikacja raz otwiera niewidziane wydania (`main.py`,
`views/co_nowego_view.py`).
1. Wersja = data wydania `RRRR.M.D` (drugie tego dnia `RRRR.M.D.2`); najnowsze wydanie
JEST `WERSJA_APLIKACJI`, ta sama liczba w `pyproject.toml` (`[project] version`),
zgodności pilnuje `tests/test_co_nowego.py`. Nowa funkcja = NOWE wydanie na górze, nigdy
dopisek do istniejącego.
2. „Widziane” to jedna wersja w ustawieniach (`nowosci_widziane`), należy do urządzenia
(nie podmienia jej wczytanie kopii).
3. Telefon bez zapamiętanej wersji odgaduje ją ze schematu sprzed migracji
(`wersja_dla_schematu`); świeża instalacja nie pokazuje nic."""

from datetime import date

from .ustawienia import (
    czy_pokazywac_nowosci_po_aktualizacji,
    pobierz_widziana_wersje,
    zapisz_widziana_wersje,
)


# Wydania od NAJNOWSZEGO. Pozycja: `tytul`, `opis` (1–2 zdania językiem użytkownika, bez
# nazw z kodu i bez samotnego skrótu jednostki dystansu —
# tests/test_jednostka_dystansu.py), `ekran` (id z utils.nawigacja.EKRANY z trasą albo
# zakładką, nie akcja) i `ikona` (z ft.Icons; bez niej — ikona ekranu). Pozycja bez
# ekranu też jest kompletna.

# `schemat` tylko przy wydaniach sprzed tego ekranu: NAJNIŻSZY schemat bazy, przy którym
# telefon ma CAŁE wydanie. Nowym niepotrzebny.
NOWOSCI = [
    {"wersja": "2026.12.11", "pozycje": [
        {"tytul": "Przypomnienia na telefonie", "ikona": "NOTIFICATIONS_ACTIVE", "ekran": "ustawienia",
         "opis": "OC, przegląd, wymiany, płatności i przypomnienia z dzwonka przychodzą jako powiadomienia — także "
                 "przy zamkniętej aplikacji: na progu, dzień przed i rano w dniu terminu, a po terminie co 3 dni."},
        {"tytul": "Godzina i rodzaje przypomnień", "ikona": "SCHEDULE", "ekran": "ustawienia",
         "opis": "W Ustawieniach wybierzesz godzinę i to, o czym przypominać, a próbnym powiadomieniem sprawdzisz "
                 "telefon. Dotknięcie przypomnienia otwiera dzwonek właściwego auta."},
    ]},
    {"wersja": "2026.12.10.3", "pozycje": [
        {"tytul": "Duplikat tankowania z dzisiejszą datą", "ikona": "CONTENT_COPY", "ekran": "paliwo",
         "opis": "„Duplikuj” bierze stację, paliwo i ilość, ale datę ustawia na dziś, a stan licznika zostawia "
                 "do wpisania — dystans liczy się od ostatniego tankowania."},
        {"tytul": "Rocznik i marka z numeru VIN", "ikona": "DIRECTIONS_CAR", "ekran": "auto-nowy",
         "opis": "Starsze auta z Europy (np. Opel z 2007 roku) nie dostają już rocznika z przyszłości, a marka ma "
                 "zwykły zapis: „Volkswagen”, nie „VOLKSWAGEN”. Poprawiony VIN nie zostawia danych silnika z poprzedniego."},
        {"tytul": "Kalendarz bez fałszywych podpowiedzi", "ikona": "EVENT_AVAILABLE", "ekran": "co-przede-mna",
         "opis": "Płatność cykliczna przesunięta o dzień czy dwa na przełomie miesięcy nie wywołuje już podpowiedzi, "
                 "że kalendarz w telefonie jest nieaktualny."},
    ]},
    {"wersja": "2026.12.10.2", "pozycje": [
        {"tytul": "Powrót tam, skąd zacząłeś", "ikona": "KEYBOARD_RETURN", "ekran": "szukaj",
         "opis": "Po zapisie, „Anuluj” i strzałce wstecz formularz wraca na ekran, z którego go otwarto: do Roku, "
                 "Miesiąca, karty pojazdu albo do wyników wyszukiwania z tą samą frazą — a nie na Kokpit. Tak samo "
                 "wizyta, wymiana, dolewka i edycja auta."},
    ]},
    {"wersja": "2026.12.10", "pozycje": [
        {"tytul": "Pierwsze auto w trzech krokach", "ikona": "ROCKET_LAUNCH", "ekran": "kokpit",
         "opis": "Nowa osoba zaczyna od powitania: auto z numeru VIN, potem OC i przegląd, na koniec licznik. "
                 "Obok są wejścia dla tych, którzy mają już kopię, kod zaproszenia albo dane z Fuelio."},
    ]},
    {"wersja": "2026.12.9.3", "pozycje": [
        {"tytul": "Licencje", "ikona": "COPYRIGHT", "ekran": "ustawienia",
         "opis": "W Ustawieniach, w karcie „O aplikacji”, jest spis ikon i bibliotek open source, z których "
                 "korzysta aplikacja — każda pozycja z pełnym tekstem swojej licencji."},
    ]},
    {"wersja": "2026.12.9.2", "pozycje": [
        {"tytul": "Czytelniejsze menu boczne", "ikona": "MENU_OPEN", "ekran": "kokpit",
         "opis": "Sekcje mają kolorowe nagłówki i krótki opis pod każdą pozycją, a otwarta jest jedna naraz — "
                 "sekcję bieżącego ekranu da się teraz zwinąć, a przycisk u góry zwija albo rozwija wszystkie."},
        {"tytul": "Nowy porządek w menu", "ikona": "LOW_PRIORITY", "ekran": "szukaj",
         "opis": "Szukaj stoi zaraz pod Kokpitem, wydatki cykliczne są w Kosztach, Kosz w „Dane i kopie”, "
                 "a edycja, zapis do pliku, sprzedaż i usunięcie auta w osobnej sekcji na dole."},
    ]},
    {"wersja": "2026.12.9", "pozycje": [
        {"tytul": "Prośba o log po błędzie aplikacji", "ikona": "BUG_REPORT", "ekran": "ustawienia",
         "opis": "Gdy aplikacja trafi na błąd, przy następnym starcie Kokpit powie, kiedy i na którym ekranie to "
                 "było — „Wyślij log” od razu otwiera „Udostępnij”, a krzyżyk chowa prośbę bez wysyłania."},
    ]},
    {"wersja": "2026.12.8.3", "pozycje": [
        {"tytul": "Premium w wersji ze Sklepu Play", "ikona": "WORKSPACE_PREMIUM", "ekran": "premium",
         "opis": "Jednorazowy zakup wyłącza reklamy, odblokowuje drugie i kolejne własne auto oraz udostępnianie "
                 "pojazdu. Wszystko, co już wpisane, zostaje dostępne także bez niego."},
        {"tytul": "Zgoda na reklamy w Ustawieniach", "ikona": "PRIVACY_TIP", "ekran": "polityka",
         "opis": "W wersji ze Sklepu Play bez Premium Google pyta przy starcie o zgodę na reklamy dopasowane do "
                 "Ciebie, a zmienisz ją w Ustawieniach › O aplikacji. Polityka prywatności mówi, co widzi sieć "
                 "reklamowa."},
    ]},
    {"wersja": "2026.12.8.2", "pozycje": [
        {"tytul": "Bezpieczniejsze współdzielenie", "ikona": "SHIELD", "ekran": "wspoldzielenie",
         "opis": "Nowe kody zaproszeń mają 10 znaków, a telefon sam odnawia dostęp do wspólnego pojazdu, "
                 "gdy chmura zaloguje go od nowa."},
    ]},
    {"wersja": "2026.12.8", "pozycje": [
        {"tytul": "Polityka prywatności", "ikona": "PRIVACY_TIP", "ekran": "polityka",
         "opis": "W Ustawieniach › O aplikacji jest polityka prywatności: co zostaje w telefonie, co trafia "
                 "do chmury przy współdzieleniu i jak poprosić o usunięcie danych."},
    ]},
    {"wersja": "2026.11.16", "pozycje": [
        {"tytul": "Przypomnienia prowadzą tam, gdzie da się coś zrobić", "ikona": "NEAR_ME", "ekran": "ile-zostalo",
         "opis": "Przypomnienie o podzespole z dzwonka, „Ile zostało do…” i „Co przede mną” otwiera historię jego "
                 "wymian z plusem, a nie zmianę nazwy. Niski stan części otwiera Magazyn od razu na częściach."},
        {"tytul": "Terminy z „Do zrobienia” w przypomnieniach", "ikona": "CHECKLIST_RTL", "ekran": "do-zrobienia",
         "opis": "Pozycja z terminem — dniem albo przebiegiem — dzwoni tydzień przed nim i po nim, stoi w „Ile "
                 "zostało do…”, w „Co przede mną” z szacowanym kosztem i trafia do kalendarza."},
        {"tytul": "Skróty w zakładce Koszty", "ikona": "PAYMENTS", "ekran": "paliwo",
         "opis": "Nad listą jest wstęga jak w Serwisie i Analizie: paragony do wpisania, wydatki cykliczne, budżet, "
                 "raty, ewidencja przebiegu i kalkulator podróży."},
        {"tytul": "Wyszukiwarka zna dokumenty i karoserię", "ikona": "MANAGE_SEARCH", "ekran": "szukaj",
         "opis": "Szukanie obejmuje dokumenty pojazdu — nazwę, numer, rodzaj i notatkę — oraz zdjęcia karoserii "
                 "ze strefą i opisem."},
        {"tytul": "Tylko podgląd naprawdę tylko ogląda", "ikona": "VISIBILITY", "ekran": "wspoldzielenie",
         "opis": "W trybie tylko do odczytu zniknęły plusy i okienka, które jeszcze pozwalały coś zapisać: odczyt "
                 "licznika, status, checklisty, budżet, wydatki cykliczne i zapisane trasy."},
        {"tytul": "Elektryk bez litrów", "ikona": "EV_STATION", "ekran": "kalkulator",
         "opis": "Auto elektryczne ma „Ładowanie” w plusie i na kokpicie, kWh w sortowaniu i tabelach Analizy, "
                 "a kalkulator podróży liczy zużycie i cenę prądu."},
    ]},
    {"wersja": "2026.11.13", "pozycje": [
        {"tytul": "Licznik z każdej akcji liczy się do przebiegu", "ikona": "SPEED", "ekran": "przebieg",
         "opis": "Stan licznika wpisany przy zmianie opon, pomiarze bieżnika, zdjęciu karoserii i przy „Wykonano” "
                 "w Do zrobienia aktualizuje przebieg auta i stoi w Historii przebiegu z nazwą źródła."},
        {"tytul": "Prognozy liczone od dnia odczytu licznika", "ikona": "UPDATE", "ekran": "ile-zostalo",
         "opis": "Daty z tempa jazdy — interwały, „Ile zostało do…”, gwarancje, dzwonek, bieżnik i zasięg na "
                 "baku — biegną od dnia ostatniego odczytu, nie od dziś. Przy starym odczycie wypadają wcześniej."},
        {"tytul": "Wydatki cykliczne trzymają swój dzień", "ikona": "EVENT_REPEAT", "ekran": "co-przede-mna",
         "opis": "„Zapłacone” przesuwa termin o jeden okres od terminu, nie od dnia kliknięcia, a miesiąc, kwartał "
                 "i rok liczą się kalendarzowo. Przypomnienie o zmianie opon też wraca na swój termin."},
        {"tytul": "Czytelniejsze napisy", "ikona": "SPELLCHECK", "ekran": "kokpit",
         "opis": "Pasek ekranu głównego ma logo i nazwę aplikacji, Miesiąc i Rok w pigułce piszą „było…” przy "
                 "kwocie do porównania, a pierwsze tankowanie ma kreskę zamiast zerowego dystansu."},
    ]},
    {"wersja": "2026.11.3", "pozycje": [
        {"tytul": "Jedno średnie spalanie na każdym ekranie", "ikona": "LOCAL_GAS_STATION", "ekran": "kokpit",
         "opis": "Kokpit, Rok i Miesiąc w pigułce, wykres spalania i zasięg na baku liczą średnią z litrów "
                 "i kilometrów odcinków, jak Analiza. Krótki odcinek nie waży już tyle, co długi."},
        {"tytul": "Dystans i koszt przejazdu z całej historii licznika", "ikona": "ROUTE", "ekran": "statystyki",
         "opis": "Analiza, porównanie aut i raport PDF liczą przejechany dystans ze wszystkich odczytów licznika, "
                 "tak jak Rok w pigułce. Koszt paliwa na kilometr wychodzi z tych samych tankowań, co spalanie."},
        {"tytul": "Spójniejsze napisy", "ikona": "SPELLCHECK", "ekran": "co-przede-mna",
         "opis": "Wydatki cykliczne mówią wszędzie „co kwartał” czy „co rok” zamiast liczby dni, a liczby mają "
                 "właściwą odmianę. Ustawienia prowadzą do kosza przez menu boczne."},
    ]},
    {"wersja": "2026.11.2", "pozycje": [
        {"tytul": "Porównanie lat działa też w styczniu", "ikona": "STACKED_LINE_CHART", "ekran": "statystyki",
         "opis": "Na początku roku wykres „rok do roku” pokazywał „Brak danych”, choć wpisy były. Teraz styczeń "
                 "stoi na wykresie jako punkt obok krzywej poprzedniego roku."},
        {"tytul": "Okno „Zamknij miesiąc” mieści się na telefonie", "ikona": "EVENT_AVAILABLE", "ekran": "ewidencja",
         "opis": "Opis pola na stan licznika był za długi i łamał się w oknie. Teraz jest krótszy, a miesiąc "
                 "i rok widać w tytule okna."},
    ]},
    {"wersja": "2026.10.31", "pozycje": [
        {"tytul": "Paragon prosto do Serwisu", "ikona": "BUILD", "ekran": "do-wpisania",
         "opis": "W „Do wpisania” doszedł rodzaj „Serwis”: wybierasz część (pasujące do opisu zdjęcia są na "
                 "górze) albo nowy podzespół, a wymiana dostaje datę, licznik i zdjęcie."},
        {"tytul": "Zapisane zdjęcia w każdym formularzu", "ikona": "PHOTO_LIBRARY", "ekran": "do-wpisania",
         "opis": "Przy plikach wpisu, w Karoserii i przy zdjęciu auta jest „Z zapisanych zdjęć” — zdjęcie z kolejki "
                 "„Do wpisania” trafia do wpisu i po zapisie znika z kolejki. To samo w menu wpisu na listach."},
    ]},
    {"wersja": "2026.10.29.2", "pozycje": [
        {"tytul": "Z listy Do zrobienia prosto do Serwisu", "ikona": "BUILD", "ekran": "do-zrobienia",
         "opis": "Przy „Wykonano” wybierasz, gdzie zapisać pozycję: jako wymianę części z Serwisu, nowy podzespół "
                 "albo Inny koszt. Aplikacja sama podpowiada część pasującą do nazwy pozycji."},
        {"tytul": "Pełny formularz wymiany z pozycji", "ikona": "OPEN_IN_NEW", "ekran": "do-zrobienia",
         "opis": "„Dopisz do serwisu” otwiera formularz wymiany wypełniony z pozycji — z warsztatem, częściami "
                 "z magazynu, gwarancją i fakturą. Po zapisie pozycja trafia do Wykonanych."},
        {"tytul": "Pozycja jako nowy podzespół", "ikona": "HANDYMAN", "ekran": "do-zrobienia",
         "opis": "„Przekształć w podzespół Serwisu” zakłada część z nazwą z tytułu pozycji — od razu z wymianą "
                 "albo z pozycją, która czeka na liście, aż ją zrobisz."},
        {"tytul": "Wykonane też przejdą do Serwisu", "ikona": "TASK_ALT", "ekran": "wykonane",
         "opis": "Pozycję zapisaną wcześniej jako Inny koszt przeniesiesz do Serwisu jako wymianę. Dawny koszt "
                 "trafia do kosza, więc nic się nie dubluje."},
        {"tytul": "Planowanie z karty podzespołu", "ikona": "PLAYLIST_ADD", "ekran": "serwis",
         "opis": "„Zaplanuj w Do zrobienia” w menu podzespołu dodaje pozycję z terminem z interwału, a karta pokazuje, "
                 "że coś na nią czeka. W historii wymian widać, które przyszły z listy."},
    ]},
    {"wersja": "2026.10.29", "pozycje": [
        {"tytul": "Nowe karty wizyt w warsztacie", "ikona": "HOME_REPAIR_SERVICE", "ekran": "wizyty",
         "opis": "Karta wizyty zaczyna się od nazwy warsztatu, wymienione podzespoły stoją na niej jako plakietki, "
                 "a kolorowy pasek pokazuje, ile poszło na robociznę, a ile na części. Widać też, jak długo trwa gwarancja."},
        {"tytul": "Podsumowanie i szczegóły wizyty", "ikona": "RECEIPT_LONG", "ekran": "wizyty",
         "opis": "Nad listą stoi liczba wizyt, ich suma, średni koszt i to, kiedy auto było ostatnio w warsztacie. "
                 "Dotknięcie karty pokazuje całą wizytę — stamtąd zadzwonisz do warsztatu, edytujesz albo duplikujesz."},
        {"tytul": "Przesuń kartę wizyty", "ikona": "SWIPE_LEFT", "ekran": "wizyty",
         "opis": "Jak na innych listach: przesunięcie w lewo usuwa wizytę (z „Cofnij”), w prawo dopisuje notatkę."},
        {"tytul": "Ceny pozycji i wizyta bez części", "ikona": "SELL", "ekran": "wizyty",
         "opis": "W formularzu wizyty wpiszesz cenę każdego podzespołu, a jego historia pokaże, ile kosztowała ta "
                 "wymiana. Diagnostykę zapiszesz bez zaznaczania części, a długą listę podzespołów przeszukasz."},
    ]},
    {"wersja": "2026.10.26", "pozycje": [
        {"tytul": "Bieżnik każdego koła i prognoza", "ikona": "SQUARE_FOOT", "ekran": "opony",
         "opis": "Pomiar bieżnika zapisujesz osobno dla każdego koła. Z kolejnych pomiarów i kilometrów "
                 "przejechanych na danym komplecie wychodzi tempo zużycia i to, ile sezonów zostało do wymiany."},
        {"tytul": "Zmiana opon z licznikiem i kosztem", "ikona": "SWAP_HORIZ", "ekran": "opony",
         "opis": "Zmiana opon pyta o dzień, stan licznika, koszt i warsztat, trafia do Serwisu i daje się cofnąć, "
                 "a każdy komplet liczy swoje sezony. Wizyta z wymianą opon sama przestawia komplet na aucie."},
        {"tytul": "Wiek opon i ostrzeżenia", "ikona": "HOURGLASS_BOTTOM", "ekran": "opony",
         "opis": "Z kodu DOT aplikacja liczy wiek opon. Dzwonek i kondycja auta ostrzegają przed za płytkim "
                 "bieżnikiem — zimowe i całoroczne już od 4 mm — i przed oponami po dziesięciu latach."},
        {"tytul": "Przechowalnia i felgi", "ikona": "WAREHOUSE", "ekran": "opony",
         "opis": "Przy komplecie zapiszesz, gdzie leży, numer kwitu i opłatę za sezon oraz czy opony są "
                 "na felgach. Okno zmiany przypomni, skąd je odebrać."},
        {"tytul": "Opony w terminach i w paszporcie", "ikona": "EVENT_NOTE", "ekran": "co-przede-mna",
         "opis": "Prognozowany koniec bieżnika i dziesięć lat od produkcji opon stoją w „Co przede mną” "
                 "i jadą do kalendarza telefonu, a paszport pojazdu i eksport pokazują stan kompletów."},
    ]},
    {"wersja": "2026.10.25", "pozycje": [
        {"tytul": "Wykonane z dniem, licznikiem i kosztem", "ikona": "TASK_ALT", "ekran": "do-zrobienia",
         "opis": "Odhaczenie pozycji pyta, kiedy naprawdę ją zrobiłeś, przy jakim stanie licznika i za ile. "
                 "Pozycja z podzespołem od razu dopisuje się do serwisu, a reszta może trafić do Innych kosztów."},
        {"tytul": "Zakładka Wykonane i historia pozycji", "ikona": "HISTORY", "ekran": "wykonane",
         "opis": "Zrobione rzeczy nie szarzeją na liście, tylko przechodzą do Wykonanych, ułożone według "
                 "miesięcy. Każda pozycja pamięta, kiedy ją dodano, przesuwano, zrobiono albo cofnięto."},
        {"tytul": "Termin przy przebiegu", "ikona": "SPEED", "ekran": "do-zrobienia",
         "opis": "Pozycję zaplanujesz także na stan licznika — pasek na karcie pokazuje, ile zostało, a po "
                 "przekroczeniu liczy się jak termin, który minął."},
        {"tytul": "Szczegóły i przesuwanie terminu", "ikona": "EVENT_REPEAT", "ekran": "do-zrobienia",
         "opis": "Dotknięcie pozycji pokazuje wszystko o niej, a termin przesuniesz o tydzień albo miesiąc "
                 "jednym dotknięciem. Kilka zaznaczonych odhaczysz naraz, z jednym dniem wykonania."},
    ]},
    {"wersja": "2026.10.23.2", "pozycje": [
        {"tytul": "Nowa nazwa i logo: LEEMAC APP", "ikona": "DIRECTIONS_CAR", "ekran": "ustawienia",
         "opis": "Aplikacja nazywa się teraz LEEMAC APP i ma własne logo — czerwone auto na ikonie, "
                 "ekranie powitalnym i startowym, w Ustawieniach oraz w stopce grafiki „Rok w pigułce”."},
        {"tytul": "Kopie w folderze LEEMAC APP", "ikona": "DRIVE_FILE_MOVE", "ekran": "ustawienia",
         "opis": "Kopie automatyczne trafiają na telefonie do Dokumentów, do folderu LEEMAC APP. "
                 "Dotychczasowe kopie przenoszą się tam same przy pierwszym uruchomieniu."},
    ]},
    {"wersja": "2026.10.23", "pozycje": [
        {"tytul": "Czystsze karty", "ikona": "AUTO_AWESOME", "ekran": "pojazd",
         "opis": "W jasnym motywie karty i formularze są jasne i wyraźne — zniknęła szara mgiełka, która "
                 "prześwitywała przez nie spod cienia. Pola formularzy lepiej odcinają się od karty."},
        {"tytul": "Karty sekcji bez paska", "ikona": "SWIPE", "ekran": "serwis",
         "opis": "Na telefonie pod kartami sekcji w Serwisie i Analizie, mapą aktywności i parami zdjęć "
                 "„przed i po” nie ma już szarego paska przewijania — przesuwasz je palcem."},
        {"tytul": "Zwarte szybkie akcje", "ikona": "TOUCH_APP", "ekran": "kokpit",
         "opis": "Kafelki tankowania, stanu licznika i pozostałych akcji na Kokpicie są niższe: ikona "
                 "w kółku i nazwa, bez powtarzanego napisu nad każdym kafelkiem."},
    ]},
    {"wersja": "2026.10.22.3", "pozycje": [
        {"tytul": "Pliki z telefonu przez „Udostępnij”", "ikona": "IOS_SHARE", "ekran": "co-przede-mna",
         "opis": "Terminy do kalendarza, raporty, eksport i kopia zapasowa otwierają na telefonie systemowe "
                 "„Udostępnij” — prosto do kalendarza, na Dysk albo do poczty — zamiast pytać, gdzie zapisać plik."},
        {"tytul": "Poprawki stabilności", "ikona": "BUILD_CIRCLE", "ekran": "wspoldzielenie",
         "opis": "Wczytanie kopii zapasowej nie zawiesza już aplikacji, okno konfliktów po synchronizacji nie "
                 "znika spod kręcącego się kółka, a brak połączenia z serwerem jest opisany zwykłymi słowami."},
    ]},
    {"wersja": "2026.10.22.2", "pozycje": [
        {"tytul": "Flota — wszystkie auta naraz", "ikona": "EMOJI_TRANSPORTATION", "ekran": "flota",
         "opis": "Ile w tym miesiącu i roku kosztują wszystkie auta razem i każde z osobna — z porównaniem do "
                 "zeszłego roku i najdroższym autem — terminy wszystkich aut na jednej liście i kondycja każdego. "
                 "Wejście z „Wybierz pojazd” albo z szuflady, a kafelek „Flota” postawisz na kokpicie."},
    ]},
    {"wersja": "2026.10.22", "pozycje": [
        {"tytul": "Szablony wpisów w menu „+”", "ikona": "BOOKMARKS", "ekran": "kokpit",
         "opis": "Myjnia, autostrada albo stała stacja jednym dotknięciem: zapisz koszt lub tankowanie jako szablon "
                 "z menu wpisu, a trzy najczęstsze staną w menu „+”. Koszt z kwotą zapisuje się od razu z dzisiejszą "
                 "datą (z „Cofnij”), tankowanie otwiera wypełniony formularz."},
        {"tytul": "Ile kosztują twoje tagi", "ikona": "SELL", "ekran": "statystyki",
         "opis": "Nowe pytanie w Analizie › Wykresy sumuje wydatki według tagów, a dotknięcie tagu pokazuje jego "
                 "wpisy. Tagi miesiąca postawisz też na kokpicie, a przy wyborze tagów we wpisie widać, ile poszło "
                 "na każdy w tym roku."},
        {"tytul": "Raport miesiąca na jedną kartkę", "ikona": "PICTURE_AS_PDF", "ekran": "miesiac",
         "opis": "„Miesiąc w pigułce” i Eksport zapiszą PDF na jedną stronę A4: liczby miesiąca, porównanie "
                 "z poprzednim i z rokiem wcześniej, kategorie, wpisy i terminy następnego miesiąca — do wydruku, "
                 "teczki albo rozliczenia."},
    ]},
    {"wersja": "2026.10.21", "pozycje": [
        {"tytul": "Terminy w kalendarzu telefonu", "ikona": "EVENT_AVAILABLE", "ekran": "co-przede-mna",
         "opis": "„Co przede mną” wyśle do kalendarza w telefonie polisy, przegląd, wymiany z datą, raty "
                 "i wydatki cykliczne — każdy termin z przypomnieniem w progu z Ustawień i dzień wcześniej, więc "
                 "kalendarz przypomni też przy zamkniętej aplikacji. Gdy terminy się zmienią, ekran podpowie, "
                 "żeby wysłać plik jeszcze raz."},
    ]},
    {"wersja": "2026.10.20.3", "pozycje": [
        {"tytul": "Magazyn bez rozjazdów między telefonami", "ikona": "INVENTORY_2", "ekran": "magazyn",
         "opis": "Stan części liczy się ze stanu wyjściowego minus zużycie ze wszystkich telefonów — dwie osoby, "
                 "które bez sieci wzięły ten sam filtr, po synchronizacji zobaczą oba zużycia, bez konfliktu. "
                 "Ręczna korekta stanu i zakup działają jak dotąd: wygrywa ostatnia zmiana."},
        {"tytul": "Koszt posiadania bez podwójnego kapitału", "ikona": "ACCOUNT_BALANCE", "ekran": "pojazd",
         "opis": "Z rat leasingu i kredytu liczą się tylko odsetki — kapitał spłaca samo auto, a jego kosztem jest "
                 "utrata wartości. Karta pojazdu, porównanie i koszt narastający nie doliczają go już drugi raz; "
                 "rata bez kwoty finansowania wypada z kosztu z podpowiedzią, żeby uzupełnić umowę."},
        {"tytul": "Współdzielone auto usuwa właściciel", "ikona": "DELETE_FOREVER", "ekran": "wspoldzielenie",
         "opis": "Współautor i osoba z podglądem nie usuną już auta, które dzielą z innymi — mogą za to przestać "
                 "je obserwować. Właściciel przed usunięciem usłyszy, że trwałe usunięcie z kosza skasuje auto "
                 "także u pozostałych."},
    ]},
    {"wersja": "2026.10.20.2", "pozycje": [
        {"tytul": "Zdrowie danych", "ikona": "HEALTH_AND_SAFETY", "ekran": "zdrowie-danych",
         "opis": "Cofki licznika, dziwne ceny, przerwany ciąg „do pełna”, martwe pliki, duplikaty nazw, wpisy "
                 "z przyszłości i puste pola pojazdu w jednym miejscu — przy każdej pozycji poprawka albo wpis do "
                 "otwarcia, a to, co się zgadza, oznaczysz jako „To nie błąd”. Ile czeka, pokaże kafelek na "
                 "kokpicie, a raz na kwartał przypomni dzwonek."},
    ]},
    {"wersja": "2026.10.20", "pozycje": [
        {"tytul": "Kosz na usunięte wpisy", "ikona": "RESTORE_FROM_TRASH", "ekran": "kosz",
         "opis": "Usunięte tankowanie, koszt, wpis serwisowy, odczyt czy zdjęcie nie przepada już po kilku "
                 "sekundach — czeka w koszu razem ze zdjęciem paragonu i plikami tyle dni, ile ustawisz w "
                 "Ustawieniach, i wraca jednym dotknięciem. Kosz ma osobne zakładki na wpisy i pojazdy."},
    ]},
    {"wersja": "2026.10.19", "pozycje": [
        {"tytul": "Listy przewijają się razem z ekranem", "ikona": "SWIPE_VERTICAL", "ekran": "paliwo",
         "opis": "Tankowania, inne koszty, serwis, wizyty, historia licznika, dziennik, magazyn, statystyki "
                 "i wyniki wyszukiwania nie siedzą już w okienku na pół ekranu — całość przewija się jednym "
                 "ruchem, a gdy lista dojedzie do góry, przykleja się tam pasek z bieżącym miesiącem."},
        {"tytul": "Miesiące w dzienniku życia auta", "ikona": "CALENDAR_MONTH", "ekran": "timeline",
         "opis": "Dziennik dzieli się na miesiące jak pozostałe listy — z nagłówkiem i liczbą zdarzeń "
                 "nad każdym miesiącem."},
        {"tytul": "Zmiana opon bez fałszywego alarmu", "ikona": "TIRE_REPAIR", "ekran": "co-przede-mna",
         "opis": "Zimowe założone w październiku albo letnie w marcu to zmiana z wyprzedzeniem — „Co przede "
                 "mną” nie każe już wracać do opon poprzedniego sezonu na dwa tygodnie przed nowym."},
        {"tytul": "Drobne szlify", "ikona": "AUTO_FIX_HIGH", "ekran": "warsztaty",
         "opis": "Ilości bez zbędnych zer („1 szt”), telefony w czytelnych trójkach, pełne nazwy aut "
                 "w porównaniu, kreska zamiast surowych myślników i podpowiedzi w pustych kartach importu. "
                 "Bez pojazdu nie ma już dolnych zakładek, które prowadziły donikąd."},
    ]},
    {"wersja": "2026.10.18", "pozycje": [
        {"tytul": "Wykresy jako pytania", "ikona": "QUIZ", "ekran": "statystyki",
         "opis": "W Analizie › Wykresy zamiast dziesięciu wykresów jeden pod drugim jest krótki spis pytań — "
                 "„Ile kosztowało do dziś?”, „Czy jazda drożeje?”, „Gdzie tankować taniej?” — z odpowiedzią "
                 "liczbą, jednym zdaniem i mini-wykresem. Dotknięcie otwiera wykres na cały ekran z opisem, jak "
                 "go czytać, i przejściem do następnego."},
        {"tytul": "Czytelniejsze wykresy", "ikona": "SHOW_CHART", "ekran": "statystyki",
         "opis": "Osie mają okrągłe podpisy, które nie nachodzą na siebie, a dotknięcie punktu pokazuje datę "
                 "i kwotę zamiast długiej liczby z kropką. Spalanie na wykresie jest w jednostce wybranej "
                 "w Ustawieniach."},
        {"tytul": "Z kokpitu prosto do wykresu", "ikona": "SPACE_DASHBOARD", "ekran": "kokpit",
         "opis": "Kafelki z kosztem narastającym, kosztem przejazdu, wydatkami i awariami otwierają od razu "
                 "swój wykres, a podzakładka Liczby ma te same karty, co reszta Analizy."},
    ]},
    {"wersja": "2026.10.17", "pozycje": [
        {"tytul": "Karoseria na cały ekran", "ikona": "PHOTO_LIBRARY", "ekran": "karoseria",
         "opis": "Galeria karoserii przewija się razem z ekranem — zdjęcia nie urywają się już w połowie pod pustym "
                 "polem. Kafelki są większe i ułożone w miesiące, a dotknięcie otwiera zdjęcie na pełnym ekranie, "
                 "z przybliżaniem i przejściem do następnego."},
        {"tytul": "Mapa karoserii", "ikona": "DIRECTIONS_CAR", "ekran": "karoseria",
         "opis": "Schemat auta pokazuje, ile zdjęć mają przód, boki, tył i wnętrze i kiedy zrobiono ostatnie. "
                 "Dotknięcie strefy zawęża galerię, a strefa bez zdjęć od razu otwiera ich dodawanie."},
        {"tytul": "Przed i po naprawie", "ikona": "COMPARE", "ekran": "karoseria",
         "opis": "Zdjęcia „przed naprawą” i „po naprawie” tej samej strefy same łączą się w pary. Porównujesz je, "
                 "przeciągając palcem linię po zdjęciu."},
        {"tytul": "Obchód auta aparatem", "ikona": "THREESIXTY", "ekran": "karoseria",
         "opis": "Na telefonie aparat prowadzi dookoła auta: przód, prawy bok, tył, lewy bok i wnętrze. Każde "
                 "zdjęcie od razu trafia do galerii z właściwą strefą, datą i stanem licznika."},
    ]},
    {"wersja": "2026.10.16.2", "pozycje": [
        {"tytul": "Nowocześniejszy wygląd", "ikona": "AUTO_AWESOME", "ekran": "kokpit",
         "opis": "Pasek u góry ma kolor ekranu, okna i arkusze są bardziej zaokrąglone, a arkusz ma uchwyt do "
                 "przeciągania. Komunikaty unoszą się nad ekranem, paski postępu są w nowym stylu, a „+” rozwija "
                 "pigułki z napisami. Gest „wstecz” na Androidzie pokazuje ekran, do którego wracasz."},
        {"tytul": "Przesuń kartę", "ikona": "SWIPE", "ekran": "paliwo",
         "opis": "Na listach tankowań, innych kosztów, wpisów serwisu i odczytów licznika przesuń kartę w lewo, "
                 "żeby ją usunąć (z „Cofnij”), albo w prawo, żeby dopisać notatkę. Telefon lekko drgnie przy "
                 "zapisie i usunięciu — wyłączysz to w Ustawieniach."},
        {"tytul": "Więcej miejsca na treść", "ikona": "VIEW_AGENDA", "ekran": "serwis",
         "opis": "Na Serwisie, w Kosztach i Analizie auto zajmuje jeden wiersz zamiast dużej karty, a kafelki "
                 "kokpitu układają się bez pustych miejsc. Na Kokpicie zdjęcie auta jest na całą szerokość karty."},
        {"tytul": "Wielkość tekstu i gęstość list", "ikona": "FORMAT_SIZE", "ekran": "ustawienia",
         "opis": "W Ustawieniach zmniejszysz albo powiększysz tekst w całej aplikacji i wybierzesz zwarte listy, "
                 "żeby widzieć więcej wpisów naraz."},
        {"tytul": "Dostępność i puste ekrany", "ikona": "ACCESSIBILITY_NEW", "ekran": "pojazd",
         "opis": "Czytnik ekranu przeczyta numer rejestracyjny, kondycję auta i paski terminów, a małe przyciski "
                 "mają większe pole dotyku. Puste ekrany dostały rysunki zamiast samej ikony."},
    ]},
    {"wersja": "2026.10.16", "pozycje": [
        {"tytul": "Napisy bez ucinania", "ikona": "WRAP_TEXT", "ekran": "kokpit",
         "opis": "Nazwy na kafelkach i kartach, tytuły, etykiety przełączników i podpowiedzi pól nie urywają się "
                 "już wielokropkiem w pół słowa — dłuższy tekst przechodzi do drugiej linii, a kafelek albo okno "
                 "rośnie razem z nim."},
        {"tytul": "Wygodniejsze okna i formularze", "ikona": "TOUCH_APP", "ekran": "ewidencja",
         "opis": "Pola wyszukiwania sięgają przez całą szerokość ekranu, przełącznik włączysz dotknięciem całego "
                 "wiersza z opisem, a układ raportu ewidencji wybierasz z listy zamiast ze ściśniętych przycisków."},
        {"tytul": "Drobne poprawki", "ikona": "AUTO_FIX_HIGH", "ekran": "statystyki",
         "opis": "Kwoty w Obserwacjach mają odstęp co trzy cyfry jak w całej aplikacji, Rok w pigułce mówi "
                 "„2 razy” zamiast „2,0 raza”, a kilka nagłówków nie zaczyna już każdego słowa wielką literą."},
    ]},
    {"wersja": "2026.10.13", "pozycje": [
        {"tytul": "Dolewki płynów", "ikona": "WATER_DROP", "ekran": "dolewki",
         "opis": "Zapiszesz, ile oleju, płynu chłodniczego, hamulcowego, AdBlue czy płynu do spryskiwaczy dolałeś "
                 "i przy jakim przebiegu. Butelka z magazynu zejdzie ze stanu sama, a koszt trafi do Innych kosztów."},
        {"tytul": "Zużycie oleju między wymianami", "ikona": "INSIGHTS", "ekran": "dolewki",
         "opis": "Ekran dolewek liczy litry na tysiąc przejechanych między kolejnymi wymianami i pokazuje je na "
                 "wykresie — rosnące zużycie oleju to najwcześniejszy sygnał zużycia silnika."},
        {"tytul": "Ostrzeżenie w dzwonku i kafelki", "ikona": "NOTIFICATIONS_ACTIVE", "ekran": "kokpit",
         "opis": "Dzwonek powie, gdy zużycie oleju rośnie albo jest wysokie, a płyn chłodniczy lub hamulcowy "
                 "dolewasz raz po raz. Na kokpicie kafelek „Zużycie oleju”, a „Dolewka” jest też pod przyciskiem dodawania."},
        {"tytul": "Dolewki w Serwisie, dzienniku i wyszukiwarce", "ikona": "HANDYMAN", "ekran": "serwis",
         "opis": "Pod wymianą oleju widać, ile dolano od ostatniej wymiany. Dolewki są też w Dzienniku życia auta, "
                 "w wyszukiwarce, w historii licznika i w eksporcie."},
    ]},
    {"wersja": "2026.10.11.2", "pozycje": [
        {"tytul": "Awarie kontra eksploatacja", "ikona": "CAR_REPAIR", "ekran": "statystyki",
         "opis": "Przy wpisie serwisowym i wizycie zaznaczysz, czy to naprawa planowa, awaria czy modernizacja. "
                 "Analiza pokaże udział awarii w koszcie serwisu, średni odstęp między nimi i wykres w czasie — "
                 "sama suma serwisu rośnie też wtedy, gdy po prostu jeździsz więcej."},
        {"tytul": "Oznacz dawne naprawy", "ikona": "PLAYLIST_ADD_CHECK", "ekran": "statystyki",
         "opis": "Starsze wpisy nie mają rodzaju — oznaczysz je jednym dotknięciem z karty w Analizie, a naprawy "
                 "podzespołów z interwałem podpowiedzą się jako planowe. Na listach wizyt i historii jest filtr „Rodzaj”."},
        {"tytul": "Kafelek „Awarie w serwisie”", "ikona": "SPACE_DASHBOARD", "ekran": "kokpit",
         "opis": "Udział awarii z ostatniego roku z ostrzeżeniem, gdy rośnie albo awarie przychodzą coraz częściej "
                 "— dodasz go w układzie kafelków. Rok i miesiąc w pigułce też pokazują awarie."},
    ]},
    {"wersja": "2026.10.11", "pozycje": [
        {"tytul": "Pojazd w jednym pliku", "ikona": "SAVE_ALT",
         "opis": "W menu bocznym, w grupie Garaż, zapiszesz auto razem ze zdjęciami do jednego pliku i wczytasz je "
                 "na innym telefonie — a gdy już tam jest, zastąpisz je albo dodasz obok. Przed zapisem wybierasz, "
                 "co trafi do pliku."},
        {"tytul": "Historia dla kupującego", "ikona": "SELL", "ekran": "archiwum",
         "opis": "Przy sprzedaży auta i w Archiwum zapiszesz plik bez rozliczeń, budżetów, ewidencji przejazdów, "
                 "cen i podpisów — kupujący wczyta u siebie serwis, tankowania, przebieg i zdjęcia."},
    ]},
    {"wersja": "2026.10.8.2", "pozycje": [
        {"tytul": "Dokumenty pojazdu", "ikona": "FOLDER_SHARED", "ekran": "dokumenty",
         "opis": "Skany dowodu, polisy, umowy kupna, gwarancji i instrukcji w jednym miejscu, z datą ważności. "
                 "Polisa i przegląd dzielą datę z Kartą pojazdu, a o pozostałych przypomni dzwonek."},
        {"tytul": "Kilka plików przy wpisie", "ikona": "ATTACH_FILE", "ekran": "wizyty",
         "opis": "Do wizyty, tankowania, kosztu, wymiany, opon i części dodasz naraz paragon, fakturę i zdjęcie "
                 "wymienionej części — każdy plik z rodzajem i opisem. Plakietka na liście mówi, ile ich jest."},
    ]},
    {"wersja": "2026.10.8", "pozycje": [
        {"tytul": "Co przede mną", "ikona": "EVENT_NOTE", "ekran": "co-przede-mna",
         "opis": "Cały plan auta w jednym kalendarzu na 30, 90 albo 365 dni: terminy dokumentów, wymiany "
                 "podzespołów, wydatki cykliczne, raty, zmiana opon i końce budżetów, z zaległymi na górze. "
                 "Każdy miesiąc ma prognozę wydatków — codzienne koszty ze średniej plus to, co w nim "
                 "zaplanowane."},
        {"tytul": "Najbliższy miesiąc na kokpicie", "ikona": "SPACE_DASHBOARD", "ekran": "kokpit",
         "opis": "Kafelek „Co przede mną” pokazuje, ile wyjdzie w ciągu 30 dni i co wypada najpierw — "
                 "dodasz go w układzie kafelków. Do pełnej listy prowadzą też dzwonek i „Ile zostało do…”."},
    ]},
    {"wersja": "2026.10.6", "pozycje": [
        {"tytul": "Ewidencja przebiegu", "ikona": "ALT_ROUTE", "ekran": "ewidencja",
         "opis": "Przejazdy z datą, trasą, celem i kierowcą, oznaczone jako służbowe albo prywatne — wpisane "
                 "ręcznie, z zapisanej trasy albo prosto z kalkulatora podróży. Miesiąc pokazuje podział kosztów, "
                 "kilometrówkę i nieopisane kilometry, a raport PDF zapiszesz w układzie do VAT albo do "
                 "rozliczenia z pracodawcą."},
        {"tytul": "Ewidencja z arkusza", "ikona": "UPLOAD_FILE", "ekran": "import",
         "opis": "Ewidencję prowadzoną dotąd w arkuszu wczytasz importem CSV — wybierz typ „Przejazdy”."},
    ]},
    {"wersja": "2026.10.5.3", "pozycje": [
        {"tytul": "Leasing i kredyt", "ikona": "ACCOUNT_BALANCE", "ekran": "raty",
         "opis": "Rata ma teraz koniec i sumę: ile zostało do spłaty, kiedy ostatnia rata, wykup oraz "
                 "odsetki zapłacone i do zapłaty — z pełnym harmonogramem. Ratę z wydatków cyklicznych "
                 "przestawisz opcją „Przestaw na raty”, a „do spłaty” widać też na kokpicie, na Karcie "
                 "pojazdu, w „Ile zostało do…” i w porównaniu aut."},
    ]},
    {"wersja": "2026.10.5.2", "pozycje": [
        {"tytul": "Zaproszenie kodem QR", "ikona": "QR_CODE_2", "ekran": "wspoldzielenie",
         "opis": "Przy każdym kodzie zaproszenia jest teraz ikona QR: drugi telefon skanuje go aparatem "
                 "i otwiera aplikację z wpisanym kodem — wystarczy dotknąć „Dołącz”. Zaproszenie wyślesz "
                 "też SMS-em, a otrzymany kod albo link wkleisz przyciskiem obok pola."},
    ]},
    {"wersja": "2026.10.5", "pozycje": [
        {"tytul": "Co nowego po aktualizacji", "ikona": "NEW_RELEASES", "ekran": "ustawienia",
         "opis": "Po każdej aktualizacji aplikacja raz pokazuje tę listę, a „Pokaż” prowadzi prosto "
                 "do nowej funkcji. Na stałe leży w menu bocznym (Aplikacja › Co nowego), a wersję "
                 "i wyłącznik otwierania samego znajdziesz w Ustawieniach › O aplikacji."},
    ]},
    {"wersja": "2026.10.4", "schemat": 48, "pozycje": [
        {"tytul": "Historia cen części", "ikona": "PRICE_CHANGE", "ekran": "magazyn",
         "opis": "Pozycja magazynu pamięta sklep, link do produktu i ceny z poprzednich zakupów — "
                 "widać je na karcie razem ze znacznikiem, o ile część podrożała. W menu pozycji: "
                 "„Kupiłem ponownie” i „Historia cen”."},
        {"tytul": "Sprawdź w CEPiK", "ikona": "MANAGE_SEARCH", "ekran": "pojazd",
         "opis": "Na Karcie pojazdu, pod VIN-em: ściągawka do rządowej Historii Pojazdu. Numer "
                 "rejestracyjny, VIN i datę pierwszej rejestracji kopiujesz po kolei, a stronę "
                 "otwiera jedno dotknięcie."},
    ]},
    {"wersja": "2026.10.3", "schemat": 47, "pozycje": [
        {"tytul": "Kopia zapasowa robi się sama", "ikona": "BACKUP", "ekran": "ustawienia",
         "opis": "Co tydzień aplikacja po cichu zapisuje kopię bazy razem ze zdjęciami (na telefonie "
                 "w Dokumentach) i trzyma pięć ostatnich. Rytm, folder i listę kopii ustawisz "
                 "w Ustawieniach › Kopia zapasowa."},
        {"tytul": "Podgląd kopii przed wczytaniem", "ikona": "PREVIEW", "ekran": "ustawienia",
         "opis": "Zanim kopia nadpisze dane, okno pokazuje jej datę, pojazdy, liczbę wpisów i zdjęć "
                 "oraz to, co przepadnie z obecnej bazy. Uszkodzony plik dostaje czerwone ostrzeżenie."},
        {"tytul": "Najlepsza oferta OC/AC", "ikona": "POLICY", "ekran": "pojazd",
         "opis": "Jedna notatka przy pojeździe na cenę i towarzystwo najlepszej znalezionej oferty. "
                 "Widać ją przy terminie polisy na Karcie pojazdu, w „Ile zostało do…” "
                 "i w przypomnieniu."},
    ]},
    {"wersja": "2026.10.1", "schemat": 47, "pozycje": [
        {"tytul": "Paragon na później", "ikona": "PHOTO_CAMERA", "ekran": "do-wpisania",
         "opis": "Zdjęcie paragonu jednym dotknięciem — kafel „Paragon” na kokpicie albo „Paragon "
                 "na później” pod przyciskiem dodawania. Trafia do kolejki „Do wpisania”, a wpis "
                 "uzupełnisz w wolnej chwili, z gotową datą i zdjęciem."},
        {"tytul": "Miesiąc w pigułce", "ikona": "CALENDAR_MONTH", "ekran": "miesiac",
         "opis": "Podsumowanie miesiąca: na co poszły pieniądze, wydatki dzień po dniu i porównanie "
                 "z poprzednim miesiącem — razem z grafiką do wysłania."},
    ]},
    {"wersja": "2026.9.30", "schemat": 46, "pozycje": [
        {"tytul": "Gwarancja na naprawę", "ikona": "VERIFIED_USER", "ekran": "wizyty",
         "opis": "Przy wizycie i wpisie serwisowym pola „Gwarancja do” i „do przebiegu” ze skrótami "
                 "(rok, dwa lata…). Ile gwarancji zostało, widać na karcie wpisu, na Karcie pojazdu "
                 "i w „Ile zostało do…”, a dzwonek przypomni przed jej końcem."},
        {"tytul": "Import z innych aplikacji", "ikona": "INPUT", "ekran": "import",
         "opis": "Plik z Fuelio, Drivvo, aCar albo Simply Auto aplikacja rozpoznaje sama i rozkłada "
                 "na tankowania, inne koszty i wizyty — wszystko jednym przyciskiem."},
    ]},
    {"wersja": "2026.9.29", "schemat": 45, "pozycje": [
        {"tytul": "Ile zostało do…", "ikona": "HOURGLASS_BOTTOM", "ekran": "ile-zostalo",
         "opis": "Jedna lista odliczań: OC, przegląd, gwarancja, każdy podzespół z interwałem "
                 "i najbliższy okrągły przebieg — od najbliższego, z paskiem i datą. Trzy pierwsze "
                 "mogą stać na kokpicie jako kafelek."},
        {"tytul": "Warsztaty", "ikona": "CAR_REPAIR", "ekran": "warsztaty",
         "opis": "Karta każdego warsztatu: telefon, adres, liczba wizyt i data ostatniej, a do tego "
                 "przyciski „Zadzwoń” i „Pokaż na mapie”."},
    ]},
    {"wersja": "2026.9.27", "schemat": 45, "pozycje": [
        {"tytul": "Cena za litr przy tankowaniu", "ikona": "LOCAL_GAS_STATION", "ekran": "paliwo",
         "opis": "Formularz tankowania ma trzecie pole: cenę za litr (przy prądzie — za kWh). Wpisz "
                 "dowolne dwa, trzecie policzy się samo, a nietypowa cena dostanie ostrzeżenie."},
    ]},
    {"wersja": "2026.9.26", "schemat": 44, "pozycje": [
        {"tytul": "Kilometry albo mile", "ikona": "STRAIGHTEN", "ekran": "ustawienia",
         "opis": "Przełącznik w Ustawieniach, obok jednostki spalania: ekrany, formularze, wykresy, "
                 "raport PDF i eksport liczą dystans w wybranej jednostce. Doszły też mpg (UK) "
                 "i kWh na 100 mil."},
        {"tytul": "Szybszy kokpit", "ikona": "BOLT",
         "opis": "Kafelki, kondycja i powiadomienia liczą się raz i czekają do najbliższego zapisu, "
                 "więc powrót na kokpit trwa ułamek tego, co wcześniej."},
    ]},
    {"wersja": "2026.9.25", "schemat": 44, "pozycje": [
        {"tytul": "Saldo i „Rozliczone”", "ikona": "ACCOUNT_BALANCE_WALLET", "ekran": "podzial",
         "opis": "Podział kosztów prowadzi rachunek wspólnego auta: saldo każdej osoby, kto komu ile "
                 "oddaje (najmniej przelewów) i „Rozliczone” z historią rozliczeń."},
        {"tytul": "Przypomnienie o stanie licznika", "ikona": "SPEED", "ekran": "przebieg",
         "opis": "Po miesiącu bez wpisu z przebiegiem dzwonek prosi o odczyt licznika — prognozy "
                 "i interwały liczą się wtedy ze świeżej liczby. Próg (albo „nie przypominaj”) "
                 "zmienisz w Ustawieniach."},
        {"tytul": "Tankowanie nie do pełna", "ikona": "INFO_OUTLINE", "ekran": "paliwo",
         "opis": "Formularz ostrzega, gdy kolejne tankowanie bez „do pełna” odsunie policzenie "
                 "spalania. Wskaźnik baku dolicza też dolewki."},
    ]},
    {"wersja": "2026.9.24", "schemat": 42, "pozycje": [
        {"tytul": "Robocizna osobno od części", "ikona": "HANDYMAN", "ekran": "wizyty",
         "opis": "Przy wizycie i wpisie serwisowym dwie kwoty zamiast jednej: robocizna i części. "
                 "W Analizie widać, czy drożej wychodzi warsztat, czy części."},
        {"tytul": "Kolorowe tagi", "ikona": "LABEL", "ekran": "inne",
         "opis": "Tagi mają pełny kolor na kartach tankowań, kosztów i wizyt, w filtrze "
                 "i w wyszukiwarce, a Inne koszty dostały filtr tagów."},
    ]},
    {"wersja": "2026.9.21", "schemat": 42, "pozycje": [
        {"tytul": "Wyszukiwarka rozumie daty i pola", "ikona": "SEARCH", "ekran": "szukaj",
         "opis": "Wpisz „marzec 2026”, „ostatnie 30 dni” albo „stacja:orlen >200” — warunki łączą "
                 "się ze sobą, a ostatnie wyszukiwania czekają pod polem."},
    ]},
    {"wersja": "2026.9.20", "schemat": 42, "pozycje": [
        {"tytul": "Kafelki akcji i układanie w siatce", "ikona": "DASHBOARD_CUSTOMIZE", "ekran": "kokpit",
         "opis": "Kafelki „Tankowanie”, „Stan licznika” i inne wpisy jednym dotknięciem. Układasz je "
                 "przeciąganiem wprost w siatce, a kafelki bez treści chowają się same."},
        {"tytul": "Nowe wykresy kosztów", "ikona": "SHOW_CHART", "ekran": "statystyki",
         "opis": "W Analizie › Wykresy: koszt narastający od zakupu, cena jazdy za każdy przejechany "
                 "tysiąc w czasie i rok do roku jako dwie krzywe na jednej osi."},
    ]},
    {"wersja": "2026.9.19", "schemat": 42, "pozycje": [
        {"tytul": "Zakres czasu nad wykresami", "ikona": "DATE_RANGE", "ekran": "statystyki",
         "opis": "Chipy „3 mies. / 6 mies. / Rok / Wszystko” nad wykresami — każdy wykres pamięta "
                 "swój zakres."},
        {"tytul": "Pełniejsza kondycja auta", "ikona": "HEALTH_AND_SAFETY", "ekran": "pojazd",
         "opis": "Kondycja liczy też terminy dokumentów, pilne usterki z „Do zrobienia” i braki "
                 "w danych, a rozpiska mówi, za co odjęto punkty."},
    ]},
    {"wersja": "2026.9.17", "schemat": 42, "pozycje": [
        {"tytul": "Budżet na ostatnie 30 dni", "ikona": "SAVINGS", "ekran": "budzet",
         "opis": "Obok limitu miesięcznego i rocznego — okno 30 dni wstecz od dziś: dwa tankowania "
                 "i przegląd na przełomie miesiąca liczą się razem."},
        {"tytul": "Podgląd bez zbędnych przycisków", "ikona": "VISIBILITY", "ekran": "wspoldzielenie",
         "opis": "Przy roli „podgląd” znikają przyciski, które i tak nie mogłyby niczego zmienić — "
                 "zamiast odbijać się komunikatem."},
        {"tytul": "Podzespoły pod rodzaj napędu", "ikona": "ELECTRIC_CAR", "ekran": "serwis",
         "opis": "Nowe auto dostaje listę podzespołów dopasowaną do napędu (LPG, diesel, hybryda, "
                 "elektryk), a zmiana paliwa podpowie brakujące pozycje."},
    ]},
    {"wersja": "2026.9.15", "schemat": 41, "pozycje": [
        {"tytul": "Części z magazynu w koszcie naprawy", "ikona": "INVENTORY_2", "ekran": "magazyn",
         "opis": "Część zużyta z magazynu przy wizycie albo wpisie dolicza się do kosztu — według "
                 "ceny za sztukę albo litr, tyle, ile zeszło z półki."},
        {"tytul": "Lista zostaje w miejscu", "ikona": "SWIPE_VERTICAL",
         "opis": "Zmiana sortowania, filtra albo powrót z wpisu nie przewijają już listy na samą górę."},
    ]},
    {"wersja": "2026.9.14", "schemat": 41, "pozycje": [
        {"tytul": "Płynniejsza aplikacja", "ikona": "ANIMATION", "ekran": "ustawienia",
         "opis": "Liczby na kokpicie doliczają do wartości, zakładki przechodzą jedna w drugą, a paski "
                 "wypełniają się od zera. Wszystko wyłącza jeden przełącznik: Ustawienia › Animacje "
                 "w aplikacji."},
        {"tytul": "Miesiące na długich listach", "ikona": "CALENDAR_VIEW_MONTH", "ekran": "paliwo",
         "opis": "Tankowania, koszty, wizyty i inne długie listy mają nagłówki miesięcy z liczbą "
                 "wpisów i kwotą, a pasek nad listą mówi, który miesiąc właśnie przewijasz."},
    ]},
    {"wersja": "2026.9.8", "schemat": 41, "pozycje": [
        {"tytul": "Wyślij log", "ikona": "BUG_REPORT", "ekran": "ustawienia",
         "opis": "Gdy coś nie działa: Ustawienia › Dziennik błędów › „Wyślij log”. Plik mówi, co "
                 "poszło nie tak — bez VIN-ów, numerów polis, telefonów i kwot."},
    ]},
    {"wersja": "2026.9.7", "schemat": 40, "pozycje": [
        {"tytul": "Role przy współdzieleniu", "ikona": "GROUP", "ekran": "wspoldzielenie",
         "opis": "Zapraszając domownika, wybierasz rolę: pełna, współautor (dopisuje swoje wpisy, "
                 "cudzych nie zmienia) albo podgląd (tylko ogląda). Każda rola ma osobny kod."},
        {"tytul": "Konflikty z wyborem wersji", "ikona": "MERGE_TYPE", "ekran": "wspoldzielenie",
         "opis": "Gdy ten sam wpis zmienicie na dwóch telefonach, okno konfliktu pozwala wybrać: "
                 "„Zostaw moją wersję” albo „Weź wersję z chmury”."},
        {"tytul": "Synchronizacja sama z siebie", "ikona": "CLOUD_SYNC", "ekran": "wspoldzielenie",
         "opis": "Zmiany drugiej osoby dociągają się same: przy starcie, po powrocie do aplikacji "
                 "i co kwadrans — rytm ustawisz na ekranie współdzielenia."},
        {"tytul": "Checklisty", "ikona": "FACT_CHECK", "ekran": "checklisty",
         "opis": "Listy kontrolne wielokrotnego użytku: odhaczasz przed wyjazdem, zerujesz po "
                 "powrocie. Na start gotowa lista dziesięciu punktów (Do zrobienia › Checklisty)."},
        {"tytul": "Archiwum sprzedanych aut", "ikona": "INVENTORY", "ekran": "archiwum",
         "opis": "„Sprzedaj pojazd” zamiast usuwania: auto znika z garażu, a cała historia zostaje "
                 "w archiwum — do podglądu, eksportu albo przywrócenia."},
        {"tytul": "Sezonowa zmiana opon", "ikona": "TIRE_REPAIR", "ekran": "opony",
         "opis": "Odhaczone przypomnienie o zmianie opon samo przestawia zamontowany komplet; "
                 "Magazyn › Opony mówi, co jest na aucie i kiedy następna zmiana."},
        {"tytul": "Mandaty i opłaty drogowe", "ikona": "TOLL", "ekran": "inne",
         "opis": "Osobna kategoria innych kosztów na winiety, autostrady i mandaty — w statystykach "
                 "widać, ile kosztuje sama jazda po płatnych drogach."},
        {"tytul": "Zapisane trasy w kalkulatorze", "ikona": "ALT_ROUTE", "ekran": "kalkulator",
         "opis": "Kalkulator podróży pamięta trasy („Do teściów”): dystans, powrót, liczbę osób "
                 "i opłaty. Spalanie i ceny paliwa biorą się z bieżących tankowań."},
    ]},
]

# Wersja aplikacji = najnowsze wydanie z listy (patrz pkt 1 na górze).
WERSJA_APLIKACJI = NOWOSCI[0]["wersja"]

# Wersja starsza od każdego wydania: „pokaż wszystko”.
WERSJA_ZEROWA = "0"


def klucz_wersji(wersja) -> tuple[int, ...]:
    """„2026.10.5” -> (2026, 10, 5) — do porównań. Drugie wydanie tego samego
    dnia („2026.10.5.2”) wypada po pierwszym, bo krótsza krotka o tym samym
    początku jest mniejsza. Tekst spoza wzoru daje (0,), czyli wersję starszą
    od każdego wydania: lepiej pokazać za dużo, niż schować nowość."""
    try:
        liczby = tuple(int(czesc) for czesc in str(wersja or "").strip().split("."))
    except ValueError:
        return (0,)
    return liczby or (0,)


def data_wydania(wersja):
    """Dzień wydania odczytany z numeru wersji albo None, gdy numer nie jest datą."""
    liczby = klucz_wersji(wersja)
    if len(liczby) < 3:
        return None
    try:
        return date(liczby[0], liczby[1], liczby[2])
    except ValueError:
        return None


def wydania_po(wersja) -> list[dict]:
    """Wydania nowsze od podanej wersji, od najnowszego. None i pusty tekst
    znaczą „nic jeszcze nie widziano” — wtedy wszystkie."""
    granica = klucz_wersji(wersja)
    return [wydanie for wydanie in NOWOSCI if klucz_wersji(wydanie["wersja"]) > granica]


def wersja_dla_schematu(schemat):
    """Najnowsze wydanie, które telefon ze schematem `schemat` ma na pewno w całości,
    albo None (schemat starszy od wszystkich). W razie wątpliwości lepiej pokazać coś
    drugi raz niż schować."""
    try:
        schemat = int(schemat)
    except (TypeError, ValueError):
        return None
    for wydanie in NOWOSCI:
        prog = wydanie.get("schemat")
        if prog is not None and prog <= schemat:
            return wydanie["wersja"]
    return None


def przygotuj_nowosci_po_starcie(schemat_przed):
    """Raz przy starcie, po migracjach: telefon bez zapamiętanej wersji dostaje ją
    teraz; zwraca wersję, od której liczą się nowości. `schemat_przed` (czytany w
    `main.py` przed `init_db()`): 0 — świeża instalacja, None — nieczytelny (pokaż
    wszystko), liczba — odgadnij (`wersja_dla_schematu`)."""
    zapisana = pobierz_widziana_wersje()
    if zapisana is not None:
        return zapisana
    if schemat_przed == 0:
        wersja = WERSJA_APLIKACJI
    elif schemat_przed is None:
        wersja = WERSJA_ZEROWA
    else:
        wersja = wersja_dla_schematu(schemat_przed) or WERSJA_ZEROWA
    zapisz_widziana_wersje(wersja)
    return wersja


def niewidziane_wydania() -> list[dict]:
    """Wydania, których ten telefon jeszcze nie pokazał, od najnowszego.

    Bez zapamiętanej wersji — pusto: start ustawia ją zawsze, więc jej brak
    znaczy bazę, przez którą start nie przeszedł (testy, baza dopiero co
    założona), a tam nie ma komu niczego zgłaszać."""
    widziana = pobierz_widziana_wersje()
    if widziana is None:
        return []
    return wydania_po(widziana)


def liczba_niewidzianych_wydan():
    """Odznaka przy „Co nowego” w szufladzie."""
    return len(niewidziane_wydania())


def czy_pokazac_nowosci_po_starcie():
    """Czy start ma otworzyć „Co nowego”: jest co pokazać, a przełącznik
    w Ustawieniach na to pozwala."""
    return bool(niewidziane_wydania()) and czy_pokazywac_nowosci_po_aktualizacji()


def oznacz_nowosci_jako_widziane():
    """Ekran został otwarty — wszystko do bieżącej wersji jest widziane.
    Zapamiętana wersja nigdy się nie cofa: telefon, który miał już nowszą
    aplikację i wrócił do starszej, nie zobaczy po powrocie tych samych
    nowości jeszcze raz."""
    widziana = pobierz_widziana_wersje()
    if widziana is None or klucz_wersji(widziana) < klucz_wersji(WERSJA_APLIKACJI):
        zapisz_widziana_wersje(WERSJA_APLIKACJI)


__all__ = [
    "NOWOSCI",
    "WERSJA_APLIKACJI",
    "WERSJA_ZEROWA",
    "czy_pokazac_nowosci_po_starcie",
    "data_wydania",
    "klucz_wersji",
    "liczba_niewidzianych_wydan",
    "niewidziane_wydania",
    "oznacz_nowosci_jako_widziane",
    "przygotuj_nowosci_po_starcie",
    "wersja_dla_schematu",
    "wydania_po",
]
