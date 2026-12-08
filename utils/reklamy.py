"""Reklamy w wersji ze Sklepu Play bez Premium: zgoda (okno Google UMP) przy starcie i baner
AdMob pod listami i statystykami — nigdy w formularzach, oknach, na kokpicie ani na starcie.

Baner siedzi w dolnym pasku widoku (ekran główny: nad paskiem zakładek), więc przycisk „+”
Flutter stawia nad nim, a nie na nim — reklama przy przycisku to klik przez pomyłkę, którego
AdMob nie toleruje."""

import flet as ft

import db
import log

from .dialogi import pokaz_komunikat
from .stale import KOLOR_STATUS

try:  # flet-ads z requirements.txt; jego część Dart działa tylko na telefonie
    import flet_ads as fta
except ImportError:
    fta = None

# Ekrany z banerem (nazwy klas z views/): listy i statystyki. Formularze, Ustawienia, karta
# pojazdu, Premium i narzędzia (eksport, import, kosz, wyszukiwarka) zostają bez reklam.
WIDOKI_Z_BANEREM = frozenset({
    # listy
    "WizytyZbiorczeView", "HistoriaView", "WarsztatyView", "DoZrobieniaView", "MagazynView",
    "KompletOponView", "DolewkiView", "OdczytyPrzebieguView", "TimelineView", "KaroseriaView",
    "DoWpisaniaView", "RatyView", "PodzialKosztowView", "ArchiwumView", "DokumentyView",
    "EwidencjaPrzebieguView",
    # statystyki
    "BudzetView", "RokWPigulceView", "MiesiacWPigulceView", "PorownanieView", "FlotaView",
    "WykresView", "PrzyszloscView", "OdliczaniaView",
})
# Zakładki ekranu głównego z banerem: Serwis, Koszty, Analiza (Kokpit bez).
ZAKLADKI_Z_BANEREM = frozenset({1, 2, 3})
# Baner standardowy AdMob: 320 × 50, z odstępem od paska zakładek i krawędzi (klik przez pomyłkę).
SZEROKOSC_BANERU = 320
WYSOKOSC_BANERU = 50
ODSTEP_BANERU = 6


def _android(page: ft.Page) -> bool:
    return getattr(page, "platform", None) == ft.PagePlatform.ANDROID


def _stan_reklam(page: ft.Page) -> dict:
    """Stan zgody na tej stronie: `gotowe` po starcie, `mozna` = Google pozwala pytać o reklamy."""
    stan = getattr(page, "_stan_reklam", None)
    if stan is None:
        stan = {"gotowe": False, "mozna": False, "opcje_prywatnosci": False, "bledy": 0}
        page._stan_reklam = stan
    return stan


def reklamy_mozliwe(page: ft.Page) -> bool:
    """Baner wolno pokazać: wersja ze sklepu bez Premium, Android, zgoda już zebrana."""
    stan = _stan_reklam(page)
    return (fta is not None and _android(page) and db.czy_pokazywac_reklamy()
            and stan["gotowe"] and stan["mozna"])


def wymaga_opcji_prywatnosci_reklam(page: ft.Page) -> bool:
    """Google każe dać stałe wejście do zmiany zgody (RODO) — Ustawienia i ekran Premium."""
    return bool(_stan_reklam(page)["opcje_prywatnosci"]) and db.czy_pokazywac_reklamy()


def _menedzer_zgody(page: ft.Page):
    zgoda = getattr(page, "_zgoda_reklam", None)
    if zgoda is None:
        zgoda = fta.ConsentManager()
        page.services.append(zgoda)
        page._zgoda_reklam = zgoda
    return zgoda


