# Airball: mobile app (beta)

Expo (SDK 58) + expo-router + TypeScript. Runs on iOS/Android (Expo Go or a dev build) and on the web.
It talks to the FastAPI backend in `../server` using the contract in `../server/API.md`.

Design rules for the app live in `../.claude/skills/all-net-ai-design/SKILL.md`.

```
app/                    expo-router routes
  _layout.tsx           root: auth provider, guarded stacks
  (auth)/               welcome, signup, login
  (tabs)/               index (Today: streak, week, daily goal, sessions), trends (Progress), new (record), profile (You)
  session/[id]/         hoop (confirm hoop), processing, index (session detail + shot review), review (quick Make/Miss review)
  sample/               offline sample workout: Today, film review, recap (no account, no server)
  film/                 "Your shots": film or choose a video, mark the rim, slow motion, close-up, recap (no account, no server)
  server.tsx            choose the server this phone talks to (https only in a release build; not in a build without a server)
  privacy.tsx           privacy & beta terms
src/api/                typed client (types.ts mirrors API.md), upload with progress, media URL resolving
src/auth/               auth context, token storage (SecureStore on native, localStorage on web)
src/sample/             the sample's shots, clips and calls, kept only on this phone
src/film/               the player's own videos: rules (model.ts), progress and spreadsheet (progress.ts), clips for the gallery (clips.ts), finding shots (scan.ts), make or miss (look.ts, judge.ts), private storage (store.ts)
modules/rim-scan/       Android module that saves clips to the gallery, reads the area around the rim from a video and runs the ball detector on it
src/components/         UI kit, score/ (goal ring, shot marks, days, motion), review/ (film review), recap/, capture/, session row, shot row/review sheet, hoop editor, line chart
src/lib/                formatting, dialogs/share, video picking, polling hooks, days, streak and rest-day rules (streak.ts)
scripts/mock-api.mjs    dependency-free mock of the API for UI work
scripts/serve-dist.mjs  static server with SPA fallback for the web export
e2e/smoke.mjs           Playwright smoke test of the full flow
e2e/demo.mjs            walk through the public web demo
e2e/film.mjs            Playwright walk through "Your shots" with a real video
e2e/film-taps.mjs       the same screens under double taps and impatient ones
e2e/film-calls.mjs      the same, with shots the app calls itself (stand-in for the ball detector)
e2e/android/            walk through the installed Android app (adb + Maestro)
tests/                  unit tests for the arithmetic and storage rules (Node, no device)
```

## Setup

```bash
cd mobile
npm install
```

## Configuration

| env var | default | meaning |
|---|---|---|
| `EXPO_PUBLIC_API_URL` | `http://localhost:8000` | Backend origin (no `/api/v1`). Baked in at bundle time. |

On a phone, `localhost` is the phone itself: use your computer's LAN IP, e.g.
`EXPO_PUBLIC_API_URL=http://192.168.1.20:8000 npx expo start`, and run the server on `0.0.0.0`.

## Run on a phone (Expo Go)

```bash
EXPO_PUBLIC_API_URL=http://<your-lan-ip>:8000 npx expo start
```

Scan the QR code with the Camera app (iOS) or Expo Go (Android). Phone and computer must be on the same
network (or use `npx expo start --tunnel`).

## Run on the web

```bash
npx expo start --web                 # dev server
npx expo export -p web               # static build into dist/
node scripts/serve-dist.mjs dist 8081
```

The backend must allow CORS from the web origin.

## Try it without the backend (mock API)

```bash
node scripts/mock-api.mjs                          # http://localhost:8000, everyone Pro (beta)
PORT=8001 MOCK_PLAN=free node scripts/mock-api.mjs # free plan: locked cards, trends 403
```

The mock keeps everything in memory, makes the preview ready after ~1.5 s and finishes analysis after ~8 s
(`MOCK_PREVIEW_MS`, `MOCK_ANALYZE_MS`). `GET /__events` lists received analytics events. `MOCK_HISTORY=1` gives
every new account three weeks of finished sessions, so Today, Progress and the recap have something to show.

## Public web demo

