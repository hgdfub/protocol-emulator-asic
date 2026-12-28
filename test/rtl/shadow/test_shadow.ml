(* W6-B1 V1 Cyclesim tests of the shadow unit (hw/rtl/shadow.ml; interface hw/README-shadow.md), written from
   docs/specs/isa.md at tag s13-w5a (line numbers of that tag) and the readings register
   docs/plans/2026-11-19-w4-readings.md (rd). No expected value is computed by an RTL module: the directed cases give
   literal values worked out from the spec text in the comments, and every cycle of the block groups is also compared
   with Sh_ref, a line-by-line transcription of isa §8.6 (test/rtl/shadow/sh_ref.ml), whose events are themselves
   compared with the literal values. Every loop runs a fixed number of cycles, and every wait for a condition has a
   cycle bound and fails at it.

   usage: test_shadow.exe GROUP [good|VARIANT]
     block groups (Shadow.circuit, the unit of one core alone; inputs = Shadow_hook.To_shadow):
       steps   §8.6.3 steps 0-4 and AGE with the windows W0, W1, WC, λ = 3, saturation, the events of §8.4.2, OD,
               the edge-only rule, H-FREEZE, unchecked pins
       table   the worked examples of §8.6.6 (E = 5, L = 5)
       ops     START/NONE and Y = A = 0 by the OPs (§8.6.5, §8.2.1, §8.2.2), E/L in effect from the cycle they are
               held, a CHECK write in a processed cycle
       prio    several events in one cycle: count, order within a pin and across pins (§8.9.3), err range (§8.6.4)
       random  random stimuli against Sh_ref (fixed seeds), with coverage counts
     core group: mn      Core.O.vout_mn/voe_mn = the latches' next state without the RESET row (§8.6.2 L7308-L7310)
     boundary groups (Boundary.circuit): chip (SHD_PRESENT 0b001), x111 (0b111), x000 (0b000 with LATCH_PRESENT 0)
     VARIANT = a planted defect of Shadow.Variant.planted (block groups; chip through Core_units.Variants.shd):
               must FAIL; group x111 takes count_one (Div_latch) and latched_swapped (Core_units wiring), group x000
               takes shd_everywhere *)

open Hardcaml
open Sh_util
module R = Protoemu_rtl
module S = Sh_ref

(* ================================================================================================ *)
(* block bench: Shadow.circuit ~index, every To_shadow field B1 reads a port                        *)

let block_inputs =
  [ "rst_sync_n"; "processed"; "mode"; "check"; "e"; "l"; "od"; "vis"; "vis_prev"; "vout"; "voe"; "vout_mn"; "voe_mn"
  ; "init_anchor"; "init_v"; "mode_switch"; "mode_new"; "shadow_a_wr"; "check_new"; "core_reset"; "lrn_start" ]

let widths =
  [ "processed", 1; "mode", 1; "check", 4; "e", 8; "l", 8; "od", 4; "vis", 4; "vis_prev", 4; "vout", 4; "voe", 4
  ; "vout_mn", 4; "voe_mn", 4; "init_anchor", 1; "init_v", 2; "mode_switch", 1; "mode_new", 1; "shadow_a_wr", 1
  ; "check_new", 4; "core_reset", 1; "lrn_start", 4 ]

let fields (i : S.inp) =
  [ "processed", i.processed; "mode", i.mode; "check", i.check; "e", i.e; "l", i.l; "od", i.od; "vis", i.vis
  ; "vis_prev", i.vis_prev; "vout", i.vout; "voe", i.voe; "vout_mn", i.vout_mn; "voe_mn", i.voe_mn
  ; "init_anchor", i.init_anchor; "init_v", i.init_v; "mode_switch", i.mode_switch; "mode_new", i.mode_new
  ; "shadow_a_wr", i.shadow_a_wr; "check_new", i.check_new; "core_reset", i.core_reset; "lrn_start", i.lrn_start ]

type bench =
  { s : sim
  ; idx : int
  ; mutable st : S.pin array (* the reference state as held in the current cycle *)
  ; mutable cfg : S.inp (* processed, mode, check, e, l, od as held *)
  ; mutable line : int (* s(c) of the four pins *)
  ; mutable prev : int (* VIS_PREV(c) = the line of the previous cycle *)
  ; mutable out : int (* the latches as held *)
  ; mutable oe : int
  ; mutable c : int (* cycle number since the bench started *)
  ; name : string
  }

let shadow_variant = function
  | None -> None
  | Some n -> Some (List.assoc n R.Shadow.Variant.planted)

let block ?variant ?(idx = 0) name =
  let s =
    make ~tag:name ~good:(variant = None) ~inputs:block_inputs
      (R.Shadow.circuit ?variant:(shadow_variant variant) ~index:idx ())
  in
  set s "rst_sync_n" 1 1;
  module_reset s;
  { s; idx; st = Array.make 4 S.pin0; cfg = { S.idle with processed = 1; mode = 1 }; line = 0; prev = 0; out = 0; oe = 0
  ; c = 0; name }

let reg_name b v f = Printf.sprintf "core%d_shd_%d_%s" b.idx v f
let setb x v lvl = if lvl = 1 then x lor (1 lsl v) else x land lnot (1 lsl v)

(* literal reports: LATE (kind 01), EXTRA (10, expected = not s), FW 0x41 (11) (isa §8.6.4 L7414-L7416) *)
let late v ~exp ~obs ~err = { S.kind = 1; vpin = v; expected = exp; observed = obs; err; code = 0 }
let extra v ~obs ~err = { S.kind = 2; vpin = v; expected = 1 - obs; observed = obs; err; code = 0 }
let fw v ~exp ~obs ~err = { S.kind = 3; vpin = v; expected = exp; observed = obs; err; code = 0x41 }

let show_list l = if l = [] then "none" else String.concat "; " (List.map S.show_rep l)

