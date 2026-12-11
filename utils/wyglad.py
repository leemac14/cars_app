"""Motyw jasny/ciemny, tryb OLED, tła i cienie kart, margines bezpieczny."""

import colorsys
import db
import flet as ft

from .stale import FS, HEX_KOLOROW_STANU, KOLOR_STATUS, MAPA_KOLOROW, RADIUS, formatuj_liczba
from .format import symbol_waluty
from .typografia import KOLOR_DRUGIEGO_PLANU, SKALA_TEKSTU, podpis


def _czy_ciemny(page: ft.Page = None) -> bool:
    if page is None:
        return False
    try:
        if page.theme_mode == ft.ThemeMode.DARK:
            return True
        if page.theme_mode == ft.ThemeMode.LIGHT:
            return False
        return getattr(page, "platform_brightness", None) == ft.Brightness.DARK
    except Exception:
        return False


# Ustawienie czytane jest przy KAŻDEJ karcie na ekranie (tlo_karty), więc
# trzymamy je w pamięci zamiast odpytywać SQLite kilkadziesiąt razy na render.
# Unieważnia je zapis w Ustawieniach — patrz odswiez_cache_czerni().
_CACHE_CZERNI = {"wartosc": None}


def odswiez_cache_czerni():
    """Wołane po zapisaniu przełącznika „czysta czerń”, żeby kolejny render
    wziął nową wartość z bazy."""
    _CACHE_CZERNI["wartosc"] = None


def czy_czysta_czern(page: ft.Page = None) -> bool:
    """True, gdy jesteśmy w trybie ciemnym ORAZ użytkownik włączył w Ustawieniach
    wariant „czysta czerń (OLED)”. Sam przełącznik nie wystarczy — w trybie
    jasnym (albo systemowym, który akurat jest jasny) czerń nic nie zmienia."""
    if _CACHE_CZERNI["wartosc"] is None:
        try:
            _CACHE_CZERNI["wartosc"] = db.pobierz_czysta_czern()
        except Exception:
            _CACHE_CZERNI["wartosc"] = False
    return _czy_ciemny(page) and _CACHE_CZERNI["wartosc"]


# Drabinka powierzchni dla wariantu OLED. Materiał 3 rozróżnia elementy
# jasnością tła; przy czystej czerni ta drabinka startuje od #000000 i rośnie
# ledwie kilkoma stopniami szarości, żeby dialogi i menu nadal dało się odróżnić
# od tła, ale ekran pozostał w praktyce zgaszony.
POWIERZCHNIE_OLED = {
    "surface": "#000000",
    "surface_dim": "#000000",
    "surface_bright": "#1A1A1A",
    "surface_container_lowest": "#000000",
    "surface_container_low": "#0A0A0A",
    "surface_container": "#101010",
    "surface_container_high": "#161616",
    "surface_container_highest": "#1E1E1E",
}


# Przejścia ekranów M3. Android: przewidywany gest wstecz — od Androida 14 pod palcem widać
# ekran, do którego się wraca (manifest Fleta 1.0 ma enableOnBackInvokedCallback).
PRZEJSCIA_EKRANOW = ft.PageTransitionsTheme(
    android=ft.PageTransitionTheme.PREDICTIVE,
    ios=ft.PageTransitionTheme.CUPERTINO,
    macos=ft.PageTransitionTheme.CUPERTINO,
    linux=ft.PageTransitionTheme.FADE_FORWARDS,
    windows=ft.PageTransitionTheme.FADE_FORWARDS,
)

# Górne rogi arkusza dolnego i rogi okien (M3: „extra large”).
PROMIEN_ARKUSZA = RADIUS["xl"]

