# Kessel — DESIGN.md (verbindlich)

> **Source of Truth:** `design-system/tokens.json`. Diese Datei erklärt die Regeln;
> die Werte stehen in `tokens.json`. Bei Konflikten gewinnt `tokens.json`.
> Ersetzt vollständig das alte StyleSeed-System (`STYLESEED.md`, `design-system/kessel/`).

---

## 1. Manifest

Kessel ist ein lokales Wissenswerkzeug und sieht aus wie eins: **Editorial-Brutalismus**.
Tintenschwarze Rail, Papier-Fläche, ein einziger Burgund-Akzent. Scharfe Ecken überall,
Tiefe entsteht durch Farbzonen und Haarlinien — niemals durch Schatten. Eine Schrift,
Archivo, trägt jede Ebene: gesperrte 11-px-Kapitälchen für Meta, enge fette Headlines,
tabellarische Ziffern für alles Zählbare. Die App soll aussehen wie ein gut gesetztes
Dossier, nicht wie eine generierte SaaS-UI. Jede Fläche ist entweder Papier, Tinte oder
Burgund — es gibt keine vierte dekorative Farbe.

## 2. Parameter-Matrix (Vollständigkeitsbeweis A1–I7)

| # | Parameter | Entscheidung | Herkunft |
|---|-----------|--------------|----------|
| A1 | Projekttyp & Zweck | PySide6-Desktop-App (Qt Widgets), lokale RAG-Wissensapp | Kontext |
| A2 | Zielgruppe | Power-User/Wissensarbeiter, tägliche Desktop-Nutzung | bestätigte Ableitung |
| A3 | Markenpersönlichkeit | Mutig & eigenständig („award-würdig“, anti-generisch) | User-Antwort |
| A4 | Bestehende Vorgaben | Kessel-App-Icon bleibt, wird auf neue Farbwelt eingefärbt | User-Antwort |
| A5 | Referenzen | Keine konkreten — Richtung aus Antworten abgeleitet | User-Antwort |
| B1 | Theme-Modus | Light + Dark, folgt macOS-System | User-Antwort |
| B2 | Neutraltöne | Tintenschwarz (warm/rotstichig), Papier als Gegenpol | User-Antwort |
| B3 | Akzent | Tiefes Burgund/Crimson `#A62639` (Dark: `#E0556B`), EIN Akzent | User-Antwort |
| B4 | Flächenstrategie | Zweifarbige Flächenlogik: Rail immer Tinte, Arbeitsfläche Papier/Tinte | User-Antwort |
| B5 | Semantische Farben | Gedeckt (`#2F7D4F` / `#B3402F`), nur für Status | bestätigte Ableitung |
| B6 | Kontrast | WCAG AA | bestätigte Ableitung |
| C1 | Heading-Font | Neo-Grotesk, eng & fett (Archivo 700/800, negatives Letterspacing) | User-Antwort |
| C2 | Body/Pairing | Eine Familie für alles: Archivo | User-Antwort |
| C3 | Mono | Keine eigene Mono-Font; System-Mono nur für Code-Blöcke | bestätigte Ableitung |
| C4 | Typo-Skala | Moderat (Basis 14, Titel 26) | User-Antwort |
| C5 | Auszeichnung | Uppercase-Labels (ls +0,09 em) + tabellarische Ziffern | User-Antwort |
| C6 | Webfonts/Bundle | Archivo als Datei gebündelt (`assets/fonts/`), kein Systemfont-Default | User-Antwort |
| D1 | Spacing-Raster | 4/8-px-Raster (4·8·12·16·20·28·40) | bestätigte Ableitung |
| D2 | Dichte | Ausgewogen (Listenzeilen ~32–36 px) | User-Antwort |
| D3 | Content-Breite | Chat-/Lesespalte max. 720 px | bestätigte Ableitung |
| D4 | Geräteklassen | Fenster kompakt (~1100 px) / groß (≥1400 px) | bestätigte Ableitung |
| E1 | Eckenradius | Scharf: 0 px (Obergrenze 2 px) | User-Antwort |
| E2 | Elevation | Flach + Farbzonen; Schatten nur für echte Overlays | User-Antwort |
| E3 | Dekor | Gradients (nur Burgund→Tinte-Bar/Hero) + Haarlinien-Raster | User-Antwort |
| E4 | Ikonografie | Outline-SVG, 1,5 px, geometrisch, eckige Kappen; keine Emojis | User-Antwort |
| F1 | Motion-Umfang | Dezent (Hover/Focus/Zustandswechsel) | User-Antwort |
| F2 | Motion-Charakter | Knackig: 80–150 ms, ease-out | User-Antwort |
| F3 | Hover/Focus | Hover = Tonwechsel; Focus = 2-px-Akzentlinie; Reduced Motion respektiert | bestätigte Ableitung |
| G1 | Buttons | Solid, scharf, uppercase (Primary = accentFill) | User-Antwort |
| G2 | Formulare | Filled, tonig; Fokus = 2-px-Akzent-Grundlinie | User-Antwort |
| G3 | Cards | Flach, scharf, Haarlinie oder Ton-in-Ton, kein Schatten | bestätigte Ableitung |
| G4 | Navigation | Siehe I3 | — |
| H1 | Microcopy | „Du“, direkt & knapp, keine Emojis | User-Antwort |
| H2 | Sprachen | Deutsch + Englisch (System-Locale) | Kontext |
| H3 | Accessibility | AA, Fokus immer sichtbar, Body ≥ 13 px, Caption ≥ 12 px | bestätigte Ableitung |
| I1 | Plattform/Stack | macOS, PySide6 (QSS) | Kontext |
| I2 | Plattformtreue | Komplett eigenständig (eigene Identität vor HIG) | User-Antwort |
| I3 | Navigationsarchitektur | 56-px-Icon-Rail (immer Tinte) + Index-Spalte + Omnibox ⌘K | User-Antwort |
| I4 | Systemintegration | Theme folgt System; feste Typoskala; keine Haptik (Desktop) | bestätigte Ableitung |
| I5 | Native vs. Custom | Custom Controls für Identität; native Dialoge (Datei-Picker) bleiben | bestätigte Ableitung |
| I6 | Listen/Leerzustände | Ausgewogene Dichte; Empty States typografisch, keine Illustration | bestätigte Ableitung |
| I7 | App-Icon | Bestehendes Icon auf Burgund/Tinte einfärben | User-Antwort |

