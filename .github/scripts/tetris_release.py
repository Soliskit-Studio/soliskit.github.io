"""Proposed receiver. Data validation only until explicitly invoked by its workflow."""

import base64
import hashlib
import json
import os
import pathlib
import re
import stat
import subprocess
import urllib.request
import zipfile

API = "https://api.github.com"
TETRIS = "Soliskit-Studio/tetris-js"
SITE = "Soliskit-Studio/soliskit.github.io"
FILES = {
    "index.html",
    "sw.js",
    "manifest.webmanifest",
    "icons/icon.svg",
    "icons/icon-192.png",
    "icons/icon-512.png",
    "icons/apple-touch-icon.png",
    "tetris_preview.png",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(value):
    return hashlib.sha256(value).hexdigest()


def revision(value):
    require(bool(re.fullmatch("[0-9a-f]{40}", value)), "invalid revision")
    return value


def run_number(value):
    require(bool(re.fullmatch("[1-9][0-9]*", str(value))), "invalid run number")
    return str(value)


def api(route):
    require(route.startswith("/repos/"), "invalid API route")
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(API + route, headers=headers)
    with urllib.request.urlopen(request, timeout=20) as response:
        raw = response.read(2 * 1024 * 1024 + 1)
    require(len(raw) <= 2 * 1024 * 1024, "oversized API response")
    return json.loads(raw)


def validate_tetris_run(run, jobs, source, number):
    require(str(run["id"]) == number, "run number mismatch")
    require(run["repository"]["full_name"] == TETRIS, "wrong repository")
    require(run["head_repository"]["full_name"] == TETRIS, "wrong head repository")
    require(run["event"] == "push", "not a main push")
    require(run["head_branch"] == "main", "not main")
    require(run["head_sha"] == source, "wrong source revision")
    require(run["path"] == ".github/workflows/pages.yml", "wrong workflow")
    require(run["status"] == "completed", "run not complete")
    require(run["conclusion"] == "success", "run not successful")
    require(run["run_attempt"] == 1, "rerun not accepted")
    for name in ("test", "Suites ran"):
        matches = [job for job in jobs if job["name"] == name]
        require(len(matches) == 1, "required gate missing or ambiguous")
        require(matches[0]["conclusion"] == "success", "required gate failed")


def trusted_tetris(source, number):
    source = revision(source)
    number = run_number(number)
    route = f"/repos/{TETRIS}/actions/runs/{number}"
    run = api(route)
    listing = api(route + "/jobs?per_page=100&filter=latest")
    require(listing["total_count"] <= 100, "job list exceeds review envelope")
    validate_tetris_run(run, listing["jobs"], source, number)
    return run


def output(values):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as stream:
        for key, value in values.items():
            require("\n" not in str(value), "unsafe workflow output")
            stream.write(f"{key}={value}\n")


def resolve():
    source = os.environ.get("REQUEST_SOURCE", "")
    number = os.environ.get("REQUEST_RUN", "")
    if not source and not number:
        runs = api(
            f"/repos/{TETRIS}/actions/workflows/pages.yml/runs?event=push&branch=main&status=success&per_page=1"
        )
        require(len(runs["workflow_runs"]) == 1, "no successful main run")
        source = runs["workflow_runs"][0]["head_sha"]
        number = str(runs["workflow_runs"][0]["id"])
    run = trusted_tetris(source, number)
    output({"source": source, "tetris_run": number})
    pathlib.Path("tetris-request.json").write_text(
        json.dumps({"source": source, "tetrisRun": number, "runUrl": run["html_url"]})
        + "\n"
    )


def dist_inventory():
    root = pathlib.Path("tetris-source/dist")
    actual = {}
    for file in root.rglob("*"):
        require(not file.is_symlink(), "symlink output")
        if file.is_dir():
            continue
        require(file.is_file(), "nonregular output")
        actual[file.relative_to(root).as_posix()] = sha(file.read_bytes())
    require(set(actual) == FILES, "unexpected distribution inventory")
    return actual


def inventory(name):
    evidence = pathlib.Path(os.environ["QUALIFICATION_EVIDENCE"])
    (evidence / (name + ".json")).write_text(json.dumps(dist_inventory()) + "\n")


def inventory_before():
    inventory("before")


def inventory_after():
    inventory("after")


SUITES = {
    "source": {"expected": 422, "skipped": 31},
    "delivery": {"expected": 42, "skipped": 0},
}
SCREENSHOT_NAMES = ("built-offline", "persistent-offline")
SCREENSHOT_PROJECTS = ("desktop", "iphone-14-pro-max", "iphone-14-pro-max-webkit")
SCREENSHOT_SCOPES = ("/", "/nested/app/")


def suite_stats(report):
    stats = report["stats"]
    require(not stats["unexpected"] and not stats["flaky"], "suite has failures")
    return {"expected": stats["expected"], "skipped": stats["skipped"]}


def walk_specs(suite):
    yield from suite.get("specs", [])
    for child in suite.get("suites", []):
        yield from walk_specs(child)


def collect_screenshots(report):
    """Collect the PNG each built-delivery test attaches, with its identity."""
    found = []
    for top in report["suites"]:
        for spec in walk_specs(top):
            for test in spec["tests"]:
                for result in test["results"]:
                    for item in result.get("attachments", []):
                        if item["name"] not in SCREENSHOT_NAMES:
                            continue
                        require(item["contentType"] == "image/png", "not a PNG")
                        require(test["status"] == "expected", "screenshot test failed")
                        if item.get("path"):
                            data = pathlib.Path(item["path"]).read_bytes()
                        else:
                            data = base64.b64decode(item["body"])
                        require(data[:8] == b"\x89PNG\r\n\x1a\n", "invalid PNG bytes")
                        require(len(data) <= 8 * 1024 * 1024, "screenshot over cap")
                        scope = (
                            "/nested/app/" if "/nested/app/" in spec["title"] else "/"
                        )
                        found.append(
                            {
                                "project": test["projectName"],
                                "scope": scope,
                                "name": item["name"],
                                "sha256": sha(data),
                                "data": data,
                            }
                        )
    identities = {(i["project"], i["scope"], i["name"]) for i in found}
    require(len(found) == 12 and len(identities) == 12, "screenshot census mismatch")
    require(
        identities
        == {
            (project, scope, name)
            for project in SCREENSHOT_PROJECTS
            for scope in SCREENSHOT_SCOPES
            for name in SCREENSHOT_NAMES
        },
        "screenshot census mismatch",
    )
    return sorted(found, key=lambda i: (i["project"], i["scope"], i["name"]))


def package():
    import shutil

    root = pathlib.Path("tetris-source")
    evidence = pathlib.Path(os.environ["QUALIFICATION_EVIDENCE"])
    before = json.loads((evidence / "before.json").read_text())
    after = json.loads((evidence / "after.json").read_text())
    require(before == after, "built files changed while tested")
    require(set(after) == FILES, "unexpected distribution inventory")
    require(dist_inventory() == after, "distribution differs from tested bytes")
    source_report = json.loads((evidence / "source-report.json").read_text())
    delivery_report = json.loads((evidence / "delivery-report.json").read_text())
    suites = {
        "source": suite_stats(source_report),
        "delivery": suite_stats(delivery_report),
    }
    require(suites == SUITES, "browser census mismatch")
    screenshots = collect_screenshots(delivery_report)
    request = json.loads(pathlib.Path("tetris-request.json").read_text())
    head = os.environ["QUALIFICATION_HEAD"]
    tested = subprocess.run(
        ["/usr/bin/git", "-C", "tetris-source", "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    require(tested.returncode == 0, "tested source revision unreadable")
    built = revision(tested.stdout.strip())
    require(head == request["source"] == built, "tested source mismatch")
    target = pathlib.Path("qualified-tetris")
    target.mkdir()
    shutil.copytree(root / "dist", target / "dist")
    proof = target / "delivery-proof"
    proof.mkdir()
    listing = []
    for item in screenshots:
        (proof / (item["sha256"] + ".png")).write_bytes(item["data"])
        listing.append({k: item[k] for k in ("project", "scope", "name", "sha256")})
    (proof / "report.json").write_text(json.dumps(listing, indent=2) + "\n")
    manifest = {
        "schema": 1,
        "source": head,
        "tetrisRun": request["tetrisRun"],
        "siteRun": os.environ["GITHUB_RUN_ID"],
        "siteHead": os.environ["GITHUB_SHA"],
        "siteRepository": SITE,
        "files": after,
        "suites": suites,
        "screenshots": listing,
        "pixelInspection": "PENDING_EXTERNAL_REVIEW",
    }
    (target / "qualification.json").write_text(json.dumps(manifest, indent=2) + "\n")


def current_main(repository):
    return revision(api(f"/repos/{repository}/commits/main")["sha"])


def validate_site_test(run, jobs, source, number, attempt):
    require(str(run["id"]) == number, "site Test run mismatch")
    require(run["repository"]["full_name"] == SITE, "wrong site Test repository")
    require(
        run["head_repository"]["full_name"] == SITE, "wrong site Test head repository"
    )
    require(run["path"] == ".github/workflows/test.yml", "wrong site Test workflow")
    require(
        run["event"] == "push" and run["head_branch"] == "main", "not a site main push"
    )
    require(run["head_sha"] == source, "wrong site Test revision")
    require(str(run["run_attempt"]) == attempt, "wrong site Test attempt")
    require(
        run["status"] == "completed" and run["conclusion"] == "success",
        "site Test failed",
    )
    successful_gate(jobs, "test")


def successful_gate(jobs, name):
    matches = [job for job in jobs if job["name"] == name]
    require(
        len(matches) == 1 and matches[0]["conclusion"] == "success",
        "required site gate missing or unsuccessful",
    )


def release_event():
    """Return the event payload of a run that may publish."""
    name = os.environ["GITHUB_EVENT_NAME"]
    require(name in ("workflow_run", "workflow_dispatch"), "not a release event")
    require(
        os.environ["GITHUB_REF"] == "refs/heads/main", "not the exact site main ref"
    )
    event = json.loads(pathlib.Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    if name == "workflow_dispatch":
        inputs = event.get("inputs") or {}
        require(
            bool(inputs.get("tetris_sha")) and bool(inputs.get("tetris_test_run_id")),
            "request names no exact Tetris run",
        )
    return event


def latest_site_test(source):
    runs = api(
        f"/repos/{SITE}/actions/workflows/test.yml/runs"
        f"?event=push&branch=main&head_sha={source}&per_page=1"
    )
    require(len(runs["workflow_runs"]) == 1, "no site Test run for this main commit")
    return runs["workflow_runs"][0]


def verify_site_test():
    event = release_event()
    source = revision(os.environ["GITHUB_SHA"])
    if os.environ["GITHUB_EVENT_NAME"] == "workflow_run":
        triggering_run = event["workflow_run"]
        require(
            triggering_run["head_sha"] == source,
            "site Test and receiver revisions differ",
        )
    else:
        triggering_run = latest_site_test(source)
    number = run_number(triggering_run["id"])
    attempt = run_number(triggering_run["run_attempt"])
    route = f"/repos/{SITE}/actions/runs/{number}/attempts/{attempt}"
    tested = api(route)
    jobs = api(route + "/jobs?per_page=100")
    require(jobs["total_count"] <= 100, "site Test job envelope exceeded")
    validate_site_test(tested, jobs["jobs"], source, number, attempt)
    require(current_main(SITE) == source, "site main has advanced; use the newer run")


def validate_site_run(run, number):
    require(str(run["id"]) == number, "site run mismatch")
    require(run["repository"]["full_name"] == SITE, "wrong site repository")
    require(run["head_repository"]["full_name"] == SITE, "wrong site head repository")
    require(run["path"] == ".github/workflows/pages.yml", "wrong site workflow")
    require(run["head_branch"] == "main", "site run not main")
    require(
        run["head_sha"] == os.environ["GITHUB_SHA"], "site source changed; requalify"
    )
    require(run["event"] == os.environ["GITHUB_EVENT_NAME"], "wrong site run event")
    require(run["status"] == "in_progress", "not the current running site workflow")
    require(run["run_attempt"] == 1, "site rerun not accepted")


def select_artifact():
    release_event()
    number = run_number(os.environ["GITHUB_RUN_ID"])
    route = f"/repos/{SITE}/actions/runs/{number}"
    validate_site_run(api(route), number)
    gates = api(route + "/attempts/1/jobs?per_page=100")
    require(gates["total_count"] <= 100, "site job envelope exceeded")
    for name in ("receiver-checks", "qualify"):
        successful_gate(gates["jobs"], name)
    listing = api(route + "/artifacts?per_page=100")
    require(listing["total_count"] <= 100, "artifact census exceeds envelope")
    name = "qualified-tetris-" + number
    found = [item for item in listing["artifacts"] if item["name"] == name]
    require(
        len(found) == 1 and not found[0]["expired"],
        "artifact absent, expired or ambiguous",
    )
    item = found[0]
    require(
        bool(re.fullmatch("sha256:[0-9a-f]{64}", item["digest"] or "")),
        "missing platform digest",
    )
    output({"artifact": run_number(item["id"]), "digest": item["digest"]})


def unpack():
    archive = pathlib.Path("artifact.zip")
    require(archive.stat().st_size <= 16 * 1024 * 1024, "archive over cap")
    require(
        "sha256:" + sha(archive.read_bytes()) == os.environ["ARTIFACT_DIGEST"],
        "platform digest mismatch",
    )
    root = pathlib.Path("accepted-tetris")
    root.mkdir()
    with zipfile.ZipFile(archive) as source:
        names = set()
        total = 0
        for entry in source.infolist():
            parts = pathlib.PurePosixPath(entry.filename).parts
            require(
                parts
                and not entry.filename.startswith("/")
                and not {".", ".."}.intersection(entry.filename.split("/"))
                and "\\" not in entry.filename,
                "unsafe archive path",
            )
            require(entry.filename not in names, "duplicate archive path")
            names.add(entry.filename)
            allowed = (
                entry.filename
                in {
                    "qualification.json",
                    "delivery-proof/report.json",
                }
                or entry.filename in {"dist/" + file for file in FILES}
                or bool(
                    re.fullmatch(
                        r"delivery-proof/[0-9a-f]{64}\.(png|bin)", entry.filename
                    )
                )
            )
            require(entry.is_dir() or allowed, "unexpected archive entry")
            require(not stat.S_ISLNK(entry.external_attr >> 16), "archive symlink")
            if entry.is_dir():
                continue
            total += entry.file_size
            require(
                entry.file_size <= 8 * 1024 * 1024
                and total <= 16 * 1024 * 1024
                and len(names) <= 512,
                "archive expansion cap exceeded",
            )
            file = root / entry.filename
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(source.read(entry))
    manifest = json.loads((root / "qualification.json").read_text())
    require(manifest["siteRepository"] == SITE, "wrong manifest host")
    require(manifest["siteHead"] == os.environ["GITHUB_SHA"], "wrong site source")
    require(
        manifest["siteRun"] == os.environ["GITHUB_RUN_ID"],
        "wrong qualified run",
    )
    require(set(manifest["files"]) == FILES, "unexpected file list")
    trusted_tetris(manifest["source"], manifest["tetrisRun"])
    require(
        api(f"/repos/{TETRIS}/commits/main")["sha"] == manifest["source"],
        "Tetris main moved; requalify",
    )
    actual = {
        p.relative_to(root / "dist").as_posix(): sha(p.read_bytes())
        for p in (root / "dist").rglob("*")
        if p.is_file()
    }
    require(actual == manifest["files"], "accepted files changed")
    require(manifest["suites"] == SUITES, "browser census mismatch")
    proofs = manifest["screenshots"]
    identities = {(p["project"], p["scope"], p["name"]) for p in proofs}
    expected = {
        (project, scope, name)
        for project in SCREENSHOT_PROJECTS
        for scope in SCREENSHOT_SCOPES
        for name in SCREENSHOT_NAMES
    }
    require(len(proofs) == 12 and identities == expected, "screenshot census mismatch")
    require(
        json.loads((root / "delivery-proof/report.json").read_text()) == proofs,
        "screenshot report mismatch",
    )
    for proof in proofs:
        digest = proof["sha256"]
        require(bool(re.fullmatch("[0-9a-f]{64}", digest)), "invalid screenshot digest")
        data = (root / "delivery-proof" / (digest + ".png")).read_bytes()
        require(
            data[:8] == b"\x89PNG\r\n\x1a\n" and sha(data) == digest,
            "screenshot bytes mismatch",
        )
    require(
        manifest["pixelInspection"] == "PENDING_EXTERNAL_REVIEW",
        "unexpected screenshot review claim",
    )


def verify_current():
    release_event()
    require(
        current_main(TETRIS) == revision(os.environ["QUALIFICATION_HEAD"]),
        "Tetris main moved before publication",
    )
    require(
        current_main(SITE) == revision(os.environ["GITHUB_SHA"]),
        "site main moved before publication",
    )


def compose():
    import shutil

    root = pathlib.Path("accepted-tetris")
    manifest = json.loads((root / "qualification.json").read_text())
    require(
        api(f"/repos/{TETRIS}/commits/main")["sha"] == manifest["source"],
        "Tetris main moved before composition; requalify",
    )
    target = pathlib.Path("site/tetris")
    require(not target.exists(), "unexpected existing Tetris destination")
    shutil.copytree(root / "dist", target)
    actual = {
        p.relative_to(target).as_posix(): sha(p.read_bytes())
        for p in target.rglob("*")
        if p.is_file()
    }
    require(actual == manifest["files"], "site composition changed output bytes")


if __name__ == "__main__":
    import sys

    actions = {
        "resolve": resolve,
        "verify-site-test": verify_site_test,
        "verify-current": verify_current,
        "inventory-before": inventory_before,
        "inventory-after": inventory_after,
        "package": package,
        "select-artifact": select_artifact,
        "unpack": unpack,
        "compose": compose,
    }
    require(
        len(sys.argv) == 2 and sys.argv[1] in actions,
        "explicit receiver action required",
    )
    actions[sys.argv[1]]()