# Stopnie pisma M3: (rozmiar, wysokość linii, odstęp liter, waga). Przy skali tekstu ≠ 1
# motyw dostaje je przemnożone — Flet PODMIENIA styl motywu (nie łączy), więc kolor
# i odstępy idą jawnie, inaczej napis bez rozmiaru straciłby kolor.
STOPNIE_PISMA_M3 = {
    "display_large": (57, 64, -0.25, ft.FontWeight.W_400),
    "display_medium": (45, 52, 0, ft.FontWeight.W_400),
    "display_small": (36, 44, 0, ft.FontWeight.W_400),
    "headline_large": (32, 40, 0, ft.FontWeight.W_400),
    "headline_medium": (28, 36, 0, ft.FontWeight.W_400),
    "headline_small": (24, 32, 0, ft.FontWeight.W_400),
    "title_large": (22, 28, 0, ft.FontWeight.W_400),
    "title_medium": (16, 24, 0.15, ft.FontWeight.W_500),
    "title_small": (14, 20, 0.1, ft.FontWeight.W_500),
    "body_large": (16, 24, 0.5, ft.FontWeight.W_400),
    "body_medium": (14, 20, 0.25, ft.FontWeight.W_400),
    "body_small": (12, 16, 0.4, ft.FontWeight.W_400),
    "label_large": (14, 20, 0.1, ft.FontWeight.W_500),
    "label_medium": (12, 16, 0.5, ft.FontWeight.W_500),
    "label_small": (11, 16, 0.5, ft.FontWeight.W_500),
}


def style_tekstu_motywu():
    """Stopnie pisma motywu w skali z Ustawień; przy skali 1 None (domyślne M3)."""
    mnoznik = SKALA_TEKSTU["mnoznik"]
    if mnoznik == 1.0:
        return None
    return ft.TextTheme(**{
        nazwa: ft.TextStyle(size=round(rozmiar * mnoznik, 1), height=linia / rozmiar,
                            letter_spacing=odstep, weight=waga, color=ft.Colors.ON_SURFACE)
        for nazwa, (rozmiar, linia, odstep, waga) in STOPNIE_PISMA_M3.items()
    })


# Gęstość list (W-10): (odstęp między kartami, wypełnienie karty) w dp.
ODSTEPY_LIST = {"przestronne": (15, 16), "zwarte": (8, 10)}


def _gestosc_list():
    try:
        return db.z_pamieci("gestosc_list", None, db.pobierz_gestosc_list)
    except Exception:
        return "przestronne"


def odstep_listy():
    """Odstęp między kartami listy wg gęstości z Ustawień."""
    return ODSTEPY_LIST.get(_gestosc_list(), ODSTEPY_LIST["przestronne"])[0]


def wypelnienie_karty():
    """Wewnętrzny margines karty listy wg gęstości z Ustawień."""
    return ODSTEPY_LIST.get(_gestosc_list(), ODSTEPY_LIST["przestronne"])[1]


