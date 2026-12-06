"""Fill the content-addressed Gemini extraction cache for a project.

Usage: uv run python -m strata.extract.warm --project data/projects/alpha --limit 20
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from strata import config
from strata.extract.prompts import AUDIO_KINDS
from strata.extract.runner import Extractor, cache_file
from strata.graph.util import sha256_file
from strata.ingest.project import load_project, read_manifest, capture_path


def load_repo_env() -> None:
    """Load simple KEY=value entries without printing or overriding process env."""
    env_path = config.REPO_ROOT / ".env"
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(name, value)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--limit", type=int, default=20, help="maximum new model calls; video is skipped by default")
    parser.add_argument("--capture-ids", nargs="*", help="only warm these manifest capture ids, in manifest order")
    parser.add_argument("--include-video", action="store_true", help="allow video processing (may use many model calls)")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")

    load_repo_env()
    if not config.gemini_api_key():
        parser.error("GEMINI_API_KEY is not set in the environment or repo .env")
    project_dir = Path(args.project)
    if not project_dir.is_absolute():
        project_dir = config.REPO_ROOT / project_dir
    info = load_project(project_dir)
    entries = read_manifest(info)
    if args.capture_ids:
        requested = set(args.capture_ids)
        found = {e.capture_id for e in entries}
        missing = requested - found
        if missing:
            parser.error("unknown capture id(s): " + ", ".join(sorted(missing)))
        entries = [e for e in entries if e.capture_id in requested]

    extractor = Extractor("gemini")
    calls = skipped = 0
    errors = []
    for entry in entries:
        if calls >= args.limit:
            break
        path = capture_path(info, entry.file)
        if entry.kind == "video" and not args.include_video:
            skipped += 1
            print(f"skip {entry.capture_id}: video can expand into multiple calls (use --include-video explicitly)")
            continue
        if entry.kind != "video":
            version = config.PROMPT_VERSIONS[entry.kind]
            cached = cache_file(sha256_file(path), version).is_file()
            if cached:
                skipped += 1
                print(f"cached {entry.capture_id}")
                continue
        before = sum(m.calls for m in extractor.usage.snapshot())
        try:
            extractor.extract(path, entry.kind)
        except Exception as exc:
            errors.append((entry.capture_id, str(exc)))
            print(f"failed {entry.capture_id}: {type(exc).__name__}: {exc}")
            # A rate limit means further requests are unlikely to succeed now.
            if "429" in str(exc) or "quota" in str(exc).lower() or "rate" in str(exc).lower():
                break
            continue
        after = sum(m.calls for m in extractor.usage.snapshot())
        calls += after - before
        print(f"cached {entry.capture_id} ({entry.kind}); {calls}/{args.limit} model call(s)")

    print(f"Warm complete: {calls} new model call(s), {skipped} skipped, {len(errors)} failed.")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
