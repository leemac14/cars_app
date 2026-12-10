"""Kokpit: kafelki wybrane przez użytkownika w siatce, tryb układania i skróty."""

import db
import flet as ft
import log
import sync
import utils
from datetime import datetime
from state import MIESIACE_NAZWY


# Ile miejsca potrzebuje kafelek kokpitu. Kiedyś była to jego NARYSOWANA
# szerokość w karuzeli; dziś budowniczy nadal deklarują nią swoje potrzeby,
# a siatka zamienia deklarację na rozmiar komórki (patrz _kokpit_siatka).
SZER_KAFLA = 160
# Powyżej tego progu kafelek dostaje w siatce dwie komórki zamiast jednej.
PROG_KAFLA_2X1 = SZER_KAFLA + 40

# Wysokość „iskry” (mini-wykresu) na kafelku. Jedna dla wszystkich, bo kafelki
# z iskrą stoją w siatce obok siebie — różnica dwóch pikseli robiła z równego
# rzędu schodki.
WYS_ISKRY = 30

# Dwa rozmiary kafelka w dwunastokolumnowej siatce ResponsiveRow: 1×1 i 2×1.
# Telefon dzieli wiersz na dwie komórki, tablet na trzy, szeroki ekran na cztery.
KOL_KAFLA_1X1 = {"xs": 6, "sm": 4, "md": 3}
KOL_KAFLA_2X1 = {"xs": 12, "sm": 8, "md": 6}


def upakuj_kafelki(kafelki, w_wierszu=2):
    """Kolejność siatki bez dziur (telefon: dwie komórki w wierszu): mały kafelek przed dużym
    zostawiłby lukę, więc dostaje sąsiada — najbliższy następny mały. Reszta w kolejności
    z Ustawień; tryb układania pokazuje kolejność zapisaną."""
    kolejka = [(k, 2 if k.col == KOL_KAFLA_2X1 else 1) for k in kafelki]
    wynik, zajete = [], 0
    while kolejka:
        kafel, szer = kolejka[0]
        if zajete and zajete + szer > w_wierszu:
            wolne = w_wierszu - zajete
            i = next((i for i, (_, s) in enumerate(kolejka) if s <= wolne), None)
            if i is None:
                zajete = 0  # luki nie ma czym wypełnić
                continue
            kafel, szer = kolejka.pop(i)
        else:
            kolejka.pop(0)
        wynik.append(kafel)
        zajete = (zajete + szer) % w_wierszu
    return wynik