def zbuduj_motyw(kolor_seed, oled=False):
    """Motyw M3 całej aplikacji: schemat z koloru pojazdu i jeden wygląd komponentów
    (paski, arkusze, okna, komunikaty, paski postępu, przełączniki, przejścia). `oled` —
    powierzchnie czarne, reszta schematu nadal z ziarna."""
    tla = POWIERZCHNIE_OLED if oled else {}
    return ft.Theme(
        color_scheme_seed=kolor_seed,
        # Od Fleta 1.1 tła są domyślnie neutralne (biel, prawie czerń); TONAL zostawia je
        # podbarwione kolorem pojazdu, jak w 1.0.
        surfaces=ft.ThemeSurfaces.TONAL,
        color_scheme=ft.ColorScheme(**POWIERZCHNIE_OLED) if oled else None,
        scaffold_bgcolor=tla.get("surface"),
        card_bgcolor=tla.get("surface"),
        canvas_color=tla.get("surface"),
        text_theme=style_tekstu_motywu(),
        page_transitions=PRZEJSCIA_EKRANOW,
        # Pasek górny w kolorze tła; przewijana treść podbarwia go (scrolled under).
        appbar_theme=ft.AppBarTheme(
            bgcolor=tla.get("surface", ft.Colors.SURFACE), elevation=0, elevation_on_scroll=3,
            center_title=False,
        ),
        # Uchwyt arkusza włącza otworz_dno (Flet wysyła show_drag_handle=False wprost).
        bottom_sheet_theme=ft.BottomSheetTheme(
            bgcolor=tla.get("surface_container_low", ft.Colors.SURFACE_CONTAINER_LOW),
            drag_handle_color=ft.Colors.with_opacity(0.4, ft.Colors.ON_SURFACE_VARIANT),
            shape=ft.RoundedRectangleBorder(radius=ft.BorderRadius.only(
                top_left=PROMIEN_ARKUSZA, top_right=PROMIEN_ARKUSZA)),
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        ),
        dialog_theme=ft.DialogTheme(shape=ft.RoundedRectangleBorder(radius=PROMIEN_ARKUSZA)),
        snackbar_theme=ft.SnackBarTheme(
            behavior=ft.SnackBarBehavior.FLOATING,
            shape=ft.RoundedRectangleBorder(radius=RADIUS["md"]),
        ),
        popup_menu_theme=ft.PopupMenuTheme(shape=ft.RoundedRectangleBorder(radius=RADIUS["md"])),
        # Paski postępu i suwaki w wersji M3 z 2024 r. (zaokrąglone, z przerwą na torze).
        progress_indicator_theme=ft.ProgressIndicatorTheme(year_2023=False),
        slider_theme=ft.SliderTheme(year_2023=False),
        switch_theme=ft.SwitchTheme(thumb_icon={ft.ControlState.SELECTED: ft.Icons.CHECK}),
    )


def zbuduj_motyw_ciemny(kolor_seed):
    """Motyw ciemny dla zadanego koloru wiodącego; przy „czystej czerni” powierzchnie
    czarne, a aplikacja wygląda tak samo, tylko na czarnym tle."""
    return zbuduj_motyw(kolor_seed, oled=db.pobierz_czysta_czern())


# Nazwa koloru FAKTYCZNIE zastosowanego do interfejsu. Router (main.trasa_zmieniona)
# przebudowuje motyw dopiero wtedy, gdy kolor się zmienił — bez tego znacznika
# nie widziałby podglądu włączonego z Ustawień i porzucony (niezapisany) kolor
# zostawał na ekranie aż do zmiany pojazdu.
_OSTATNI_MOTYW = {"nazwa": None}


def ostatni_zastosowany_motyw():
    """Nazwa koloru ostatnio wgranego w page.theme — patrz zastosuj_motywy."""
    return _OSTATNI_MOTYW["nazwa"]


def zastosuj_motywy(page: ft.Page, nazwa_koloru):
    """Jedno miejsce ustawiające page.theme i page.dark_theme — wcześniej ta sama
    para przypisań powtarzała się w main.py (start, import bazy, zmiana pojazdu)
    i w Ustawieniach, przez co wariant OLED trzeba by dokładać w czterech
    miejscach. Zwraca użyte ziarno koloru."""
    kolor_seed = MAPA_KOLOROW.get(nazwa_koloru, ft.Colors.INDIGO)
    page.theme = zbuduj_motyw(kolor_seed)
    page.dark_theme = zbuduj_motyw_ciemny(kolor_seed)
    _OSTATNI_MOTYW["nazwa"] = nazwa_koloru
    return kolor_seed


# Drabinka powierzchni: (jasny, ciemny). Górny stopień NIE jest podwojony tak
# jak dwa niższe — w ciemności różnica jasności rośnie szybciej niż w świetle,
# więc 30% bieli nie czytałoby się jako „karta wyżej", tylko jako jasny
# prostokąt. Dwa niższe stopnie zostają dokładnie takie, jakie były.
DRABINKA_POWIERZCHNI = {
    1: (0.03, 0.06),   # karta na tle ekranu (jasny motyw — unosi ją cień)
    2: (0.08, 0.16),   # pole formularza, karta w ciemnym motywie, blok w karcie
    3: (0.15, 0.24),   # najwyższy stopień — karta, na którą trzeba spojrzeć pierwszą
}

