"""Die Tabellen des Dashboards.

Die Zahlen sind hier bereits in deutscher Schreibweise
formatiert: die Tabellen sind zum Lesen gedacht, nicht zum Weiterrechnen - wer rechnen
will, nimmt die Fachobjekte, die hinter jeder Zeile stehen.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    from umsatzprognose.domaene import (
        Anmeldungsverlauf,
        FakturierbareArbeitBandbreite,
        Hinweis,
        Kostenplan,
        Kunde,
        Monatsumsatz,
        Prognose,
        Projekt,
        Schulungsplan,
        Umsatzanteil,
        Umsatzhistorie,
        Umsatzspanne,
    )
    from umsatzprognose.domaene.anmeldung import Kategorisierung

import csv
import io
from dataclasses import dataclass
from decimal import Decimal

import pandas as pd

from umsatzprognose.domaene import NochKeinePrognose
from umsatzprognose.domaene.umsatzhistorie import MONATSNAMEN
from umsatzprognose.domaene.zahlen import betrag_parsen, euro, prozent

_KEINE_PROGNOSE = NochKeinePrognose()

# Diese Tabellen sind zum Lesen gedacht - kein abgeschnittener Hinweistext.
pd.set_option("display.max_colwidth", None)


def _ohne_index(tabelle: pd.DataFrame) -> pd.DataFrame:
    """Leere Zeilennummern statt des numerischen Standardindex - fuers Lesen, nicht Rechnen."""
    tabelle.index = [""] * len(tabelle)
    return tabelle


PROJEKTSPALTEN = ["Kunde", "Projekt", "Beauftragt", "Verbraucht", "Offen", "Budget überschritten"]
OHNE_BUDGET_SPALTE = "Davon ohne Budget"
UMSATZSPALTEN = [
    "Monat",
    "Abgerechnet",
    "Nicht abgerechnet",
    "Prognostiziert",
    OHNE_BUDGET_SPALTE,
    "Schulungsanmeldungen",
    "Summe",
    "Kosten",
    "Gewinn",
]
HINWEISSPALTEN = ["Hinweis", "Betroffen", "Projekte"]
PROJEKT_OHNE_BUDGET_SPALTEN = ["Projekt", "Grund"]
UMSATZ_OHNE_BUDGET_SPALTEN = ["Monat", "Ohne Budget", "Gesamt", "Anteil", "Projekte"]
KUNDE_SPALTE = "Kunde"
OHNE_KUNDE = "Ohne Kunde"


def projekttabelle(projekte: Sequence[Projekt]) -> pd.DataFrame:
    """Ein Projekt je Zeile, in der Reihenfolge, in der es uebergeben wurde."""
    return pd.DataFrame(
        [
            {
                "Kunde": str(p.kunde) if p.kunde else "",
                "Projekt": p.name or f"Projekt {p.id}",
                "Beauftragt": euro(p.auftragsvolumen) if p.auftragsvolumen is not None else "",
                "Verbraucht": euro(p.verbrauchtes_volumen),
                "Offen": euro(p.restvolumen_prognosewirksam)
                if p.restvolumen_prognosewirksam is not None
                else "",
                "Budget überschritten": "ja" if p.budget_ueberschritten else "",
            }
            for p in projekte
        ],
        columns=PROJEKTSPALTEN,
    )


def _kostentext(kosten: Decimal | None, status: str) -> str:
    """Kosten als Euro-Text, bei noch nicht gesicherten Kosten mit Vorsatz "(Pauschale)"."""
    if kosten is None:
        return ""
    return f"(Pauschale) {euro(kosten)}" if status == "pauschale" else euro(kosten)


_PAUSCHALE_VORSATZ = "(Pauschale)"
_SPALTE_KOSTEN = "Kosten"
_SPALTE_KOSTEN_PAUSCHALE = "Kosten sind Pauschale"


def _csv_betrag(text: str) -> str:
    """``"12.345,67 EUR"`` -> ``"12345,67"``: Dezimalkomma ohne Tausenderpunkt und
    Einheit, damit Excel (deutsche Ländereinstellung) die Zelle als Zahl liest."""
    if not text.strip():
        return ""
    return format(betrag_parsen(text.removeprefix(_PAUSCHALE_VORSATZ)), "f").replace(".", ",")


def umsatztabelle_csv(tabelle: pd.DataFrame) -> str:
    """Die Monatstabelle (:func:`umsatztabelle`) als CSV fuer Excel.

    Semikolon als Trennzeichen und Dezimalkomma, wie es deutsches Excel erwartet;
    Betraege sind reine Zahlen (kein ``EUR``, kein Tausenderpunkt), damit sie sich
    weiterrechnen lassen. Der Vorsatz "(Pauschale)" der Kosten wandert in eine eigene
    Spalte ``Kosten sind Pauschale`` (``ja``/leer), damit die Information nicht in der
    Zahl verloren geht. Die erste Spalte (``Monat``) bleibt Text.
    """
    betragsspalten = list(tabelle.columns[1:])
    hat_kosten = _SPALTE_KOSTEN in betragsspalten
    kopf = [*tabelle.columns, *([_SPALTE_KOSTEN_PAUSCHALE] if hat_kosten else [])]
    ausgabe = io.StringIO()
    schreiber = csv.writer(ausgabe, delimiter=";", lineterminator="\r\n")
    schreiber.writerow(kopf)
    for _, zeile in tabelle.iterrows():
        werte = [zeile.iloc[0], *(_csv_betrag(str(zeile[name])) for name in betragsspalten)]
        if hat_kosten:
            werte.append("ja" if str(zeile[_SPALTE_KOSTEN]).startswith(_PAUSCHALE_VORSATZ) else "")
        schreiber.writerow(werte)
    return ausgabe.getvalue()


def umsatztabelle(
    historie: Umsatzhistorie,
    prognose: Prognose = _KEINE_PROGNOSE,
    schulungsplan: Schulungsplan | None = None,
    kostenplan: Kostenplan | None = None,
) -> pd.DataFrame:
    """Ein Monat je Zeile, juengster zuletzt, und daran anschliessend der Prognosehorizont.

    Der Umsatz steht nicht mehr in einer Spalte, sondern nach Rechnungsstellung
    aufgeteilt - dieselbe Unterscheidung wie im Diagramm (:func:`~umsatzprognose.
    darstellung.diagramme.umsatzverlauf`): **Abgerechnet** fuer abgeschlossene
    Vergangenheitsmonate, **Nicht abgerechnet** fuer schon in Clockodo gebuchte, aber
    per Definition noch nicht abgerechnete Betraege (der laufende Monat, und im
    Prognosehorizont bereits gebuchte kuenftige Monate, :meth:`Prognose.gebucht`), und
    **Prognostiziert** fuer den Rest bis zum Median der Simulation. Mit
    ``schulungsplan`` kommt zusaetzlich **Schulungsanmeldungen** dazu - additiv und
    unabhaengig von der Bestand-Bandbreite. Die Summenspalte fasst alle vier je Monat
    zusammen.

    Mit ``kostenplan`` kommen **Kosten** und **Gewinn** (Summe minus Kosten) dazu -
    anders als die Schulungsanmeldungen fuer **jeden** Monat, auch die Historie: die
    Kostenprognose gilt laut Quelle auch fuer bereits vergangene Monate, siehe
    Moduldocstring von :mod:`umsatzprognose.domaene.kosten`. Monate, deren Kosten noch auf
    der Pauschale beruhen, tragen in **Kosten** den Vorsatz "(Pauschale)" vor dem Betrag.

    Der erste Horizontmonat ist derselbe Kalendermonat wie der laufende und
    ergaenzt dessen Zeile deshalb nur um die Prognose, statt eine zweite Zeile fuer
    denselben Monat anzuhaengen.
    """
    laufender = historie.laufender
    zeige_ohne_budget = prognose.vorhanden and any(prognose.ohne_budget())
    kosten_historie = (
        kostenplan.kosten_je_monat([m.schluessel for m in historie.monate])
        if kostenplan is not None
        else [None] * len(historie.monate)
    )
    status_historie = (
        kostenplan.kostenstatus_je_monat([m.schluessel for m in historie.monate])
        if kostenplan is not None
        else ["unbekannt"] * len(historie.monate)
    )
    zeilen = [
        {
            "Monat": monat.beschriftung,
            "Abgerechnet": ""
            if laufender and monat.schluessel == laufender.schluessel
            else euro(monat.umsatz),
            "Nicht abgerechnet": euro(monat.umsatz)
            if laufender and monat.schluessel == laufender.schluessel
            else "",
            "Prognostiziert": "",
            OHNE_BUDGET_SPALTE: "",
            "Schulungsanmeldungen": "",
            "Summe": euro(monat.umsatz),
            "Kosten": _kostentext(kosten, status),
            "Gewinn": euro(monat.umsatz - kosten) if kosten is not None else "",
        }
        for monat, kosten, status in zip(
            historie.monate, kosten_historie, status_historie, strict=True
        )
    ]

    if prognose.vorhanden:
        horizont = prognose.horizontmonate()
        median = prognose.monatswerte()[0.50]
        gebucht = prognose.gebucht()
        ohne_budget = prognose.ohne_budget()
        basis = laufender.umsatz if laufender else Decimal("0")
        schulung = (
            schulungsplan.umsatz_je_monat(horizont)
            if schulungsplan is not None
            else [Decimal("0")] * len(horizont)
        )
        kosten_horizont = (
            kostenplan.kosten_je_monat(horizont)
            if kostenplan is not None
            else [None] * len(horizont)
        )

        status_horizont = (
            kostenplan.kostenstatus_je_monat(horizont)
            if kostenplan is not None
            else ["unbekannt"] * len(horizont)
        )

        for (jahr, monat), wert, gebuchter_betrag, schulungsbetrag, kosten, status, davon in zip(
            horizont,
            median,
            gebucht,
            schulung,
            kosten_horizont,
            status_horizont,
            ohne_budget,
            strict=True,
        ):
            beschriftung = f"{MONATSNAMEN[monat - 1]} {jahr}"
            if zeilen and zeilen[-1]["Monat"] == beschriftung:
                summe_wert = basis + wert + schulungsbetrag
                zeilen[-1] = {
                    **zeilen[-1],
                    "Prognostiziert": euro(wert),
                    OHNE_BUDGET_SPALTE: euro(davon) if davon else "",
                    "Schulungsanmeldungen": euro(schulungsbetrag) if schulungsbetrag else "",
                    "Summe": euro(summe_wert),
                    "Kosten": _kostentext(kosten, status),
                    "Gewinn": euro(summe_wert - kosten) if kosten is not None else "",
                }
            else:
                summe_wert = wert + schulungsbetrag
                zeilen.append(
                    {
                        "Monat": beschriftung,
                        "Abgerechnet": "",
                        "Nicht abgerechnet": euro(gebuchter_betrag) if gebuchter_betrag else "",
                        "Prognostiziert": euro(wert - gebuchter_betrag),
                        OHNE_BUDGET_SPALTE: euro(davon) if davon else "",
                        "Schulungsanmeldungen": euro(schulungsbetrag) if schulungsbetrag else "",
                        "Summe": euro(summe_wert),
                        "Kosten": _kostentext(kosten, status),
                        "Gewinn": euro(summe_wert - kosten) if kosten is not None else "",
                    },
                )

    spalten = [s for s in UMSATZSPALTEN if s != OHNE_BUDGET_SPALTE or zeige_ohne_budget]
    return _ohne_index(pd.DataFrame(zeilen, columns=spalten))


def hinweistabelle(hinweise: Sequence[Hinweis], *, max_anzahl_betroffen: int = 10) -> pd.DataFrame:
    """Die Befunde zur Datenlage, mit den betroffenen Projekten in der letzten Spalte."""
    return _ohne_index(
        pd.DataFrame(
            [
                {
                    "Hinweis": hinweis.text,
                    "Betroffen": hinweis.anzahl or "",
                    "Projekte": ", ".join(str(i) for i in hinweis.betroffene[:max_anzahl_betroffen])
                    + (" …" if hinweis.anzahl > max_anzahl_betroffen else ""),
                }
                for hinweis in hinweise
            ],
            columns=HINWEISSPALTEN,
        ),
    )


def monatsbeschriftung(monat: tuple[int, int]) -> str:
    jahr, monatsnummer = monat
    return f"{MONATSNAMEN[monatsnummer - 1]} {jahr}"


def anteil_fakturierbarer_arbeit_tabelle(
    bandbreiten: Sequence[FakturierbareArbeitBandbreite],
) -> pd.DataFrame:
    """Dieselben Zahlen wie
    :func:`~umsatzprognose.darstellung.diagramme.anteil_fakturierbarer_arbeit`, zum
    Nachlesen: Minimum, Durchschnitt und Maximum je Monat, ueber alle Personen mit
    gebuchter Zeit."""
    return pd.DataFrame(
        {
            "Monat": [monatsbeschriftung((b.jahr, b.monat)) for b in bandbreiten],
            "fakturierende Personen": [b.anzahl_personen for b in bandbreiten],
            "Min": [prozent(b.minimum, nachkommastellen=1) for b in bandbreiten],
            "Ø": [prozent(b.durchschnitt, nachkommastellen=1) for b in bandbreiten],
            "Max": [prozent(b.maximum, nachkommastellen=1) for b in bandbreiten],
        },
    )


def anmeldungstabelle(verlauf: Anmeldungsverlauf, kategorien: Kategorisierung) -> pd.DataFrame:
    """Teilnehmendenzahl je Kategorie und Monat, mit einer Summenspalte je Kategorie und
    einer abschliessenden Gesamt-Zeile je Monat - der Drilldown hinter der Gesamtzahl
    aus :func:`~umsatzprognose.darstellung.diagramme.anmeldungsverlauf`, fuer die
    statische Ansicht (Skript-Export). Die
    Webapp zeigt denselben Drilldown stattdessen interaktiv und feiner aufgeschluesselt
    (siehe :meth:`~umsatzprognose.domaene.anmeldung.Anmeldungsverlauf.
    gliederung_je_kategorie` und ``webapp/templates/schulungen.html``).

    Eine Kategorie je Zeile statt (wie in einer frueheren Fassung) ein Monat je Zeile -
    das haelt die Zeilenzahl unabhaengig von der Laenge des betrachteten Zeitraums fest.

    ``kategorien`` bildet Kategoriename auf die zugehoerigen Schulungstypen ab (siehe
    Moduldocstring von :mod:`umsatzprognose.domaene.anmeldung`) - typischerweise eine
    im Skript gepflegte, frei aenderbare Zuordnung, keine Konstante dieser
    Funktion. Die Zeilen ergeben sich aus den uebergebenen Kategorien (in ihrer
    Reihenfolge, plus ``KATEGORIE_SONSTIGE`` am Ende) statt einer festen Konstante.
    """
    je_kategorie = verlauf.je_monat_und_kategorie(kategorien)
    monate = verlauf.monate
    beschriftungen = [monatsbeschriftung(monat) for monat in monate]
    werte_je_kategorie: dict[str, dict[str, int]] = {}
    zeilen = []
    for kategorie, je_monat in je_kategorie.items():
        werte = {
            beschriftung: je_monat.get(monat, 0)
            for monat, beschriftung in zip(monate, beschriftungen, strict=True)
        }
        werte_je_kategorie[kategorie] = werte
        zeilen.append(
            {
                "Kategorie": kategorie,
                **{beschriftung: wert or "" for beschriftung, wert in werte.items()},
                "Summe": sum(werte.values()) or "",
            },
        )
    gesamt = {
        beschriftung: sum(werte[beschriftung] for werte in werte_je_kategorie.values())
        for beschriftung in beschriftungen
    }
    zeilen.append(
        {
            "Kategorie": "Gesamt",
            **{beschriftung: wert or "" for beschriftung, wert in gesamt.items()},
            "Summe": sum(gesamt.values()) or "",
        },
    )
    spalten = ["Kategorie", *beschriftungen, "Summe"]
    return _ohne_index(pd.DataFrame(zeilen, columns=spalten))


def projekte_ohne_budget(projekte: Iterable[tuple[str, str]]) -> pd.DataFrame:
    return _ohne_index(
        pd.DataFrame(
            [{"Projekt": name, "Grund": grund} for name, grund in projekte],
            columns=PROJEKT_OHNE_BUDGET_SPALTEN,
        ),
    )


@dataclass(frozen=True, slots=True)
class Aufklappzeile:
    """Eine Zeile einer :class:`Aufklapptabelle`.

    ``tiefe`` ist 0 fuer die Hauptzeile (hier ein Kunde) und 1 fuer eine Unterzeile
    (ein Projekt); ``kinder_ids`` nennt die Ids der unmittelbaren Unterzeilen, leer bei
    einer Zeile ohne Unterzeilen. ``zellen`` stehen schon formatiert unter den
    Spalten der Tabelle, ohne die erste (Namens-)Spalte.
    """

    id: str
    name: str
    tiefe: int
    zellen: tuple[str, ...]
    kinder_ids: tuple[str, ...] = ()

    @property
    def hat_kinder(self) -> bool:
        return bool(self.kinder_ids)


@dataclass(frozen=True, slots=True)
class Aufklapptabelle:
    """Eine Tabelle, deren Hauptzeilen ihre Unterzeilen auf- und zuklappen.

    ``spalten`` sind die Kopfzeilen **nach** der Namensspalte, ``zeilen`` in
    Darstellungsreihenfolge (jede Hauptzeile unmittelbar vor ihren Unterzeilen).
    """

    namensspalte: str
    spalten: tuple[str, ...]
    zeilen: tuple[Aufklappzeile, ...]


def _kundenname(kunde: Kunde | None) -> str:
    return str(kunde) if kunde else OHNE_KUNDE


def _gebucht_zellen(anteil: Umsatzanteil) -> tuple[str, ...]:
    """Je Monat der gebuchte Betrag (leer bei 0), dahinter die Summe ueber den Horizont."""
    return (
        *(euro(betrag, nachkommastellen=0) if betrag else "" for betrag in anteil.gebucht),
        euro(sum(anteil.gebucht, Decimal(0)), nachkommastellen=0),
    )


def _simuliert_zellen(anteil: Umsatzanteil) -> tuple[str, ...]:
    """Je Monat ``Minimum - Maximum (Mittelwert)``, leer ohne simulierten Umsatz."""
    return tuple(
        f"{euro(spanne.minimum, nachkommastellen=0)} - "
        f"{euro(spanne.maximum, nachkommastellen=0)} "
        f"({euro(spanne.mittelwert, nachkommastellen=0)})"
        if _hat_simuliert(spanne)
        else ""
        for spanne in anteil.simuliert
    )


def _hat_simuliert(spanne: Umsatzspanne) -> bool:
    return bool(spanne.maximum or spanne.mittelwert)


def _aufklapptabelle(
    prognose: Prognose,
    *,
    praefix: str,
    hat_wert: Callable[[Umsatzanteil], bool],
    gewicht: Callable[[Umsatzanteil], Decimal],
    zellen: Callable[[Umsatzanteil], tuple[str, ...]],
    zusatzspalten: tuple[str, ...] = (),
) -> Aufklapptabelle:
    """Je Kunde eine Zeile, groesster ``gewicht`` zuerst, mit einer Unterzeile je Projekt,
    wenn der Kunde mehrere Projekte hat.

    Nur Kunden und Projekte, fuer die ``hat_wert`` zutrifft, kommen vor - ein Kunde ohne
    Wert in genau dieser Tabelle (etwa ohne Buchung in der Gebucht-Tabelle) fehlt dort
    ganz, ebenso ein Projekt ohne eigenen Wert unter seinem Kunden. Hat ein Kunde danach
    nur ein Projekt, klappt nichts auf: das Projekt steht stattdessen in Klammern hinter
    dem Kundennamen.
    """
    zeilen: list[Aufklappzeile] = []
    kunden = sorted(
        (k for k in prognose.umsatz_je_kunde() if hat_wert(k.anteil)),
        key=lambda k: (-gewicht(k.anteil), _kundenname(k.kunde)),
    )
    for i, kunde in enumerate(kunden):
        kunde_id = f"{praefix}-{i}"
        projekte = sorted(
            (p for p in kunde.projekte if hat_wert(p.anteil)),
            key=lambda p: (-gewicht(p.anteil), p.name),
        )
        mehrere = len(projekte) > 1
        kinder = [f"{kunde_id}-{j}" for j in range(len(projekte))] if mehrere else []
        name = _kundenname(kunde.kunde)
        if len(projekte) == 1:
            name = f"{name} ({projekte[0].name})"
        zeilen.append(
            Aufklappzeile(kunde_id, name, 0, zellen(kunde.anteil), tuple(kinder)),
        )
        if mehrere:
            zeilen.extend(
                Aufklappzeile(kind_id, projekt.name, 1, zellen(projekt.anteil))
                for kind_id, projekt in zip(kinder, projekte, strict=True)
            )
    monate = tuple(monatsbeschriftung(m) for m in prognose.horizontmonate())
    return Aufklapptabelle(KUNDE_SPALTE, (*monate, *zusatzspalten), tuple(zeilen))


def gebucht_je_kunde(prognose: Prognose) -> Aufklapptabelle:
    """Bereits gebuchter Umsatz je Kunde und Prognosemonat, groesster Betrag zuerst.

    Die Aufteilung der Spalte "Nicht abgerechnet" der Monatstabelle im Prognosehorizont
    auf Kunden und ihre Projekte (siehe :meth:`~umsatzprognose.domaene.Prognose.
    umsatz_je_kunde`); die letzte Spalte summiert den ganzen Horizont. Ohne Prognose eine
    Tabelle ohne Zeilen.
    """
    return _aufklapptabelle(
        prognose,
        praefix="gebucht",
        hat_wert=lambda anteil: any(anteil.gebucht),
        gewicht=lambda anteil: sum(anteil.gebucht, Decimal(0)),
        zellen=_gebucht_zellen,
        zusatzspalten=("Summe",),
    )


def simuliert_je_kunde(prognose: Prognose) -> Aufklapptabelle:
    """Zusaetzlich simulierter Umsatz je Kunde und Prognosemonat, groesster zuerst.

    Jede Zelle zeigt ``Minimum - Maximum (Mittelwert)`` (siehe
    :class:`~umsatzprognose.domaene.prognose.Umsatzspanne`), sortiert nach der Summe der
    Mittelwerte ueber den Horizont. Ohne Prognose eine Tabelle ohne Zeilen.
    """
    return _aufklapptabelle(
        prognose,
        praefix="simuliert",
        hat_wert=lambda anteil: any(_hat_simuliert(s) for s in anteil.simuliert),
        gewicht=lambda anteil: sum((s.mittelwert for s in anteil.simuliert), Decimal(0)),
        zellen=_simuliert_zellen,
    )


def umsatz_ohne_budget(zeilen: Iterable[tuple[Monatsumsatz, Monatsumsatz, int]]) -> pd.DataFrame:
    """Umsatz aktiver Projekte ohne Budget je Monat, samt Anteil am Gesamtumsatz und
    einer abschliessenden Zeile ``Gesamt`` (Summen, Anteil am Gesamtumsatz)."""
    zeilen = list(zeilen)
    ohne = sum((o.umsatz for o, _, _ in zeilen), Decimal(0))
    gesamt = sum((g.umsatz for _, g, _ in zeilen), Decimal(0))

    def zeile(monat: str, ohne_budget: Decimal, alle: Decimal, anzahl: object) -> dict[str, str]:
        return {
            "Monat": monat,
            "Ohne Budget": euro(ohne_budget),
            "Gesamt": euro(alle),
            "Anteil": prozent(float(ohne_budget / alle)) if alle else "",
            "Projekte": str(anzahl),
        }

    return _ohne_index(
        pd.DataFrame(
            [
                *(zeile(g.beschriftung, o.umsatz, g.umsatz, anzahl) for o, g, anzahl in zeilen),
                zeile("Summe", ohne, gesamt, ""),
            ],
            columns=UMSATZ_OHNE_BUDGET_SPALTEN,
        ),
    )
