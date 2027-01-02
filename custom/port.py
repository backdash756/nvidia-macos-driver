#!/usr/bin/env python3
"""Build a new patch branch and verify every disposition before building."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def inventory():
    return json.loads((ROOT / "custom/patches.json").read_text())


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_boost_release(version, tag):
    rules = json.loads((ROOT / "custom/runtime-settings.json").read_text())
    plan = rules["boost"]["releases"].get(version)
    if not plan:
        raise ValueError(f"{version}: review upstream boost support and installer migration in runtime-settings.json")
    sources = rules["boost"]["reviewed_sources"]
    if set(plan["sources"]) != set(sources):
        raise ValueError(f"{version}: incomplete boost source review")
    for path in sources:
        source = subprocess.run(["git", "show", f"{tag}:{path}"], cwd=ROOT, capture_output=True)
        if source.returncode or hashlib.sha256(source.stdout).hexdigest() != plan["sources"][path]:
            raise ValueError(f"{version}: {path} changed; review NVRM_610_BOOST=apps before proceeding")
    return plan


def release(version):
    config = inventory()
    plan = config["releases"].get(version)
    if not plan:
        raise ValueError(f"{version}: add a reviewed release plan and exact tag SHA first")
    # The archived 3.3 plan predates these additions.
    # No later release may inherit this exception.
    if version == "3.3":
        config = dict(config, patches=[p for p in config["patches"]
                                      if not p.get("introduced_in_stand_u") and p["id"] not in {"NM-HEVC-USERD-READBACK", "NM-NVENC-USERD-READBACK", "NM-PIXEL-SAMPLER-VARYLINK"}])
    ids = {patch["id"] for patch in config["patches"]}
    if version != "3.3" and "NM-HEVC-USERD-READBACK" not in ids:
        raise ValueError("missing mandatory HEVC submission review")
    if version != "3.3" and "NM-NVENC-USERD-READBACK" not in ids:
        raise ValueError("missing mandatory NVENC submission review")
    if version != "3.3" and "NM-PIXEL-SAMPLER-VARYLINK" not in ids:
        raise ValueError("missing mandatory pixel sampler varying review")
    if set(plan["patches"]) != ids:
        raise ValueError(f"{version}: the release plan must account for exactly {sorted(ids)}")
    if git("rev-parse", f"refs/tags/v{version}^{{commit}}") != plan["tag"]:
        raise ValueError(f"{version}: official tag SHA does not match the reviewed release")
    seen = set()
    for patch in config["patches"]:
        key = patch["id"]
        if key in seen or not set(patch["depends_on"]) <= seen:
            raise ValueError(f"{key}: duplicate patch or missing/out-of-order dependency")
        seen.add(key)
        decision = plan["patches"][key]
        state = decision["state"]
        if state not in {"applied", "adapted", "upstream"}:
            raise ValueError(f'{patch["id"]}: unsupported or incomplete disposition')
        if state != "applied" and not all(decision.get(key) for key in ("evidence", "tests")):
            raise ValueError(f'{patch["id"]}: {state} requires code evidence and a regression test')
        if state == "applied" and not set(patch["files"]) <= set(decision.get("files", {})):
            raise ValueError(f"{key}: missing reference file digests")
        if state == "applied" and not set(patch["tests"]) <= set(plan["tests"]) | set(decision.get("tests", [])):
            raise ValueError(f"{key}: missing reference regression tests")
        if not decision.get("files") or not all(
            re.fullmatch(r"[a-f0-9]{64}", digest) for digest in decision["files"].values()
        ):
            raise ValueError(f'{patch["id"]}: missing reviewed file digests')
    return config, plan | {"boost": verify_boost_release(version, plan["tag"])}


def patch_identity(commit):
    diff = git("show", "--format=", "--no-ext-diff", "--no-renames", commit)
    result = subprocess.check_output(["git", "patch-id", "--stable"], input=diff + "\n", text=True)
    return result.split()[0]


def historical_patch_commits(config, plan):
    """Use explicit reference mappings for accepted commits predating patch trailers."""
    reference_plan = config["releases"][config["reference_version"]]["patches"]
    commits = {}
    for patch in config["patches"]:
        key = patch["id"]
        reference = reference_plan[key].get("reference_commit")
        if reference is None:
            continue
        if reference != patch["reference_commit"]:
            raise ValueError(f"{key}: historical reference disagrees with inventory")
        decision = plan["patches"][key]
        candidates = {reference}
        if decision["state"] == "adapted":
            candidates.add(decision["port_commit"])
        for candidate in candidates:
            if candidate in commits:
                raise ValueError(f"{key}: historical commit already assigned to {commits[candidate]}")
            commits[candidate] = key
    return commits


def commit_patch_tags(commit, historical):
    message = git("show", "-s", "--format=%B", commit)
    tags = re.findall(r"^Custom-Patch: ([-A-Z0-9]+)$", message, re.M)
    # A port created by cherry-pick -x preserves the reviewed source identity.
    sources = [commit] + re.findall(r"^\(cherry picked from commit ([a-f0-9]{40})\)$", message, re.M)
    matches = {historical[source] for source in sources if source in historical}
    if len(matches) > 1 or (matches and tags and set(tags) != matches):
        raise ValueError(f"{commit}: conflicting historical patch assignment")
    return tags or sorted(matches)


def verify_version(version):
    config, plan = release(version)
    git("merge-base", "--is-ancestor", plan["tag"], "HEAD")
    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("the tracked build tree is dirty")
    for path, digest in (plan["boost"]["sources"] | plan["boost"].get("patched_sources", {})).items():
        if sha256(ROOT / path) != digest:
            raise ValueError(f"{version}: {path} differs from the reviewed boost source")
    patches = {}
    historical = historical_patch_commits(config, plan)
    for commit in git("rev-list", "--reverse", f'{plan["tag"]}..HEAD').splitlines():
        tags = commit_patch_tags(commit, historical)
        for tag in tags:
            if tag in patches:
                raise ValueError(f"{tag}: multiple candidate commits")
            patches[tag] = commit
    expected = {key for key, value in plan["patches"].items() if value["state"] != "upstream"}
    if set(patches) != expected:
        raise ValueError(f"unaccounted patches. Missing {sorted(expected - set(patches))}, extra {sorted(set(patches) - expected)}")
    result = {}
    for patch in config["patches"]:
        key = patch["id"]
        decision = plan["patches"][key]
        commit = patches.get(key)
        if decision["state"] == "applied" and patch_identity(commit) != patch["patch_id"]:
            raise ValueError(f"{key}: commit has drifted; review and record it as adapted")
        if decision["state"] == "adapted" and patch_identity(commit) != decision["patch_id"]:
            raise ValueError(f"{key}: adapted commit differs from the reviewed patch")
        if decision["state"] == "upstream":
            git("merge-base", "--is-ancestor", decision["upstream_commit"], plan["tag"])
        for path, digest in decision["files"].items():
            if sha256(ROOT / path) != digest:
                raise ValueError(f"{key}: {path} differs from the reviewed source")
        result[key] = {"state": decision["state"], "commit": commit or decision["upstream_commit"]}
    return config, plan, result


def port(version):
    config, plan = release(version)
    if git("status", "--porcelain"):
        raise ValueError("start the port from a clean reference branch")
    reference = git("rev-parse", "HEAD")
    reference_version = config["reference_version"]
    _, _, reviewed = verify_version(reference_version)
    reference_patches = {value["commit"]: key for key, value in reviewed.items()
                         if value["state"] != "upstream"}
    lower = config["releases"][reference_version]["tag"]
    branch = config.get("branch_template", "custom/{version}-rtx5080").format(version=version)
    git("switch", "-c", branch, plan["tag"])
    # The complete tool/history commits follow the functional ones on the reference branch.
    for commit in git("rev-list", "--reverse", f"{lower}..{reference}").splitlines():
        key = reference_patches.get(commit)
        if key:
            decision = plan["patches"][key]
            if decision["state"] == "upstream":
                continue
            if decision["state"] == "adapted":
                commit = decision["port_commit"]
        else:
            key = "documentation/tooling"
        try:
            git("cherry-pick", "-x", commit)
        except subprocess.CalledProcessError:
            raise ValueError(f"{key}: conflict or empty commit {commit}. Inspect the branch and resolve or abort. No build was prepared.") from None
    return verify_version(version)[2]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "port"))
    parser.add_argument("version")
    args = parser.parse_args()
    try:
        answer = port(args.version) if args.command == "port" else verify_version(args.version)[2]
        print(json.dumps(answer, indent=2))
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"STOP: {error}\n")
