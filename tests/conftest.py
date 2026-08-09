"""Test fixtures: a fake HSL3 framework mirroring the API surface the module
uses, plus a loader for the iso-8859-15 encoded source file.

Real HSL only runs on a HomeServer; these stubs let the behavior run under
pytest. Threads are made synchronous so worker side effects land before the
assertions do.
"""

import importlib.util
import pathlib
import types

import pytest

SRC = pathlib.Path(__file__).resolve().parent.parent / "src" / "hsl3_20502_p1_live_meter.py"


class FakeLogger:
    def __init__(self):
        self.errors = []

    def error(self, message):
        self.errors.append(message)


class FakeDebug:
    """Records debug page writes; the module treats these as fire-and-forget."""

    def __init__(self):
        self.values = {}
        self.counters = {}
        self.lines = []
        self.timestamps = []

    def set(self, key, value):
        self.values[key] = value

    def inc(self, key):
        self.counters[key] = self.counters.get(key, 0) + 1

    def log(self, message):
        self.lines.append(message)

    def timestamp(self, key):
        self.timestamps.append(key)


class FakeFramework:
    """Stands in for the hsl3 framework instance passed to LogicModule."""

    def __init__(self):
        self.logger = FakeLogger()
        self.debug = FakeDebug()
        self.outputs = {}
        self.output_log = []
        self.timers = {}

    def get_logger(self):
        return self.logger

    def create_debug_section(self):
        return self.debug

    def set_output(self, key, value):
        self.outputs[key] = value
        self.output_log.append((key, value))

    def set_timer(self, key, seconds):
        self.timers[key] = seconds

    def run_in_context(self, callback, params):
        callback(*params)


class FakeInputs:
    def __init__(self, values=None, changed=None):
        self._values = values or {}
        self._changed = set(changed or ())

    def value(self, key):
        return self._values.get(key)

    def changed(self, key):
        return key in self._changed


class FakeTimer:
    def __init__(self, changed=None):
        self._changed = set(changed or ())

    def changed(self, key):
        return key in self._changed


class ImmediateThread:
    """Runs the target inline on start(), so polls complete synchronously."""

    def __init__(self, target=None, args=(), kwargs=None, daemon=None):
        self._target = target
        self._args = args
        self._kwargs = kwargs or {}

    def start(self):
        self._target(*self._args, **self._kwargs)


class DeferredThread:
    """Never runs the target; lets tests observe the in-flight state."""

    instances = []

    def __init__(self, target=None, args=(), kwargs=None, daemon=None):
        self._target = target
        DeferredThread.instances.append(self)

    def start(self):
        pass

    def run_now(self):
        self._target()


def load_module():
    spec = importlib.util.spec_from_file_location("hsl3_20502_p1_live_meter", SRC)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def p1_module():
    return load_module()


@pytest.fixture
def make_module(p1_module, monkeypatch):
    """Factory returning an initialised LogicModule wired to a FakeFramework."""

    def factory(inputs=None, thread_cls=ImmediateThread):
        monkeypatch.setattr(
            p1_module, "threading", types.SimpleNamespace(Thread=thread_cls)
        )
        fw = FakeFramework()
        lm = p1_module.LogicModule(fw)
        lm.on_init(inputs or FakeInputs(), store=None)
        return lm, fw

    return factory
