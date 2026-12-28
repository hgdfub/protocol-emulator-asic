(* Batch b12-tick: SIM bins of area TICK (W4-N role 己, batch 2, 2026-11-22; contract tools/coverage/pred/README.md
   P.3-P.5): TICK-001 to 021, 025, 028, 032 to 036, 039 to 041 (31 predicates). Not in this batch (not done):
   TICK-022 to 024, 042 to 044 (OUTB / WAIT TICK loop tables), 026, 027 (clock recovery re-phase); TICK-038 (a FOLLOW
   correction) is unreachable in W4-W5 (plan 定3: FOLLOW_RTL 0, FOLLOW_EN reads 0; fix 3, review section 6); after 定3
   was lifted (W6-D2, 2026-12-02, ruling W6-25) it is OPEN with the note "FOLLOW 不进产品（裁定 93 (2)）" (W6 plan
   section 1.2: the product keeps FOLLOW_RTL 0, so FOLLOW_EN reads 0 and no FOLLOW correction exists there; model/bins.txt
   L216-L221: closed on the model alone; corrected in W6-D2 round 2 from "stays unreachable", review
   docs/plans/w6-d2-review/review.md section 2; docs/plans/w6-d2/README.md),
   029, 030 (65,536-cycle periods: long runs), 031, 037 (bank-1 requests across suppressed ticks). Written from isa
   7.3.1 (NCO cases: 1 restart, 2 halted freeze, 3 anchor, 4 correction, 5 normal: s = ACC + 256, a tick iff s >= p,
   ACC <- s - p or s), 3.5.7 (anchor: ACC <- p - H_e, TICKP 0, the tick of d suppressed), 3.8 (TICKP(c+1) = tick_d(c)
   OR (TICKP(c) AND NOT cons(c)); consumers: WAIT TICK met, OUTB, INB, INBC retiring) and 7.6 (restart: a write of
   NCO_PER_L / NCO_PER_H in any run state; tick 0, ACC 0, TICKP 0; ticks at t + ceil((k+1)P)), without the model's
   code. A running row: RUN as held is FETCH or RUN (the refetch cycle runs the NCO). P = p/256 with p clamped to
   >= 0x100, H_e = max(H, 0x100); ACC is in units of 1/256 cycle. An "m5 row" is a running row with no restart, no
   anchor, no per-core RESET and CLKREC_EN 0. *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv
open Pv2

let running v i = match run_b v i with Some 1 | Some 2 -> true | _ -> false
let clampp x = max x 0x100
let ceil256 x = (x + 255) / 256
let praw_after v i = match ca v i (cfgn 0x02), ca v i (cfgn 0x03) with Some l, Some h -> Some ((h lsl 16) lor l) | _ -> None
let m5 v i = running v i && (not (restart v i)) && (not (anchor v i)) && (not (reset_op v i)) && not (cfg_bit v i 0x06 0)
let case5 v i = match cb v i "ACC", nco_p v i, ca v i "ACC" with Some a, Some p, Some a' -> let s = a + 256 in a' = (if s >= p then s - p else s) | _ -> false

(* ---- the tick-interval tracker: per core, since the last restart (period pr as written), the running rows n, the
   ticks cnt, the intervals between consecutive tick rows with only running rows between, and cok: cnt = floor(256 n
   / p) in every running row (the tick count after a restart, isa 7.6) ---- *)
type nt = { mutable last : int option; mutable ivs : int list; pr : int option; mutable n : int; mutable cnt : int; mutable cok : bool }

let nt0 pr = { last = None; ivs = []; pr; n = 0; cnt = 0; cok = true }

let nt_step (t : nt array) (v : P.view) =
  if v.P.rst then Array.iteri (fun i _ -> t.(i) <- nt0 None) t;
  List.map
    (fun i ->
       let s = t.(i) in
       if restart v i then (t.(i) <- nt0 (praw_after v i); false)
       else if anchor v i || reset_op v i then (t.(i) <- nt0 None; false)
       else if not (running v i) then (s.last <- None; false)
       else begin
         s.n <- s.n + 1;
         let tk = tick v i in
         if tk then begin
           s.cnt <- s.cnt + 1;
           (match s.last with Some l -> s.ivs <- (v.P.row - l) :: s.ivs | None -> ());
           s.last <- Some v.P.row
         end;
         (match s.pr with Some p -> if s.cnt <> s.n * 256 / clampp p then s.cok <- false | None -> ());
         tk
       end)
    cores

let nt_pred f () =
  let t = Array.init 3 (fun _ -> nt0 None) in
  fun v ->
    let tks = nt_step t v in
    uniq (List.concat (List.mapi (fun i tk -> if tk then f t.(i) else []) tks))

let tick001 = nt_pred (fun s -> match s.pr, s.ivs with Some 0, 1 :: _ -> [ "0x000000" ] | Some 0xFF, 1 :: _ -> [ "0x0000FF" ] | _ -> [])
let tick039 = nt_pred (fun s -> match s.pr, s.ivs with Some 0x100, 1 :: _ -> P.one | _ -> [])

(* [iv] 4; 3 is the plant *)
let tick002 ~iv = nt_pred (fun s -> match s.pr, s.ivs with Some 0x400, x :: _ when x = iv -> P.one | _ -> [])

let tick003 =
  nt_pred (fun s ->
      match s.pr with
      | Some p when (p = 0x10AB || p = 0x2155) && s.cok && List.mem (p / 256) s.ivs && List.mem ((p / 256) + 1) s.ivs -> [ sp "0x%06X" p ]
      | _ -> [])

let tick040 =
  nt_pred (fun s -> match s.pr with Some p when List.mem p [ 0x101; 0x180; 0x1FF ] && s.cok && List.mem 1 s.ivs && List.mem 2 s.ivs -> [ sp "0x%06X" p ] | _ -> [])

(* ---- restarts ---- *)
let rsrc v i =
  if wcfg_to v i 0x02 <> None then Some (true, "L")
  else if wcfg_to v i 0x03 <> None then Some (true, "H")
  else match cfgw_ret v i with Some (0x02, _) -> Some (false, "L") | Some (0x03, _) -> Some (false, "H") | _ -> None

let restart_eff v i = (not (tick v i)) && ca v i "ACC" = Some 0 && ca v i "TICKP" = Some 0

(* TICK-004 ([host] true: labels L, H) and TICK-005 ([host] false: L, H, "consecutive" = a CFGW restart in t-1 and
   in t): a restart in a running row t with its effect (no tick, ACC 0, TICKP 0 after); hit at the first tick event
   after t, in t + ceil(P) with P as written (only running rows between, no other restart or anchor) *)
let rst_pred ~host () =
  let pend = per_core None and prevc = per_core false in
  fun v ->
    on_rst v pend None;
    on_rst v prevc false;
    uniq
      (List.concat_map
         (fun i ->
            let r =
              match pend.(i) with
              | Some (t0, lab, p) ->
                if restart v i || anchor v i || reset_op v i || not (running v i) then (pend.(i) <- None; [])
                else if tick v i then (pend.(i) <- None; if v.P.row = t0 + ceil256 p then [ lab ] else [])
                else []
              | None -> []
            in
            let src = rsrc v i in
            (match src with
             (* fix 3 (review 3.22): a host restart (TICK-004) must fall in a row whose case-5 tick it discards (raw tick
                as held, ACC <> 0 before), so that "tick of cycle t discarded" and "ACC = 0" are shown *)
             | Some (h, lab)
               when h = host && running v i && restart_eff v i && ((not host) || (raw_tick v i && cb v i "ACC" <> Some 0)) ->
               let lab = if (not host) && prevc.(i) then "consecutive" else lab in
               pend.(i) <- Option.map (fun p -> (v.P.row, lab, clampp p)) (praw_after v i)
             | _ -> ());
            prevc.(i) <- (match src with Some (false, _) -> true | _ -> false);
            r)
         cores)

let held_write v i =
  (match wcfg v with Some (u, a, d) when u = i && (a = 2 || a = 3) -> cfg v i a = Some (d land (if a = 2 then 0xFFFF else 0xFF)) | _ -> false)
  || (match cfgw_ret v i with Some (a, x) when a = 2 || a = 3 -> cfg v i a = Some (x land (if a = 2 then 0xFFFF else 0xFF)) | _ -> false)

let nz v i = cb v i "ACC" <> Some 0 || cb v i "TICKP" <> Some 0
let tick006 () v = hit (any (fun i -> held_write v i && restart_eff v i && nz v i))

let tick007 () v =
  hit (any (fun i -> halted_b v i && (wcfg_to v i 0x02 <> None || wcfg_to v i 0x03 <> None) && nz v i && ca v i "ACC" = Some 0 && ca v i "TICKP" = Some 0))

(* TICK-008: "preserve": a halted row (no restart, no RESET) with ACC or TICKP nonzero keeps both; "shift": the first
   tick after a halt of m >= 1 rows falls in the running row j = ceil((p - a0)/256) counted from the last tick before
   the halt (a0 = ACC after that tick): the halt shifts it by m *)
let tick008 () =
  let st = per_core None in
  fun v ->
    on_rst v st None;
    uniq
      (List.concat_map
         (fun i ->
            let pres =
              if halted_b v i && (not (restart v i)) && (not (reset_op v i)) && nz v i && ca v i "ACC" = cb v i "ACC" && ca v i "TICKP" = cb v i "TICKP"
              then [ "preserve" ] else []
            in
            let sh =
              if restart v i || anchor v i || reset_op v i then (st.(i) <- None; [])
              else if running v i then begin
                let r =
                  match st.(i) with
                  | Some (a0, p0, j, m) when tick v i -> if m >= 1 && j + 1 = ceil256 (p0 - a0) then [ "shift" ] else []
                  | Some (a0, p0, j, m) -> st.(i) <- Some (a0, p0, j + 1, m); []
                  | None -> []
                in
                if tick v i then st.(i) <- (match ca v i "ACC", nco_p v i with Some a, Some p -> Some (a, p, 0, 0) | _ -> None);
                r
              end
              else begin
                (match st.(i) with Some (a0, p0, j, m) -> st.(i) <- Some (a0, p0, j, m + 1) | None -> ());
                []
              end
            in
            pres @ sh)
         cores)

(* TICK-009: from an accepted STEP, the NCO of the core simulated by case 5 over its running rows (refetch and
   instruction) and frozen otherwise; hit in the first halted row after them when ACC equals the simulation *)
let tick009 () =
  let sim = per_core None in
  fun v ->
    on_rst v sim None;
    uniq
      (List.concat_map
         (fun i ->
            let r =
              match sim.(i) with
              | Some (a, n) ->
                if restart v i || anchor v i then (sim.(i) <- None; [])
                else if running v i then (
                  match nco_p v i with
                  | Some p -> let s = a + 256 in sim.(i) <- Some ((if s >= p then s - p else s), n + 1); []
                  | None -> sim.(i) <- None; [])
                else (sim.(i) <- None; if n >= 1 && cb v i "ACC" = Some a then P.one else [])
              | None -> []
            in
            if step_ok v i then sim.(i) <- Option.map (fun a -> (a, 0)) (cb v i "ACC");
            r)
         cores)

(* ---- anchors (Pv2.anchor: an anchoring WAIT met in a row; H and P as held in d) ---- *)
let anc v i = anchor v i && running v i && not (restart v i)

(* TICK-010, TICK-041: an anchor in d with H (as held) of the label, and a tick event in d+1. [clamp] (TICK-010, fix 3,
   review 3.23): also ACC = P - 1.0 after d, the clamped H_e = 1.0 of the bin *)
let anc_next ?(clamp = false) lab_of () =
  let pend = per_core None in
  fun v ->
    on_rst v pend None;
    uniq
      (List.concat_map
         (fun i ->
            let r = match pend.(i) with Some (d, l) -> pend.(i) <- None; if v.P.row = d + 1 && tick v i then [ l ] else [] | None -> [] in
            (* fix 4 (review 3.25, ruling 69): the clamp check for TICK-041 too, as ACC = p - max(H, 1.0) after d *)
            (if anc v i && ((not clamp) || match nco_p v i, nco_h_raw v i, ca v i "ACC" with Some p, Some h, Some a -> a = p - max h 0x100 | _ -> false) then
               match nco_h_raw v i with Some h -> pend.(i) <- Option.map (fun l -> (v.P.row, l)) (lab_of h) | None -> ());
            r)
         cores)

(* fix 4 (2026-11-22, ruling 69): both with the clamp check (TICK-010 was at its batch-2 predicate for the red run r1
   of the unclamped-model plants below) *)
let tick010 = anc_next ~clamp:true (fun h -> if h = 0 then Some "0" else if h < 0x100 then Some "lt1" else None)
let tick041 = anc_next ~clamp:true (fun h -> if h = 0x100 then Some "0x000100" else if h = 0xFF then Some "0x0000FF" else None)

(* TICK-011: an anchor with H > P: ACC = p - h (negative) after d, tick 0 in d + ceil(H) *)
let tick011 () =
  let pend = per_core None in
  fun v ->
    on_rst v pend None;
    uniq
      (List.concat_map
         (fun i ->
            let r =
              match pend.(i) with
              | Some (d, h) when tick v i -> pend.(i) <- None; if v.P.row = d + ceil256 h then P.one else []
              | Some _ when restart v i || anchor v i || not (running v i) -> pend.(i) <- None; []
              | _ -> []
            in
            (if anc v i then
               match nco_p v i, nco_h v i, ca v i "ACC" with
               | Some p, Some h, Some a when h > p && a = p - h -> pend.(i) <- Some (v.P.row, h)
               | _ -> ());
            r)
         cores)

(* TICK-012: an anchor with fractional H and fractional P; ticks k = 0, 1, 2 in d + ceil(H_e + kP) and no tick
   between; hit at k = 2 *)
let tick012 () =
  let st = per_core None in
  fun v ->
    on_rst v st None;
    uniq
      (List.concat_map
         (fun i ->
            let r =
              match st.(i) with
              | Some _ when restart v i || anchor v i || not (running v i) -> st.(i) <- None; []
              | Some (d, h, p, k) when tick v i ->
                if v.P.row = d + ceil256 (h + (k * p)) then (if k = 2 then (st.(i) <- None; P.one) else (st.(i) <- Some (d, h, p, k + 1); []))
                else (st.(i) <- None; [])
              | _ -> []
            in
            (if anc v i then
               match nco_p v i, nco_h v i with
               | Some p, Some h when p land 0xFF <> 0 && h land 0xFF <> 0 -> st.(i) <- Some (v.P.row, h, p, 0)
               | _ -> ());
            r)
         cores)

let tick013 () v = hit (any (fun i -> anc v i && raw_tick v i && (not (tick v i)) && cb v i "TICKP" = Some 1 && ca v i "TICKP" = Some 0))

let tick014 () v =
  hit
    (any (fun i ->
         anc v i
         && (wcfg_to v i 0x04 <> None || wcfg_to v i 0x05 <> None)
         && (ca v i (cfgn 0x04) <> cb v i (cfgn 0x04) || ca v i (cfgn 0x05) <> cb v i (cfgn 0x05))
         && (match nco_p v i, nco_h v i, ca v i "ACC" with Some p, Some h, Some a -> a = p - h | _ -> false)))

let tick025 () v =
  hit (any (fun i -> anchor v i && restart v i && ca v i "ACC" = Some 0 && (match nco_p v i, nco_h v i with Some p, Some h -> p - h <> 0 | _ -> false)))

let tick028 () v =
  hit
    (any (fun i ->
         reset_op v i && nz v i && ca v i "ACC" = Some 0 && ca v i "TICKP" = Some 0
         && List.for_all (fun a -> ca v i (cfgn a) = cb v i (cfgn a)) [ 0x02; 0x03; 0x04; 0x05 ]))

(* ---- TICKP (isa 3.8) ---- *)
let cons v i =
  retire_x v i
  && (match wret v i with
      | Some w -> is_outb w || is_inb w || is_inbc w || (is_wait w && cidx w = 0 && (not (bit w 13)) && cb v i "TICKP" = Some 1)
      | None -> false)

let m5row ~tp ~tk ~cs ~res () v =
  hit (any (fun i -> m5 v i && cb v i "TICKP" = Some tp && tick_d v i = tk && (match cs with None -> true | Some c -> cons v i = c) && ca v i "TICKP" = Some res))

let cls021 w = if is_outb w then Some "OUTB" else if is_inb w then Some "INB" else if is_inbc w then Some "INBC" else None

(* [stall_after] is the TICKP after a counted stall row: 1 (a stalled OUTB, INB or INBC does not consume, isa 3.8 T-3);
   0 only in the plant tick021-stall-consumes (fix 6, ruling 88).
   fix 7 (2026-11-23; rulings 69 Y5, 89 (c), 90; docs/plans/w4-n-pred6-review/review.md 3.2): a "-1" or "-stall" row
   must have no delivered tick. With tick_d(c) = 1, TICKP(c+1) = 1 whether or not anything consumed (isa 3.8.1; m5
   table rows 1 1 0 and 1 1 1), so such a row shows neither "consumes" nor "consumes nothing". [y5_ret] (the "-1"
   condition) and [y5_stall] (the "-stall" condition) are true in the predicate, false one at a time only in the plants
   tick021-y5-ret-dropped and tick021-y5-stall-dropped (the fix-6 conditions). The "-0" labels keep tick rows: with
   TICKP(c) = 0 nothing can be consumed in any row, and a tick row is where a consumer that wrongly took the tick of
   its own cycle would show (TICKP(c+1) 0 instead of 1, m5 consequence 2); ruling 89 (c) names "-1" and "-stall" only.
   Anchor, restart and per-core RESET rows are not m5 rows, so all labels already exclude them. *)
let tick021_w ~y5_ret ~y5_stall ~stall_after () v =
  uniq
    (List.concat_map
       (fun i ->
          match word_x v i with
          | Some w when m5 v i -> (
              match cls021 w with
              | Some c ->
                let tk = if tick_d v i then 1 else 0 in
                if retire_x v i then (
                  match cb v i "TICKP" with
                  | Some 1 when ((not y5_ret) || tk = 0) && ca v i "TICKP" = Some tk -> [ c ^ "-1" ]
                  | Some 0 when ca v i "TICKP" = Some tk -> [ c ^ "-0" ]
                  | _ -> [])
                else if stall_x v i && ((not y5_stall) || tk = 0) && cb v i "TICKP" = Some 1 && ca v i "TICKP" = Some stall_after then
                  [ c ^ "-stall" ]
                else []
              | None -> [])
          | _ -> [])
       cores)

let tick021 () v = tick021_w ~y5_ret:true ~y5_stall:true ~stall_after:1 () v

let c032 =
  [ ("PULL", is_pull); ("PUSH", is_push); ("ASSERT", is_assert); ("OUTCRC", is_outcrc); ("SETV", is_setv); ("SETD", is_setd); ("SETX", is_setx);
    ("EXT", is_ext); ("MOV", is_mov); ("CTL", is_ctl); ("CFGW", fun w -> is_cfgw w && w land 0x3F <> 2 && w land 0x3F <> 3); ("JMP", is_jmp);
    ("DJNZ", is_djnz); ("EVTS", is_evts); ("EVTC", is_evtc); ("EVTW", is_evtw); ("LDI", is_ldi); ("ALU", is_alu);
    ("WAIT", fun w -> is_wait w && cidx w <> 0); ("INIT", is_init) ]

let tick032 () v =
  uniq
    (List.concat_map
       (fun i ->
          match wret v i with
          (* fix 3 (review Y5, 3.24): not in a row with a delivered tick, whose TICKP(c+1) = 1 would come from the tick *)
          | Some w when m5 v i && (not (tick_d v i)) && cb v i "TICKP" = Some 1 && ca v i "TICKP" = Some 1 -> List.filter_map (fun (l, f) -> if f w then Some l else None) c032
          | _ -> [])
       cores)

let wt v i = match wret v i with Some w when is_wait w && cidx w = 0 && not (bit w 13) -> Some w | _ -> None
(* TICK-033 (m = 01) and TICK-034 (m = 10): a WAIT TICK retiring with TICKP 1 (so on its met path) and TICKP(c+1) =
   tick_d(c). fix 7 (2026-11-23; rulings 69 Y5, 89 (c), 90): only in a row whose TICKP(c+1) shows the consumption
   ([shows]): no delivered tick (TICKP(c+1) = 1 either way), no anchor (the WAIT's own a = 1, isa 4.3) and no NCO
   restart (a host NCO_PER_L / NCO_PER_H write in c), each of which gives TICKP(c+1) = 0 either way (isa 3.8.1).
   [keep] is "" in the predicate; in the plants tick03x-tick-rows, -anchor-rows, -restart-rows it names the one row
   kind counted again (that fix-6 condition). Per-core RESET rows are left out by wret (retire_x). *)
let shows ~keep v i =
  (keep = "tick" || not (tick_d v i)) && (keep = "anchor" || not (anchor v i)) && (keep = "restart" || not (restart v i))

let tick03x ~m ~keep () v =
  hit (any (fun i -> match wt v i with Some w -> wait_m w = m && shows ~keep v i && cb v i "TICKP" = Some 1 && ca v i "TICKP" = Some (if tick_d v i then 1 else 0) | None -> false))

let tick033 () v = tick03x ~m:1 ~keep:"" () v
let tick034 () v = tick03x ~m:2 ~keep:"" () v

let tick035 () v =
  hit
    (any (fun i ->
         match wt v i with
         | Some w -> wait_m w = 1 && (not (tsrc v i)) && (match cb v i "TR" with Some t -> t >= 1 | None -> false) && cb v i "TICKP" = Some 0 && tick_d v i && ca v i "TICKP" = Some 1
         | None -> false))

let tick036 () v =
  uniq
    (List.concat_map
       (fun i ->
          if running v i && (not (restart v i)) && (not (anchor v i)) && (not (reset_op v i)) && case5 v i then
            sel [ ("H_L", cfg_written v i 0x04); ("H_H", cfg_written v i 0x05); ("NCO_CTL", cfg_written v i 0x06) ]
          else [])
       cores)

let ls l = P.Labels l

let preds : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } in
  let l id c f = { P.id; cases = ls c; make = f } in
  [ l "TICK-001" [ "0x000000"; "0x0000FF" ] tick001; s "TICK-002" (tick002 ~iv:4);
    l "TICK-003" [ "0x0010AB"; "0x002155" ] tick003;
    l "TICK-004" [ "L"; "H" ] (rst_pred ~host:true);
    l "TICK-005" [ "L"; "H"; "consecutive" ] (rst_pred ~host:false);
    s "TICK-006" tick006; s "TICK-007" tick007;
    l "TICK-008" [ "preserve"; "shift" ] tick008; s "TICK-009" tick009;
    l "TICK-010" [ "0"; "lt1" ] tick010; s "TICK-011" tick011; s "TICK-012" tick012; s "TICK-013" tick013; s "TICK-014" tick014;
    s "TICK-015" (m5row ~tp:0 ~tk:false ~cs:None ~res:0); s "TICK-016" (m5row ~tp:0 ~tk:true ~cs:(Some true) ~res:1);
    s "TICK-017" (m5row ~tp:1 ~tk:false ~cs:(Some false) ~res:1); s "TICK-018" (m5row ~tp:1 ~tk:false ~cs:(Some true) ~res:0);
    s "TICK-019" (m5row ~tp:1 ~tk:true ~cs:(Some false) ~res:1); s "TICK-020" (m5row ~tp:1 ~tk:true ~cs:(Some true) ~res:1);
    l "TICK-021" [ "OUTB-1"; "INB-1"; "INBC-1"; "OUTB-0"; "INB-0"; "INBC-0"; "OUTB-stall"; "INB-stall"; "INBC-stall" ] tick021;
    s "TICK-025" tick025; s "TICK-028" tick028;
    l "TICK-032" (List.map fst c032) tick032;
    s "TICK-033" tick033; s "TICK-034" tick034; s "TICK-035" tick035;
    l "TICK-036" [ "H_L"; "H_H"; "NCO_CTL" ] tick036;
    s "TICK-039" tick039;
    l "TICK-040" [ "0x000101"; "0x000180"; "0x0001FF" ] tick040;
    l "TICK-041" [ "0x000100"; "0x0000FF" ] tick041 ]

let inr c a b = c >= a && c <= b
let b2i b = if b then 1 else 0

(* ---- stimulus tick-a (Pv.row c = c + 3) ----
   core0 (NCO_PER 4.0 written while HALTED in 346; START s0 = 360: refetch +1, PC k at +2+k up to PC 42; ticks every 4
   running cycles from +4), PC: 0, 1 NOP; 2 OUTB vp1 (+4: TICKP 0, tick, consumer); 3 NOP (+5); 4 OUTB (+6: TICKP 1,
   consumes); 5-13 NOP (+12: TICKP 1, tick, no consumer); 14 OUTB (+16: TICKP 1, tick, consumer); 15, 16 INB vp1 (+17
   TICKP 1, +18 TICKP 0); 17 INBC ALWAYS (+19, TICKP 0); 18 NOP; 19 INBC ALWAYS (+21, TICKP 1); 20-22 NOP; TICKP 1
   from +25 to +44 under: 23 LDI TR,#3; 24 ADD X,#1; 25 MOV Y,X; 26 NOP; 27 SETV vp2=0; 28 SETD vp3=0; 29 SETD vp2=0 (corrected after g5: masks 0 are illegal); 30 EVTS
   EV0; 31 EVTW EV0; 32 EVTC EV0; 33 EXT X,1; 34 CTL 0x01; 35 CFGW CRC_POLY,X; 36 DJNZ (X 1: not taken); 37 OUTCRC 1;
   38 PULL OSR (one host word); 39 PUSH ISR; 40 ASSERT ALWAYS; 41 WAIT P0 (V bit 0 high in +40..+50); 42 INIT (no-op
   outside SHADOW); 43 WAIT TICK,TR (+45, met at issue: the met path skips the slot, isa 3.5, NA = n2); 44 NOP
   (skipped); 45 WAIT TICK,TR (e +46, TICKP 0, D 3: expiry +48 with the tick of +48, timeout, NA n1); 46 WAIT
   TICK,POLL (+49, TICKP 1: met, NA n2); 47 NOP (skipped); 48 JMP ALWAYS,51 (+50); 49, 50 NOP (not run); 51-66 NOP
   (+51..+66; host H_L, H_H, NCO_CTL writes in +53, +54, +55; host NCO_PER_L 0x400 (the held value) in +57: ticks
   +61; host NCO_PER_H 0 in +63: tick +67); 67 LDI X,#0x400; 68 LDI Y,#0; 69 CFGW NCO_PER_L,X (+69: tick +73); 70-74
   NOP; 75 CFGW NCO_PER_H,Y (+75: tick +79); 76-79 NOP; 80 CFGW NCO_PER_L,X (+80); 81 CFGW NCO_PER_H,Y (+81:
   consecutive, tick +85); 82 NOP; 83 PARK (+83); host STOP +90 (ticks +85, +89; ACC 256, TICKP 1 held), START +100:
   refetch +101, tick +103 (4 running rows after the tick of +89: +90, +101, +102, +103); STOP +108; host NCO_PER_L in
   +112 (HALTED, ACC and TICKP 1 cleared); START +115: tick +119; per-core RESET +121; STEP +125: refetch +126, PC 0
   NOP +127, HALTED +128; host SHIFT_CTL 0x0400 (AUTOPULL, NOSTALL 0) in +129, WREG PC 84 (+131), START +132: 84 CTL
   CLR_OSR (+134; tick +134: TICKP 1 in +135); 85 OUTB vp1 with OSR_CNT 0 and the TX FIFO empty stalls from +135.
   core1 (NCO_PER 4.0; START t1 = 500), PC: 0 WAIT EV0,ANC; 1 EVTC EV0; 2 JMP ALWAYS,0. Host WEVT EV0 in +4, +14, +24,
   +34, +44, +60, +70, +80, +94: anchors d = +5, +15, +25, +35, +45, +61, +71, +81, +95 with H (host NCO_H_L) 0, 0x80
   (+10), 0x100 (+20), 0xFF (+30), 0x800 (+40: H > P, tick 0 at d+8 = +53), 0x400 (+56; d = +61 is a tick cycle,
   TICKP 1), 0x200 written in d = +71 (not used: ACC 0 after), restart NCO_PER_L in d = +81 (ACC 0), NCO_PER_L 0x280
   (+90) and H 0x180 (+91): d = +95, ticks +97, +99, +102.
   core2 (NCO_PER_L 0x10AB written while HALTED; START u2 = 380), PC 0 PARK: ticks at u2 + 17, 34, 51, 67 (intervals
   17, 17, 16: hit 447); NCO_PER_L 0x2155 in 480: ticks 514, 547, 580, 614 (33, 33, 34: hit 614); NCO_PER_L 0 in 620
   (ticks 621, 622), 0xFF in 630 (632), 0x100 in 640 (642), 0x180 in 650 (652, 653, 655), 0x101 in 660 (the first
   interval 2 at 660 + 259 = 919), 0x1FF in 920 (the first interval 1 at 920 + 511 = 1431). *)
let s0 = 360
let t1 = 500
let u2 = 380

let prog_t0 =
  [ 0x2500; 0x2500; 0xC420; 0x2500; 0xC420 ] @ List.init 9 (fun _ -> 0x2500)
  @ [ 0xC420; 0xC520; 0xC520; 0x4580; 0x2500; 0x4580; 0x2500; 0x2500; 0x2500 ]
  @ [ 0x9003; 0xA001; 0xCF08; 0x2500; 0xC840; 0xC980; 0xC940; 0xCC01; 0xC701; 0xCD01; 0xCE00; 0xD101; 0xD009; 0xC025; 0xD200; 0xC600; 0xC680;
      0x45C0; 0x4900; 0xD300; 0x4020; 0x2500; 0x4020; 0x4040; 0x2500; 0x0533; 0x2500 ]
  @ List.init 17 (fun _ -> 0x2500)
  @ [ 0x8400; 0x8800; 0xD002 ] @ List.init 5 (fun _ -> 0x2500) @ [ 0xD043 ] @ List.init 4 (fun _ -> 0x2500)
  @ [ 0xD002; 0xD043; 0x2500; 0x6500; 0xD108; 0xC420 ]

let s_a =
  stim ~len:1460 ~vs:(fun c -> b2i (inr (c - s0) 40 50))
    (prog 0 0 256 prog_t0
     @ prog 1 0 342 [ 0x5810; 0xCD01; 0x0500 ]
     @ prog 2 0 345 [ 0x6500 ]
     @ [ (346, B.wcfg 0 0x02 0x0400); (347, B.wcfg 1 0x02 0x0400); (348, B.wcfg 2 0x02 0x10AB); (349, B.push 0 0x1234); (s0, B.ctrl 0 1) ]
     @ List.map (fun (o, op) -> (s0 + o, op))
         [ (53, B.wcfg 0 0x04 0x0080); (54, B.wcfg 0 0x05 0); (55, B.wcfg 0 0x06 0); (57, B.wcfg 0 0x02 0x0400); (63, B.wcfg 0 0x03 0); (90, B.ctrl 0 2);
           (100, B.ctrl 0 1); (108, B.ctrl 0 2); (112, B.wcfg 0 0x02 0x0400); (115, B.ctrl 0 1); (121, B.ctrl 0 4); (125, B.ctrl 0 3); (129, B.wcfg 0 0x00 0x0400); (131, B.wreg 0 3 84);
           (132, B.ctrl 0 1) ]
     @ List.map (fun (o, op) -> (t1 + o, op))
         ([ (0, B.ctrl 1 1) ]
          @ List.map (fun o -> (o, B.wevt ~set:1 ~clr:0)) [ 4; 14; 24; 34; 44; 60; 70; 80; 94 ]
          @ [ (10, B.wcfg 1 0x04 0x0080); (20, B.wcfg 1 0x04 0x0100); (30, B.wcfg 1 0x04 0x00FF); (40, B.wcfg 1 0x04 0x0800); (56, B.wcfg 1 0x04 0x0400);
              (71, B.wcfg 1 0x04 0x0200); (81, B.wcfg 1 0x02 0x0400); (90, B.wcfg 1 0x02 0x0280); (91, B.wcfg 1 0x04 0x0180) ])
     @ [ (u2, B.ctrl 2 1); (480, B.wcfg 2 0x02 0x2155); (620, B.wcfg 2 0x02 0); (630, B.wcfg 2 0x02 0xFF); (640, B.wcfg 2 0x02 0x100);
         (650, B.wcfg 2 0x02 0x180); (660, B.wcfg 2 0x02 0x101); (920, B.wcfg 2 0x02 0x1FF) ])

(* ---- stimulus tick-c (fix 3, 2026-11-22; review 3.22, 3.24) ----
   core0 (NCO_PER 4.0 written while HALTED; PC 0 PARK; START 280: ticks in 284, 288, ...): host NCO_PER_L 0x0400 in 288,
   a cycle whose case-5 tick the restart discards (ACC 768 before): ticks again in 292 (TICK-004 L); host NCO_PER_H 0
   in 296 (ACC 768 before): ticks again in 300 (TICK-004 H).
   core1 (NCO_PER 4.0, one host word in its TX FIFO; START 320: ticks in 324, 328, 332, delivered (no direction);
   TICKP 1 from 325, nothing consumes it): PC 0-2 NOP; 3 EVTS EV0 (325); 4 CTL CLR_UNDERRUN (326); 5 PULL OSR (327); 6
   NOP (328, a tick row); 7 INIT (329); 8 SETX vp0=1 (330); 9 SETD vp0=0 (331); 10 NOP (332, a tick row); 11 EVTC EV0
   (333); 12 PARK: TICK-032 in rows without a delivered tick. *)
let tc0 = 280
let tc1 = 320

let s_c =
  stim ~len:360
    (prog 0 0 256 [ 0x6500 ]
     @ prog 1 0 257 [ 0x2500; 0x2500; 0x2500; 0xCC01; 0xD101; 0xC600; 0x2500; 0xD300; 0xCA11; 0xC910; 0x2500; 0xCD01; 0x6500 ]
     @ [ (270, B.wcfg 0 0x02 0x0400); (271, B.wcfg 1 0x02 0x0400); (272, B.push 1 0x1234); (tc0, B.ctrl 0 1); (tc0 + 8, B.wcfg 0 0x02 0x0400);
         (tc0 + 16, B.wcfg 0 0x03 0); (tc1, B.ctrl 1 1) ])

(* ---- stimulus tick-d (fix 6, 2026-11-23, ruling 88: TICK-021 "INBC-stall", 8/9 in the run set without it) ----
   core0: PC 0-7 PUSH X (0xC6A0), 8 INBC ALWAYS (0x4580); core1: PC 0-7 PUSH X, 8 INB vp0 (0xC500). Both: SHIFT_CTL
   0x0810 (ISR_THR 1, AUTOPUSH 1, NOSTALL 0: every insert triggers an autopush) and NCO_PER 4.0, written while HALTED.
   START core0 300: refetch 301, the eight PUSHes 302-309 fill the RX FIFO (FIFO_DEPTH 8; no host POP), ticks in 304,
   308, 312, ... (TICKP 1 from 305; a PUSH does not consume); the INBC issued in 310 inserts and its autopush meets
   the full FIFO: it stalls from 310 on (isa 4.4), and a stalled INBC does not consume (isa 3.8 T-3): TICKP 1 before
   and after 310 (no tick in 310). core1 the same 20 cycles later: START 320, INB stalls from 330. *)
let s_d =
  stim ~len:340
    (prog 0 0 256 (List.init 8 (fun _ -> 0xC6A0) @ [ 0x4580 ])
     @ prog 1 0 265 (List.init 8 (fun _ -> 0xC6A0) @ [ 0xC500 ])
     @ [ (274, B.wcfg 0 0x00 0x0810); (275, B.wcfg 1 0x00 0x0810); (276, B.wcfg 0 0x02 0x0400); (277, B.wcfg 1 0x02 0x0400);
         (300, B.ctrl 0 1); (320, B.ctrl 1 1) ])

(* ---- fix 7 (2026-11-23; rulings 69 Y5, 89 (c), 90): consumers in rows where TICKP(c+1) does not show consumption.
   isa 3.8.1: TICKP(c+1) = tick_d(c) OR (TICKP(c) AND NOT cons(c)), so with a delivered tick in c TICKP(c+1) = 1 whether
   or not anything consumed (m5 table rows 1 1 0 and 1 1 1), and an anchor or an NCO restart in c gives TICKP(c+1) = 0
   whatever was consumed. Written before the predicates were changed: their Never expectations are WRONG on the
   fix-6 predicates (the red run).
   tick-e: role 庚's stimulus sketch (docs/plans/w4-n-pred6-review/review.md, section 3.2, concrete situation 2):
   core0 NCO_PER 4.0 written while HALTED, START 300: refetch 301, ten NOPs 302-311, INB vp0 (0xC500) in 312, PARK.
   Ticks in 304, 308, 312 (as in tick-d); TICKP 1 from 305 (NOPs consume nothing), so the INB retires in a tick row
   with TICKP 1 before: TICKP 1 after whether or not it consumed. TICK-020 (m5: TICKP 1, tick, consumer -> 1) in 312
   shows that 312 is such a row. *)
let s_e = stim ~len:330 (prog 0 0 256 (List.init 10 (fun _ -> 0x2500) @ [ 0xC500; 0x6500 ]) @ [ (270, B.wcfg 0 0x02 0x0400); (300, B.ctrl 0 1) ])

(* tick-f: NCO_PER 1.0 (NCO_PER_L 0x0100, written while HALTED; p = 0x100: s = ACC + 256 >= p in every running row, so
   every running row from the refetch on has a delivered tick, as TICK-039) on all three cores, so every consumer and
   every stall row below is a tick row with TICKP 1 before.
   core0 (SHIFT_CTL 0: AUTOPULL 0, AUTOPUSH 0, no stall; START 300, refetch 301): PC 0, 1 NOP (302, 303); 2 OUTB vp1
   (304); 3 INB vp1 (305); 4 INBC ALWAYS (306); 5 LDI TR,#3 (307); 6 WAIT TICK,TR (308: TICKP 1, met at issue, the met
   path skips the slot, isa 4.3); 7 NOP (skipped); 8 WAIT TICK,POLL (309: met); 9 NOP (skipped); 10 PARK (310 on).
   TICK-020 first in 304 (the first consumer).
   core1 (SHIFT_CTL 0x0810: ISR_THR 1, AUTOPUSH 1, NOSTALL 0, as tick-d; START 320, refetch 321): PC 0-7 PUSH X fill
   the RX FIFO in 322-329; 8 INBC ALWAYS in 330 inserts, its autopush meets the full FIFO: it stalls from 330 on
   (isa 4.4; no host POP).
   core2 (SHIFT_CTL 0x0810; START 340, refetch 341): PC 0-7 PUSH X in 342-349; 8 INB vp0 stalls from 350 on. *)
