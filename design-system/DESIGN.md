# Kessel — DESIGN.md (verbindlich)

> **Source of Truth:** `design-system/tokens.json`. Diese Datei erklärt die Regeln;
> die Werte stehen in `tokens.json`. Bei Konflikten gewinnt `tokens.json`.
> Aktueller Stand: **v2.1 Editorial Warm** (Update vom 2026-07-21, siehe Änderungshistorie).

---

## 1. Manifest

Kessel ist ein lokales Wissenswerkzeug und fühlt sich an wie eines: **Editorial Warm**.
Warmes Creme-Papier, Terracotta als einziger Akzent, Fraunces-Serifen mit
Magazin-Anmutung für Titel und Statements, Archivo für alles Funktionale. Eine einzige
tintenschwarze Sidebar rahmt den Inhalt wie ein Einband. Ecken sind rund (8–12 px),
Tiefe entsteht über Haarlinien und Weißraum — niemals über Schatten oder Gradients.
Und der Namenspaten lebt: Der Kessel **köchelt** — in Spinnern, Ladetexten und
Leerzuständen. Die App soll aussehen wie ein gut gesetztes Magazin über dein Wissen,
nicht wie ein generiertes Admin-Panel.

## 2. Parameter-Matrix (Vollständigkeitsbeweis)

| # | Parameter | Entscheidung | Herkunft |
|---|-----------|--------------|----------|
| A1 | Projekttyp & Zweck | PySide6-Desktop-App (Qt Widgets), lokale RAG-Wissensapp | Kontext |
| A2 | Zielgruppe | Power-User/Wissensarbeiter, tägliche Desktop-Nutzung | bestätigt (v2) |
| A3 | Markenpersönlichkeit | **Editorial Warm** (Archetyp): warm, hochwertig, typografisch | User-Antwort (Update 2026-07-21) |
| A4 | Bestehende Vorgaben | Kessel-App-Icon/Logo (Kessel-Silhouette) bleibt, 36 px in Sidebar | User-Antwort |
| A5 | Referenzen | Keine konkreten | User-Antwort (v2) |
| B1 | Theme-Modus | Light + Dark, folgt macOS-System; Dark = warme Tinte | User-Antwort (Update 2026-07-21) |
| B2 | Neutraltöne | Warmes Creme (`#F7F2EB`) / warme Tinte (`#171210`), kein Reinst-Schwarz | Preset editorial-warm, bestätigt |
| B3 | Akzent | **Terracotta** `#C05A2E` (Dark `#E08A5C`), EIN Akzent | User-Antwort (Update 2026-07-21) |
| B4 | Flächenstrategie | Neutral mit sparsamem warmen Akzent; Sidebar immer warme Tinte | Preset + User bestätigt |
| B5 | Semantische Farben | Warm-gedeckt (`#5A7A4A` / `#B3402F`), nur Status | bestätigte Ableitung |
| B6 | Kontrast | WCAG AA | bestätigte Ableitung |
| C1 | Heading-Font | **Fraunces** (Serif mit Charakter), 600, keine Laufweiten-Tricks | User-Antwort (Update 2026-07-21) |
| C2 | Body/Pairing | Kontrastpaar: Fraunces-Headings + **Archivo**-Body | User-Antwort (Update 2026-07-21) |
| C3 | Mono | Keine eigene Mono-Font; System-Mono nur für Code-Blöcke | bestätigte Ableitung |
| C4 | Typo-Skala | Deutliche Sprünge: Titel 30 px Serif, Body 15 px | Preset editorial-warm, bestätigt |
| C5 | Auszeichnung | Uppercase-Labels (Archivo, ls +0,09 em) + tabellarische Ziffern | bestätigt (v2) |
| C6 | Font-Bundle | Fraunces + Archivo aus `assets/fonts/` (OFL), kein Systemfont-Default | User-Antwort |
| D1 | Spacing-Raster | 4/8-px-Raster | bestätigte Ableitung |
| D2 | Dichte | Luftig, werkzeugtauglich (spürbar mehr Weißraum als v2.0) | Preset + User bestätigt |
| D3 | Content-Breite | Chat-/Lesespalte max. 720 px | bestätigte Ableitung |
| D4 | Geräteklassen | Fenster kompakt (~1100 px) / groß (≥1400 px) | bestätigte Ableitung |
| E1 | Eckenradius | **Rund: Cards 12, Controls 10, Badges 8** — keine scharfen Ecken, keine Pills | User-Antwort (Update 2026-07-21, gewinnt über Preset) |
| E2 | Elevation | Flach + Haarlinien + Weißraum; Schatten nur für echte Overlays | Preset + bestätigt |
| E3 | Dekor | **Keine Gradients, kein Glass, kein Noise**; Haarlinien + Papierwärme | Preset editorial-warm, bestätigt |
| E4 | Ikonografie | Outline-SVG, 1,5 px, geometrisch; keine Emojis | bestätigt (v2) |
| F1 | Motion-Umfang | Dezent | bestätigt (v2) |
| F2 | Motion-Charakter | **Weich: 300–400 ms ease-out** | Preset editorial-warm, bestätigt |
| F3 | Hover/Focus | Hover = Tonwechsel; Focus = 2-px-Akzentlinie; Reduced Motion Pflicht | bestätigte Ableitung |
| F4 | Signature-Element | **Der Kessel köchelt**: Blubber-Spinner (Terracotta), „Köchelt …"-Ladetexte, Simmer-Dots in Empty States | User-Antwort (Update 2026-07-21) |
| F5 | Scroll-Choreografie | Entfällt (Desktop-App, keine Scroll-Seite) | — |
| G1 | Buttons | Primary gefüllt (accentFill), uppercase, radius 10; Secondary outline-hairline; Ghost | bestätigt, gerundet (Update) |
| G2 | Formulare | Filled, tonig, radius 10; Fokus = 1-px-Akzent-Rahmen | bestätigt, gerundet (Update) |
| G3 | Cards | Flach, hairline, radius 12, kein Schatten; Zurückhaltung statt grauer Boxen | Preset + User bestätigt |
| G4 | Navigation | Siehe I3 | — |
| H1 | Microcopy | „Du", direkt & knapp, keine Emojis | bestätigt (v2) |
| H2 | Sprachen | Deutsch + Englisch (System-Locale) | Kontext |
| H3 | Accessibility | AA, Fokus sichtbar, Body ≥ 13 px | bestätigte Ableitung |
| I1 | Plattform/Stack | macOS, PySide6 (QSS) | Kontext |
| I2 | Plattformtreue | Eigenständig (eigene Identität vor HIG) | bestätigt (v2) |
| I3 | Navigationsarchitektur | **Eine 224-px-Tinte-Sidebar**: Logo+Titel (36 px), Nav = Icon+Label je Zeile, Theme/Settings unten | User-Antwort (2026-07-21, löst Rail+Index ab) |
| I4 | Systemintegration | Theme folgt System; feste Typoskala; keine Haptik | bestätigte Ableitung |
| I5 | Native vs. Custom | Custom Controls; native Dialoge (Datei-Picker) bleiben | bestätigte Ableitung |
| I6 | Listen/Leerzustände | Luftig; Empty States: Simmer-Dots + Serif-Statement | Preset + F4 (Update) |
| I7 | App-Icon | Bestehendes Kessel-Icon bleibt (Einfärben offen) | User-Antwort |

