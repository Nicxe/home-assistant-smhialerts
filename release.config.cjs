const createConfig = require("@nicxe/semantic-release-config");
const sharedOptions = {
  componentDir: "custom_components/smhi_alerts",
  manifestPath: "custom_components/smhi_alerts/manifest.json",
  projectName: "SMHI Weather Warnings & Alerts",
  repoSlug: "Nicxe/home-assistant-smhialerts",
  notifyIssues: false,
};
const config = createConfig(sharedOptions);
const notes = "@semantic-release/release-notes-generator";
const index = config.plugins.findIndex(([name]) => name === notes);
config.plugins[index] = ["./.github/scripts/release-notes.cjs", {
  repo: sharedOptions.repoSlug,
  // Exclusive boundary for the compact format across beta and stable releases.
  since: "7330974389d0f38afd71e495d3b20efb72855f44",
  locales: { "the integration": "custom_components/smhi_alerts/translations" },
  createOptions: compactNotes => createConfig({ ...sharedOptions, compactNotes })
    .plugins.find(([name]) => name === notes)[1]
}];

const githubPlugin = config.plugins.find(
  (plugin) => Array.isArray(plugin) && plugin[0] === "@semantic-release/github"
);

const execPlugin = config.plugins.find(
  (plugin) => Array.isArray(plugin) && plugin[0] === "@semantic-release/exec"
);
const assets = githubPlugin?.[1]?.assets;
if (
  !execPlugin?.[1]?.prepareCmd ||
  githubPlugin?.[1]?.draftRelease !== true ||
  assets?.length !== 1 ||
  assets[0].path !== "custom_components/smhi_alerts.zip"
) {
  throw new Error("Review the shared release configuration before creating a draft");
}

githubPlugin[1].successCommentCondition = false;
// This runs after packaging and before semantic-release can create a tag.
execPlugin[1].prepareCmd +=
  ' && python3 .github/scripts/verify-release.py "${nextRelease.gitHead}" "${nextRelease.version}"';

module.exports = config;
