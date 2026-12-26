"""Behavior tests for logic module 20502 - P1 live meter."""

import pytest

from conftest import DeferredThread, FakeInputs, FakeTimer

THREE_PHASE = {
    "active_power_w": 3005.0,
    "active_power_l1_w": 1150.0,
    "active_power_l2_w": -230.0,
    "active_power_l3_w": 2085.0,
    "active_voltage_l1_v": 230.0,
    "active_voltage_l2_v": 235.0,
    "active_voltage_l3_v": 228.0,
    "montly_power_peak_w": 4200.0,
}

SINGLE_PHASE = {
    "active_power_w": 460.0,
    "active_voltage_v": 230.0,
}


def poll(lm, payload):
    lm._fetch = lambda url: payload
    lm._start_poll()


def fail_poll(lm, message="boom"):
    def raiser(url):
        raise RuntimeError(message)

    lm._fetch = raiser
    lm._start_poll()


# ----------------------------------------------------------------------
# Init
# ----------------------------------------------------------------------

def test_on_init_arms_timer_and_writes_status(make_module):
    lm, fw = make_module()
    assert fw.timers["Poll"] == 1
    assert fw.outputs["Status"] == b"Starting"


# ----------------------------------------------------------------------
# Successful polls
# ----------------------------------------------------------------------

def test_three_phase_currents_derived_from_power(make_module):
    lm, fw = make_module()
    poll(lm, THREE_PHASE)

    assert fw.outputs["CurrentL1"] == pytest.approx(5.0)
    assert fw.outputs["CurrentL2"] == pytest.approx(0.98)  # abs(-230)/235
    assert fw.outputs["CurrentL3"] == pytest.approx(9.14)  # 2085/228
    assert fw.outputs["PowerL1"] == 1150.0
    assert fw.outputs["PowerL2"] == -230.0
    assert fw.outputs["PowerL3"] == 2085.0
    assert fw.outputs["PowerTotal"] == 3005.0
    assert fw.outputs["MonthlyPeak"] == 4200.0

    worst = max(fw.outputs["CurrentL1"], fw.outputs["CurrentL2"], fw.outputs["CurrentL3"])
    assert worst == fw.outputs["CurrentL3"]
    assert b"worst phase 9.1 A" in fw.outputs["Status"]


def test_single_phase_total_published_on_l1(make_module):
    lm, fw = make_module()
    poll(lm, SINGLE_PHASE)

    assert fw.outputs["PowerL1"] == 460.0
    assert fw.outputs["PowerL2"] == 0.0
    assert fw.outputs["PowerL3"] == 0.0
    assert fw.outputs["CurrentL1"] == pytest.approx(2.0)
    assert fw.outputs["CurrentL2"] == 0.0
    assert fw.outputs["CurrentL3"] == 0.0


def test_total_only_payload_lands_on_l1_with_nominal_voltage(make_module):
    # A payload with nothing but active_power_w: no per-phase power, no voltage
    lm, fw = make_module()
    poll(lm, {"active_power_w": 690.0})

    assert fw.outputs["PowerL1"] == 690.0
    assert fw.outputs["PowerL2"] == 0.0
    assert fw.outputs["PowerL3"] == 0.0
    assert fw.outputs["CurrentL1"] == pytest.approx(3.0)  # 690 / 230 nominal
    assert fw.outputs["CurrentL2"] == 0.0
    assert fw.outputs["CurrentL3"] == 0.0


def test_missing_voltage_falls_back_to_nominal(make_module):
    lm, fw = make_module(
        FakeInputs(values={"NominalVoltage": 240})
    )
    poll(lm, {"active_power_l1_w": 480.0})
    assert fw.outputs["CurrentL1"] == pytest.approx(2.0)


def test_out_of_range_voltage_falls_back_to_nominal(make_module):
    lm, fw = make_module()
    poll(lm, {"active_power_l1_w": 230.0, "active_voltage_l1_v": 12.0})
    assert fw.outputs["CurrentL1"] == pytest.approx(1.0)


def test_monthly_peak_typo_and_corrected_spelling(make_module):
    lm, fw = make_module()
    poll(lm, {"active_power_w": 0, "monthly_power_peak_w": 1234.5})
    assert fw.outputs["MonthlyPeak"] == 1234.5

    poll(lm, {"active_power_w": 0, "montly_power_peak_w": 999.0})
    assert fw.outputs["MonthlyPeak"] == 999.0


def test_heartbeat_toggles_on_each_successful_poll(make_module):
    lm, fw = make_module()
    poll(lm, SINGLE_PHASE)
    assert fw.outputs["Heartbeat"] == 1
    poll(lm, SINGLE_PHASE)
    assert fw.outputs["Heartbeat"] == 0
    poll(lm, SINGLE_PHASE)
    assert fw.outputs["Heartbeat"] == 1


def test_status_is_iso_8859_15_bytes(make_module):
    lm, fw = make_module()
    poll(lm, THREE_PHASE)
    status = fw.outputs["Status"]
    assert isinstance(status, bytes)
    assert b"worst phase 9.1 A" in status


def test_non_numeric_field_treated_as_zero(make_module):
    lm, fw = make_module()
    poll(lm, {"active_power_l1_w": "garbage", "active_power_w": 100.0})
    # The unparsable per-phase value counts as missing, so the total lands on L1
    assert fw.outputs["PowerL1"] == 100.0


