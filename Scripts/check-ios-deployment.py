import plistlib
import re
import subprocess
import sys
from pathlib import Path


def version(value):
    parts = tuple(int(part) for part in value.split("."))
    return (parts + (0, 0, 0))[:3]


def check_bundle(app, minimum):
    checked = 0
    for plist_path in sorted(app.rglob("Info.plist")):
        bundle = plist_path.parent
        if bundle.suffix not in {".app", ".appex", ".framework"}:
            continue
        with plist_path.open("rb") as handle:
            info = plistlib.load(handle)
        if "iPhoneOS" not in info.get("CFBundleSupportedPlatforms", []):
            continue

        declared = version(info["MinimumOSVersion"])
        executable = bundle / info["CFBundleExecutable"]
        build = subprocess.check_output(["xcrun", "vtool", "-show-build", executable], text=True)
        floors = re.findall(r"\bplatform\s+IOS\s+minos\s+(\d+(?:\.\d+)+)", build)
        if not floors or max(map(version, floors)) > minimum or declared > minimum:
            raise ValueError(f"{bundle.name}: plist {declared}, Mach-O {floors}")
        if bundle.suffix in {".app", ".appex"} and declared != minimum:
            raise ValueError(f"{bundle.name}: expected minimum {minimum}, found {declared}")
        print(f"{bundle.name}: Info.plist {info['MinimumOSVersion']}, Mach-O {', '.join(floors)}")
        checked += 1

    if checked == 0:
        raise ValueError("No iPhoneOS bundles found")

    widget = app / "PlugIns" / "Loop Widget Extension.appex"
    with (widget / "Info.plist").open("rb") as handle:
        executable = widget / plistlib.load(handle)["CFBundleExecutable"]
    imports = subprocess.check_output(["xcrun", "nm", "-um", executable], text=True)
    if any("StrokeShapeView" in line and "weak external" not in line for line in imports.splitlines()):
        raise ValueError("Widget requires SwiftUI StrokeShapeView at launch")


if __name__ == "__main__":
    check_bundle(Path(sys.argv[1]), version(sys.argv[2]))
