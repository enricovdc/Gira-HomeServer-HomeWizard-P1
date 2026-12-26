# Gira HomeServer – HomeWizard P1 live meter (LBS 20502)

[![CI](https://github.com/enricovdc/Gira-HomeServer-HomeWizard-P1/actions/workflows/ci.yml/badge.svg)](https://github.com/enricovdc/Gira-HomeServer-HomeWizard-P1/actions/workflows/ci.yml)

HSL3 logic module for the Gira HomeServer / FacilityServer (firmware ≥ 4.13)
that polls a [HomeWizard P1 meter](https://www.homewizard.com/p1-meter/) over
its local API (`/api/v1/data`) and publishes the figures a peak control loop
needs: per-phase current and power, net total, the meter's own monthly peak,
and a heartbeat for a watchdog.

The module makes **no decisions**. Comparison, shed level and load priorities
are built with standard blocks in the graphical logic editor — see
"Building the budget" in the [help page](help/log20502.html).

How this module fits with the others, with worksheets for the logic editor:
[Energy management on the Gira HomeServer](https://github.com/enricovdc/Gira-Homeserver-Energy-Management).

## Why current is derived instead of read

The API does expose `active_current_l1_a`, but the smart meter reports whole
amperes, so 3.4 A and 4.4 A are indistinguishable. Current is therefore
derived from the per-phase power:

    I = |P| / U      with U from the meter, or NominalVoltage as fallback

That yields tenths of an ampere, which is the resolution a control loop needs.
The current is absolute because a fuse has no direction: during export the
power is negative, but the conductor still carries current.

Values are never averaged or smoothed; a peak loop needs the instantaneous
figure, and any filtering belongs in the logic that consumes it.

## Fail behavior — wire the watchdog

On a failed poll the module holds the last known values and only the
**Heartbeat** output stops toggling. Connect Heartbeat to block **9031
Watchdog** (30 seconds at the default 2 second poll); that watchdog is the single signal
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
| NominalVoltage | 230 | used when the meter reports no voltage in the 100–300 V window; values outside 100–300 fall back to 230 |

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
  meter simply has no L2/L3. A missing field is zero. When only a total is
  reported, it is published on phase 1.
- An answer without any power field counts as a failed poll: the P1 meter is
  online but gets no data from the smart meter, and 0 A would look like a
  completely free connection.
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

First enable the local API in the HomeWizard Energy app: **Settings → Meters →
your meter → Local API**. Without it every poll fails. Give the meter a fixed
IP address in your router and use that in `Url`.

Import [`dist/20502_p1_live_meter.hslz`](dist/20502_p1_live_meter.hslz) in
Experte via **Logikbausteine → Importieren**.
The module appears under *Custom modules → Energy → P1 live meter*.

LBS number 20502 is in the third-party range (20000+). Register it on the
hs-help.net wiki ("LBS-Nummern Vergabe") before publishing outside your own
installation.

## Building from source

Requires the Gira HomeServer SDK (proprietary, not included — Gira ships it
as a documentation zip) and a **Python 3.9** interpreter, because the
generator is distributed as Python 3.9 bytecode that newer interpreters
cannot load. No Python 3.9 on your system? `uv python install 3.9` gets one
in seconds.

```bash
export GIRA_SDK_DIR="/path/to/Gira HomeServer SDK Doku"   # the unzipped SDK archive
export PYTHON39="$(uv python find 3.9)"                   # optional, default: python3.9

python tools/build.py hsl    # build/20502_p1_live_meter.hsl
python tools/build.py hslz   # build/20502_p1_live_meter.hslz (hsl + help + style.css)
```

`GIRA_SDK_DIR` may point at the SDK archive root: `generator3.cpython-39.pyc`
and the Experte help stylesheet are found recursively (of the several
`style.css` files in the SDK, the *Help Template* one is chosen).

After the generator runs, the build validates record 5000 of the `.hsl`
structurally: 22 fields (the HSL3 layout — the HSL2-era 20 plus two trailing
fields), the embedded input/output counts, and that every label is a complete
quoted string. This catches labels accidentally containing `|` or `"`, which
Experte's unescaped parser would reject with "Definition of record type 5000
is faulty".

Two config.json details the generator insists on: the timer list key is
`"timers"` (plural — `"timer"` fails with a TypeError), and `"stores": []`
is declared explicitly, matching the SDK examples.

### Refreshing dist/

`build/` is throwaway generator output and gitignored. After changing the
module source or config, rebuild and copy the artifacts into `dist/`, then
commit:

```bash
python tools/build.py hslz
cp build/20502_p1_live_meter.hsl build/20502_p1_live_meter.hslz dist/
```

## Tests

```bash
pip install pytest requests
pytest
```

The suite stubs the HSL3 framework (synchronous threads, recorded outputs)
and covers current derivation, single-phase fallback, heartbeat/watchdog
behavior, failure handling, parameter clamping, and the iso-8859-15 byte
encoding required for string outputs.