(* one cycle. [w]: latch writes (v, out, oe) taking effect at this cycle's edge (they make mn); [op]: OP fields of this
   cycle; [lrn], [iend]: learn-slot starts and the INIT peer edge (Some v). [exp]: the literal pin events of this cycle
   (default: none). The DUT's count, head and lrn_sample are compared with [exp] and with Sh_ref, and its K, Y, A
   registers with Sh_ref's state as held in this cycle. *)
let cyc ?(w = []) ?(op = fun (i : S.inp) -> i) ?(lrn = 0) ?iend ?(exp = []) ?sample b =
  let out_n = List.fold_left (fun x (v, o, _) -> setb x v o) b.out w
  and oe_n = List.fold_left (fun x (v, _, e) -> setb x v e) b.oe w in
  let i =
    op
      { b.cfg with
        vis = b.line
      ; vis_prev = b.prev
      ; vout = b.out
      ; voe = b.oe
      ; vout_mn = out_n
      ; voe_mn = oe_n
      ; lrn_start = lrn
      ; init_anchor = (if iend = None then 0 else 1)
      ; init_v = (match iend with Some v -> v | None -> 0)
      }
  in
  List.iter (fun (n, v) -> set b.s n (List.assoc n widths) v) (fields i);
  before b.s;
  let what = Printf.sprintf "%s c%d" b.name b.c in
  let r = S.cycle i b.st in
  (* the reference against the literal expectation (a wrong transcription or a wrong hand derivation shows here) *)
  check (r.events = exp) "%s: Sh_ref events [%s], literal [%s]" what (show_list r.events) (show_list exp);
  (* the DUT against both *)
  let n = List.length exp in
  let cnt = get b.s "pins_count" in
  check (cnt = n) "%s: pins_count %d, expected %d [%s]" what cnt n (show_list exp);
  (match exp with
   | h :: _ when cnt > 0 ->
     let g f = get b.s ("pins_" ^ f) in
     let got = [ g "kind"; g "vpin"; g "expected"; g "observed"; g "err"; g "code" ] in
     let want = [ h.S.kind; h.vpin; h.expected; h.observed; S.err9 h.err; h.code ] in
     check (got = want) "%s: head (kind vpin exp obs err9 code) = %s, expected %s = %s" what
       (String.concat " " (List.map string_of_int got)) (S.show_rep h)
       (String.concat " " (List.map string_of_int want))
   | _ -> ());
  let smp = get b.s "lrn_sample" in
  check (smp = r.samples) "%s: lrn_sample 0x%x, reference 0x%x" what smp r.samples;
  (match sample with
   | Some x -> check (r.samples = x) "%s: reference lrn_sample 0x%x, literal 0x%x" what r.samples x
   | None -> ());
  for v = 0 to 3 do
    let k = node b.s (reg_name b v "k") and y = node b.s (reg_name b v "y") and a = node b.s (reg_name b v "a") in
    let p = b.st.(v) in
    check ((k, y, a) = (p.S.k, p.S.y, p.S.a)) "%s: pin %d state (K %d, Y %d, A %d), reference (%s, %d, %d)" what v k y
      a S.k_names.(p.S.k) p.S.y p.S.a
  done;
  edge b.s;
  b.st <- r.pins;
  b.prev <- b.line;
  b.out <- out_n;
  b.oe <- oe_n;
  b.c <- b.c + 1
;;

(* n cycles without writes and without pin events *)
let idle b n = for _ = 1 to n do cyc b done

(* the reference state of pin v (as held in the next cycle) against a literal value; [cyc] compares the DUT with it
   in that next cycle *)
let state b v ~k ~y ~a ~what =
  let p = b.st.(v) in
  check ((p.S.k, p.S.y, p.S.a) = (k, y, a)) "%s %s: reference pin %d (%s, %d, %d), literal (%s, %d, %d)" b.name what v
    S.k_names.(p.S.k) p.S.y p.S.a S.k_names.(k) y a

let line b v lvl = b.line <- setb b.line v lvl
let cfg b f = b.cfg <- f b.cfg

(* a bench whose pin 0 the model drives at [lvl] (out = lvl, oe = 1) with the line at [lvl]: no event, K = NONE *)
let driven ?variant ?(lvl = 0) ~e ~l name =
  let b = block ?variant name in
  cfg b (fun i -> { i with e; l; check = 1 });
  b.out <- lvl;
  b.oe <- 1;
  b.line <- lvl;
  b.prev <- lvl;
  idle b 2;
  b

(* ================================================================================================ *)
(* steps: §8.6.3 (L7319-L7392) step by step                                                         *)

let group_steps ?variant () =
  (* S1 EDGE window (step 1 EDGE L7330-L7338): E = 2, L = 3, so W0 = 1, W1 = 6, WC = 0 (L7026). The model writes out
     0 -> 1 in cycle t (both driven: EDGE(1), L7153), the line changes 0 -> 1 in cycle t + d. *)
  for d = 0 to 8 do
    let b = driven ?variant ~e:2 ~l:3 (Printf.sprintf "steps S1 d=%d" d) in
    for k = 0 to 10 do
      if k = d then line b 0 1;
      let w = if k = 0 then [ 0, 1, 1 ] else [] in
      let exp =
        if d = 0 && k = 0
        then
          (* the change in t itself: step 2 makes a CLAIM (A = 0, md driven, L7354-L7359); step 3 EDGE(1) with the
             claim and s = y: ok = (a <= E - λ = -1) is false: EXTRA(err = -a - λ = -3), expected not s = 0
             (L7372-L7377, L7415) *)
          [ extra 0 ~obs:1 ~err:(-3) ]
        else if d >= 7 && k = 6
        then
          (* no change with A = 6 >= W1: LATE(err = min(L+1, 255) = 4), expected Y = 1, observed 0 (L7337-L7338) *)
          [ late 0 ~exp:1 ~obs:0 ~err:4 ]
        else if d >= 7 && k = d
        then
          (* the change after the LATE is unexplained on a driven pin: CLAIM (A = 0); step 4 with WC = 0 expires it
             at once: EXTRA(err = -min(E+1, 256) = -3) (L7359, L7390-L7391) *)
          [ extra 0 ~obs:1 ~err:(-3) ]
        else (* d = 1 .. 6: W0 <= A = d <= W1 and s = Y: ACCEPT, which is not a report (L7333, L7396) *)
          []
      in
      cyc b ~w ~exp;
      if k = 0 && d > 0 then state b 0 ~k:S.k_edge ~y:1 ~a:1 ~what:"after t (EDGE installed, aged once)";
      if k = d && d >= 1 && d <= 6 then state b 0 ~k:S.k_none ~y:1 ~a:d ~what:"after the accepted change (A kept)"
    done
  done;
  (* S2 negative W0 and L = 0: E = 4, L = 0, W0 = -1, W1 = 3. A change at t+3 is in the window; none: LATE at t+3 with
     err min(0+1, 255) = 1 *)
  List.iter
    (fun change ->
      let b = driven ?variant ~e:4 ~l:0 (Printf.sprintf "steps S2 change=%b" change) in
      cyc b ~w:[ 0, 1, 1 ];
      idle b 2;
      if change then line b 0 1;
      cyc b ~exp:(if change then [] else [ late 0 ~exp:1 ~obs:0 ~err:1 ]);
      idle b 3)
    [ true; false ];
  (* S3 LEVEL (step 1 LEVEL L7339-L7343): E = 2, L = 3, W1 = 6. The model starts driving 1 in t (Z -> 1: LEVEL(1),
     L7153). (a) the line stays 0: LATE at t+6, err 4; (b) changes at t+2, t+4, t+5 are absorbed (used := chg) and
     s = 1 = Y at t+6: no report; (c) the line is already 1: no report *)
  List.iter
    (fun (nm, changes, lvl0, exp6) ->
      let b = block ?variant ("steps S3 " ^ nm) in
      cfg b (fun i -> { i with e = 2; l = 3; check = 1 });
      b.line <- lvl0;
      b.prev <- lvl0;
      idle b 2;
      for k = 0 to 8 do
        if List.mem k changes then line b 0 (1 - bit b.line 0);
        cyc b ~w:(if k = 0 then [ 0, 1, 1 ] else []) ~exp:(if k = 6 then exp6 else [])
      done)
    [ "a", [], 0, [ late 0 ~exp:1 ~obs:0 ~err:4 ]; "b", [ 2; 4; 5 ], 0, []; "c", [], 1, [] ];
  (* S4 REL (step 1 REL L7344-L7346, step 3 REL L7378-L7381): E = 0, L = 2: W0 = 3, W0 - 1 = 2. The model releases a
     pin driven at 1 in t (oe 1 -> 0: REL(1)), installed because W0 - 1 >= 1. A change at t+1 or t+2 (A <= W0 - 1):
     EXTRA(err = A - λ), expected not s = 1; a change at t+3: REL ended at t+2 (A >= W0 - 1), the pin is released
     (md = Z): ignored (L7354-L7355). With E = 2 (W0 - 1 = 0) REL is not installed: NONE. *)
  List.iter
    (fun (nm, e, d, exp) ->
      let b = driven ?variant ~lvl:1 ~e ~l:2 ("steps S4 " ^ nm) in
      for k = 0 to 6 do
        if k = d then line b 0 0;
        cyc b ~w:(if k = 0 then [ 0, 1, 0 ] else []) ~exp:(if k = d then exp else []);
        if k = 0
        then
          if e <= 1
          then state b 0 ~k:S.k_rel ~y:1 ~a:1 ~what:"after the release (REL(1))"
          else state b 0 ~k:S.k_none ~y:0 ~a:0 ~what:"after the release (REL not installed)"
      done)
    [ "a", 0, 1, [ extra 0 ~obs:0 ~err:(-2) ]; "b", 0, 2, [ extra 0 ~obs:0 ~err:(-1) ]; "c", 0, 3, []
    ; "d E=2", 2, 1, [] ];
  (* S5 a claim, then an EDGE to the other level (step 3 EDGE L7372-L7375): E = 5, L = 5 (W1 = 8, WC = 2). The model
     drives 0 while the line is at 1. The line falls in e (unexplained: CLAIM, A = 0); the model writes 1 in e+1:
     claim, and s = 0 differs from the new level 1: EXTRA(err = -min(E+1, 256) = -6), expected not s = 1; EDGE(1) is
     installed and goes LATE at e+1+8. Only one of {claim, prediction} exists at any time (invariant L7304). *)
  (let b = block ?variant "steps S5" in
   cfg b (fun i -> { i with e = 5; l = 5; check = 1 });
   b.oe <- 1;
   b.line <- 1;
   b.prev <- 1;
   idle b 2;
   line b 0 0;
   cyc b;
   state b 0 ~k:S.k_claim ~y:0 ~a:1 ~what:"after the unexplained fall";
   cyc b ~w:[ 0, 1, 1 ] ~exp:[ extra 0 ~obs:0 ~err:(-6) ];
   state b 0 ~k:S.k_edge ~y:1 ~a:1 ~what:"EDGE(1) after the EXTRA (the claim is gone)";
   idle b 7;
   cyc b ~exp:[ late 0 ~exp:1 ~obs:0 ~err:6 ];
   idle b 2);
  (* S6 the INIT claim (step 2 L7354-L7360, step 4 L7389-L7391, AGE L7392, A saturating L7302; §8.11.3 L7786-L7790):
     (a) E = 5, L = 5, released pin (md = Z), the peer edge (iend) with a change to 1: ICLAIM, A = 0. It ages and never
         expires; 520 cycles later A = 511 (saturated). The model then starts driving 1: LEVEL absorbs the claim; the
         line is 1: no report.
     (b) driven at 0, line 0; peer edge to 1: ICLAIM (step 2, md driven, iend). 100 cycles later (A = 100) the model
         writes 1: EDGE to p takes it without an err (no report), K = NONE, A kept.
     (c) driven at 0 with the line at 1; peer edge to 0: ICLAIM; at A = 50 the model writes 1: EDGE to not p (s = 0):
         EXTRA(err = -min(E+1, 256) = -6), EDGE(1) installed.
     (d) the peer edge of vpin 1 makes no claim on vpin 0 (iend[0] = 0): the released pin 0 ignores its change.
     (e) E = 2, L = 3: a learn slot counts an INIT claim as its change: (LRN, Y = 1); a later change in the window is
         a second change: EXTRA(err = A - λ = 0) (step 1 LRN L7347-L7349); at A = W1 = 6 LEARN_SAMPLE (L7350). *)
  (let b = block ?variant "steps S6a" in
   cfg b (fun i -> { i with e = 5; l = 5; check = 1 });
   idle b 1;
   line b 0 1;
   cyc b ~iend:0;
   state b 0 ~k:S.k_iclaim ~y:0 ~a:1 ~what:"ICLAIM after the peer edge";
   idle b 520;
   state b 0 ~k:S.k_iclaim ~y:0 ~a:511 ~what:"ICLAIM after 521 cycles (A saturated at 511, never expired)";
   cyc b ~w:[ 0, 1, 1 ];
   state b 0 ~k:S.k_level ~y:1 ~a:1 ~what:"LEVEL absorbed the ICLAIM";
   idle b 10);
  (let b = driven ?variant ~e:5 ~l:5 "steps S6b" in
   line b 0 1;
   cyc b ~iend:0;
   state b 0 ~k:S.k_iclaim ~y:0 ~a:1 ~what:"ICLAIM on a driven pin";
   idle b 99;
   cyc b ~w:[ 0, 1, 1 ];
   state b 0 ~k:S.k_none ~y:0 ~a:100 ~what:"EDGE to p took the ICLAIM";
   idle b 12);
  (let b = block ?variant "steps S6c" in
   cfg b (fun i -> { i with e = 5; l = 5; check = 1 });
   b.oe <- 1;
   b.line <- 1;
   b.prev <- 1;
   idle b 2;
   line b 0 0;
   cyc b ~iend:0;
   idle b 49;
   cyc b ~w:[ 0, 1, 1 ] ~exp:[ extra 0 ~obs:0 ~err:(-6) ];
   state b 0 ~k:S.k_edge ~y:1 ~a:1 ~what:"EDGE(1) after the EXTRA";
   idle b 7;
   cyc b ~exp:[ late 0 ~exp:1 ~obs:0 ~err:6 ]);
  (let b = block ?variant "steps S6d" in
   cfg b (fun i -> { i with e = 5; l = 5; check = 3 });
   idle b 1;
   line b 0 1;
   cyc b ~iend:1;
   state b 0 ~k:S.k_none ~y:0 ~a:0 ~what:"no claim on vpin 0 for the peer edge of vpin 1";
   idle b 3);
  (let b = block ?variant "steps S6e" in
   cfg b (fun i -> { i with e = 2; l = 3; check = 1 });
   idle b 1;
   line b 0 1;
   cyc b ~iend:0;
   idle b 20;
   cyc b ~lrn:1;
   state b 0 ~k:S.k_lrn ~y:1 ~a:1 ~what:"learn slot took the INIT claim as its change";
   idle b 2;
   line b 0 0;
   cyc b ~exp:[ extra 0 ~obs:0 ~err:0 ];
   idle b 2;
   cyc b ~sample:1;
   idle b 2);
  (* S7 overlap (step 3 L7365-L7366): E = 2, L = 3. (a) EDGE(1) in t; the model writes 0 in t+2 (EDGE(0)): FW 0x41
     with err = A - λ = 2 - 3 = -1 and expected = the new level 0 (L7416); the new EDGE(0) has no change (the line
     stayed 0): LATE at t+2+6, expected 0, observed 0, err 4. (b) E = 0: REL(1) pending with A = 1; the model drives 1
     again (Z -> 1: LEVEL(1)): FW(err = 1 - 3 = -2, expected 1). *)
  (let b = driven ?variant ~e:2 ~l:3 "steps S7a" in
   cyc b ~w:[ 0, 1, 1 ];
   idle b 1;
   cyc b ~w:[ 0, 0, 1 ] ~exp:[ fw 0 ~exp:0 ~obs:0 ~err:(-1) ];
   idle b 5;
   cyc b ~exp:[ late 0 ~exp:0 ~obs:0 ~err:4 ];
   idle b 2);
  (let b = driven ?variant ~lvl:1 ~e:0 ~l:3 "steps S7b" in
   cyc b ~w:[ 0, 1, 0 ];
   state b 0 ~k:S.k_rel ~y:1 ~a:1 ~what:"REL(1)";
   cyc b ~w:[ 0, 1, 1 ] ~exp:[ fw 0 ~exp:1 ~obs:1 ~err:(-2) ];
   idle b 6);
  (* S8 learn slots (step 1 LRN L7347-L7350; ldrop L7311-L7314, step 3 L7367-L7368; step 3 LRN L7385-L7388): E = 2,
     L = 3 (W0 = 1, W1 = 6), released pin unless driven.
     (a) start in t; change at t+3 (Y = 0, A >= W0): Y := 1; second change at t+5: EXTRA(err = 2); LEARN_SAMPLE at t+6.
     (b) E = 0 (W0 = 3): a change at t+1 (A < W0): EXTRA(err = -2), the slot goes on; change at t+3: Y := 1; sample
         at t+6.
     (c) ldrop without overlap: a learn slot and EDGE(1) on the same pin in t: ev = EDGE(1), FW 0x41 with err = -λ,
         expected 1 (that of the latch event); the EDGE goes LATE at t+6.
     (d) ldrop with overlap: EDGE pending (A = 2), EDGE(0) and a learn slot in t+2: one FW, with the overlap's err -1.
     (e) a learn slot over a pending learn slot (A = 2): FW(err -1, expected 0), a new slot.
     (f) a change in the sample cycle (A = W1 = 6): Y := 1, and the sample in the same cycle. *)
  (let b = block ?variant "steps S8a" in
   cfg b (fun i -> { i with e = 2; l = 3; check = 1 });
   idle b 1;
   cyc b ~lrn:1;
   state b 0 ~k:S.k_lrn ~y:0 ~a:1 ~what:"learn slot";
   idle b 2;
   line b 0 1;
   cyc b;
   state b 0 ~k:S.k_lrn ~y:1 ~a:4 ~what:"change accepted (Y = 1)";
   cyc b;
   line b 0 0;
   cyc b ~exp:[ extra 0 ~obs:0 ~err:2 ];
   cyc b ~sample:1;
   state b 0 ~k:S.k_none ~y:1 ~a:6 ~what:"after the sample";
   idle b 2);
  (let b = block ?variant "steps S8b" in
   cfg b (fun i -> { i with e = 0; l = 3; check = 1 });
   idle b 1;
   cyc b ~lrn:1;
   line b 0 1;
   cyc b ~exp:[ extra 0 ~obs:1 ~err:(-2) ];
   state b 0 ~k:S.k_lrn ~y:0 ~a:2 ~what:"the slot goes on after the early EXTRA";
   cyc b;
   line b 0 0;
   cyc b;
   state b 0 ~k:S.k_lrn ~y:1 ~a:4 ~what:"change at A = W0 accepted";
   idle b 2;
   cyc b ~sample:1;
   idle b 1);
  (let b = driven ?variant ~e:2 ~l:3 "steps S8c" in
   cyc b ~w:[ 0, 1, 1 ] ~lrn:1 ~exp:[ fw 0 ~exp:1 ~obs:0 ~err:(-3) ];
   state b 0 ~k:S.k_edge ~y:1 ~a:1 ~what:"the latch event's prediction";
   idle b 5;
   cyc b ~exp:[ late 0 ~exp:1 ~obs:0 ~err:4 ];
   idle b 1);
  (let b = driven ?variant ~e:2 ~l:3 "steps S8d" in
   cyc b ~w:[ 0, 1, 1 ];
   idle b 1;
   cyc b ~w:[ 0, 0, 1 ] ~lrn:1 ~exp:[ fw 0 ~exp:0 ~obs:0 ~err:(-1) ];
   idle b 1);
  (let b = block ?variant "steps S8e" in
   cfg b (fun i -> { i with e = 2; l = 3; check = 1 });
   idle b 1;
   cyc b ~lrn:1;
   idle b 1;
   cyc b ~lrn:1 ~exp:[ fw 0 ~exp:0 ~obs:0 ~err:(-1) ];
   state b 0 ~k:S.k_lrn ~y:0 ~a:1 ~what:"the new learn slot";
   idle b 1);
  (let b = block ?variant "steps S8f" in
   cfg b (fun i -> { i with e = 2; l = 3; check = 1 });
   idle b 1;
   cyc b ~lrn:1;
   idle b 5;
   line b 0 1;
   cyc b ~sample:1;
   state b 0 ~k:S.k_none ~y:1 ~a:6 ~what:"accepted and sampled in the same cycle";
   idle b 1);
  (* S9 step 0 (L7322-L7325; §8.6.5 L7434-L7435): a CHECK write 0 -> 1 while halted sets START (Y = A = 0); halted
     cycles keep it; in the first processed cycle u the line's change is ignored and, with the model driving 1 (mn = 1),
     LEVEL(1) with A = 0 (aged to 1). (b) the model released (mn = Z): NONE. (c) a learn slot in u is ignored too. *)
  List.iter
    (fun (nm, oe, lrn) ->
      let b = block ?variant ("steps S9 " ^ nm) in
      cfg b (fun i -> { i with e = 2; l = 3; processed = 0 });
      b.out <- 1;
      b.oe <- oe;
      idle b 1;
      cyc b ~op:(fun i -> { i with shadow_a_wr = 1; check_new = 1 });
      cfg b (fun i -> { i with check = 1 });
      state b 0 ~k:S.k_start ~y:0 ~a:0 ~what:"START after the CHECK write";
      idle b 5;
      state b 0 ~k:S.k_start ~y:0 ~a:0 ~what:"START kept while halted";
      cfg b (fun i -> { i with processed = 1 });
      line b 0 1;
      cyc b ~lrn;
      if oe = 1
      then state b 0 ~k:S.k_level ~y:1 ~a:1 ~what:"LEVEL(mn) installed in u"
      else state b 0 ~k:S.k_none ~y:0 ~a:0 ~what:"NONE (mn = Z)";
      idle b 8)
    [ "a", 1, 0; "b", 0, 0; "c", 1, 1 ];
  (* S10 open drain (MD L7121-L7123; events L7130-L7134): E = 2, L = 3, OD = 1.
     (a) oe = 1, out = 1 is Z; out := 0 in t: Z -> 0, LEVEL(0); the line falls at t+3: s = 0 = Y at t+6, no report,
         A stays 6.
     (b) then out := 1: 0 -> Z, REL(0), not installed with E = 2 (W0 - 1 = 0): K = NONE.
     (c) VPIN_OD 1 -> 0 with oe = out = 1: md and mn both use the OD held in their cycle: no event (Z -> 1 is not
         an event when it comes from VPIN_OD); the pin is now driven without a prediction, so its next change is
         unexplained: CLAIM, expired at once (WC = 0): EXTRA(-3). *)
  (let b = block ?variant "steps S10" in
   cfg b (fun i -> { i with e = 2; l = 3; check = 1; od = 1 });
   b.out <- 1;
   b.oe <- 1;
   b.line <- 1;
   b.prev <- 1;
   idle b 1;
   cyc b ~w:[ 0, 0, 1 ];
   state b 0 ~k:S.k_level ~y:0 ~a:1 ~what:"LEVEL(0) (open-drain pull low)";
   idle b 2;
   line b 0 0;
   idle b 6;
   cyc b ~w:[ 0, 1, 1 ];
   state b 0 ~k:S.k_none ~y:0 ~a:6 ~what:"REL(0) not installed (E = 2)";
   line b 0 1;
   idle b 2;
   cfg b (fun i -> { i with od = 0 });
   idle b 2;
   state b 0 ~k:S.k_none ~y:0 ~a:6 ~what:"no event from the VPIN_OD change";
   line b 0 0;
   cyc b ~exp:[ extra 0 ~obs:0 ~err:(-3) ];
   idle b 1);
  (* S11 edge-only rule (L7157-L7160): a write that leaves MD unchanged (out 1 -> 1, oe 1 -> 1) is no event *)
  (let b = driven ?variant ~lvl:1 ~e:2 ~l:3 "steps S11" in
   cyc b ~w:[ 0, 1, 1 ];
   state b 0 ~k:S.k_none ~y:0 ~a:0 ~what:"no event";
   idle b 3);
  (* S12 H-FREEZE (L7406): EDGE(1) pending with A = 2; 41 non-processed cycles with line changes: no report, A stays
     2; then the processed cycles reach A = W1 = 6 four cycles later: LATE *)
  (let b = driven ?variant ~e:2 ~l:3 "steps S12" in
   cyc b ~w:[ 0, 1, 1 ];
   idle b 1;
   cfg b (fun i -> { i with processed = 0 });
   for k = 1 to 40 do
     if k mod 7 = 0 then line b 0 (1 - bit b.line 0);
     cyc b
   done;
   line b 0 0;
   cyc b;
   state b 0 ~k:S.k_edge ~y:1 ~a:2 ~what:"frozen while not processed";
   cfg b (fun i -> { i with processed = 1 });
   idle b 4;
   cyc b ~exp:[ late 0 ~exp:1 ~obs:0 ~err:4 ]);
  (* S13 unchecked pins (L7023): CHECK[1] = 0: a change on driven vpin 1 makes no claim; MODE = DRIVE: nothing on any
     pin *)
  (let b = block ?variant "steps S13" in
   cfg b (fun i -> { i with e = 2; l = 3; check = 1 });
   b.oe <- 0xF;
   idle b 1;
   line b 1 1;
   cyc b;
   state b 1 ~k:S.k_none ~y:0 ~a:0 ~what:"unchecked vpin 1";
   cfg b (fun i -> { i with mode = 0; check = 0xF });
   line b 0 1;
   line b 2 1;
   cyc b ~w:[ 3, 1, 1 ];
   idle b 2)
;;

(* ================================================================================================ *)
(* table: the worked examples of §8.6.6 (L7442-L7454), E = 5, L = 5: W0 = -2, W1 = 8, WC = 2         *)

let group_table ?variant () =
  let five name = driven ?variant ~e:5 ~l:5 ("table " ^ name) in
  (* on time: SETV at t, the line changes at t+3: accepted *)
  (let b = five "on time" in
   cyc b ~w:[ 0, 1, 1 ];
   idle b 2;
   line b 0 1;
   cyc b;
   state b 0 ~k:S.k_none ~y:1 ~a:3 ~what:"accepted";
   idle b 8);
  (* late within L: the line changes at t+8: accepted *)
  (let b = five "late within L" in
   cyc b ~w:[ 0, 1, 1 ];
   idle b 7;
   line b 0 1;
   cyc b;
   state b 0 ~k:S.k_none ~y:1 ~a:8 ~what:"accepted at A = 8";
   idle b 3);
  (* late by one: no change by t+8: LATE in cycle t+8 (err 6); the change at t+9 is unexplained: a claim that
     expires at A = WC = 2 in t+11 with EXTRA(-6) *)
  (let b = five "late by one" in
   cyc b ~w:[ 0, 1, 1 ];
   idle b 7;
   cyc b ~exp:[ late 0 ~exp:1 ~obs:0 ~err:6 ];
   line b 0 1;
   idle b 2;
   cyc b ~exp:[ extra 0 ~obs:1 ~err:(-6) ]);
  (* early: the line changes at t-2, SETV at t: claim age 2 <= E - λ = 2: accepted (ACCEPT err -5) *)
  (let b = five "early" in
   line b 0 1;
   cyc b;
   idle b 1;
   cyc b ~w:[ 0, 1, 1 ];
   state b 0 ~k:S.k_none ~y:0 ~a:2 ~what:"claim accepted by EDGE(1)";
   idle b 10);
  (* too early: the line changes at t-3: the claim expires at t-1 (age 2): EXTRA(-6); the prediction at t goes LATE at
     t+8 with observed 1 (the line is already 1, no change) *)
  (let b = five "too early" in
   line b 0 1;
   cyc b;
   cyc b;
   cyc b ~exp:[ extra 0 ~obs:1 ~err:(-6) ];
   cyc b ~w:[ 0, 1, 1 ];
   idle b 7;
   cyc b ~exp:[ late 0 ~exp:1 ~obs:1 ~err:6 ]);
  (* glitch on a steady driven pin: the line changes at e and back at e+2: EXTRA in e+2, err -6 *)
  (let b = five "glitch" in
   line b 0 1;
   cyc b;
   cyc b;
   line b 0 0;
   cyc b ~exp:[ extra 0 ~obs:0 ~err:(-6) ];
   idle b 4);
  (* open-drain ACK: the model pulls SDA low at t (Z -> 0: LEVEL(0)); SDA high at t+1 and t+2, low from t+3: s = 0 at
     t+8, no report *)
  (let b = block ?variant "table open-drain ACK" in
   cfg b (fun i -> { i with e = 5; l = 5; check = 1; od = 1 });
   b.out <- 1;
   b.oe <- 1;
   idle b 2;
   cyc b ~w:[ 0, 0, 1 ];
   line b 0 1;
   cyc b;
   cyc b;
   line b 0 0;
   idle b 5;
   state b 0 ~k:S.k_level ~y:0 ~a:8 ~what:"LEVEL(0) at t+8";
   cyc b;
   state b 0 ~k:S.k_none ~y:0 ~a:8 ~what:"resolved without a report";
   idle b 2)
;;

(* ================================================================================================ *)
(* ops: the OP effects (§8.6.5 L7426-L7440, §8.2.1 L7051-L7062, §8.2.2 L7067-L7072, §3.14.7 L2407)            *)

(* pins: 0 EDGE pending, 1 CLAIM, 2 NONE, all three checked, 3 unchecked; E = 5, L = 5 *)
let mixed ?variant name =
  let b = block ?variant name in
  cfg b (fun i -> { i with e = 5; l = 5; check = 0x7 });
  b.oe <- 0x3;
  idle b 1;
  line b 1 1;
  cyc b ~w:[ 0, 1, 1 ];
  state b 0 ~k:S.k_edge ~y:1 ~a:1 ~what:"setup EDGE";
  state b 1 ~k:S.k_claim ~y:0 ~a:1 ~what:"setup CLAIM";
  b

let group_ops ?variant () =
  (* O1 per-core reset in h (h not processed, L7430-L7434): START for checked pins in SHADOW, NONE otherwise; Y = A = 0;
     with MODE = DRIVE: NONE everywhere *)
  List.iter
    (fun mode ->
      let b = mixed ?variant (Printf.sprintf "ops O1 mode=%d" mode) in
      cfg b (fun i -> { i with processed = 0; mode });
      cyc b ~op:(fun i -> { i with core_reset = 1 });
      for v = 0 to 3 do
        let k = if mode = 1 && v <= 2 then S.k_start else S.k_none in
        state b v ~k ~y:0 ~a:0 ~what:"after the per-core reset"
      done;
      idle b 2)
    [ 1; 0 ];
  (* O2 switch-MODE OP (only while halted, L7067-L7069): to SHADOW: START for CHECK pins; to DRIVE: NONE *)
  List.iter
    (fun mode_new ->
      let b = mixed ?variant (Printf.sprintf "ops O2 new=%d" mode_new) in
      cfg b (fun i -> { i with processed = 0 });
      cyc b ~op:(fun i -> { i with mode_switch = 1; mode_new });
      cfg b (fun i -> { i with mode = mode_new });
      for v = 0 to 3 do
        state b v ~k:(if mode_new = 1 && v <= 2 then S.k_start else S.k_none) ~y:0 ~a:0 ~what:"after the MODE switch"
      done;
      idle b 2)
    [ 1; 0 ];
  (* O3 CHECK writes while halted (L7057-L7062): CHECK 0b0111 -> 0b1101: pin 1 1 -> 0: NONE, Y = A = 0; pin 3 0 -> 1:
     START; pins 0 and 2 unchanged: kept (pin 0's EDGE with A = 1 stays, frozen). In DRIVE a 0 -> 1 write gives NONE. *)
  (let b = mixed ?variant "ops O3" in
   cfg b (fun i -> { i with processed = 0 });
   cyc b ~op:(fun i -> { i with shadow_a_wr = 1; check_new = 0xD });
   cfg b (fun i -> { i with check = 0xD });
   state b 0 ~k:S.k_edge ~y:1 ~a:1 ~what:"unchanged CHECK bit keeps the state";
   state b 1 ~k:S.k_none ~y:0 ~a:0 ~what:"CHECK 1 -> 0";
   state b 2 ~k:S.k_none ~y:0 ~a:0 ~what:"unchanged 0";
   state b 3 ~k:S.k_start ~y:0 ~a:0 ~what:"CHECK 0 -> 1 in SHADOW";
   idle b 2;
   cfg b (fun i -> { i with mode = 0 });
   cyc b ~op:(fun i -> { i with shadow_a_wr = 1; check_new = 0xF });
   state b 1 ~k:S.k_none ~y:0 ~a:0 ~what:"CHECK 0 -> 1 in DRIVE";
   idle b 1);
  (* O4 a CHECK write in a processed cycle h (MAIN-NOTE 2026-12-01 answer 6; L7051-L7052, L7057-L7060): E = L = 0
     (W0 = W1 = 3). EDGE(1) on pin 0 and LEVEL(0) on pin 1 in t; in h = t+3 pin 0 goes LATE (err 1) and pin 1 resolves
     silently (s = 0 = Y); the CHECK write 0b11 -> 0b10 is in h: h runs with CHECK as held, so the LATE stands; at
     h+1 pin 0 is NONE with Y = A = 0, pin 1 (CHECK unchanged) keeps the algorithm's state (NONE, Y = 0, A = 3) *)
  (let b = block ?variant "ops O4" in
   cfg b (fun i -> { i with e = 0; l = 0; check = 3 });
   b.oe <- 1;
   idle b 1;
   cyc b ~w:[ 0, 1, 1; 1, 0, 1 ];
   idle b 2;
   cyc b ~op:(fun i -> { i with shadow_a_wr = 1; check_new = 2 }) ~exp:[ late 0 ~exp:1 ~obs:0 ~err:1 ];
   cfg b (fun i -> { i with check = 2 });
   state b 0 ~k:S.k_none ~y:0 ~a:0 ~what:"NONE with Y = A = 0 after the write in h";
   state b 1 ~k:S.k_none ~y:0 ~a:3 ~what:"unchanged CHECK bit: the algorithm's state";
   idle b 2);
  (* O5 E and L act from the cycle in which they are held (L7051-L7056, note L7402-L7405): EDGE(1) with L = 5
     (W1 = 8); at A = 4 L becomes 1 (W1 = 4): LATE in that cycle with err min(L+1, 255) = 2 *)
  (let b = driven ?variant ~e:2 ~l:5 "ops O5" in
   cyc b ~w:[ 0, 1, 1 ];
   idle b 3;
   cfg b (fun i -> { i with l = 1 });
   cyc b ~exp:[ late 0 ~exp:1 ~obs:0 ~err:2 ];
   idle b 2)
;;

(* ================================================================================================ *)
(* prio: several events of one cycle (§8.6.3 notes L7397-L7400, §8.9.3 L7531-L7539), err range (L7418)         *)

let group_prio ?variant () =
  (* P1 four pins LATE in one cycle: count 4, head vpin 0; then three pins (1, 2, 3): head vpin 1 *)
  (let b = block ?variant "prio P1" in
   cfg b (fun i -> { i with e = 2; l = 3; check = 0xF });
   b.oe <- 0xF;
   idle b 1;
   cyc b ~w:[ 0, 1, 1; 1, 1, 1; 2, 1, 1; 3, 1, 1 ];
   idle b 5;
   cyc b ~exp:(List.init 4 (fun v -> late v ~exp:1 ~obs:0 ~err:4));
   cyc b ~w:[ 1, 0, 1; 2, 0, 1; 3, 0, 1 ];
   idle b 5;
   cyc b ~exp:(List.init 3 (fun v -> late (v + 1) ~exp:0 ~obs:0 ~err:4));
   idle b 1);
  (* P2 three events on one pin in one cycle (L7398-L7400): E = 5, L = 5. EDGE(1) in t; in t+5 L becomes 0 (W1 = 3,
     A = 5), the line rises and the model writes 0 with a learn slot starting:
       step 1: the change comes with A > W1, and A >= W1: LATE(err = min(0+1, 255) = 1, expected Y = 1, observed 1);
       step 2: the change is unexplained on a driven pin: CLAIM, A = 0;
       step 3: ev = EDGE(0) with ldrop and no prediction left: FW 0x41 with err -λ = -3, expected 0; the claim with
               s = 1 against the new level 0: EXTRA(err = -min(E+1, 256) = -6), EDGE(0) installed;
     order (§8.9.3): steps 1-2 LATE, steps 3-4 EXTRA, FW; count 3. On all four pins: count 12, head vpin 0. *)
  List.iter
    (fun pins ->
      let b = block ?variant (Printf.sprintf "prio P2 pins=%d" pins) in
      let all = (1 lsl pins) - 1 in
      cfg b (fun i -> { i with e = 5; l = 5; check = all });
      b.oe <- all;
      idle b 1;
      cyc b ~w:(List.init pins (fun v -> v, 1, 1));
      idle b 4;
      cfg b (fun i -> { i with l = 0 });
      for v = 0 to pins - 1 do line b v 1 done;
      cyc b ~w:(List.init pins (fun v -> v, 0, 1)) ~lrn:all
        ~exp:
          (List.concat
             (List.init pins (fun v ->
                [ late v ~exp:1 ~obs:1 ~err:1; extra v ~obs:1 ~err:(-6); fw v ~exp:0 ~obs:1 ~err:(-3) ])));
      idle b 2)
    [ 1; 4 ];
  (* P3 err range: L = 255: LATE err = min(256, 255) = 255 at A = W1 = 258; E = 255: the second unexplained change
     gives EXTRA(err = -min(256, 256) = -256, 9-bit 0x100); E = 0 (W0 = 3): a change at A = 2 with s = Y gives
     EXTRA(err = A - λ = -1, 9-bit 0x1FF) *)
  (let b = driven ?variant ~e:0 ~l:255 "prio P3 L=255" in
   cyc b ~w:[ 0, 1, 1 ];
   idle b 257;
   cyc b ~exp:[ late 0 ~exp:1 ~obs:0 ~err:255 ]);
  (let b = driven ?variant ~e:255 ~l:0 "prio P3 E=255" in
   line b 0 1;
   cyc b;
   idle b 100;
   line b 0 0;
   cyc b ~exp:[ extra 0 ~obs:0 ~err:(-256) ]);
  (let b = driven ?variant ~e:0 ~l:3 "prio P3 E=0" in
   cyc b ~w:[ 0, 1, 1 ];
   cyc b;
   line b 0 1;
   cyc b ~exp:[ extra 0 ~obs:1 ~err:(-1) ];
   idle b 1)
;;

(* ================================================================================================ *)
(* random: Sh_ref against the DUT on random stimuli (fixed seeds)                                    *)

let group_random ?variant () =
  let cov = Hashtbl.create 32 in
  let hit n = Hashtbl.replace cov n (1 + Option.value ~default:0 (Hashtbl.find_opt cov n)) in
  List.iter
    (fun seed ->
      let rng = Random.State.make [| seed |] in
      let r k = Random.State.int rng k in
      let b = block ?variant (Printf.sprintf "random seed %d" seed) in
      let pick_el () = if r 8 = 0 then r 256 else r 7 in
      cfg b (fun i -> { i with e = pick_el (); l = pick_el (); check = r 16; od = (if r 3 = 0 then r 16 else 0) });
      let quiet = ref 0 in
      for _ = 1 to 6000 do
        (* a quiet stretch (coverage of A = 511: saturation L7302, AGE L7392): in its first cycle an unexplained change
           on a checked pin together with the INIT peer edge on that pin (step 2 L7354-L7360: ICLAIM, A = 0), then 600
           processed cycles without line changes, latch writes, learn slots or OPs, so an ICLAIM made in the first
           cycle ages to 511 and stays there (it never expires, step 4 L7389-L7391) *)
        let starting = !quiet = 0 && b.cfg.mode = 1 && b.cfg.check <> 0 && r 2500 = 0 in
        let calm = !quiet > 0 || starting in
        if !quiet > 0 then decr quiet;
        let qv = ref 0 in
        if starting
        then (
          quiet := 600;
          cfg b (fun i -> { i with processed = 1 });
          let vs = List.filter (fun v -> bit b.cfg.check v = 1) [ 0; 1; 2; 3 ] in
          qv := List.nth vs (r (List.length vs));
          line b !qv (1 - bit b.line !qv))
        else if not calm
        then (
          if r 200 = 0 then cfg b (fun i -> { i with e = pick_el () });
          if r 200 = 0 then cfg b (fun i -> { i with l = pick_el () });
          if r 400 = 0 then cfg b (fun i -> { i with od = r 16 });
          if r 50 = 0 then cfg b (fun i -> { i with processed = 1 - i.processed });
          for v = 0 to 3 do if r 6 = 0 then line b v (1 - bit b.line v) done);
        let w =
          if calm then []
          else List.filter_map (fun v -> if r 8 = 0 then Some (v, r 2, (if r 4 = 0 then 0 else 1)) else None) [ 0; 1; 2; 3 ]
        in
        let lrn = if calm then 0 else if r 15 = 0 then 1 lsl r 4 else 0 in
        let iend = if starting then Some !qv else if calm then None else if r 30 = 0 then Some (r 4) else None in
        let opk = if calm then 120 else r 120 and mode_new = r 2 and check_new = r 16 in
        (* one OP per cycle; a RESET OP makes the cycle non-processed (L7019-L7021); MODE switches only while halted *)
        let op (i : S.inp) =
          if opk = 0 then { i with core_reset = 1; processed = 0 }
          else if opk = 1 && i.processed = 0 then { i with mode_switch = 1; mode_new }
          else if opk = 2 then { i with shadow_a_wr = 1; check_new }
          else i
        in
        let out_n = List.fold_left (fun x (v, o, _) -> setb x v o) b.out w
        and oe_n = List.fold_left (fun x (v, _, e) -> setb x v e) b.oe w in
        let probe_i =
          op
            { b.cfg with
              vis = b.line
            ; vis_prev = b.prev
            ; vout = b.out
            ; voe = b.oe
            ; vout_mn = out_n
            ; voe_mn = oe_n
            ; lrn_start = lrn
            ; init_anchor = (if iend = None then 0 else 1)
            ; init_v = (match iend with Some v -> v | None -> 0)
            }
        in
        let ro = S.cycle probe_i b.st in
        List.iter (fun (e : S.rep) -> hit (Printf.sprintf "event kind %d code 0x%02x" e.kind e.code)) ro.events;
        if List.length ro.events >= 2 then hit "two or more events in one cycle";
        if ro.samples <> 0 then hit "LEARN_SAMPLE";
        Array.iteri (fun v (p : S.pin) -> if p.S.k <> b.st.(v).S.k then hit ("K -> " ^ S.k_names.(p.S.k))) ro.pins;
        Array.iter (fun (p : S.pin) -> if p.S.a = 511 then hit "A = 511") ro.pins;
        if ro.accepts <> [] then hit "ACCEPT";
        (* the expectation is Sh_ref's own events: here the reference is the oracle *)
        cyc b ~w ~op ~lrn ?iend ~exp:ro.events;
        (* MODE follows an accepted switch, CHECK a write, both from the next cycle; a reset halts the core *)
        if probe_i.mode_switch = 1 then cfg b (fun i -> { i with mode = probe_i.mode_new });
        if probe_i.shadow_a_wr = 1 then cfg b (fun i -> { i with check = probe_i.check_new });
        if probe_i.core_reset = 1 then cfg b (fun i -> { i with processed = 0 })
      done)
    [ 11; 23; 37; 41; 53 ];
  List.iter
    (fun n -> covered n (Option.value ~default:0 (Hashtbl.find_opt cov n)))
    ([ "event kind 1 code 0x00"; "event kind 2 code 0x00"; "event kind 3 code 0x41"; "two or more events in one cycle"
     ; "LEARN_SAMPLE"; "ACCEPT"; "A = 511" ]
     @ List.map (fun k -> "K -> " ^ S.k_names.(k)) [ 0; 1; 2; 3; 4; 5; 6; 7 ])
;;

(* ================================================================================================ *)
(* mn: Core.O.vout_mn / voe_mn (§8.6.2 L7308-L7310, §8.4.2 L7130-L7134; hw/README-shadow.md section 4)          *)

(* one core with every Core.I field an input port and every Core.O field an output o_<name> *)
let core_circuit () =
  let scope = Scope.create ~flatten_design:true () in
  let ci = R.Core.I.map2 R.Core.I.port_names R.Core.I.port_widths ~f:Signal.input in
  let o = R.Core.create ~index:0 scope ci in
  Circuit.create_exn ~name:"core_mn"
    (R.Core.O.to_list (R.Core.O.map2 R.Core.O.port_names o ~f:(fun n s -> Signal.output ("o_" ^ n) s)))

let nop = 0x2500 (* JMP NEVER (isa §2.9.2) *)

(* words that write the latches: SETV, SETD, SETX (isa §4.13), OUTB with side-set, PULL with side-set, a plain OUTB, a
   NOP *)
let mn_word r =
  let m = 1 + Random.State.int r 15 and v = Random.State.int r 16 in
  match Random.State.int r 7 with
  | 0 -> 0xC800 lor (m lsl 4) lor v
  | 1 -> 0xC900 lor (m lsl 4) lor v
  | 2 -> 0xCA00 lor (m lsl 4) lor v
  | 3 -> 0xC400 lor (Random.State.int r 4 lsl 5) lor 0x10 lor Random.State.int r 16
  | 4 -> 0xC600 lor 0x10 lor Random.State.int r 16
  | 5 -> 0xC400 lor (Random.State.int r 4 lsl 5)
  | _ -> nop

(* Two copies A and B of one core get the same words and engine writes; in one random cycle (the cut) A also gets a
   per-core RESET OP and B does not. Outside the cut, mn of cycle c must equal the latches held in c+1. In the cut the
   word is a NOP (an instruction's write is discarded by the RESET OP, L1573-L1574, which the spec leaves out of mn:
   the RESET cycle is not processed, L7019-L7021) and the engine writes are non-zero: A's latches are 0 in c+1 (the
   RESET row, L2405), while A's mn equals B's mn and B's latches in c+1 (the RESET row is not in mn, L7310). *)
let group_mn () =
  let inputs = [ "rst_sync_n"; "dout"; "op_start"; "op_reset"; "eng_out_we"; "eng_out_val"; "eng_oe_we"; "eng_oe_val" ] in
  let a = make ~tag:"mn A" ~good:true ~inputs (core_circuit ()) in
  let bs = make ~tag:"mn B" ~good:true ~inputs (core_circuit ()) in
  check (has_out a "o_vout_mn" && has_out a "o_voe_mn") "mn: Core.O has no vout_mn / voe_mn";
  let rng = Random.State.make [| 7 |] in
  let ri k = Random.State.int rng k in
  let compared = ref 0 and cuts = ref 0 in
  let drive s ~reset w (ew, ev, ow, ov) thr =
    set s "dout" 16 w;
    set s "op_start" 1 0;
    set s "op_reset" 1 (b2i reset);
    set s "eng_out_we" 4 ew;
    set s "eng_out_val" 4 ev;
    set s "eng_oe_we" 4 ow;
    set s "eng_oe_val" 4 ov;
    set s "cfg_osr_thr" 4 thr;
    set s "txne" 1 1
  in
  let mn s = get s "o_vout_mn", get s "o_voe_mn" in
  let held s = get s "o_vout", get s "o_voe" in
  for round = 1 to 40 do
    List.iter module_reset [ a; bs ];
    List.iter (fun s -> drive s ~reset:false nop (0, 0, 0, 0) 0; set s "op_start" 1 1; before s; edge s) [ a; bs ];
    let cut = 5 + ri 30 in
    let prev = ref None in
    for k = 0 to cut do
      let w = if k = cut then nop else mn_word rng in
      let eng =
        if k = cut then 0xF, 1 + ri 15, 0xF, 1 + ri 15
        else if ri 3 = 0 then ri 16, ri 16, ri 16, ri 16
        else 0, 0, 0, 0
      in
      let thr = ri 16 in
      drive a ~reset:(k = cut) w eng thr;
      drive bs ~reset:false w eng thr;
      before a;
      before bs;
      (match !prev with
       | Some p ->
         incr compared;
         check (held a = p) "mn round %d k %d: latches (0x%x, 0x%x), mn of the cycle before (0x%x, 0x%x)" round k
           (fst (held a)) (snd (held a)) (fst p) (snd p)
       | None -> ());
      let mn_a = mn a and mn_b = mn bs in
      prev := Some mn_a;
      edge a;
      edge bs;
      if k = cut
      then (
        incr cuts;
        List.iter (fun s -> drive s ~reset:false nop (0, 0, 0, 0) 0) [ a; bs ];
        before a;
        before bs;
        check (mn_a <> (0, 0)) "mn round %d: setup: the cut's engine writes leave mn = 0" round;
        check (held a = (0, 0)) "mn round %d: latches after the RESET OP (0x%x, 0x%x), required 0" round (fst (held a))
          (snd (held a));
        check (mn_a = mn_b && mn_a = held bs)
          "mn round %d: mn in the RESET cycle (0x%x, 0x%x); without the RESET (B): mn (0x%x, 0x%x), next latches (0x%x, 0x%x)"
          round (fst mn_a) (snd mn_a) (fst mn_b) (snd mn_b) (fst (held bs)) (snd (held bs));
        edge a;
        edge bs)
    done
  done;
  covered "cycles compared" !compared;
  covered "RESET cycles compared" !cuts
;;

(* ================================================================================================ *)
(* boundary groups: Boundary.circuit through its ports (M, OP bus)                                  *)

type bsim =
  { bs : sim
  ; mutable ext : int (* M: VIS[i] = M[i] for i < 5 (hw/rtl/crossbar.ml) *)
  ; mutable k : int
  }

(* OP encodings of isa A.8 (as test/rtl/test_boundary_g2.ml) *)
let op_wprog n pc w = 0, (n lsl 8) lor pc, w
let op_cfg u a d = 1, (u lsl 8) lor a, d
let op_ctrl u sub = 2, (u lsl 8) lor sub, 0
let op_wreg u idx d = 6, (u lsl 8) lor idx, d
let op_run n = op_ctrl n 1
let op_stop n = op_ctrl n 2
let op_reset n = op_ctrl n 4
let op_to_shadow n = op_ctrl n 6
let op_clear_latch = op_ctrl 3 1
let op_err_clr = op_wreg 3 0 1

(* instruction words (hw/isa/encoding.ml rows; isa §4) *)
let setv m v = 0xC800 lor (m lsl 4) lor v
let setx m v = 0xCA00 lor (m lsl 4) lor v
let jmp_self pc = 0x0500 lor pc (* JMP ALWAYS *)
let init ~o ~p ~v = 0xD300 lor (o lsl 3) lor (p lsl 2) lor v
let fail k = 0x65C0 lor k (* FAIL #k = ASSERT !ALWAYS, #k *)
let illegal = 0xFFFF

let bound_inputs = [ "rst_sync_n"; "ext"; "op_valid"; "op_type"; "op_addr"; "op_data" ]

let bcyc ?op ?(f = fun _ -> ()) t =
  set t.bs "ext" 13 t.ext;
  (match op with
   | None -> set t.bs "op_valid" 1 0
   | Some (ty, addr, data) ->
     set t.bs "op_valid" 1 1;
     set t.bs "op_type" 3 ty;
     set t.bs "op_addr" 10 addr;
     set t.bs "op_data" 16 data);
  before t.bs;
  f (Printf.sprintf "%s R+%d" t.bs.tag t.k);
  edge t.bs;
  t.k <- t.k + 1
;;

let boot ?core_variants ?(params = R.Params.w4_w5) ~good tag =
  let bs = make ~tag ~good ~inputs:bound_inputs (R.Boundary.circuit ?core_variants ~params ()) in
  let t = { bs; ext = 0; k = 0 } in
  set bs "op_valid" 1 0;
  module_reset bs;
  let n = ref 0 in
  while !n < 300 && (incr n; bcyc t; get bs "busy" = 1) do () done;
  check (get bs "busy" = 0) "%s: scrub not done within 300 cycles" tag;
  t

let load t n words = List.iteri (fun pc w -> bcyc t ~op:(op_wprog n pc w)) words

(* run without OPs until [cond] holds before an edge (at most [bound] cycles) *)
let wait_for t ~bound ~what cond =
  let found = ref false and n = ref 0 in
  while (not !found) && !n < bound do
    incr n;
    set t.bs "ext" 13 t.ext;
    set t.bs "op_valid" 1 0;
    before t.bs;
    if cond () then found := true;
    edge t.bs;
    t.k <- t.k + 1
  done;
  check !found "%s %s: not seen within %d cycles" t.bs.tag what bound

let nd t n = node t.bs n
let latch t = List.map (fun f -> nd t ("chip_latch_" ^ f)) [ "kind"; "core"; "vpin"; "expected"; "observed"; "err"; "code" ]
let show l = String.concat " " (List.map string_of_int l)
let pin_state t n v = List.map (fun f -> nd t (Printf.sprintf "core%d_shd_%d_%s" n v f)) [ "k"; "y"; "a" ]

(* core [n] in SHADOW with vpin v reading M[v] (VPIN_IN = 0x3210), CHECK, E, L, HALT_ON_DIV as given *)
let shadow_setup t ?(n = 0) ~check:chk ~e ~l ?(hod = 0) () =
  bcyc t ~op:(op_cfg n 0x11 0x3210);
  bcyc t ~op:(op_cfg n 0x19 ((l lsl 8) lor e));
  bcyc t ~op:(op_cfg n 0x15 hod);
  bcyc t ~op:(op_cfg n 0x18 chk);
  bcyc t ~op:(op_to_shadow n);
  bcyc t ~f:(fun what ->
    check (get t.bs "op_rej" = 0) "%s: setup OP rejected" what;
    check (nd t (Printf.sprintf "core%d_mode" n) = 1) "%s: core%d_mode not SHADOW" what n)

let retires t n pc () = nd t (Printf.sprintf "core%d_retire" n) = 1 && nd t (Printf.sprintf "core%d_pc" n) = pc

(* the program of the LATE cases: SETX vpin 0 (out 1, oe 1) at pc 0, then NOPs, then a JMP to itself *)
let late_prog = (setx 1 1 :: List.init 12 (fun _ -> nop)) @ [ jmp_self 13 ]

(* C1, C3, C4, C6, C7: E = 1, L = 2 (W0 = 2, W1 = 5). SETX retires in t: md = Z, mn = 1: LEVEL(1) (L7153), A = 0,
   aged to 1 at t+1 (cycle t+k holds A = k). M[0] stays 0: LATE in c = t+5 (A = 5 >= W1, s = 0 /= Y = 1) with err
   L+1 = 3, expected Y = 1, observed 0, vpin 0, core 0, PC in c = 5, cycle = CNT(c) (§8.9.2 L7501-L7514, §8.6.4).
   [at_c]: an OP in cycle c. Returns the bench after the edge of c, CNT(c) and PC(c). *)
let late_case ?core_variants ?(hod = 0) ?at_c ?(prog = late_prog) ~good name =
  let t = boot ?core_variants ~good ("chip " ^ name) in
  load t 0 prog;
  shadow_setup t ~check:1 ~e:1 ~l:2 ~hod ();
  bcyc t ~op:(op_run 0);
  wait_for t ~bound:20 ~what:"SETX retires" (retires t 0 0);
  let cnt_c = ref (-1) and pc_c = ref (-1) in
  for k = 1 to 5 do
    bcyc t ?op:(if k = 5 then at_c else None) ~f:(fun _ ->
      if k = 5 then (cnt_c := get t.bs "cnt"; pc_c := nd t "core0_pc"))
  done;
  t, !cnt_c, !pc_c

let group_chip ?core_variants ~good () =
  (* C1 LATE into the latch (§8.9.2, §8.9.4 counter +1, §8.9.5 ATTN); then a chip reset (rst_sync_n low two cycles,
     the synchronous clear of Rst.spec) clears the per-pin state and the latch (L7063, §8.6.5 L7436) *)
  (let t, cnt, pc = late_case ?core_variants ~good "C1 LATE" in
   bcyc t ~f:(fun what ->
     check (latch t = [ 1; 0; 0; 1; 0; 3; 0 ]) "%s: latch (kind core vpin exp obs err code) = %s, expected 1 0 0 1 0 3 0"
       what (show (latch t));
     check (nd t "chip_latch_cycle" = cnt) "%s: latch cycle %d, CNT of the detection cycle %d" what (nd t "chip_latch_cycle") cnt;
     check (nd t "chip_latch_pc" = pc && pc = 5) "%s: latch pc %d, PC in the detection cycle %d (expected 5)" what
       (nd t "chip_latch_pc") pc;
     check (nd t "chip_divcnt" = 1) "%s: divcnt %d, expected 1" what (nd t "chip_divcnt");
     check (get t.bs "attn" = 1) "%s: ATTN low" what;
     check (get t.bs "halted" land 1 = 0) "%s: core 0 halted with HALT_ON_DIV = 0" what;
     check (pin_state t 0 0 = [ 0; 1; 5 ]) "%s: pin 0 (K Y A) = %s, expected 0 1 5 (A kept after the LATE)" what
       (show (pin_state t 0 0)));
   set t.bs "rst_sync_n" 1 0;
   bcyc t;
   bcyc t;
   set t.bs "rst_sync_n" 1 1;
   bcyc t ~f:(fun what ->
     check (pin_state t 0 0 = [ 0; 0; 0 ]) "%s: pin 0 (K Y A) = %s after a chip reset" what (show (pin_state t 0 0));
     check (nd t "chip_latch_kind" = 0 && nd t "chip_divcnt" = 0) "%s: latch not cleared by the chip reset" what));
  (* C2 on time: M[0] rises 3 cycles after the SETX (A = 3 inside the LEVEL window; s = Y at A = 5): no entry *)
  (let t = boot ?core_variants ~good "chip C2 on time" in
   load t 0 late_prog;
   shadow_setup t ~check:1 ~e:1 ~l:2 ();
   bcyc t ~op:(op_run 0);
   wait_for t ~bound:20 ~what:"SETX retires" (retires t 0 0);
   bcyc t;
   bcyc t;
   t.ext <- 1;
   for _ = 1 to 10 do bcyc t done;
   bcyc t ~f:(fun what ->
     check (nd t "chip_latch_kind" = 0 && nd t "chip_divcnt" = 0) "%s: latch kind %d divcnt %d, expected empty" what
       (nd t "chip_latch_kind") (nd t "chip_divcnt");
     check (nd t "core0_shd_0_k" = 0) "%s: pin 0 K %d, expected NONE after the resolved LEVEL" what (nd t "core0_shd_0_k")));
  (* C3 HALT_ON_DIV (§8.9.6 L7573-L7579): only a latched entry halts, exactly like a STOP OP in c: the NOP retiring in
     c completes, HALTED from c+1 with PC = n1 = 6 *)
  (let t, _, _ = late_case ?core_variants ~good ~hod:1 "C3 HALT_ON_DIV" in
   bcyc t ~f:(fun what ->
     check (get t.bs "halted" land 1 = 1) "%s: core 0 not HALTED after a latched LATE with HALT_ON_DIV" what;
     check (nd t "core0_pc" = 6) "%s: core0_pc %d, expected n1 = 6" what (nd t "core0_pc");
     check (nd t "chip_latch_kind" = 1) "%s: latch kind %d" what (nd t "chip_latch_kind")));
  (* C3b HALT_ON_DIV with the latch already full: c's event is counted but not latched, so it does not halt
     (L7573-L7576: the halt follows the latched entry) *)
  (let t = boot ?core_variants ~good "chip C3b HALT_ON_DIV full latch" in
   load t 0 late_prog;
   load t 1 [ fail 9; jmp_self 1 ];
   shadow_setup t ~check:1 ~e:1 ~l:2 ~hod:1 ();
   bcyc t ~op:(op_run 1);
   for _ = 1 to 6 do bcyc t done;
   bcyc t ~f:(fun what -> check (nd t "chip_latch_core" = 1 && nd t "chip_latch_kind" = 3) "%s: setup: no FAIL entry of core 1" what);
   bcyc t ~op:(op_run 0);
   wait_for t ~bound:20 ~what:"SETX retires" (retires t 0 0);
   for _ = 1 to 5 do bcyc t done;
   bcyc t ~f:(fun what ->
     check (nd t "chip_latch_core" = 1) "%s: latch core %d, expected core 1's earlier entry" what (nd t "chip_latch_core");
     check (nd t "chip_divcnt" = 2) "%s: divcnt %d, expected 2" what (nd t "chip_divcnt");
     check (get t.bs "halted" land 1 = 0) "%s: core 0 halted by an event that was not latched" what));
  (* C4 per-core RESET OP in c (rd RD-103; §3.14.7 L2410; L7019-L7021): no entry, no count; pin 0 START at c+1 (SHADOW,
     CHECK[0] = 1, L7430-L7432) *)
  (let t, _, _ = late_case ?core_variants ~good ~at_c:(op_reset 0) "C4 RESET in c" in
   bcyc t ~f:(fun what ->
     check (nd t "chip_latch_kind" = 0 && nd t "chip_divcnt" = 0) "%s: latch kind %d divcnt %d after the RESET cycle" what
       (nd t "chip_latch_kind") (nd t "chip_divcnt");
     check (pin_state t 0 0 = [ 1; 0; 0 ]) "%s: pin 0 (K Y A) = %s, expected START 0 0" what (show (pin_state t 0 0));
     check (get t.bs "halted" land 1 = 1) "%s: core 0 not HALTED after the reset" what));
  (* C5 clear-latch OP in c with a full latch (§8.9.7 L7587-L7593): the clear acts first, the latch takes c's event;
     divcnt(c+1) = 0 + 1 *)
  (let t = boot ?core_variants ~good "chip C5 clear in c" in
   load t 0 late_prog;
   load t 1 [ fail 9; jmp_self 1 ];
   shadow_setup t ~check:1 ~e:1 ~l:2 ();
   bcyc t ~op:(op_run 1);
   for _ = 1 to 6 do bcyc t done;
   bcyc t ~f:(fun what -> check (nd t "chip_latch_core" = 1 && nd t "chip_divcnt" >= 1) "%s: setup: no FAIL entry of core 1" what);
   bcyc t ~op:(op_run 0);
   wait_for t ~bound:20 ~what:"SETX retires" (retires t 0 0);
   for k = 1 to 5 do bcyc t ?op:(if k = 5 then Some op_clear_latch else None) done;
   bcyc t ~f:(fun what ->
     check (latch t = [ 1; 0; 0; 1; 0; 3; 0 ]) "%s: latch after the clear in c: %s, expected core 0's LATE" what (show (latch t));
     check (nd t "chip_divcnt" = 1) "%s: divcnt %d, expected 1 (the events of c)" what (nd t "chip_divcnt")));
  (* C6 a trap of core 0 in c (§3.14.4 L2359; §8.9.3 L7533-L7537): the illegal word at pc 5 traps in c; both events
     are counted (divcnt 2: LATE, FW 0x40), the latch takes the pin event (a core's pin events before its instruction
     event) with PC(c) = 5; core 0 ILL and HALTED *)
  (let prog = [ setx 1 1; nop; nop; nop; nop; illegal; jmp_self 6 ] in
   let t, _, pc = late_case ?core_variants ~good ~prog "C6 trap in c" in
   bcyc t ~f:(fun what ->
     check (latch t = [ 1; 0; 0; 1; 0; 3; 0 ] && nd t "chip_latch_pc" = 5 && pc = 5)
       "%s: latch %s pc %d (PC(c) %d), expected the LATE at pc 5" what (show (latch t)) (nd t "chip_latch_pc") pc;
     check (nd t "chip_divcnt" = 2) "%s: divcnt %d, expected 2 (LATE and FW 0x40)" what (nd t "chip_divcnt");
     check (get t.bs "ill" land 1 = 1 && get t.bs "halted" land 1 = 1) "%s: core 0 not ILL and HALTED" what));
  (* C7 a STOP OP in c: c is processed, the LATE is latched; HALTED from c+1 with PC = n1 = 6 *)
  (let t, _, _ = late_case ?core_variants ~good ~at_c:(op_stop 0) "C7 STOP in c" in
   bcyc t ~f:(fun what ->
     check (nd t "chip_latch_kind" = 1 && nd t "chip_divcnt" = 1) "%s: LATE not latched with a STOP in c" what;
     check (get t.bs "halted" land 1 = 1 && nd t "core0_pc" = 6) "%s: core 0 not HALTED at PC 6" what));
  (* C8 H-FREEZE (§8.6.3 L7406; processed cycle L7019-L7021): STOP in t+2 (processed: A 2 -> 3); 30 HALTED cycles,
     A stays 3; START in h (HALTED, not processed); the refetch cycle r is processed (A 3 -> 4), r+1 (4 -> 5), LATE in
     r+2 *)
  (let t = boot ?core_variants ~good "chip C8 H-FREEZE" in
   load t 0 late_prog;
   shadow_setup t ~check:1 ~e:1 ~l:2 ();
   bcyc t ~op:(op_run 0);
   wait_for t ~bound:20 ~what:"SETX retires" (retires t 0 0);
   bcyc t;
   bcyc t ~op:(op_stop 0);
   for _ = 1 to 30 do bcyc t done;
   bcyc t ~f:(fun what ->
     check (nd t "core0_shd_0_a" = 3 && nd t "chip_divcnt" = 0) "%s: A %d (expected 3, frozen)" what (nd t "core0_shd_0_a"));
   bcyc t ~op:(op_run 0);
   wait_for t ~bound:5 ~what:"refetch" (fun () -> nd t "core0_refetch" = 1);
   bcyc t ~f:(fun what ->
     check (nd t "chip_divcnt" = 0 && nd t "core0_shd_0_a" = 4) "%s: r+1: divcnt %d A %d (expected 0, 4)" what
       (nd t "chip_divcnt") (nd t "core0_shd_0_a"));
   bcyc t ~f:(fun what -> check (nd t "chip_divcnt" = 0) "%s: LATE latched one cycle early" what);
   bcyc t ~f:(fun what -> check (nd t "chip_latch_kind" = 1 && nd t "chip_divcnt" = 1) "%s: LATE not latched at r+2" what));
  (* C9 INIT claim (§8.11.3 L7786-L7790; §8.6.3 step 2): E = 5, L = 5. SETX drives vpin 0 at 0 (LEVEL(0), line 0,
     resolved at A = 8); INIT o = 0, p = 1, v = 0 at pc 11 holds; M[0] rises in d: the peer edge on a driven pin with
     CHECK[0]: ICLAIM; INIT_HOLD cleared at d+1. 30 NOPs later (A >> WC = 2) SETV vpin 0 = 1: an EDGE to p takes the
     claim without an err: no entry *)
  let init_prog = [ setx 1 0 ] @ List.init 10 (fun _ -> nop) @ [ init ~o:0 ~p:1 ~v:0 ] @ List.init 30 (fun _ -> nop) @ [ setv 1 1; jmp_self 43 ] in
  (let t = boot ?core_variants ~good "chip C9 INIT claim" in
   load t 0 init_prog;
   shadow_setup t ~check:1 ~e:5 ~l:5 ();
   bcyc t ~op:(op_run 0);
   wait_for t ~bound:40 ~what:"INIT retires" (retires t 0 11);
   for _ = 1 to 3 do bcyc t done;
   bcyc t ~f:(fun what -> check (nd t "core0_init_hold" = 1) "%s: INIT_HOLD not set" what);
   t.ext <- 1;
   bcyc t ~f:(fun what -> check (nd t "core0_init_hold" = 1) "%s: d: INIT_HOLD as held" what);
   bcyc t ~f:(fun what ->
     check (nd t "core0_init_hold" = 0) "%s: INIT_HOLD not cleared at d+1" what;
     check (pin_state t 0 0 = [ 7; 0; 1 ]) "%s: pin 0 (K Y A) = %s, expected ICLAIM 0 1" what (show (pin_state t 0 0)));
   wait_for t ~bound:60 ~what:"SETV retires" (retires t 0 42);
   for _ = 1 to 12 do bcyc t done;
   bcyc t ~f:(fun what ->
     check (nd t "chip_latch_kind" = 0 && nd t "chip_divcnt" = 0) "%s: entry %d count %d (expected none: EDGE to p takes the INIT claim)"
       what (nd t "chip_latch_kind") (nd t "chip_divcnt");
     check (nd t "core0_shd_0_k" = 0) "%s: pin 0 K %d, expected NONE" what (nd t "core0_shd_0_k")));
  (* C10 INIT hold end in a halting cycle (§8.11.3 L7798-L7802, §3.14.4 L2360): a STOP OP in d: INIT_HOLD cleared at
     d+1, the claim made in d (d is processed), core 0 HALTED *)
  (let t = boot ?core_variants ~good "chip C10 hold end with STOP" in
   load t 0 init_prog;
   shadow_setup t ~check:1 ~e:5 ~l:5 ();
   bcyc t ~op:(op_run 0);
   wait_for t ~bound:40 ~what:"INIT retires" (retires t 0 11);
   for _ = 1 to 3 do bcyc t done;
   t.ext <- 1;
   bcyc t ~op:(op_stop 0);
   bcyc t ~f:(fun what ->
     check (nd t "core0_init_hold" = 0) "%s: INIT_HOLD not cleared at d+1 with a STOP in d" what;
     check (nd t "core0_shd_0_k" = 7) "%s: no INIT claim with a STOP in d (K %d)" what (nd t "core0_shd_0_k");
     check (get t.bs "halted" land 1 = 1) "%s: core 0 not HALTED" what));
  (* C11 MODE switch to SHADOW with CHECK[0] = 1 (§8.2.2 L7069, §8.6.5): START. Core 0 drove vpin 0 at 1 in DRIVE (the
     latches are kept); in the refetch cycle u step 0 installs LEVEL(1) (A = 1 at u+1); M[0] = 0: LATE in u+5 (A = 5 =
     W1), latched at u+6. Before that, a CHECK write 0 -> 1 in DRIVE gives NONE (L7059). *)
  (let t = boot ?core_variants ~good "chip C11 MODE switch" in
   load t 0 [ setx 1 1; jmp_self 1 ];
   bcyc t ~op:(op_cfg 0 0x11 0x3210);
   bcyc t ~op:(op_cfg 0 0x19 ((2 lsl 8) lor 1));
   bcyc t ~op:(op_cfg 0 0x18 1);
   bcyc t ~f:(fun what -> check (nd t "core0_shd_0_k" = 0) "%s: CHECK 0 -> 1 in DRIVE: K %d, expected NONE" what (nd t "core0_shd_0_k"));
   bcyc t ~op:(op_run 0);
   for _ = 1 to 6 do bcyc t done;
   bcyc t ~op:(op_stop 0);
   bcyc t;
   bcyc t ~op:(op_to_shadow 0);
   bcyc t ~f:(fun what ->
     check (pin_state t 0 0 = [ 1; 0; 0 ]) "%s: pin 0 (K Y A) = %s after the MODE switch, expected START 0 0" what
       (show (pin_state t 0 0)));
   bcyc t ~op:(op_run 0);
   wait_for t ~bound:5 ~what:"refetch" (fun () -> nd t "core0_refetch" = 1);
   bcyc t ~f:(fun what ->
     check (pin_state t 0 0 = [ 3; 1; 1 ]) "%s: u+1: pin 0 (K Y A) = %s, expected LEVEL 1 1" what (show (pin_state t 0 0)));
   for _ = 1 to 3 do bcyc t done;
   bcyc t ~f:(fun what -> check (nd t "chip_divcnt" = 0) "%s: LATE before u+5" what);
   bcyc t ~f:(fun what ->
     check (latch t = [ 1; 0; 0; 1; 0; 3; 0 ]) "%s: latch %s, expected the LATE of the LEVEL installed by START" what
       (show (latch t))));
  (* C12 chip reset leaves every pin NONE (MODE = DRIVE, CHECK = 0); SHADOW_A, SHADOW_EL on core 1 and core 2 are
     rejected at SHD_PRESENT 0b001 (§8.2.1 L7049; isa L600) and those cores have no shadow registers *)
  (let t = boot ?core_variants ~good "chip C12 rejects" in
   bcyc t ~f:(fun what ->
     for v = 0 to 3 do check (pin_state t 0 v = [ 0; 0; 0 ]) "%s: pin %d not NONE 0 0 after the chip reset" what v done);
   List.iter
     (fun (u, a) ->
       bcyc t ~op:(op_cfg u a 1);
       bcyc t ~f:(fun what -> check (get t.bs "op_rej" = 1) "%s: write of 0x%02x on core %d accepted" what a u);
       bcyc t ~op:op_err_clr;
       bcyc t)
     [ 1, 0x18; 1, 0x19; 2, 0x18; 2, 0x19 ];
   check (not (exists_signal t.bs "core1_shd_0_k" || exists_signal t.bs "core2_shd_0_k")) "chip C12: core 1 or 2 has shadow registers at 0b001");
  (* C13 the counter adds every event of a cycle and saturates at 255 (§8.9.4 L7543-L7544): E = 0, L = 0 (W1 = 3);
     SETX drives all four vpins at 1 (four LEVELs), then a loop of SETV 0 / SETV 1 on all four with 4 NOPs between: M
     stays 0, every prediction goes LATE: 4 events per detection cycle; the first in t+3 *)
  (let t = boot ?core_variants ~good "chip C13 counter" in
   let gap = List.init 4 (fun _ -> nop) in
   load t 0 ([ setx 0xF 0xF ] @ gap @ [ setv 0xF 0 ] @ gap @ [ setv 0xF 0xF ] @ gap @ [ jmp_self 5 ]);
   shadow_setup t ~check:0xF ~e:0 ~l:0 ();
   bcyc t ~op:(op_run 0);
   wait_for t ~bound:20 ~what:"SETX retires" (retires t 0 0);
   bcyc t;
   bcyc t;
   bcyc t ~f:(fun what -> check (nd t "chip_divcnt" = 0) "%s: early count" what);
   bcyc t ~f:(fun what ->
     check (nd t "chip_divcnt" = 4) "%s: divcnt %d after the first detection cycle, expected 4" what (nd t "chip_divcnt");
     check (nd t "chip_latch_vpin" = 0) "%s: latch vpin %d, expected 0 (vpin 0 first)" what (nd t "chip_latch_vpin"));
   wait_for t ~bound:2000 ~what:"divcnt 255" (fun () -> nd t "chip_divcnt" = 255);
   for _ = 1 to 40 do bcyc t done;
   bcyc t ~f:(fun what -> check (nd t "chip_divcnt" = 255) "%s: divcnt %d, expected to stay 255" what (nd t "chip_divcnt")));
  (* C14 a CHECK write in a processed cycle h (MAIN-NOTE 2026-12-01 answer 6, the stimulus of STATUS for_main 6):
     E = L = 0 (W1 = 3); SETX vpin 0 = 0 in t (LEVEL(0), resolved silently at t+3); SETV vpin 0 = 1 in t+5 (EDGE(1));
     in h = t+8 (A = 3) LATE, and the host writes SHADOW_A = 0 in h: the LATE is latched with cycle CNT(h); at h+1
     pin 0 is NONE with Y = 0, A = 0 *)
  (let t = boot ?core_variants ~good "chip C14 CHECK write in h" in
   load t 0 ([ setx 1 0; nop; nop; nop; nop; setv 1 1 ] @ List.init 8 (fun _ -> nop) @ [ jmp_self 14 ]);
   shadow_setup t ~check:1 ~e:0 ~l:0 ();
   bcyc t ~op:(op_run 0);
   wait_for t ~bound:20 ~what:"SETX retires" (retires t 0 0);
   let cnt_h = ref (-1) in
   for k = 1 to 8 do
     bcyc t ?op:(if k = 8 then Some (op_cfg 0 0x18 0) else None) ~f:(fun what ->
       if k = 5 then check (retires t 0 5 ()) "%s: setup: SETV not retiring in t+5" what;
       if k = 8 then cnt_h := get t.bs "cnt")
   done;
   bcyc t ~f:(fun what ->
     check (get t.bs "op_rej" = 0) "%s: the SHADOW_A write was rejected" what;
     check (latch t = [ 1; 0; 0; 1; 0; 1; 0 ] && nd t "chip_latch_cycle" = !cnt_h)
       "%s: latch %s cycle %d, expected LATE 1 0 0 1 0 1 0 at CNT(h) = %d" what (show (latch t)) (nd t "chip_latch_cycle") !cnt_h;
     check (pin_state t 0 0 = [ 0; 0; 0 ]) "%s: pin 0 (K Y A) = %s at h+1, expected 0 0 0" what (show (pin_state t 0 0))));
  (* C15 a SHADOW_EL write takes effect from the next cycle (L7051-L7056): E = 1, L = 2 (W1 = 5); LEVEL(1) from t; the
     host writes L = 0 (W1 = 3) in t+3 (A = 3 < 5 with L as held); in t+4 A = 4 >= 3: LATE with err min(0+1, 255) = 1,
     cycle CNT(t+4) *)
  (let t = boot ?core_variants ~good "chip C15 SHADOW_EL write" in
   load t 0 late_prog;
   shadow_setup t ~check:1 ~e:1 ~l:2 ();
   bcyc t ~op:(op_run 0);
   wait_for t ~bound:20 ~what:"SETX retires" (retires t 0 0);
   let cnt4 = ref (-1) in
   for k = 1 to 4 do
     bcyc t ?op:(if k = 3 then Some (op_cfg 0 0x19 1) else None) ~f:(fun _ -> if k = 4 then cnt4 := get t.bs "cnt")
   done;
   bcyc t ~f:(fun what ->
     check (latch t = [ 1; 0; 0; 1; 0; 1; 0 ] && nd t "chip_latch_cycle" = !cnt4)
       "%s: latch %s cycle %d, expected LATE with err 1 at CNT(t+4) = %d" what (show (latch t)) (nd t "chip_latch_cycle") !cnt4))
;;

(* x111: SHD_PRESENT 0b111 (§8.18 L8339; isa L600) *)
let p111 = { R.Params.w4_w5 with shd_present = 0b111 }

let group_x111 ?core_variants ?div_variant ~good () =
  (* X1 core 2 checks its own vpin 0 (LATE, latch core 2); HALT_ON_DIV[2] halts core 2 (cores 0 and 1 never ran) *)
  (let t = boot ?core_variants ~params:p111 ~good "x111 X1" in
   load t 2 late_prog;
   shadow_setup t ~n:2 ~check:1 ~e:1 ~l:2 ~hod:1 ();
   bcyc t ~op:(op_run 2);
   wait_for t ~bound:20 ~what:"core 2 SETX retires" (retires t 2 0);
   for _ = 1 to 5 do bcyc t done;
   bcyc t ~f:(fun what ->
     check (latch t = [ 1; 2; 0; 1; 0; 3; 0 ]) "%s: latch %s, expected LATE of core 2" what (show (latch t));
     check (get t.bs "halted" = 0b111) "%s: halted 0x%x, expected core 2 halted by HALT_ON_DIV[2]" what (get t.bs "halted")));
  (* X2 core 1 started one cycle before core 0: its LATE comes one cycle earlier and is latched; count 2 *)
  (let t = boot ?core_variants ~params:p111 ~good "x111 X2" in
   load t 0 late_prog;
   load t 1 late_prog;
   shadow_setup t ~n:0 ~check:1 ~e:1 ~l:2 ();
   shadow_setup t ~n:1 ~check:1 ~e:1 ~l:2 ();
   bcyc t ~op:(op_run 1);
   bcyc t ~op:(op_run 0);
   wait_for t ~bound:20 ~what:"core 0 SETX retires" (retires t 0 0);
   for _ = 1 to 6 do bcyc t done;
   bcyc t ~f:(fun what ->
     check (nd t "chip_divcnt" = 2) "%s: divcnt %d, expected 2 (one LATE per core)" what (nd t "chip_divcnt");
     check (latch t = [ 1; 1; 0; 1; 0; 3; 0 ]) "%s: latch %s, expected core 1's LATE (one cycle earlier)" what (show (latch t))));
  (* X3 core 1's program has one NOP in front, so both SETX retire in one cycle and both LATEs fall in one cycle: count
     2, the latch takes core 0's (lower core first, §8.9.3 L7533-L7535) *)
  (let t = boot ?core_variants ~params:p111 ~good "x111 X3" in
   load t 0 late_prog;
   load t 1 ((nop :: setx 1 1 :: List.init 12 (fun _ -> nop)) @ [ jmp_self 14 ]);
   shadow_setup t ~n:0 ~check:1 ~e:1 ~l:2 ();
   shadow_setup t ~n:1 ~check:1 ~e:1 ~l:2 ();
   bcyc t ~op:(op_run 1);
   bcyc t ~op:(op_run 0);
   let same = ref false in
   wait_for t ~bound:20 ~what:"core 0 SETX retires" (fun () ->
     let r = retires t 0 0 () in
     if r then same := retires t 1 1 ();
     r);
   check !same "x111 X3: setup: core 1's SETX not in the cycle of core 0's";
   for _ = 1 to 5 do bcyc t done;
   bcyc t ~f:(fun what ->
     check (nd t "chip_divcnt" = 2) "%s: divcnt %d, expected 2" what (nd t "chip_divcnt");
     check (latch t = [ 1; 0; 0; 1; 0; 3; 0 ]) "%s: latch %s, expected core 0's LATE (lower core first)" what (show (latch t))));
  (* X4 every core has its own registers; INIT holds on core 2 (§8.11.3 L7741: on every core at 0b111) *)
  (let t = boot ?core_variants ~params:p111 ~good "x111 X4" in
   List.iter
     (fun n ->
       List.iter
         (fun v ->
           List.iter
             (fun f ->
               check (exists_signal t.bs (Printf.sprintf "core%d_shd_%d_%s" n v f)) "x111 X4: no register core%d_shd_%d_%s" n v f)
             [ "k"; "y"; "a" ])
         [ 0; 1; 2; 3 ])
     [ 0; 1; 2 ];
   load t 2 [ init ~o:0 ~p:1 ~v:0; nop; jmp_self 2 ];
   shadow_setup t ~n:2 ~check:1 ~e:5 ~l:5 ();
   bcyc t ~op:(op_run 2);
   wait_for t ~bound:20 ~what:"core 2 INIT retires" (retires t 2 0);
   bcyc t;
   bcyc t ~f:(fun what -> check (nd t "core2_init_hold" = 1) "%s: no INIT hold on core 2" what));
  (* X5 the latch increment at 0b111 (u2s C9/J5; L7544): 39 events in one cycle (12 pin events per core, 3 instruction
     events) add 39 *)
  (let s =
     make ~tag:"x111 X5" ~good:(div_variant = None) ~inputs:[ "rst_sync_n" ]
       (R.Div_latch.circuit ?variant:div_variant ~params:p111 ())
   in
   module_reset s;
   for n = 0 to 2 do
     set s (Printf.sprintf "pin%d_count" n) 4 12;
     set s (Printf.sprintf "pin%d_kind" n) 2 1
   done;
   set s "fw_event" 3 7;
   before s;
   edge s;
   for n = 0 to 2 do set s (Printf.sprintf "pin%d_count" n) 4 0 done;
   set s "fw_event" 3 0;
   before s;
   check (get s "divcnt" = 39) "x111 X5: divcnt %d after one cycle with 39 events" (get s "divcnt"))

(* x000: SHD_PRESENT 0b000 with LATCH_PRESENT 0 (area-ladder step 5, isa L600-L601, §8.18) *)
let p000 = { R.Params.w4_w5 with shd_present = 0; latch_present = false }

let group_x000 ?core_variants ~good () =
  let t = boot ?core_variants ~params:p000 ~good "x000" in
  List.iter
    (fun n -> check (not (exists_signal t.bs n)) "x000: register %s exists" n)
    [ "core0_shd_0_k"; "core0_shd_3_a"; "chip_latch_kind"; "chip_divcnt"; "core0_init_hold" ];
  List.iter
    (fun (u, a) ->
      bcyc t ~op:(op_cfg u a 1);
      bcyc t ~f:(fun what -> check (get t.bs "op_rej" = 1) "%s: write of 0x%02x on core %d accepted at 0b000" what a u);
      bcyc t ~op:op_err_clr;
      bcyc t)
    [ 0, 0x18; 0, 0x19; 1, 0x18; 2, 0x19 ];
  (* the whole chip elaborates at 0b000 and 0b111 *)
  List.iter (fun p -> ignore (R.Chip.circuit { R.Chip.Config.synth with params = p } : Circuit.t)) [ p000; p111 ]

(* ================================================================================================ *)

let block_groups = [ "steps"; "table"; "ops"; "prio"; "random" ]
let groups = block_groups @ [ "mn"; "chip"; "x111"; "x000" ]

let () =
  let g, v =
    match Sys.argv with
    | [| _; g |] | [| _; g; "good" |] -> g, None
    | [| _; g; v |] -> g, Some v
    | _ -> usage_error "usage: test_shadow.exe GROUP [good|VARIANT]  GROUP = %s" (String.concat "|" groups)
  in
  if not (List.mem g groups) then usage_error "test_shadow.exe: unknown group %s" g;
  let shadow_known = List.map fst R.Shadow.Variant.planted in
  (match v with
   | None -> ()
   | Some v ->
     let ok =
       if List.mem g block_groups || g = "chip" then List.mem v shadow_known
       else if g = "x111" then List.mem v [ "count_one"; "latched_swapped" ]
       else if g = "x000" then v = "shd_everywhere"
       else false
     in
     if not ok then usage_error "test_shadow.exe: group %s takes no planted defect %s" g v);
  start (Printf.sprintf "shadow %s %s" g (Option.value ~default:"good" v));
  (match g with
   | "steps" -> group_steps ?variant:v ()
   | "table" -> group_table ?variant:v ()
   | "ops" -> group_ops ?variant:v ()
   | "prio" -> group_prio ?variant:v ()
   | "random" -> group_random ?variant:v ()
   | "mn" -> group_mn ()
   | "chip" ->
     let core_variants =
       Option.map
         (fun n -> { R.Core_units.Variants.good with R.Core_units.Variants.shd = List.assoc n R.Shadow.Variant.planted })
         v
     in
     group_chip ?core_variants ~good:(v = None) ()
   | "x111" ->
     let core_variants =
       if v = Some "latched_swapped"
       then Some { R.Core_units.Variants.good with R.Core_units.Variants.wiring = R.Core_units.Wiring.Latched_swapped }
       else None
     in
     let div_variant = if v = Some "count_one" then Some R.Div_latch.Variant.Count_one else None in
     group_x111 ?core_variants ?div_variant ~good:(v = None) ()
   | _ ->
     let core_variants =
       Option.map (fun _ -> { R.Core_units.Variants.good with R.Core_units.Variants.shd = R.Shadow.Variant.Shd_everywhere }) v
     in
     group_x000 ?core_variants ~good:(v = None) ());
  finish ()
;;
