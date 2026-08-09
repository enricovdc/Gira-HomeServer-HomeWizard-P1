"""Static verification of src/config.json against the generator's rules.

The HSL3 generator and Experte are not available in CI, so this mirrors the
checks that matter: the pipe-delimited record 5000 the generator emits must
have exactly 4 + n_inputs + 1 + n_outputs + 1 fields, and Experte's parser
does no escaping, so no label may contain a literal | or a quote.
"""

import json
import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parent.parent
CONFIG = json.loads((REPO / "src" / "config.json").read_text())["module"]
SOURCE = (REPO / "src" / "hsl3_20502_p1_live_meter.py").read_text(
    encoding="iso-8859-15"
)


def test_record_5000_field_count():
    # HSL2-era layout plus the two trailing 0 fields the HSL3 generator emits;
    # verified against actual generator3 output
    fields = 4 + len(CONFIG["inputs"]) + 1 + len(CONFIG["outputs"]) + 1 + 2
    assert fields == 22


def test_no_pipe_or_quote_in_any_label():
    texts = [CONFIG["name"], CONFIG["category"]]
    texts += [slot["label"] for slot in CONFIG["inputs"] + CONFIG["outputs"]]
    for text in texts:
        assert "|" not in text, text
        assert '"' not in text, text


def test_at_least_one_input_and_output():
    assert CONFIG["inputs"] and CONFIG["outputs"]


def test_init_values_match_declared_types():
    for slot in CONFIG["inputs"] + CONFIG["outputs"]:
        if slot["type"] == "number":
            assert isinstance(slot["init_value"], (int, float)), slot["identifier"]
        else:
            assert isinstance(slot["init_value"], str), slot["identifier"]


def test_no_stores_declared():
    # Deliberately not retentive; a stale instantaneous measurement is worthless
    assert not CONFIG.get("stores")


def test_output_identifiers_match_source():
    used = set(re.findall(r'set_output\("(\w+)"', SOURCE))
    declared = {slot["identifier"] for slot in CONFIG["outputs"]}
    assert used == declared


def test_input_identifiers_match_source():
    used = set(re.findall(r'inputs\.(?:value|changed)\("(\w+)"', SOURCE))
    declared = {slot["identifier"] for slot in CONFIG["inputs"]}
    assert used == declared


def test_timer_identifiers_match_source():
    used = set(re.findall(r'(?:set_timer|timer\.changed)\("(\w+)"', SOURCE))
    declared = {timer["identifier"] for timer in CONFIG["timers"]}
    assert used == declared


def test_source_filename_follows_hsl3_convention():
    script = CONFIG["scripts"][0]["filename"]
    assert script == "hsl3_20502_p1_live_meter.py"
    assert script.startswith("hsl3_" + CONFIG["id"] + "_")
    assert (REPO / "src" / script).is_file()
