"""Download only the weights required by Frameforge's one-stage pipeline."""

import argparse
from pathlib import Path

from huggingface_hub import snapshot_download


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--files", nargs="+", required=True)
    args = parser.parse_args()
    snapshot = Path(snapshot_download(repo_id=args.repo, allow_patterns=args.files, max_workers=2))
    missing = [filename for filename in args.files if not (snapshot / filename).is_file()]
    if missing:
        raise RuntimeError(f"Model download incomplete: {', '.join(missing)}")
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    if not args.destination.exists():
        args.destination.symlink_to(snapshot, target_is_directory=True)
    print(f"One-stage model ready at {args.destination}")


if __name__ == "__main__":
    main()
