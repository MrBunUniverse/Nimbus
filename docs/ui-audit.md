# Nimbus UI audit and redesign direction

Checked 2026-12-25 in the running app at 1440×900 and 390×844, before the redesign. The blue H3 Studio-style redesign followed the same day.
Not checked: tablet width, drag and drop, a live render, Preferences, keyboard and screen reader use.

## Fix first

1. **The viewed job and the next job look like one thing.** The header read "Cycles · T4 · 32 samples" while the settings panel held "EEVEE · L4 · 96". There are also two full-render buttons: "Render video with test settings" and "Render full video".
2. **The engine you are leaving is hard to see.** The portfolio file is saved as EEVEE, but the test ran in Cycles. Only the "3 changes" link says so. Label the file's own value in the Engine list ("EEVEE, as saved").
3. **Cost is a small grey line.** "Full render ≈ 11h 31m · 15.2 units" is the most important number on screen. Put it next to the button that spends it.
4. **A unit overlaps its value** in Scene → Lights ("3,2 W/m²").

## Settings panel

| Tab | Rows | Finding |
|---|---:|---|
| Render | 4 | Nearly empty. Resolution, FPS and frame range are not here. |
| Camera | 15 | Fine. |
| Scene | 17 | Long flat list, four rows per light. Make each light one collapsible row with its on switch. |
| Color | 11 | Fine. |
| Export | 33 | 1,390 px of scrolling. Text-on-picture, render region and pixel aspect are rarely needed. |

Row counts are for the portfolio file with Cycles or EEVEE settings saved before Workbench was added.

Proposed tabs: **Render** (engine, GPU, samples, resolution, FPS, frames), **Scene** (camera, lights, objects), **Look** (color, film, motion blur), **Output** (files and video). Everything rare goes in a closed **Advanced** group.

## Rest of the app

- **Touch size:** inputs are 26 px tall and the help buttons 24 px. About 70 visible controls are under 28 px. iPadOS asks for 44 px.
- **Type:** eight sizes from 11 to 24 px, with 11 px used often. Use four, none under 12.
- **Theme:** dark only.
- **Phone:** Jobs and Settings open inside the same long page. A View / Jobs / Settings segmented control would be clearer.
- **History thumbnail:** the newest job shows its last frame, which is plain white. Use a middle frame.
- **Warning banner:** "Another Colab session is running" does not say which one or what to do.

## Direction, taken from H3 Studio

- System font (SF Pro on Apple devices) in place of Instrument Sans.
- Neutral greys, one blue accent, green only for status, red only for cancel and errors. Light and dark follow the system.
- Translucent toolbar and sidebar. Grouped, rounded inspector sections. Segmented controls for engine and GPU.
- GPU, VRAM and RAM as small meters in the toolbar.
- One bottom bar: estimate on the left, one primary button on the right. This also settles findings 1 and 3.
- Width steps: phone tabs, then icon sidebar with inspector from 760 px, then labelled sidebar from 1200 px.

## Suggested order

1. Fix the four items above in the current design.
2. Regroup the settings tabs.
3. Apply the new tokens and layout, with screenshots at 390, 820 and 1440 px for review before merging.

**Decision for you:** switch from orange to H3 Studio's blue, or keep orange as Nimbus's own colour. Blue matches what you like; orange keeps the two apps apart.