let s_f =
  stim ~len:370
    (prog 0 0 256 [ 0x2500; 0x2500; 0xC420; 0xC520; 0x4580; 0x9003; 0x4020; 0x2500; 0x4040; 0x2500; 0x6500 ]
     @ prog 1 0 267 (List.init 8 (fun _ -> 0xC6A0) @ [ 0x4580 ])
     @ prog 2 0 276 (List.init 8 (fun _ -> 0xC6A0) @ [ 0xC500 ])
     @ [ (285, B.wcfg 0 0x02 0x0100); (286, B.wcfg 1 0x00 0x0810); (287, B.wcfg 1 0x02 0x0100); (288, B.wcfg 2 0x00 0x0810);
         (289, B.wcfg 2 0x02 0x0100); (300, B.ctrl 0 1); (320, B.ctrl 1 1); (340, B.ctrl 2 1) ])

(* tick-g: core0 SHIFT_CTL 0x0400 (AUTOPULL 1, NOSTALL 0) and NCO_PER 1.0, written while HALTED; START 300: refetch 301,
   PC 0, 1 NOP (302, 303), 2 CTL CLR_OSR (0xD108, 304: OSR_CNT 0 from 305), 3 OUTB vp1 in 305 with OSR_CNT 0 and the
   TX FIFO empty: it stalls from 305 on (isa 2.12: no tick consumption), every stall row a tick row with TICKP 1. *)