DRABINKA_OLED = {1: 0.05, 2: 0.09, 3: 0.14}

NAJWYZSZY_POZIOM = 3


def tlo_karty(page: ft.Page = None, poziom=1):
    """Tło powierzchni na zadanym stopniu drabinki. W czystej czerni drabinka zaczyna od
    niemal czerni i rośnie ledwie kilkoma stopniami (OLED: jak najwięcej zgaszonych
    pikseli)."""
    if czy_czysta_czern(page):
        udzial = DRABINKA_OLED.get(poziom)
    else:
        stopien = DRABINKA_POWIERZCHNI.get(poziom)
        udzial = None if stopien is None else stopien[1 if _czy_ciemny(page) else 0]
    if udzial is None:
        return ft.Colors.TRANSPARENT
    return ft.Colors.with_opacity(udzial, ft.Colors.ON_SURFACE)


# Powierzchnia w stanie bierze ten sam szczebel drabinki, tylko w kolorze stanu
# zamiast neutralnej szarości. To jeden mechanizm, a nie drugi: kafel po terminie
# nie dostaje „szarości wyżej ORAZ czerwieni" — dostaje ten sam stopień wyżej,
# wyrażony barwą, która i tak już mówi, co się dzieje.
UDZIAL_TLA_STANU = {"jasny": 0.08, "ciemny": 0.14, "oled": 0.10}


def tlo_stanu(page: ft.Page = None, stan=None):
    """Tło powierzchni, która ma coś do powiedzenia o swoim stanie."""
    kolor = KOLOR_STATUS.get(stan)
    if kolor is None:
        return ft.Colors.TRANSPARENT
    if czy_czysta_czern(page):
        udzial = UDZIAL_TLA_STANU["oled"]
    else:
        udzial = UDZIAL_TLA_STANU["ciemny" if _czy_ciemny(page) else "jasny"]
    return ft.Colors.with_opacity(udzial, kolor)


# Jasny motyw: cień leży POD całą kartą, więc półprzezroczyste tło przepuszcza go jako szarą
# mgłę. Karta i kafel biorą nieprzezroczysty ton M3 szczebla 1, karta podniesiona stanem —
# barwę stanu zmieszaną z bielą w udziale `tlo_stanu` (audyt 2d w tests/audyty.py).
TLO_POWIERZCHNI_JASNEJ = ft.Colors.SURFACE_CONTAINER_LOW


def tlo_stanu_nieprzezroczyste(stan):
    """Nieprzezroczysty odpowiednik `tlo_stanu` w jasnym motywie — pod kartę z cieniem."""
    wartosc = HEX_KOLOROW_STANU.get(KOLOR_STATUS.get(stan))
    if not wartosc:
        return TLO_POWIERZCHNI_JASNEJ
    udzial = UDZIAL_TLA_STANU["jasny"]
    kanaly = (round(255 + (int(wartosc[i:i + 2], 16) - 255) * udzial) for i in (1, 3, 5))
    return "#" + "".join(f"{k:02X}" for k in kanaly)


def cien_karty(page: ft.Page = None, poziom="md"):
    """Cień Material 3 (dwie warstwy) — WYŁĄCZNIE w jasnym motywie; w ciemnym None, a
    powierzchnie różnicuje jaśniejszy `bgcolor` (`powierzchnia`)."""
    if _czy_ciemny(page):
        return None
    warstwy = {
        "sm": [  # lekkie karty na listach — jeden, ciasny cień
            ft.BoxShadow(blur_radius=6, spread_radius=0, offset=ft.Offset(0, 1),
                         color=ft.Colors.with_opacity(0.05, ft.Colors.BLACK)),
        ],
        "md": [  # karty formularzy
            ft.BoxShadow(blur_radius=3, spread_radius=0, offset=ft.Offset(0, 1),
                         color=ft.Colors.with_opacity(0.04, ft.Colors.BLACK)),
            ft.BoxShadow(blur_radius=20, spread_radius=-6, offset=ft.Offset(0, 8),
                         color=ft.Colors.with_opacity(0.08, ft.Colors.BLACK)),
        ],
        "lg": [  # modale / bottom sheety
            ft.BoxShadow(blur_radius=4, spread_radius=0, offset=ft.Offset(0, 2),
                         color=ft.Colors.with_opacity(0.05, ft.Colors.BLACK)),
            ft.BoxShadow(blur_radius=28, spread_radius=-8, offset=ft.Offset(0, 14),
                         color=ft.Colors.with_opacity(0.12, ft.Colors.BLACK)),
        ],
    }
    return warstwy.get(poziom, warstwy["md"])


