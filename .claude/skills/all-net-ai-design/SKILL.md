---
name: all-net-ai-design
description: The All Net AI app's design system and product rules. Use for any change to the Expo app's screens, components, copy or motion in mobile/.
---

# All Net AI design

The app helps a player film a shooting session, see every shot, and come back tomorrow.
Design for a teenager or adult shooting alone in a gym, phone propped on a bag.

## Look

- Night court ("After Hours"): one lit court in the dark. Today, Welcome and film review sit on it full screen (`src/components/court/`, `src/components/review/`). The rest is `colors.bg` with `colors.surface` cards, no borders on cards.
- Today is one cropped number and one painted arc that carries the ball toward the rim as attempts near the goal. The arc measures progress, never accuracy.
- Film review uses the centre circle as the control: Miss, Make, Skip in one thumb's reach, with a contact strip of the waiting shots above it (`CallPad`, `ContactStrip`).
- The recap opens on the judged percentage, always with its denominator and what is still pending.
- One loud accent, volt `colors.accent`, for the main action and the numbers that matter (make %, today's progress). Text on volt is `colors.onAccent`.
- Amber `colors.streak` is only for streaks.
- Green and red (`made`, `missed`) are only for shot outcomes, never decoration.
- Display type is Barlow Condensed (`display.heavy`), uppercase, for headings, big numbers and the primary button. Body text is the system font in sentence case. Small labels are sentence case, not tracked capitals.
- Tokens live in `mobile/src/theme.ts`. Use them; do not add hex values in screens.

## Product rules

1. Lead with one big number: attempts on Today, make % on a session, in volt.
2. The daily goal counts shots taken, not makes, while make detection is in beta. A player must never lose a streak because the model missed a make. Players pick 30, 50 or 100 shots on the You tab (stored on the device, `src/lib/prefs.ts`); never let any other value through.
3. Uncertain shots are a quick game, not an error list. Send players to the quick review (`app/session/[id]/review.tsx`): one shot, Make or Miss, next.
4. Be honest about beta numbers: make % counts judged shots only, and say so near the chart.
5. Friends and leaderboards are not in v1. When they come: friends only, ranked by makes, most improved or streak (not raw make %), and private by default.

## Bounce, the mascot

`mobile/src/components/Bounce.tsx`: a stitched plush basketball with mismatched button eyes, felt seams and a patch. Poses: `idle`, `cheer`, `think`, `sad`.

- Use him in small moments only: empty states, a finished review, a missed streak. Never on every screen, never in the tab bar.
- One Bounce per screen, at most 170 px.
- His sway stops when the system asks for reduced motion. Keep it that way for any new motion.

## Before you ship a screen

- Keep every `testID` that `mobile/e2e/smoke.mjs` uses, and run the smoke test against the mock API (see `mobile/README.md`).
- Touch targets at least 48 dp; text contrast 4.5:1 (3:1 for display type 24 px and up).
- Check it at 360x640, 390x844 and 844x390 (sideways), with text at 130%, and on desktop width.
- Run `npm run typecheck` and `npm test`.
- The sample workout (`src/sample/`) must stay offline, labelled as simulated, and out of the API, history, streak and analytics.

Also read `../frontend-design/SKILL.md` for general craft (typography, restraint, copy).
