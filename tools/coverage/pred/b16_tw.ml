(* Batch b16-tw: the batch-2 not-done bins T-001 to T-005 (T_CFG writes during a timeout WAIT; W4-N role 己, batch 3,
   2026-11-22; contract tools/coverage/pred/README.md P.3-P.5). Written from isa 7.8.3 (the reference implementation:
   issue cycle e: T_eff = TR(e), PS_eff = 0; later: T_eff = T(c), PS_eff = PS(c); clock units: expire(c) = T_eff = 0
   or (T_eff = 1 and PS_eff = 2^k_T - 1), if stalled: PS_eff = 2^k_T - 1 ? (PS 0, T T_eff - 1) : (PS PS_eff + 1, T
   T_eff); tick units: expire(c) = c > e and T(c) = 0, if stalled: PS <- PS_eff, T <- T_eff - tick_d(c); only stall
   cycles write T and PS; every T_CFG write in w clears PS at edge w+1, overriding the update, while T(w+1) still
   follows the old k_T and T_SRC), without the model's code. One tracker per core follows a timeout WAIT (m = 01, TR(e)
   >= 1) from its issue row e to its retire row; in every row it checks T and PS after against the reference with
   k_T and T_SRC as held in the row, and that the WAIT retires exactly in the first row in which expire holds. *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv
open Pv2

type tw = {
  e : int;
  mutable ok : bool;  (* every row matched the reference so far *)
  mutable writes : (int * int * int * bool * int) list;  (* T_CFG writes: row, old, new, tick_d in the row, T after *)
  mutable alt : (int * int) list;  (* fix 5: per T_CFG write row, T after it by the clock-unit reference with the new k_T *)
}

