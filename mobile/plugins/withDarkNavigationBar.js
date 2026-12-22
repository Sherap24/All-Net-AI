const { withAndroidStyles, AndroidConfig } = require('expo/config-plugins');

// Android draws a pale scrim behind the three-button navigation bar unless told not to,
// which leaves a grey stripe under a dark app.
module.exports = (config) =>
  withAndroidStyles(config, (c) => {
    const parent = AndroidConfig.Styles.getAppThemeGroup();
    for (const [name, value] of [
      ['android:enforceNavigationBarContrast', 'false'],
      ['android:windowLightNavigationBar', 'false'],
      ['android:navigationBarColor', '#17397F'],
    ]) {
      c.modResults = AndroidConfig.Styles.assignStylesValue(c.modResults, { add: true, parent, name, value, targetApi: name.includes('enforce') ? '29' : '27' });
    }
    return c;
  });
