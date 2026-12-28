#!/usr/bin/env python3
"""W11-JUDGE-D1 offline aid (tests/test_td_d1.py, t_srd_*): a local stand-in for the libsigrokdecode API, enough to run
the edge-driven decoders em4305 and t55xx of 0.5.3 from their own pd.py without sigrok-cli. Not part of the judge:
the judge calls sigrok-cli (d1util.sigrok_lines). The API it stands in for:
wait({0: 'e'}) over a change list, put(ss, es, out, [class, [texts]]), metadata(SRD_CONF_SAMPLERATE).
run(pd_path, changes, end, samplerate, options) -> [(ss, es, class_index, class_name, first_text)]."""
import importlib.util
import sys
import types


class _End(Exception):
    pass


def run(pd_path, changes, end, samplerate, options=None):
    """changes: [(sample, value)] with changes[0] = (0, v0)."""
    srd = types.ModuleType("sigrokdecode")
    srd.SRD_CONF_SAMPLERATE = 10000
    srd.OUTPUT_ANN = 0

    class Decoder:
        def register(self, kind):
            return kind

        def put(self, ss, es, out, data):
            self._rows.append((int(ss), int(es), data[0], self.annotations[data[0]][0], data[1][0]))

        def wait(self, cond):
            assert cond == {0: 'e'}, cond
            self._i += 1
            if self._i >= len(self._ch):
                raise _End()
            self.samplenum, v = self._ch[self._i]
            return (v,)
    srd.Decoder = Decoder
    old = sys.modules.get("sigrokdecode")
    sys.modules["sigrokdecode"] = srd
    try:
        spec = importlib.util.spec_from_file_location("pd_under_shim", pd_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        if old is None:
            del sys.modules["sigrokdecode"]
        else:
            sys.modules["sigrokdecode"] = old
    d = mod.Decoder()
    opts = {o["id"]: o["default"] for o in mod.Decoder.options}
    opts.update(options or {})
    d.options = opts
    d._rows, d._ch, d._i = [], list(changes), 0
    d.samplenum = 0
    d.metadata(srd.SRD_CONF_SAMPLERATE, samplerate)
    d.start()
    try:
        d.decode()
    except _End:
        pass
    return d._rows
