"""„Pierwsze auto” w trzech krokach (N-17): auto z VIN-u (paliwo, tablica, zdjęcie), OC
i przegląd, licznik z listą wymian. Plik innej aplikacji z powitania (`state.plik_importu`)
wypełnia pola, a po zapisie import dostaje go już wczytanego."""

import asyncio
import unicodedata
from datetime import datetime

import flet as ft

import db
import log
import utils

from .formularze.vin import komunikat_odczytu_vin, odczytaj_vin

# Marki rozpoznawane na początku nazwy auta z pliku („Skoda Octavia” → Škoda + Octavia).
MARKI = (
    "Alfa Romeo", "Aston Martin", "Land Rover", "Mercedes-Benz", "Rolls-Royce", "Audi", "BMW", "BYD",
    "Chevrolet", "Chrysler", "Citroën", "Cupra", "Dacia", "Daewoo", "DS", "Ferrari", "Fiat", "Ford", "Honda",
    "Hyundai", "Infiniti", "Isuzu", "Jaguar", "Jeep", "Kia", "Lada", "Lancia", "Lexus", "Lotus", "Maserati",
    "Mazda", "MG", "MINI", "Mitsubishi", "Nissan", "Opel", "Peugeot", "Polestar", "Porsche", "Renault", "Saab",
    "SEAT", "Škoda", "smart", "SsangYong", "Subaru", "Suzuki", "Tesla", "Toyota", "Volkswagen", "Volvo",
)
SKROTY_MAREK = {"vw": "Volkswagen", "mercedes": "Mercedes-Benz"}

IKONY_PALIWA = {
    "Benzyna": ft.Icons.LOCAL_GAS_STATION, "Diesel": ft.Icons.LOCAL_GAS_STATION, "LPG": ft.Icons.PROPANE_TANK,
    "Hybryda": ft.Icons.ELECTRIC_CAR, "Hybryda plug-in": ft.Icons.POWER, "Elektryczny": ft.Icons.EV_STATION,
}

WYSOKOSC_TABLICY = 44

OPIS_KROKU_AUTA = ("VIN jest w dowodzie rejestracyjnym, w polu E — odczytam z niego markę i rocznik. "
                   "Możesz też wpisać je sam.")
OPIS_KROKU_TERMINOW = ("Przypomnę o nich na kokpicie i w dzwonku, zanim miną. Nie pamiętasz dat? "
                       "Pomiń ten krok — dopiszesz je w danych auta.")
OPIS_KROKU_LICZNIKA = "Z licznika policzę spalanie, koszt kilometra i to, kiedy wypada wymiana."


def _bez_ogonkow(tekst):
    return unicodedata.normalize("NFKD", tekst).encode("ascii", "ignore").decode().casefold()


def rozdziel_nazwe(nazwa):
    """(marka, model) z nazwy auta w pliku: znana marka na początku albo (None, cała nazwa)."""
    nazwa = " ".join(str(nazwa or "").split())
    klucz = _bez_ogonkow(nazwa)
    kandydaci = [(_bez_ogonkow(marka), marka) for marka in MARKI] + list(SKROTY_MAREK.items())
    for poczatek, marka in sorted(kandydaci, key=lambda para: -len(para[0])):
        if klucz == poczatek:
            return marka, None
        if klucz.startswith(poczatek + " "):
            return marka, nazwa[len(poczatek):].strip() or None
    return None, nazwa or None


def ladna_nazwa(tekst, marka=False):
    """Napis z pliku pisany samymi małymi literami: „auris” → „Auris”, marka do trzech liter
    wielkimi („bmw” → „BMW”); każdy inny zapis zostaje, jak był."""
    tekst = " ".join(str(tekst or "").split())
    if not tekst or tekst != tekst.lower():
        return tekst
    if marka and len(tekst) <= 3:
        return tekst.upper()
    return tekst[:1].upper() + tekst[1:]


def marka_z_pliku(tekst):
    """Znana marka w swoim zapisie („toyota” → „Toyota”, „skoda” → „Škoda”), inna — `ladna_nazwa`."""
    marka, reszta = rozdziel_nazwe(tekst)
    return marka if marka and not reszta else ladna_nazwa(tekst, marka=True)


