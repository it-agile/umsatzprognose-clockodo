"""Web-Frontend.

Kein eigener Baustein und keine eigene Fachlogik: dieses Paket ist nur ein Konsument von
:class:`umsatzprognose.darstellung.dashboard.Dashboard`. Siehe CLAUDE.md, Abschnitt
"Web-Frontend".

Es gibt keine eigene Benutzerverwaltung. Alle Besucher sehen denselben, periodisch
aktualisierten Stand aus genau einer Clockodo-/Google-Sheets-Anbindung (siehe
:mod:`.cache`), serverseitig gerendert.

Gehoert zum optionalen ``web``-Extra (siehe ``pyproject.toml``): ``fastapi``/
``uvicorn`` sind keine Basisabhaengigkeit, weil nur dieses Paket sie braucht.
"""
