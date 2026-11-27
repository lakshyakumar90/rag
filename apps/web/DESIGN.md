---
name: RAG Workspace
description: A card-led instrument panel for grounded document answers
colors:
  light-bg: "#f6f7f9"
  dark-bg: "#000000"
  surface: "#ffffff"
  surface-dark: "#0a0a0a"
  raised-dark: "#141414"
  ink: "#15171c"
  ink-dark: "#ffffff"
  muted: "#626a78"
  muted-dark: "#a3a3a3"
  border: "#e4e7ed"
  border-dark: "#2b2b2b"
  accent: "#4f46e5"
  accent-dark: "#ffffff"
  success: "#177245"
  warning: "#a35b06"
  destructive: "#c3332a"
  tile-blue: "#2f6fed"
  tile-violet: "#7c4ddb"
  tile-amber: "#b8730d"
  tile-green: "#16805a"
  tile-rose: "#cf4568"
  tile-slate: "#5b6575"
  tile-blue-dark: "#e5e5e5"
  tile-violet-dark: "#d4d4d4"
  tile-amber-dark: "#c4c4c4"
  tile-green-dark: "#b4b4b4"
  tile-rose-dark: "#a3a3a3"
  tile-slate-dark: "#8a8a8a"
typography:
  micro: { fontFamily: "Geist Sans", fontSize: "10px", fontWeight: 600 }
  caption: { fontFamily: "Geist Sans", fontSize: "11px", fontWeight: 400 }
  label: { fontFamily: "Geist Sans", fontSize: "12px", fontWeight: 500 }
  body: { fontFamily: "Geist Sans", fontSize: "13px", fontWeight: 400 }
  body-lg: { fontFamily: "Geist Sans", fontSize: "14px", fontWeight: 400 }
  lead: { fontFamily: "Geist Sans", fontSize: "15px", fontWeight: 400 }
  lead-lg: { fontFamily: "Geist Sans", fontSize: "16px", fontWeight: 400 }
  section-sm: { fontFamily: "Geist Sans", fontSize: "17px", fontWeight: 600 }
  section: { fontFamily: "Geist Sans", fontSize: "18px", fontWeight: 600 }
  subtitle: { fontFamily: "Geist Sans", fontSize: "22px", fontWeight: 600 }
  heading: { fontFamily: "Geist Sans", fontSize: "24px", fontWeight: 600 }
  heading-lg: { fontFamily: "Geist Sans", fontSize: "26px", fontWeight: 600 }
  title: { fontFamily: "Geist Sans", fontSize: "28px", fontWeight: 600 }
  title-lg: { fontFamily: "Geist Sans", fontSize: "30px", fontWeight: 600 }
  title-xl: { fontFamily: "Geist Sans", fontSize: "32px", fontWeight: 600 }
  display: { fontFamily: "Geist Sans", fontSize: "36px", fontWeight: 600 }
  display-lg: { fontFamily: "Geist Sans", fontSize: "40px", fontWeight: 600 }
  display-xl: { fontFamily: "Geist Sans", fontSize: "56px", fontWeight: 600 }
  display-2xl: { fontFamily: "Geist Sans", fontSize: "64px", fontWeight: 600 }
  mono: { fontFamily: "Geist Mono", fontSize: "11px", fontWeight: 400 }
rounded:
  sm: "6px"
  control: "9px"
  panel: "16px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "20px"
  xl: "32px"
  section: "64px"
components:
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.light-bg}"
    rounded: "{rounded.control}"
    padding: "10px 20px"
  button-accent:
    backgroundColor: "{colors.accent}"
    textColor: "#ffffff"
    rounded: "{rounded.control}"
    padding: "10px 18px"
  panel:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.panel}"
    padding: "20px"
  icon-tile:
    backgroundColor: "color-mix(10% tile, surface)"
    textColor: "{colors.tile-blue}"
    rounded: "{rounded.control}"
---

# Design System: RAG Workspace

## Overview

**Creative North Star: "The Evidence Desk."**

A workspace that looks like a well-kept desk: pale canvas, white panels, small
pools of color where a category or a state needs to be recognized instantly.
The interface is card-led but never decorative — every tile, tint and rule
carries either identity, status or navigation. The rejected reference is the
bare monochrome console that hid progress behind a single text label.

## Colors

A warm neutral ground, one indigo action color, and six muted tints reserved
for small icon tiles. Tints never fill whole page regions and never appear as
text on their own; status colors are semantic only.

- **Canvas** `#f6f7f9` / `#090b0f`, **Panel** `#ffffff` / `#11141a`
- **Ink** `#15171c` / `#f2f4f8`, **Muted** `#626a78` / `#9aa3b2`
- **Hairline** `#e4e7ed` / `#272c36`
- **Accent** `#4f46e5` / `#8d93ff` — primary action, active navigation, focus,
  current pipeline step.
- **Tiles** blue, violet, amber, green, rose, slate — used at 10% fill with a
  15% inset ring and the full tint as the icon color. Dark mode drops every
  tint to a grayscale step and the accent to white: the dark theme is strictly
  black and white, with no blue or other chroma.

## Typography

Geist Sans for everything; Geist Mono only for slugs, counts, bytes and keys.
Large marketing headlines run to 64px at 600 weight with -0.04em tracking;
product headings stop at 30px. Line lengths for prose stay at 65–75ch.

## Layout

The authenticated shell has a 248px left rail on desktop with grouped
navigation and a bottom user card; the main column starts after it with 32px
horizontal padding. Below 1024px the rail collapses into a sticky top bar and a
five-slot bottom tab bar whose fifth item opens a menu for the remaining pages.
The landing page uses a 1280px max width with a two-column hero.

## Elevation & Depth

Depth is one authored card shadow with a 1–2px offset and a soft 24–36px blur.
Flat panels use a hairline border only. No nested card borders inside a panel;
inset blocks use a tinted background and a hairline rule.

## Shapes

16px panels, 9px controls and tiles, 6px menu items, pills for status and
counts. Icon strokes are consistently 1.8–2.1px.

## Components

- **IconTile** — one of six tints, three sizes (32/40/48px), always paired with
  a lucide icon from the same stroke family.
- **Panel** — white surface, hairline border, 16px radius, one soft shadow.
- **Button** — solid ink or accent, outline and ghost; 13px medium weight.
- **IngestionTimeline** — connected check/active/pending nodes. Done nodes are
  accent-filled checks; the active node pulses; factual sub-lines appear only
  under the active step. Counts are always real API values.
- **Rows** — name on the first line, mono metadata on the second, actions right.

## Do's and Don'ts

- Do label every illustrative number in marketing previews.
- Do keep the same icon tint for the same concept across screens.
- Do keep progress honest: never invent a percentage, duration or claim.
- Do not use gradient text, decorative blur or emoji as icons.
- Do not hide functionality on mobile — reflow it into menus and tabs.