async def przygotuj_reklamy(page: ft.Page):
    """Raz przy starcie: aktualizacja zgody, okno zgody, gdy Google go wymaga (EOG), i baner
    na bieżącym ekranie. Odmowa zgody nie wyłącza reklam — Google daje wtedy ograniczone."""
    if fta is None or not _android(page) or not db.czy_pokazywac_reklamy():
        return
    zgoda = _menedzer_zgody(page)
    stan = _stan_reklam(page)
    try:
        await zgoda.request_consent_info_update()
    except Exception:
        log.polkniety("aktualizacja zgody na reklamy")
    try:
        await zgoda.load_and_show_consent_form_if_required()
    except Exception:
        log.polkniety("okno zgody na reklamy")
    try:
        stan["mozna"] = bool(await zgoda.can_request_ads())
        stan["opcje_prywatnosci"] = (
            await zgoda.get_privacy_options_requirement_status()
        ) == fta.PrivacyOptionsRequirementStatus.REQUIRED
    except Exception:
        log.polkniety("stan zgody na reklamy")
    if not stan["mozna"] and db.ADMOB_ID_APLIKACJI.startswith(db.ADMOB_WYDAWCA_TESTOWY):
        # Testowe ID Google: UMP nie zna takiej aplikacji („publisher misconfiguration”), a reklama
        # testowa zgody nie wymaga — bez tego testy zamknięte nie zobaczyłyby banera.
        stan["mozna"] = True
    stan["gotowe"] = True
    log.zapisz(f"Reklamy: zgoda {'jest' if stan['mozna'] else 'brak — bez banera'}")
    dolacz_baner(page)
    page.update()


async def pokaz_opcje_prywatnosci_reklam(page: ft.Page):
    """Okno Google do zmiany albo wycofania zgody na reklamy."""
    if fta is None or not _android(page) or not db.czy_pokazywac_reklamy():
        pokaz_komunikat(page, "Reklamy są tylko w wersji ze Sklepu Play bez Premium.", KOLOR_STATUS["info"])
        return
    try:
        await _menedzer_zgody(page).show_privacy_options_form()
    except Exception:
        log.polkniety("okno opcji prywatności reklam")
        pokaz_komunikat(page, "Google nie pokazał teraz okna zgody. Spróbuj za chwilę, z internetem.",
                        KOLOR_STATUS["warning"])


def _baner(page: ft.Page, kontener: ft.Container):
    """BannerAd; nieudany (brak sieci, brak reklamy) chowa swój pasek zamiast zostawiać dziurę."""
    stan = _stan_reklam(page)

    def po_bledzie(e):
        stan["bledy"] += 1
        if stan["bledy"] <= 3:
            log.zapisz(f"Baner reklamy się nie wczytał: {e.data}")
        kontener.visible = False
        try:
            kontener.update()
        except Exception:
            log.polkniety("schowanie nieudanego banera")

    return fta.BannerAd(unit_id=db.ADMOB_ID_BANERU, width=SZEROKOSC_BANERU, height=WYSOKOSC_BANERU,
                        on_error=po_bledzie)


def miejsce_na_baner() -> ft.Container:
    """Pusty pasek banera (ekran główny trzyma go nad zakładkami i włącza per zakładka)."""
    return ft.Container(visible=False, height=WYSOKOSC_BANERU + 2 * ODSTEP_BANERU, alignment=ft.Alignment.CENTER,
                        padding=ft.Padding(0, ODSTEP_BANERU, 0, ODSTEP_BANERU))


def dolacz_baner(page: ft.Page, widok=None):
    """Baner pod ekranem z WIDOKI_Z_BANEREM albo pod zakładką Serwis, Koszty i Analiza ekranu
    głównego. Woła go router po zbudowaniu ekranów i ekran główny po zmianie zakładki."""
    if widok is None:
        if not page.views:
            return
        widok = page.views[-1]
    mozna = reklamy_mozliwe(page)
    miejsce = getattr(widok, "miejsce_na_reklame", None)
    if miejsce is not None:
        stan = getattr(widok, "state", None)
        pokaz = mozna and int(getattr(stan, "zakladka", 0) or 0) in ZAKLADKI_Z_BANEREM
        if pokaz and miejsce.content is None:
            miejsce.content = _baner(page, miejsce)
        miejsce.visible = pokaz
        return
    if not mozna or type(widok).__name__ not in WIDOKI_Z_BANEREM:
        return
    if widok.navigation_bar is None and widok.bottom_appbar is None:
        kontener = miejsce_na_baner()
        kontener.content = _baner(page, kontener)
        kontener.visible = True
        widok.bottom_appbar = ft.SafeArea(content=kontener, avoid_intrusions_top=False)


__all__ = [
    "WIDOKI_Z_BANEREM",
    "ZAKLADKI_Z_BANEREM",
    "SZEROKOSC_BANERU",
    "WYSOKOSC_BANERU",
    "ODSTEP_BANERU",
    "reklamy_mozliwe",
    "wymaga_opcji_prywatnosci_reklam",
    "przygotuj_reklamy",
    "pokaz_opcje_prywatnosci_reklam",
    "miejsce_na_baner",
    "dolacz_baner",
]
