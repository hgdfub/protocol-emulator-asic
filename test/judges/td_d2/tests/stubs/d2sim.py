"""Stub (red run of tests/test_td_d2.py): a simulator that runs nothing."""


class SimError(Exception):
    pass


class _Bus:
    def __init__(self):
        self.changes, self.log = {}, []


class _Io:
    def set(self, line, v):
        pass

    def get(self, line):
        return 0

    def was(self, line):
        return 0

    def now(self):
        return 0


class Sim:
    def __init__(self, lines):
        self.bus, self.errors = _Bus(), []

    def io(self, src):
        return _Io()

    def add(self, name, gen, io, t0=0):
        pass

    def run(self, t_max):
        return 0