## 3. Do’s / Don’ts (prüfbare Regeln)

**Do**
- Genau EIN Akzent (`accent`) — nur für Interaktion, Fokus, aktive Zustände, Links.
- Tiefe über Farbzonen (`bg` / `surface` / `tonal`) und 1-px-`hairline` aufbauen.
- Rail immer `rail` (`#141011`) — in beiden Themes. Das ist die zweifarbige Flächenlogik.
- Meta-Ebenen (Sektions-Labels, Badges, Buttons): uppercase, ls +0,09 em, 600–700.
- Alle Zähler/Timestamps/Token-Stats mit tabellarischen Ziffern (`QFont` oder `font-variant-numeric`).
- Gradient (`color.gradient`) nur: 3-px-Akzent-Bar, Hero-Fläche, Rail-Logo.
- Empty States: `pageTitle`-Statement + eine Caption-Zeile.
- Light UND Dark pflegen — jede neue Farbe in beiden Dicts in `tokens.json`.

**Don’t**
- Keine Schatten auf Cards/Panels/Listen. Overlay-Schatten nur: Toast, Dialog, Popover.
- Kein `border-radius` > 0 (max. 2 px, wenn Qt es erzwingt). Keine Pills.
- Kein Teal, kein Indigo, keine zweite Dekor-Farbe, kein Orange „zur Abwechslung“.
- Keine Emojis als Icons (Outline-SVG 1,5 px). Keine Emojis in Microcopy.
- Keine dekorativen Illustrationen/Bilder in Leerzuständen.
- Kein Systemfont-Fallback als ausgelieferter Default — Archivo wird gebündelt.
- Erfolg/Fehler nie als Dekor: `success`/`error` nur für Status-Semantik.

## 4. Token-Verwendungsregeln

| Token | Verwendung | Nicht verwenden für |
|-------|------------|---------------------|
| `bg` | App-Canvas, Fensterhintergrund | Cards |
| `surface` | Cards, Dialoge, sheets | Canvas |
| `tonal` | Gefüllte Inputs, Hover-Flächen, User-Chat-Bubbles | Borders |
| `text` / `textMuted` / `textSubtle` | Primär / Sekundär / Meta & Platzhalter | — |
| `hairline` | Alle 1-px-Linien, Dividers, Card-Borders | Fokus |
| `accent` | Fokuslinien, aktive Nav, Links, Badge-Text, Grundlinie im Input-Fokus | Flächen, Idle-States |
| `accentFill` / `onAccent` | Gefüllte Primary-Buttons | Sekundär-Aktionen |
| `accentTint` | Badge-Flächen, dezente Akzent-Hintergründe | Hover auf Buttons |
| `success` / `error` | Status (Toast, Badge, Validierung) | Dekor, Buttons (außer destruktiv) |
| `rail*` | Nur die 56-px-Rail | Andere Flächen |
| `gradient` | Akzent-Bar, Hero, Rail-Logo | Buttons, Text, Cards |

## 5. Komponenten-Rezepte (QSS / PySide6)

