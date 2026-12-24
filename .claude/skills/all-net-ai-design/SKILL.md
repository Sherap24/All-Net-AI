---
name: all-net-ai-design
description: The Airball app's design system and product rules. Use for any change to the Expo app's screens, components, copy or motion in mobile/.
---

# Airball design

The app is called Airball in everything a player reads. All Net AI is the older name and stays in the repository and the storage keys.

The app helps a player film a shooting session, see every shot, and come back tomorrow.
Design for a teenager or adult shooting alone at the park or in a gym, phone propped on a bag.

## Look: "Scoreboard, quiet"

A training tool. It's near-black with one accent, and the numbers do the talking. It must not look like an AI product: no mascot, illustration, painted scene, confetti, gradient, glow, emoji, sparkle icon or "AI" label anywhere.

- **There is no mascot.** Swish and the painted court, sky and skyline scenes were removed. Don't bring back characters, illustrations or decorative pictures. The only artwork is the app icon (`assets/icon.png`, drawn by `scripts/brand/`), shown small next to the word Airball on Welcome.
- **Tokens** live in `mobile/src/theme.ts` (`colors`, `font`, `space`, `radius`, `MARGIN`). Use them; don't add hex values in screens.
  - Surfaces: `bg` #0B0D10, `surface` #14181D, `surfaceAlt` #1B2026, `border` #262C33 (hairlines), `outline` #666E77 (day rings and button outlines, 3:1).
  - Text: `text` #F2F3EF, `textMuted` #A2A8AE, `textFaint` #868D95. All pass 4.5:1 on `bg`.
  - `film` #050607 sits behind video so footage keeps its own colours.
  - `orange` in `theme.ts` is the icon's palette (orange accent, navy night). Switching the app to it means pointing `colors` at it; nothing else changes.
- **Volt `colors.accent` #D7FF3F has one job: today's target.** That covers the lit ring ticks, the streak flame, the one primary button per screen, ring-closed days in the calendar and week strip, the session % and the newest point on the chart. Text on it is `colors.onAccent`. It's never for outcomes, chips, toggles, links or selection.
- **Outcomes are shapes, in greyscale** (`src/components/score/ShotMarks.tsx`). A make is a filled dot, a miss a slashed ring, can't tell (or no call yet) a dash. Use `ShotMark`, `ShotStrip` and `MarkLegend` wherever outcomes show. Not-a-shot is left out of strips.
- **Type** is Barlow Condensed 600 (`display.num`) for numbers and titles and Barlow 400/500/600 (`text.*`) for everything else, both from `@expo-google-fonts`. Use the `font` scale:

  | Step | Size |
  |---|---|
  | `hero` | 96, one per screen, `maxFontSizeMultiplier={1}` |
  | `d2` | 40 |
  | `title` | 28 |
  | `d3` | 26 |
  | `h2` | 20 |
  | `body` | 16 |
  | `small` | 14 |
  | `tiny` | 12, tabs and axes only |

  Numbers use tabular figures (`tnum`). Everything is sentence case. No uppercase, no tracked capitals.
- **Layout.** Margins are 20 on a 4-pt grid. Radii are 10, 14, 16 and 24. Each screen is a ScrollView, with its actions in a `Footer` outside it. Lists of facts and settings are plain rows with a hairline between them, not cards.
- **Buttons.** `Button` primary is volt, 56 tall, radius 14. Secondary is `surface` with a `border` hairline. Ghost is muted text. Use `Actions` for the primary/secondary pair. Round 48 icon buttons use `IconButton`.
- **Screens**
  - **Welcome:** the icon and word, the sample's shots as a strip, "Film your shots. See every one.", then Record and the sample.
  - **Today:** the `GoalRing` (50 ticks, the day's attempts against the goal), one line under it (`ringLine`), the streak and rest-day pair (`StatCell`), the last seven days (`WeekStrip`), the last session row, and one primary button: Record session, Review N shots or Find the rim.
  - **Film review:** one clip in a rounded frame with speed and rim chips. Queue segments go above it. Miss and Make are equal buttons, 72 tall, with no accent, so the UI never nudges a call. Undo, Skip, Can't tell and Not a shot are text under them.
  - **Recap (`RecapHero`):** "31 of 52 judged went in" with the % in volt, the shots in two halves with their own denominators, a finish line, then rows for what the session did for the day (`src/lib/dayRows.ts`: ring, rest day banked, streak, record).
  - **Progress:** the month calendar. Filled volt means the ring closed, an outline means shot, dashed means a rest day, and the current streak is a band behind the dates. Then month totals, make rate by day (50% baseline, the tip shows "x of y judged", and points under 20 judged are hollow) and records.
- **Motion** (`src/components/score/motion.ts`) is small and rare. It covers count-ups, the ring ticks following the count, row stagger in the recap and presses that scale to 0.97. Keep it ease-out and under 300 ms per step; the recap reveal is about 2.4 s in total. Tabs never animate. Every animation shows its end state under reduced motion (`useReducedMotion`). It uses core `Animated` (opacity and transform on the native driver), so the app needs no extra native module. Haptics: medium for a Make, light for other calls, success when a just-finished session closes the ring.
- **Copy** is plain and short. Say "session", not "workout". Say "shots", "judged", "went in" and "can't tell". Street comes from the place, not from slang.

## Product rules

1. Lead with one big number: attempts on Today, makes over judged on a session.
2. **Two daily wins** (`src/lib/streak.ts`, the same as `server/app/streaks.py` and the mock API):
   - **The streak:** one session of 10 or more attempts keeps it. Attempts, not makes, while make detection is in beta. A player must never lose a streak because the model missed a make. Today never breaks it until the day is over.
   - **The ring:** the daily goal (30, 50 or 100 shots, picked on You and stored on the device, `src/lib/prefs.ts`; never let any other value through) is a separate ring. Closing it banks a rest day, up to 2. A missed day inside a streak spends one and still counts as a streak day.
3. Uncertain shots are a quick game, not an error list. Send players to the quick review (`app/session/[id]/review.tsx`): one shot, Make or Miss, next.
   The app calls the shots it is sure of, and asks only about the rest. A call the player changes, removes or adds stays
   possible but always shows: the folded corner on the shot and the sentence under the recap.
4. Be honest about beta numbers. Make % counts judged shots only and always shows its denominator ("x of y judged"). The numbers must agree on every screen.
5. Friends and leaderboards are not in v1. When they come: friends only, ranked by makes, most improved or streak (not raw make %), and private by default.

## Before you ship a screen

- Keep every `testID` that `mobile/e2e/*.mjs` and `mobile/e2e/android/flows/*.yaml` use. Run the smoke test against the mock API (see `mobile/README.md`). `MOCK_HISTORY=1` gives new mock accounts three weeks of sessions to look at.
- Touch targets at least 48 dp; text contrast 4.5:1 (3:1 for display type 24 px and up, and for outlines that carry meaning).
- Check it at 360x640, 390x844 and 844x390 (sideways), with text at 130%, and on desktop width.
- Run `npm run typecheck` and `npm test`.
- The sample session (`src/sample/`) must stay offline, labelled as simulated, and out of the API, history, streak, ring and analytics.
- Look for anything that reads as AI-made or decorative (a character, sparkles, gradient, glow, a second accent) and remove it.

Also read `../frontend-design/SKILL.md` for general craft (typography, restraint, copy).
