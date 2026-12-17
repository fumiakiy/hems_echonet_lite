"""Bundle the working tree for a local Home Assistant Compose deployment."""

import argparse
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components/echonet_lite"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", type=int, help="Local Airy build number")
    args = parser.parse_args()
    base = (ROOT / "version.txt").read_text().strip()
    if args.revision < 1 or not re.fullmatch(r"\d+\.\d+\.\d+", base):
        parser.error("Invalid version or build number")
    version = f"{base}+airy.{args.revision}"
    output = ROOT / "dist" / f"echonet_lite-{version}-compose.zip"
    output.parent.mkdir(exist_ok=True)
    manifest = json.loads((COMPONENT / "manifest.json").read_text())
    if manifest["domain"] != "echonet_lite":
        parser.error("Unexpected domain")
    manifest["version"] = version
    prefix = "airy/echonet_lite/"
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for name in (
            "compose.airy.yaml",
            "README.ja.md",
            "airy-timers.yaml",
            "airy-zones.yaml",
        ):
            archive.write(ROOT / "deploy" / name, name)
        archive.write(ROOT / "LICENSE", prefix + "LICENSE")
        archive.writestr(
            prefix + "manifest.json", json.dumps(manifest, indent=2) + "\n"
        )
        for path in sorted(COMPONENT.rglob("*")):
            if path == COMPONENT / "manifest.json" or not path.is_file():
                continue
            if path.suffix in {".py", ".json", ".png", ".yaml"}:
                archive.write(path, prefix + path.relative_to(COMPONENT).as_posix())
    print(output)


if __name__ == "__main__":
    main()
