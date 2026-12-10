MIESIACE_NAZWY = [
    "Styczeń", "Luty", "Marzec", "Kwiecień", "Maj", "Czerwiec", 
    "Lipiec", "Sierpień", "Wrzesień", "Październik", "Listopad", "Grudzień"
]

class AppState:
    def __init__(self):
        self.auto_id = None
        self.auto_nazwa = "Brak pojazdów"
        self.zakladka = 0            # 0 Kokpit, 1 Serwis, 2 Koszty, 3 Analiza
        self.koszty_podzakladka = 0  # 0 Tankowania, 1 Inne koszty
        self.stat_podzakladka = 0
        # Wykres „rok do roku": wybór roku, wielkości i postaci krzywej. Stan
        # widoku, nie ustawienie — po zamknięciu aplikacji wraca do bieżącego
        # roku i kosztów razem, tak jak zakładki wyżej.
        self.rdr_rok = None            # None = najnowszy rok z danymi
        self.rdr_wielkosc = "razem"    # klucz z db.WIELKOSCI_RDR
        self.rdr_narastajaco = True
        self.wybrane_zadanie_id = None
        self.duplikuj_zrodlo_tankowanie = None
        self.duplikuj_zrodlo_wpis = None
        self.duplikuj_zrodlo_koszt = None
        # Cykliczny, identyczny przegląd w warsztacie robi się raz na jakiś czas
        # z tą samą listą części — duplikat wizyty oszczędza odklikiwanie ich
        # od zera. Kopiuje wszystko poza datą, załącznikiem i zużyciem magazynu.
        self.duplikuj_zrodlo_wizyta = None
        # Szablon z menu „+” (db/szablony.py), który wypełni NAJBLIŻSZY nowy koszt albo
        # tankowanie — zużywany jednorazowo, jak źródło duplikatu.
        self.szablon_wpisu = None
        # Dzień, licznik, koszt i notatka z okna „Wykonano”, które wypełnią pełny formularz
        # wymiany albo nowego podzespołu otwarty z tego okna — zużywane raz.
        self.wykonanie_do_zrobienia = None
        # Fraza, z którą otworzy się wyszukiwarka (tag z wykresu tagów) — zużywana raz.
        self.fraza_wyszukiwania = None
        # Fraza wyników na ekranie wyszukiwarki — powrót z otwartego wyniku (/szukaj/wyniki) pokaże je znowu.
        self.fraza_powrotu = None
        # Trasa ekranu, z którego otwarto bieżący formularz — ustawia router (utils.powrot_formularza).
        self.powrot_formularza = None
        # Plik innej aplikacji wybrany na powitaniu („Mam dane z Fuelio”): wypełnia „Pierwsze auto”,
        # a import wczytuje go bez drugiego wyboru — zużywany raz (utils.odczytaj_plik_innej_aplikacji).
        self.plik_importu = None
        self.wybrane_zadanie_nazwa = ""
        # „Widziane” w dzwonku jest w bazie per powiadomienie i pojazd
        # (db.powiadomienia), nie w stanie. Poniżej: pojazd, dla którego animacja liczb
        # kokpitu już zagrała — kokpit przebudowuje się często, a animacja ma zagrać
        # raz.
        self.kokpit_animacja_dla = None
        # Ustawienia → „Ułóż kafelki kokpitu” tylko przełącza ekran; tryb
        # układania włącza sam kokpit, gdy zobaczy tę flagę (i od razu ją gasi).
        self.kokpit_otworz_ukladanie = False
        # Ekrany, na których animacja wejścia już zagrała: klucz ekranu -> pojazd.
        # Paski terminów i budżetów wypełniają się RAZ na uruchomienie aplikacji
        # (patrz utils.pierwsze_pokazanie) — przy dziesiątym wejściu na kartę
        # pojazdu ten sam ruch byłby już tylko zwłoką przed odczytem.
        self.animacje_pokazane = {}
        # Gdzie stał pasek przewijania na danym ekranie: klucz miejsca -> piksele.
        # Router przebudowuje cały stos widoków przy każdej zmianie sortowania,
        # filtra i po każdej akcji na wpisie — bez tej pamięci lista wracała za
        # każdym razem na samą górę (patrz utils.pozycja).
        self.pozycje_przewijania = {}
        # „Co nowego”: wersja, od której wydania są w tej sesji „nowe”. Wejście
        # na ekran zapisuje wszystko jako widziane, a router przebudowuje go przy
        # byle okazji — bez progu w pamięci plakietki gasłyby w pół czytania.
        # Ustawia go start (wersja sprzed aktualizacji) albo pierwsze wejście.
        self.nowosci_od = None
        self.magazyn_zakladka = 0  # 0 = Opony, 1 = Części i płyny
        # Dzień i licznik zmiany opon dla formularza pomiaru zdjętych (utils.okno_zmiany_opon), zużywane raz.
        self.pomiar_wstepny = None
        self.do_zrobienia_podzakladka = 0  # 0 = Do zrobienia, 1 = Checklisty
        self.dolewki_plyn = None  # płyn wybrany na ekranie dolewek (klucz db.RODZAJE_PLYNOW)
        self.kosz_zakladka = None  # 0 = Wpisy, 1 = Pojazdy; None — ta z zawartością
        self.karoseria_nowa_strefa = None  # strefa z mapy karoserii dla formularza nowych zdjęć
        self.porownanie_wybrane = []
        self.porownanie_piata_os = None  # klucz opcjonalnej 5. osi radaru porównania (None = wyłączona, patrz porownanie_view.OSIE_OPCJONALNE_RADARU)

        # --- SORTOWANIE ---
        # Klucz = nazwa listy, wartość = (pole, malejaco).
        # Nowa lista NIE wymaga nowego atrybutu klasy — utils.przycisk_sortowania()
        # sam dopisze sensowną wartość domyślną, jeśli klucza tu jeszcze nie ma.
        self.sort = {
            "zadania": ("nazwa", False),
            "tankowania": ("data", True),
            "inne": ("data", True),
            "historia": ("data", True),
            "wizyty": ("data", True),
            "do_zrobienia": ("priorytet", False),
            "do_zrobienia_wykonane": ("data", True),
            "stat_miesiace": ("okres", True),
            "stat_lata": ("rok", True),
            "magazyn_czesci": ("nazwa", False),
            "timeline": ("data", True),
            "karoseria": ("data", True),
        }

        # --- FILTRY ---
        # Klucz = nazwa filtra, wartość = aktualnie wybrana opcja.
        # Domyślną wartością jest zawsze "Wszystko" (patrz utils._zbuduj_popup_filtra),
        # więc tu wystarczy wypisać tylko wyjątki od tej reguły.
        self.filtry = {}