```bash
npm run export:demo                                        # into dist-demo/
node scripts/serve-dist.mjs dist-demo 8081 /All-Net-AI     # http://localhost:8081/All-Net-AI/
```

Only the sample session, with a line above every screen that says the data is made up. No server, no accounts, and no way to
add a video, because browsers do not find or call shots (`src/lib/demo.ts`). The build ignores `.env` files and stops if it
holds a key, the feedback address, or a picture or clip that is not the app's own.

`.github/workflows/web-demo.yml` puts it on GitHub Pages at `https://sherap24.github.io/All-Net-AI/`, only when started by
hand. For another host, build it for the top of a site with `node scripts/build-demo.mjs /`; unknown paths must answer with
`index.html`, and the host must answer byte ranges or Safari will not play the clips.

## Checks

```bash
npx tsc --noEmit
npm test
npx expo export -p web
# Smoke test (Playwright must be available to Node; it is not a dependency of this package):
node scripts/mock-api.mjs &
npx expo export -p web && node scripts/serve-dist.mjs dist 8081 &
APP_URL=http://localhost:8081 API_URL=http://localhost:8000 node e2e/smoke.mjs
```

Screenshots go to `/tmp/mobile-shots` (`SHOTS_DIR`). Against the real backend, build with
`EXPO_PUBLIC_API_URL` pointing at it, pass a real clip with `VIDEO=/path/to/session.mp4`, and raise
`ANALYZE_TIMEOUT_MS` (e.g. `600000`).

## Android release

`.github/workflows/android.yml` builds an APK and an AAB on every push, without a paid build service. It then
installs the APK on an emulator with the network off and walks through the sample workout. Run it by hand with the
`api_url` input to build in a server address. Without it the build has no
accounts: sign-up, log-in and "Connect to a server" are left out (`ACCOUNTS` in `src/api/config.ts`), and results only leave
the phone when the player taps "Send feedback" (`feedback/README.md` says where that goes). `EXPO_PUBLIC_API_URL=none` gives the same on the web, and
`e2e/no-accounts.mjs` checks it. The files are attached to a draft release named `ci-android-<run id>`
and signed with the public debug key, so they are for testing only.

To make the files for people, sign them on a private machine:

```bash
scripts/android/fetch.sh /tmp/ci            # newest CI build; check the commit it prints
scripts/android/sign.sh /tmp/ci <output>    # key folder: ALLNET_SIGNING_DIR
```

`sign.sh` also puts the trained ball detector in the app (`BALL_MODEL`). It is private, so CI builds do not have it: in
those the player calls every shot. Make the phone's version of it with `training/shrink_for_phone.py`, and try the app's
calls on a video on a computer with `scripts/film-calls/call-shots.mjs`.

The camera may move: `RimFollower.kt` follows the rim by what is around it, and the search, the calls and the close-up
go with it. `scripts/film-calls/follow-rim.mjs` is the same thing for a computer, so change both. On a background with
nothing to hold on to, such as a bare wall, the camera has to stand still.

Never commit the key folder. Raise `android.versionCode` in `app.json` for every Play upload. A copy installed by
hand must be uninstalled before installing from Play, because Play signs with its own key.

## Building for TestFlight (later, with EAS)

```bash
npm install -g eas-cli        # or prefix commands with npx eas-cli@latest
eas login
eas build:configure           # creates eas.json
# set EXPO_PUBLIC_API_URL for each profile in eas.json ("env": {...}) to the deployed HTTPS API
eas build --platform ios --profile production
eas submit --platform ios     # uploads to App Store Connect -> TestFlight
eas update --branch production --message "..."   # over-the-air JS updates
```

Bundle ids are set in `app.json` (`com.airballhoops.app`); they cannot change once the app is created in a store.

## Notes

- "Your shots" (`app/film`) films with `react-native-vision-camera` at 1080p, asking for 60 frames a second, without sound.
  Slow motion only changes the playback speed, so it shows the frames the camera caught and no invented ones.
- Recording for upload still uses the system camera via `expo-image-picker`.
- Uploads use `XMLHttpRequest` for progress; native sends `{uri, name, type}`, web sends the picked `File`.
- Analytics go only to the API's `POST /events` (fire-and-forget).
