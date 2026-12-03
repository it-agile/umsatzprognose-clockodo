"""Abbildung der Google-Sheets-Antwort auf :class:`~umsatzprognose.domaene.schulung.Schulungsplan`.

Die Kopfzeile des Tabellenblatts bestimmt die Spaltenzuordnung **namentlich**, nicht
ueber die Position - robust gegenueber den vielen fuer die Prognose ungenutzten Spalten
(Rabattstufen, Trainer, ...). ``Präsenz/Online`` ist dagegen keine ungenutzte Spalte
mehr: :meth:`SchulungenRepository.anmeldungsverlauf_laden` liest sie als
:attr:`~umsatzprognose.domaene.anmeldung.Anmeldung.format`, Grundlage der
Format-Unterteilung im Kategorie-Drilldown der Webapp (siehe
:meth:`~umsatzprognose.domaene.anmeldung.Anmeldungsverlauf.gliederung_je_kategorie`).

**Die Kopfzeile steht nicht zuverlaessig in Zeile 0.** Analog zum Baustein Kosten
(siehe Moduldocstring von :mod:`umsatzprognose.kosten.kosten`) geht der eigentlichen
Tabelle in manchen Jahrgaengen noch etwas anderes voraus, das selbst wie eine Kopfzeile
aussieht, aber nicht alle Pflichtspalten traegt.
:func:`~umsatzprognose.google_sheets.client.kopfzeile_finden` (geteilt mit
:mod:`umsatzprognose.kosten.kosten`) sucht deshalb **inhaltsbasiert** die erste Zeile,
die alle uebergebenen Pflichtspalten enthaelt, statt ``zeilen[0]`` anzunehmen.

**Ausgerechnet die Jahr-Spalte ist von dieser namentlichen Zuordnung ausgenommen** -
verifiziert am Jahrgang 2024, wo die Kopfzeile dort nicht ``"Jahr"``, sondern einen
Vertipper (``"x^"``) traegt. Weil sie deshalb kein verlaesslicher Pflichtspalten-Name
ist, gehoert ``Jahr`` nicht zu den bei :func:`~umsatzprognose.google_sheets.client.
kopfzeile_finden` verlangten Spalten,
und :func:`_jahr_spalte_ermitteln` faellt ohne eine Spalte namens ``"Jahr"`` auf die
**erste Spalte des Blatts** zurueck - dort steht das Jahr laut Beobachtung immer, auch
wenn ihre Kopfzeilenbeschriftung fehlerhaft ist.

``Umsatz gesamt`` steht im deutschen Zahlenformat mit Euro-Zeichen, uneinheitlich
formatiert (``"12.345,67 €"``, ``"1.234,56€"``, mit/ohne Leerzeichen). Geparst wird mit
:func:`~umsatzprognose.domaene.zahlen.euro_parsen`, robust: alles außer Ziffern, Punkt
und Komma entfernen, den Tausenderpunkt entfernen, das Komma zum Dezimalpunkt machen.

**Neues Sheet ab 01.11.2026.** Optional (``SCHULUNGEN_SHEET_ID``) pflegt ein eigenes
Sheet die Teilnehmenden; fuer Monate ab :data:`NEUES_SHEET_AB` liefert das Blatt
``Pivot: Einnahmen ohne Storniert`` (Spalten ``Jahr``, ``Monat``, ``SUM von Preis``, die
Jahr-Zelle nur in der ersten Zeile je Jahr) den Umsatz je Monat; fruehere Monate bleiben bei den
jaehrlichen Dateien. Ohne die Variable bleibt alles beim Alten. Der Anmeldungsverlauf
liest ab demselben Stichtag das Blatt ``Pivot: Anmeldungen/m/Schulung`` (Anmeldungen je
Anmeldemonat und Kuerzel; das Kuerzel gilt als Schulungstyp, Format und Datum fehlen).

**Eine fehlende Quelle ist kein Fehler**: ein Jahr ohne
konfigurierte Datei, eine nicht lesbare Datei oder eine Datei ohne auffindbare
Pflichtspalten wird abgefangen und als :class:`~umsatzprognose.domaene.hinweis.Hinweis`
verzeichnet, statt die ganze Prognose scheitern zu lassen. Das unterscheidet dieses
Repository bewusst vom Fail-fast in :mod:`umsatzprognose.clockodo` (dort meldet
``ClockodoError`` unaufgefangen).

Daneben liest :meth:`SchulungenRepository.anmeldungsverlauf_laden` aus demselben
Tabellenblatt eine zweite, unabhaengige Sicht: die Teilnehmendenzahl je Schulungstyp und
Monat statt des Umsatzes, siehe Moduldocstring von
:mod:`umsatzprognose.domaene.anmeldung`. Die Kopfzeile traegt die Spalte ``TN Zahl``
zweimal - einmal als Gesamtsumme direkt vor ``Umsatz gesamt``, einmal
in der Gruppe mit ``Max Zahl``/``Restplaetze``/``Auslastung`` fuer die
Kapazitaetsauslastung. Verifiziert am Jahrgang 2024: beide tragen denselben Wert. Die
namentliche Zuordnung ueber ein dict nimmt bei einem doppelten Spaltennamen ohnehin
automatisch die zuletzt (am weitesten rechts) stehende Spalte.

``Datum`` fliesst ebenfalls in den Anmeldungsverlauf ein (``Anmeldung.datum``) - Grundlage
fuer eine robustere Dauer-Auspraegung als der Schulungstyp-Suffix allein, siehe
:func:`~umsatzprognose.domaene.anmeldung._dauer_aus_datumsspanne`. Optional wie
``Präsenz/Online``: fehlt die Spalte in einem Jahrgang, faellt nur diese Berechnung
zurueck, statt den Jahrgang auszuschliessen.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from umsatzprognose.domaene.anmeldung import Kategorisierung
    from umsatzprognose.util import Fortschritt, Monat

import datetime as dt
import re
from datetime import date
from functools import partial

from dotenv import load_dotenv

from umsatzprognose.domaene import (
    Anmeldung,
    Anmeldungsverlauf,
    Hinweis,
    Schulungsplan,
    Schulungstermin,
)
from umsatzprognose.domaene.zahlen import euro_parsen
from umsatzprognose.google_sheets import (
    GoogleSheetsClient,
    GoogleSheetsConfig,
    MissingCredentialsError,
    TabellenClient,
    jahre_laden,
    json_geladen,
    kopfzeile_finden,
    zelle,
    zelle_an,
)
from umsatzprognose.util import (
    aus_ordnung,
    colab_secret,
    in_colab,
    ordnung,
    umgebungsvariable,
    umgebungsvariable_bool,
)

TABELLENBLATT = "Öffentliche Schulungen"
TABELLENBLATT_EINNAHMEN = "Pivot: Einnahmen ohne Storniert"
TABELLENBLATT_ANMELDUNGEN = "Pivot: Anmeldungen/m/Schulung"
NEUES_SHEET_AB = date(2026, 11, 1)

SPALTE_JAHR = "Jahr"
SPALTE_MONAT = "Monat"
SPALTE_UMSATZ = "Umsatz gesamt"
SPALTE_SCHULUNGSTYP = "Schulung"
SPALTE_TEILNEHMENDENZAHL = "TN Zahl"
SPALTE_FORMAT = "Präsenz/Online"
SPALTE_DATUM = "Datum"
SPALTE_EINNAHMEN = "SUM von Preis"
SPALTE_ANMELDEMONAT = "Anmeldedatum - Jahr-Monat"
SPALTE_KUERZEL = "Kürzel"
SPALTE_ANMELDUNGEN = "COUNTA von E-Mail Teilnehmer"

KATEGORIEN_VAR = "SCHULUNGEN_KATEGORIEN"
SHEET_ID_VAR = "SCHULUNGEN_SHEET_ID"
AKTIV_VAR = "SCHULUNGEN_AKTIV"

_umgebungsvariable = partial(umgebungsvariable, fehlerklasse=MissingCredentialsError)
_colab_secret = partial(colab_secret, fehlerklasse=MissingCredentialsError)


def kategorien_automatisch() -> Kategorisierung:
    """Aus der passenden Quelle: Colab-Secrets in Colab, sonst ``.env`` - dieselbe
    Auswahl wie bei :meth:`~umsatzprognose.google_sheets.GoogleSheetsConfig.automatisch`
    und :func:`~umsatzprognose.clockodo.kurzarbeit.rollenzuordnung_automatisch`.

    Die Kategorie-Zuordnung (Scrum/Kanban/Sonstige, siehe Moduldocstring von
    :mod:`umsatzprognose.domaene.anmeldung`) ist reine Konfiguration statt Fachlogik
    und wird deshalb wie :data:`~umsatzprognose.google_sheets.config.SHEET_ID_VAR` zur
    Laufzeit gelesen statt im Repository als Python-Konstante gefuehrt - Webapp und
    Skripte lesen dieselbe Quelle statt
    zwei unabhaengig gepflegte Kopien.
    """
    return kategorien_aus_colab_secrets() if in_colab() else kategorien_aus_umgebung()


def kategorien_aus_umgebung(*, use_dotenv: bool = True) -> Kategorisierung:
    """Aus :data:`KATEGORIEN_VAR`; lokal wird eine ``.env`` beruecksichtigt."""
    if use_dotenv:
        load_dotenv()
    return _kategorien_aus_json(_umgebungsvariable(KATEGORIEN_VAR))


def kategorien_aus_colab_secrets() -> Kategorisierung:
    """Aus der Colab-Secrets-Verwaltung. Keine ``.env`` in Colab."""
    return _kategorien_aus_json(_colab_secret(KATEGORIEN_VAR))


def _kategorien_aus_json(roh: str) -> Kategorisierung:
    wert = json_geladen(roh, KATEGORIEN_VAR)
    if isinstance(wert, dict) and all(
        isinstance(kategorie, str)
        and isinstance(typen, list)
        and all(isinstance(typ, str) for typ in typen)
        for kategorie, typen in wert.items()
    ):
        return wert
    raise MissingCredentialsError(
        f"{KATEGORIEN_VAR} muss ein JSON-Objekt Kategorie -> Liste von Schulungstypen sein.",
    )


def schulungen_aktiv(*, use_dotenv: bool = True) -> bool:
    """Ob die Webapp-Seite Schulungen (:data:`AKTIV_VAR`) sichtbar ist; ungesetzt: nein.

    Wie ``kurzarbeit_aktiv()`` ein bewusster Schalter; lokal wird eine ``.env`` geladen.
    """
    if use_dotenv:
        load_dotenv()
    return umgebungsvariable_bool(AKTIV_VAR)


def neues_sheet_automatisch() -> str | None:
    """Die ID des Schulungs-Sheets ab :data:`NEUES_SHEET_AB` (:data:`SHEET_ID_VAR`).

    Colab-Secrets in Colab, sonst ``.env``; ``None``, wenn nicht gesetzt - dann bleiben
    die jaehrlichen Dateien aus ``KOSTEN_SHEET_IDS`` die einzige Quelle.
    """
    if in_colab():
        quelle = _colab_secret
    else:
        load_dotenv()
        quelle = _umgebungsvariable
    try:
        return quelle(SHEET_ID_VAR)
    except MissingCredentialsError:
        return None


def _zeilen_zu_einnahmen(zeilen: list[list[str]]) -> list[Schulungstermin]:
    """Monatsumsaetze aus dem Pivot-Blatt; die Jahr-Zelle steht nur in der ersten Monatszeile."""
    if not zeilen:
        return []
    kopf_zeile, index = kopfzeile_finden(zeilen, {SPALTE_JAHR, SPALTE_MONAT, SPALTE_EINNAHMEN})

    termine = []
    jahr_text = ""
    for zeile in zeilen[kopf_zeile + 1 :]:
        jahr_text = zelle(zeile, index, SPALTE_JAHR).strip() or jahr_text
        monat_text = zelle(zeile, index, SPALTE_MONAT).strip()
        if jahr_text.isdecimal() and monat_text.isdecimal():
            termine.append(
                Schulungstermin(
                    jahr=int(jahr_text),
                    monat=int(monat_text),
                    umsatz=euro_parsen(zelle(zeile, index, SPALTE_EINNAHMEN)),
                ),
            )
    return termine


_PIVOT_MONATSLABEL = re.compile(r"^(?P<jahr>\d{4})-(?P<monat>[^\W\d_]+)\.?$")
_PIVOT_MONATE = ("jan", "feb", "mär", "apr", "mai", "jun", "jul", "aug", "sep", "okt", "nov", "dez")


def _pivot_monat(label: str) -> Monat | None:
    """``"2026-Nov."``/``"2026-März"`` -> ``(2026, 11)``; Summen- und Freitextzeilen -> ``None``."""
    treffer = _PIVOT_MONATSLABEL.match(label)
    if treffer is None:
        return None
    kuerzel = treffer["monat"][:3].lower()
    if kuerzel not in _PIVOT_MONATE:
        return None
    return (int(treffer["jahr"]), _PIVOT_MONATE.index(kuerzel) + 1)


def _zeilen_zu_pivot_anmeldungen(zeilen: list[list[str]]) -> list[Anmeldung]:
    """Anmeldungen je Anmeldemonat und Kuerzel aus dem Pivot-Blatt.

    Der Monat steht nur in der ersten Zeile seiner Gruppe; Summenzeilen (leeres
    Kuerzel) und Monatslabels, die kein Jahr-Monat sind, werden uebersprungen.
    Das Kuerzel gilt als Schulungstyp; Format und Datum liefert der Pivot nicht.
    """
    if not zeilen:
        return []
    kopf_zeile, index = kopfzeile_finden(
        zeilen,
        {SPALTE_ANMELDEMONAT, SPALTE_KUERZEL, SPALTE_ANMELDUNGEN},
    )

    anmeldungen = []
    aktueller_monat: Monat | None = None
    for zeile in zeilen[kopf_zeile + 1 :]:
        label = zelle(zeile, index, SPALTE_ANMELDEMONAT).strip()
        if label:
            aktueller_monat = _pivot_monat(label)
        kuerzel = zelle(zeile, index, SPALTE_KUERZEL).strip()
        if aktueller_monat is None or not kuerzel:
            continue
        anzahl_text = zelle(zeile, index, SPALTE_ANMELDUNGEN).strip()
        anmeldungen.append(
            Anmeldung(
                jahr=aktueller_monat[0],
                monat=aktueller_monat[1],
                schulungstyp=kuerzel,
                teilnehmendenzahl=int(float(anzahl_text.replace(",", "."))) if anzahl_text else 0,
            ),
        )
    return anmeldungen


def _jahr_spalte_ermitteln(index: dict[str, int]) -> int:
    """Ermittelt die Jahr-Spalte - ueber die Kopfzeile, sonst als erste Spalte des Blatts.

    Ausgerechnet die Jahr-Spalte ist fuer Vertipper in der Kopfzeile anfaellig (siehe
    Moduldocstring, beobachtet an ``"x^"`` statt ``"Jahr"`` im Jahrgang 2024). Ohne eine
    Spalte namens ``"Jahr"`` gilt deshalb positionsbasiert die erste Spalte (Index 0) -
    dort steht das Jahr laut Beobachtung immer, unabhaengig von ihrer Beschriftung.
    """
    return index.get(SPALTE_JAHR, 0)


def _zeilen_zu_terminen(zeilen: list[list[str]]) -> list[Schulungstermin]:
    if not zeilen:
        return []
    kopf_zeile, index = kopfzeile_finden(zeilen, {SPALTE_MONAT, SPALTE_UMSATZ})
    jahr_spalte = _jahr_spalte_ermitteln(index)

    termine = []
    for zeile in zeilen[kopf_zeile + 1 :]:
        jahr_text = zelle_an(zeile, jahr_spalte).strip()
        monat_text = zelle(zeile, index, SPALTE_MONAT).strip()
        if not jahr_text or not monat_text:
            continue
        termine.append(
            Schulungstermin(
                jahr=int(jahr_text),
                monat=int(monat_text),
                umsatz=euro_parsen(zelle(zeile, index, SPALTE_UMSATZ)),
            ),
        )
    return termine


def _zeilen_zu_anmeldungen(zeilen: list[list[str]]) -> list[Anmeldung]:
    """Wie :func:`_zeilen_zu_terminen`, aber Teilnehmendenzahl je Schulungstyp statt Umsatz."""
    if not zeilen:
        return []
    kopf_zeile, index = kopfzeile_finden(
        zeilen,
        {SPALTE_MONAT, SPALTE_SCHULUNGSTYP, SPALTE_TEILNEHMENDENZAHL},
    )
    jahr_spalte = _jahr_spalte_ermitteln(index)
    # Anders als Monat/Schulungstyp/TN-Zahl keine Pflichtspalte fuer die Kopfzeilen-
    # suche: faellt sie in einem Jahrgang weg, bleibt Anmeldung.format nur leer statt
    # den gesamten Anmeldungsverlauf dieses Jahres auszuschliessen (analog zu
    # SPALTE_KOSTENERFASSUNG in kosten.py, ebenso optional).
    hat_format = SPALTE_FORMAT in index
    # Ebenso optional wie SPALTE_FORMAT: robustere Grundlage fuer die Dauer-Auspraegung
    # (siehe domaene.anmeldung._dauer_aus_datumsspanne), fehlt sie faellt nur diese
    # Berechnung auf den Schulungstyp-Suffix zurueck statt den Jahrgang auszuschliessen.
    hat_datum = SPALTE_DATUM in index

    anmeldungen = []
    for zeile in zeilen[kopf_zeile + 1 :]:
        jahr_text = zelle_an(zeile, jahr_spalte).strip()
        monat_text = zelle(zeile, index, SPALTE_MONAT).strip()
        if not jahr_text or not monat_text:
            continue
        # Eine leere Zelle steht fuer 0 Anmeldungen, nicht fuer eine fehlende Zeile -
        # sonst wuerde ein Schulungstyp mit ausschliesslich leeren TN-Zahl-Zellen in
        # diesem Zeitraum unbemerkt ganz aus verlauf.schulungstypen verschwinden statt
        # mit 0 aufzutauchen.
        teilnehmendenzahl_text = zelle(zeile, index, SPALTE_TEILNEHMENDENZAHL).strip()
        anmeldungen.append(
            Anmeldung(
                jahr=int(jahr_text),
                monat=int(monat_text),
                schulungstyp=zelle(zeile, index, SPALTE_SCHULUNGSTYP).strip() or "Unbekannt",
                teilnehmendenzahl=int(float(teilnehmendenzahl_text.replace(",", ".")))
                if teilnehmendenzahl_text
                else 0,
                format=zelle(zeile, index, SPALTE_FORMAT).strip() if hat_format else "",
                datum=zelle(zeile, index, SPALTE_DATUM).strip() if hat_datum else "",
            ),
        )
    return anmeldungen


def _benoetigte_jahre(stichtag: date, horizont_monate: int) -> tuple[int, ...]:
    """Stichtagsjahr, und - falls der Horizont die Jahresgrenze ueberschreitet - das Folgejahr."""
    ende = ordnung(stichtag.year, stichtag.month) + (horizont_monate - 1)
    return tuple(sorted({stichtag.year, aus_ordnung(ende)[0]}))


class SchulungenRepository:
    """Laedt die Schulungstermine aus den konfigurierten Google-Sheets-Dateien."""

    def __init__(
        self,
        client: TabellenClient,
        jahre_zu_dateien: Mapping[int, str],
        neues_sheet_id: str | None = None,
    ) -> None:
        self._client = client
        self._jahre_zu_dateien = dict(jahre_zu_dateien)
        self._neues_sheet_id = neues_sheet_id

    @classmethod
    def mit_automatischen_zugangsdaten(cls) -> SchulungenRepository:
        """Zugangsdaten, Jahr-Zuordnung und neues Sheet aus Colab-Secrets oder ``.env``."""
        config = GoogleSheetsConfig.automatisch()
        return cls(
            GoogleSheetsClient(config.oauth_client_config),
            config.jahre_zu_dateien,
            neues_sheet_automatisch(),
        )

    def _aus_neuem_sheet[T](
        self,
        sheet_id: str,
        tabellenblatt: str,
        abbilden: Callable[[list[list[str]]], list[T]],
    ) -> tuple[list[T], list[str]]:
        """Ein Tabellenblatt des neuen Sheets lesen; ein Lesefehler wird zur Meldung."""
        return jahre_laden(
            self._client,
            {NEUES_SHEET_AB.year: sheet_id},
            [NEUES_SHEET_AB.year],
            bereich=lambda _jahr: tabellenblatt,
            abbilden=lambda zeilen, _jahr: abbilden(zeilen),
            fehlt_meldung="",
            fehler_meldung=f"Das Schulungs-Sheet ({SHEET_ID_VAR}) konnte nicht gelesen "
            "werden ({detail})",
        )

    def laden(self, *, stichtag: date | None, horizont_monate: int = 3) -> Schulungsplan:
        """Der Schulungsplan zum Stichtag, ueber alle vom Horizont beruehrten Jahre.

        Reicht der Horizont ueber einen Jahreswechsel, werden die Dateien mehrerer
        Jahrgaenge gelesen und ihre Termine vor der Aggregation zusammengefuehrt.
        Ein fehlendes oder nicht lesbares Jahr wird nicht zum Fehler, siehe
        Moduldocstring.

        Ist ein neues Sheet konfiguriert, stammen Monate ab :data:`NEUES_SHEET_AB` aus
        dessen Einnahmen-Pivot, frühere weiterhin aus den jaehrlichen Dateien.
        """
        stichtag = stichtag or dt.datetime.now(tz=dt.UTC).date()
        neu_ab = (NEUES_SHEET_AB.year, NEUES_SHEET_AB.month)
        horizont_ende = aus_ordnung(ordnung(stichtag.year, stichtag.month) + horizont_monate - 1)
        ohne_neues = self._neues_sheet_id is None
        alte_jahre = (
            _benoetigte_jahre(stichtag, horizont_monate)
            if ohne_neues or (stichtag.year, stichtag.month) < neu_ab
            else ()
        )

        termine, meldungen = jahre_laden(
            self._client,
            self._jahre_zu_dateien,
            alte_jahre,
            bereich=lambda _jahr: TABELLENBLATT,
            abbilden=lambda zeilen, _jahr: _zeilen_zu_terminen(zeilen),
            fehlt_meldung="Für {jahr} ist in KOSTEN_SHEET_IDS keine Schulungs-Datei hinterlegt",
            fehler_meldung="Die Schulungs-Datei für {jahr} konnte nicht gelesen werden ({detail})",
        )
        if self._neues_sheet_id is not None:
            termine = [t for t in termine if t.schluessel < neu_ab]
            if horizont_ende >= neu_ab:
                neue_termine, neue_meldungen = self._aus_neuem_sheet(
                    self._neues_sheet_id,
                    TABELLENBLATT_EINNAHMEN,
                    _zeilen_zu_einnahmen,
                )
                termine += [t for t in neue_termine if t.schluessel >= neu_ab]
                meldungen += neue_meldungen
        return Schulungsplan(
            stichtag=stichtag,
            termine=tuple(termine),
            abbildungshinweise=tuple(Hinweis(m) for m in meldungen),
        )

    def anmeldungsverlauf_laden(
        self,
        jahre: Sequence[int],
        *,
        fortschritt: Fortschritt | None = None,
    ) -> Anmeldungsverlauf:
        """Teilnehmendenzahl je Schulungstyp und Monat, ueber die angegebenen Jahre hinweg.

        Anders als :meth:`laden` nicht auf den Prognosehorizont beschraenkt, siehe
        Moduldocstring von :mod:`umsatzprognose.domaene.anmeldung`.

        ``fortschritt``, sofern angegeben, meldet sich einmal je verarbeitetem Jahr mit
        der bis dahin kumulierten Anmeldungszahl - mehr Zwischenschritte gibt es nicht,
        weil Google Sheets einen Zellbereich immer als einen einzigen atomaren Abruf
        liefert (siehe :func:`~umsatzprognose.google_sheets.client.jahre_laden`).
        """
        anmeldungen, meldungen = jahre_laden(
            self._client,
            self._jahre_zu_dateien,
            jahre,
            bereich=lambda _jahr: TABELLENBLATT,
            abbilden=lambda zeilen, _jahr: _zeilen_zu_anmeldungen(zeilen),
            fehlt_meldung="Für {jahr} ist in KOSTEN_SHEET_IDS keine Schulungs-Datei hinterlegt",
            fehler_meldung="Die Schulungs-Datei für {jahr} konnte nicht gelesen werden ({detail})",
            fortschritt=fortschritt,
            fortschritt_text=lambda jahr, bisher: f"{len(bisher)} Anmeldungen bis {jahr} geladen",
        )
        neu_ab = (NEUES_SHEET_AB.year, NEUES_SHEET_AB.month)
        if self._neues_sheet_id is not None and any(j >= NEUES_SHEET_AB.year for j in jahre):
            anmeldungen = [a for a in anmeldungen if (a.jahr, a.monat) < neu_ab]
            neue_anmeldungen, neue_meldungen = self._aus_neuem_sheet(
                self._neues_sheet_id,
                TABELLENBLATT_ANMELDUNGEN,
                _zeilen_zu_pivot_anmeldungen,
            )
            anmeldungen += [a for a in neue_anmeldungen if (a.jahr, a.monat) >= neu_ab]
            meldungen += neue_meldungen
        return Anmeldungsverlauf(
            anmeldungen=tuple(anmeldungen),
            abbildungshinweise=tuple(Hinweis(m) for m in meldungen),
        )
