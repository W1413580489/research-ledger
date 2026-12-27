"""Compatibility entry point for local Codex marketplace builds."""
import argparse
from pathlib import Path
from research_ledger.codex_bundle import build

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="New dedicated directory for the local marketplace")
    parser.add_argument("--root", default=None, type=Path, help="Optional initialized ledger to pre-register in user-local picker (or lock when --fixed-root is set)")
    parser.add_argument("--fixed-root", action="store_true", help="Lock the plugin to --root instead of multi-project explicit binding")
    parser.add_argument("--lang", choices=["zh", "en"], help="Override the plugin UI language")
    parser.add_argument("--bindings-dir", default=None, type=Path, help="Optional override directory for user-local bindings.json")
    parser.add_argument("--mode", choices=["core", "full"], default="core")
    args = parser.parse_args()
    build(args.output, mode=args.mode, root=args.root, lang=args.lang, fixed_root=args.fixed_root, bindings_dir=args.bindings_dir)