let s_g =
  stim ~len:330
    (prog 0 0 256 [ 0x2500; 0x2500; 0xD108; 0xC420 ] @ [ (270, B.wcfg 0 0x00 0x0400); (271, B.wcfg 0 0x02 0x0100); (300, B.ctrl 0 1) ])

(* tick-h: WAIT TICK met with TICKP 1 in rows with no delivered tick, but with an anchor or an NCO restart.
   core0 (NCO_PER 4.0 and NCO_H 1.0 (NCO_H_L 0x0100) written while HALTED; START 300, refetch 301, ticks in 304, 308,
   ... as tick-e): PC 0-3 NOP (302-305; TICKP 1 from 305); 4 LDI TR,#3 (306); 5 WAIT TICK,TR,ANC (0x4030) in 307: met
   at issue (TICKP 1), anchor d = 307 (isa 3.5.7: TICKP(308) = 0, ACC <- p - H_e = 768, tick 0 at d + ceil(H_e) = 308;
   ACC 512 before 307, so no tick due in 307); 6 NOP (skipped); 7 NOP (308: tick, TICKP 1 in 309); 8 WAIT TICK,POLL,ANC
   (0x4050) in 309: met, anchor d = 309 (no tick due: ACC 0 before 309); 9 NOP (skipped); 10 PARK. TICK-041
   "0x000100" (anchor with H 0x000100, tick in d+1) first in 308.
   core1 (NCO_PER 4.0 written while HALTED; START 320, refetch 321, ticks in 324, 328, ...): PC 0-2 NOP (322-324); 3 LDI
   TR,#3 (325); 4 WAIT TICK,TR in 326: met (TICKP 1 from 325), and the host writes NCO_PER_L 0x0400 to core1 in 326:
   an NCO restart in 326 (isa 7.6: TICKP(327) = 0, ACC 0; ticks again in 330, 334, ...; ACC 256 before 326, no tick due);
   5 NOP (skipped); 6-10 NOP (327-331; tick in 330, TICKP 1 in 331); 11 WAIT TICK,POLL in 332: met, and the host
   NCO_PER_L 0x0400 again in 332 (a restart; no tick due: ACC 256 before 332); 12 NOP (skipped); 13 PARK. TICK-006 (a
   restart writing the held value, with its effect) first in 326. *)
