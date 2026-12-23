const { withAndroidManifest } = require('expo/config-plugins');

// The camera permission implies required camera hardware, which would hide the app on Google Play
// from tablets without one. The sample and library import work fine there.
module.exports = (config) =>
  withAndroidManifest(config, (c) => {
    const m = c.modResults.manifest;
    const names = ['android.hardware.camera', 'android.hardware.camera.autofocus', 'android.hardware.microphone'];
    m['uses-feature'] = [
      ...(m['uses-feature'] ?? []).filter((f) => !names.includes(f.$['android:name'])),
      ...names.map((n) => ({ $: { 'android:name': n, 'android:required': 'false' } })),
    ];
    return c;
  });
