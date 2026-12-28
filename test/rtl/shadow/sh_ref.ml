(* The reference of the W6-B1 tests: a line-by-line transcription of the shadow unit of one core from
   docs/specs/isa.md at tag s13-w5a, written from the spec text alone (no RTL module computes an expected value):
     §8.1.3 L7019-L7027 (processed cycle, checked pin, s, chg, W0, W1, WC, err), λ = 3 (L7145);
     §8.4.1 L7117-L7123 (MD from the latches and VPIN_OD), §8.4.2 L7130-L7162 (model events, edge-only rule);
     §8.6.1 L7298-L7304 (K codes, Y, A saturating at 511), §8.6.2 L7306-L7315 (md, mn, ev, ldrop, iend);
     §8.6.3 L7319-L7392 (steps 0-4 and AGE, below in the same order and words), notes L7396-L7408;
     §8.6.4 L7414-L7424 (report fields, 9-bit err);
     §8.6.5 L7426-L7440 and §8.2.1 L7051-L7062, §8.2.2 L7067-L7072 (START/NONE and Y = A = 0 by OPs, at the OP's
     edge; the algorithm of that cycle runs with the values held in it: L7051-L7052, MAIN-NOTE 2026-12-01 answer 6);
     §8.9.3 L7531-L7539 (order of one core's pin events: vpin 0..3; on one vpin the steps 1-2 LATE/EXTRA, then
     the steps 3-4 LATE/EXTRA, then FW 0x41). *)

(* K codes, isa L7300 *)
let k_none = 0
let k_start = 1
let k_edge = 2
let k_level = 3
let k_rel = 4
let k_lrn = 5
let k_claim = 6
let k_iclaim = 7
let k_names = [| "NONE"; "START"; "EDGE"; "LEVEL"; "REL"; "LRN"; "CLAIM"; "ICLAIM" |]
let lambda = 3

type pin =
  { k : int
  ; y : int
  ; a : int
  }

let pin0 = { k = k_none; y = 0; a = 0 }

(* one divergence event of a pin (isa §8.6.4): kind 1 LATE, 2 EXTRA, 3 FW; err as a signed integer *)
type rep =
  { kind : int
  ; vpin : int
  ; expected : int
  ; observed : int
  ; err : int
  ; code : int
  }

(* the inputs of the shadow unit of one core in cycle c (hw/README-shadow.md section 2; bit v of a 4-bit field is vpin v) *)
type inp =
  { processed : int
  ; mode : int
  ; check : int
  ; e : int
  ; l : int
  ; od : int
  ; vis : int
  ; vis_prev : int
  ; vout : int
  ; voe : int
  ; vout_mn : int
  ; voe_mn : int
  ; init_anchor : int
  ; init_v : int
  ; mode_switch : int
  ; mode_new : int
  ; shadow_a_wr : int
  ; check_new : int
  ; core_reset : int
  ; lrn_start : int
  }

let idle =
  { processed = 0; mode = 0; check = 0; e = 0; l = 0; od = 0; vis = 0; vis_prev = 0; vout = 0; voe = 0; vout_mn = 0
  ; voe_mn = 0; init_anchor = 0; init_v = 0; mode_switch = 0; mode_new = 0; shadow_a_wr = 0; check_new = 0
  ; core_reset = 0; lrn_start = 0 }

let bit v k = (v lsr k) land 1

(* MD (isa L7121-L7123): None = Z *)
let md_of ~od ~out ~oe = if od = 1 then if oe = 1 && out = 0 then Some 0 else None else if oe = 1 then Some out else None

(* the model event (isa L7130-L7155): md = MD(c), mn = MD(c+1) *)
type ev =
  | Ev_none
  | Level of int
  | Edge of int
  | Rel of int
  | Lrn

let latch_event md mn =
  match md, mn with
  | None, Some y -> Level y (* Z -> y *)
  | Some x, Some y when x <> y -> Edge y (* x -> y, both driven *)
  | Some x, None -> Rel x (* x -> Z *)
  | _ -> Ev_none (* edge-only rule L7157: no change of MD, no event *)