## 3. Do’s / Don’ts (prüfbare Regeln)

**Do**
- Genau EIN Akzent (Terracotta) — nur für Interaktion, Fokus, aktive Zustände, Links.
- Fraunces für Titel/Statements, Archivo für alles Funktionale.
- Radien konsequent: Cards 12, Controls 10, Badges 8.
- Haarlinien + Weißraum als Trennung; Sidebar immer warme Tinte (`#1C1410`).
- Köchel-Motiv: Spinner-Blubbern, „Köchelt …"-Ladetexte, Simmer-Dots in Leerzuständen.
- Motion weich (300–400 ms ease-out); Reduced Motion respektieren.
- Light UND Dark pflegen — jede neue Farbe in beiden Dicts in `tokens.json`.

**Don’t**
- Keine Gradients, kein Glassmorphism, kein Noise — Papierwärme trägt allein.
- Kein Burgund, Teal, Indigo — Terracotta ist der einzige Akzent.
- Keine scharfen Ecken (0–4 px), keine Pills.
- Keine Schatten auf Cards/Panels. Overlay-Schatten nur: Toast, Dialog, Popover.
- Keine Emojis als Icons. Keine Emojis in Microcopy.
- Kein Systemfont-Fallback als Default — Fraunces + Archivo werden gebündelt.
- Serifen-Headlines NICHT sperren/uppercasen (Laufweite normal, Groß-/Kleinschreibung).

## 4. Token-Verwendungsregeln

### Warum es keine `tokens.css` gibt

Kessel rendert keine Weboberfläche, sondern Qt Widgets. Qt verwendet QSS und unterstützt
keine CSS Custom Properties wie `var(--accent)`. Eine `tokens.css` würde deshalb weder von
der App geladen noch eine technische Wirkung haben. `tokens.json` bleibt die einzige
plattformneutrale Quelle; `src/kessel/theme.py` übersetzt die semantischen Werte in die
Light-/Dark-Dictionaries und das von Qt verwendete QSS.

