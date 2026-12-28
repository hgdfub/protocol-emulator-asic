#!/usr/bin/env python3
"""USB checks added in W3-U (U3), standard library only. Author checks; tests in tests/test_checks.py.

no_response_findings(wave, windows, bit_ns, bits=18)
  wave: judge view (usb_dp__oe, usb_dm__oe = the chip's drive). windows: [(t_from_ns, label)]. For each window
  the device must not drive the bus at any time in [t_from, t_from + bits * bit_ns): a finding if either __oe is
  1 at t_from or rises inside the window. t_from is a host EOP's SE0->J for a host packet that must get no reply
  (matrix U-05..U-08, U-10), or the end of the device's own packet (U-09: "从设备 EOP 起算"). 18 bits: the
  bus-turnaround timeout is >= 16 and < 18 bits (isa.md 6.14.3, USB 2.0 7.1.19.1, 8.7.3), so a reply that a
  host could still take as one starts inside the window.

transcript_findings(host, device, bit_ns=None, bits=18)
  host: host packets in time order, dicts with name, t0 (first symbol), eop_end (SE0->J), expect (NONE, ACK,
  NAK, STALL, DATA0, DATA1) and payload (DATA expectations). device: the device's packets, dicts with name (PID
  name), t0, payload and valid (decoded without SYNC, PID, stuff or EOP error). The reply to host packet i is
  every device packet that starts in [t0_i, t0_{i+1}) (the last window is open). Findings:
  - a device packet that starts before the first host packet (not counted further), or inside a host packet
    [t0, eop_end] (reported, and still counted as a reply to that packet);
  - expect NONE: every device packet in the window (this covers "nothing after a keep-alive" and "no own ACK
    after the device's DATA" when the host's handshake follows);
  - expect X: no device packet; a first packet that starts at or after eop_end + bits x bit_ns (when bit_ns is
    given: beyond the bus-turnaround timeout; added after the channel-2 batch-2 calibration); a first packet whose
    name is not X, that is not valid, or (DATA) whose payload
    differs; every further packet in the window (an own ACK after the device's DATA).
Each function returns a list of strings (empty = pass).
"""


def no_response_findings(wave, windows, bit_ns, bits=18):
    out = []
    for t_from, label in windows:
        t_to = t_from + bits * bit_ns
        for line in ("usb_dp__oe", "usb_dm__oe"):
            if wave.value_at(line, t_from):
                out.append(f"{label}: the device drives the bus ({line}) at the window start {t_from} ns")
                break
            rise = next((t for t, v in wave.changes(line) if v == 1 and t_from < t < t_to), None)
            if rise is not None:
                out.append(f"{label}: the device drives the bus ({line}) at {rise} ns, "
                           f"{(rise - t_from) / bit_ns:.2f} bit after {t_from} ns (no reply allowed for {bits} bits)")
                break
    return out


def _describe(d):
    pl = " ".join(f"{b:02X}" for b in d.get("payload", []))
    return f"{d['name']}" + (f" [{pl}]" if pl else "") + f" at {d['t0']} ns"


def transcript_findings(host, device, bit_ns=None, bits=18):
    out = []
    if not host:
        return [f"device packet {_describe(d)} with no host packet" for d in device]
    used = set()
    for k, d in enumerate(device):
        if d["t0"] < host[0]["t0"]:
            out.append(f"device packet {_describe(d)} before the first host packet")
            used.add(k)
        else:
            inside = next((h for h in host if h["t0"] <= d["t0"] <= h["eop_end"]), None)
            if inside is not None:   # reported, and still counted in that host packet's window below
                out.append(f"device packet {_describe(d)} inside the host packet {inside['name']} "
                           f"({inside['t0']}..{inside['eop_end']} ns)")
    for i, h in enumerate(host):
        lo = h["t0"]
        hi = host[i + 1]["t0"] if i + 1 < len(host) else float("inf")
        replies = [d for k, d in enumerate(device) if k not in used and lo <= d["t0"] < hi]
        exp = h["expect"]
        tag = f"host {h['name']} (EOP {h['eop_end']} ns), expected {exp}"
        if exp == "NONE":
            out += [f"{tag}: device sent {_describe(d)}" for d in replies]
            continue
        if not replies:
            out.append(f"{tag}: no reply")
            continue
        first = replies[0]
        if bit_ns is not None and first["t0"] >= h["eop_end"] + bits * bit_ns:
            out.append(f"{tag}: the reply {_describe(first)} starts {(first['t0'] - h['eop_end']) / bit_ns:.2f} bits "
                       f"after the host EOP, at or beyond the {bits}-bit bus-turnaround timeout")
        elif first["name"] != exp:
            out.append(f"{tag}: got {_describe(first)}")
        elif not first.get("valid", False):
            out.append(f"{tag}: the reply {_describe(first)} is not a valid packet")
        elif exp.startswith("DATA") and list(first.get("payload", [])) != list(h.get("payload", [])):
            want = " ".join(f"{b:02X}" for b in h.get("payload", []))
            out.append(f"{tag} [{want}]: got {_describe(first)}")
        out += [f"{tag}: a further device packet {_describe(d)} after the reply" for d in replies[1:]]
    return out
