"""Tests fuer schulungen.schulungen: Parsing und Repository, ohne Netzzugriff.

Kein Test spricht mit der echten Google Sheets API - statt eines echten
``GoogleSheetsClient`` bekommt das Repository einen Fake mit derselben
``werte()``-Schnittstelle. Alle Beispielwerte (IDs, Beträge, Jahre) sind frei erfunden.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from conftest import FakeTabellenClient
from umsatzprognose.schulungen.schulungen import (
    AKTIV_VAR,
    SchulungenRepository,
    _benoetigte_jahre,
    _jahr_spalte_ermitteln,
    _pivot_monat,
    _zeilen_zu_anmeldungen,
    _zeilen_zu_einnahmen,
    _zeilen_zu_pivot_anmeldungen,
    _zeilen_zu_terminen,
    schulungen_aktiv,
)

KOPFZEILE = ["Schulung", "Jahr", "Monat", "Trainer", "Umsatz gesamt", "Bemerkungen"]

# Die Spalte "TN Zahl" kommt zweimal vor: einmal als Gesamtsumme
# direkt vor "Umsatz gesamt" (hier Index 4), einmal in der Gruppe mit "Max
# Zahl"/"Restplätze"/"Auslastung" (hier Index 7) - beide tragen laut Beobachtung am
# Jahrgang 2024 denselben Wert.
KOPFZEILE_ANMELDUNGEN = [
    "Schulung",
    "Jahr",
    "Monat",
    "Trainer",
    "TN Zahl",
    "Umsatz gesamt",
    "Bemerkungen",
    "TN Zahl",
    "Max Zahl",
    "Restplätze",
    "Auslastung",
    "Präsenz/Online",
]


def test_zeilen_zu_terminen_findet_spalten_ueber_die_kopfzeile() -> None:
    zeilen = [
        KOPFZEILE,
        ["Python-Grundkurs", "2026", "10", "A. Beispiel", "1.500,00 €", ""],
        ["Python-Grundkurs", "2026", "10", "B. Beispiel", "750,00 €", "abgesagt"],
    ]
    termine = _zeilen_zu_terminen(zeilen)
    assert [(t.jahr, t.monat, t.umsatz) for t in termine] == [
        (2026, 10, Decimal("1500.0")),
        (2026, 10, Decimal("750.0")),
    ]


def test_zeilen_zu_terminen_ueberspringt_zeilen_ohne_jahr_oder_monat() -> None:
    zeilen = [KOPFZEILE, ["Python-Grundkurs", "", "", "", "0,00 €", ""]]
    assert _zeilen_zu_terminen(zeilen) == []


def test_zeilen_zu_terminen_ohne_zeilen_ist_leer() -> None:
    assert _zeilen_zu_terminen([]) == []


def test_zeilen_zu_terminen_wirft_bei_fehlenden_spalten() -> None:
    with pytest.raises(ValueError, match="Umsatz gesamt"):
        _zeilen_zu_terminen([["Schulung", "Jahr"]])


def test_zeilen_zu_terminen_findet_kopfzeile_hinter_einer_vorausgehenden_zeile() -> None:
    """Eine Zeile ohne alle Pflichtspalten geht der eigentlichen Kopfzeile voraus - die
    Suche darf nicht bei Zeile 0 aufgeben."""
    vorausgehende_zeile = ["Übersicht", "Monat", "", "", "", ""]
    zeilen = [
        vorausgehende_zeile,
        KOPFZEILE,
        ["Python-Grundkurs", "2026", "10", "A. Beispiel", "1.500,00 €", ""],
    ]
    termine = _zeilen_zu_terminen(zeilen)
    assert [(t.jahr, t.monat, t.umsatz) for t in termine] == [(2026, 10, Decimal("1500.0"))]


def test_jahr_spalte_ermitteln_nimmt_die_kopfzeilen_spalte_wenn_vorhanden() -> None:
    assert _jahr_spalte_ermitteln({"Schulung": 0, "Jahr": 1, "Monat": 2}) == 1


def test_jahr_spalte_ermitteln_faellt_ohne_kopfzeilen_spalte_auf_die_erste_spalte_zurueck() -> None:
    """Beobachtet am Jahrgang 2024: die erste Spalte trägt dort "x^" statt "Jahr"."""
    assert _jahr_spalte_ermitteln({"Monat": 1, "Schulung": 2}) == 0


def test_zeilen_zu_terminen_findet_jahr_spalte_trotz_vertipptem_kopfzeilentext() -> None:
    """Wie beim Jahrgang 2024 beobachtet: die erste Spalte trägt einen Vertipper ("x^")
    statt "Jahr" - die Jahr-Spalte gilt trotzdem als die erste Spalte des Blatts."""
    kopfzeile = ["x^", "Monat", "Schulung", "Trainer", "Datum", "Umsatz gesamt", "Bemerkungen"]
    zeilen = [kopfzeile, ["2024", "10", "Scrum Master", "A. Beispiel", "", "1.500,00 €", ""]]
    termine = _zeilen_zu_terminen(zeilen)
    assert [(t.jahr, t.monat, t.umsatz) for t in termine] == [(2024, 10, Decimal("1500.0"))]


def test_zeilen_zu_anmeldungen_findet_spalten_ueber_die_kopfzeile() -> None:
    zeilen = [
        KOPFZEILE_ANMELDUNGEN,
        [
            "Scrum Master",
            "2026",
            "10",
            "A. Beispiel",
            "1",
            "1.500,00 €",
            "",
            "12",
            "15",
            "3",
            "80%",
            "Präsenz",
        ],
    ]
    anmeldungen = _zeilen_zu_anmeldungen(zeilen)
    assert [
        (a.jahr, a.monat, a.schulungstyp, a.teilnehmendenzahl, a.format) for a in anmeldungen
    ] == [
        (2026, 10, "Scrum Master", 12, "Präsenz"),
    ]


def test_zeilen_zu_anmeldungen_nimmt_die_zuletzt_stehende_tn_zahl_spalte() -> None:
    """Erste und zweite "TN Zahl"-Spalte unterscheiden sich hier bewusst, damit der Test
    eine Verwechslung aufdeckt - in der Praxis tragen beide denselben Wert."""
    zeilen = [
        KOPFZEILE_ANMELDUNGEN,
        ["Kurs A", "2026", "10", "", "1", "0,00 €", "", "9", "10", "1", "90%", "Präsenz"],
    ]
    [anmeldung] = _zeilen_zu_anmeldungen(zeilen)
    assert anmeldung.teilnehmendenzahl == 9


def test_zeilen_zu_anmeldungen_liest_datum_spalte() -> None:
    kopfzeile = [*KOPFZEILE_ANMELDUNGEN, "Datum"]
    zeilen = [
        kopfzeile,
        [
            "KSI",
            "2022",
            "2",
            "A. Beispiel",
            "1",
            "0,00 €",
            "",
            "12",
            "15",
            "3",
            "80%",
            "Präsenz",
            "07.-08.02.2022",
        ],
    ]
    [anmeldung] = _zeilen_zu_anmeldungen(zeilen)
    assert anmeldung.datum == "07.-08.02.2022"


def test_zeilen_zu_anmeldungen_ohne_datum_spalte_bleibt_datum_leer() -> None:
    """Wie ``Präsenz/Online`` keine Pflichtspalte fuer die Kopfzeilensuche - fehlt sie in
    einem Jahrgang, bleibt nur ``Anmeldung.datum`` leer."""
    [anmeldung] = _zeilen_zu_anmeldungen(
        [
            KOPFZEILE_ANMELDUNGEN,
            [
                "KSI",
                "2022",
                "2",
                "A. Beispiel",
                "1",
                "0,00 €",
                "",
                "12",
                "15",
                "3",
                "80%",
                "Präsenz",
            ],
        ],
    )
    assert anmeldung.datum == ""


def test_zeilen_zu_anmeldungen_ohne_format_spalte_bleibt_format_leer() -> None:
    """ "Präsenz/Online" ist anders als Monat/Schulungstyp/TN-Zahl keine Pflichtspalte
    fuer die Kopfzeilensuche (analog zu "Kostenerfassung" in kosten.py) - fehlt sie in
    einem Jahrgang, faellt nur Anmeldung.format leer aus, statt den gesamten
    Anmeldungsverlauf dieses Jahres ueber eine fehlgeschlagene Kopfzeilensuche
    auszuschliessen."""
    kopfzeile_ohne_format = KOPFZEILE_ANMELDUNGEN[:-1]
    zeilen = [
        kopfzeile_ohne_format,
        [
            "Scrum Master",
            "2026",
            "10",
            "A. Beispiel",
            "1",
            "1.500,00 €",
            "",
            "12",
            "15",
            "3",
            "80%",
        ],
    ]
    [anmeldung] = _zeilen_zu_anmeldungen(zeilen)
    assert anmeldung.format == ""


def test_zeilen_zu_anmeldungen_ueberspringt_zeilen_ohne_jahr_oder_monat() -> None:
    zeilen = [
        KOPFZEILE_ANMELDUNGEN,
        ["Kurs A", "", "", "", "", "0,00 €", "", "", "", "", "", ""],
    ]
    assert _zeilen_zu_anmeldungen(zeilen) == []


def test_zeilen_zu_anmeldungen_leere_teilnehmendenzahl_zaehlt_als_null() -> None:
    """Eine leere Zelle in der TN-Zahl-Spalte steht fuer 0 Anmeldungen, nicht fuer eine
    fehlende Zeile - sonst wuerde ein Schulungstyp mit ausschliesslich leeren TN-Zahl-
    Zellen in diesem Zeitraum unbemerkt ganz aus dem Anmeldungsverlauf verschwinden."""
    zeilen = [
        KOPFZEILE_ANMELDUNGEN,
        ["Kurs A", "2026", "10", "", "", "0,00 €", "", "", "", "", "", ""],
    ]
    [anmeldung] = _zeilen_zu_anmeldungen(zeilen)
    assert (anmeldung.jahr, anmeldung.monat, anmeldung.teilnehmendenzahl) == (2026, 10, 0)


def test_zeilen_zu_anmeldungen_findet_jahr_spalte_trotz_vertipptem_kopfzeilentext() -> None:
    kopfzeile = [
        "x^",
        "Monat",
        "Schulung",
        "Trainer",
        "Datum",
        "TN Zahl",
        "Umsatz gesamt",
        "Präsenz/Online",
    ]
    zeilen = [kopfzeile, ["2024", "10", "Scrum Master", "", "", "12", "1.500,00 €", "Online"]]
    [anmeldung] = _zeilen_zu_anmeldungen(zeilen)
    assert (
        anmeldung.jahr,
        anmeldung.monat,
        anmeldung.schulungstyp,
        anmeldung.teilnehmendenzahl,
        anmeldung.format,
    ) == (2024, 10, "Scrum Master", 12, "Online")


def test_zeilen_zu_anmeldungen_ohne_zeilen_ist_leer() -> None:
    assert _zeilen_zu_anmeldungen([]) == []


def test_zeilen_zu_anmeldungen_wirft_bei_fehlenden_spalten() -> None:
    with pytest.raises(ValueError, match="TN Zahl"):
        _zeilen_zu_anmeldungen([["Schulung", "Jahr", "Monat"]])


def test_zeilen_zu_anmeldungen_findet_kopfzeile_hinter_einer_vorausgehenden_zeile() -> None:
    vorausgehende_zeile = ["Übersicht", "Monat", "", "", "", "", "", "", "", "", "", ""]
    zeilen = [
        vorausgehende_zeile,
        KOPFZEILE_ANMELDUNGEN,
        ["Kurs A", "2026", "10", "", "1", "0,00 €", "", "9", "10", "1", "90%", "Präsenz"],
    ]
    [anmeldung] = _zeilen_zu_anmeldungen(zeilen)
    assert (anmeldung.jahr, anmeldung.monat, anmeldung.teilnehmendenzahl) == (2026, 10, 9)


def test_anmeldungsverlauf_laden_fuehrt_mehrere_jahre_zusammen() -> None:
    client = FakeTabellenClient(
        {
            "sheet-2022": [
                KOPFZEILE_ANMELDUNGEN,
                [
                    "Scrum Master",
                    "2022",
                    "3",
                    "",
                    "1",
                    "1.000,00 €",
                    "",
                    "4",
                    "10",
                    "6",
                    "40%",
                    "Präsenz",
                ],
            ],
            "sheet-2023": [
                KOPFZEILE_ANMELDUNGEN,
                [
                    "Scrum Master",
                    "2023",
                    "1",
                    "",
                    "1",
                    "2.000,00 €",
                    "",
                    "6",
                    "10",
                    "4",
                    "60%",
                    "Präsenz",
                ],
            ],
        },
    )
    repository = SchulungenRepository(client, {2022: "sheet-2022", 2023: "sheet-2023"})
    verlauf = repository.anmeldungsverlauf_laden([2022, 2023])

    assert verlauf.je_monat() == {(2022, 3): 4, (2023, 1): 6}
    assert verlauf.abbildungshinweise == ()


def test_anmeldungsverlauf_laden_meldet_fortschritt_je_jahr_mit_kumulierter_anzahl() -> None:
    client = FakeTabellenClient(
        {
            "sheet-2022": [
                KOPFZEILE_ANMELDUNGEN,
                [
                    "Scrum Master",
                    "2022",
                    "3",
                    "",
                    "1",
                    "1.000,00 €",
                    "",
                    "4",
                    "10",
                    "6",
                    "40%",
                    "Präsenz",
                ],
            ],
            "sheet-2023": [
                KOPFZEILE_ANMELDUNGEN,
                [
                    "Scrum Master",
                    "2023",
                    "1",
                    "",
                    "1",
                    "2.000,00 €",
                    "",
                    "6",
                    "10",
                    "4",
                    "60%",
                    "Präsenz",
                ],
            ],
        },
    )
    repository = SchulungenRepository(client, {2022: "sheet-2022", 2023: "sheet-2023"})
    gemeldet: list[str] = []

    repository.anmeldungsverlauf_laden([2022, 2023], fortschritt=gemeldet.append)

    assert gemeldet == [
        "1 Anmeldungen bis 2022 geladen",
        "2 Anmeldungen bis 2023 geladen",
    ]


def test_anmeldungsverlauf_laden_meldet_fortschritt_auch_fuer_ein_fehlendes_jahr() -> None:
    repository = SchulungenRepository(FakeTabellenClient({}), {})
    gemeldet: list[str] = []

    repository.anmeldungsverlauf_laden([2022], fortschritt=gemeldet.append)

    assert gemeldet == ["0 Anmeldungen bis 2022 geladen"]


def test_anmeldungsverlauf_laden_meldet_nicht_konfiguriertes_jahr_als_hinweis() -> None:
    repository = SchulungenRepository(FakeTabellenClient({}), {})
    verlauf = repository.anmeldungsverlauf_laden([2022])

    assert verlauf.anmeldungen == ()
    assert len(verlauf.abbildungshinweise) == 1
    assert "2022" in verlauf.abbildungshinweise[0].text


@pytest.mark.parametrize(
    ("stichtag", "horizont_monate", "erwartet"),
    [
        (date(2026, 9, 15), 3, (2026,)),
        (date(2026, 11, 1), 3, (2026, 2027)),
        (date(2026, 12, 1), 1, (2026,)),
    ],
)
def test_benoetigte_jahre(stichtag: date, horizont_monate: int, erwartet: tuple[int, ...]) -> None:
    assert _benoetigte_jahre(stichtag, horizont_monate) == erwartet


def test_laden_fuehrt_mehrere_jahre_zusammen() -> None:
    client = FakeTabellenClient(
        {
            "sheet-2026": [KOPFZEILE, ["Kurs A", "2026", "12", "", "1.000,00 €", ""]],
            "sheet-2027": [KOPFZEILE, ["Kurs B", "2027", "1", "", "2.000,00 €", ""]],
        },
    )
    repository = SchulungenRepository(client, {2026: "sheet-2026", 2027: "sheet-2027"})
    plan = repository.laden(stichtag=date(2026, 11, 1), horizont_monate=3)

    assert plan.umsatz_je_monat([(2026, 12), (2027, 1)]) == [1000.0, 2000.0]
    assert plan.hinweise([(2026, 12), (2027, 1)]) == ()


def test_laden_mit_leerer_datei_liefert_keine_termine_und_keinen_hinweis() -> None:
    client = FakeTabellenClient({"sheet-2026": [KOPFZEILE]})
    repository = SchulungenRepository(client, {2026: "sheet-2026"})
    plan = repository.laden(stichtag=date(2026, 9, 15), horizont_monate=1)

    assert plan.termine == ()
    assert plan.abbildungshinweise == ()


def test_laden_meldet_nicht_konfiguriertes_jahr_als_hinweis() -> None:
    repository = SchulungenRepository(FakeTabellenClient({}), {})
    plan = repository.laden(stichtag=date(2026, 9, 15), horizont_monate=1)

    assert len(plan.abbildungshinweise) == 1
    assert "2026" in plan.abbildungshinweise[0].text
    assert "KOSTEN_SHEET_IDS" in plan.abbildungshinweise[0].text


def test_laden_meldet_lesefehler_als_hinweis_statt_absturz() -> None:
    client = FakeTabellenClient({"sheet-2026": RuntimeError("kein Zugriff")})
    repository = SchulungenRepository(client, {2026: "sheet-2026"})
    plan = repository.laden(stichtag=date(2026, 9, 15), horizont_monate=1)

    assert plan.termine == ()
    assert len(plan.abbildungshinweise) == 1
    assert "2026" in plan.abbildungshinweise[0].text


KOPFZEILE_EINNAHMEN = ["Jahr", "Monat", "SUM von Preis", "Gesamt"]


def test_zeilen_zu_einnahmen_fuellt_das_jahr_aus_der_ersten_monatszeile_auf() -> None:
    zeilen = [
        KOPFZEILE_EINNAHMEN,
        ["2026", "11", "1000", "1000"],
        ["", "12", "2.000,50", "2.000,50"],
        ["2027", "1", "300 €", "300 €"],
        ["", "Gesamtergebnis", "3300", ""],
    ]
    assert [(t.jahr, t.monat, t.umsatz) for t in _zeilen_zu_einnahmen(zeilen)] == [
        (2026, 11, Decimal("1000")),
        (2026, 12, Decimal("2000.50")),
        (2027, 1, Decimal("300")),
    ]


def test_zeilen_zu_einnahmen_wirft_bei_fehlenden_spalten() -> None:
    with pytest.raises(ValueError, match="SUM von Preis"):
        _zeilen_zu_einnahmen([["Jahr", "Monat"]])


def _repository_mit_neuem_sheet(neu: list[list[str]] | Exception) -> SchulungenRepository:
    client = FakeTabellenClient(
        {
            "sheet-2026": [KOPFZEILE, ["Kurs A", "2026", "10", "", "1.000,00 €", ""]],
            "sheet-neu": neu,
        },
    )
    return SchulungenRepository(client, {2026: "sheet-2026"}, neues_sheet_id="sheet-neu")


def test_laden_nimmt_ab_dem_stichtag_monate_aus_dem_neuen_sheet() -> None:
    repository = _repository_mit_neuem_sheet(
        [KOPFZEILE_EINNAHMEN, ["2026", "10", "9999", ""], ["", "11", "500", ""]],
    )
    plan = repository.laden(stichtag=date(2026, 10, 1), horizont_monate=2)

    assert plan.umsatz_je_monat([(2026, 10), (2026, 11)]) == [Decimal("1000"), Decimal("500")]
    assert plan.abbildungshinweise == ()


def test_laden_liest_alte_dateien_nicht_mehr_ab_dem_neuen_stichtag() -> None:
    repository = _repository_mit_neuem_sheet([KOPFZEILE_EINNAHMEN, ["2026", "12", "700", ""]])
    plan = repository.laden(stichtag=date(2026, 12, 3), horizont_monate=1)

    assert [(t.schluessel, t.umsatz) for t in plan.termine] == [((2026, 12), Decimal("700"))]


def test_laden_liest_neues_sheet_nicht_vor_dem_stichtag() -> None:
    repository = _repository_mit_neuem_sheet(RuntimeError("darf nicht gelesen werden"))
    plan = repository.laden(stichtag=date(2026, 9, 15), horizont_monate=1)

    assert plan.abbildungshinweise == ()
    assert [t.umsatz for t in plan.termine] == [Decimal("1000")]


def test_laden_meldet_unlesbares_neues_sheet_als_hinweis() -> None:
    repository = _repository_mit_neuem_sheet(RuntimeError("kein Zugriff"))
    plan = repository.laden(stichtag=date(2026, 12, 3), horizont_monate=1)

    assert plan.termine == ()
    assert len(plan.abbildungshinweise) == 1
    assert "SCHULUNGEN_SHEET_ID" in plan.abbildungshinweise[0].text


def test_schulungen_aktiv_ist_ohne_gesetzte_variable_aus(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(AKTIV_VAR, raising=False)
    assert schulungen_aktiv(use_dotenv=False) is False


def test_schulungen_aktiv_ist_bei_true_an(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(AKTIV_VAR, "true")
    assert schulungen_aktiv(use_dotenv=False) is True


KOPFZEILE_PIVOT_ANMELDUNGEN = [
    "Anmeldedatum - Jahr-Monat",
    "Kürzel",
    "COUNTA von E-Mail Teilnehmer ",
]


@pytest.mark.parametrize(
    ("label", "erwartet"),
    [
        ("2026-Nov.", (2026, 11)),
        ("2026-März", (2026, 3)),
        ("2026-Juli", (2026, 7)),
        ("2026-Sept.", (2026, 9)),
        ("2026-Nov. gesamt", None),
        ("19.05 über Mail", None),
        ("Gesamtsumme", None),
    ],
)
def test_pivot_monat(label: str, erwartet: tuple[int, int] | None) -> None:
    assert _pivot_monat(label) == erwartet


def test_zeilen_zu_pivot_anmeldungen_fuellt_den_monat_auf_und_ueberspringt_summen() -> None:
    zeilen = [
        KOPFZEILE_PIVOT_ANMELDUNGEN,
        ["2026-Nov.", "KSD", "2"],
        ["", "PL", "3"],
        ["2026-Nov. gesamt", "", "5"],
        ["2026-Dez.", "KSD", "1"],
        ["2026-Dez. gesamt", "", "1"],
        ["19.05 über Mail", "KSD", "9"],
        ["", "PL", "9"],
        ["Gesamtsumme", "", "20"],
    ]
    anmeldungen = _zeilen_zu_pivot_anmeldungen(zeilen)

    assert [(a.jahr, a.monat, a.schulungstyp, a.teilnehmendenzahl) for a in anmeldungen] == [
        (2026, 11, "KSD", 2),
        (2026, 11, "PL", 3),
        (2026, 12, "KSD", 1),
    ]


def test_zeilen_zu_pivot_anmeldungen_wirft_bei_fehlenden_spalten() -> None:
    with pytest.raises(ValueError, match="Kürzel"):
        _zeilen_zu_pivot_anmeldungen([["Anmeldedatum - Jahr-Monat"]])


def test_anmeldungsverlauf_nimmt_ab_dem_stichtag_den_pivot() -> None:
    client = FakeTabellenClient(
        {
            "sheet-2026": [
                [*KOPFZEILE_ANMELDUNGEN],
                ["Kurs A", "2026", "10", "", "4", "1.000,00 €", "", "4", "", "", "", "Online"],
                ["Kurs A", "2026", "11", "", "9", "1.000,00 €", "", "9", "", "", "", "Online"],
            ],
            "sheet-neu": [KOPFZEILE_PIVOT_ANMELDUNGEN, ["2026-Nov.", "KSD", "2"]],
        },
    )
    repository = SchulungenRepository(client, {2026: "sheet-2026"}, neues_sheet_id="sheet-neu")
    verlauf = repository.anmeldungsverlauf_laden([2026])

    assert [(a.monat, a.schulungstyp, a.teilnehmendenzahl) for a in verlauf.anmeldungen] == [
        (10, "Kurs A", 4),
        (11, "KSD", 2),
    ]
    assert verlauf.abbildungshinweise == ()


def test_anmeldungsverlauf_liest_pivot_nicht_fuer_jahre_davor() -> None:
    client = FakeTabellenClient(
        {
            "sheet-2025": [
                KOPFZEILE_ANMELDUNGEN,
                ["Kurs A", "2025", "11", "", "4", "1.000,00 €", "", "4", "", "", "", "Online"],
            ],
            "sheet-neu": RuntimeError("darf nicht gelesen werden"),
        },
    )
    repository = SchulungenRepository(client, {2025: "sheet-2025"}, neues_sheet_id="sheet-neu")
    verlauf = repository.anmeldungsverlauf_laden([2025])

    assert [a.teilnehmendenzahl for a in verlauf.anmeldungen] == [4]
    assert verlauf.abbildungshinweise == ()


def test_anmeldungsverlauf_meldet_unlesbaren_pivot_als_hinweis() -> None:
    client = FakeTabellenClient({"sheet-neu": RuntimeError("kein Zugriff")})
    repository = SchulungenRepository(client, {}, neues_sheet_id="sheet-neu")
    verlauf = repository.anmeldungsverlauf_laden([2026])

    assert any("SCHULUNGEN_SHEET_ID" in h.text for h in verlauf.abbildungshinweise)
