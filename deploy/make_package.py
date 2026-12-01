"""Collect what the server needs into deploy/shopwise-package.zip.

Run from the project folder:  python deploy/make_package.py
The raw dataset, backups and your local demo data are left out.
"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "deploy" / "shopwise-package.zip"
FILES = ["server.py", "requirements-server.txt", "data/warehouse.db",
         "admin/index.html", "admin/admin.css", "admin/admin.js",
         "store/index.html", "store/store.css", "store/store.js", "store/photos/README.txt", "deploy/setup.sh"]


def main():
    photos = [p.relative_to(ROOT).as_posix() for p in (ROOT / "store" / "photos").glob("*")
              if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}]
    missing = [f for f in FILES if not (ROOT / f).is_file()]
    if missing:
        raise SystemExit(f"Missing: {', '.join(missing)}")
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for name in FILES + photos:
            data = (ROOT / name).read_bytes()
            if name.endswith(".sh"):
                data = data.replace(b"\r\n", b"\n")  # Linux needs Unix line endings
            z.writestr("shopwise/" + name, data)
    print(f"{OUT.relative_to(ROOT)}  ({OUT.stat().st_size / 1e6:.1f} MB, {len(FILES) + len(photos)} files)")


if __name__ == "__main__":
    main()
