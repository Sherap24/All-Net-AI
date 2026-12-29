/**
 * The public web demo (scripts/build-demo.mjs): the sample session and nothing else. It has no server, no accounts,
 * and no way to add a video, because finding and calling shots does not run in a browser.
 */
export const DEMO = process.env.EXPO_PUBLIC_DEMO === '1';
export const CODE_URL = 'https://github.com/Sherap24/All-Net-AI';
/** Where the sample's calls are kept, in words. */
export const HERE = DEMO ? 'in this browser' : 'on this phone';