def obramowanie_karty(page: ft.Page = None):
    """Delikatna ramka używana WYŁĄCZNIE w wariancie czystej czerni. Bez cienia
    (tryb ciemny) i bez rozjaśnionego tła (tryb OLED) karta nie miałaby żadnej
    krawędzi — hairline 1px na 12% ON_SURFACE wystarczy, żeby oko zobaczyło
    granicę, a piksele nadal pozostają praktycznie czarne."""
    if not czy_czysta_czern(page):
        return None
    return ft.Border.all(1, ft.Colors.with_opacity(0.12, ft.Colors.ON_SURFACE))


# Powierzchnię opisują DWIE rzeczy: rola (czym prostokąt JEST) i stan (jak głośno mówi).
# Role:
# - „karta” — na tle ekranu; jasny: tło + cień, ciemny: tło o stopień mocniejsze, OLED:
#   minimalne tło + cienka ramka;
# - „kafel” — w siatce (kokpit): tło BEZ cienia;
# - „blok” — WEWNĄTRZ karty: tło o stopień wyżej od rodzica, bez cienia i ramki,
#   mniejszy promień.
ROLE_POWIERZCHNI = ("karta", "kafel", "blok")

# Stany (klucze z KOLOR_STATUS), które SAME podnoszą powierzchnię o stopień — kafel
# wymagający reakcji wystaje z siatki.
STANY_PODNOSZACE = frozenset({"critical", "warning"})


def poziom_karty(page: ft.Page = None):
    """Stopień, na którym leży ZWYKŁA karta.

    W trybie ciemnym o jeden wyżej, bo tam nie ma cienia i to tło musi zrobić
    krawędź. W wariancie OLED z powrotem na dole — krawędź robi ramka, a piksele
    mają zostać zgaszone."""
    if czy_czysta_czern(page):
        return 1
    return 2 if _czy_ciemny(page) else 1


def powierzchnia(page: ft.Page = None, rola="karta", stan=None, cien="sm",
                 poziom_rodzica=None):
    """{bgcolor, shadow, border, border_radius} do rozpakowania (**) w Containerze; rola
    decyduje o wszystkich czterech naraz. `poziom_rodzica` TYLKO dla bloku w karcie
    podniesionej stanem."""
    baza = poziom_karty(page)
    podniesiony = stan in STANY_PODNOSZACE

    if rola == "blok":
        poziom = min(NAJWYZSZY_POZIOM, (poziom_rodzica or baza) + 1)
        return {
            "bgcolor": tlo_stanu(page, stan) if podniesiony else tlo_karty(page, poziom=poziom),
            "shadow": None, "border": None, "border_radius": RADIUS["sm"],
        }

    if rola == "kafel":
        cienie = None
    else:
        cienie = cien_karty(page, "md" if (podniesiony and cien == "sm") else cien)

    if _czy_ciemny(page):
        tlo = tlo_stanu(page, stan) if podniesiony else tlo_karty(page, poziom=baza)
    elif not podniesiony:
        tlo = TLO_POWIERZCHNI_JASNEJ
    else:
        # Bez strony motyw nieznany: barwa przezroczysta pasuje do obu.
        tlo = tlo_stanu_nieprzezroczyste(stan) if cienie and page is not None else tlo_stanu(page, stan)

    return {
        "bgcolor": tlo,
        "shadow": cienie,
        "border": obramowanie_karty(page),
        "border_radius": RADIUS["lg"],
    }


