"""Build portable desktop kits from the project wheel."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


def build(out):
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder)
        subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-index",
                        "--no-build-isolation", "-w", folder, "."], cwd=ROOT, check=True)
        wheel, = temp.glob(f"research_ledger-{VERSION}-*.whl")
        skills = []
        with zipfile.ZipFile(wheel) as source:
            base = "research_ledger/data/templates/"
            for name in ("research-ledger", "field-notes", "research-review"):
                path = temp / (name + ".zip")
                skills.append(path)
                with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as skill:
                    core = name == "research-ledger"
                    skill.writestr("SKILL.md", source.read(base + ("SKILL.md" if core else name + ".md")))
                    if core:
                        for file in source.namelist():
                            if file.startswith(base + "references/") and file.endswith(".md"):
                                skill.writestr(file[len(base):], source.read(file))
        hashes = []
        for client in ("workbuddy", "traework"):
            package = out / f"research-ledger-{client}-{VERSION}-preview.zip"
            with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as kit:
                kit.writestr("client.txt", client)
                for item in [wheel, HERE / "install.py", ROOT / "LICENSE", ROOT / "docs/DESKTOP_ZH.md", ROOT / "docs/DESKTOP.md", *skills]:
                    kit.write(item, item.name)
            hashes.append(f"{sha256(package.read_bytes()).hexdigest()}  {package.name}")
        (out / "SHA256SUMS").write_text("\n".join(hashes) + "\n", encoding="ascii")


if __name__ == "__main__":
    build(ROOT / "dist/desktop")
