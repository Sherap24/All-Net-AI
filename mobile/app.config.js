// app.json is the app. The web demo also needs to know which folder of a site it sits in (scripts/build-demo.mjs).
module.exports = ({ config }) => {
  const baseUrl = process.env.AIRBALL_BASE_URL;
  return baseUrl ? { ...config, experiments: { ...config.experiments, baseUrl } } : config;
};
