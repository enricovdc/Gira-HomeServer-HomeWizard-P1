# -*- coding: iso-8859-15 -*-
"""
HSL3 logic module 20502 - P1 live meter

Reads a HomeWizard P1 meter over its local API and publishes the figures a
peak control loop needs. The module makes no decisions: comparison, shed level
and load priorities are built with standard blocks in the graphical logic
editor.

Why the current is derived rather than read
-------------------------------------------
The API does expose active_current_l1_a, but the smart meter reports whole
amperes, so 3.4 A and 4.4 A are indistinguishable. Current is therefore
derived from the per phase power:

    I = P / U          with U from the meter, or NominalVoltage as fallback

That yields tenths of an ampere, which is the resolution a control loop needs.

Missing fields are normal
-------------------------
The API omits any data point that is null or unavailable, so a single phase
meter simply has no L2 and L3. A single missing field is treated as zero.

A response without any power figure is different: the P1 meter answers, but it
gets no data from the smart meter. Zero would then read as a completely free
connection, so this counts as a failed poll.

Fail behaviour
--------------
On a failed poll the last known values are held and the heartbeat stops, so a
watchdog on the heartbeat trips. The consuming logic must treat that as "do
not shed" - the fuse protects the installation anyway, and a house that
switches everything off because a meter is offline is worse than a tripped
fuse. Values are never averaged or smoothed; a peak loop needs the
instantaneous figure.
"""

import json
import threading
import time

MIN_POLL_S = 1
MAX_POLL_S = 60
HTTP_TIMEOUT_S = 2

# Consecutive failures before the values are declared unusable
FAIL_LIMIT = 5