# ----------------------------------------------------------------------
# Failure behavior
# ----------------------------------------------------------------------

def test_failed_poll_holds_values_and_stops_heartbeat(make_module):
    lm, fw = make_module()
    poll(lm, THREE_PHASE)
    log_before = len(fw.output_log)

    fail_poll(lm)

    value_writes = [k for k, _ in fw.output_log[log_before:] if k != "Status"]
    assert value_writes == []
    assert fw.outputs["Heartbeat"] == 1
    assert fw.outputs["CurrentL3"] == pytest.approx(9.14)
    assert fw.outputs["Status"].startswith(b"Poll failed 1x")


def test_error_logged_exactly_at_fail_limit(make_module, p1_module):
    lm, fw = make_module()
    for _ in range(p1_module.FAIL_LIMIT + 2):
        fail_poll(lm, "meter offline")
    assert len(fw.logger.errors) == 1
    assert "meter offline" in fw.logger.errors[0]


def test_recovery_resets_fail_count_and_resumes_heartbeat(make_module):
    lm, fw = make_module()
    fail_poll(lm)
    fail_poll(lm)
    assert lm.fail_count == 2

    poll(lm, SINGLE_PHASE)
    assert lm.fail_count == 0
    assert fw.outputs["Heartbeat"] == 1


def test_non_dict_response_is_an_error_and_values_are_held(make_module):
    lm, fw = make_module()
    poll(lm, THREE_PHASE)
    log_before = len(fw.output_log)

    poll(lm, [1, 2, 3])

    assert lm.fail_count == 1
    assert b"Poll failed" in fw.outputs["Status"]
    assert lm.poll_running is False
    value_writes = [k for k, _ in fw.output_log[log_before:] if k != "Status"]
    assert value_writes == []
    assert fw.outputs["CurrentL3"] == pytest.approx(9.14)
    assert fw.outputs["Heartbeat"] == 1


@pytest.mark.parametrize("payload", [
    {},
    {"wifi_ssid": "home", "wifi_strength": 80},
    {"active_power_w": None, "active_voltage_l1_v": 230.0},
])
def test_answer_without_power_is_a_failed_poll(make_module, payload):
    # The P1 meter is online, but gets nothing from the smart meter. 0 A would
    # look like a completely free connection.
    lm, fw = make_module()
    poll(lm, THREE_PHASE)
    log_before = len(fw.output_log)

    poll(lm, payload)

    assert [k for k, _ in fw.output_log[log_before:]] == ["Status"]
    assert b"no power data" in fw.outputs["Status"]
    assert fw.outputs["Heartbeat"] == 1
    assert fw.outputs["CurrentL3"] == pytest.approx(9.14)


def test_real_zero_power_is_a_successful_poll(make_module):
    lm, fw = make_module()
    poll(lm, {"active_power_w": 0})
    assert fw.outputs["Heartbeat"] == 1
    assert fw.outputs["CurrentL1"] == 0.0


# ----------------------------------------------------------------------
# Poll scheduling
# ----------------------------------------------------------------------

def test_no_second_poll_while_one_is_running(make_module):
    DeferredThread.instances = []
    lm, fw = make_module(thread_cls=DeferredThread)

    lm._start_poll()
    lm._start_poll()
    assert len(DeferredThread.instances) == 1

    lm._fetch = lambda url: SINGLE_PHASE
    DeferredThread.instances[0].run_now()
    assert lm.poll_running is False

    lm._start_poll()
    assert len(DeferredThread.instances) == 2


def test_timer_rearms_with_current_interval(make_module):
    lm, fw = make_module(FakeInputs(values={"PollSeconds": 5}))
    lm._fetch = lambda url: SINGLE_PHASE
    lm.on_timer(FakeTimer(changed=["Poll"]))
    assert fw.timers["Poll"] == 5
    assert fw.outputs["Heartbeat"] == 1


def test_trigger_change_starts_immediate_poll(make_module):
    lm, fw = make_module()
    lm._fetch = lambda url: SINGLE_PHASE
    lm.on_calc(FakeInputs(values={"Trigger": 1}, changed=["Trigger"]))
    assert fw.outputs["Heartbeat"] == 1


# ----------------------------------------------------------------------
# Parameters
# ----------------------------------------------------------------------

def test_poll_seconds_clamped(make_module):
    lm, fw = make_module(FakeInputs(values={"PollSeconds": 999}))
    assert lm.poll_s == 60

    lm._read_parameters(FakeInputs(values={"PollSeconds": 0}))
    assert lm.poll_s == 1


def test_nominal_voltage_out_of_range_defaults_to_230(make_module):
    lm, fw = make_module(FakeInputs(values={"NominalVoltage": 500}))
    assert lm.nominal_voltage == 230.0


def test_url_accepts_bytes_and_strips_whitespace(make_module):
    lm, fw = make_module(
        FakeInputs(values={"Url": b" http://192.168.1.10/api/v1/data "})
    )
    assert lm.url == "http://192.168.1.10/api/v1/data"


def test_empty_url_keeps_default(make_module):
    lm, fw = make_module(FakeInputs(values={"Url": ""}))
    assert lm.url == "http://p1meter.local/api/v1/data"
