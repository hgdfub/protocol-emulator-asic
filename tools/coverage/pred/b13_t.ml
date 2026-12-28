(* Batch b13-t: SIM bins of area T (W4-N role 己, batch 2, 2026-11-22; contract tools/coverage/pred/README.md P.3-P.5):
   T-006, T-007, T-013, T-014 (4 predicates). Not in this batch: T-001 to T-005 (T_CFG / T_SRC writes during a
   timeout WAIT, isa 7.8.3: not done), T-008 to T-012, T-015 to T-017 (timeouts of 32,768 to 2^31 cycles: long runs;
   T-011 (2^31 cycles) is decided under plan 定14 (W4-J measures throughput, then SIM or a return to FORMAL; fix 3,
   review section 6: the batch-2 citation of 定3 was wrong). Written from isa 3.5.3, 3.5.6 and 7.8 without the model's code; the WAIT instances
   come from the tracker of b11-wait. The stimuli are those of b11-wait and b12-tick (the same values, own names). *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv
open Pv2

let nzt v i = cb v i "T" <> Some 0 || cb v i "PS" <> Some 0
let held v i = ca v i "T" = cb v i "T" && ca v i "PS" = cb v i "PS"

(* a timeout WAIT (m = 01, TR >= 1 at issue) of core i in a stall row (it owns T and the prescaler) *)
let owns (t : B11_wait.trk) v i =
  match t.B11_wait.cur.(i) with Some s -> wait_m s.B11_wait.w = 1 && s.B11_wait.tr >= 1 && stall_x v i | None -> false

(* T-006: T or the prescaler nonzero and held in a row with no owner: "halt" (the core HALTED) or "instr" (an
   instruction other than a timeout WAIT executes; no INIT hold) *)
let t006 () =
  let t = B11_wait.new_trk () in
  fun v ->
    B11_wait.step t v;
    uniq
      (List.concat_map
         (fun i ->
            if reset_op v i || restart v i || not (nzt v i && held v i) then []
            else if halted_b v i then [ "halt" ]
            else if exec_x v i && (not (owns t v i)) && cb v i "INIT_HOLD" = Some 0 && (match word_x v i with Some w -> not (is_wait w && wait_m w = 1) | None -> false)
            then [ "instr" ]
            else [])
         cores)

(* T-007: "kept": a HALTED row after a STOP abandoned a stalled timeout WAIT, T and the prescaler held (nonzero);
   "reload": that WAIT issued again times out after its full D (B11_wait's WAIT-032 condition) *)
let t007 () =
  let t = B11_wait.new_trk () in
  fun v ->
    B11_wait.step t v;
    let k = List.concat_map (fun i -> if halted_b v i && t.B11_wait.aban.(i) <> None && nzt v i && held v i then [ "kept" ] else []) cores in
    let r = List.concat_map (fun (i, s) -> if s.B11_wait.ab && B11_wait.clock_timeout v i s then [ "reload" ] else []) t.B11_wait.fin in
    uniq (k @ r)

(* T-013 (fix 3, review 3.26): all four of T, PS, TR and TOUT nonzero before the per-core RESET, so that each clear is
   shown *)
let t013 () v =
  hit
    (any (fun i ->
         reset_op v i
         && List.for_all (fun n -> match cb v i n with Some x -> x <> 0 | None -> false) [ "T"; "PS"; "TR"; "TOUT" ]
         && List.for_all (fun n -> ca v i n = Some 0) [ "T"; "PS"; "TR"; "TOUT" ]))

(* T-014: a tick-unit timeout (T_SRC 1) with k_T <> 0 at issue retires in x+1, as with k_T = 0. [kt0] (plant): the
   condition k_T = 0 instead of k_T <> 0 *)
let t014 ~kt0 () =
  let t = B11_wait.new_trk () in
  fun v ->
    B11_wait.step t v;
    uniq (List.concat_map (fun (i, s) -> if (if kt0 then s.B11_wait.kt = 0 else s.B11_wait.kt <> 0) && B11_wait.tick_timeout v i s then P.one else []) t.B11_wait.fin)

let preds : P.pred list =
  [ { P.id = "T-006"; cases = P.Labels [ "halt"; "instr" ]; make = t006 };
    { P.id = "T-007"; cases = P.Labels [ "kept"; "reload" ]; make = t007 };
    { P.id = "T-013"; cases = P.Single; make = t013 };
    { P.id = "T-014"; cases = P.Single; make = t014 ~kt0:false } ]

(* rows (B11_wait, B12_tick): core0 of wait-a: PC1 WAIT P0,TR (TR 3) stalls in a0+3, a0+4 (T 3 -> 2 -> 1) and times
   out in a0+5 (the retire cycle writes neither, isa 7.8.3): T 1 held under the JMP of a0+6. Core1 of wait-a stops in a1+8 inside its WAIT P0,TR (TR 10): HALTED from a1+9 with T
   partial; issued again in a1+22, timeout a1+31. tick-a: per-core RESET of core0 in s0+121 with TR 3 and T 1 (the
   WAIT TICK,TR that stalled in s0+46, s0+47 and timed out in s0+48). wait-b: core1 has T_CFG 0x13 (k_T 3, T_SRC 1): its DELAY TR 1 times out in d1+3 *)
(* ---- stimulus t-c (fix 3, 2026-11-22; review 3.26): core0, T_CFG k_T 2 written while HALTED; START 300: 0 LDI
   TR,#1 (302); 1 DELAY (e 303, D 4: timeout in 306, TOUT <- 1, PS 3 kept); 2 NOP (307); 3 LDI TR,#5 (308); 4 DELAY (e
   309, D 20: PS 1, 2, 3 after 309-311, PS 0 and T 4 after 312, PS 1 after 313); per-core RESET of core0 in 314 with
   T 4, PS 1, TR 5 and TOUT 1 before, all four 0 after: T-013 in 314 *)
let s_c = stim ~len:340 (prog 0 0 256 [ 0x9001; 0x6520; 0x2500; 0x9005; 0x6520; 0x2500; 0x6500 ] @ [ (263, B.wcfg 0 0x01 0x0002); (300, B.ctrl 0 1); (314, B.ctrl 0 4) ])

let expects : P.expect list =
  let f c = P.First (row c) in
  let a1 = B11_wait.a1 and d1 = B11_wait.b1 + 2 and s0 = B12_tick.s0 in
  [ ex "t-wait-a" "T-006" "halt" (f (a1 + 9)); ex "t-wait-a" "T-006" "instr" (f (B11_wait.a0 + 6)); ex "t-wait-a" "T-007" "kept" (f (a1 + 9)); ex "t-wait-a" "T-007" "reload" (f (a1 + 31));
    ex "t-tick-a" "T-013" "-" P.Never (* fix 3, corrected (was s0 + 121): review 3.26, T, PS, TR and TOUT must all be nonzero before; PS and TOUT are 0 there *); ex "t-wait-b" "T-014" "-" (f (d1 + 3));
    (* fix 3 (2026-11-22), written before the predicate was changed *) ex "t-c" "T-013" "-" (f 314) ]

let plants : P.plant list = [ { P.plant = "t014-kt-zero"; target = "T-014"; wrong = t014 ~kt0:true } ]
let predict = [ pr "t014-kt-zero" "t-wait-b" "T-014" "-" (Some (row (B11_wait.b1 + 5))) (Some (row (B11_wait.b2 + 2 + 19))) ]

let batch : P.batch =
  { P.batch = "b13-t"; preds; stims = [ ("t-wait-a", B11_wait.s_a); ("t-wait-b", B11_wait.s_b); ("t-tick-a", B12_tick.s_a); ("t-c", s_c) ]; expects; plants }
