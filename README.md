# Gira HomeServer – HomeWizard P1 live meter (LBS 20502)

HSL3 logic module for the Gira HomeServer / FacilityServer (firmware ≥ 4.13)
that polls a [HomeWizard P1 meter](https://www.homewizard.com/p1-meter/) over
its local API (`/api/v1/data`) and publishes the figures a peak control loop
needs: per-phase current and power, net total, the meter's own monthly peak,
and a heartbeat for a watchdog.

The module makes **no decisions**. Comparison, shed level and load priorities
are built with standard blocks in the graphical logic editor — see
"Building the budget" in the [help page](help/log20502.html).

## Why current is derived instead of read

The API does expose `active_current_l1_a`, but the smart meter reports whole
amperes, so 3.4 A and 4.4 A are indistinguishable. Current is therefore
derived from the per-phase power:

    I = P / U        with U from the meter, or NominalVoltage as fallback

That yields tenths of an ampere, which is the resolution a control loop needs.
Values are never averaged or smoothed; a peak loop needs the instantaneous
figure, and any filtering belongs in the logic that consumes it.

## Fail behavior — wire the watchdog

On a failed poll the module holds the last known values and only the
**Heartbeat** output stops toggling. Connect Heartbeat to block **9031
Watchdog** (time ≈ 10 × poll interval); that watchdog is the single signal
telling your logic the data is no longer live.

Treat that condition as **do not shed**. The fuse protects the installation
anyway, and a house that switches everything off because a meter is offline
is worse than a tripped fuse.

## I/O summary

| Inputs | Default | |
|---|---|---|
| Trigger | 0 | any change polls immediately |
| Url | `http://p1meter.local/api/v1/data` | prefer the IP if mDNS is unreliable |
| PollSeconds | 2 | clamped to 1…60; 1–2 s is the useful range |
| NominalVoltage | 230 | fallback for the current derivation |

| Outputs | |
|---|---|
| CurrentL1/L2/L3 | derived, absolute, two decimals |
| PowerL1/L2/L3 | signed W, negative = export |
| PowerTotal | net W over the whole connection |
| MonthlyPeak | meter-reported highest quarter-hour average this month |
| Heartbeat | toggles 0/1 per successful poll, stops on failure |
| Status | worst-phase current when healthy, failure count when not |

Full documentation: [help/log20502.html](help/log20502.html).

### HomeWizard API notes

- The API omits any data point that is null or unavailable; a single-phase
  meter simply has no L2/L3. Missing fields are zero, never an error. When
  only a total is reported, it is published on phase 1.
- The v1 API's monthly peak field is spelled `montly_power_peak_w` (sic);
  the module accepts both the typo and the corrected spelling.

## Repository layout

```
src/       hsl3_20502_p1_live_meter.py + config.json (HSL3 generator config)
help/      log20502.html (Experte help page, EN)
dist/      ready-built 20502_p1_live_meter.hsl and .hslz
tests/     pytest suite with an HSL3 framework stub — no HomeServer needed
tools/     build.py — generates the .hsl and packages the .hslz
```

## Installing

Import [`dist/20502_p1_live_meter.hslz`](dist/20502_p1_live_meter.hslz) in
Experte via **Logikbausteine → Importieren**.
The module appears under *Custom modules → Energy → P1 live meter*.

LBS number 20502 is in the third-party range (20000+). Register it on the
hs-help.net wiki ("LBS-Nummern Vergabe") before publishing outside your own
installation.

## Building from source

Requires the Gira HSL3 SDK (not included) and a Python 3.9 interpreter for
its generator bytecode:

```bash
export GIRA_SDK_DIR=/path/to/hsl3-sdk     # contains generator3.cpython-39.pyc
export PYTHON39=python3.9                 # optional, this is the default

python tools/build.py hsl    # build/20502_p1_live_meter.hsl
python tools/build.py hslz   # build/20502_p1_live_meter.hslz (hsl + help + style.css)
```

The build verifies the pipe-delimited record 5000 field count, which catches
labels accidentally containing `|` or `"`.

## Tests

```bash
pip install pytest requests
pytest
```

The suite stubs the HSL3 framework (synchronous threads, recorded outputs)
and covers current derivation, single-phase fallback, heartbeat/watchdog
behavior, failure handling, parameter clamping, and the iso-8859-15 byte
encoding required for string outputs.
