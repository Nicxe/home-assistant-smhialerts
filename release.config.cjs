const config = require("@nicxe/semantic-release-config")({
  componentDir: "custom_components/smhi_alerts",
  manifestPath: "custom_components/smhi_alerts/manifest.json",
  projectName: "SMHI Weather Warnings & Alerts",
  repoSlug: "Nicxe/home-assistant-smhialerts"
});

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
