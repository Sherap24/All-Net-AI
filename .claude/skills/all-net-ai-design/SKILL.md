---
name: all-net-ai-design
description: The Airball app's design system and product rules. Use for any change to the Expo app's screens, components, copy or motion in mobile/.
---

# Airball design

The app is called Airball in everything a player reads. All Net AI is the older name and stays in the repository and the storage keys.

The app helps a player film a shooting session, see every shot, and come back tomorrow.
Design for a teenager or adult shooting alone at the park or in a gym, phone propped on a bag.

## Look

- A painted neighbourhood court at golden hour: orange sky (`colors.sky`), blue painted floor (`colors.bg`), a brick skyline, chain-link and a chain net. Flat colour with ink outlines and worn paint. No black and neon, no glow, no gradients.
- The scenes are code: `mobile/scripts/brand/scenes.mjs`, rendered with `node scripts/brand/render.mjs`. Today uses `park`, Welcome uses `city` and `hoop`, and the icon is `mark`. Their colours match `theme.ts`, so change both.
- Things on the sky are ink (`colors.onSky`), with a dark status bar (`SkyStatusBar`). Things on the floor are `colors.text`.
- Today is one stencilled number in the sky and one painted arc that carries the ball toward the rim as attempts near the goal. The arc measures progress, never accuracy.
- Progress opens on the last two weeks as a skyline: one building a day, as tall as the shots taken, with a water tower when the daily goal was hit. Like the arc, it counts attempts, not makes.
- "Your shots" keeps the footage on top and the controls on blue below it. Words go over the picture only when it is close on the rim, on a scrim. A shot waiting for a call gets the half-circle pad; a shot that has one gets two flat buttons with the current call filled.
- Lists of facts and settings are plain rows with a line between them, not cards.
- Film review keeps footage on `colors.film` and uses the centre circle as the control: Miss, Make, Skip in one thumb's reach, with a contact strip of the waiting shots above it (`CallPad`, `ContactStrip`).
- The recap opens on the judged percentage, always with its denominator and what is still pending.
- Yellow `colors.accent` is for the one main action and the number that matters. Text on it is `colors.onAccent`.
- Green and coral (`made`, `missed`) are only for shot outcomes, never decoration. The rim's red is only in the scenes and the icon.
- Type: Big Shoulders (`display.heavy`, `display.bold`), uppercase, for headings and the primary button. Its stencil cut (`display.paint`) is for the one big number on a screen. Draw it with `PaintNumber`, which swaps in the solid 4 because the stencil 4 reads as a 1. Sedgwick Ave Display (`display.tag`) is a handstyle for the word Airball only. Body text is the system font in sentence case. Small labels are sentence case, not tracked capitals.
- Street comes from the place, not from slang. Keep the copy plain, and do not borrow graffiti, gang or player imagery.
- Tokens live in `mobile/src/theme.ts`. Use them; do not add hex values in screens.

## Product rules

1. Lead with one big number: attempts on Today, make % on a session.
2. The daily goal counts shots taken, not makes, while make detection is in beta. A player must never lose a streak because the model missed a make. Players pick 30, 50 or 100 shots on the You tab (stored on the device, `src/lib/prefs.ts`); never let any other value through.
3. Uncertain shots are a quick game, not an error list. Send players to the quick review (`app/session/[id]/review.tsx`): one shot, Make or Miss, next.
   The app calls the shots it is sure of, and asks only about the rest. A call the player changes, removes or adds stays
   possible but always shows: the folded corner on the shot and the sentence under the recap.
4. Be honest about beta numbers: make % counts judged shots only, and say so near the chart.
5. Friends and leaderboards are not in v1. When they come: friends only, ranked by makes, most improved or streak (not raw make %), and private by default.

## Swish, the mascot

`mobile/src/components/Swish.tsx`: the chain net from the app icon, come to life. Red rim, chalk net with a face, strand arms, yellow sneakers, ink outlines, flat colour, like the scenes. Poses: `idle`, `cheer` (a ball drops through), `think` (a ball rests on the rim), `sad` (an airball on the floor beside it).

- Use Swish in small moments only: a finished review, an empty state, a missed streak. Never on every screen, never in the tab bar.
- One Swish per screen, at most 170 px. Below 56 px the face stops reading; use the icon instead.
- The drawing is fixed strings in the component. Never put user or server text into it.
- The sway stops when the system asks for reduced motion. Keep it that way for any new motion.
- Swish is "it", a net, not a person. Keep its lines short and kind; it never shames a miss.

## Before you ship a screen

- Keep every `testID` that `mobile/e2e/smoke.mjs` uses, and run the smoke test against the mock API (see `mobile/README.md`).
- Touch targets at least 48 dp; text contrast 4.5:1 (3:1 for display type 24 px and up).
- Check it at 360x640, 390x844 and 844x390 (sideways), with text at 130%, and on desktop width.
- Run `npm run typecheck` and `npm test`.
- The sample workout (`src/sample/`) must stay offline, labelled as simulated, and out of the API, history, streak and analytics.

Also read `../frontend-design/SKILL.md` for general craft (typography, restraint, copy).