Qt-QSS ist CSS-ähnlich, aber nicht vollständig: kein `letter-spacing` in allen Widgets
(für Labels stattdessen Text in Kapitälchen + Abstand per ` ` oder `QFont::setLetterSpacing`),
kein `box-shadow` (Overlays über `QGraphicsDropShadowEffect`), kein `outline`
(Fokus über `border`). Die fertige Implementierung liegt in `src/kessel/theme.py`.

```css
/* Primary Button — solid, scharf, uppercase */
QPushButton[role="primary"] {
  background-color: #A62639;        /* accentFill */
  color: #FFFFFF;                   /* onAccent */
  border: none;
  padding: 12px 22px;
  font-weight: 700;
  font-size: 12px;
  /* Text wird im Code uppercased + QFont::setLetterSpacing(QFont::PercentageSpacing, 109) */
}
QPushButton[role="primary"]:hover { background-color: #8C1F30; }   /* accentFillHover */
QPushButton[role="primary"]:focus { border: 2px solid #E0556B; }

/* Secondary Button */
QPushButton[role="secondary"] {
  background: transparent; color: #191314; border: 1px solid #191314;
  padding: 12px 22px; font-weight: 700; font-size: 12px;
}
QPushButton[role="secondary"]:hover { background-color: #ECE5E1; } /* tonal */

/* Input — filled, tonig, Fokus-Grundlinie */
QLineEdit {
  background-color: #ECE5E1;        /* tonal */
  border: 1px solid transparent;
  border-bottom: 1px solid #E0D8D3; /* hairline */
  padding: 10px 12px;
  font-size: 14px;
  selection-background-color: #A62639;
}
QLineEdit:focus { border-bottom: 2px solid #A62639; }              /* accent */

/* Card — flach, Haarlinie */
QFrame[role="card"] {
  background-color: #FFFFFF;        /* surface */
  border: 1px solid #E0D8D3;        /* hairline */
  border-radius: 0;
}

/* Label (Meta) — uppercase, gesperrt, 11 px/600 */
QLabel[role="label"] { color: #9A8F92; font-size: 11px; font-weight: 600; }

/* Badge */
QLabel[role="badge"] {
  background-color: #F3E4E6;        /* accentTint */
  color: #A62639;
  padding: 2px 8px; font-size: 10px; font-weight: 700;
}

/* Rail — immer Tinte */
QFrame[role="rail"] { background-color: #141011; border: none; }
QToolButton[role="rail"] { background: transparent; border: none; padding: 10px; }
QToolButton[role="rail"]:hover { background-color: rgba(244,238,239,0.06); }
QToolButton[role="rail"]:checked {
  background-color: rgba(244,238,239,0.08);
  border-left: 2px solid #E0556B;   /* accent (Dark-Wert, da Rail immer dunkel) */
}
```

**Letterspacing-Mapping (Qt):**
- Headlines −0,02 em → `QFont::setLetterSpacing(QFont::PercentageSpacing, 98)`
- Labels +0,09 em → `QFont::setLetterSpacing(QFont::PercentageSpacing, 109)` + `text.upper()`

## 6. Interview-Protokoll (Referenz)

Design-Interview vom 2026-07-18, geführt nach `core/INTERVIEW.md` v2 (Modus A).

- **Vorgehen:** Kompletter Neustart; StyleSeed (Teal/Inter/weiche Radien) wird ersetzt.
- **Motivation:** „Zu generisch / KI-Look“ — Farbe, Typografie, Dichte & Raum sollen neu;
  Ziel: eine App, „die einen Award bekommen hat“.
- **Persönlichkeit:** Mutig & eigenständig. Keine konkreten Referenzprodukte.
- **Farbe:** Burgund/Crimson-Akzent, tintenschwarze Neutrals, zweifarbige Flächenlogik,
  Light + Dark folgen dem System.
- **Typo:** Neo-Grotesk eng & fett, eine Familie für alles (→ Archivo, gebündelt),
  moderate Skala, Uppercase-Labels + tabellarische Ziffern.
- **Layout/Form:** Ausgewogene Dichte, scharfe Ecken (0–2 px), flach mit Farbzonen,
  Gradients + Haarlinien-Raster erlaubt.
- **Motion:** Dezent, knackig & schnell.
- **Komponenten:** Buttons solid/scharf/uppercase; Inputs filled/tonig.
- **Ton/Nav/Icon:** Du, direkt & knapp; Haarlinien-Rail; komplett eigenständig von HIG;
  Outline-Icons 1,5 px geometrisch; bestehendes App-Icon wird eingefärbt.
- **Bestätigte Ableitungen:** Zielgruppe Power-User; gedeckte Semantik; WCAG AA;
  4/8-Raster; Chat-Spalte 720 px; flache scharfe Cards; typografische Empty States;
  System-Mono nur für Code; Custom Controls + native Dialoge.
- **Freigabe:** `preview.html` am 2026-07-18 ohne Änderungen übernommen.