class PierwszeAutoView(ft.View):
    def __init__(self, page: ft.Page, state):
        self._page = page
        self.state = state
        self.krok = 0
        self._plik = getattr(state, "plik_importu", None) or None
        z_pliku = (self._plik or {}).get("pojazd") or {}
        self.paliwo = z_pliku.get("typ_paliwa") if z_pliku.get("typ_paliwa") in db.TYPY_PALIWA else db.TYPY_PALIWA[0]
        self.odrzucone_podzespoly = set()
        # VIN z pliku nie odpala odczytu sam — dopiero zmieniony.
        self._odczytany_vin = str(z_pliku.get("vin") or "").upper()
        # Dane bez własnego pola (z pliku, z VIN-u) — zapisują się z autem, widać je w podpisach.
        self._dodatkowe = {k: z_pliku[k] for k in ("pojemnosc_baku", "pojemnosc_baterii") if z_pliku.get(k)}
        self._km_z_pliku = z_pliku.get("przebieg_km") or None

        marka, model = marka_z_pliku(z_pliku.get("marka")), ladna_nazwa(z_pliku.get("model"))
        if not (marka or model) and z_pliku.get("nazwa"):
            marka, model = rozdziel_nazwe(z_pliku["nazwa"])

        # --- KROK 1: AUTO ---
        self.btn_vin = ft.IconButton(icon=ft.Icons.AUTO_AWESOME, icon_color=ft.Colors.PRIMARY,
                                     tooltip="Odczytaj z VIN-u", on_click=self._odczytaj_vin)
        self.e_vin = ft.TextField(label="Numer VIN", value=self._odczytany_vin, max_length=17,
                                  capitalization=ft.TextCapitalization.CHARACTERS, suffix=self.btn_vin,
                                  on_change=self._zmiana_vin, on_submit=self._odczytaj_vin,
                                  **utils.styl_pola(page=page))
        self.t_vin = utils.podpis("Po wpisaniu 17 znaków odczytam go sam.")
        self.e_marka = ft.TextField(label="Marka*", value=marka or "", expand=True, **utils.styl_pola(page=page))
        self.e_model = ft.TextField(label="Model*", value=model or "", expand=True, **utils.styl_pola(page=page))
        self.e_rok = ft.TextField(label="Rok produkcji", value=str(z_pliku.get("rok") or ""),
                                  keyboard_type=ft.KeyboardType.NUMBER, **utils.styl_pola(page=page))
        self.pasek_paliwa = ft.Container()
        self.t_z_pliku = utils.podpis(self._opis_danych_z_pliku(), visible=bool(self._dodatkowe))
        self.e_rej = ft.TextField(label="Numer rejestracyjny", value=str(z_pliku.get("nr_rej") or ""),
                                  hint_text="np. WX 12345", capitalization=ft.TextCapitalization.CHARACTERS,
                                  on_change=self._zmiana_rej, **utils.styl_pola(page=page))
        self.ramka_tablicy = ft.Row([utils.tablica_rejestracyjna(self.e_rej.value, wysokosc=WYSOKOSC_TABLICY)],
                                    alignment=ft.MainAxisAlignment.CENTER, visible=bool(self.e_rej.value.strip()))
        self.k_zdjecie, self.get_zdjecie = utils.komponent_zalacznika(page, None, auto_id=state.auto_id)

        # --- KROK 2: OC I PRZEGLĄD ---
        self.e_oc = utils.pole_daty(page, "OC ważne do")
        self.e_pt = utils.pole_daty(page, "Przegląd ważny do")

        # --- KROK 3: LICZNIK I LISTA WYMIAN ---
        self.e_przebieg = ft.TextField(
            label=f"Stan licznika ({utils.jednostka_dystansu()})", value=db.wartosc_pola_dystansu(self._km_z_pliku),
            hint_text="np. 152000", keyboard_type=ft.KeyboardType.NUMBER, **utils.styl_pola(page=page))
        self.t_podzespoly = utils.podpis("")
        self.pasek_podzespolow = ft.Container()
        self._odswiez_paliwa()
        self._odswiez_podzespoly()

        opis_licznika = OPIS_KROKU_LICZNIKA
        if self._km_z_pliku:
            opis_licznika += (f" Najwyższy stan w pliku: {db.tekst_dystansu(self._km_z_pliku)} — wpisz dzisiejszy, "
                              "jeśli auto od tamtej pory jeździło.")
        self.kroki = [
            self._krok("Twoje auto", OPIS_KROKU_AUTA, [
                self._karta_pliku(),
                utils.karta_formularza([
                    utils.na_cala_szerokosc(self.e_vin), self.t_vin,
                    ft.Row([self.e_marka, self.e_model], spacing=utils.SPACING["sm"]),
                    utils.na_cala_szerokosc(self.e_rok),
                ], page=page),
                utils.karta_formularza([utils.wartosc("Paliwo"), self.pasek_paliwa, self.t_z_pliku], page=page),
                utils.karta_formularza([utils.na_cala_szerokosc(self.e_rej), self.ramka_tablicy], page=page),
                utils.karta_formularza([utils.wartosc("Zdjęcie auta"), self.k_zdjecie], page=page),
            ]),
            self._krok("OC i przegląd", OPIS_KROKU_TERMINOW, [
                utils.karta_formularza([utils.na_cala_szerokosc(self.e_oc), utils.na_cala_szerokosc(self.e_pt)],
                                       page=page),
            ]),
            self._krok("Stan licznika", opis_licznika, [
                utils.karta_formularza([utils.na_cala_szerokosc(self.e_przebieg)], page=page),
                utils.karta_formularza([utils.wartosc("Czego pilnować"), self.t_podzespoly, self.pasek_podzespolow],
                                       page=page),
            ]),
        ]
        for numer, kolumna in enumerate(self.kroki):
            kolumna.visible = numer == 0

        self.pasek_krokow = ft.Row(spacing=utils.SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.START)
        self._odswiez_pasek_krokow()
        self.btn_wstecz = ft.OutlinedButton("Wstecz", icon=ft.Icons.ARROW_BACK, on_click=self._wstecz,
                                            expand=True, visible=False)
        self.btn_dalej = ft.FilledButton("Dalej", icon=ft.Icons.ARROW_FORWARD, on_click=self._dalej, expand=True)
        dol = ft.SafeArea(avoid_intrusions_top=False, content=ft.Container(
            padding=ft.Padding(utils.SPACING["lg"], utils.SPACING["sm"], utils.SPACING["lg"], utils.SPACING["sm"]),
            border=ft.Border(top=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)),
            content=ft.Row([self.btn_wstecz, self.btn_dalej], spacing=utils.SPACING["md"]),
        ))

        self._migawka_startowa = self._migawka_formularza()
        appbar = utils.zbuduj_pasek_z_powrotem(page, "Pierwsze auto", "/", czy_zmieniono=self._czy_zmieniono,
                                               ikona=ft.Icons.DIRECTIONS_CAR)
        super().__init__(
            route=utils.TRASA_PIERWSZEGO_AUTA, padding=15, spacing=15, scroll=ft.ScrollMode.AUTO,
            appbar=appbar, navigation_bar=dol,
            controls=[self.pasek_krokow, *self.kroki, utils.dol_bezpieczny(20)],
        )

    # ------------------------------------------------------------ BUDOWA
    @staticmethod
    def _krok(tytul, opis, karty):
        return ft.Column([
            ft.Text(tytul, size=utils.FS["heading"], weight="bold"),
            utils.podpis(opis),
            *[k for k in karty if k is not None],
        ], spacing=utils.SPACING["md"], horizontal_alignment=ft.CrossAxisAlignment.STRETCH)

    def _karta_pliku(self):
        """Skąd wzięły się wpisane już dane — i co stanie się z plikiem po zapisie."""
        if not self._plik:
            return None
        preset = db.PRESETY_IMPORTU.get(self._plik.get("aplikacja"))
        tekst = (f"Dane z pliku {preset['etykieta']} — sprawdź je i popraw, co trzeba." if preset
                 else "Plik nie zdradza, z jakiej aplikacji jest — dane auta wpisz sam, kolumny dopasujesz przy imporcie.")
        return ft.Container(
            padding=utils.SPACING["md"], border_radius=utils.RADIUS["lg"],
            bgcolor=ft.Colors.with_opacity(0.08, ft.Colors.PRIMARY),
            content=ft.Row([
                ft.Icon(ft.Icons.INPUT, size=20, color=ft.Colors.PRIMARY),
                ft.Column([utils.wartosc(self._plik.get("nazwa") or "Plik"), utils.podpis(tekst),
                           utils.podpis("Po zapisie auta przejdziesz do importu wpisów z tego pliku.")],
                          spacing=2, tight=True, expand=True),
            ], spacing=utils.SPACING["sm"], vertical_alignment=ft.CrossAxisAlignment.START),
        )

    def _opis_danych_z_pliku(self):
        czesci = []
        if self._dodatkowe.get("pojemnosc_baku"):
            czesci.append(f"bak {self._dodatkowe['pojemnosc_baku']} l")
        if self._dodatkowe.get("pojemnosc_baterii"):
            czesci.append(f"bateria {self._dodatkowe['pojemnosc_baterii']} kWh")
        return f"Z pliku: {', '.join(czesci)} — zapiszę razem z autem." if czesci else ""

    def _chip_paliwa(self, typ):
        wybrany = typ == self.paliwo
        kolor = ft.Colors.PRIMARY if wybrany else ft.Colors.ON_SURFACE_VARIANT
        return ft.Container(
            on_click=lambda e, t=typ: self._wybierz_paliwo(t), ink=True,
            padding=ft.Padding(12, 8, 14, 8), border_radius=utils.RADIUS["pill"],
            bgcolor=ft.Colors.with_opacity(0.12, ft.Colors.PRIMARY) if wybrany else None,
            border=ft.Border.all(1, ft.Colors.PRIMARY if wybrany else ft.Colors.OUTLINE_VARIANT),
            content=ft.Row([
                ft.Icon(ft.Icons.CHECK if wybrany else IKONY_PALIWA.get(typ, ft.Icons.LOCAL_GAS_STATION),
                        size=16, color=kolor),
                ft.Text(typ, size=utils.FS["label"], color=ft.Colors.ON_SURFACE),
            ], spacing=6, tight=True),
        )

    def _odswiez_paliwa(self):
        self.pasek_paliwa.content = utils.pasek_zawijany([self._chip_paliwa(t) for t in db.TYPY_PALIWA])

    def _wybrane_podzespoly(self):
        return [p for p in db.domyslne_zadania(self.paliwo) if db.klucz_nazwy(p[0]) not in self.odrzucone_podzespoly]

    def _odswiez_podzespoly(self):
        pozycje = db.domyslne_zadania(self.paliwo)

        def chip(nazwa, miesiace):
            klucz = db.klucz_nazwy(nazwa)

            def przelacz(e=None):
                self.odrzucone_podzespoly.symmetric_difference_update({klucz})
                self._odswiez_podzespoly()
                self._page.update()

            return utils.chip_podzespolu_startowego(nazwa, miesiace, klucz not in self.odrzucone_podzespoly, przelacz)

        self.pasek_podzespolow.content = utils.pasek_zawijany([chip(nazwa, miesiace) for nazwa, miesiace, _ in pozycje])
        self.t_podzespoly.value = (
            f"Zaznaczone {len(self._wybrane_podzespoly())} z {len(pozycje)} — dotknij, żeby odrzucić albo "
            "przywrócić. Interwały w kilometrach ustawisz potem przy podzespole.")

    def _odswiez_pasek_krokow(self):
        self.pasek_krokow.controls = [
            ft.Column([
                ft.Container(height=4, border_radius=2,
                             bgcolor=ft.Colors.PRIMARY if numer <= self.krok else utils.tlo_toru(self._page)),
                ft.Text(f"{numer + 1}. {nazwa}", size=utils.FS["caption"], max_lines=2,
                        weight="bold" if numer == self.krok else None,
                        color=ft.Colors.PRIMARY if numer <= self.krok else ft.Colors.ON_SURFACE_VARIANT),
            ], spacing=utils.SPACING["xs"], tight=True, expand=True,
               horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
            for numer, nazwa in enumerate(utils.KROKI_PIERWSZEGO_AUTA)
        ]

    # ------------------------------------------------------------ ZDARZENIA
    def _wybierz_paliwo(self, typ):
        self.paliwo = typ
        self._odswiez_paliwa()
        self._odswiez_podzespoly()
        self._page.update()

    def _zmiana_rej(self, e):
        self.ramka_tablicy.controls = [utils.tablica_rejestracyjna(self.e_rej.value, wysokosc=WYSOKOSC_TABLICY)]
        self.ramka_tablicy.visible = bool((self.e_rej.value or "").strip())
        self.ramka_tablicy.update()

    def _zmiana_vin(self, e):
        vin = (self.e_vin.value or "").strip().upper()
        if len(vin) == 17 and vin != self._odczytany_vin:
            self._page.run_task(self._odczytaj_vin)

    async def _odczytaj_vin(self, e=None):
        vin = (self.e_vin.value or "").strip().upper()
        if len(vin) != 17:
            utils.ustaw_blad(self.e_vin, "VIN ma 17 znaków")
            self._page.update()
            return
        utils.ustaw_blad(self.e_vin)
        self._odczytany_vin = vin
        self.btn_vin.icon, self.btn_vin.disabled = ft.Icons.HOURGLASS_TOP, True
        self.t_vin.value = "Odczytuję VIN…"
        self._page.update()
        try:
            wynik = await asyncio.to_thread(odczytaj_vin, vin)
        finally:
            self.btn_vin.icon, self.btn_vin.disabled = ft.Icons.AUTO_AWESOME, False

        for pole, klucz in ((self.e_marka, "marka"), (self.e_model, "model"), (self.e_rok, "rok")):
            if wynik[klucz]:
                pole.value = wynik[klucz]
                utils.ustaw_blad(pole)
        if wynik["paliwo"] in db.TYPY_PALIWA:
            self.paliwo = wynik["paliwo"]
            self._odswiez_paliwa()
            self._odswiez_podzespoly()
        # Silnik i skrzynia nie mają tu pól — po zmianie VIN-u dane poprzedniego nie mogą zostać.
        for klucz in ("pojemnosc", "moc", "skrzynia"):
            self._dodatkowe.pop(klucz, None)
            if wynik[klucz]:
                self._dodatkowe[klucz] = wynik[klucz]
        komunikat, stan = komunikat_odczytu_vin(wynik)
        self.t_vin.value = self._opis_odczytu(wynik) or "Nie rozpoznałem tego VIN-u — wpisz markę i model sam."
        self._page.update()
        if stan != "ok":
            utils.pokaz_komunikat(self._page, komunikat, utils.KOLOR_STATUS[stan])

    @staticmethod
    def _opis_odczytu(wynik):
        rozpoznane = [x for x in (wynik["marka"], wynik["model"], wynik["rok"]) if x]
        if not rozpoznane:
            return None
        dodatki = [f"{wynik['pojemnosc']} cm³" if wynik["pojemnosc"] else None,
                   f"{wynik['moc']} KM" if wynik["moc"] else None,
                   (wynik["skrzynia"] or "").lower() or None, (wynik["paliwo"] or "").lower() or None]
        tekst = "Z VIN-u: " + ", ".join(rozpoznane) + "".join(f" · {d}" for d in dodatki if d)
        return tekst + ("" if wynik["model"] else ". Model wpisz sam.")

    async def _na_gore(self):
        try:
            await self.scroll_to(offset=0, duration=0)
        except Exception:
            log.polkniety("przewinięcie „Pierwszego auta” na górę")

    def _pokaz_krok(self, numer):
        self.krok = numer
        for i, kolumna in enumerate(self.kroki):
            kolumna.visible = i == numer
        ostatni = numer == len(self.kroki) - 1
        self.btn_wstecz.visible = numer > 0
        utils.ustaw_tekst_przycisku(self.btn_dalej, "Zapisz auto" if ostatni else "Dalej")
        self.btn_dalej.icon = ft.Icons.CHECK if ostatni else ft.Icons.ARROW_FORWARD
        self._odswiez_pasek_krokow()
        self._page.update()
        self._page.run_task(self._na_gore)

    def _wstecz(self, e=None):
        if self.krok > 0:
            self._pokaz_krok(self.krok - 1)

    def _dalej(self, e=None):
        if self.krok == 0:
            bledy = self._bledy_auta()
            if bledy:
                return utils.pokaz_bledy_formularza(self._page, bledy)
        if self.krok == len(self.kroki) - 1:
            return self.zapisz()
        utils.wibracja(self._page, "wybor")
        self._pokaz_krok(self.krok + 1)

    # ------------------------------------------------------------ ZAPIS
    def _nazwa(self):
        return " ".join(filter(None, [(self.e_marka.value or "").strip(), (self.e_model.value or "").strip()]))

    def _bledy_auta(self):
        for pole in (self.e_marka, self.e_model, self.e_rok):
            utils.ustaw_blad(pole)
        bledy = []
        if not (self.e_marka.value or "").strip():
            bledy.append((self.e_marka, "Podaj markę"))
        if not (self.e_model.value or "").strip():
            bledy.append((self.e_model, "Podaj model"))
        if (self.e_rok.value or "").strip():
            rok = utils.parsuj_int(self.e_rok.value, None)
            if rok is None or rok < db.ROK_MIN or rok > datetime.now().year + 1:
                bledy.append((self.e_rok, f"Rok z zakresu {db.ROK_MIN}–{datetime.now().year + 1}"))
        if not bledy and db.nazwa_pojazdu_zajeta(self._nazwa()):
            bledy.append((self.e_model, "Takie auto już jest (także wśród sprzedanych) — dopisz coś do modelu"))
        return bledy

    def _migawka_formularza(self):
        pola = (self.e_vin, self.e_marka, self.e_model, self.e_rok, self.e_rej, self.e_oc, self.e_pt, self.e_przebieg)
        return tuple(p.value or "" for p in pola) + (self.paliwo, frozenset(self.odrzucone_podzespoly),
                                                     self.get_zdjecie())

    def _czy_zmieniono(self):
        # Wyjście porzuca też plik z powitania — o to również warto zapytać.
        return bool(self._plik) or self._migawka_formularza() != self._migawka_startowa

    def zapisz(self, e=None):
        bledy = self._bledy_auta()
        if bledy:
            self._pokaz_krok(0)
            return utils.pokaz_bledy_formularza(self._page, bledy)

        utils.ustaw_blad(self.e_przebieg)
        tekst_licznika = (self.e_przebieg.value or "").strip()
        przebieg = utils.parsuj_int(tekst_licznika, None)
        if tekst_licznika and (przebieg is None or przebieg < 0):
            return utils.pokaz_bledy_formularza(self._page, [(self.e_przebieg, "Wpisz sam stan licznika, np. 152000")])
        km = db.dystans_na_km(przebieg, calkowity=True, km_przy_otwarciu=self._km_z_pliku) if przebieg else None
        if km and km == self._km_z_pliku:
            km = None  # stan z pliku bez zmian przyjdzie z importem — tu byłby odczytem „z dzisiaj”

        nazwa = self._nazwa()
        przygotowane_zdjecie = db.przygotuj_nowy_zalacznik(self.get_zdjecie())
        dane = {
            "nazwa": nazwa, "marka": (self.e_marka.value or "").strip(), "model": (self.e_model.value or "").strip(),
            "generacja": "", "nr_rej": " ".join((self.e_rej.value or "").split()).upper(),
            "vin": (self.e_vin.value or "").strip().upper(), "rok_produkcji": (self.e_rok.value or "").strip(),
            "oc_data": self.e_oc.value or "", "przeglad_data": self.e_pt.value or "",
            "typ_paliwa": self.paliwo, "skrzynia_biegow": self._dodatkowe.get("skrzynia") or "Manualna",
            "pojemnosc_silnika": self._dodatkowe.get("pojemnosc") or "", "moc_silnika": self._dodatkowe.get("moc") or "",
            "pojemnosc_baku": self._dodatkowe.get("pojemnosc_baku"),
            "pojemnosc_baterii": self._dodatkowe.get("pojemnosc_baterii"),
            "zdjecie_glowne": przygotowane_zdjecie,
        }
        try:
            auto_id = db.dodaj_pojazd(dane, km, self._wybrane_podzespoly())
        except Exception as ex:
            db.anuluj_nowy_zalacznik(przygotowane_zdjecie)
            utils.pokaz_komunikat(self._page, f"Nie udało się zapisać auta: {ex}", utils.KOLOR_STATUS["error"])
            return
        db.zatwierdz_zalacznik(None, przygotowane_zdjecie)
        if przygotowane_zdjecie:
            db.zamknij_szkice_po_kopii([self.get_zdjecie()])
        db.zacznij_co_dalej(auto_id)

        self.state.auto_id, self.state.auto_nazwa, self.state.zakladka = auto_id, nazwa, 0
        utils.wypchnij_w_tle(self._page, auto_id, "pojazd")
        if self._plik:
            utils.przejdz(self._page, "/import")
            utils.pokaz_komunikat(self._page, "Auto zapisane. Sprawdź wpisy z pliku i dotknij „Importuj”.")
        else:
            utils.przejdz(self._page, "/")
            utils.pokaz_komunikat(self._page, f"Gotowe — {nazwa} jest w garażu.")


__all__ = [
    "MARKI",
    "PierwszeAutoView",
    "ladna_nazwa",
    "marka_z_pliku",
    "rozdziel_nazwe",
]
