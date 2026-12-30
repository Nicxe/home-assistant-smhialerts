# Release and branch safeguards

## Repository settings to apply separately

No workflow here changes GitHub rules. Before the next publication, review
the current settings and apply the following changes with repository approval.

1. Protect `beta` and `dev` explicitly against deletion and non-fast-forward
   updates. Keep the equivalent protections and pull request requirements
   on `main`. Check classic branch protection as well as active rulesets.
   Apply these restrictions before publishing any older draft whose tag may
   still contain the former sync workflows.
2. Verify the three check names on a pull request. Require
   `validate / validate`, `test_integration` and `check_card_syntax` from
   GitHub Actions in both main rulesets (`Dependabot` and `Protect main`)
   and on `beta` and `dev`. Preserve existing restrictions and review
   bypass permissions. Do not require the release job, which skips pull requests.
3. If branch rules require a pull request for a sync, open one for a reviewed
   merge. Preserve both histories when resolving divergence. Do not grant the
   workflow a bypass or reset the target branch.

## Verification before publishing

On pushes to `beta` and `main`, the release job depends on successful results
from all three jobs in the same Validate run. A manual validation cannot make
a release. The release job checks the branch tip, uses the locked release
tools, and runs the archive check during semantic-release preparation, before
tagging. Only the version in the manifest may differ from the tested files.
The checked ZIP is uploaded to a draft without rebuilding.

Before approving publication, compare the tag commit with the successful
Validate revision. Compare the SHA-256 printed by that run with the downloaded
draft asset, for example with `shasum -a 256 smhi_alerts.zip`. Review the draft
and test that asset in the development Home Assistant instance. A mismatch
or a missing check stops publication. Publishing the draft is a separate decision.

After publication, the released commit must still match the tag and source
branch. Only a fast-forward from `main` to `beta` or from `beta` to `dev`
is automatic. Check the target revision after the sync. A push by the built-in
GitHub token may not trigger a new Validate run on the target branch.

## Maintaining the checks

- Run `python -m unittest discover -s .github/scripts` with the test dependencies
  installed. The tests use temporary Git repositories and file-only remotes.
- Run `actionlint` with ShellCheck available. When changing the gate, simulate
  a failure in each dependency with a harmless marker in place of release
  commands. Verify that only successful main and beta push runs reach the marker.
- Review updates to external actions and reusable workflows at the new commit,
  including nested actions. Keep full commit identifiers. For HACS and hassfest,
  review the upstream entry points and refresh the pinned GHCR digests together
  with their inputs. Verify both checks on GitHub before merging the update.