# Tło toru paska postępu — JEDNA wartość dla pasków budżetu, terminu i checklisty.
UDZIAL_TLA_TORU = 0.12


def tlo_toru(page: ft.Page = None):
    """Tło toru, po którym jedzie wypełnienie paska postępu."""
    return ft.Colors.with_opacity(UDZIAL_TLA_TORU, ft.Colors.ON_SURFACE)


def wiersz_udzialu(page: ft.Page, ikona, nazwa, kwota, procent, kolor, dopisek=None, scena=None):
    """Udział w całości: ikona w kolorze serii, nazwa, kwota i procent tekstem, pod spodem
    pasek w kolorze serii (z `scena` napełnia się kaskadą). Wspólny dla kart udziałów Analizy."""
    procent = float(procent or 0.0)
    tor = ft.ProgressBar(value=procent / 100 if procent > 0 else 0, color=kolor,
                         bgcolor=tlo_toru(page), height=6, border_radius=3)
    if scena is not None:
        scena.nastepny_wiersz()
        tor = scena.wskaznik(tor)
    wiersz = [
        ft.Row([
            ft.Icon(ikona, size=16, color=kolor),
            ft.Text(nazwa, size=FS["body"], color=ft.Colors.ON_SURFACE, max_lines=2,
                    overflow=ft.TextOverflow.ELLIPSIS, expand=True),
            ft.Text(f"{formatuj_liczba(kwota)} {symbol_waluty()}", size=FS["body"], weight="bold",
                    color=ft.Colors.ON_SURFACE, no_wrap=True),
            ft.Text(f"{formatuj_liczba(procent, 0)}%", size=FS["label"], color=KOLOR_DRUGIEGO_PLANU,
                    no_wrap=True, width=34, text_align=ft.TextAlign.RIGHT),
        ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        tor,
    ]
    if dopisek:
        wiersz.append(podpis(dopisek))
    return ft.Column(wiersz, spacing=4)


# Tło neutralnej odznaki („rok w toku", autor wpisu, kółko pod ikoną). Też jedna
# wartość: pigułka jest pigułką niezależnie od ekranu, a chodziła w 0,10 i 0,14.
UDZIAL_TLA_ODZNAKI = 0.10


def tlo_odznaki(page: ft.Page = None):
    """Tło odznaki bez stanu. Odznaka ze stanem bierze `tlo_stanu`."""
    return ft.Colors.with_opacity(UDZIAL_TLA_ODZNAKI, ft.Colors.ON_SURFACE)


def stan_z_koloru(kolor):
    """Stan podnoszący odczytany z koloru, którym element już się posługuje — kolor
    treści i powierzchni nie mogą się rozjechać."""
    for nazwa in STANY_PODNOSZACE:
        if kolor == KOLOR_STATUS.get(nazwa):
            return nazwa
    return None


def dol_bezpieczny(wysokosc=20):
    return ft.SafeArea(
        content=ft.Container(height=wysokosc),
        avoid_intrusions_top=False,
    )


def _mieszaj_kolory(kolor_a, kolor_b, udzial):
    """Interpolacja dwóch kolorów RGB przez przestrzeń HSV. Mieszanie wprost na
    kanałach RGB prowadzi w połowie drogi z pomarańczy do zieleni przez brudną
    oliwkę (kanał czerwony spada, zielony jeszcze nie urósł) — w HSV kręcimy
    odcieniem, więc każdy punkt skali zostaje nasycony."""
    udzial = max(0.0, min(1.0, udzial))
    h1, s1, v1 = colorsys.rgb_to_hsv(*[k / 255 for k in kolor_a])
    h2, s2, v2 = colorsys.rgb_to_hsv(*[k / 255 for k in kolor_b])
    h = h1 + (h2 - h1) * udzial
    s = s1 + (s2 - s1) * udzial
    v = v1 + (v2 - v1) * udzial
    return tuple(int(round(k * 255)) for k in colorsys.hsv_to_rgb(h, s, v))


# Rezerwa POD treścią na suwak przewijania — inaczej leży na kafelkach (a bez suwaka
# myszą nie da się przewinąć).
MIEJSCE_NA_SUWAK = 16


def _na_telefonie(page) -> bool:
    return getattr(page, "platform", None) in (ft.PagePlatform.ANDROID, ft.PagePlatform.IOS)


def pasek_przewijany(kontrolki, spacing=10, miejsce_na_suwak=MIEJSCE_NA_SUWAK,
                     wyrownanie=ft.CrossAxisAlignment.CENTER, page=None):
    """Poziomy pasek przewijany w bok — tylko dla treści, która musi jechać w bok (mapa
    cieplna, karty sekcji); kokpit to siatka (ResponsiveRow). Na komputerze z chwytalnym
    suwakiem na własnym marginesie; na telefonie bez suwaka i marginesu (przewija palec,
    a stały szary pasek pod kartami był szumem)."""
    if not kontrolki:
        return ft.Container()
    telefon = _na_telefonie(page)
    return ft.Row(
        [ft.Container(
            content=ft.Row(kontrolki, spacing=spacing, vertical_alignment=wyrownanie),
            padding=ft.Padding.only(bottom=0 if telefon else miejsce_na_suwak),
        )],
        scroll=ft.ScrollMode.HIDDEN if telefon else ft.ScrollMode.ALWAYS,
    )


def pasek_zawijany(kontrolki, spacing=6, run_spacing=6):
    """Pasek kontrolek ZAWIJANY do następnej linijki — dla kontrolek z własną
    szerokością (przyciski z tekstem, chipy ekranów w szufladzie). NIE dla chipów
    filtrów i sortowania: `Wrap` daje dziecku pełną szerokość, a chip na
    `PopupMenuButton` bierze wszystko (każdy filtr w osobnej linii). Paski filtrów:
    `ft.Row(controls=…, scroll=ft.ScrollMode.ADAPTIVE, spacing=8)`."""
    if not kontrolki:
        return ft.Container()
    return ft.Row(kontrolki, spacing=spacing, run_spacing=run_spacing, wrap=True,
                  vertical_alignment=ft.CrossAxisAlignment.CENTER)


__all__ = [
    "DRABINKA_OLED",
    "DRABINKA_POWIERZCHNI",
    "MIEJSCE_NA_SUWAK",
    "NAJWYZSZY_POZIOM",
    "ODSTEPY_LIST",
    "PROMIEN_ARKUSZA",
    "PRZEJSCIA_EKRANOW",
    "ROLE_POWIERZCHNI",
    "STOPNIE_PISMA_M3",
    "STANY_PODNOSZACE",
    "TLO_POWIERZCHNI_JASNEJ",
    "UDZIAL_TLA_STANU",
    "UDZIAL_TLA_ODZNAKI",
    "UDZIAL_TLA_TORU",
    "POWIERZCHNIE_OLED",
    "_CACHE_CZERNI",
    "_OSTATNI_MOTYW",
    "_czy_ciemny",
    "_mieszaj_kolory",
    "cien_karty",
    "czy_czysta_czern",
    "dol_bezpieczny",
    "obramowanie_karty",
    "odstep_listy",
    "odswiez_cache_czerni",
    "ostatni_zastosowany_motyw",
    "pasek_przewijany",
    "pasek_zawijany",
    "poziom_karty",
    "powierzchnia",
    "stan_z_koloru",
    "style_tekstu_motywu",
    "tlo_karty",
    "tlo_odznaki",
    "tlo_stanu",
    "tlo_stanu_nieprzezroczyste",
    "tlo_toru",
    "wiersz_udzialu",
    "wypelnienie_karty",
    "zastosuj_motywy",
    "zbuduj_motyw",
    "zbuduj_motyw_ciemny",
]