class LogicModule:

    # ------------------------------------------------------------------
    # Life cycle
    # ------------------------------------------------------------------

    def __init__(self, hsl3):
        self.fw = hsl3
        self.logger = None
        self.debug = None

        self.url = "http://p1meter.local/api/v1/data"
        self.poll_s = 2
        self.nominal_voltage = 230.0

        self.poll_running = False
        self.fail_count = 0
        self.heartbeat = 0
        self.last_ok = 0.0

    def on_init(self, inputs, store):
        self.logger = self.fw.get_logger()
        self.debug = self.fw.create_debug_section()

        self._read_parameters(inputs)

        self.debug.set("Url", self.url)
        self.debug.set("PollSeconds", self.poll_s)
        self.debug.timestamp("Init")

        self._write_status("Starting")
        self.fw.set_timer("Poll", 1)

    def on_calc(self, inputs):
        self._read_parameters(inputs)

        if inputs.changed("Trigger"):
            self._start_poll()

    def on_timer(self, timer):
        if timer.changed("Poll"):
            self._start_poll()
            self.fw.set_timer("Poll", self.poll_s)

    # ------------------------------------------------------------------
    # Parameters
    # ------------------------------------------------------------------

    def _read_parameters(self, inputs):
        url = self._as_text(inputs.value("Url"))
        if url:
            self.url = url.strip()

        poll = int(self._as_number(inputs.value("PollSeconds"), self.poll_s))
        self.poll_s = max(MIN_POLL_S, min(MAX_POLL_S, poll))

        voltage = self._as_number(inputs.value("NominalVoltage"), self.nominal_voltage)
        self.nominal_voltage = voltage if 100.0 < voltage < 300.0 else 230.0

    # ------------------------------------------------------------------
    # Polling
    # ------------------------------------------------------------------

    def _start_poll(self):
        # Never queue a second request; a slow meter must not pile up threads
        if self.poll_running:
            return
        self.poll_running = True
        threading.Thread(target=self._poll_thread, daemon=True).start()

    def _poll_thread(self):
        try:
            data = self._fetch(self.url)
            self.fw.run_in_context(self._handle_data, (data,))
        except Exception as error:
            self.fw.run_in_context(self._handle_error, (str(error),))

    def _fetch(self, url):
        """Separate method so it can be replaced in a test."""
        import requests

        response = requests.get(url, timeout=HTTP_TIMEOUT_S)
        response.raise_for_status()
        return response.json()

    # ------------------------------------------------------------------
    # Handling
    # ------------------------------------------------------------------

    def _handle_data(self, data):
        self.poll_running = False

        if not isinstance(data, dict):
            self._handle_error("Response is not a JSON object")
            return

        if not self._has_power(data):
            self._handle_error("no power data from the smart meter")
            return

        power_total = self._number(data, ("active_power_w",))
        power = [
            self._number(data, ("active_power_l1_w",)),
            self._number(data, ("active_power_l2_w",)),
            self._number(data, ("active_power_l3_w",)),
        ]
        voltage = [
            self._number(data, ("active_voltage_l1_v", "active_voltage_v")),
            self._number(data, ("active_voltage_l2_v",)),
            self._number(data, ("active_voltage_l3_v",)),
        ]

        # A single phase meter reports only the total; treat it as L1
        if power[0] == 0.0 and power[1] == 0.0 and power[2] == 0.0:
            power[0] = power_total

        current = []
        for index in range(3):
            volts = voltage[index]
            if not (100.0 < volts < 300.0):
                volts = self.nominal_voltage
            current.append(abs(power[index]) / volts)

        monthly_peak = self._number(data, ("montly_power_peak_w",
                                           "monthly_power_peak_w"))

        self.fail_count = 0
        self.last_ok = time.time()
        self.heartbeat = 1 - self.heartbeat

        self.fw.set_output("CurrentL1", float(round(current[0], 2)))
        self.fw.set_output("CurrentL2", float(round(current[1], 2)))
        self.fw.set_output("CurrentL3", float(round(current[2], 2)))
        self.fw.set_output("PowerL1", float(round(power[0], 1)))
        self.fw.set_output("PowerL2", float(round(power[1], 1)))
        self.fw.set_output("PowerL3", float(round(power[2], 1)))
        self.fw.set_output("PowerTotal", float(round(power_total, 1)))
        self.fw.set_output("MonthlyPeak", float(round(monthly_peak, 1)))
        self.fw.set_output("Heartbeat", int(self.heartbeat))
        self._write_status("OK, worst phase {0} A".format(
            round(max(current), 1)))

        self.debug.set("CurrentL1", round(current[0], 2))
        self.debug.set("CurrentL2", round(current[1], 2))
        self.debug.set("CurrentL3", round(current[2], 2))
        self.debug.set("PowerTotal", round(power_total, 1))
        self.debug.timestamp("Last poll")

    def _handle_error(self, message):
        self.poll_running = False
        self.fail_count += 1

        self.debug.inc("Failed polls")
        self.debug.log("Poll failed: " + message)

        if self.fail_count == FAIL_LIMIT:
            self._log_error("P1 meter unreachable: " + message)

        # Values are deliberately held. Only the heartbeat stops, which is what
        # the watchdog in the GLE reacts to.
        self._write_status("Poll failed {0}x - {1}".format(
            self.fail_count, message[:60]))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _has_power(self, data):
        """True when at least one power field holds a number."""
        for key in ("active_power_w", "active_power_l1_w",
                    "active_power_l2_w", "active_power_l3_w"):
            try:
                float(data.get(key))
                return True
            except (TypeError, ValueError):
                continue
        return False

    def _number(self, data, keys):
        """First key present in the payload, or zero. Missing fields are
        normal, not an error."""
        for key in keys:
            value = data.get(key)
            if value is None:
                continue
            try:
                return float(value)
            except (TypeError, ValueError):
                continue
        return 0.0

    def _write_status(self, text):
        self.fw.set_output("Status", text.encode("iso-8859-15", "replace"))

    def _as_text(self, value):
        if value is None:
            return ""
        if isinstance(value, bytes):
            return value.decode("iso-8859-15", "replace")
        return str(value)

    def _as_number(self, value, default):
        try:
            if value is None:
                return default
            if isinstance(value, bytes):
                value = value.decode("iso-8859-15", "replace")
            return float(value)
        except (TypeError, ValueError):
            return default

    def _log_error(self, message):
        if self.logger:
            self.logger.error(message)
