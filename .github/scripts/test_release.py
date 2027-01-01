"""Exercise the release safeguards without a network or GitHub credentials."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

import yaml

GITHUB = Path(__file__).resolve().parents[1]


class ReleaseTests(unittest.TestCase):
    """Keep the entire Git history, tags and target refs in a disposable repo."""

    def setUp(self):
        repo = tempfile.TemporaryDirectory()
        self.addCleanup(repo.cleanup)
        self.root = Path(repo.name)
        self.env = {
            "PATH": os.environ["PATH"],
            "GIT_ALLOW_PROTOCOL": "file",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("remote", "add", "origin", ".")
        self.git("commit", "-qm", "base", "--allow-empty")

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.root, env=self.env, text=True
        ).strip()

    def test_sync_preserves_target_history(self):
        workflow = yaml.safe_load((GITHUB / "workflows/sync.yml").read_text())
        script = workflow["jobs"]["sync"]["steps"][-1]["run"]
        self.git("branch", "beta")
        self.git("commit", "-qm", "release", "--allow-empty")
        self.git("tag", "v1")
        head = self.git("rev-parse", "HEAD")
        self.env.update(SOURCE="main", GITHUB_REF="refs/tags/v1", GITHUB_SHA=head)

        def sync():
            self.git("fetch", "-q", "origin")
            return subprocess.run(
                ["bash", "-eo", "pipefail", "-c", script],
                cwd=self.root,
                env=self.env,
                capture_output=True,
                text=True,
            )

        result = sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git("rev-parse", "beta"), head)
        self.git("switch", "-q", "beta")
        self.git("commit", "-qm", "independent work", "--allow-empty")
        target = self.git("rev-parse", "HEAD")
        self.git("switch", "-q", "main")
        self.git("commit", "-qm", "new release", "--allow-empty")
        self.assertNotEqual(sync().returncode, 0)  # Stale tag.
        self.git("tag", "v2")
        self.env.update(
            GITHUB_REF="refs/tags/v2", GITHUB_SHA=self.git("rev-parse", "HEAD")
        )
        result = sync()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("own history", result.stdout)
        self.assertEqual(self.git("rev-parse", "beta"), target)

    def test_archive_may_only_change_the_version(self):
        component = self.root / "custom_components/smhi_alerts"
        component.mkdir(parents=True)
        (component / "manifest.json").write_text('{"version":"1.0.0"}')
        (component / "sensor.py").write_text("tested")
        self.git("add", "custom_components")
        self.git("commit", "-qm", "tested files")
        self.env["GITHUB_SHA"] = head = self.git("rev-parse", "HEAD")

        for content, valid in (("tested", True), ("changed", False)):
            with zipfile.ZipFile(component.with_suffix(".zip"), "w") as archive:
                archive.writestr("manifest.json", '{"version":"1.0.1-beta.1"}')
                archive.writestr("sensor.py", content)
            result = subprocess.run(
                [
                    sys.executable,
                    GITHUB / "scripts/verify-release.py",
                    head,
                    "1.0.1-beta.1",
                ],
                cwd=self.root,
                env=self.env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode == 0, valid, result.stderr)
