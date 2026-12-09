# Spark Pulse Client: how it looks, and why

The client is a bench instrument: something an engineer keeps open beside the cluster to see what is running and try it.
It should read like the front panel of a piece of test equipment: calm, exact, nothing decorative. These rules are what
`index.html` follows; change the rule here before changing the page against it.

## The one loud thing: channels

What the cluster is serving is shown as **channels**, a strip of plates under the title, one per run, each with a status
lamp. This is the only place colour and motion are spent. Everything below it is quiet.

```
Spark Pulse Client
┌──────────────────────────────┐ ┌─────────────────────────┐
│ ● DeepSeek-V4.1 …            │ │ ◐ LTX-2.5               │
│   chat   spark-1 + spark-2   │ │   video   starting 0:41 │
└──────────────────────────────┘ └─────────────────────────┘
 Chat    Models    Settings
────────────────────────────────────────────────────────────
 (the form for the selected channel's kind)
```

- Lamp: filled pine for serving, pulsing brass for coming up, red for failed. The pulse is the page's only animation and
  stops under `prefers-reduced-motion`.
- The selected channel carries a brass bar on its left edge. No other element uses brass as a fill.
- Each plate has a quiet **Stop** at its right. It turns red on hover and on the first click, which only arms it and says
  what would be lost (a clip in the making); the second click stops the run. Left armed, it goes back after 6 seconds.

## Colour

Taken from the machine: a DGX Spark is a small brass-gold box, usually on a dark green or grey bench mat.

| Name | Light | Dark | Used for |
|---|---|---|---|
| Mist | `#EEF1EF` | `#101C19` | page background |
| Sheet | `#FFFFFF` | `#172622` | fields, channel plates, table rows |
| Pine | `#12332C` | `#E3EBE7` | text |
| Moss | `#5B6F68` | `#93A69F` | secondary text, field labels |
| Line | `#CBD5D0` | `#2C403A` | rules and field borders |
| Brass | `#A9791C` | `#D6A84A` | the selected channel, the active tab, focus rings, primary button |
| Signal red | `#B3362B` | `#E8776C` | errors, the failed lamp |
| Lamp green | `#1F7A5A` | `#4FBF94` | the serving lamp, "done" |
| Trace | `#2A6F9E` | `#4A9AD4` | the line of a chart, a meter's fill; checked with the dataviz palette validator against Mist |

Both schemes follow the system setting. No gradients, no shadows, no tinted panels behind groups of fields.

## Type

No web fonts: the page must work on a network with no internet.

- **Bahnschrift** (ships with Windows; falls back to DIN Alternate, Roboto Condensed, then the system face) for the
  title, tab names, channel names, table headers and every **figure** (times, speeds, percentages, sizes). It is the DIN
  of instrument panels and road signs, and its condensed widths keep long model names on one line.
- The **system UI face** for everything people read as prose or type into.
- Scale: 12.5 (captions), 14 (controls, table text), 16 (body, chat), 22 (title). Nothing else.
- Figures are tabular (`font-variant-numeric: tabular-nums`) so a ticking timer does not shift.
- Sentence case everywhere. No all-caps labels, no letter-spaced eyebrows.

## Layout

- One column, left-aligned, at most 1040px wide. No centred text.
- Structure comes from rules and spacing, not boxes: a section is a heading and a hairline. The only bordered objects are
  things you can act on (fields, buttons, channel plates) and things that are objects (a kept clip, a chat message).
- Radius 4px on controls and plates, 6px on media. One value per kind of thing.
- Spacing steps: 4, 8, 12, 20, 32.
- Three tabs: the first is named for what the selected channel serves (Chat, Pictures, Video); then Models; then
  Settings. The tab is in the address (`#models`, `#settings`), so a reload stays put.

## Charts

The Cluster tab is small multiples: one chart per metric per node, metrics down and nodes across, and the same scale
for a metric on every node so two nodes can be compared by eye. One series per chart, so no legend: the title names it
and the current value sits at the right of the title. A 2px Trace line over a faint fill of the same colour, three
recessive gridlines, time from "N min ago" to "now". A gap in the readings breaks the line. Hover puts a Brass crosshair
and the value at that moment where the current value was.

## Tables, not strings

Facts about a thing go in columns with a header (the Models list, a job's facts), not in one line joined by dots. A
caption under a clip or picture is its facts as a short definition list: time taken, model, settings, then the prompt.

## Words

- A button says what it does: Send, Generate, Queue clip, Start, Stop *run* and start, Save settings.
- A disabled thing says why, next to it: "weights are not on any node".
- Errors say what happened and what to do, in the page's voice; no apologies.
- Empty states invite the next action: "Nothing is running. Start a model on the Models tab."

## Floor

Visible focus ring (2px brass) on everything focusable; tabs and channels work from the keyboard; text contrast at least
4.5:1 in both schemes; usable down to 360px wide (the Models table scrolls sideways rather than squeezing).
