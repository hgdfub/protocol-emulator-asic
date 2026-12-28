"""Stub for the red run of tests/test_offline.py (REC_IMPL=test/rec/tests/stubs): the interface only."""


def make_record(**kw):
    raise NotImplementedError("provenance.make_record")


def check(tape, prov, pins, chip, bench, **kw):
    raise NotImplementedError("provenance.check")


def write_manifest(*a, **kw):
    raise NotImplementedError("provenance.write_manifest")


def sha256_json(obj):
    raise NotImplementedError("provenance.sha256_json")