| Token | Verwendung | Nicht verwenden für |
|-------|------------|---------------------|
| `bg` | App-Canvas (Creme/Tinte) | Cards |
| `surface` | Cards, Dialoge, AI-Bubbles | Canvas |
| `tonal` | Inputs, Hover-Flächen, User-Bubbles | Borders |
| `text` / `textMuted` / `textSubtle` | Primär / Sekundär / Meta & Platzhalter | — |
| `hairline` | Alle 1-px-Linien, Dividers, Card-Borders | Fokus |
| `accent` | Fokusrahmen, aktive Nav-Kante, Links, Badge-Text, Spinner | Flächen, Idle-States |
| `accentFill` / `onAccent` | Gefüllte Primary-Buttons | Sekundär-Aktionen |
| `accentTint` | Badge-/Chip-Flächen | Hover auf Buttons |
| `success` / `error` | Status (Toast, Badge, Validierung) | Dekor |
| `rail*` | Nur die Tinte-Sidebar | Andere Flächen |

## 5. Komponenten-Rezepte (QSS / PySide6)

Qt-QSS ist CSS-ähnlich mit Lücken: kein `letter-spacing` (im Code via
`QFont::setLetterSpacing`, nur für Archivo-Labels/Buttons), kein `box-shadow`
(Overlays via `QGraphicsDropShadowEffect`), kein `outline` (Fokus via `border`).
Die fertige Implementierung liegt in `src/kessel/theme.py`.

```css
/* Primary Button — gefüllt, rund, uppercase (Archivo) */
QPushButton {
  background-color: #A64A24;        /* accentFill */
  color: #FFFFFF;
  border: 2px solid transparent;
  border-radius: 10px;
  padding: 11px 22px;
  font-weight: 700;
  font-size: 12px;
}
QPushButton:hover { background-color: #8F3E1E; }
QPushButton:focus { border: 2px solid #C05A2E; }

/* Input — filled tonal, Fokus = Akzent-Rahmen */
QLineEdit {
  background-color: #F0E8DC;        /* tonal */
  border: 1px solid transparent;
  border-radius: 10px;
  padding: 12px 15px;
  font-size: 15px;
}
QLineEdit:focus {
  background-color: #FFFDF9;        /* surface */
  border: 1px solid #C05A2E;
}

/* Card — flach, Haarlinie, rund */
QFrame#card {
  background-color: #FFFDF9;
  border: 1px solid #E5DACB;
  border-radius: 12px;
}

/* Seitentitel — Fraunces, keine Laufweiten-Tricks */
QLabel#headerPageTitle {
  font-family: "Fraunces", Georgia, serif;
  font-size: 30px;
  font-weight: 600;
}

/* Sidebar — immer warme Tinte */
QFrame#sidebarFrame { background-color: #1C1410; border: none; }
QPushButton#navButton {
  color: #9A8878;                   /* railIcon */
  border-left: 2px solid transparent;
  text-align: left;
}
QPushButton#navButton:checked {
  background-color: rgba(247,240,232,0.08);
  border-left: 2px solid #E08A5C;   /* accent auf Tinte */
  color: #F7F0E8;
}
```

### Ergänzungen (2026-12-25)

- **Menü (`QMenu`)**: `surface`, Haarlinie, Radius 8, ausgewählte Zeile `tonal`. Mehrere Aktionen
  pro Zeile gehören in ein „…"-Menü statt in wiederholte Buttons.
- **Lesefläche (`QTextEdit#reader`)**: `surface` mit Haarlinie, Radius 12; die gesuchte Stelle ist
  mit `accentTint` hinterlegt.
- **Gefährliche Aktion (`QPushButton#dangerOutline`)**: nur Kontur und Schrift in `error`, keine
  gefüllte Fläche. Gefüllt ist allein die Primäraktion.
- **Eigene Chat-Blase**: so breit wie ihr Text, höchstens 520 px.

## 6. Interview-Protokoll (Referenz)

**v2.0** (2026-07-18, Protokoll v2): Editorial-Brutalismus — Burgund `#A62639`,
Tinte/Papier, scharfe Ecken, Archivo. Freigegeben und umgesetzt.

**v2.1** (2026-07-21, Protokoll v3, Update-Flow mit Archetyp `editorial-warm`):
Anlass: Layout & Aufbau, Farbwelt, „zu hart/kalt", „noch zu generisch".
Entscheidungen: Archetyp Editorial Warm; Ecken rund 8–12 px (User gewinnt über
Preset 0–4 px); Signature F4 „Kessel köchelt"; Terracotta ersetzt Burgund;
Fraunces (Headings) + Archivo (Body); beide Themes folgen System, Dark = warme
Tinte; Gradients gestrichen; Motion weich 300–400 ms; Dichte luftiger; Navigation:
eine einzige Tinte-Sidebar mit Icon+Label je Zeile (ersetzt Rail + Index-Spalte);
Logo 36 px neben Titel (Oberkante Titel = Unterkante Tagline).
Preset-Ableitungen bestätigt: B2, B4, C4, D2, E2, E3, F2, G3. Kein Immersive-Katalog.

## Änderungshistorie

| Datum | Parameter | Alt → Neu | Anlass |
|-------|-----------|-----------|--------|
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