class MiksinKokpitu:
    """Kokpit: kafelki wybrane przez użytkownika w siatce, tryb układania i skróty."""

    # ================= KOKPIT / DASHBOARD STARTOWY (siatka kafelków) =================
    def _buduj_kokpit(self):
        """Kokpit: siatka (ft.ResponsiveRow) kafelków wybranych w Ustawieniach
        (db.KOKPIT_WIDGETY / db.pobierz_widgety_kokpitu), w rozmiarach 1×1 i 2×1
        (_kokpit_siatka). Układ jest WŁASNOŚCIĄ POJAZDU; bez własnego — wspólny."""
        # Scena odliczania (dobiera ją MainView._nowa_scena_zakladki) — JEDNA na
        # przebudowę, żeby kafelki ruszyły i stanęły razem. Wyłączona oddaje kontrolki
        # od razu w stanie docelowym.
        scena = self._scena_zakladki or utils.ScenaWejscia(wlaczona=False)

        wlaczone = db.pobierz_widgety_kokpitu(self.state.auto_id)
        # buduj_kokpit_ekran pyta o to samo zaraz po nas — bez drugiego zapytania.
        self._kokpit_bez_kafelkow = not wlaczone
        if not wlaczone:
            return ft.Container()

        dzisiaj = datetime.now()
        # Waluta i jednostka dystansu RAZ na przebudowę (zmiana w Ustawieniach i tak
        # przebudowuje ekran). Iskry zostają w km — pokazują tylko kształt.
        waluta = utils.symbol_waluty()
        j = utils.jednostka_dystansu()

        def metryka(nazwa):
            """Dane kafelka z pamięci metryk (db/kokpit.py), do najbliższego zapisu.
            Słownik wypełnia _zawartosc_kokpitu przy KAŻDEJ przebudowie siatki (kafelek
            dołożony w trybie układania ma dane od razu)."""
            return self._metryki_kokpitu[nazwa]

        def idz_do_statystyk(podzakladka=0):
            def handler(e):
                self.state.stat_podzakladka = podzakladka
                # Analiza jest zakładką TEGO ekranu, więc przełączamy ją u siebie
                # — z takim samym przejściem, jak przy dotknięciu dolnego paska.
                self.przelacz_zakladke(3)
            return handler

        def idz_do_wykresu(klucz):
            """Kafelek z wykresem otwiera od razu swój ekran (/wykres/<klucz>), nie spis Analizy."""
            def handler(e):
                utils.przejdz(self._page, f"/wykres/{klucz}")
            return handler

        def idz_do_kosztow(podzakladka=0):
            """Numer zakładki zmienił się przy przebudowie nawigacji — kafelki
            kokpitu wołają teraz ekran po nazwie z rejestru, więc następna zmiana
            układu nie zostawi tu martwego odnośnika."""
            def handler(e):
                utils.otworz_ekran(self._page, self.state,
                                   "inne" if podzakladka else "paliwo", self.akcje_nawigacji,
                                   widok=self)
            return handler

        def styl_wartosci(**nadpisania):
            pola = dict(size=utils.FS["title"], weight="bold", max_lines=2,
                        overflow=ft.TextOverflow.ELLIPSIS)
            pola.update(nadpisania)
            return pola

        def tekst_wartosci(wartosc, **nadpisania):
            """Główna wartość kafelka w jednym stylu. `wartosc` bywa gotowym
            napisem („Brak danych”, nazwa terminu), a bywa kontrolką z animacji
            wejścia — kafelek przekazuje jedno i drugie dalej bez zaglądania
            do środka."""
            if isinstance(wartosc, ft.Control):
                return wartosc
            return ft.Text(wartosc, **styl_wartosci(**nadpisania))

        def liczba_kafelka(wartosc, formatuj, zastepnik="Brak danych", **nadpisania):
            """Liczba, która przy wejściu dolicza do swojej wartości. Brak
            liczby to `zastepnik` — kafelek bez danych nie ma czego animować
            i nie udaje, że ma zero."""
            if wartosc is None:
                return ft.Text(zastepnik, **styl_wartosci(**nadpisania))
            return scena.liczba(wartosc, formatuj, **styl_wartosci(**nadpisania))

        def kafel_wartosci(ikona, kolor_ikony, etykieta, wartosc, on_click):
            return ft.Container(
                width=SZER_KAFLA, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=on_click,
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ikona, size=15, color=kolor_ikony),
                        utils.etykieta(etykieta, expand=True),
                    ], spacing=6),
                    tekst_wartosci(wartosc),
                ], spacing=4),
            )

        def kafel_pusty(ikona, kolor_ikony, etykieta, wartosc, on_click):
            """Kafelek bez treści: przy włączonym chowaniu znika (None), inaczej wygląda
            jak dotąd. Chowanie WYŁĄCZNIE dla „nie dotyczy / nieustawione”; „Za mało
            danych” zostaje (zaprasza do wpisania)."""
            if self._chowaj_puste:
                return None
            return kafel_wartosci(ikona, kolor_ikony, etykieta, wartosc, on_click)

        def stopka_iskry(podpis, chip=None):
            """Dolny wiersz kafelka z iskrą: chip trendu z lewej, podpis z prawej —
            jeden układ dla wszystkich takich kafelków."""
            wiersz = [chip] if chip is not None else []
            wiersz.append(ft.Text(
                podpis, size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                max_lines=2, overflow=ft.TextOverflow.ELLIPSIS, expand=True,
                text_align=ft.TextAlign.END if chip is not None else ft.TextAlign.START,
            ))
            return ft.Row(wiersz, spacing=6)

        def kafel_z_iskra(ikona, kolor_ikony, etykieta, wartosc, seria, on_click,
                          wzrost_zly=True, podpis_stopki=None):
            """Kafelek liczbowy wzbogacony o mini-wykres i chip trendu — dokładnie
            ten sam układ, który sprawdził się przy „Śr. spalanie”. Przy mniej niż
            dwóch punktach nie ma czego rysować, więc wracamy do wersji „gołej”,
            zamiast udawać trend z jednego pomiaru."""
            iskra = utils.sparkline(seria, kolor_ikony, wysokosc=WYS_ISKRY)
            if iskra is None:
                return kafel_wartosci(ikona, kolor_ikony, etykieta, wartosc, on_click)

            pierwsza, ostatnia = seria[0], seria[-1]
            zmiana = ((ostatnia - pierwsza) / pierwsza * 100) if pierwsza > 0 else None

            stopka = stopka_iskry(
                podpis_stopki or f"{len(seria)} ost. {db.odmien(len(seria), 'pomiar', 'pomiary', 'pomiarów')}",
                chip=utils.znacznik_trendu(zmiana, wzrost_zly=wzrost_zly,
                                           rozmiar=utils.FS["caption"]),
            )

            return ft.Container(
                width=SZER_KAFLA + 60, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=on_click,
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ikona, size=15, color=kolor_ikony),
                        utils.etykieta(etykieta, expand=True),
                    ], spacing=6),
                    tekst_wartosci(wartosc),
                    iskra,
                    stopka,
                ], spacing=6),
            )

        def widget_koszt_miesiac():
            dane_mc = metryka("koszty_miesieczne")
            koszt_biezacy = dane_mc[-1][2] if dane_mc else 0.0
            dzien_dzisiaj = dzisiaj.day

            # W pierwszym tygodniu miesiąca nawet uczciwe porównanie dzień-do-dnia
            # jest zbyt szumiące (1 tankowanie 2. dnia potrafi dać "+900%") — nie
            # pokazujemy wtedy żadnej strzałki trendu, tylko neutralny stan.
            if dzien_dzisiaj < 7 or not dane_mc:
                zmiana_mc, bez_trendu = None, "Za wcześnie na trend"
            else:
                # Poprzedni miesiąc do TEGO SAMEGO dnia (z zabezpieczeniem na
                # 31 marca kontra luty) liczy metryka — patrz db/kokpit.py.
                koszt_poprzedni_do_dnia = metryka("koszt_poprzedniego_miesiaca") or 0.0

                # Liczenie i kolorowanie chipa oddane do utils.znacznik_trendu:
                # ten sam próg 5% i ta sama paleta, co na pozostałych kafelkach
                # z iskrą. Tutaj zostaje wyłącznie to, co jest tu wyjątkowe —
                # porównanie dzień-do-dnia z poprzednim miesiącem.
                if koszt_poprzedni_do_dnia > 0:
                    zmiana_mc = ((koszt_biezacy - koszt_poprzedni_do_dnia)
                                 / koszt_poprzedni_do_dnia) * 100
                    bez_trendu = None
                else:
                    zmiana_mc, bez_trendu = None, "Brak porównania"

            # Iskra z sum miesięcznych: sześć słupków z kafelka „Wydatki 6 mies.”
            # w formie linii, żeby kwota od razu miała tło historyczne.
            iskra_mc = utils.sparkline([s for _, _, s in dane_mc], ft.Colors.PRIMARY,
                                       wysokosc=WYS_ISKRY)

            zawartosc = [
                ft.Row([
                    ft.Icon(ft.Icons.ACCOUNT_BALANCE_WALLET, size=15, color=ft.Colors.PRIMARY),
                    utils.etykieta("Koszt w mies.", expand=True),
                ], spacing=6),
                liczba_kafelka(koszt_biezacy,
                               lambda v: f"{utils.formatuj_liczba(v)} {waluta}"),
            ]
            if iskra_mc is not None:
                zawartosc.append(iskra_mc)
            zawartosc.append(stopka_iskry(
                f"{len(dane_mc)} ost. mies." if iskra_mc is not None else "",
                chip=utils.znacznik_trendu(
                    zmiana_mc, wzrost_zly=True, rozmiar=utils.FS["caption"],
                    tekst_bez_trendu=bez_trendu, ikona_bez_trendu=ft.Icons.INFO_OUTLINE,
                ),
            ))

            return ft.Container(
                width=SZER_KAFLA + (60 if iskra_mc is not None else 0),
                padding=15,
                # Barwienie na PRIMARY robiło z tego kafelka najgłośniejszy na
                # kokpicie, nie mając nic do powiedzenia o stanie. Barwa zostaje
                # dla kafli, które naprawdę czegoś chcą.
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=idz_do_statystyk(0),
                content=ft.Column(zawartosc, spacing=6),
            )

        def widget_termin():
            powiadomienia = metryka("powiadomienia")
            if powiadomienia:
                p = powiadomienia[0]
                kolor_p = utils.KOLOR_STATUS["critical"] if p["status"] == "przeterminowane" else utils.KOLOR_STATUS["warning"]
                ikona_p = ft.Icons.WARNING if p["status"] == "przeterminowane" else ft.Icons.HOURGLASS_BOTTOM
                dodatek = f"  (+{len(powiadomienia) - 1})" if len(powiadomienia) > 1 else ""

                tresc = ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.EVENT, size=15, color=ft.Colors.PRIMARY),
                        utils.etykieta(f"Termin{dodatek}", expand=True),
                    ], spacing=6),
                    ft.Text(str(p["tytul"]), size=utils.FS["title"], weight="bold", max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Row([
                        ft.Icon(ikona_p, size=13, color=kolor_p),
                        ft.Text(p["opis"], size=utils.FS["caption"], color=kolor_p, expand=True,
                                max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                    ], spacing=4),
                ], spacing=4)
                # Polisa OC/AC z notatką „najlepsza oferta OC/AC”: jedna, ucięta
                # linia pod terminem. Pełne zdanie z datą zapisu stoi w panelu
                # powiadomień i na Karcie pojazdu — kafel ma tylko przypomnieć.
                if p.get("oferta"):
                    tresc.controls.append(ft.Text(
                        f"Oferta: {p['oferta']}", size=utils.FS["caption"],
                        color=ft.Colors.ON_SURFACE_VARIANT, max_lines=2,
                        overflow=ft.TextOverflow.ELLIPSIS))

                trasa_termin = p.get("trasa")
                on_klik = (lambda e, t=trasa_termin: utils.przejdz(self._page, t)) if trasa_termin \
                    else (lambda e: utils.pokaz_panel_powiadomien(self._page, self.state))
                stan_kafla = utils.stan_z_koloru(kolor_p)
            else:
                tresc = ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.EVENT_AVAILABLE, size=15, color=utils.KOLOR_STATUS["ok"]),
                        utils.etykieta("Termin", expand=True),
                    ], spacing=6),
                    ft.Text("Na czas", size=utils.FS["title"], weight="bold", color=utils.KOLOR_STATUS["ok"]),
                    ft.Text("Brak terminów", size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT),
                ], spacing=4)
                on_klik = None
                # „Na czas" barwione na zielono krzyczało tak samo głośno jak
                # termin po terminie. Brak powodu do działania nie jest powodem
                # do wyróżnienia — zieleń została w ikonie i w napisie.
                stan_kafla = None

            return ft.Container(
                width=SZER_KAFLA, padding=15,
                **utils.powierzchnia(self._page, "kafel", stan=stan_kafla),
                ink=on_klik is not None, on_click=on_klik,
                content=tresc,
            )

        def widget_ile_zostalo():
            """Trzy najbliższe odliczania z paskami i skrót do „Ile zostało do…”.
            Kafelek „Termin” mówi o tym, co już weszło w próg powiadomienia; ten —
            o tym, co przyjdzie, zanim cokolwiek zacznie przypominać."""
            pozycje = metryka("odliczania")

            def otworz(e):
                utils.przejdz(self._page, "/ile-zostalo")

            if not pozycje:
                return kafel_pusty(
                    ft.Icons.HOURGLASS_BOTTOM, ft.Colors.BLUE_GREY_700, "Ile zostało do…",
                    "Brak terminów", otworz,
                )
            widoczne = pozycje[:3]
            dodatek = f"  (+{len(pozycje) - len(widoczne)})" if len(pozycje) > len(widoczne) else ""
            stan_kafla = {"po_terminie": "critical", "blisko": "warning"}.get(pozycje[0]["status"])
            return ft.Container(
                width=SZER_KAFLA + 100, padding=15,
                **utils.powierzchnia(self._page, "kafel", stan=stan_kafla),
                ink=True, on_click=otworz,
                tooltip="Wszystkie odliczania: dokumenty, gwarancje, podzespoły i okrągły przebieg",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.HOURGLASS_BOTTOM, size=15, color=ft.Colors.PRIMARY),
                        utils.etykieta(f"Ile zostało do…{dodatek}", expand=True),
                    ], spacing=6),
                ] + [utils.wiersz_odliczania_kafla(self._page, p, j, scena=scena) for p in widoczne],
                    spacing=6),
            )

        def widget_przede_mna():
            """Najbliższy miesiąc osi przyszłości: ile to będzie kosztować, ile
            pozycji (z zaległymi) i trzy najbliższe. „Ile zostało do…” mówi, ile
            zostało do każdej rzeczy z osobna — ten kafelek, co po kolei wypada
            w kalendarzu."""
            os_dane = metryka("przede_mna")
            pozycje = os_dane["pozycje"]
            podsumowanie = os_dane["podsumowanie"]

            def otworz(e):
                utils.przejdz(self._page, "/co-przede-mna")

            if not pozycje and not podsumowanie["razem"]:
                return kafel_pusty(
                    ft.Icons.EVENT_NOTE, ft.Colors.BLUE_GREY_700, "Co przede mną",
                    "Nic w najbliższym miesiącu", otworz,
                )
            if podsumowanie["zalegle"]:
                stan_kafla = "critical"
            elif any(p["status"] == "blisko" for p in pozycje):
                stan_kafla = "warning"
            else:
                stan_kafla = None
            # Same terminy bez żadnej kwoty: „0 zł” mówiłoby „nic nie zapłacisz”,
            # a polisa ma swoją cenę — tylko jeszcze jej nie znamy.
            if podsumowanie["razem"] > 0:
                wartosc = utils.razem_osi(podsumowanie)
                opis, kolor_opisu = utils.liczba_pozycji_osi(podsumowanie), (
                    utils.KOLOR_STATUS["critical"] if podsumowanie["zalegle"] else ft.Colors.ON_SURFACE_VARIANT)
            else:
                wartosc = utils.liczba_pozycji_osi(podsumowanie)
                opis, kolor_opisu = "bez kwot do zsumowania", ft.Colors.ON_SURFACE_VARIANT
            return ft.Container(
                width=SZER_KAFLA + 100, padding=15,
                **utils.powierzchnia(self._page, "kafel", stan=stan_kafla),
                ink=True, on_click=otworz,
                tooltip="Terminy, raty, wymiany i prognoza wydatków na najbliższy miesiąc",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.EVENT_NOTE, size=15, color=ft.Colors.PRIMARY),
                        utils.etykieta(f"Co przede mną · {utils.formatuj_dni(os_dane['dni'])}", expand=True),
                    ], spacing=6),
                    tekst_wartosci(wartosc),
                    ft.Text(opis, size=utils.FS["caption"], color=kolor_opisu),
                ] + [utils.wiersz_osi_kafla(p, j) for p in pozycje[:3]], spacing=4),
            )

        def widget_wykres():
            dane_mc = metryka("koszty_miesieczne")
            maks_mc = max((s for _, _, s in dane_mc), default=0)
            dzis = datetime.now()
            slupki = []
            for rok, mies, suma in dane_mc:
                wysokosc = max(4, int((suma / maks_mc) * 60)) if maks_mc > 0 else 4
                biezacy = (rok == dzis.year and mies == dzis.month)
                slupki.append(
                    ft.Column([
                        # Słupek wyrasta od dołu przy wejściu na kokpit. Wysokość
                        # to jedyna właściwość z tej czwórki, którą Flet potrafi
                        # animować SAM (Container.animate) — więc tu klatek nie
                        # liczy Python, tylko Flutter.
                        scena.wysokosc(ft.Container(
                            width=20, height=wysokosc, border_radius=5,
                            bgcolor=ft.Colors.PRIMARY if biezacy else ft.Colors.with_opacity(0.35, ft.Colors.PRIMARY),
                            tooltip=f"{MIESIACE_NAZWY[mies - 1]} {rok}: {utils.formatuj_liczba(suma)} {waluta}",
                            animate=ft.Animation(300, ft.AnimationCurve.EASE_OUT),
                        ), wysokosc, od=4),
                        ft.Text(f"{mies:02d}", size=10, weight="bold" if biezacy else "normal",
                                color=ft.Colors.PRIMARY if biezacy else ft.Colors.ON_SURFACE_VARIANT),
                    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4)
                )

            return ft.Container(
                width=SZER_KAFLA + 100, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=idz_do_wykresu("wydatki"),
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.BAR_CHART, size=15, color=ft.Colors.PRIMARY),
                        ft.Text("Wydatki 6 mies.", size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT),
                    ], spacing=6),
                    ft.Row(slupki, alignment=ft.MainAxisAlignment.SPACE_EVENLY, vertical_alignment=ft.CrossAxisAlignment.END),
                ], spacing=10),
            )

        def widget_skumulowany():
            """Suma narastająca jednym rzutem oka — bez chipa trendu (krzywa rośnie
            ZAWSZE); stopka mówi, od kiedy liczy się rachunek i ile wychodzi na dzień."""
            dane_skumulowane = metryka("skumulowany") or {}
            iskra = utils.sparkline(dane_skumulowane.get("iskra") or [],
                                    ft.Colors.PRIMARY, wysokosc=WYS_ISKRY)
            if iskra is None:
                return kafel_wartosci(
                    ft.Icons.STACKED_LINE_CHART, ft.Colors.PRIMARY, "Koszt skumulowany",
                    "Za mało danych", idz_do_wykresu("skumulowany"),
                )

            stopka = []
            if dane_skumulowane.get("start"):
                stopka.append(("od zakupu " if dane_skumulowane.get("czy_od_zakupu") else "od ")
                              + dane_skumulowane["start"].strftime("%m.%Y"))
            if dane_skumulowane.get("koszt_dzien"):
                stopka.append(f"{utils.formatuj_liczba(dane_skumulowane['koszt_dzien'])} "
                              f"{waluta}/dzień")

            return ft.Container(
                width=SZER_KAFLA + 60, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=idz_do_wykresu("skumulowany"),
                tooltip="Suma wszystkiego, co to auto kosztowało — dotknij, aby zobaczyć krzywą",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.STACKED_LINE_CHART, size=15, color=ft.Colors.PRIMARY),
                        utils.etykieta("Koszt skumulowany", expand=True),
                    ], spacing=6),
                    tekst_wartosci(liczba_kafelka(
                        dane_skumulowane.get("suma") or None,
                        lambda v: f"{utils.formatuj_liczba(v, 0)} {waluta}",
                    )),
                    iskra,
                    stopka_iskry(" · ".join(stopka)),
                ], spacing=6),
            )

        def widget_koszt_1000km():
            """Cena jazdy w oknie kroczącym — ta liczba mówi „sprzedaj”.

            Chip trendu bierze zmianę ROK DO ROKU, a nie początek kontra koniec
            iskry: przy dziesięcioletniej historii ta druga porównywałaby dzisiaj
            z czasami, których nikt już nie pamięta."""
            dane_1000km = utils.krzywa_1000_w_jednostce(metryka("koszt_1000km"), j) or {}
            iskra = utils.sparkline(dane_1000km.get("iskra") or [], ft.Colors.PRIMARY,
                                    wysokosc=WYS_ISKRY)
            if iskra is None or not dane_1000km.get("biezacy"):
                return kafel_wartosci(
                    ft.Icons.AUTO_GRAPH, ft.Colors.BLUE_GREY_700, f"Koszt / 1000 {j}",
                    "Za mało danych", idz_do_wykresu("koszt1000"),
                )

            stopka_tekst = f"okno {dane_1000km['okno']} mies."
            srednia = dane_1000km.get("srednia_zyciowa")
            if srednia:
                stopka_tekst += (f" • średnio {utils.formatuj_liczba(srednia, 0)} "
                                 f"{waluta}")
            chip_rdr = (utils.znacznik_trendu(dane_1000km["zmiana_rdr"], wzrost_zly=True,
                                              rozmiar=utils.FS["caption"])
                        if dane_1000km.get("zmiana_rdr") is not None else None)

            return ft.Container(
                width=SZER_KAFLA + 60, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=idz_do_wykresu("koszt1000"),
                tooltip="Cena jazdy w oknie kroczącym — dotknij, aby zobaczyć krzywą",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.AUTO_GRAPH, size=15, color=ft.Colors.PRIMARY),
                        utils.etykieta(f"Koszt / 1000 {j}", expand=True),
                    ], spacing=6),
                    tekst_wartosci(liczba_kafelka(
                        dane_1000km.get("biezacy"),
                        lambda v: f"{utils.formatuj_liczba(v, 0)} {waluta}",
                    )),
                    iskra,
                    stopka_iskry(stopka_tekst, chip=chip_rdr),
                ], spacing=6),
            )

        def widget_koszt_km():
            koszt_km = metryka("porownanie").get("koszt_km")
            seria_koszt_km = metryka("seria_kosztu_km")
            wartosc = liczba_kafelka(
                db.na_jednostke_dystansu(koszt_km, j) if koszt_km else None,
                lambda v: f"{utils.formatuj_liczba(v, 2)} {waluta}/{j}",
            )
            # Liczba jest z całego życia auta, iskra pokazuje ostatnie miesiące —
            # dopiero razem widać, czy jazda ostatnio drożeje, czy tanieje.
            return kafel_z_iskra(
                ft.Icons.ADD_ROAD, ft.Colors.PURPLE_700, f"Koszt / {j}", wartosc,
                [v for _, _, v in seria_koszt_km], idz_do_wykresu("koszt1000"),
                wzrost_zly=True, podpis_stopki=f"{len(seria_koszt_km)} ost. mies.",
            )

        def widget_spalanie():
            # Przy hybrydzie plug-in strona PALIWOWA, przy elektryku — prądowa
            # (patrz db/kokpit.py); pełne rozbicie jest w Statystykach.
            dane_spalania = metryka("spalanie")
            czy_prad_kokpit = dane_spalania["rodzaj"] == db.ENERGIA_PRAD
            wartosci_serii = [w for _, w in dane_spalania["seria"]]
            # Średnia z odcinków TEGO źródła (litry przez kilometry), a nie ogólna z porównania —
            # przy plug-inie tamta mieszała oba światy.
            spalanie = dane_spalania.get("srednia") if wartosci_serii else metryka("porownanie").get("spalanie")
            # Odliczamy liczbę JUŻ przeliczoną na jednostkę z Ustawień. Przy km/l
            # i mpg mniejsze zużycie znaczy WIĘKSZĄ liczbę, więc animowanie
            # l/100km jechałoby na ekranie w drugą stronę, a start od zera byłby
            # dzieleniem przez zero (patrz db.przelicz_zuzycie).
            zuzycie, jednostka_zuzycia = db.przelicz_zuzycie(spalanie, czy_prad_kokpit)
            wartosc = liczba_kafelka(
                zuzycie,
                lambda v: f"{utils.formatuj_liczba(v, 1)} {jednostka_zuzycia}",
                zastepnik="Za mało danych",
            )
            etykieta = "Śr. zużycie" if czy_prad_kokpit else "Śr. spalanie"
            return kafel_z_iskra(
                ft.Icons.EV_STATION if czy_prad_kokpit else ft.Icons.LOCAL_GAS_STATION,
                ft.Colors.TEAL_700, etykieta, wartosc,
                wartosci_serii, idz_do_kosztow(0),
                wzrost_zly=True, podpis_stopki=f"{len(wartosci_serii)} ost. {db.odmien(len(wartosci_serii), 'odcinek', 'odcinki', 'odcinków')}",
            )

        def widget_zasieg_ev():
            """Katalogowy zasięg jest z broszury, ten liczymy z Twojego
            rzeczywistego zużycia — i to on mówi, czy dojedziesz."""
            zasieg = metryka("zasieg_ev")
            if not zasieg or not zasieg["szacowany"]:
                # W aucie spalinowym ten kafelek nie będzie miał danych NIGDY.
                if self._chowaj_puste:
                    return None
                wartosc, stopka = "Brak danych", "Uzupełnij baterię i naładuj do pełna"
            else:
                wartosc = liczba_kafelka(db.dystans_z_km(zasieg["szacowany"], j),
                                         lambda v: f"{utils.formatuj_liczba(v, 0)} {j}")
                if zasieg["procent_deklarowanego"]:
                    stopka = f"{utils.formatuj_liczba(zasieg['procent_deklarowanego'], 0)}% katalogowego"
                elif zasieg["pojemnosc"]:
                    stopka = f"z {utils.formatuj_liczba(zasieg['pojemnosc'], 0)} kWh"
                else:
                    stopka = "z Twojego zużycia"
            # Własny kafelek zamiast kafel_wartosci, bo potrzebna jest trzecia
            # linijka: „ile procent katalogowego” to sedno tej liczby.
            return ft.Container(
                width=SZER_KAFLA, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=idz_do_statystyk(0),
                tooltip="Realny zasięg policzony z Twojego zużycia",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.BATTERY_CHARGING_FULL, size=15, color=ft.Colors.GREEN_700),  # paleta: tożsamość — akcent kafla
                        utils.etykieta("Zasięg EV", expand=True),
                    ], spacing=6),
                    tekst_wartosci(wartosc),
                    ft.Text(stopka, size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=4),
            )

        def widget_przebieg_dzienny():
            sredni = metryka("sredni_przebieg")
            wartosc = liczba_kafelka(db.dystans_z_km(sredni, j) if sredni else None,
                                     lambda v: f"{utils.formatuj_liczba(v, 1)} {j}/dzień")
            wartosci_serii = [w for _, w in metryka("seria_przebiegu")]
            # Więcej kilometrów to nie „gorzej” — stąd wzrost_zly=False, inaczej
            # aktywniejszy miesiąc dostawałby czerwoną strzałkę jak rosnący koszt.
            return kafel_z_iskra(
                ft.Icons.TIMELAPSE, ft.Colors.BLUE_GREY_700, "Śr. dzienny", wartosc,
                wartosci_serii, lambda e: utils.przejdz(self._page, "/przebieg"),
                wzrost_zly=False, podpis_stopki=f"{len(wartosci_serii)} ost. {db.odmien(len(wartosci_serii), 'odcinek', 'odcinki', 'odcinków')}",
            )

        def widget_ostatnia_aktywnosc():
            zdarzenia = metryka("ostatnia_aktywnosc")
            if not zdarzenia:
                # Pusty Container zajmował niewidoczną komórkę siatki i spychał następny
                # kafelek na prawą połowę. Brak zdarzeń jest chwilowy, więc kafelek zostaje.
                return kafel_wartosci(ft.Icons.HISTORY, ft.Colors.BLUE_GREY_700, "Ostatnia aktywność",
                                      "Bez zmian", lambda e: utils.przejdz(self._page, "/timeline"))

            wiersze = []
            for opis, kto, kiedy_tekst, _, ikona, trasa in zdarzenia:
                wiersze.append(
                    ft.Row([
                        ft.Icon(utils.ikona_z_mapy(utils.IKONY_AKTYWNOSCI, ikona), size=15,
                                color=ft.Colors.ON_SURFACE_VARIANT),
                        ft.Column([
                            ft.Text(opis, size=11, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                            ft.Text(f"{kto} • {kiedy_tekst}", size=10, color=ft.Colors.ON_SURFACE_VARIANT, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                        ], spacing=0, expand=True, tight=True),
                    ], spacing=6)
                )

            return ft.Container(
                width=SZER_KAFLA + 90, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=lambda e: utils.przejdz(self._page, "/timeline"),
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.HISTORY, size=15, color=ft.Colors.PRIMARY),
                        ft.Text("Ostatnia aktywność", size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT),
                    ], spacing=6),
                    ft.Column(wiersze, spacing=6),
                ], spacing=10),
            )

        def widget_kondycja():
            kondycja = metryka("kondycja")
            kolor_kond, _, etykieta_kond = utils.wskaznik_kondycji(kondycja)
            kolor_gauge = utils.kolor_kondycji_plynny(kondycja)

            # Zamiast samego „82/100”: pierścień wypełniony proporcjonalnie do
            # wyniku i płynnie barwiony od czerwieni do zieleni. Ocena jest wtedy
            # czytelna z odległości, bez czytania liczby — a liczba i tak zostaje
            # w środku dla tych, którzy chcą dokładną wartość.
            return ft.Container(
                width=SZER_KAFLA, padding=15,
                **utils.powierzchnia(self._page, "kafel", stan=utils.stan_z_koloru(kolor_kond)),
                # Klik prowadzi teraz do ROZPISKI, a nie do magazynu: sam wynik
                # nie mówi, co go obniżyło, i to jest pierwsze pytanie po jego
                # zobaczeniu.
                ink=True, on_click=lambda e: utils.pokaz_panel_kondycji(self._page, self.state),
                tooltip=f"Kondycja pojazdu: {etykieta_kond} — dotknij, aby zobaczyć rozpiskę",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.MONITOR_HEART, size=15, color=kolor_gauge),
                        utils.etykieta("Kondycja", expand=True),
                    ], spacing=6),
                    ft.Row([utils.gauge_kondycji(kondycja, rozmiar=76, grubosc=8, scena=scena)],
                           alignment=ft.MainAxisAlignment.CENTER),
                    ft.Text(etykieta_kond, size=utils.FS["caption"], color=kolor_gauge,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS,
                            text_align=ft.TextAlign.CENTER),
                ], spacing=8, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            )

        def widget_obserwacja():
            """Najważniejsze spostrzeżenie o pojeździe — jedno zdanie zamiast
            kolejnej liczby. Kokpit ma ograniczoną uwagę, więc bierzemy tylko
            pozycję z najwyższą wagą; pełna lista jest w Analiza → Obserwacje."""
            obserwacje = metryka("obserwacja")
            if not obserwacje:
                return kafel_wartosci(
                    ft.Icons.INSIGHTS, ft.Colors.BLUE_GREY_700, "Obserwacja",
                    "Brak sygnałów", idz_do_statystyk(3),
                )
            o = obserwacje[0]
            kolor = utils.KOLORY_TONU.get(o["ton"], ft.Colors.BLUE_GREY_700)
            stan_obs = utils.stan_z_koloru(kolor)
            plaszczyzna = utils.powierzchnia(self._page, "kafel", stan=stan_obs)
            # Obserwacja w stanie jest już zabarwiona — pasek po lewej powtarzałby
            # to samo trzeci raz (po tytule i po tle). Obserwacja spokojna paska
            # potrzebuje, bo inaczej nie ma po czym jej poznać.
            if stan_obs is None:
                plaszczyzna["border"] = ft.Border.only(left=ft.BorderSide(3, kolor))
            return ft.Container(
                width=SZER_KAFLA + 80, padding=15,
                **plaszczyzna,
                ink=True, on_click=idz_do_statystyk(3),
                tooltip=o["tekst"],
                content=ft.Column([
                    ft.Row([
                        ft.Icon(utils.ikona_z_mapy(utils.IKONY_OBSERWACJI, o["ikona"], ft.Icons.INSIGHTS),
                                size=15, color=kolor),
                        ft.Text(o["tytul"], size=utils.FS["caption"], color=kolor,
                                expand=True, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                    ], spacing=6),
                    ft.Text(o["tekst"], size=utils.FS["body"], color=ft.Colors.ON_SURFACE,
                            max_lines=4, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=6),
            )

        def widget_budzet():
            """Pasek najbardziej zagrożonego limitu. stan_budzetow sortuje po
            pilności, więc pierwszy element to dokładnie ten, o którym trzeba
            wiedzieć — wszystkie paski naraz byłyby w kokpicie ścianą tekstu."""
            stany = metryka("budzety")
            if not stany:
                return kafel_pusty(
                    ft.Icons.SAVINGS, ft.Colors.BLUE_GREY_700, "Budżet",
                    "Nie ustawiono", lambda e: utils.przejdz(self._page, "/budzet"),
                )
            stan = stany[0]
            stan_budzetu = {"przekroczony": "critical", "uwaga": "warning"}.get(stan.get("status"))
            return ft.Container(
                width=SZER_KAFLA + 80, padding=15,
                **utils.powierzchnia(self._page, "kafel", stan=stan_budzetu),
                ink=True, on_click=lambda e: utils.przejdz(self._page, "/budzet"),
                tooltip=f"Budżet: {stan['etykieta_okresu'].lower()} — dotknij, aby zmienić limity",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.SAVINGS, size=15, color=ft.Colors.PRIMARY),
                        ft.Text(f"Budżet • {stan['etykieta_okresu'].lower()}", size=utils.FS["caption"],
                                color=ft.Colors.ON_SURFACE_VARIANT, expand=True,
                                max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                    ], spacing=6),
                    utils.pasek_budzetu(self._page, stan, scena=scena),
                ], spacing=8),
            )

        def widget_zasieg_bak():
            dane = metryka("zasieg_bak")
            if not dane:
                return kafel_pusty(
                    ft.Icons.LOCAL_GAS_STATION, ft.Colors.BLUE_GREY_700, "Zasięg na baku",
                    "Podaj pojemność", lambda e: utils.przejdz(self._page, f"/auto/edytuj/{self.state.auto_id}"),
                )
            return ft.Container(
                width=SZER_KAFLA + 80, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=idz_do_statystyk(3),
                tooltip="Szacunek z licznika i Twojego zużycia — nie z czujnika w aucie",
                content=utils.wskaznik_baku(self._page, dane, kompaktowy=True, scena=scena),
            )

        def widget_prognoza_rok():
            prognoza = metryka("prognoza")
            if not prognoza:
                return kafel_wartosci(
                    ft.Icons.QUERY_STATS, ft.Colors.BLUE_GREY_700, "Prognoza roczna",
                    "Za mało danych", idz_do_statystyk(3),
                )
            wartosc = liczba_kafelka(
                prognoza["prognoza_calego_roku"],
                lambda v: f"{utils.formatuj_liczba(v, 0)} {waluta}",
            )
            stopka = (f"do końca roku jeszcze "
                      f"{utils.formatuj_liczba(prognoza['prognoza_do_konca'], 0)} {waluta}")
            return ft.Container(
                width=SZER_KAFLA + 60, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=lambda e: utils.przejdz(self._page, "/rok"),
                tooltip=f"Ekstrapolacja ze średniej z {prognoza['miesiecy_bazowych']} pełnych miesięcy",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.QUERY_STATS, size=15, color=ft.Colors.DEEP_PURPLE_700),
                        ft.Text(f"Prognoza {prognoza['rok']}", size=utils.FS["caption"],
                                color=ft.Colors.ON_SURFACE_VARIANT, expand=True),
                    ], spacing=6),
                    tekst_wartosci(wartosc),
                    ft.Text(stopka, size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=4),
            )

        def widget_opony():
            """Co stoi na aucie i kiedy zmiana. Dotąd tę informację trzymał
            wyłącznie ekran Magazynu, więc przez pół roku nikt do niej nie
            zaglądał — a to jedyna rzecz w aucie, która zmienia się w kalendarzu
            i której zaniedbanie widać od razu na hamowaniu."""
            def idz_do_opon(e):
                # Magazyn ma dwie podzakładki — kafelek ma otwierać TĘ z oponami,
                # a nie tę, którą użytkownik oglądał ostatnio.
                self.state.magazyn_zakladka = 0
                utils.przejdz(self._page, "/magazyn")

            opony = metryka("opony")
            if not opony:
                return kafel_pusty(
                    ft.Icons.TIRE_REPAIR, ft.Colors.BLUE_GREY_700, "Opony",
                    "Brak zestawów", idz_do_opon,
                )
            stan = opony["stan"]

            sezon = stan["sezon"]
            kolor_sezonu = utils.KOLORY_SEZONU_OPON.get(sezon or "", ft.Colors.BLUE_GREY_700)
            ikona_sezonu = utils.IKONY_SEZONU_OPON.get(sezon or "", ft.Icons.TIRE_REPAIR)

            # Termin bierzemy z przypomnienia typu „opony”, jeśli takie istnieje —
            # to ono jest w tej aplikacji źródłem prawdy o dacie zmiany.
            terminy = opony["terminy"]
            stopka = None
            if terminy:
                _, tekst_terminu = utils.kolor_i_tekst_terminu(terminy[0][4])
                stopka = f"Zmiana: {tekst_terminu or terminy[0][4]}"
            elif stan["docelowy_sezon"]:
                stopka = f"Następne: {stan['docelowy_sezon'].lower()}"

            # Komplet na aucie z db/opony.py: bieżnik ostatniego pomiaru z progiem sezonu (zimowe od
            # 4 mm), wiek z DOT i prognoza — kafel podnosi się najgorszym z nich.
            komplet = (opony.get("zamontowane") or [None])[0]
            bieznik = komplet["bieznik"] if komplet else stan["bieznik"]
            stan_opon = utils.stan_kompletu(komplet) if komplet else None
            if bieznik is not None:
                status = (komplet["status_bieznika"] if komplet
                          else db.status_bieznika(bieznik, sezon))
                kolor_bieznika = utils.kolor_bieznika(status)
                wiersz_bieznika = ft.Row([
                    ft.Icon(ft.Icons.STRAIGHTEN, size=13, color=kolor_bieznika),
                    ft.Text(f"bieżnik {db.tekst_bieznika(bieznik)}", size=utils.FS["caption"],
                            color=kolor_bieznika, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS, expand=True),
                ], spacing=4)
            else:
                wiersz_bieznika = ft.Text("bieżnik niezmierzony", size=utils.FS["caption"],
                                          color=ft.Colors.ON_SURFACE_VARIANT, max_lines=2,
                                          overflow=ft.TextOverflow.ELLIPSIS)
            # Wiek i ile sezonów zostało do progu wymiany — jedna linijka, kolor wieku, gdy ostrzega.
            wiersz_stanu = None
            if komplet:
                prognoza = komplet["prognoza"]
                czesci = [db.tekst_wieku(komplet["wiek"])]
                if prognoza and prognoza["zostalo_km"]:
                    czesci.append(db.tekst_sezonow(prognoza["sezonow"]) or
                                  f"ok. {utils.formatuj_dystans(db.zaokraglij_km_prognozy(prognoza['zostalo_km']), 0)} do "
                                  f"{db.tekst_bieznika(prognoza['cel_mm'])}")
                czesci = [c for c in czesci if c]
                if czesci:
                    wiersz_stanu = ft.Text(" · ".join(czesci), size=utils.FS["caption"],
                                           color=utils.kolor_wieku(komplet["wiek"]) or ft.Colors.ON_SURFACE_VARIANT,
                                           max_lines=2, overflow=ft.TextOverflow.ELLIPSIS)

            tresc = [
                ft.Row([
                    ft.Icon(ft.Icons.TIRE_REPAIR, size=15, color=kolor_sezonu),
                    utils.etykieta("Opony", expand=True),
                ], spacing=6),
                ft.Row([
                    ft.Icon(ikona_sezonu, size=17, color=kolor_sezonu),
                    ft.Text(sezon or "Nic nie zamontowane", size=utils.FS["title"], weight="bold",
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS, expand=True),
                ], spacing=6),
                wiersz_bieznika,
            ]
            if wiersz_stanu is not None:
                tresc.append(wiersz_stanu)
            if stopka:
                tresc.append(ft.Text(stopka, size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                                     max_lines=2, overflow=ft.TextOverflow.ELLIPSIS))

            return ft.Container(
                width=SZER_KAFLA + 40, padding=15,
                **utils.powierzchnia(self._page, "kafel", stan=stan_opon),
                ink=True, on_click=idz_do_opon,
                tooltip="Zamontowany zestaw, jego bieżnik, wiek i najbliższa sezonowa zmiana",
                content=ft.Column(tresc, spacing=4),
            )

        def widget_checklist():
            """Postęp listy przedwyjazdowej. Kafelek ma sens dokładnie wtedy,
            kiedy lista jest ZACZĘTA, ale nie skończona — dlatego podsumowanie
            wybiera właśnie taką (patrz db.podsumowanie_checklist)."""
            stan = metryka("checklista")
            if not stan:
                return kafel_pusty(
                    ft.Icons.FACT_CHECK, ft.Colors.BLUE_GREY_700, "Checklista",
                    "Brak listy", lambda e: utils.przejdz(self._page, "/do-zrobienia"),
                )

            kolor = utils.KOLOR_STATUS["ok"] if stan["gotowa"] else ft.Colors.PRIMARY
            stopka = ("wszystko sprawdzone" if stan["gotowa"]
                      else f"zostało {stan['razem'] - stan['zrobione']} do sprawdzenia")

            def otworz(e):
                self.state.do_zrobienia_podzakladka = 1
                utils.przejdz(self._page, "/do-zrobienia")

            return ft.Container(
                width=SZER_KAFLA + 40, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=otworz,
                tooltip=stan["nazwa"],
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.FACT_CHECK, size=15, color=kolor),
                        ft.Text("Przed trasą", size=utils.FS["caption"],
                                color=ft.Colors.ON_SURFACE_VARIANT, expand=True),
                    ], spacing=6),
                    liczba_kafelka(stan["zrobione"],
                                   lambda v: f"{utils.formatuj_liczba(v, 0)} / {stan['razem']}"),
                    scena.wskaznik(ft.ProgressBar(
                        value=(stan["zrobione"] / stan["razem"]) if stan["razem"] else 0,
                        color=kolor, bgcolor=utils.tlo_toru(self._page),
                        height=6, border_radius=3,
                    )),
                    ft.Text(stopka, size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=6),
            )

        def widget_oplaty_drogowe():
            """Winiety, przejazdy i mandaty od początku roku. Osobno od reszty
            „innych kosztów”, bo ta pozycja rośnie z KILOMETRAMI, a nie z wiekiem
            auta — i tylko wtedy da się zauważyć, że tanie paliwo na trasie
            zjadła bramka."""
            stan = metryka("oplaty_drogowe")
            # Zero wpisów to nie „0 zł opłat”, tylko auto, które takich kosztów
            # nie prowadzi — kwota zero nie jest tu informacją.
            if self._chowaj_puste and not stan["liczba"]:
                return None
            wartosc = liczba_kafelka(
                stan["suma"],
                lambda v: f"{utils.formatuj_liczba(v, 0)} {waluta}",
            )
            stopka = (f"{db.liczba_z_odmiana(stan['liczba'], 'wpis', 'wpisy', 'wpisów')} w {dzisiaj.year}" if stan["liczba"]
                      else f"brak wpisów w {dzisiaj.year}")
            return ft.Container(
                width=SZER_KAFLA + 20, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=idz_do_kosztow(1),
                tooltip="Suma kategorii „Mandaty i opłaty drogowe” od początku roku",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.TOLL, size=15, color=ft.Colors.DEEP_ORANGE_700),  # paleta: tożsamość — akcent kafla
                        ft.Text("Opłaty drogowe", size=utils.FS["caption"],
                                color=ft.Colors.ON_SURFACE_VARIANT, expand=True),
                    ], spacing=6),
                    tekst_wartosci(wartosc),
                    ft.Text(stopka, size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=4),
            )

        def widget_awarie():
            """Awarie kontra eksploatacja (db.sygnal_awarii): udział awarii w koszcie serwisu
            z 12 miesięcy z paskiem, w stopce ostatnia awaria albo ostrzeżenie, gdy udział
            rośnie lub odstępy się skracają. Auto bez żadnej naprawy — „nie dotyczy”."""
            stan = metryka("awarie")
            rok = stan["rok"]
            ikona = utils.IKONY_KOKPITU["awarie"]
            na_klik = idz_do_wykresu("awarie")
            if not rok["razem"] and not rok["naprawy"]:
                if not stan["napraw_razem"]:
                    return kafel_pusty(ikona, ft.Colors.BLUE_GREY_700, "Awarie", "Bez napraw", na_klik)
                return kafel_wartosci(ikona, utils.KOLOR_STATUS["ok"], "Awarie", "Bez napraw w roku", na_klik)
            if rok["udzial_awarii"] is None or rok["rodzaje"][None]["kwota"] > rok["razem"] / 2:
                return kafel_wartosci(ikona, utils.KOLOR_STATUS["warning"], "Awarie", "Oznacz naprawy", na_klik)

            ostrzezenie = stan["rosnie"] or stan["skracaja_sie"]
            kolor = utils.KOLOR_STATUS["warning"] if ostrzezenie else ft.Colors.PRIMARY
            if stan["rosnie"]:
                stopka = f"rok wcześniej {utils.formatuj_liczba(stan['wczesniej'], 0)}%"
            elif stan["skracaja_sie"]:
                stopka = "awarie coraz częściej"
            elif rok["awarie"]:
                stopka = (f"{db.liczba_z_odmiana(rok['awarie'], 'awaria', 'awarie', 'awarii')} • ostatnia "
                          f"{'dziś' if not stan['dni_od_awarii'] else utils.formatuj_dni(stan['dni_od_awarii']) + ' temu'}")
            else:
                stopka = "bez awarii w 12 mies."
            return ft.Container(
                width=SZER_KAFLA + 40, padding=15,
                **utils.powierzchnia(self._page, "kafel", stan=utils.stan_z_koloru(kolor)),
                ink=True, on_click=na_klik,
                tooltip="Udział awarii w koszcie serwisu z ostatnich 12 miesięcy",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ikona, size=15, color=kolor),
                        utils.etykieta("Awarie w serwisie", expand=True),
                    ], spacing=6),
                    liczba_kafelka(rok["udzial_awarii"], lambda v: f"{utils.formatuj_liczba(v, 0)}%"),
                    scena.wskaznik(ft.ProgressBar(
                        value=(rok["udzial_awarii"] or 0) / 100,
                        color=utils.KOLORY_RODZAJU_SERWISU[db.SERWIS_AWARIA],
                        bgcolor=utils.tlo_toru(self._page), height=6, border_radius=3,
                    )),
                    ft.Text(stopka, size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=6),
            )

        def widget_do_splaty():
            """Leasing i kredyt: ile jeszcze zostało do spłaty, ile rat już
            poszło i do kiedy — połowa odpowiedzi na pytanie, czy zmieniać auto.
            Liczy db.podsumowanie_rat (wszystkie trwające umowy pojazdu)."""
            stan = metryka("raty")
            ikona = ft.Icons.ACCOUNT_BALANCE

            def idz_do_rat(e):
                utils.przejdz(self._page, "/raty")

            if not stan:
                # Auto bez leasingu i kredytu — „nie dotyczy”, więc chowane.
                return kafel_pusty(ikona, ft.Colors.BLUE_GREY_700, "Do spłaty", "Bez umowy", idz_do_rat)
            if not stan["trwajace"]:
                if stan["niekompletne"]:
                    return kafel_wartosci(ikona, utils.KOLOR_STATUS["warning"], "Do spłaty",
                                          "Uzupełnij umowę", idz_do_rat)
                return kafel_wartosci(ikona, utils.KOLOR_STATUS["ok"], "Do spłaty", "Spłacone", idz_do_rat)

            kolor = utils.KOLOR_STATUS["critical"] if stan["po_terminie"] else ft.Colors.PRIMARY
            stopka = (f"{stan['zaplacone_raty']} z {stan['liczba_rat']} "
                      f"{db.odmien(stan['liczba_rat'], 'raty', 'rat', 'rat')} • do "
                      f"{stan['data_konca'].strftime('%m.%Y')}")
            if stan["po_terminie"]:
                stopka = f"{db.liczba_z_odmiana(stan['po_terminie'], 'rata', 'raty', 'rat')} po terminie • {stopka}"
            return ft.Container(
                width=SZER_KAFLA + 40, padding=15,
                **utils.powierzchnia(self._page, "kafel", stan=utils.stan_z_koloru(kolor)),
                ink=True, on_click=idz_do_rat,
                tooltip="Leasing i kredyt: raty i wykup, które zostały do zapłaty",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ikona, size=15, color=kolor),
                        utils.etykieta("Do spłaty", expand=True),
                    ], spacing=6),
                    liczba_kafelka(stan["do_splaty"], lambda v: f"{utils.formatuj_liczba(v, 0)} {waluta}"),
                    scena.wskaznik(ft.ProgressBar(
                        value=stan["udzial"] or 0, color=kolor, bgcolor=utils.tlo_toru(self._page),
                        height=6, border_radius=3,
                    )),
                    ft.Text(stopka, size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=6),
            )

        def widget_ewidencja():
            """Ewidencja przebiegu (N-01): kilometry służbowe bieżącego miesiąca,
            udział w całości i — zależnie od trybu — kwota kilometrówki albo
            nieopisane kilometry. Liczy db.kafel_ewidencji; auto bez żadnego
            przejazdu to „nie dotyczy”, więc kafelek się chowa."""
            stan = metryka("ewidencja")
            ikona = ft.Icons.ALT_ROUTE

            def idz_do_ewidencji(e):
                utils.przejdz(self._page, "/ewidencja")

            if not stan:
                return kafel_pusty(ikona, ft.Colors.BLUE_GREY_700, "Ewidencja", "Bez przejazdów", idz_do_ewidencji)
            kolor_sl = utils.KOLORY_RODZAJU_PRZEJAZDU[db.RODZAJ_SLUZBOWY]
            udzial = stan["udzial_sluzbowy"]
            if stan["tryb"] == "kilometrowka" and stan["kwota"] is not None:
                stopka = f"Kilometrówka {utils.formatuj_liczba(stan['kwota'])} {waluta}"
            elif stan["tryb"] != "kilometrowka" and stan["nieopisane_km"] is not None and stan["nieopisane_km"] >= 1:
                stopka = f"Nieopisane {db.tekst_km_przejazdu(stan['nieopisane_km'], j)}"
            elif udzial is not None:
                stopka = (f"{utils.formatuj_liczba(udzial * 100, 0)}% z "
                          f"{db.tekst_km_przejazdu(stan['km'], j)}")
            else:
                stopka = "Brak przejazdów w tym miesiącu"
            return ft.Container(
                width=SZER_KAFLA + 40, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=idz_do_ewidencji,
                tooltip="Ewidencja przebiegu: przejazdy służbowe i prywatne w tym miesiącu",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ikona, size=15, color=kolor_sl),
                        utils.etykieta(f"Służbowo w {db.MIESIACE_EWIDENCJI_MIEJSCOWNIK[stan['miesiac'] - 1]}",
                                       expand=True),
                    ], spacing=6),
                    liczba_kafelka(stan["km_sluzbowe"], lambda v: db.tekst_km_przejazdu(v, j)),
                    scena.wskaznik(ft.ProgressBar(
                        value=udzial or 0, color=kolor_sl, bgcolor=utils.tlo_toru(self._page),
                        height=6, border_radius=3,
                    )),
                    ft.Text(stopka, size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=6),
            )

        def widget_do_zrobienia():
            stan = metryka("do_zrobienia")
            if not stan or not stan["otwarte"]:
                return kafel_wartosci(
                    ft.Icons.CHECKLIST_RTL, ft.Colors.GREEN_700, "Do zrobienia",  # paleta: tożsamość — akcent kafla
                    "Nic nie czeka", lambda e: utils.przejdz(self._page, "/do-zrobienia"),
                )

            kolor = utils.KOLOR_STATUS["critical"] if stan["po_terminie"] else ft.Colors.PRIMARY
            if stan["najblizsze"]:
                dni = stan["najblizsze"]["dni"]
                if dni < 0:
                    opis = f"{stan['najblizsze']['tytul']} — {utils.formatuj_dni(abs(dni))} po terminie"
                elif dni == 0:
                    opis = f"{stan['najblizsze']['tytul']} — dziś"
                else:
                    opis = f"{stan['najblizsze']['tytul']} — za {utils.formatuj_dni(dni)}"
            else:
                opis = "bez terminów"

            return ft.Container(
                width=SZER_KAFLA + 60, padding=15,
                **utils.powierzchnia(self._page, "kafel", stan=utils.stan_z_koloru(kolor)),
                ink=True, on_click=lambda e: utils.przejdz(self._page, "/do-zrobienia"),
                tooltip="Otwarte pozycje z listy Do zrobienia",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.CHECKLIST_RTL, size=15, color=kolor),
                        ft.Text("Do zrobienia", size=utils.FS["caption"],
                                color=ft.Colors.ON_SURFACE_VARIANT, expand=True),
                    ], spacing=6),
                    ft.Row([
                        liczba_kafelka(stan["otwarte"], lambda v: utils.formatuj_liczba(v, 0)),
                        ft.Text(f"• {stan['po_terminie']} po terminie" if stan["po_terminie"] else "",
                                size=utils.FS["caption"], color=utils.KOLOR_STATUS["critical"], no_wrap=True),
                    ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.END),
                    ft.Text(opis, size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=4),
            )

        def widget_magazyn():
            def idz_do_czesci(e):
                self.state.magazyn_zakladka = 1
                utils.przejdz(self._page, "/magazyn")

            stan = metryka("magazyn")
            if not stan["razem"]:
                return kafel_pusty(
                    ft.Icons.INVENTORY_2, ft.Colors.BLUE_GREY_700, "Magazyn",
                    "Pusty", idz_do_czesci,
                )
            niski = stan["niski"]
            kolor = utils.KOLOR_STATUS["warning"] if niski else utils.KOLOR_STATUS["ok"]
            stopka = (", ".join(stan["nazwy_niskich"][:2]) if niski
                      else f"{db.liczba_z_odmiana(stan['razem'], 'pozycja', 'pozycje', 'pozycji')} na stanie")
            return ft.Container(
                width=SZER_KAFLA + 40, padding=15,
                **utils.powierzchnia(self._page, "kafel", stan=utils.stan_z_koloru(kolor)),
                ink=True, on_click=idz_do_czesci,
                tooltip="Pozycje magazynu poniżej własnego progu ostrzegawczego",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.INVENTORY_2, size=15, color=kolor),
                        ft.Text("Magazyn", size=utils.FS["caption"],
                                color=ft.Colors.ON_SURFACE_VARIANT, expand=True),
                    ], spacing=6),
                    liczba_kafelka(niski or None,
                                   lambda v: f"{utils.formatuj_liczba(v, 0)} do uzupełnienia",
                                   zastepnik="Stan w porządku"),
                    ft.Text(stopka, size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=4),
            )

        def widget_zuzycie_oleju():
            """Dolewki oleju (N-12): zużycie l/1000 km z ostatniego zmierzonego okresu w kolorze stanu, w stopce
            bieżący okres albo „rośnie”. Elektryk bez dolewek oleju — „nie dotyczy”."""
            stan = metryka("zuzycie_oleju")
            ikona = utils.IKONY_KOKPITU["zuzycie_oleju"]

            def idz_do_dolewek(e):
                utils.przejdz(self._page, f"/dolewki/{db.PLYN_OLEJ}")

            if stan is None:
                return kafel_pusty(ikona, ft.Colors.BLUE_GREY_700, "Zużycie oleju", "Nie dotyczy", idz_do_dolewek)
            if stan.get("brak"):
                return kafel_wartosci(ikona, ft.Colors.BLUE_GREY_700, "Zużycie oleju", "Brak dolewek", idz_do_dolewek)
            kolor = utils.kolor_zuzycia(stan)
            okres = stan["biezacy"]
            if stan["rosnie"]:
                stopka = f"rośnie, wcześniej {db.tekst_zuzycia(stan['poprzednio'], j)}"
            elif okres:
                stopka = f"od wymiany {db.opis_okresu(okres, j)}"
            else:
                stopka = db.liczba_z_odmiana(stan["liczba"], "dolewka", "dolewki", "dolewek")
            return ft.Container(
                width=SZER_KAFLA + 40, padding=15,
                **utils.powierzchnia(self._page, "kafel", stan=utils.stan_z_koloru(kolor)),
                ink=True, on_click=idz_do_dolewek,
                tooltip="Zużycie oleju między wymianami — z dolewek i przebiegu",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ikona, size=15, color=kolor),
                        utils.etykieta("Zużycie oleju", expand=True),
                    ], spacing=6),
                    liczba_kafelka(stan["na_1000"], lambda v: db.tekst_zuzycia(v, j),
                                   zastepnik=f"Za mało {db.slowo_dystansu('dopelniacz_pelny', j)}"),
                    ft.Text(stopka, size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=6),
            )

        def widget_zdrowie_danych():
            """Zdrowie danych (N-08): ile rzeczy czeka na sprawdzenie i z których sprawdzeń;
            zielony, gdy czysto. Kolor tylko na ikonie — to stan danych, nie auta, więc kafel się
            nie podnosi (świeże auto z pustym VIN-em ma zostać spokojne)."""
            stan = metryka("zdrowie_danych")
            kolor = utils.kolor_zdrowia(stan)
            return ft.Container(
                width=SZER_KAFLA + 40, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=lambda e: utils.przejdz(self._page, "/zdrowie-danych"),
                tooltip="Cofki licznika, dziwne ceny, martwe pliki i inne nieścisłości",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(utils.IKONY_KOKPITU["zdrowie_danych"], size=15, color=kolor),
                        utils.etykieta("Zdrowie danych", expand=True),
                    ], spacing=6),
                    liczba_kafelka(stan["razem"] or None, utils.liczba_do_sprawdzenia,
                                   zastepnik="Bez zastrzeżeń"),
                    ft.Text(utils.sklad_zdrowia_danych(stan["liczby"]) or "dane się zgadzają",
                            size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=4),
            )

        def widget_tagi():
            """Tagi miesiąca (U-16): trzy najdroższe tagi bieżącego miesiąca z kwotą; dotknięcie
            otwiera wykres tagów. Auto bez żadnego otagowanego wpisu — „nie dotyczy”."""
            stan = metryka("tagi_miesiaca")
            ikona = utils.IKONY_KOKPITU["tagi"]

            def idz_do_wykresu(e):
                utils.przejdz(self._page, "/wykres/tagi")

            if stan is None:
                return kafel_pusty(ikona, ft.Colors.BLUE_GREY_700, "Tagi w tym miesiącu", "Nie używasz tagów",
                                   idz_do_wykresu)
            if not stan["tagi"]:
                return kafel_wartosci(ikona, ft.Colors.BLUE_GREY_700, "Tagi w tym miesiącu",
                                      "Bez tagów w tym miesiącu", idz_do_wykresu)
            waluta = utils.symbol_waluty()
            wiersze = [ft.Row([
                ft.Container(width=10, height=10, border_radius=5, bgcolor=utils.kolor_tagu_lub_neutralny(p["kolor"])),
                ft.Text(p["nazwa"], size=utils.FS["body"], max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                        expand=True),
                utils.wartosc(f"{utils.formatuj_liczba(p['kwota'], 0)} {waluta}", size=utils.FS["body"]),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER) for p in stan["tagi"][:3]]
            reszta = len(stan["tagi"]) - 3
            if reszta > 0:
                wiersze.append(ft.Text(f"i {db.liczba_z_odmiana(reszta, 'tag', 'tagi', 'tagów')} więcej",
                                       size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT))
            return ft.Container(
                width=SZER_KAFLA * 2, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=idz_do_wykresu,
                tooltip="Najwięcej wydane na tagi w tym miesiącu — wpis z kilkoma tagami liczy się przy każdym",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ikona, size=15, color=ft.Colors.PRIMARY),
                        utils.etykieta("Tagi w tym miesiącu", expand=True),
                    ], spacing=6),
                ] + wiersze, spacing=4),
            )

        def widget_flota():
            """Flota (N-07): wydatki wszystkich aut w tym miesiącu i pilne terminy POZOSTAŁYCH aut
            (swoje ma dzwonek); podnosi się tylko od nich. Przy jednym aucie — nie dotyczy."""
            stan = metryka("flota")
            ikona = utils.IKONY_KOKPITU["flota"]

            def do_floty(e):
                utils.przejdz(self._page, "/flota")

            if stan is None:
                return kafel_pusty(ikona, ft.Colors.BLUE_GREY_700, "Flota", "Jedno auto w garażu", do_floty)
            pilne, zalegle = stan["pilne_innych"], stan["zalegle_innych"]
            kolor = utils.KOLOR_STATUS["critical" if zalegle else "warning"] if pilne else None
            return ft.Container(
                width=SZER_KAFLA + 40, padding=15,
                **utils.powierzchnia(self._page, "kafel", stan=utils.stan_z_koloru(kolor)),
                ink=True, on_click=do_floty,
                tooltip="Wszystkie auta naraz: wydatki, terminy i kondycja",
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ikona, size=15, color=kolor or ft.Colors.PRIMARY),
                        utils.etykieta(f"Flota · {db.liczba_z_odmiana(stan['liczba_aut'], 'auto', 'auta', 'aut')}",
                                       expand=True),
                    ], spacing=6),
                    liczba_kafelka(stan["miesiac"], lambda v: f"{utils.formatuj_liczba(v)} {waluta}"),
                    utils.podpis("w tym miesiącu", size=utils.FS["caption"]),
                    ft.Text(f"Pozostałe auta: {utils.opis_pilnych(pilne, zalegle)}" if pilne
                            else "Pozostałe auta bez pilnych terminów",
                            size=utils.FS["caption"], color=kolor or ft.Colors.ON_SURFACE_VARIANT,
                            max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=4),
            )

        # ================= KAFELKI AKCJI =================
        # Kokpit odpowiadał dotąd wyłącznie na pytanie „co się dzieje”. Dwie
        # najczęstsze czynności w aplikacji — tankowanie i stan licznika —
        # siedziały pod FAB-em w rogu, czyli o dwa dotknięcia dalej niż ekran,
        # na którym i tak się jest.
        def kafel_akcji(ikona, tytul, on_click, podpowiedz=None):
            """Kafelek-przycisk: zamiast liczby ma czynność — ikona w tonowanym kółku i nazwa
            w jednym wierszu (napis „Szybka akcja” nad każdym był szumem). Rola „podgląd” nie
            dostaje go wcale (None) — przycisk, który zawsze odmawia, jest gorszy od jego braku."""
            if metryka("tylko_podglad"):
                return None
            return ft.Container(
                width=SZER_KAFLA, padding=ft.Padding(12, 10, 10, 10),
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=on_click,
                tooltip=podpowiedz or tytul,
                content=ft.Row([
                    ft.Container(
                        width=32, height=32, border_radius=16, alignment=ft.Alignment.CENTER,
                        bgcolor=ft.Colors.PRIMARY_CONTAINER,
                        content=ft.Icon(ikona, size=18, color=ft.Colors.ON_PRIMARY_CONTAINER),
                    ),
                    ft.Text(tytul, size=utils.FS["title"], weight="bold", max_lines=2,
                            overflow=ft.TextOverflow.ELLIPSIS, expand=True),
                ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            )

        def widget_akcja_tankowanie():
            elektryczny = db.czy_pojazd_elektryczny(self.state.auto_id)
            return kafel_akcji(ft.Icons.EV_STATION if elektryczny else ft.Icons.LOCAL_GAS_STATION,
                               "Ładowanie" if elektryczny else "Tankowanie",
                               lambda e: utils.przejdz(self._page, "/tankowanie/nowe"),
                               "Nowy wpis ładowania" if elektryczny else "Nowy wpis tankowania")

        def widget_akcja_paragon():
            """Kolejka „do wpisania” (M-08): przy dystrybutorze jedno dotknięcie
            do aparatu, formularz wieczorem. Na komputerze — wybór zdjęć z dysku."""
            return kafel_akcji(ft.Icons.PHOTO_CAMERA, "Paragon",
                               lambda e: utils.otworz_migawke(self._page, self.state),
                               "Zdjęcie paragonu teraz, wpis wieczorem")

        def widget_akcja_licznik():
            """Jedyna akcja, której nie ma pod FAB-em — i jedyna, która nie
            wymaga zmiany ekranu: okno z jednym polem zapisuje odczyt i wraca
            na kokpit z policzonymi na nowo kafelkami."""
            def otworz(e):
                utils.dialog_odczytu_przebiegu(
                    self._page, self.state.auto_id,
                    po_zapisie=lambda: utils.odswiez_ekran(self._page),
                )
            return kafel_akcji(ft.Icons.SPEED, "Stan licznika", otworz,
                               "Zapisz dzisiejszy stan licznika bez schodzenia z kokpitu")

        def widget_akcja_inny_koszt():
            return kafel_akcji(ft.Icons.RECEIPT_LONG, "Inny koszt",
                               lambda e: utils.przejdz(self._page, "/inne/nowy"),
                               "Nowy wpis w Inne koszty")

        def widget_akcja_wizyta():
            return kafel_akcji(ft.Icons.HOME_REPAIR_SERVICE, "Wizyta",
                               lambda e: utils.przejdz(self._page, "/wizyty/nowa"),
                               "Nowa wizyta w warsztacie")

        def widget_akcja_podzespol():
            return kafel_akcji(ft.Icons.HANDYMAN, "Podzespół",
                               lambda e: utils.przejdz(self._page, "/zadanie/nowy"),
                               "Nowy podzespół do pilnowania")

        def widget_akcja_do_zrobienia():
            return kafel_akcji(ft.Icons.CHECKLIST_RTL, "Do zrobienia",
                               lambda e: utils.przejdz(self._page, "/do-zrobienia/nowe"),
                               "Nowa pozycja na liście Do zrobienia")

        def widget_akcja_dolewka():
            return kafel_akcji(ft.Icons.WATER_DROP, "Dolewka",
                               lambda e: utils.przejdz(self._page, "/dolewki/nowa"),
                               "Dolany olej albo płyn — ilość i przebieg")

        self._kokpit_budowniczy = {
            "koszt_miesiac": widget_koszt_miesiac,
            "termin": widget_termin,
            "ile_zostalo": widget_ile_zostalo,
            "przede_mna": widget_przede_mna,
            "wykres": widget_wykres,
            "skumulowany": widget_skumulowany,
            "koszt_1000km": widget_koszt_1000km,
            "koszt_km": widget_koszt_km,
            "spalanie": widget_spalanie,
            "przebieg_dzienny": widget_przebieg_dzienny,
            "ostatnia_aktywnosc": widget_ostatnia_aktywnosc,
            "kondycja": widget_kondycja,
            "zasieg_ev": widget_zasieg_ev,
            "obserwacja": widget_obserwacja,
            "budzet": widget_budzet,
            "zasieg_bak": widget_zasieg_bak,
            "prognoza_rok": widget_prognoza_rok,
            "opony": widget_opony,
            "checklist": widget_checklist,
            "oplaty_drogowe": widget_oplaty_drogowe,
            "awarie": widget_awarie,
            "do_splaty": widget_do_splaty,
            "ewidencja": widget_ewidencja,
            "zuzycie_oleju": widget_zuzycie_oleju,
            "zdrowie_danych": widget_zdrowie_danych,
            "tagi": widget_tagi,
            "flota": widget_flota,
            "do_zrobienia": widget_do_zrobienia,
            "magazyn": widget_magazyn,
            "akcja_tankowanie": widget_akcja_tankowanie,
            "akcja_paragon": widget_akcja_paragon,
            "akcja_licznik": widget_akcja_licznik,
            "akcja_inny_koszt": widget_akcja_inny_koszt,
            "akcja_wizyta": widget_akcja_wizyta,
            "akcja_podzespol": widget_akcja_podzespol,
            "akcja_do_zrobienia": widget_akcja_do_zrobienia,
            "akcja_dolewka": widget_akcja_dolewka,
        }

        # Ustawienia → „Ułóż kafelki kokpitu” tylko przełączają ekran; tryb
        # układania włącza się tutaj i od razu gasi flagę, żeby następne wejście
        # na kokpit było już zwykłe.
        if getattr(self.state, "kokpit_otworz_ukladanie", False):
            self.state.kokpit_otworz_ukladanie = False
            self.kokpit_edycja = True

        self.kokpit_kontener = ft.Container(content=self._zawartosc_kokpitu())
        return self.kokpit_kontener

    # ----- Przełączanie kokpitu: siatka <-> układanie kafelków -----
    def _zawartosc_kokpitu(self):
        """Zawartość kontenera kokpitu zależna od trybu. Kolejność bierzemy za
        każdym razem z bazy, więc po przeciągnięciu kafelka wystarczy odświeżyć
        sam kontener — bez przebudowy całego ekranu i utraty pozycji scrolla."""
        wlaczone = [w for w in db.pobierz_widgety_kokpitu(self.state.auto_id) if w in self._kokpit_budowniczy]
        # Pusty kokpit w trybie układania musi mimo wszystko pokazać pasek
        # i komórkę „Dodaj kafelek” — inaczej kto zdjął wszystko, nie ma jak wrócić.
        if not wlaczone and not self.kokpit_edycja:
            return ft.Container()
        # Czytane przy KAŻDEJ przebudowie, a nie raz przy tworzeniu budowniczych:
        # przycisk „Pokaż puste” w zachęcie zmienia ustawienie i od razu odświeża
        # kokpit, a flaga zamrożona w domknięciu zostawiłaby go pustym aż do
        # ponownego wejścia na ekran.
        self._chowaj_puste = db.czy_chowac_puste_kafelki()
        # Dane WSZYSTKICH kafelków siatki jednym wywołaniem, z pamięci metryk
        # (patrz db/kokpit.py). Powrót na kokpit bez żadnego zapisu po drodze
        # i każde przestawienie kafelka w trybie układania nie pytają bazy
        # o żadną liczbę; kafelek dołożony przed chwilą dolicza tylko swoje.
        self._metryki_kokpitu = db.metryki_kokpitu(self.state.auto_id, wlaczone)
        if self.kokpit_edycja:
            # Pasek nad siatką zamiast osobnego panelu z klockami: kafelki
            # zostają na swoich miejscach, więc układa się je tam, gdzie się je
            # widzi, i od razu widać, co z czym sąsiaduje.
            return ft.Column([self._kokpit_pasek_edycji(), self._kokpit_siatka(wlaczone)], spacing=10)
        return self._kokpit_siatka(wlaczone)

    def _odswiez_kokpit(self):
        if not self.kokpit_kontener:
            return
        # Przebudowa w locie (tryb układania, nowa kolejność po przeciągnięciu)
        # to NIE jest wejście na ekran — kafelki mają się pojawić od razu ze
        # swoimi wartościami, a nie odliczać od zera po każdym przesunięciu.
        if self._scena_zakladki:
            self._scena_zakladki.wygas()
        self.kokpit_kontener.content = self._zawartosc_kokpitu()
        try:
            self.kokpit_kontener.update()
        except Exception:
            # Kontener jeszcze nie jest w drzewie strony (np. tuż po zbudowaniu
            # widoku) — przy najbliższym renderze i tak pokaże aktualny stan.
            pass

    def _czy_animowac_kokpit(self):
        """Odliczanie gra przy starcie aplikacji i po zmianie pojazdu — nie przy każdym
        powrocie na kokpit."""
        if self.kokpit_edycja or not self.state.auto_id:
            return False
        if not db.czy_animacje_interfejsu():
            return False
        return getattr(self.state, "kokpit_animacja_dla", None) != self.state.auto_id

    def _ustaw_tryb_ukladania(self, wlaczony):
        self.kokpit_edycja = bool(wlaczony)
        self._odswiez_kokpit()

    def _kokpit_siatka(self, wlaczone):
        """Siatka kafelków (zamiast karuzeli, której Flutter nie przewija myszą); długie
        przytrzymanie albo kafelek „Ułóż” — tryb układania. Szerokość komórki liczy Flet
        (przy pierwszym starcie `page.width` jest nieznane). Rozmiar z szerokości
        zadeklarowanej przez budowniczego: więcej niż SZER_KAFLA → 2×1, inaczej 1×1
        (nowy kafelek nie dopisuje się do żadnej listy rozmiarów)."""
        kafelki = []
        self._kokpit_puste = []
        for wid in wlaczone:
            kafel = self._kokpit_budowniczy[wid]()
            # None znaczy „nie mam nic do powiedzenia” (patrz kafel_pusty).
            # Zapamiętujemy które, bo tryb układania pokazuje je przygaszone —
            # inaczej kafelek schowany wyglądałby jak wyłączony.
            if kafel is None:
                self._kokpit_puste.append(wid)
                # W układaniu kafelek schowany musi być widoczny: inaczej nie da
                # się go przestawić ani zdjąć, a w liście wyglądałby na wyłączony.
                if not self.kokpit_edycja:
                    continue
                kafel = self._kafel_schowany(wid)
            # Deklarowana szerokość zostaje tylko miarą potrzeb — o tym, ile
            # kafelek naprawdę zajmie, decyduje komórka siatki.
            potrzebna = getattr(kafel, "width", None) or SZER_KAFLA
            kafel.width = None
            kol = KOL_KAFLA_2X1 if potrzebna > PROG_KAFLA_2X1 else KOL_KAFLA_1X1
            if self.kokpit_edycja:
                kafelki.append(self._komorka_edycji(wid, kafel, kol))
                continue
            kafel.col = kol
            # Wszystkie widżety zwracają ft.Container, więc uchwyt long-press
            # dopinamy z zewnątrz zamiast powtarzać go w każdym budowniczym.
            try:
                kafel.on_long_press = lambda e: self._ustaw_tryb_ukladania(True)
            except Exception:
                pass
            kafelki.append(kafel)

        if not kafelki and not self.kokpit_edycja:
            return self._kokpit_zacheta()

        # Ostatnia komórka siatki, a nie okrągły guzik doklejony za karuzelą:
        # siatka nie ma „końca”, za którym dałoby się coś doczepić, a kafelek
        # w rytmie pozostałych czyta się jak część kokpitu. W układaniu ta sama
        # komórka służy do dokładania kafelków zdjętych krzyżykiem.
        if self.kokpit_edycja:
            kafelki.append(ft.Container(
                col=KOL_KAFLA_1X1, padding=15,
                border_radius=utils.RADIUS["lg"],
                border=ft.Border.all(1, ft.Colors.with_opacity(0.4, ft.Colors.PRIMARY)),
                ink=True, on_click=self._menu_dodawania_kafelka,
                tooltip="Dodaj kafelek na kokpit",
                content=ft.Row([
                    ft.Icon(ft.Icons.ADD, size=16, color=ft.Colors.PRIMARY),
                    ft.Text("Dodaj kafelek", size=utils.FS["label"], weight="bold",
                            color=ft.Colors.PRIMARY, no_wrap=True, expand=True,
                            overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=6),
            ))
        else:
            kafelki.append(ft.Container(
                col=KOL_KAFLA_1X1, padding=15,
                **utils.powierzchnia(self._page, "kafel"),
                ink=True, on_click=lambda e: self._ustaw_tryb_ukladania(True),
                tooltip="Ułóż kafelki (możesz też przytrzymać kafelek)",
                content=ft.Row([
                    ft.Icon(ft.Icons.DRAG_INDICATOR, size=15, color=ft.Colors.ON_SURFACE_VARIANT),
                    utils.etykieta("Ułóż kafelki", expand=True),
                ], spacing=6),
            ))
            kafelki = upakuj_kafelki(kafelki)

        return ft.ResponsiveRow(kafelki, spacing=10, run_spacing=10)

    def _kokpit_zacheta(self):
        """Wszystkie włączone kafelki akurat milczą — nowe auto, w którym nic
        jeszcze nie zostało wpisane. Sama pusta siatka wyglądałaby na awarię,
        więc kokpit mówi wprost, co się stało, i daje dwie drogi wyjścia:
        ułożyć kafelki albo z powrotem pokazać te puste."""
        def pokaz_puste(e):
            db.zapisz_chowanie_pustych_kafelkow(False)
            self._odswiez_kokpit()

        return utils.karta_analizy(
            self._page, "Kokpit ożyje po pierwszych wpisach", ft.Icons.DASHBOARD_CUSTOMIZE,
            [
                ft.Text(
                    "Kafelki, które nie mają jeszcze nic do powiedzenia, chowają się same. "
                    "Dodaj tankowanie albo stan licznika — wrócą razem z danymi.",
                    size=utils.FS["body"], color=ft.Colors.ON_SURFACE_VARIANT,
                ),
                ft.Row([
                    ft.TextButton("Ułóż kafelki", icon=ft.Icons.DRAG_INDICATOR,
                                  on_click=lambda e: self._ustaw_tryb_ukladania(True)),
                    ft.TextButton("Pokaż puste", icon=ft.Icons.VISIBILITY,
                                  on_click=pokaz_puste),
                ], spacing=utils.SPACING["sm"], wrap=True),
            ],
        )

    # ----- Układanie kafelków WPROST w siatce -----
    def _kokpit_pasek_edycji(self):
        """Pasek nad siatką w trybie układania. Zastąpił panel z poziomym paskiem
        klocków: klocki były abstrakcyjne (nie było widać, jak siatka wygląda),
        przeciągało się je w bok przez dwadzieścia pozycji, a widoczność kafelków
        ustawiało się zupełnie gdzie indziej — w Ustawieniach."""
        return ft.Container(
            padding=ft.Padding(12, 10, 12, 10),
            border_radius=utils.RADIUS["lg"],
            bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.PRIMARY),
            border=ft.Border.all(1, ft.Colors.with_opacity(0.25, ft.Colors.PRIMARY)),
            content=ft.Column([
                ft.Row([
                    ft.Icon(ft.Icons.DASHBOARD_CUSTOMIZE, size=16, color=ft.Colors.PRIMARY),
                    ft.Text("Układasz kafelki", size=utils.FS["label"], weight="bold",
                            color=ft.Colors.PRIMARY, expand=True),
                    ft.TextButton("Gotowe", icon=ft.Icons.CHECK,
                                  on_click=lambda e: self._ustaw_tryb_ukladania(False)),
                ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Text(
                    "Przeciągnij kafelek na miejsce, w którym ma stanąć. Krzyżyk zdejmuje go "
                    "z kokpitu, a „Dodaj kafelek” na końcu siatki przywraca zdjęte.",
                    size=utils.FS["caption"], italic=True, color=ft.Colors.ON_SURFACE_VARIANT,
                ),
            ], spacing=6),
        )

    def _kafel_schowany(self, wid):
        """Zastępnik kafelka, który akurat nic nie pokazuje (patrz kafel_pusty).
        Widoczny WYŁĄCZNIE w układaniu — po to, żeby dało się go przesunąć albo
        zdjąć, zamiast szukać, czemu go nie ma."""
        return ft.Container(
            width=SZER_KAFLA, padding=15, opacity=0.55,
            **utils.powierzchnia(self._page, "kafel"),
            content=ft.Column([
                ft.Row([
                    ft.Icon(utils.ikona_z_mapy(utils.IKONY_KOKPITU, wid), size=15,
                            color=ft.Colors.ON_SURFACE_VARIANT),
                    utils.etykieta(db.etykieta_z_dystansem(db.KOKPIT_WIDGETY.get(wid, wid)), expand=True),
                ], spacing=6),
                ft.Text("teraz pusty", size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT),
            ], spacing=4),
        )

    def _komorka_edycji(self, wid, kafel, kol):
        """Kafelek w trybie układania: ten sam kafelek, tylko bez własnego
        kliknięcia, z krzyżykiem w rogu i owinięty w parę Draggable + DragTarget.
        Przeciąganie odbywa się w siatce, więc cel jest tam, gdzie się patrzy."""
        kafel.on_click = None
        kafel.on_long_press = None
        kafel.ink = False
        kafel.tooltip = None

        nazwa = db.etykieta_z_dystansem(db.KOKPIT_WIDGETY.get(wid, wid))
        krzyzyk = ft.Container(
            top=2, right=2, padding=3, border_radius=utils.RADIUS["sm"],
            bgcolor=utils.tlo_karty(self._page, poziom=3),
            ink=True, on_click=lambda e, w=wid: self._usun_kafelek(w),
            tooltip=f"Zdejmij z kokpitu: {nazwa}",
            content=ft.Icon(ft.Icons.CLOSE, size=15, color=utils.KOLOR_STATUS["critical"]),
        )

        # To, co „leci za palcem”: pełny kafelek byłby w locie ścianą tekstu,
        # a pigułka z ikoną i nazwą mówi dokładnie tyle, ile trzeba.
        podglad = ft.Container(
            padding=ft.Padding(10, 8, 10, 8), border_radius=utils.RADIUS["md"],
            bgcolor=utils.tlo_karty(self._page, poziom=2),
            border=ft.Border.all(1, ft.Colors.with_opacity(0.4, ft.Colors.PRIMARY)),
            content=ft.Row([
                ft.Icon(utils.ikona_z_mapy(utils.IKONY_KOKPITU, wid), size=16, color=ft.Colors.PRIMARY),
                ft.Text(nazwa, size=utils.FS["label"], weight="bold", no_wrap=True),
            ], spacing=6, tight=True),
        )

        return ft.DragTarget(
            group="kokpit", col=kol, data=wid,
            on_accept=lambda e, cel=wid: self._przenies_kafelek(self._zrodlo_przeciagania(e), cel),
            content=ft.Draggable(
                group="kokpit", data=wid,
                content=ft.Stack([kafel, krzyzyk]),
                content_feedback=podglad,
                content_when_dragging=ft.Container(
                    height=72, border_radius=utils.RADIUS["lg"],
                    bgcolor=ft.Colors.with_opacity(0.08, ft.Colors.PRIMARY),
                    border=ft.Border.all(1, ft.Colors.with_opacity(0.3, ft.Colors.PRIMARY)),
                ),
            ),
        )

    def _zrodlo_przeciagania(self, e):
        """Który kafelek jest przeciągany. Flet rozwiązuje `src` z identyfikatora
        kontrolki przez stronę, więc poza działającą stroną potrafi go nie być —
        stąd getattr zamiast `e.src.data` wprost."""
        return getattr(getattr(e, "src", None), "data", None)

    def _uklad_kokpitu(self):
        return [w for w in db.pobierz_widgety_kokpitu(self.state.auto_id)
                if w in self._kokpit_budowniczy]

    def _zapisz_uklad(self, kolejnosc):
        """Każda zmiana układu należy do TEGO pojazdu — i tym samym odpina go od
        układu wspólnego (patrz db.zapisz_widgety_kokpitu)."""
        db.zapisz_widgety_kokpitu(kolejnosc, self.state.auto_id)
        self._odswiez_kokpit()

    def _przenies_kafelek(self, zrodlo, cel):
        """Upuszczenie kafelka na inny: źródło wskakuje na miejsce celu, reszta
        przesuwa się o jedno. Zamiana miejscami byłaby prostsza w kodzie, ale przy
        układaniu siatki człowiek myśli „chcę go tutaj”, a nie „zamień te dwa”."""
        kolejnosc = self._uklad_kokpitu()
        if not zrodlo or not cel or zrodlo == cel:
            return
        if zrodlo not in kolejnosc or cel not in kolejnosc:
            return
        # Indeks celu bierzemy PRZED wyjęciem źródła z listy. Liczony po
        # wyjęciu cofa cel o jedno przy ruchu w prawo i kafelek ląduje przed nim
        # zamiast na jego miejscu — czyli nie tam, gdzie palec go postawił.
        i_cel = kolejnosc.index(cel)
        kolejnosc.remove(zrodlo)
        kolejnosc.insert(i_cel, zrodlo)
        self._zapisz_uklad(kolejnosc)

    def _usun_kafelek(self, wid):
        kolejnosc = [w for w in db.pobierz_widgety_kokpitu(self.state.auto_id) if w != wid]
        self._zapisz_uklad(kolejnosc)
        utils.pokaz_komunikat(
            self._page, f"Zdjęto z kokpitu: {db.etykieta_z_dystansem(db.KOKPIT_WIDGETY.get(wid, wid))}")

    def _dodaj_kafelek(self, wid):
        kolejnosc = list(db.pobierz_widgety_kokpitu(self.state.auto_id))
        if wid not in kolejnosc:
            kolejnosc.append(wid)
        self._zapisz_uklad(kolejnosc)

    def _menu_dodawania_kafelka(self, e=None):
        """Lista kafelków, których na kokpicie nie ma. Zastąpiła dwadzieścia
        checkboxów w Ustawieniach: widoczność i kolejność to jedna decyzja
        i jedno miejsce."""
        wlaczone = set(db.pobierz_widgety_kokpitu(self.state.auto_id))
        dostepne = [w for w in db.KOKPIT_WIDGETY
                    if w not in wlaczone and w in self._kokpit_budowniczy]
        if not dostepne:
            utils.pokaz_komunikat(self._page, "Wszystkie kafelki są już na kokpicie.")
            return
        pozycje = [{
            "ikona": utils.ikona_z_mapy(utils.IKONY_KOKPITU, wid),
            "tekst": db.etykieta_z_dystansem(db.KOKPIT_WIDGETY[wid]),
            "akcja": (lambda w=wid: self._dodaj_kafelek(w)),
        } for wid in dostepne]
        utils.pokaz_menu_kontekstowe(self._page, "Dodaj kafelek", pozycje)

    # ================= KOKPIT — ZAKŁADKA STARTOWA =================
    def buduj_kokpit_ekran(self):
        """Zakładka Kokpit: co się teraz dzieje z autem. Nad nim kafel pojazdu z
        terminami, pod nim skróty wybrane przez użytkownika."""
        naglowek = utils.tytul_sekcji(ft.Icons.SPACE_DASHBOARD, "Kokpit")
        wspolny_id, _ = sync.czy_udostepniony(self.state.auto_id)
        if wspolny_id:
            naglowek.append(utils.przycisk_synchronizacji(self._page, self._synchronizuj_teraz))
        naglowek.append(
            ft.IconButton(
                icon=ft.Icons.TUNE, icon_size=18, tooltip="Które kafelki pokazywać",
                on_click=lambda e: utils.przejdz(self._page, "/ustawienia"),
                style=ft.ButtonStyle(padding=0),
            )
        )
        self.elementy.append(ft.Row(naglowek, vertical_alignment=ft.CrossAxisAlignment.CENTER))

        # Awaria sprzed tego startu (T-14) — prośba o log, dopóki nie pójdzie albo nie dostanie ×.
        awaria = log.awaria_do_zgloszenia()
        if awaria:
            self.elementy.append(utils.baner_awarii(self._page, awaria))

        # Auto z „Pierwszego auta” (N-17): co dalej, dopóki nie zrobione albo nie dostanie ×.
        kroki = db.kroki_co_dalej(self.state.auto_id)
        if kroki:
            self.elementy.append(utils.karta_co_dalej(self._page, self.state, kroki, self.akcje_nawigacji))

        # Kopia zapasowa — tylko zaległa, czyli gdy kopia automatyczna się nie
        # udała albo jest wyłączona. Działająca nie zajmuje na kokpicie ani linijki.
        kopia = db.stan_kopii_zapasowej()
        if kopia["zalegla"]:
            self.elementy.append(utils.baner_kopii(
                self._page, kopia, po_kopii=lambda wynik: utils.odswiez_ekran(self._page)))

        # Paragony sfotografowane na później — nad kafelkami, bo to jedyna rzecz
        # na kokpicie, która czeka na ruch użytkownika, a nie na upływ czasu.
        szkice = db.podsumowanie_szkicow(self.state.auto_id)
        if szkice["liczba"]:
            self.elementy.append(utils.baner_szkicow(
                self._page, szkice, lambda e: utils.przejdz(self._page, "/do-wpisania")))

        self.elementy.append(self._buduj_kokpit())

        if self._kokpit_bez_kafelkow:
            # Pusty kokpit bez słowa wyjaśnienia wyglądałby jak zepsuty ekran,
            # a nie jak ekran czekający na wybór kafelków.
            self.elementy.append(ft.Container(
                padding=utils.SPACING["md"], border_radius=utils.RADIUS["lg"],
                bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.PRIMARY),
                content=ft.Row([
                    ft.Icon(ft.Icons.WIDGETS, size=20, color=ft.Colors.PRIMARY),
                    ft.Text(
                        "Kokpit nie ma włączonych kafelków. Wybierz je w Ustawieniach → "
                        "Kokpit ekranu głównego, a znajdą się tutaj.",
                        size=utils.FS["body"], color=ft.Colors.ON_SURFACE_VARIANT, expand=True,
                    ),
                ], spacing=utils.SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ))

        self.elementy.append(self._buduj_skroty())
        # Kokpit jest ekranem startowym, a najczęstsza czynność w aplikacji to
        # dopisanie tankowania — przycisk szybkiego dodawania musi tu być.
        self.fab = self._buduj_fab_szybkich_akcji()

    def _buduj_skroty(self):
        """Siatka skrótów — ekran używany rzadko ma STAŁE miejsce wybrane przez
        użytkownika."""
        przypiete = [
            utils.EKRANY_WG_ID[eid] for eid in db.pobierz_przypiete_ekrany()
            if eid in utils.EKRANY_WG_ID
        ]

        naglowek = ft.Row([
            ft.Icon(ft.Icons.BOOKMARK, size=17, color=ft.Colors.PRIMARY),
            ft.Text("Skróty", size=utils.FS["label"], weight="bold",
                    color=ft.Colors.PRIMARY, expand=True),
            ft.TextButton(
                "Wybierz", icon=ft.Icons.DASHBOARD_CUSTOMIZE,
                on_click=lambda e: utils.pokaz_edytor_skrotow(
                    self._page, self.state, po_zapisie=lambda: utils.przejdz(self._page, "/")
                ),
            ),
        ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER)

        if not przypiete:
            tresc = ft.Container(
                padding=utils.SPACING["md"], border_radius=utils.RADIUS["lg"],
                bgcolor=utils.tlo_karty(self._page, poziom=1),
                content=ft.Text(
                    "Brak skrótów. Dotknij „Wybierz” i przypnij ekrany, do których "
                    "wracasz najczęściej — pełna lista jest zawsze w menu bocznym.",
                    size=utils.FS["caption"], color=ft.Colors.ON_SURFACE_VARIANT,
                ),
            )
        else:
            # Siatka, nie karuzela — wszystkie skróty widoczne naraz. Szerokość liczy
            # Flet: ResponsiveRow dzieli 12 kolumn wg RZECZYWISTEJ szerokości (col=4 →
            # trzy na telefonie, cztery na tablecie, sześć na szerokim ekranie); przy
            # pierwszym starcie `page.width` jest nieznane.
            tresc = ft.ResponsiveRow(
                [
                    utils.kafel_skrotu(self._page, self.state, ekran, self.akcje_nawigacji,
                                       self.liczniki_nawigacji,
                                       col={"xs": 4, "sm": 3, "md": 2})
                    for ekran in przypiete
                ],
                spacing=10, run_spacing=10,
            )

        return ft.Column([naglowek, tresc], spacing=8)
