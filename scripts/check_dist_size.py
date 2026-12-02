"""Refuse a wheel or sdist that PyPI would turn away for its size.

PyPI takes no file over the project's per-file limit and answers the upload with
"400 File too large". The release job uploads only after the GitHub release is
published, so a file over the limit leaves a release out and nothing on PyPI. The
release workflow runs this right after the build, before anything is published, and a
`workflow_dispatch` rehearsal fails on it the same way.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

#: PyPI's per-file limit for the `azimut` project. Raise it only once PyPI has
#: granted a larger one.
LIMIT = 100 * 1024 * 1024


def too_large(paths: list[Path], limit: int = LIMIT) -> list[tuple[str, int]]:
    """Each file over `limit`, with its size in bytes."""
    return [(path.name, path.stat().st_size) for path in paths if path.stat().st_size > limit]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dist", type=Path, help="the folder holding the built wheel and sdist")
    args = parser.parse_args(argv)
    built = sorted(path for path in args.dist.iterdir() if path.suffix in (".whl", ".gz"))
    if not built:
        print(f"no wheel or sdist in {args.dist}", file=sys.stderr)
        return 1
    for path in built:
        print(f"{path.name}: {path.stat().st_size / 2**20:.1f} MiB of {LIMIT / 2**20:.0f} MiB")
    over = too_large(built, LIMIT)
    for name, size in over:
        print(f"{name} is {size / 2**20:.1f} MiB, over PyPI's {LIMIT / 2**20:.0f} MiB", file=sys.stderr)
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
