"""Formularz pozostałych kosztów."""

import db
import flet as ft
import utils
from date import na_iso
from datetime import datetime


class FormularzInneView(ft.View):
    def __init__(self, page: ft.Page, state, i_id=None, szkic_id=None):
        self._page = page
        self.state = state
        self.i_id = i_id

        duplikuj_id = getattr(state, "duplikuj_zrodlo_koszt", None) if not i_id else None
        state.duplikuj_zrodlo_koszt = None  # zużywamy jednorazowo
        # Szkic z kolejki „do wpisania” (utils/szkice.py) — nowy wpis z paragonu.
        self.szkic = utils.szkic_do_formularza(state, szkic_id, i_id)
        # Szablon z menu „+” (bez kwoty) — wypełnia nowy koszt jak duplikat, tylko z nazwanego wzoru.
        szablon = utils.szablon_do_formularza(state, db.SZABLON_KOSZT, i_id)
        if self.szkic:
            duplikuj_id = None
        zrodlo_id = i_id or duplikuj_id

        d_val, op_val, kw_val, tagi_val = datetime.now().strftime("%d.%m.%Y"), "", "", ""
        notatka_val = ""
        kat_val = db.KATEGORIA_INNE_DOMYSLNA
        if zrodlo_id:
            with db.polacz_baze() as conn:
                c = conn.cursor()
                c.execute("SELECT data, kategoria, nazwa, kwota, tagi, notatka FROM inne_koszty WHERE id=?", (zrodlo_id,))
                w = c.fetchone()
                if w: 
                    d_val, op_val, kw_val = str(w[0] or ""), str(w[2] or ""), utils.liczba_do_pola(w[3]) if w[3] else ""
                    # Do niedawna kolumna `kategoria` służyła jako pierwsza wersja
                    # tagów i nowe wpisy zapisywały w niej pusty łańcuch, a etykiety
                    # szły do `tagi`. Wpisy sprzed tej zmiany mają tam własny tekst,
                    # więc czytamy go jako kategorię — pusty zamieniamy na „Ogólne”.
                    kat_val = db.etykieta_kategorii_innych(w[1])
                    tagi_val = str(w[4] or "")
                    notatka_val = str(w[5] or "")
                    if duplikuj_id:
                        d_val = datetime.now().strftime("%d.%m.%Y")
        elif szablon and not self.szkic:
            kat_val = db.etykieta_kategorii_innych(szablon.get("kategoria"))
            op_val = szablon.get("nazwa") or ""
            kw_val = utils.liczba_do_pola(szablon.get("kwota"))
            tagi_val = szablon.get("tagi") or ""
            notatka_val = szablon.get("notatka") or ""

        if self.szkic:
            # Krótki opis z migawki („myjnia”, „A4 bramki”) to przy koszcie
            # właśnie jego nazwa — pole wymagane, więc oszczędza pisania.
            d_val = self.szkic["data"]
            op_val = self.szkic["opis"] or ""

        # Kategoria opisuje RODZAJ wydatku (winieta, myjnia, polisa), tagi —
        # cokolwiek innego, co użytkownik chce po sobie znaleźć. To dwie różne
        # rzeczy i dlatego mają dwa różne pola. Wartość spoza słownika (import
        # CSV, stary wpis) dokładamy do listy, żeby edycja jej nie skasowała.
        kategorie = list(db.KATEGORIE_INNYCH_KOSZTOW)
        if kat_val not in kategorie:
            kategorie.append(kat_val)
        self.e_kat = ft.Dropdown(
            label="Kategoria",
            options=[
                ft.DropdownOption(key=k, text=k, leading_icon=utils.ikona_kategorii_innych(k))
                for k in kategorie
            ],
            value=kat_val, **utils.styl_dropdown()
        )

        self.e_d = utils.pole_daty(page, "Data", d_val)
        
        self.k_tagi, self.get_tagi = utils.komponent_tagow(page, state, tagi_val)
        
        self.e_o = ft.TextField(label="Opis / Nazwa usługi", value=op_val, **utils.styl_pola(page=page))
        self.e_kw = ft.TextField(label=f"Kwota całkowita ({utils.symbol_waluty()})", value=kw_val, keyboard_type=ft.KeyboardType.NUMBER, **utils.styl_pola(page=page))
        # Duplikat zaczyna bez plików — paragon jest z tamtego dnia.
        self.pliki = utils.PolaZalacznikow(page, "inne_koszty", i_id, szkic=self.szkic, auto_id=state.auto_id)
        self.notatka_bazowa = (notatka_val or "").strip()
        self.k_notatka = utils.pole_notatki(notatka_val, page)

        self._stan_poczatkowy = self._migawka_formularza()
        # Formularz ze szkicu wraca do kolejki — i przy anulowaniu, i po zapisie.
        self.powrot = "/do-wpisania" if self.szkic else utils.powrot_formularza(state, "/")
        appbar = utils.zbuduj_pasek_z_powrotem(page, "Edycja kosztu" if i_id else "Nowy koszt", self.powrot, on_save=self.zapisz, czy_zmieniono=self._czy_zmieniono)
        k1 = utils.karta_formularza(
            [self.e_d, self.e_kat, ft.Text("Przypisane tagi:", size=13, weight="bold"), self.k_tagi, self.e_o, self.e_kw],
            "Szczegóły wydatku", ft.Icons.RECEIPT_LONG, domyslnie_otwarte=True, page=page
        )
        k2 = utils.karta_formularza([self.pliki.kontrolka], "Pliki (paragon, faktura, zdjęcia)", ft.Icons.ATTACH_FILE,
                                    domyslnie_otwarte=bool(self.pliki.pozycje))
        k3 = utils.karta_formularza([self.k_notatka], "Notatka", ft.Icons.STICKY_NOTE_2_OUTLINED,
                                    domyslnie_otwarte=bool(notatka_val))
        elementy = [k1, k2, k3, utils.przyciski_akcji(page, "Zapisz koszt", self.zapisz, self.powrot)]
        if self.szkic:
            elementy.insert(0, utils.pasek_szkicu(page, self.szkic))
        dolewka = db.dolewka_kosztu(i_id) if i_id else None
        if dolewka:
            elementy.insert(0, self._pasek_dolewki(dolewka))

        super().__init__(
            route=(f"/inne/edytuj/{i_id}" if i_id
                   else utils.trasa_uzupelnienia("koszt", self.szkic["id"]) if self.szkic
                   else "/inne/nowy"),
            padding=15, spacing=15, appbar=appbar, controls=elementy, scroll=ft.ScrollMode.AUTO
        )

    def _pasek_dolewki(self, d):
        """Koszt założony przez dolewkę: ilość i przebieg poprawia się tam, a jej zapis przepisze ten wpis."""
        tekst = (f"Koszt dolewki z {d['data']} ({db.RODZAJE_PLYNOW.get(d['plyn'], {}).get('w_zdaniu', 'płyn')} "
                 f"{db.tekst_litrow(d['ilosc'])}). Ilość i przebieg zmienisz w dolewce — jej zapis poprawi też ten koszt.")
        return ft.Container(
            padding=utils.SPACING["md"], **utils.powierzchnia(self._page, "blok"),
            content=ft.Row([
                ft.Icon(ft.Icons.WATER_DROP, size=18, color=utils.KOLORY_PLYNOW.get(d["plyn"])),
                utils.podpis(tekst, expand=True),
                ft.TextButton("Otwórz", on_click=lambda e: utils.przejdz(self._page, f"/dolewki/edytuj/{d['id']}")),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        )

    def _migawka_formularza(self):
        return (self.e_d.value, self.e_kat.value, self.get_tagi(), self.e_o.value, self.e_kw.value, self.k_notatka.value,
                self.pliki.migawka())

    def _czy_zmieniono(self):
        return self._migawka_formularza() != self._stan_poczatkowy

    def zapisz(self, e):
        for pole in (self.e_o, self.e_kw): utils.ustaw_blad(pole)
        opis, kwo = (self.e_o.value or "").strip(), utils.parsuj_float(self.e_kw.value, 0.0)
        bledy = []
        if not opis: bledy.append((self.e_o, "Podaj opis"))
        if kwo <= 0: bledy.append((self.e_kw, "Podaj kwotę"))
        if bledy: return utils.pokaz_bledy_formularza(self._page, bledy)

        if utils.sprawdz_duplikat_kosztu(self._page, self.e_kw, self.state.auto_id, self.e_d.value, opis, kwo, wyklucz_id=self.i_id):
            return

        wybrane_tagi = self.get_tagi()
        kategoria = db.etykieta_kategorii_innych(self.e_kat.value)

        with self.pliki.zapis(), db.polacz_baze() as conn:
            if self.i_id:
                conn.execute(
                    "UPDATE inne_koszty SET data=?, data_iso=?, kategoria=?, nazwa=?, kwota=?, tagi=?, zmodyfikowane_przez=?, data_modyfikacji=? WHERE id=?",
                    (self.e_d.value, na_iso(self.e_d.value), kategoria, opis, kwo, wybrane_tagi, db.pobierz_moje_imie(), datetime.now().strftime("%d.%m.%Y %H:%M"), self.i_id)
                )
                rekord_id = self.i_id
            else:
                kursor = conn.execute(
                    "INSERT INTO inne_koszty (auto_id, data, data_iso, kategoria, nazwa, kwota, tagi, dodane_przez) VALUES (?,?,?,?,?,?,?,?)",
                    (self.state.auto_id, self.e_d.value, na_iso(self.e_d.value), kategoria, opis, kwo, wybrane_tagi, db.pobierz_moje_imie())
                )
                rekord_id = kursor.lastrowid
                # Wpis i koniec szkicu razem albo wcale — zdjęcie ma już nowy wpis.
                if self.szkic:
                    db.zamknij_szkic(self.szkic["id"], conn=conn)
            self.pliki.zapisz_w(conn, rekord_id, self.state.auto_id)

        utils.zapisz_notatke_z_formularza("inne_koszty", rekord_id, self.k_notatka.value, self.notatka_bazowa)

        utils.wypchnij_w_tle(self._page, self.state.auto_id, "inny koszt")

        if self.szkic:
            utils.przejdz(self._page, utils.trasa_po_zapisie_szkicu(self.state.auto_id, "/"))
            utils.pokaz_komunikat(self._page, f"Zapisano koszt • {kategoria}.{utils.dopisek_kolejki(self.state.auto_id)}")
            return
        utils.przejdz(self._page, self.powrot)
        utils.pokaz_komunikat(self._page, f"Zapisano koszt • {kategoria}")


__all__ = [
    "FormularzInneView",
]
