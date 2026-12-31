"""Receiver trust, package, and release boundaries."""

import base64
import importlib.util
import os
import pathlib
import unittest
from unittest.mock import patch

PATH = pathlib.Path(__file__).parents[1] / "scripts/tetris_release.py"
SPEC = importlib.util.spec_from_file_location("receiver", PATH)
receiver = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(receiver)


def good_run():
    return {
        "id": 123,
        "repository": {"full_name": receiver.TETRIS},
        "head_repository": {"full_name": receiver.TETRIS},
        "event": "push",
        "head_branch": "main",
        "head_sha": "a" * 40,
        "path": ".github/workflows/pages.yml",
        "status": "completed",
        "conclusion": "success",
        "run_attempt": 1,
    }


def good_jobs():
    return [{"name": name, "conclusion": "success"} for name in ("test", "Suites ran")]


class ReceiverChecks(unittest.TestCase):
    def test_exact_successful_main_identity(self):
        receiver.validate_tetris_run(good_run(), good_jobs(), "a" * 40, "123")

    def test_wrong_repository_and_head_repository(self):
        for key in ("repository", "head_repository"):
            run = good_run()
            run[key] = {"full_name": "outside/repository"}
            with self.assertRaises(ValueError):
                receiver.validate_tetris_run(run, good_jobs(), "a" * 40, "123")

    def test_wrong_branch_event_source_workflow_and_attempt(self):
        for key, value in (
            ("head_branch", "feature"),
            ("event", "pull_request"),
            ("head_sha", "b" * 40),
            ("path", ".github/workflows/other.yml"),
            ("run_attempt", 2),
            ("id", 456),
            ("status", "in_progress"),
            ("conclusion", "failure"),
        ):
            run = good_run()
            run[key] = value
            with self.assertRaises(ValueError):
                receiver.validate_tetris_run(run, good_jobs(), "a" * 40, "123")

    def test_failed_skipped_missing_and_duplicate_gate(self):
        for conclusion in ("failure", "skipped", "cancelled", None):
            jobs = good_jobs()
            jobs[1]["conclusion"] = conclusion
            with self.assertRaises(ValueError):
                receiver.validate_tetris_run(good_run(), jobs, "a" * 40, "123")
        for jobs in (good_jobs()[:1], good_jobs() + good_jobs()):
            with self.assertRaises(ValueError):
                receiver.validate_tetris_run(good_run(), jobs, "a" * 40, "123")

    def test_parameter_syntax(self):
        for value in ("../main", "a" * 39, "A" * 40, "a" * 40 + "\n"):
            with self.assertRaises(ValueError):
                receiver.revision(value)
        for value in ("0", "-1", "123\n", "1; echo unsafe"):
            with self.assertRaises(ValueError):
                receiver.run_number(value)

    def test_site_test_run_must_match_main_source_and_pass(self):
        run = good_run()
        run.update(
            {
                "repository": {"full_name": receiver.SITE},
                "head_repository": {"full_name": receiver.SITE},
                "path": ".github/workflows/test.yml",
            }
        )
        jobs = [{"name": "test", "conclusion": "success"}]
        receiver.validate_site_test(run, jobs, "a" * 40, "123", "1")
        for change in (
            {"head_sha": "b" * 40},
            {"head_branch": "MAIN"},
            {"head_repository": {"full_name": receiver.TETRIS}},
            {"path": ".github/workflows/pages.yml"},
            {"event": "pull_request"},
            {"event": "workflow_dispatch"},
            {"conclusion": "failure"},
            {"run_attempt": 2},
        ):
            with self.assertRaises(ValueError):
                receiver.validate_site_test(run | change, jobs, "a" * 40, "123", "1")
        for invalid in ([], jobs + jobs, [{"name": "test", "conclusion": "skipped"}]):
            with self.assertRaises(ValueError):
                receiver.validate_site_test(run, invalid, "a" * 40, "123", "1")

    def test_automatic_run_resolves_the_exact_successful_site_test_attempt(self):
        import json
        import tempfile

        source = "a" * 40
        run = good_run() | {
            "repository": {"full_name": receiver.SITE},
            "head_repository": {"full_name": receiver.SITE},
            "path": ".github/workflows/test.yml",
        }
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / "push-test-completed.json"
            path.write_text(json.dumps({"workflow_run": run}))
            env = {
                "GITHUB_EVENT_NAME": "workflow_run",
                "GITHUB_REF": "refs/heads/main",
                "GITHUB_SHA": source,
                "GITHUB_EVENT_PATH": str(path),
            }
            with patch.dict(os.environ, env):
                listing = {
                    "total_count": 1,
                    "jobs": [{"name": "test", "conclusion": "success"}],
                }
                with patch.object(
                    receiver, "api", side_effect=[run, listing, {"sha": source}]
                ) as api:
                    receiver.verify_site_test()
                    route = f"/repos/{receiver.SITE}/actions/runs/123/attempts/1"
                    self.assertEqual(api.call_args_list[0].args, (route,))
                    self.assertEqual(
                        api.call_args_list[1].args, (route + "/jobs?per_page=100",)
                    )
                with patch.object(
                    receiver, "api", side_effect=[run, listing, {"sha": "b" * 40}]
                ):
                    with self.assertRaises(ValueError):
                        receiver.verify_site_test()

    def test_site_run_is_current_and_matches_its_own_event(self):
        run = good_run()
        run.update(
            {
                "repository": {"full_name": receiver.SITE},
                "head_repository": {"full_name": receiver.SITE},
                "status": "in_progress",
                "event": "workflow_run",
            }
        )
        env = {"GITHUB_SHA": "a" * 40, "GITHUB_EVENT_NAME": "workflow_run"}
        with patch.dict(os.environ, env):
            receiver.validate_site_run(run, "123")
            for change in (
                {"head_sha": "b" * 40},
                {"event": "workflow_dispatch"},
                {"event": "push"},
                {"event": "pull_request"},
                {"run_attempt": 2},
                {"status": "completed"},
            ):
                with self.assertRaises(ValueError):
                    receiver.validate_site_run(run | change, "123")

    def test_only_a_request_naming_an_exact_tetris_run_can_publish(self):
        import json
        import tempfile

        source = "a" * 40
        run = good_run() | {
            "repository": {"full_name": receiver.SITE},
            "head_repository": {"full_name": receiver.SITE},
            "path": ".github/workflows/test.yml",
        }
        listing = {
            "total_count": 1,
            "jobs": [{"name": "test", "conclusion": "success"}],
        }
        named = {"tetris_sha": "b" * 40, "tetris_test_run_id": "9"}
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / "dispatch.json"
            env = {
                "GITHUB_EVENT_NAME": "workflow_dispatch",
                "GITHUB_REF": "refs/heads/main",
                "GITHUB_SHA": source,
                "GITHUB_EVENT_PATH": str(path),
            }
            with patch.dict(os.environ, env):
                path.write_text(json.dumps({"inputs": named}))
                responses = [{"workflow_runs": [run]}, run, listing, {"sha": source}]
                with patch.object(receiver, "api", side_effect=responses) as api:
                    receiver.verify_site_test()
                    self.assertIn("head_sha=" + source, api.call_args_list[0].args[0])
                failed = run | {"conclusion": "failure"}
                for responses in (
                    [{"workflow_runs": []}],
                    [{"workflow_runs": [failed]}, failed, listing],
                    [{"workflow_runs": [run]}, run, listing, {"sha": "c" * 40}],
                ):
                    with patch.object(receiver, "api", side_effect=responses):
                        with self.assertRaises(ValueError):
                            receiver.verify_site_test()
                for inputs in (
                    None,
                    {},
                    {"tetris_sha": "b" * 40},
                    {"tetris_test_run_id": "9"},
                ):
                    path.write_text(json.dumps({"inputs": inputs}))
                    with self.assertRaises(ValueError):
                        receiver.release_event()
            for change in (
                {"GITHUB_EVENT_NAME": "pull_request"},
                {"GITHUB_EVENT_NAME": "push"},
                {"GITHUB_REF": "refs/heads/feature"},
            ):
                path.write_text(json.dumps({"inputs": named}))
                with patch.dict(os.environ, env | change):
                    with self.assertRaises(ValueError):
                        receiver.release_event()

    def test_site_or_tetris_tip_drift_blocks_publication(self):
        env = {
            "GITHUB_EVENT_NAME": "workflow_run",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_SHA": "a" * 40,
            "QUALIFICATION_HEAD": "b" * 40,
        }
        with patch.dict(os.environ, env), patch.object(receiver, "release_event"):
            with patch.object(
                receiver, "current_main", side_effect=["b" * 40, "a" * 40]
            ):
                receiver.verify_current()
            for pair in (("c" * 40, "a" * 40), ("b" * 40, "c" * 40)):
                with patch.object(receiver, "current_main", side_effect=pair):
                    with self.assertRaises(ValueError):
                        receiver.verify_current()

    def test_missing_expired_ambiguous_or_undigested_artifact(self):
        site = good_run()
        site.update(
            {
                "repository": {"full_name": receiver.SITE},
                "head_repository": {"full_name": receiver.SITE},
                "event": "workflow_run",
                "status": "in_progress",
            }
        )
        artifact = {
            "id": 44,
            "name": "qualified-tetris-123",
            "expired": False,
            "digest": "sha256:" + "b" * 64,
        }
        cases = [
            [],
            [dict(artifact, expired=True)],
            [artifact, artifact],
            [dict(artifact, digest=None)],
        ]
        for artifacts in cases:
            responses = [
                site,
                {
                    "total_count": 2,
                    "jobs": [
                        {"name": name, "conclusion": "success"}
                        for name in ("receiver-checks", "qualify")
                    ],
                },
                {"total_count": len(artifacts), "artifacts": artifacts},
            ]
            env = {
                "GITHUB_EVENT_NAME": "workflow_run",
                "GITHUB_SHA": "a" * 40,
                "GITHUB_RUN_ID": "123",
            }
            with patch.dict(os.environ, env), patch.object(receiver, "release_event"):
                with patch.object(receiver, "api", side_effect=responses):
                    with self.assertRaises(ValueError):
                        receiver.select_artifact()

    def test_unsafe_or_unexpected_archive_path(self):
        import hashlib
        import tempfile
        import zipfile

        for name in ("../escape", "/absolute", "./relative", "dist/unknown.js"):
            with tempfile.TemporaryDirectory() as folder:
                old = os.getcwd()
                try:
                    os.chdir(folder)
                    with zipfile.ZipFile("artifact.zip", "w") as archive:
                        archive.writestr(name, b"unexpected")
                    digest = hashlib.sha256(
                        pathlib.Path("artifact.zip").read_bytes()
                    ).hexdigest()
                    with patch.dict(
                        os.environ, {"ARTIFACT_DIGEST": "sha256:" + digest}
                    ):
                        with self.assertRaises(ValueError):
                            receiver.unpack()
                finally:
                    os.chdir(old)

    def test_changed_archive_digest(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            old = os.getcwd()
            try:
                os.chdir(folder)
                pathlib.Path("artifact.zip").write_bytes(b"changed")
                with patch.dict(os.environ, {"ARTIFACT_DIGEST": "sha256:" + "0" * 64}):
                    with self.assertRaises(ValueError):
                        receiver.unpack()
            finally:
                os.chdir(old)

    def test_exact_distribution_and_twelve_screenshots_stay_bound(self):
        import hashlib
        import json
        import tempfile
        import zipfile

        for changed, dropped, succeeds in (
            (True, False, False),
            (False, True, False),
            (False, False, True),
        ):
            with tempfile.TemporaryDirectory() as folder:
                old = os.getcwd()
                try:
                    os.chdir(folder)
                    files = {
                        name: hashlib.sha256(b"checked").hexdigest()
                        for name in receiver.FILES
                    }
                    data = base64.b64decode(PNG)
                    digest = hashlib.sha256(data).hexdigest()
                    proofs = [
                        {
                            "project": project,
                            "scope": scope,
                            "name": name,
                            "sha256": digest,
                        }
                        for project in receiver.SCREENSHOT_PROJECTS
                        for scope in receiver.SCREENSHOT_SCOPES
                        for name in receiver.SCREENSHOT_NAMES
                    ]
                    if dropped:
                        proofs.pop()
                    manifest = {
                        "suites": receiver.SUITES,
                        "screenshots": proofs,
                        "pixelInspection": "PENDING_EXTERNAL_REVIEW",
                        "siteRepository": receiver.SITE,
                        "siteHead": "a" * 40,
                        "siteRun": "123",
                        "source": "b" * 40,
                        "tetrisRun": "999",
                        "files": files,
                    }
                    with zipfile.ZipFile("artifact.zip", "w") as archive:
                        archive.writestr("qualification.json", json.dumps(manifest))
                        archive.writestr(
                            "delivery-proof/report.json", json.dumps(proofs)
                        )
                        archive.writestr(f"delivery-proof/{digest}.png", data)
                        for name in receiver.FILES:
                            archive.writestr(
                                "dist/" + name,
                                b"changed"
                                if changed and name == "index.html"
                                else b"checked",
                            )
                    digest = hashlib.sha256(
                        pathlib.Path("artifact.zip").read_bytes()
                    ).hexdigest()
                    with patch.dict(
                        os.environ,
                        {
                            "ARTIFACT_DIGEST": "sha256:" + digest,
                            "GITHUB_SHA": "a" * 40,
                            "GITHUB_RUN_ID": "123",
                        },
                    ):
                        with (
                            patch.object(receiver, "trusted_tetris"),
                            patch.object(
                                receiver, "api", return_value={"sha": "b" * 40}
                            ),
                        ):
                            if succeeds:
                                receiver.unpack()
                                receipt = pathlib.Path(
                                    "accepted-tetris/qualification.json"
                                )
                                self.assertEqual(
                                    json.loads(receipt.read_text()), manifest
                                )
                            else:
                                with self.assertRaises(ValueError):
                                    receiver.unpack()
                finally:
                    os.chdir(old)

    def test_existing_destination_cannot_be_silently_overwritten(self):
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            old = os.getcwd()
            try:
                os.chdir(folder)
                pathlib.Path("accepted-tetris").mkdir()
                pathlib.Path("accepted-tetris/qualification.json").write_text(
                    json.dumps({"files": {}, "source": "b" * 40})
                )
                pathlib.Path("site/tetris").mkdir(parents=True)
                with patch.object(receiver, "api", return_value={"sha": "b" * 40}):
                    with self.assertRaises(ValueError):
                        receiver.compose()
            finally:
                os.chdir(old)

    def test_tetris_main_moved_before_composition(self):
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            old = os.getcwd()
            try:
                os.chdir(folder)
                pathlib.Path("accepted-tetris").mkdir()
                pathlib.Path("accepted-tetris/qualification.json").write_text(
                    json.dumps({"files": {}, "source": "b" * 40})
                )
                with patch.object(receiver, "api", return_value={"sha": "c" * 40}):
                    with self.assertRaises(ValueError):
                        receiver.compose()
            finally:
                os.chdir(old)


PNG = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()


def delivery_report(drop=None, status="expected"):
    tests = []
    for project in receiver.SCREENSHOT_PROJECTS:
        for scope in receiver.SCREENSHOT_SCOPES:
            for name in receiver.SCREENSHOT_NAMES:
                tests.append((project, scope, name))
    if drop:
        tests.remove(drop)
    specs = []
    for project, scope, name in tests:
        specs.append(
            {
                "title": f"{name} {scope} [APP-2]",
                "tests": [
                    {
                        "projectName": project,
                        "status": status,
                        "results": [
                            {
                                "attachments": [
                                    {
                                        "name": name,
                                        "contentType": "image/png",
                                        "body": PNG,
                                    }
                                ]
                            }
                        ],
                    }
                ],
            }
        )
    return {"suites": [{"suites": [{"specs": specs}]}]}


class ScreenshotCensus(unittest.TestCase):
    def test_twelve_screenshots_collected(self):
        found = receiver.collect_screenshots(delivery_report())
        self.assertEqual(len(found), 12)

    def test_missing_screenshot_refused(self):
        report = delivery_report(drop=("desktop", "/", "built-offline"))
        with self.assertRaises(ValueError):
            receiver.collect_screenshots(report)

    def test_failed_test_screenshot_refused(self):
        with self.assertRaises(ValueError):
            receiver.collect_screenshots(delivery_report(status="unexpected"))

    def test_suite_failures_refused(self):
        stats = {"expected": 1, "skipped": 0, "unexpected": 1, "flaky": 0}
        with self.assertRaises(ValueError):
            receiver.suite_stats({"stats": stats})


if __name__ == "__main__":
    unittest.main()
