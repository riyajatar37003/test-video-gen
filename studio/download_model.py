"""Download only the weights required by Frameforge's one-stage pipeline."""

import argparse
from pathlib import Path
import time
from typing import Callable


def download_snapshot(
    repo: str,
    files: list[str],
    fetch: Callable[..., str] | None = None,
    pause: Callable[[float], None] = time.sleep,
    revision: str | None = None,
) -> Path:
    import httpx

    if fetch is None:
        from huggingface_hub import snapshot_download

        fetch = snapshot_download

    for attempt in range(1, 129):
        try:
            options = {"revision": revision} if revision else {}
            return Path(fetch(repo_id=repo, allow_patterns=files, max_workers=2, **options))
        except httpx.TransportError as exc:
            if attempt == 128:
                raise RuntimeError("Model download interrupted 128 times; check your network.") from exc
            print(f"Network interrupted; resuming cached model download (retry {attempt}/128).", flush=True)
            pause(min(attempt, 5))
    raise RuntimeError("Model download retry loop ended unexpectedly.")

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--files", nargs="+", required=True)
    parser.add_argument("--revision")
    args = parser.parse_args()
    snapshot = download_snapshot(args.repo, args.files, revision=args.revision)
    missing = [filename for filename in args.files if not (snapshot / filename).is_file()]
    if missing:
        raise RuntimeError(f"Model download incomplete: {', '.join(missing)}")
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    if args.destination.is_symlink() and args.destination.resolve() != snapshot.resolve():
        raise RuntimeError("Downloaded files belong to a different snapshot than the existing model link.")
    if not args.destination.exists():
        args.destination.symlink_to(snapshot, target_is_directory=True)
    print(f"Model ready at {args.destination}")


if __name__ == "__main__":
    main()
