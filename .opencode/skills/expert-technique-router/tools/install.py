#!/usr/bin/env python3
"""Copy this skill to an explicitly chosen skills root. Never overwrite an existing skill."""
import argparse
from pathlib import Path
import shutil
import sys

FILES = ("SKILL.md", "AGENTS_BOOTSTRAP.md", "SOUL_BOOTSTRAP.md", "README.md",
         "references/universal-methods.md", "references/techniques-t001-t130.template.md",
         "examples/checkpoint.json", "tools/validate_checkpoint.py")

def install(root):
    source = Path(__file__).resolve().parents[1]
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("skills root must be an existing directory")
    dest = root / "expert-technique-router"
    # Atomic directory creation reserves the name; an existing path is never touched.
    dest.mkdir(exist_ok=False)
    try:
        for name in FILES:
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with (source / name).open("rb") as src, target.open("xb") as out:
                shutil.copyfileobj(src, out)
    except Exception:
        # Fail closed: leave partial new directory visible; never recursively delete user data.
        raise RuntimeError(f"Partial NEW installation at {dest}; inspect it before removing/retrying")
    return dest

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skills-root", required=True, help="Existing active skills root (category folder if host requires it)")
    args = parser.parse_args()
    try:
        print(f"Installed: {install(args.skills_root)}")
    except (OSError, ValueError, RuntimeError) as e:
        print(f"Not installed: {e}", file=sys.stderr)
        return 1
    print("Enable the host's actual loader or persistent instructions using AGENTS_BOOTSTRAP.md.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