(* [ps_clear] false (plant): the reference without the PS clear of a T_CFG write *)
let trk ?(ps_clear = true) f () =
  let cur = per_core None in
  fun v ->
    on_rst v cur None;
    uniq
      (List.concat_map
         (fun i ->
            (match word_x v i with
             | Some w when issue_x v i && is_wait w && wait_m w = 1 && (match cb v i "TR" with Some t -> t >= 1 | None -> false) ->
               cur.(i) <- Some { e = v.P.row; ok = true; writes = []; alt = [] }
             | _ -> if not (exec_x v i) then cur.(i) <- None);
            match cur.(i), cb v i "T", cb v i "PS", cb v i "TR", cfg v i 0x01 with
            | Some s, Some t, Some ps, Some tr, Some tc ->
              let first = v.P.row = s.e in
              let t_eff = if first then tr else t and ps_eff = if first then 0 else ps in
              let k = tc land 0xF and ts = bit tc 4 in
              let full = (1 lsl k) - 1 in
              let expire = if ts then (not first) && t = 0 else t_eff = 0 || (t_eff = 1 && ps_eff = full) in
              let wr = wcfg_to v i 0x01 in
              let r =
                if retire_x v i then begin
                  cur.(i) <- None;
                  if s.ok && expire && ca v i "TOUT" = Some 1 then f v s else []
                end
                else if stall_x v i then begin
                  let t', ps' =
                    if ts then ((if tick_d v i then t_eff - 1 else t_eff), ps_eff)
                    else if ps_eff = full then (t_eff - 1, 0)
                    else (t_eff, ps_eff + 1)
                  in
                  let ps' = if wr <> None && ps_clear then 0 else ps' in
                  if expire || ca v i "T" <> Some t' || ca v i "PS" <> Some ps' then s.ok <- false;
                  (match wr with
                   | Some x ->
                     s.writes <- s.writes @ [ (v.P.row, tc, x, tick_d v i, t') ];
                     s.alt <- s.alt @ [ (v.P.row, if ps_eff = (1 lsl (x land 0xF)) - 1 then t_eff - 1 else t_eff) ]
                   | None -> ());
                  []
                end
                else (cur.(i) <- None; [])
              in
              r
            | _ -> [])
         cores)

let kt x = x land 0xF
let tsb x = bit x 4

(* T-001: a host write in a stall row w > e that changes k_T, clock units before and after *)
(* fix 5 (review w4-n-pred3-review 2.11, ruling 80): and T after w by the old k_T (the reference's, checked against
   the view) differs from T by the new k_T, so the view shows that the old unit counted in w *)
let t001 ?ps_clear () =
  trk ?ps_clear
    (fun _ s ->
       hit
         (List.exists
            (fun (w, o, n, _, t1) ->
               w > s.e && kt o <> kt n && (not (tsb o)) && (not (tsb n)) && match List.assoc_opt w s.alt with Some t2 -> t2 <> t1 | None -> false)
            s.writes))
    ()

(* T-002: T_SRC 0 -> 1 in a stall row w > e *)
let t002 = trk (fun _ s -> hit (List.exists (fun (w, o, n, _, _) -> w > s.e && (not (tsb o)) && tsb n) s.writes))

(* T-003: T_SRC 1 -> 0 in a stall row w > e with units left (T(w+1) >= 1) *)
let t003 = trk (fun _ s -> hit (List.exists (fun (w, o, n, _, t1) -> w > s.e && tsb o && (not (tsb n)) && t1 >= 1) s.writes))

(* T-004: T_SRC 1 -> 0 in the row w whose delivered tick brings T to 0: the WAIT expires in w+1 *)
let t004 = trk (fun v s -> hit (List.exists (fun (w, o, n, td, t1) -> tsb o && (not (tsb n)) && td && t1 = 0 && v.P.row = w + 1) s.writes))

(* T-005: a T_CFG write in the issue row e (no special case) *)
let t005 = trk (fun _ s -> hit (List.exists (fun (w, o, n, _, _) -> w = s.e && o <> n) s.writes))

let preds : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } in
  [ s "T-001" (t001 ?ps_clear:None); s "T-002" t002; s "T-003" t003; s "T-004" t004; s "T-005" t005 ]

(* ---- stimuli: core0, T_CFG (and NCO_PER) written while HALTED, LDI TR,#n (302), DELAY = WAIT !ALWAYS,TR (issue e =
   303), NOP, PARK; START 300; host T_CFG writes in the WAIT's stall rows. NCO_PER 4.0: ticks in 304, 308, 312 ... ---- *)
let tws ~tr ~cfg ext = stim ~len:340 (prog 0 0 256 [ 0x9000 lor tr; 0x6520; 0x2500; 0x6500 ] @ seq 260 cfg @ [ (300, B.ctrl 0 1) ] @ ext)
let p4 = B.wcfg 0 0x02 0x0400

(* tw-a: k_T 2, TR 4; T_CFG 0 in 308 (PS_eff 1, k 2: PS 2 overridden to 0, T 3); k 0 from 309: T 2, 1; expiry 311 *)
let s_a = tws ~tr:4 ~cfg:[ B.wcfg 0 0x01 0x0002 ] [ (308, B.wcfg 0 0x01 0x0000) ]

(* tw-b: k_T 0, TR 5; T 4, 3 after 303, 304; T_CFG 0x10 (T_SRC 1) in 305 (clock unit: T 2); ticks 308 (T 1), 312
   (T 0); expiry 313 *)
let s_b = tws ~tr:5 ~cfg:[ p4; B.wcfg 0 0x01 0x0000 ] [ (305, B.wcfg 0 0x01 0x0010) ]

(* tw-c: T_SRC 1, TR 3; ticks 304 (T 2), 308 (T 1); T_CFG 0x02 (clock, k 2) in 309: PS 0 from 310, PS 1, 2, 3 after
   310-312, expiry 313 *)
let s_c = tws ~tr:3 ~cfg:[ p4; B.wcfg 0 0x01 0x0010 ] [ (309, B.wcfg 0 0x01 0x0002) ]

(* tw-d: T_SRC 1, TR 2; tick 304 (T 1); T_CFG 0 in 308, whose tick brings T to 0: expiry 309 *)
let s_d = tws ~tr:2 ~cfg:[ p4; B.wcfg 0 0x01 0x0010 ] [ (308, B.wcfg 0 0x01 0x0000) ]

(* tw-e: k_T 2, TR 4; T_CFG 0 in e = 303 (PS 1 overridden to 0, T 4); k 0: T 3, 2, 1 after 304-306; expiry 307 *)
let s_e = tws ~tr:4 ~cfg:[ B.wcfg 0 0x01 0x0002 ] [ (303, B.wcfg 0 0x01 0x0000) ]

(* fix 5 (2026-11-23; review docs/plans/w4-n-pred3-review/review.md 2.11, ruling 80): T-001 needs T after the write row
   w under the old k_T to differ from T under the new one (each by the reference, with PS_eff of w).
   tw-f: k_T 2, TR 4; T 4 / PS 1, 2, 3 after 303-305, T 3 / PS 0 after 306; T_CFG 0 in 307: PS_eff 0, the old unit
   (k 2: 0 <> 3) keeps T 3, the new one (k 0: 0 = 0) would give 2; PS cleared; k 0 from 308: T 2, 1 after 308, 309;
   expiry 310 (T_eff 1, PS_eff 0 = 2^0 - 1).
   tw-g (the review's situation): k_T 1, TR 4; T 4 / PS 1 after 303, T 3 / PS 0 after 304; T_CFG 0x0002 in 305: PS_eff
   0, the old unit (k 1: 0 <> 1) and the new one (k 2: 0 <> 3) both keep T 3, so 305 does not show which unit counted
   (the old reading counted it); k 2 from 306: T 2 after 309, T 1 after 313, expiry 317 *)
let s_f = tws ~tr:4 ~cfg:[ B.wcfg 0 0x01 0x0002 ] [ (307, B.wcfg 0 0x01 0x0000) ]
let s_g = tws ~tr:4 ~cfg:[ B.wcfg 0 0x01 0x0001 ] [ (305, B.wcfg 0 0x01 0x0002) ]

let expects : P.expect list =
  let f c = P.First (row c) in
  [ ex "tw-a" "T-001" "-" P.Never
    (* fix 5, corrected (was 311): review w4-n-pred3-review 2.11 / ruling 80, T after the write row w under the old k_T
       must differ from T under the new one (the reference of isa 7.8.3 with each k_T). In 308 of tw-a PS as held is 1
       (PS 1, 2, 3, 0, 1 after 303-307; the old T-001 hit of 311 in run r6c of docs/plans/w4-n-pred4, raw line 1082, shows that every
       row matched the reference): with k_T 2, PS_eff 1 <> 3 keeps T 3; with k_T 0, PS_eff 1 <> 0 keeps T 3 as well, so
       tw-a does not show which unit counted in 308 (the review read "T 2 under the new unit", which the reference text
       does not give for PS_eff 1). The case is in tw-f *);
    ex "tw-b" "T-002" "-" (f 313); ex "tw-c" "T-003" "-" (f 313); ex "tw-d" "T-004" "-" (f 309); ex "tw-e" "T-005" "-" (f 307);
    (* fix 5 (2026-11-23): tw-f and tw-g, written before the predicate was changed (tw-g red on the old one: T-001 first
       in 317; tw-f hits under both) *)
    ex "tw-f" "T-001" "-" (f 310); ex "tw-g" "T-001" "-" P.Never ]

let plants : P.plant list = [ { P.plant = "tw-no-ps-clear"; target = "T-001"; wrong = t001 ~ps_clear:false } ]

(* stated before the run (plan 定19): without the clear the reference wants PS 2 after the write row 308 of tw-a, the
   view has 0: the instance fails, no hit *)
let predict =
  [ pr "tw-no-ps-clear" "tw-f" "T-001" "-" (Some (row 310)) None
    (* fix 5, corrected (was tw-a, 311): with the fix-5 T-001 tw-a hits no more (its expectation is Never, see above);
       on tw-f the reference without the clear wants PS 1 after the write row 307, the view has 0: no hit *) ]

(* batch 3 (test first): Pv2.stub preds in the red run r3 (commit c8f00e6), the real predicates from then on *)
let batch : P.batch = { P.batch = "b16-tw"; preds; stims = [ ("tw-a", s_a); ("tw-b", s_b); ("tw-c", s_c); ("tw-d", s_d); ("tw-e", s_e); ("tw-f", s_f);
    ("tw-g", s_g) ]; expects; plants }
