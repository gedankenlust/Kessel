# Kessel — DESIGN.md (verbindlich)

> **Source of Truth:** `design-system/tokens.json`. Diese Datei erklärt die Regeln, die Werte
> stehen dort. Umgesetzt sind sie in `src/kessel/theme.py`; `tests/test_theme.py` prüft, dass
> beide übereinstimmen und alle Texte lesbar sind.
> Aktueller Stand: **v3.0 Glut** (2026-12-25).

## 1. Idee

Unter einem Kessel brennt Feuer. **Glut** ist Graphit mit einem einzigen glühenden Akzent: ruhig,
präzise, wie ein gutes Werkzeug. Das Orange zeigt, wo etwas passiert, und sonst nichts. Eine
Schrift für alles, eine Schreibmaschinenschrift für Fakten. Der Kessel **köchelt** weiter: in
Spinnern, Ladetexten und Leerzuständen.

## 2. Regeln

**Do**
- Genau EIN Akzent: Primäraktion, Fokus, aktive Zustände, Links, Quellen.
- **Geist** für Titel, Text und Buttons. **Geist Mono** nur für kurze Fakten: Quellen, Themen,
  Anzahl, Prozent.
- Radien: Cards 10, Controls 8, Badges 6. Trennung über Haarlinien und Weißraum.
- Sidebar in beiden Modi dunkel. Aktiver Eintrag: helles Feld, Icon in `railAccent`.
- Hell und Dunkel gleichwertig pflegen; jede neue Farbe in beiden Modi in `tokens.json`.
- Auf der Karte glühen Themen umso stärker, je mehr sie enthalten.
- Kontrast mindestens WCAG AA. Animation weich und selten, `KESSEL_REDUCED_MOTION` respektieren.

**Don't**
- Keine Serifen, keine Versalien, keine gesperrte Schrift, auch nicht auf Buttons.
- Keine Verläufe, kein Glas, kein Noise, keine Schatten auf Cards.
- Keine zweite Akzentfarbe. Grün und Rot nur für Status.
- Keine warmen Creme- oder Brauntöne: Die Grautöne sind neutral bis leicht kühl.
- Keine Emojis, weder als Icon noch im Text. Geist Mono nie für ganze Sätze.

## 3. Farben verwenden

| Token | Verwendung | Nicht verwenden für |
|-------|------------|---------------------|
| `bg` / `surface` | Canvas / Cards, Dialoge, Antworten | — |
| `tonal` | Inputs, eigene Chat-Blase, Badges, Hover | Borders |
| `text` / `textMuted` / `textSubtle` | Primär / Sekundär / Platzhalter | — |
| `hairline` | 1-px-Linien | Fokus |
| `accent` | Text und Linien in Akzentfarbe, Fokus, Spinner | Große Flächen |
| `accentFill` / `onAccent` | Gefüllte Primary-Buttons | Sekundäre Aktionen |
| `accentTint` | Quellen-Chips, markierte Textstelle, heiße Themen | Hover auf Buttons |
| `success` / `error` | Status | Dekor |
| `rail*` | Nur die Sidebar | Andere Flächen |

`accent` ist im hellen Modus dunkler als `accentFill`, damit auch kleine Schrift lesbar bleibt.

## 4. Bausteine

- **Buttons**: eine gefüllte Primäraktion pro Ansicht, sonst `secondary` (Kontur) oder `ghost`.
  Gefährliches ist `dangerOutline`: nur Kontur und Schrift in `error`.
- **Menü (`QMenu`)**: mehrere Aktionen pro Zeile gehören in ein „…"-Menü.
- **Lesefläche (`QTextEdit#reader`)**: `surface` mit Haarlinie, die gesuchte Stelle in `accentTint`.
- **Eigene Chat-Blase**: so breit wie ihr Text, höchstens 520 px. Chat-Spalte höchstens 720 px.
- **Leerzustand**: Simmer-Dots, Titel, ein Satz, keine Illustration.
- **Sprache**: „du", direkt und knapp, immer Deutsch und Englisch.
- **App-Icon und Logo** bleiben: die Kessel-Silhouette, 36 px in der Sidebar.

Qt kennt keine CSS-Variablen, deshalb gibt es keine `tokens.css`. QSS kann weder Schatten noch
`outline`; Fokus entsteht über `border`.

## Änderungshistorie

| Datum | Parameter | Alt → Neu | Anlass |
|-------|-----------|-----------|--------|
| 2026-12-25 | Gesamt | v2.1 Editorial Warm (Creme, Terracotta, Fraunces/Archivo) → v3.0 Glut (Graphit, Orange, Geist) | Farben und Schriften wirkten unpassend |
| 2026-07-21 | A3 | Editorial-Brutalismus → Editorial Warm (Archetyp) | „zu hart/kalt, noch zu generisch" |
| 2026-07-21 | B2 | Tinte/Papier (rotstichig) → warmes Creme/Tinte | Archetyp editorial-warm |
| 2026-07-21 | B3 | Burgund `#A62639` → Terracotta `#C05A2E` | Farbwelt neu |
| 2026-07-21 | C1/C2 | Archivo überall → Fraunces-Headings + Archivo-Body | Preset-Kern |
| 2026-07-21 | C4 | Titel 26 px → 30 px Serif | Preset, Magazin-Anmutung |
| 2026-07-21 | D2 | ausgewogen → luftig (werkzeugtauglich) | Preset |
| 2026-07-21 | E1 | scharf 0–2 px → rund 8–12 px | „zu hart"; User > Preset |
| 2026-07-21 | E3 | Gradients + Haarlinien → keine Gradients | Preset: Stilbruchgefahr |
| 2026-07-21 | F2 | knackig 80–150 ms → weich 300–400 ms | Preset |
| 2026-07-21 | F4 | — → „Kessel köchelt" (Spinner, Ladetexte, Empty States) | „noch zu generisch" |
| 2026-07-21 | G1/G2/G3 | scharfe Komponenten → gerundet (10/12 px) | Folge aus E1 |
| 2026-07-21 | I3 | Rail 56 px + Index 200 px → eine 224-px-Tinte-Sidebar (Icon+Label) | „3 Spalten, 2 Logos" |
| 2026-07-21 | Logo | Gradient-„K" → Original-Kessel-Logo 36 px | User-Korrektur |
| 2026-12-25 | G1 | gefüllter Lösch-Button → `dangerOutline` | Löschen war lauter als Speichern |
| 2026-07-22 | Sidebar-Kontrast | `railIcon` `#9A8878` → `#CBBCAF` | Inaktive Labels kaum lesbar |
