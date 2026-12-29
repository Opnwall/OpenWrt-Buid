"""Keep three complete releases per firmware family. Never prune other families."""
import json
import os
import re
import subprocess
import sys

FAMILIES = {"gemtek-xg2010g", "gemtek-xr1710g", "zwrt", "tyfza1", "be6500", "an7581"}


def expired(releases, family, run, attempt):
    if family not in FAMILIES:
        raise ValueError("Unknown firmware family")
    pattern = re.compile(re.escape(family) + r"-[0-9]{8}-([0-9]+)-([0-9]+)")
    published = []
    current = None
    for item in releases:
        tag = item["tag_name"]
        match = pattern.fullmatch(tag)
        if not match or item["draft"] or item["prerelease"] or not item["published_at"]:
            continue
        if match.groups() == (run, attempt):
            assets = item["assets"]
            if not assets or not all(a["state"] == "uploaded" for a in assets):
                raise RuntimeError("New release upload incomplete")
            current = tag
        published.append((item["published_at"], item["id"], tag))
    retained = sorted(published, reverse=True)
    if current not in [r[2] for r in retained[:3]]:
        raise RuntimeError("Current release not confirmed, skipping cleanup")
    return [r[2] for r in retained[3:]]


if __name__ == "__main__":
    repo = os.environ["GITHUB_REPOSITORY"]
    pages = json.loads(subprocess.check_output([
        "gh", "api", "--paginate", "--slurp", f"repos/{repo}/releases?per_page=100"
    ]))
    for tag in expired([v for page in pages for v in page], sys.argv[1],
                       os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"]):
        subprocess.run(["gh", "release", "delete", tag, "--repo", repo,
                        "--cleanup-tag", "--yes"], check=True)
