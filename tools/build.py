#!/usr/bin/env python3
"""Build the deployable .hsl and the importable .hslz for module 20502.

The Gira HomeServer SDK is proprietary and not part of this repository.
Point the script at your local copy:

    GIRA_SDK_DIR   the unzipped SDK archive ("Gira HomeServer SDK Doku") or
                   any directory containing generator3.cpython-39.pyc and
                   style.css - both are searched recursively. Of the several
                   style.css files in the SDK, the Help Template one is
                   chosen; the doc_extra ones are doxygen stylesheets.
    PYTHON39       Python 3.9 interpreter for the generator bytecode
                   (default: python3.9). Newer interpreters cannot load
                   3.9 bytecode; "uv python install 3.9" provides one.

Usage:
    python tools/build.py hsl     generate build/20502_p1_live_meter.hsl
    python tools/build.py hslz    generate the .hsl and package the .hslz
    python tools/build.py check   verify record 5000 of an existing .hsl
"""

import os
import pathlib
import subprocess
import sys
import zipfile

REPO = pathlib.Path(__file__).resolve().parent.parent
LBS_ID = "20502"
NAME = "20502_p1_live_meter"
CONFIG = REPO / "src" / "config.json"
HELP_FILE = REPO / "help" / f"log{LBS_ID}.html"
BUILD = REPO / "build"
HSL = BUILD / f"{NAME}.hsl"
HSLZ = BUILD / f"{NAME}.hslz"

# 5000|"cat\name"|remanent|n_in|labels...|n_out|labels...|"version"|0|0
# The HSL3 generator appends two trailing 0 fields to the HSL2-era layout.
N_INPUTS = 4
N_OUTPUTS = 10
EXPECTED_5000_FIELDS = 4 + N_INPUTS + 1 + N_OUTPUTS + 1 + 2


def die(message):
    sys.exit("error: " + message)


def find_in_sdk(filename):
    sdk_dir = os.environ.get("GIRA_SDK_DIR")
    if not sdk_dir:
        die(
            "GIRA_SDK_DIR is not set. Download the Gira HSL3 SDK "
            "(logic module SDK for HomeServer/FacilityServer firmware >= 4.13) "
            "and set GIRA_SDK_DIR to its directory."
        )
    root = pathlib.Path(sdk_dir)
    if not root.is_dir():
        die(f"GIRA_SDK_DIR does not exist: {root}")
    matches = sorted(root.rglob(filename))
    if not matches:
        die(f"{filename} not found anywhere under {root}")
    # The SDK ships several style.css files; the help pages pair with the
    # one in "Help Template", not the doxygen stylesheets in doc_extra/
    preferred = [m for m in matches if "Help Template" in str(m)]
    return (preferred or matches)[0]


def build_hsl():
    generator = find_in_sdk("generator3.cpython-39.pyc")
    python39 = os.environ.get("PYTHON39", "python3.9")
    BUILD.mkdir(exist_ok=True)

    result = subprocess.run(
        [python39, str(generator), "--source", str(CONFIG), "--target", str(HSL)],
        cwd=CONFIG.parent,
    )
    if result.returncode != 0:
        die(f"generator exited with {result.returncode}")
    if not HSL.is_file():
        die(f"generator reported success but {HSL} is missing")

    check_hsl()
    print(f"built {HSL.relative_to(REPO)}")


def check_hsl():
    if not HSL.is_file():
        die(f"{HSL} not found - run 'python tools/build.py hsl' first")
    for line in HSL.read_text(encoding="iso-8859-15").splitlines():
        if not line.startswith("5000|"):
            continue
        fields = line.split("|")
        if len(fields) != EXPECTED_5000_FIELDS:
            die(
                f"record 5000 has {len(fields)} fields, expected "
                f"{EXPECTED_5000_FIELDS} - a label likely contains "
                '"|" or a quote'
            )
        # Structural check: counts embedded in the record must match, and
        # every label must still be a complete quoted string
        if fields[3] != str(N_INPUTS) or fields[4 + N_INPUTS] != str(N_OUTPUTS):
            die("record 5000 input/output counts do not match the config")
        labels = fields[4:4 + N_INPUTS] + fields[5 + N_INPUTS:5 + N_INPUTS + N_OUTPUTS]
        for label in labels:
            if not (label.startswith('"') and label.endswith('"') and len(label) > 1):
                die(f"corrupt label field in record 5000: {label}")
        print(f"record 5000 OK ({len(fields)} fields, {len(labels)} labels)")
        return
    die("no record 5000 found in the .hsl")


def build_hslz():
    if not HSL.is_file():
        build_hsl()
    style_css = find_in_sdk("style.css")

    # Flat layout, no subdirectories - Experte finds help only at the root
    with zipfile.ZipFile(HSLZ, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(HSL, arcname=HSL.name)
        help_text = HELP_FILE.read_text(encoding="utf-8")
        help_text = help_text.replace('href="../style.css"', 'href="style.css"')
        archive.writestr(HELP_FILE.name, help_text)
        archive.write(style_css, arcname="style.css")

    print(f"built {HSLZ.relative_to(REPO)}")
    print("import in Experte via Logikbausteine -> Importieren")


def main():
    commands = {"hsl": build_hsl, "hslz": build_hslz, "check": check_hsl}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__.strip())
    commands[sys.argv[1]]()


if __name__ == "__main__":
    main()
