import flet as ft
import db
import sync
import utils


class OdczytyPrzebieguView(ft.View, utils.ZaznaczanieGrupowe):
    """Historia stanu licznika — WSZYSTKIE znane przebiegi (tankowania, wizyty, wpisy,
    odczyty) ze źródłem; edytować stąd można tylko własne odczyty (reszta to odbicie
    wpisów)."""

    # Tabela z notatką dla danego źródła — notatkę da się dopisać do każdego
    # wpisu, niezależnie od tego, czy jego przebieg edytuje się stąd.
    TABELE_NOTATKI = {
        "odczyt": "odczyty_przebiegu",
        "tankowanie": "tankowania",
        "wizyta": "wizyty",
        "serwis": "historia",
        "przejazd": "przejazdy",
        "dolewka": "dolewki",
    }
    # Tabela źródłowa każdego wpisu (uprawnienia). Licznik wpisany przy okazji nie ma tu notatki.
    TABELE_ZRODEL = {**TABELE_NOTATKI, "opony": "montaze_opon", "bieznik": "pomiary_bieznika",
                     "karoseria": "zdjecia_karoserii", "do_zrobienia": "do_zrobienia"}

    def __init__(self, page: ft.Page, state):
        self._page = page
        self.state = state
        # Jednostka dystansu raz na ekran — lista odczytów bywa długa.
        self.j = utils.jednostka_dystansu()

        wspolny_id, _ = sync.czy_udostepniony(state.auto_id)
        appbar = utils.zbuduj_pasek_z_powrotem(
            page, "Historia stanu licznika", "/", ikona=ft.Icons.SHOW_CHART,
            akcje_dodatkowe=[utils.przycisk_synchronizacji(page, utils.funkcja_szybkiej_synchronizacji(page, state.auto_id, "/przebieg"))] if wspolny_id else None
        )
        # Podgląd nie dopisuje odczytów — bez plusa, jak na pozostałych listach.
        fab = (utils.fab_animowany(ft.Icons.ADD, lambda e: self._dialog_odczytu())
               if db.czy_moge_dodawac(state.auto_id) else None)

        # --- ZMIENNE DLA GRUPOWEGO USUWANIA ---
        self.tryb_zaznaczania = False
        self.zaznaczone_id = set()
        self.tabela_cel = "odczyty_przebiegu"
        self.oryginalny_appbar = appbar
        self.karty_ref = {}
        # ----------------------------------------
        self.przewijana_tresc = utils.PrzewijanaTresc()

        def tresc():
            # Pełna historia licznika to wszystkie tankowania, wizyty i wpisy
            # serwisowe zebrane w jedną oś plus wykres — liczymy ją dopiero tutaj,
            # czyli już po tym, jak zarys trafi na ekran.
            elementy = []
            wpisy = db.pobierz_pelna_historie_przebiegu(self.state.auto_id)

            if not wpisy:
                elementy.append(utils.ekran_braku_danych(
                    ikona=ft.Icons.SPEED,
                    tytul="Brak zapisanych przebiegów",
                    opis="Tu trafia każdy stan licznika, jaki zna aplikacja — z tankowań, wizyt "
                         "i wpisów serwisowych, a także szybkie odczyty z deski rozdzielczej.",
                    tekst_przycisku="Dodaj odczyt",
                    on_click=lambda e: self._dialog_odczytu()
                ))
            else:
                podsumowanie = db.podsumowanie_historii_przebiegu(self.state.auto_id, wpisy)
                elementy.append(self._karta_podsumowania(podsumowanie))

                # Krzywa licznika brała dotąd CAŁĄ historię: po trzech latach
                # ostatnie pół roku — czyli to, o co się zwykle pyta — mieściło
                # się w kilku pikselach przy prawej krawędzi.
                granica_licznika = utils.granica_zakresu(utils.zakres_wykresu(self.state, "licznik"))
                wpisy_wykresu = [
                    w for w in wpisy
                    if not granica_licznika or (w.get("data_obj") and w["data_obj"] >= granica_licznika)
                ]
                wykres = utils.wykres_przebiegu(self._page, wpisy_wykresu)
                elementy.append(utils.pasek_zakresu_czasu(self._page, self.state, "licznik"))
                elementy.append(utils.karta_analizy(
                    self._page, "Licznik w czasie", ft.Icons.SHOW_CHART,
                    [wykres] if wykres else [ft.Text(
                        "Za mało odczytów w wybranym zakresie — krzywa potrzebuje co najmniej dwóch.",
                        size=13, italic=True, color=ft.Colors.ON_SURFACE_VARIANT,
                    )],
                ))

                opcje_sort = [
                    ("Data", "data", lambda x: (x["data_obj"], x["przebieg"])),
                    ("Przebieg", "przebieg", lambda x: x["przebieg"]),
                    ("Źródło", "zrodlo", lambda x: (x["etykieta_zrodla"], x["data_obj"])),
                ]

                sort_ui = utils.przycisk_sortowania(self._page, self.state, "odczyty_przebiegu", opcje_sort)
                chipy_filtrow, odczyty_po_filtrach = utils.pasek_filtrow(
                    self._page, self.state, wpisy,
                    [("kategoria", "przebieg_zrodlo", "etykieta_zrodla", "Źródło"),
                     ("rok", "odczyty_rok", "data"),
                     ("miesiac", "odczyty_mc", "data")])

                elementy.append(ft.Row(controls=[sort_ui] + chipy_filtrow, scroll=ft.ScrollMode.ADAPTIVE, spacing=8))

                def filtruj_odczyty(e):
                    zapytanie = e.control.value.lower().strip()
                    self.miesiace.ustaw(
                        [k for k in self.wszystkie_karty if zapytanie in k["szukaj"]],
                        grupuj=utils.czy_po_dacie(self.state, "odczyty_przebiegu"),
                    )
                    self.update()

                elementy.append(utils.na_cala_szerokosc(
                    ft.TextField(
                        hint_text="Szukaj (data, przebieg, źródło)",
                        prefix_icon=ft.Icons.SEARCH,
                        on_change=utils.z_opoznieniem(self._page, filtruj_odczyty),
                        **utils.styl_pola()
                    )
                ))

                self.lista_kart = utils.lista_kart()
                self.wszystkie_karty = []
                # Odczyty licznika to czysta chronologia — kwot tu nie ma, więc
                # nagłówek mówi tylko, ile wpisów przypadło na miesiąc.
                self.miesiace = utils.GrupyMiesiecy(
                    self._page, self.lista_kart, wysokosc_pozycji=130, pokaz_kwoty=False, widok=self,
                    klucz="odczyty",
                )

                po_filtrach = odczyty_po_filtrach
                utils.posortuj_liste(po_filtrach, self.state, "odczyty_przebiegu", opcje_sort)

                if not po_filtrach:
                    elementy.append(ft.Row([ft.Text("Brak wyników dla tych filtrów.", color=ft.Colors.ON_SURFACE_VARIANT)],
                                           alignment=ft.MainAxisAlignment.CENTER))
                else:
                    for w in po_filtrach:
                        self.wszystkie_karty.append(self._karta_wpisu(w, wspolny_id))
                    self.miesiace.ustaw(
                        self.wszystkie_karty,
                        grupuj=utils.czy_po_dacie(self.state, "odczyty_przebiegu"),
                    )

                elementy.append(self.lista_kart)

            elementy.append(utils.dol_bezpieczny(10))
            return ft.Column(elementy, spacing=15)


        self.przewijana_tresc.controls = [utils.zbuduj_etapami(
            page, utils.szkielet_ekranu(page, kafle=2, wykres=True, karty=4),
            tresc, widok=self,
        )]
        super().__init__(
            route="/przebieg",
            padding=0,
            appbar=appbar, floating_action_button=fab,
            controls=[self.przewijana_tresc.kontrolka],
        )

    # ================= PODSUMOWANIE =================

    def _karta_podsumowania(self, p):
        if not p:
            return ft.Container()

        chipy = [
            utils.odznaka_zrodla_przebiegu(zrodlo, f"{db.ZRODLA_PRZEBIEGU[zrodlo]}: {ile}")
            for zrodlo, ile in sorted(p["wg_zrodla"].items(), key=lambda kv: -kv[1])
        ]

        wiersze = [
            ft.Row([
                ft.Column([
                    ft.Text("Zapisanych stanów licznika", size=utils.FS["caption"],
                            color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text(str(p["liczba"]), size=utils.FS["display"], weight="bold"),
                ], spacing=0, expand=True),
                ft.Column([
                    ft.Text("Objęty dystans", size=utils.FS["caption"],
                            color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text(utils.formatuj_dystans(p['dystans'], 0, self.j),
                            size=utils.FS["display"], weight="bold"),
                ], spacing=0, horizontal_alignment=ft.CrossAxisAlignment.END),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Row(chipy, spacing=6, wrap=True),
        ]

        opis = []
        if p["srednia_dzienna"]:
            opis.append(f"średnio {utils.formatuj_dystans(p['srednia_dzienna'], 1, self.j)}/dzień")
        if p["dni"]:
            opis.append(f"{utils.formatuj_dni(p['dni'])} historii")
        opis.append(
            "ostatni wpis dzisiaj" if p["dni_od_ostatniego"] == 0
            else f"ostatni wpis {utils.formatuj_dni(p['dni_od_ostatniego'])} temu"
        )
        wiersze.append(ft.Text(" • ".join(opis), size=utils.FS["caption"],
                               color=ft.Colors.ON_SURFACE_VARIANT))

        swiezosc = db.swiezosc_licznika(self.state.auto_id)
        baner = utils.baner_nieswiezego_licznika(
            self._page, self.state.auto_id, swiezosc,
            po_zapisie=lambda: utils.przejdz(self._page, "/przebieg"),
            tresc=(f"Czas na odczyt — prognozy {db.slowo_dystansu('dopelniacz', self.j)} liczą z licznika sprzed "
                   + utils.formatuj_dni_dopelniacz(swiezosc["dni"])) if swiezosc and swiezosc["dni"] else None,
            tekst_przycisku="Dodaj odczyt",
        )
        if baner:
            wiersze.append(baner)

        if p["anomalie"]:
            # Zdrowie danych (N-08) pokazuje te same nieścisłości razem z poprawkami.
            wiersze.append(ft.Container(
                padding=ft.Padding(10, 8, 10, 8), border_radius=utils.RADIUS["sm"],
                bgcolor=ft.Colors.with_opacity(0.12, utils.KOLOR_STATUS["critical"]),
                ink=True, on_click=lambda e: utils.przejdz(self._page, "/zdrowie-danych"),
                content=ft.Row([
                    ft.Icon(ft.Icons.WARNING_AMBER, size=16, color=utils.KOLOR_STATUS["critical"]),
                    ft.Text(
                        f"{p['anomalie']} "
                        + ("nieścisłość" if p["anomalie"] == 1 else "nieścisłości")
                        + " w historii licznika — oznaczone kolorem niżej. Dotknij, by zobaczyć je w Zdrowiu danych.",
                        size=utils.FS["caption"], color=utils.KOLOR_STATUS["critical"], expand=True),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, size=16, color=utils.KOLOR_STATUS["critical"]),
                ], spacing=6),
            ))

        return ft.Container(
            padding=utils.SPACING["lg"],
            **utils.powierzchnia(self._page, "karta", cien="md"),
            content=ft.Column(wiersze, spacing=utils.SPACING["sm"]),
        )

    # ================= KARTA WPISU =================

    def _karta_wpisu(self, w, wspolny_id):
        kolor_zrodla = utils.KOLORY_ZRODEL_PRZEBIEGU.get(w["zrodlo"], ft.Colors.ON_SURFACE_VARIANT)
        anomalia = w.get("anomalia")

        tresc = [
            ft.Row([
                ft.Text(str(w["data"]), weight="bold", size=16),
                ft.Text(utils.formatuj_dystans(w['przebieg'], 0, self.j), weight="bold", size=16,
                        color=ft.Colors.PRIMARY),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Row([
                utils.odznaka_zrodla_przebiegu(w["zrodlo"], w["etykieta_zrodla"], w.get("podzrodlo")),
                ft.Text(w["opis"], size=utils.FS["body"], color=ft.Colors.ON_SURFACE_VARIANT,
                        expand=True, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
            ], spacing=6),
        ]

        # Odcinek od poprzedniego wpisu — dopiero to zamienia listę liczb
        # w opowieść o tym, jak auto jeździło między zdarzeniami.
        if anomalia == "cofka":
            tresc.append(ft.Row([
                ft.Icon(ft.Icons.WARNING, size=13, color=utils.KOLOR_STATUS["critical"]),
                ft.Text(f"Licznik niższy o {utils.formatuj_dystans(abs(w['dystans']), 0, self.j)} niż "
                        f"w poprzednim wpisie — sprawdź datę albo przebieg",
                        size=12, color=utils.KOLOR_STATUS["critical"], expand=True),
            ], spacing=4))
        elif anomalia == "skok":
            tresc.append(ft.Row([
                ft.Icon(ft.Icons.WARNING, size=13, color=utils.KOLOR_STATUS["warning"]),
                ft.Text(f"{utils.formatuj_dystans(w['dystans'], 0, self.j)} w {utils.formatuj_dni(w['dni'])} "
                        f"({utils.formatuj_dystans(w['srednia_dzienna'], 0, self.j)}/dzień) — "
                        f"nietypowo dużo jak na to auto",
                        size=12, color=utils.KOLOR_STATUS["warning"], expand=True),
            ], spacing=4))
        elif w.get("dystans") is not None:
            czesci = [f"{utils.formatuj_dystans(w['dystans'], 0, self.j)} od poprzedniego"]
            if w.get("dni"):
                czesci.append(utils.formatuj_dni(w['dni']))
            if w.get("srednia_dzienna"):
                czesci.append(f"{utils.formatuj_dystans(w['srednia_dzienna'], 1, self.j)}/dzień")
            tresc.append(ft.Row([
                ft.Icon(ft.Icons.ARROW_UPWARD, size=13, color=ft.Colors.ON_SURFACE_VARIANT),
                ft.Text(" • ".join(czesci), size=12, color=ft.Colors.ON_SURFACE_VARIANT, expand=True),
            ], spacing=4))

        tabela_notatki = self.TABELE_NOTATKI.get(w["zrodlo"])
        if tabela_notatki:
            tresc.append(utils.podglad_notatki(
                self._page, w.get("notatka"), w.get("notatka_autor"), w.get("notatka_data"),
                f"Notatka • {w['etykieta_zrodla'].lower()}",
                on_edytuj=lambda tab=tabela_notatki, rid=w["id"]: utils.szybka_notatka(
                    self._page, tab, rid, lambda: utils.przejdz(self._page, "/przebieg"), "Notatka"
                ),
                pokaz_podpis=bool(wspolny_id),
            ))

        # Pasek po lewej niesie od razu dwie informacje: kolor źródła, a przy
        # nieścisłości — ostrzeżenie. Korzystamy z gotowej karta_listy (ta sama,
        # co w historii serwisu), żeby karta wyglądała identycznie jak wszędzie.
        kolor_paska = (utils.KOLOR_STATUS["critical"] if anomalia == "cofka"
                       else utils.KOLOR_STATUS["warning"] if anomalia == "skok" else kolor_zrodla)
        karta, kontener = utils.karta_listy(tresc, kolor_paska=kolor_paska, page=self._page)

        if w["edytowalny"]:
            # Tylko własne odczyty wchodzą w tryb zaznaczania — grupowe usuwanie
            # kasuje z odczyty_przebiegu, a tankowania nie wolno stąd ruszyć.
            self.karty_ref[w["id"]] = kontener
            self.podepnij_zdarzenia_grupowe(
                kontener, w["id"], lambda wpis=w: self._menu_wpisu(wpis), "odczyty_przebiegu")
        else:
            kontener.on_click = lambda e, wpis=w: self._menu_wpisu(wpis)

        if not hasattr(self, "_gesty"):
            self._gesty = utils.wolno_zmieniac(self.state.auto_id)  # podgląd: bez gestów
        karta = utils.gesty_karty(
            self._page, karta, widok=self,
            usun=(lambda oid=w["id"]: self._usun_odczyt_od_razu(oid)) if self._gesty and w["edytowalny"] else None,
            notatka=(lambda wpis=w: utils.szybka_notatka(
                self._page, self.TABELE_NOTATKI[wpis["zrodlo"]], wpis["id"],
                lambda: utils.przejdz(self._page, "/przebieg"), "Notatka")) if self._gesty and tabela_notatki else None,
        )

        tekst_szukaj = (f"{w['data']} {w['przebieg']} {w['etykieta_zrodla']} {w['opis']} "
                        f"{w.get('notatka') or ''}").lower()
        return {"karta": karta, "szukaj": tekst_szukaj, "data": w["data"]}

    def _usun_odczyt_od_razu(self, odczyt_id):
        wynik = db.usun_z_cofnieciem("odczyty_przebiegu", odczyt_id)
        utils.przejdz(self._page, "/przebieg")
        utils.pokaz_komunikat_cofnij(self._page, "Usunięto odczyt.", wynik)

    # ================= MENU =================

    def _menu_wpisu(self, w):
        odswiez = lambda: utils.przejdz(self._page, "/przebieg")
        pozycje = []

        if w["edytowalny"]:
            pozycje.append({"ikona": ft.Icons.EDIT, "tekst": "Edytuj odczyt",
                            "akcja": lambda: self._dialog_odczytu(w)})
        else:
            pozycje.append({
                "ikona": ft.Icons.OPEN_IN_NEW,
                "tekst": f"Otwórz wpis ({w['etykieta_zrodla'].lower()})",
                "czyta": True,
                "akcja": lambda: utils.przejdz(self._page, w["trasa"]),
            })

        if w["zrodlo"] in self.TABELE_NOTATKI:
            pozycje.append(utils.pozycja_menu_notatki(
                self._page, self.TABELE_NOTATKI[w["zrodlo"]], w["id"], w.get("notatka"), odswiez, "Notatka"))

        if w["edytowalny"]:
            def usun():
                utils.potwierdz(self._page, "Usunąć?", "Czy na pewno usunąć ten odczyt przebiegu?",
                                lambda: self._usun_odczyt_od_razu(w["id"]))

            pozycje.append({"ikona": ft.Icons.DELETE, "tekst": "Usuń odczyt",
                            "akcja": usun, "kolor": utils.KOLOR_STATUS["destructive"]})

        # O uprawnienie pytamy w tabeli ŹRÓDŁOWEJ wpisu (odczyt, tankowanie,
        # wizyta albo serwis) — lista miesza je ze sobą, a współautor może mieć
        # prawo do swojego tankowania i nie mieć do cudzego odczytu.
        pozycje = utils.odsiej_akcje(
            self.state.auto_id, pozycje, self.TABELE_ZRODEL[w["zrodlo"]], w["id"])
        podtytul = f"{w['data']} • {utils.formatuj_dystans(w['przebieg'], 0, self.j)}"
        utils.pokaz_menu_kontekstowe(self._page, f"{w['etykieta_zrodla']}: {podtytul}", pozycje)

    def potwierdz_grupowe_usuwanie(self, e):
        ile = len(self.zaznaczone_id)
        def wykonaj():
            wynik = db.usun_wiele_z_cofnieciem(self.tabela_cel, list(self.zaznaczone_id))
            self.zakoncz_zaznaczanie()
            utils.przejdz(self._page, "/przebieg")
            utils.pokaz_komunikat_cofnij(self._page, f"Usunięto {db.liczba_z_odmiana(ile, 'odczyt', 'odczyty', 'odczytów')}.", wynik)
        utils.potwierdz(self._page, "Usuwanie",
                        f"Czy na pewno usunąć {ile} zaznaczonych odczytów?", wykonaj)

    # ================= FORMULARZ ODCZYTU =================

    def _dialog_odczytu(self, odczyt=None):
        """Formularz odczytu licznika mieszka w utils — ten sam otwiera kafelek
        akcji na kokpicie (patrz utils.dialog_odczytu_przebiegu)."""
        utils.dialog_odczytu_przebiegu(
            self._page, self.state.auto_id, odczyt,
            po_zapisie=lambda: utils.przejdz(self._page, "/przebieg"),
        )