let s_h =
  stim ~len:350
    (prog 0 0 256 [ 0x2500; 0x2500; 0x2500; 0x2500; 0x9003; 0x4030; 0x2500; 0x2500; 0x4050; 0x2500; 0x6500 ]
     @ prog 1 0 267 [ 0x2500; 0x2500; 0x2500; 0x9003; 0x4020; 0x2500; 0x2500; 0x2500; 0x2500; 0x2500; 0x2500; 0x4040; 0x2500; 0x6500 ]
     @ [ (281, B.wcfg 0 0x02 0x0400); (282, B.wcfg 0 0x04 0x0100); (283, B.wcfg 1 0x02 0x0400); (300, B.ctrl 0 1); (320, B.ctrl 1 1);
         (326, B.wcfg 1 0x02 0x0400); (332, B.wcfg 1 0x02 0x0400) ])

let expects : P.expect list =
  let a = ex "tick-a" in
  let f c = P.First (row c) in
  let o k = f (s0 + k) and t k = f (t1 + k) in
  [ a "TICK-001" "0x000000" (f 622); a "TICK-001" "0x0000FF" (f 632); a "TICK-002" "-" (o 8);
    a "TICK-003" "0x0010AB" (f 447); a "TICK-003" "0x002155" (f 614);
    a "TICK-004" "L" (f 922) (* fix 3, corrected after run r2 (step B had Never): core2's host NCO_PER_L 0x1FF in 922 - 2 = 920 restarts in a due row: P = 0x101 since 660 gives ACC 256 - j after 661 + j, ACC 0 after 917, 256 after 918, 255 after 919, so in 920 ACC = 255 <> 0 and s = 511 >= 257 (a case-5 tick due); tick 0 in 920 + ceil(0x1FF / 256) = 922 *);
    a "TICK-004" "H" P.Never (* fix 3, corrected (were o 61, o 67): review 3.22, the write must fall in a cycle whose case-5 tick it discards, with ACC <> 0 before; at +57 ACC is 0 and at +63 ACC is 256, no tick due *); a "TICK-005" "L" (o 73); a "TICK-005" "H" (o 79); a "TICK-005" "consecutive" (o 85);
    a "TICK-006" "-" (o 57); a "TICK-007" "-" (o 112); a "TICK-008" "preserve" (o 91); a "TICK-008" "shift" (o 103); a "TICK-009" "-" (o 128);
    a "TICK-010" "0" (t 6); a "TICK-010" "lt1" (t 16); a "TICK-011" "-" (t 53); a "TICK-012" "-" (t 102); a "TICK-013" "-" (t 61); a "TICK-014" "-" (t 71);
    a "TICK-015" "-" (o 1); a "TICK-016" "-" (o 4); a "TICK-017" "-" (o 5); a "TICK-018" "-" (o 6); a "TICK-019" "-" (o 12); a "TICK-020" "-" (o 16);
    a "TICK-021" "OUTB-0" (o 4); a "TICK-021" "OUTB-1" (o 6); a "TICK-021" "INB-1" (o 17); a "TICK-021" "INB-0" (o 18); a "TICK-021" "INBC-0" (o 19);
    a "TICK-021" "INBC-1" (o 21); a "TICK-021" "OUTB-stall" (o 135);
    a "TICK-025" "-" (t 81); a "TICK-028" "-" (o 121);
    a "TICK-032" "JMP" (o 5); a "TICK-032" "LDI" (o 25); a "TICK-032" "ALU" (o 26); a "TICK-032" "MOV" (o 27); a "TICK-032" "SETV" (o 29);
    a "TICK-032" "EVTS" P.Never (* fix 3, corrected (was o 32): review Y5 / 3.24, rows with a delivered tick are excluded; +32, +36, +40, +44 are tick rows *); a "TICK-032" "EVTW" (o 33); a "TICK-032" "EXT" (o 35); a "TICK-032" "CTL" P.Never; a "TICK-032" "CFGW" (o 37);
    a "TICK-032" "DJNZ" (o 38); a "TICK-032" "OUTCRC" (o 39); a "TICK-032" "PULL" P.Never; a "TICK-032" "PUSH" (o 41); a "TICK-032" "ASSERT" (o 42);
    a "TICK-032" "WAIT" (o 43); a "TICK-032" "INIT" P.Never;
    a "TICK-033" "-" (o 45); a "TICK-034" "-" (o 49); a "TICK-035" "-" (o 48);
    a "TICK-036" "H_L" (o 53); a "TICK-036" "H_H" (o 54); a "TICK-036" "NCO_CTL" (o 55);
    a "TICK-039" "-" (f 642); a "TICK-040" "0x000180" (f 655); a "TICK-040" "0x000101" (f 919); a "TICK-040" "0x0001FF" (f 1431);
    a "TICK-041" "0x000100" (t 26); a "TICK-041" "0x0000FF" (t 36) ]
  (* fix 3 (2026-11-22): tick-c, written before the predicates were changed (also green on the old ones; the red
     evidence is the corrected tick-a expectations) *)
  @ (let c = ex "tick-c" in
     [ c "TICK-004" "L" (f 292); c "TICK-004" "H" (f 300); c "TICK-032" "EVTS" (f 325); c "TICK-032" "CTL" (f 326); c "TICK-032" "PULL" (f 327);
       c "TICK-032" "INIT" (f 329); c "TICK-032" "SETX" (f 330); c "TICK-032" "SETD" (f 331); c "TICK-032" "EVTC" (f 333) ])
  (* fix 6 (2026-11-23, ruling 88): tick-d, written before the plant tick021-stall-consumes (a stalled INBC or INB
     counted only when it consumes TICKP; its prediction below) *)
  @ (let d = ex "tick-d" in [ d "TICK-021" "INBC-stall" (f 310); d "TICK-021" "INB-stall" (f 330) ])
  (* fix 7 (2026-11-23, rulings 69 Y5, 89 (c), 90): written before the predicates were changed. Each Never is a case
     whose only rows sit where TICKP(c+1) does not show consumption (a delivered tick, an anchor, an NCO restart); on
     the fix-6 predicates they are WRONG (first rows stated in docs/plans/w4-n-pred7/STATUS.txt). The First lines show
     that the rows are what the stimulus comments say. *)
  @ (let e = ex "tick-e" in [ e "TICK-021" "INB-1" P.Never; e "TICK-020" "-" (f 312) ])
  @ (let g = ex "tick-f" in
     [ g "TICK-021" "OUTB-1" P.Never; g "TICK-021" "INB-1" P.Never; g "TICK-021" "INBC-1" P.Never; g "TICK-021" "INBC-stall" P.Never;
       g "TICK-021" "INB-stall" P.Never; g "TICK-033" "-" P.Never; g "TICK-034" "-" P.Never; g "TICK-020" "-" (f 304) ])
  @ [ ex "tick-g" "TICK-021" "OUTB-stall" P.Never ]
  @ (let h = ex "tick-h" in [ h "TICK-033" "-" P.Never; h "TICK-034" "-" P.Never; h "TICK-041" "0x000100" (f 308); h "TICK-006" "-" (f 326) ])

(* fix 4 (2026-11-22; ruling 69, review 3.23, 3.25): the unclamped model as a plant. No stimulus can make the model
   anchor without the clamp, so the stated bad implementation is the model's view with ACC after every anchor row
   replaced by p - H (H as held, unclamped) instead of p - max(H, 1.0); the bin's predicate evaluated on that view must
   lose its hits ("0" and "lt1" of TICK-010, "0x0000FF" of TICK-041; "0x000100" is the same under both) *)
let unclamped (v : P.view) =
  let ov =
    List.filter_map
      (fun i -> if anc v i then (match nco_p v i, nco_h_raw v i with Some p, Some h -> Some (cn i "ACC", p - h) | _ -> None) else None)
      cores
  in
  if ov = [] then v
  else { v with P.get_after = (fun n -> match List.assoc_opt n ov with Some x -> Some (Modelrun_model.Model.V x) | None -> v.P.get_after n) }

let on_unclamped mk () = let f = mk () in fun v -> f (unclamped v)

let plants : P.plant list =
  [ { P.plant = "tick002-interval-3"; target = "TICK-002"; wrong = tick002 ~iv:3 };
    { P.plant = "tick010-unclamped-model"; target = "TICK-010"; wrong = on_unclamped tick010 };
    { P.plant = "tick041-unclamped-model"; target = "TICK-041"; wrong = on_unclamped tick041 };
    (* fix 6 (ruling 88): the stall condition "consumes nothing" (TICKP 1 after) replaced by TICKP 0 after *)
    { P.plant = "tick021-stall-consumes"; target = "TICK-021"; wrong = tick021_w ~y5_ret:true ~y5_stall:true ~stall_after:0 };
    (* fix 7 (rulings 69 Y5, 89 (c), 90): each plant puts back one condition of the fix-6 predicates (tick rows for
       TICK-021 "-1", tick rows for "-stall"; tick, anchor or restart rows for TICK-033 and TICK-034) *)
    { P.plant = "tick021-y5-ret-dropped"; target = "TICK-021"; wrong = tick021_w ~y5_ret:false ~y5_stall:true ~stall_after:1 };
    { P.plant = "tick021-y5-stall-dropped"; target = "TICK-021"; wrong = tick021_w ~y5_ret:true ~y5_stall:false ~stall_after:1 };
    { P.plant = "tick033-tick-rows"; target = "TICK-033"; wrong = tick03x ~m:1 ~keep:"tick" };
    { P.plant = "tick033-anchor-rows"; target = "TICK-033"; wrong = tick03x ~m:1 ~keep:"anchor" };
    { P.plant = "tick033-restart-rows"; target = "TICK-033"; wrong = tick03x ~m:1 ~keep:"restart" };
    { P.plant = "tick034-tick-rows"; target = "TICK-034"; wrong = tick03x ~m:2 ~keep:"tick" };
    { P.plant = "tick034-anchor-rows"; target = "TICK-034"; wrong = tick03x ~m:2 ~keep:"anchor" };
    { P.plant = "tick034-restart-rows"; target = "TICK-034"; wrong = tick03x ~m:2 ~keep:"restart" } ]

(* stated before the run (plan 定19): with P = 4 no interval of 3 occurs *)
let predict =
  [ pr "tick002-interval-3" "tick-a" "TICK-002" "-" (Some (row (s0 + 8))) None;
    (* fix 4, stated before the run (plan 定19): on the unclamped view the anchors of t1 + 5 (H 0) and t1 + 15 (H 0x80)
       have ACC p - H <> p - 1.0, and that of t1 + 35 (H 0xFF) p - 0xFF <> p - 0x100: no hit of these cases *)
    pr "tick010-unclamped-model" "tick-a" "TICK-010" "0" (Some (row (t1 + 6))) None;
    pr "tick010-unclamped-model" "tick-a" "TICK-010" "lt1" (Some (row (t1 + 16))) None;
    pr "tick041-unclamped-model" "tick-a" "TICK-041" "0x0000FF" (Some (row (t1 + 36))) None;
    (* fix 6, stated before the run: the stalled INBC of tick-d keeps TICKP 1 in every stall row (no consumer), so the
       plant never counts it *)
    pr "tick021-stall-consumes" "tick-d" "TICK-021" "INBC-stall" (Some (row 310)) None;
    (* fix 7, stated before the run (docs/plans/w4-n-pred7/STATUS.txt): the fix-6 predicates (each plant one condition
       of them) count the rows of the new Never cases; the right predicate never does *)
    pr "tick021-y5-ret-dropped" "tick-e" "TICK-021" "INB-1" None (Some (row 312));
    pr "tick021-y5-ret-dropped" "tick-f" "TICK-021" "OUTB-1" None (Some (row 304));
    pr "tick021-y5-ret-dropped" "tick-f" "TICK-021" "INB-1" None (Some (row 305));
    pr "tick021-y5-ret-dropped" "tick-f" "TICK-021" "INBC-1" None (Some (row 306));
    pr "tick021-y5-stall-dropped" "tick-f" "TICK-021" "INBC-stall" None (Some (row 330));
    pr "tick021-y5-stall-dropped" "tick-f" "TICK-021" "INB-stall" None (Some (row 350));
    pr "tick021-y5-stall-dropped" "tick-g" "TICK-021" "OUTB-stall" None (Some (row 305));
    pr "tick033-tick-rows" "tick-f" "TICK-033" "-" None (Some (row 308));
    pr "tick033-anchor-rows" "tick-h" "TICK-033" "-" None (Some (row 307));
    pr "tick033-restart-rows" "tick-h" "TICK-033" "-" None (Some (row 326));
    pr "tick034-tick-rows" "tick-f" "TICK-034" "-" None (Some (row 309));
    pr "tick034-anchor-rows" "tick-h" "TICK-034" "-" None (Some (row 309));
    pr "tick034-restart-rows" "tick-h" "TICK-034" "-" None (Some (row 332)) ]

let batch : P.batch =
  { P.batch = "b12-tick"; preds;
    stims = [ ("tick-a", s_a); ("tick-c", s_c); ("tick-d", s_d); ("tick-e", s_e); ("tick-f", s_f); ("tick-g", s_g); ("tick-h", s_h) ];
    expects; plants }