;;

type out =
  { p : pin (* the pin's state after the algorithm and AGE (before OP effects) *)
  ; reps : rep list (* in latch priority: steps 1-2 LATE/EXTRA, steps 3-4 LATE/EXTRA, FW 0x41 *)
  ; accept : int option (* ACCEPT(err): not a report (L7396), observed only through the state *)
  ; sample : bool (* LEARN_SAMPLE(v, s) *)
  }

(* §8.6.3 for checked pin v in processed cycle c *)
let algorithm (i : inp) v (p : pin) =
  let s = bit i.vis v
  and chg = bit i.vis v <> bit i.vis_prev v in
  let od = bit i.od v in
  let md = md_of ~od ~out:(bit i.vout v) ~oe:(bit i.voe v) in
  let mn = md_of ~od ~out:(bit i.vout_mn v) ~oe:(bit i.voe_mn v) in
  let lat = latch_event md mn in
  let lrn_starts = bit i.lrn_start v = 1 in
  (* ev and ldrop, L7311-L7314: a latch event wins over a learn slot starting in the same cycle *)
  let ev, ldrop = if lat <> Ev_none then lat, lrn_starts else if lrn_starts then Lrn, false else Ev_none, false in
  let iend = i.init_anchor = 1 && i.init_v = v in
  let e = i.e
  and l = i.l in
  let w0 = lambda - e
  and w1 = lambda + l
  and wc = max (e - lambda) 0 in
  let late_err = min (l + 1) 255 in
  let extra_e = -min (e + 1) 256 in
  let k = ref p.k
  and y = ref p.y
  and a = ref p.a in
  let r12 = ref []
  and r34 = ref []
  and fw = ref [] in
  let accept = ref None
  and sample = ref false in
  let late () = r12 := { kind = 1; vpin = v; expected = !y; observed = s; err = late_err; code = 0 } :: !r12 in
  let extra r err = r := { kind = 2; vpin = v; expected = 1 - s; observed = s; err; code = 0 } :: !r in
  let used = ref false in
  if !k = k_start
  then (
    (* Step 0 *)
    match mn with
    | Some lv ->
      k := k_level;
      y := lv;
      a := 0
    | None -> k := k_none (* goto AGE *))
  else (
    (* Step 1: the pending prediction or learn slot *)
    if !k = k_edge
    then (
      if chg && !a <= w1
      then (
        used := true;
        if s = !y && !a >= w0 then accept := Some (!a - lambda) else extra r12 (!a - lambda);
        k := k_none)
      else if !a >= w1
      then (
        late ();
        k := k_none))
    else if !k = k_level
    then (
      used := chg;
      if !a >= w1
      then (
        if s <> !y then late ();
        k := k_none))
    else if !k = k_rel
    then (
      if chg && !a <= w0 - 1
      then (
        used := true;
        extra r12 (!a - lambda);
        k := k_none)
      else if !a >= w0 - 1
      then k := k_none)
    else if !k = k_lrn
    then (
      if chg && !a <= w1
      then (
        used := true;
        if !a < w0 || !y = 1
        then extra r12 (!a - lambda)
        else (
          y := 1;
          accept := Some (!a - lambda)));
      if !a >= w1
      then (
        sample := true;
        k := k_none));
    (* Step 2: an unexplained change *)
    if chg && not !used
    then
      if md = None
      then (
        if iend
        then (
          k := k_iclaim;
          a := 0))
      else if !k = k_claim || !k = k_iclaim
      then (
        extra r12 extra_e;
        k := k_none)
      else (
        k := (if iend then k_iclaim else k_claim);
        a := 0);
    (* Step 3: a new model event (reference t = c) *)
    if ev <> Ev_none
    then (
      let new_level = match ev with Level yv | Edge yv -> yv | Rel _ | Lrn | Ev_none -> 0 in
      if !k = k_edge || !k = k_level || !k = k_rel || !k = k_lrn
      then (
        fw := [ { kind = 3; vpin = v; expected = new_level; observed = s; err = !a - lambda; code = 0x41 } ];
        k := k_none)
      else if ldrop
      then fw := [ { kind = 3; vpin = v; expected = new_level; observed = s; err = -lambda; code = 0x41 } ];
      let claim = !k = k_claim || !k = k_iclaim in
      let ic = !k = k_iclaim in
      let a0 = !a in
      let ok = claim && (ic || a0 <= e - lambda) in
      match ev with
      | Level yv ->
        k := k_level;
        y := yv;
        a := 0
      | Edge yv ->
        if claim && s = yv
        then (
          if ok then (if not ic then accept := Some (-a0 - lambda)) else extra r34 (-a0 - lambda);
          k := k_none)
        else (
          if claim then extra r34 extra_e;
          k := k_edge;
          y := yv;
          a := 0)
      | Rel x ->
        if claim && not ok then extra r34 (-a0 - lambda);
        if (not claim) && w0 - 1 >= 1
        then (
          k := k_rel;
          y := x;
          a := 0)
        else k := k_none
      | Lrn ->
        if claim && not ok then extra r34 (-a0 - lambda);
        if claim && ok && not ic then accept := Some (-a0 - lambda);
        k := k_lrn;
        y := (if claim && ok then 1 else 0);
        a := 0
      | Ev_none -> ());
    (* Step 4: claim expiry *)
    if !k = k_claim && !a >= wc
    then (
      extra r34 extra_e;
      k := k_none));
  (* AGE (edge c+1): ICLAIM included, it ages but never expires *)
  if !k <> k_none then a := min (!a + 1) 511;
  { p = { k = !k; y = !y; a = !a }; reps = List.rev !r12 @ List.rev !r34 @ !fw; accept = !accept; sample = !sample }
;;

(* one core, one cycle: the state of the four pins after edge c+1 and the pin events of cycle c *)
type core_out =
  { pins : pin array
  ; events : rep list (* vpin 0..3, each in its own order (§8.9.3) *)
  ; samples : int (* bit v: LEARN_SAMPLE on v *)
  ; accepts : (int * int) list (* (v, err) *)
  }

let cycle (i : inp) (st : pin array) =
  let pins = Array.copy st in
  let events = ref []
  and samples = ref 0
  and accepts = ref [] in
  for v = 0 to 3 do
    (* the shadow unit acts only in processed cycles, on checked pins (L7021, L7023); otherwise nothing changes
       (H-FREEZE, L7406) *)
    if i.processed = 1 && i.mode = 1 && bit i.check v = 1
    then (
      let o = algorithm i v st.(v) in
      pins.(v) <- o.p;
      events := !events @ o.reps;
      if o.sample then samples := !samples lor (1 lsl v);
      match o.accept with Some err -> accepts := !accepts @ [ v, err ] | None -> ());
    (* OP effects at edge c+1, whether or not c is processed (L7437-L7439); one OP per cycle *)
    let set_to start = pins.(v) <- { k = (if start then k_start else k_none); y = 0; a = 0 } in
    if i.core_reset = 1
    then set_to (i.mode = 1 && bit i.check v = 1) (* L7430-L7432 *)
    else if i.mode_switch = 1
    then set_to (i.mode_new = 1 && bit i.check v = 1) (* L7069 *)
    else if i.shadow_a_wr = 1 && bit i.check_new v <> bit i.check v
    then set_to (bit i.check_new v = 1 && i.mode = 1) (* L7057-L7060 *)
  done;
  { pins; events = !events; samples = !samples; accepts = !accepts }
;;

(* the 9-bit two's complement of err (L7418) *)
let err9 e = e land 0x1FF
let show_rep r =
  Printf.sprintf "%s v%d exp %d obs %d err %d code 0x%02x"
    (match r.kind with 1 -> "LATE" | 2 -> "EXTRA" | 3 -> "FW" | _ -> "?")
    r.vpin r.expected r.observed r.err r.code
