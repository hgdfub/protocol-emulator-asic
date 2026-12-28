"""Stub for the red run of tests/test_offline.py (REC_IMPL=test/rec/tests/stubs): the interface only."""


class TapeError(Exception):
    index = None


def decode(words, p_boot=None):
    raise NotImplementedError("tapedec.decode")


def m_at(tape, c):
    raise NotImplementedError("tapedec.m_at")
