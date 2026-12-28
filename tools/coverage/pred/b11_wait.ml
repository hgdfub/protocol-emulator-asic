(* Batch b11-wait: SIM bins of area WAIT (W4-N role 己, batch 2, 2026-11-22; contract tools/coverage/pred/README.md
   P.3-P.5): WAIT-001 to 013, 015 to 021, 023 to 025, 028 to 038 (34 predicates). Not in this batch (not done):
   WAIT-014 (engine-owned stuff and CRC ticks inside a tick-unit WAIT), WAIT-022 (EDGE/CHG across a VPIN_IN switch),
   WAIT-026 (J/K/SE0 anchor with pin skew), WAIT-027 (flag anchors). Written from isa 3.5 (WAIT timing), 3.5.7
   (anchor), 7.3.1 (NCO cases), 7.8 (T) and the WAIT encoding 01iccccc0mmaoooo (isa 4.3), without the model's code.
   An instance of a WAIT is tracked from its issue row e (TR(e), k_T(e), T_SRC(e) as held there) to its retire row;
   the rows are the view rows. Met = the condition XOR i in the row (Pv.cval); the met path writes PC = n2 (m <> 00)
   and TOUT 0, the timeout path PC = n1 and TOUT 1 (isa 3.5.3-3.5.5). Readings: WAIT-004 "T loaded" is checked as T
   unchanged, as isa 3.5.3 says for a WAIT that retires in its issue cycle (for main); "no anchor" (WAIT-029) is the
   case-5 NCO update with TICKP not cleared; the anchor effect is TICKP 0 after, no delivered tick in d, ACC = p - H_e
   after (isa 3.5.7, 7.3.1 case 3). W6-D1 (role 己, 2026-12-01): WAIT-004 checks T and PS unchanged (its frozen text
   since batch W4-2, W6 ruling W6-3); WAIT-017 and WAIT-018 'tick' count only rows whose TICKP(c+1) shows the
   consumption, as TICK-033/034 since fix 7 (W4 ruling 91 (d)). *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv
open Pv2

type inst = {
  e : int;
  w : int;
  tr : int;
  kt : int;
  ts : bool;
  ps : int;  (* PS as held in row e (fix 3, WAIT-007) *)
  prevk : string option;  (* the TR writer (LDI, MOV, PULL) retiring in row e-1 *)
  ab : bool;  (* issued again at the PC of a timeout WAIT that a STOP abandoned *)
  mutable dt : int;  (* delivered ticks in rows e .. now *)
  mutable xrow : int option;  (* the row of the TR-th delivered tick *)
  mutable trw : bool;  (* a host WREG TR in a stall row *)
  mutable supp : bool;  (* an NCO restart in a running stall row with a case-5 tick *)
}

type trk = { cur : inst option array; lastk : string option array; aban : int option array; mutable fin : (int * inst) list }

let tr_writer v i =
  match wret v i with
  | Some w when is_ldi w && fld w 12 11 = 2 -> Some "LDI"
  | Some w when is_mov w && fld w 5 3 = 4 -> Some "MOV"
  | Some w when is_pull w && fld w 6 5 = 3 -> Some "PULL"
  | _ -> None

let new_trk () = { cur = Array.make 3 None; lastk = Array.make 3 None; aban = Array.make 3 None; fin = [] }

let step t (v : P.view) =
  if v.P.rst then (Array.fill t.cur 0 3 None; Array.fill t.lastk 0 3 None; Array.fill t.aban 0 3 None);
  t.fin <- [];
  List.iter
    (fun i ->
       (match word_x v i with
        | Some w when issue_x v i && is_wait w ->
          let pc = cb v i "PC" in
          let ab = match t.aban.(i), pc with Some p, Some q -> p = q | _ -> false in
          t.aban.(i) <- None;
          t.cur.(i) <-
            Some
              { e = v.P.row; w; tr = Option.value ~default:0 (cb v i "TR"); kt = Option.value ~default:0 (k_t v i); ts = tsrc v i;
                ps = Option.value ~default:0 (cb v i "PS"); prevk = t.lastk.(i); ab; dt = 0; xrow = None; trw = false; supp = false }
        | _ -> if not (exec_x v i) then t.cur.(i) <- None);
       (match t.cur.(i) with
        | Some s ->
          if tick_d v i then (s.dt <- s.dt + 1; if s.dt = s.tr && s.xrow = None then s.xrow <- Some v.P.row);
          if v.P.row > s.e && (match wreg v with Some (u, 2, _) -> u = i | _ -> false) then s.trw <- true;
          (* fix 4 (review 3.18, ruling 69): only while the count is not complete (fewer than TR ticks counted) *)
          if v.P.row > s.e && s.dt < s.tr && restart v i && raw_tick v i && not (halted_b v i) then s.supp <- true;
          if retire_x v i then (t.fin <- (i, s) :: t.fin; t.cur.(i) <- None)
          else if stop_op v i then begin
            if wait_m s.w = 1 && s.tr >= 1 then t.aban.(i) <- cb v i "PC";
            t.cur.(i) <- None
          end
        | None -> ());
       t.lastk.(i) <- tr_writer v i)
    cores

let on_fin g () =
  let t = new_trk () in
  fun v ->
    step t v;
    uniq (List.concat_map (fun (i, s) -> g v i s) t.fin)

let dur s = s.tr * (1 lsl s.kt)
let met_at v i s = cval v i s.w = Some true
let na_is v i f = match f v i, ca v i "PC" with Some a, Some b -> a = b | _ -> false
let path_ok v i ~met = if met then na_is v i n2 && ca v i "TOUT" = Some 0 else na_is v i n1 && ca v i "TOUT" = Some 1
let same v i l = List.for_all (fun n -> ca v i n = cb v i n) l

let anchor_eff v i =
  ca v i "TICKP" = Some 0 && (not (tick_d v i))
  && (match nco_p v i, nco_h v i, ca v i "ACC" with Some p, Some h, Some a -> a = p - h | _ -> false)

let no_anchor v i =
  (not (restart v i))
  && ca v i "TICKP" = (if tick_d v i then Some 1 else cb v i "TICKP")
  && (match cb v i "ACC", nco_p v i, ca v i "ACC" with Some a, Some p, Some a' -> let s = a + 256 in a' = (if s >= p then s - p else s) | _ -> false)

let edge_k w = ((w land 0xF) lsr 2) land 3
let edge_l w = ((w land 0xF) lsr 1) land 1

let w001 = on_fin (fun v i s -> hit (s.e = v.P.row && wait_m s.w = 0 && na_is v i n1 && ca v i "TOUT" = cb v i "TOUT"))
let w002 = on_fin (fun v _ s -> hit (v.P.row > s.e && wait_m s.w = 0))

let w003 () v =
  hit
    (any (fun i ->
         stop_op v i && stall_x v i
         && (match word_x v i with Some w -> is_wait w && wait_m w = 0 && cidx w = 5 && bit w 13 | None -> false)
         && ca v i "PC" = cb v i "PC" && ca v i "RUN" = Some 0))

(* WAIT-004 (W6-D1, 2026-12-01; frozen text of batch W4-2, W6 ruling W6-3): "T and PS unchanged" (isa 7.8.2: a WAIT
   that retires in its issue cycle writes neither); [regs] is [T; PS], the plant wait004-ps-unchecked has the W4 [T] *)
let w004x ~regs = on_fin (fun v i s -> hit (s.e = v.P.row && wait_m s.w = 1 && s.tr >= 1 && met_at v i s && path_ok v i ~met:true && same v i regs))
let w004 = w004x ~regs:[ "T"; "PS" ]

let w005 =
  on_fin (fun v i s ->
      (* fix 4 (review 3.16, ruling 69): TOUT 1 before, so that TOUT <- 0 is shown *)
      hit
        (v.P.row > s.e && wait_m s.w = 1 && s.tr >= 1 && (not s.ts) && met_at v i s && v.P.row < s.e + dur s - 1 && path_ok v i ~met:true
         && cb v i "TOUT" = Some 1))

let clock_timeout v i s = wait_m s.w = 1 && (not s.ts) && s.tr >= 1 && (not (met_at v i s)) && v.P.row = s.e + dur s - 1 && path_ok v i ~met:false

(* [late] (plant): the expiry one cycle late, e+D *)
let w006 ~late =
  on_fin (fun v i s ->
      if s.kt = 0 && s.tr <= 3 && (if late then wait_m s.w = 1 && (not s.ts) && s.tr >= 1 && v.P.row = s.e + s.tr else clock_timeout v i s)
      then [ sp "TR%d" s.tr ] else [])

(* WAIT-007 (fix 3, review 3.17): PS <> 0 as held at issue, so that "prescaler restarted at issue" is shown: a design
   that kept PS would time out before e + D - 1 *)
let w007 = on_fin (fun v i s -> if List.mem s.kt [ 1; 4; 7 ] && s.ps <> 0 && clock_timeout v i s then [ sp "k%d" s.kt ] else [])

let w008 =
  on_fin (fun v i s ->
      hit
        (wait_m s.w = 1 && s.tr >= 1 && v.P.row > s.e && met_at v i s && path_ok v i ~met:true
         && (if s.ts then s.xrow = Some (v.P.row - 1) else v.P.row = s.e + dur s - 1)))

let tr0 ~ts =
  on_fin (fun v i s ->
      if s.e = v.P.row && wait_m s.w = 1 && s.tr = 0 && s.ts = ts && same v i [ "T"; "PS" ] then
        let m = met_at v i s in
        if path_ok v i ~met:m then [ (if m then "met" else "unmet") ] else []
      else [])

let w010 = on_fin (fun v i s -> hit (s.e = v.P.row && wait_m s.w = 2 && met_at v i s && path_ok v i ~met:true && same v i [ "T"; "TR"; "PS" ]))
let w011 = on_fin (fun v i s -> hit (s.e = v.P.row && wait_m s.w = 2 && (not (met_at v i s)) && path_ok v i ~met:false))

(* WAIT-012: the row after a timeout-path retire (m = 01 or 10, NA = n1) issues the slot: a JMP retiring in that row
   (1 cycle), or a WAIT *)
let w012 () =
  let t = new_trk () and prev = per_core false in
  fun v ->
    on_rst v prev false;
    step t v;
    let r =
      List.concat_map
        (fun i ->
           if prev.(i) && issue_x v i then
             (match word_x v i with
              | Some w when is_jmp w && retire_x v i -> [ "jmp" ]
              | Some w when is_wait w -> [ "wait" ]
              | _ -> [])
           else [])
        cores
    in
    Array.fill prev 0 3 false;
    List.iter (fun (i, s) -> if (wait_m s.w = 1 || wait_m s.w = 2) && (not (met_at v i s)) && na_is v i n1 then prev.(i) <- true) t.fin;
    uniq r

let tick_timeout v i s = wait_m s.w = 1 && s.ts && s.tr >= 1 && (not (met_at v i s)) && s.xrow = Some (v.P.row - 1) && path_ok v i ~met:false
let w013 = on_fin (fun v i s -> hit (s.tr = 1 && s.xrow = Some s.e && v.P.row = s.e + 1 && tick_timeout v i s))
let w015 = on_fin (fun v i s -> hit (s.supp && tick_timeout v i s))

let w016 =
  on_fin (fun v i s ->
      if wait_m s.w = 1 && s.ts && s.tr >= 1 && v.P.row > s.e && met_at v i s && path_ok v i ~met:true then
        (match s.xrow with None -> [ "before" ] | Some x when x = v.P.row - 1 -> [ "x+1" ] | Some _ -> [])
      else [])

(* W6-D1 (2026-12-01; W4 ruling 91 (d), done as TICK-033/034 in fix 7): isa 7.4.1 gives TICKP(c+1) = 0 after a
   restart or an anchor in c and TICKP(c+1) = 1 after a delivered tick in c, whether or not c consumed; such a row
   shows neither "kept" nor "consumed". [shows ~keep] is the row with no delivered tick, no anchor (the retiring WAIT's
   own a = 1, isa 3.5.7) and no NCO restart (a write of NCO_PER_L / NCO_PER_H in c, isa 7.6); [keep] is "" in the
   predicates and names the one row kind counted again in the plants wait017-*-rows and wait018-*-rows. *)
let shows ~keep v i =
  (keep = "tick" || not (tick_d v i)) && (keep = "anchor" || not (anchor v i)) && (keep = "restart" || not (restart v i))

(* WAIT-017: "kept" in the tick-unit timeout row with TICKP 1 after (not consumed); then the first consumer of that
   pending tick (WAIT TICK, OUTB) retiring with TICKP 1 before and 0 after (or 1 by a new delivered tick). W6-D1: both
   only in a row that [shows]; a "kept" that does not show sets no pending consumer. W6-D1 round 2 (review row
   WAIT-017, low note 2; isa 6418-6422: INB and INBC retiring are TICKP consumers too): an INB or INBC retiring
   while the tick is pending is its first consumer, so it ends the pending state with no label ([inb]; false in the
   round-1 predicate, which left it armed for a later OUTB); [outb] false (plant) drops the OUTB label *)
let w017_inb = true

let w017y ~inb ~outb ~keep () =
  let t = new_trk () and pend = per_core false in
  fun v ->
    on_rst v pend false;
    step t v;
    let r =
      List.concat_map
        (fun i ->
           if pend.(i) && cb v i "TICKP" = Some 0 then pend.(i) <- false;
           if pend.(i) && retire_x v i then begin
             let lab =
               match wret v i with
               | Some w when is_wait w && cidx w = 0 && (not (bit w 13)) && wait_m w = 0 -> Some "wait-tick"
               | Some w when is_outb w -> Some "outb"
               | Some w when inb && (is_inb w || is_inbc w) -> Some ""
               | _ -> None
             in
             match lab with
             | Some l ->
               pend.(i) <- false;
               if l <> "" && (outb || l <> "outb") && shows ~keep v i && ca v i "TICKP" = Some (if tick_d v i then 1 else 0) then [ l ]
               else []
             | None -> []
           end
           else [])
        cores
    in
    let k = List.concat_map (fun (i, s) -> if tick_timeout v i s && shows ~keep v i && ca v i "TICKP" = Some 1 then (pend.(i) <- true; [ "kept" ]) else []) t.fin in
    uniq (r @ k)

let w017x ~keep () = w017y ~inb:w017_inb ~outb:true ~keep ()
let w017 () = w017x ~keep:"" ()

let w018x ~keep =
  on_fin (fun v i s ->
      if cidx s.w = 0 && wait_m s.w = 0 then begin
        if not (bit s.w 13) then (if cb v i "TICKP" = Some 1 && (not (tick_d v i)) && shows ~keep v i && ca v i "TICKP" = Some 0 then [ "tick" ] else [])
        (* fix 4 (review 3.19, ruling 69): "not-tick" needs the WAIT to have stalled (waited for TICKP 0) *)
        else if v.P.row > s.e && cb v i "TICKP" = Some 0 && ca v i "TICKP" = Some (if tick_d v i then 1 else 0) then [ "not-tick" ]
        else []
      end
      else [])

let w018 = w018x ~keep:""

(* [swap] (plant): RISE and FALL exchanged *)
let w019 ~swap =
  on_fin (fun v i s ->
      if cidx s.w = 3 && (not (bit s.w 13)) && met_at v i s then begin
        let rise = (edge_l s.w = 1) <> swap in
        sp "%s-%d" (if rise then "rise" else "fall") (edge_k s.w) :: (if s.e = v.P.row then [ "at-issue" ] else [])
      end
      else [])

(* fix 4 (review 3.20, ruling 69): the level was reached by an edge of that vpin (rise for RISE, fall for FALL) that
   was visible after the last WAIT reading the vpin's edge detector (EDGE k, CHG with bit k) and before this issue: the
   edge is per core and vpin recorded in rows in which the core executes no such WAIT, and forgotten in every row in
   which it does (that WAIT saw it) *)
let reads_k w k = is_wait w && ((cidx w = 3 && edge_k w = k) || (cidx w = 4 && bit (w land 0xF) k))

let w020 () =
  let seen = Array.init 3 (fun _ -> Array.make 4 (false, false)) in
  fun v ->
    if v.P.rst then Array.iter (fun a -> Array.fill a 0 4 (false, false)) seen;
    let r =
      any (fun i ->
          issue_x v i
          && (match word_x v i with
              | Some w when is_wait w && cidx w = 3 && not (bit w 13) ->
                let k = edge_k w and l = edge_l w in
                vin v i k = Some l && vin_prev v i k = Some l && (if l = 1 then fst seen.(i).(k) else snd seen.(i).(k))
              | _ -> false))
    in
    List.iter
      (fun i ->
         List.iter
           (fun k ->
              let busy = match word_x v i with Some w -> reads_k w k | None -> false in
              if busy then seen.(i).(k) <- (false, false)
              else
                match vin v i k, vin_prev v i k with
                | Some 1, Some 0 -> seen.(i).(k) <- (true, snd seen.(i).(k))
                | Some 0, Some 1 -> seen.(i).(k) <- (fst seen.(i).(k), true)
                | _ -> ())
           [ 0; 1; 2; 3 ])
      cores;
    hit r

let popc m = List.length (List.filter (bit m) [ 0; 1; 2; 3 ])

let w021 () =
  let t = new_trk () in
  fun v ->
    step t v;
    let a =
      List.concat_map
        (fun (i, s) ->
           if cidx s.w = 4 && (not (bit s.w 13)) && met_at v i s then
             (match popc (s.w land 0xF) with 1 -> [ "single" ] | 4 -> [ "all" ] | 0 -> [] | _ -> [ "multi" ])
           else [])
        t.fin
    in
    let b =
      List.concat_map
        (fun i ->
           if stall_x v i && not (retire_x v i) then
             (match word_x v i with
              | Some w when is_wait w && cidx w = 4 && not (bit w 13) ->
                let m = w land 0xF in
                if List.exists (fun k -> (not (bit m k)) && vin v i k <> vin_prev v i k) [ 0; 1; 2; 3 ] then [ "unmasked" ] else []
              | _ -> [])
           else [])
        cores
    in
    uniq (a @ b)

let w023 = on_fin (fun v i s -> if (cidx s.w = 3 || cidx s.w = 4) && bit s.w 13 && met_at v i s then [ (if cidx s.w = 3 then "edge" else "chg") ] else [])

let w024 =
  on_fin (fun v i s -> if cidx s.w >= 9 && cidx s.w <= 12 && bit s.w 4 && met_at v i s && anchor_eff v i then [ (if s.e = v.P.row then "issue" else "detect") ] else [])

let w025 =
  on_fin (fun v i s ->
      if (cidx s.w = 3 || cidx s.w = 4) && (not (bit s.w 13)) && bit s.w 4 && met_at v i s && v.P.row > s.e && anchor_eff v i then
        [ (if cidx s.w = 3 then "edge" else "chg") ]
      else [])

let w028 = on_fin (fun v i s -> hit (s.e = v.P.row && cidx s.w = 5 && (not (bit s.w 13)) && wait_m s.w = 0 && bit s.w 4 && anchor_eff v i))

let w029 =
  on_fin (fun v i s ->
      if not (bit s.w 4) then []
      else
        match wait_m s.w, met_at v i s with
        | 1, true when s.tr >= 1 -> if anchor_eff v i then [ "m01-met" ] else []
        | 2, true -> if anchor_eff v i then [ "m10-met" ] else []
        | 1, false when s.tr >= 1 -> if no_anchor v i then [ "m01-timeout" ] else []
        | 2, false -> if no_anchor v i then [ "m10-unmet" ] else []
        | _ -> [])

let w030 = on_fin (fun v i s -> hit (wait_m s.w = 0 && cb v i "TOUT" = Some 1 && ca v i "TOUT" = Some 1))

let w031 =
  on_fin (fun v i s ->
      if s.e = v.P.row && wait_m s.w = 2 && (not (bit s.w 13)) && (cidx s.w = 1 || cidx s.w = 2) then begin
        let n = if cidx s.w = 1 then "TXF.COUNT" else "RXF.COUNT" in
        match cb v i n with
        | Some c ->
          let st = if c = 0 then "empty" else if c = depth v then "full" else "partial" in
          if path_ok v i ~met:(met_at v i s) then [ sp "%s-%s" (if cidx s.w = 1 then "TXNE" else "RXNF") st ] else []
        | None -> []
      end
      else [])

let w032 = on_fin (fun v i s -> hit (s.ab && clock_timeout v i s))

let w033 =
  on_fin (fun v i s ->
      if clock_timeout v i s then (match s.prevk with Some k -> [ k ] | None -> []) @ (if s.trw then [ "during" ] else []) else [])

let w034 =
  on_fin (fun v i s ->
      if cidx s.w = 5 && bit s.w 13 && wait_m s.w = 1 && (not s.ts) && v.P.row - s.e + 1 = max 1 (dur s) && path_ok v i ~met:false then
        [ (if s.tr = 0 then "TR0" else if s.tr = 1 then "TR1" else "TRn") ]
      else [])

let w035_labels =
  List.concat_map
    (fun idx ->
       List.concat_map
         (fun i ->
            List.filter_map
              (fun m -> if idx = 5 && ((i = 0 && not m) || (i = 1 && m)) then None else Some (sp "c%d-i%d-%s" idx i (if m then "met" else "unmet")))
              [ true; false ])
         [ 0; 1 ])
    (List.init 32 (fun k -> k))

let w035 () v =
  uniq
    (List.concat_map
       (fun i ->
          match word_x v i with
          | Some w when is_wait w -> (match cval v i w with Some m -> [ sp "c%d-i%d-%s" (cidx w) (cinv w) (if m then "met" else "unmet") ] | None -> [])
          | _ -> [])
       cores)

(* WAIT-036 ([first] false) and WAIT-037 ([first] true): the first issue after an accepted START of an EDGE or CHG
   WAIT (i = 0). 036: a selected pin's VIS level differs from VIS in the STOP row before (changed during the halt) and
   the WAIT is not met there; 037: met there with the change in that cycle (VIS(c) <> VIS(c-1)). Fix 4 (review 3.21,
   ruling 69): for 036 the change must be visible in the last halted row (the START row) and the level unchanged from
   there to the issue *)
let w036 ~first () =
  let armed = per_core false and vstop = per_core None and vlast = per_core None in
  fun v ->
    on_rst v armed false;
    on_rst v vstop None;
    on_rst v vlast None;
    uniq
      (List.concat_map
         (fun i ->
            let res =
              if armed.(i) && issue_x v i then begin
                armed.(i) <- false;
                match word_x v i with
                | Some w when is_wait w && (cidx w = 3 || cidx w = 4) && not (bit w 13) ->
                  let pins = if cidx w = 3 then [ edge_k w ] else List.filter (bit (w land 0xF)) [ 0; 1; 2; 3 ] in
                  let lab = if cidx w = 3 then "edge" else "chg" in
                  let m = cval v i w = Some true in
                  if first then (if m && List.exists (fun k -> vin v i k <> vin_prev v i k) pins then [ lab ] else [])
                  else (
                    match vstop.(i), vlast.(i) with
                    | Some vs, Some vh ->
                      if (not m)
                         && List.exists
                              (* fix 5 (review w4-n-pred3-review 2.7, ruling 80): for EDGE the level at issue is the
                                 WAIT's edge level l = w[1], so the change in the halt was in the WAIT's direction *)
                              (fun k ->
                                 match insel v i k, vin v i k with
                                 | Some s, Some x -> (vs lsr s) land 1 <> x && (vh lsr s) land 1 = x && (cidx w <> 3 || x = (w lsr 1) land 1)
                                 | _ -> false)
                              pins
                      then [ lab ] else []
                    | _ -> [])
                | _ -> []
              end
              else []
            in
            if stop_op v i && not (halted_b v i) then vstop.(i) <- vis_now v;
            if start_ok v i then (armed.(i) <- true; vlast.(i) <- vis_now v);
            res)
         cores)

let ls l = P.Labels l

let preds : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } in
  let l id c f = { P.id; cases = ls c; make = f } in
  [ s "WAIT-001" w001; s "WAIT-002" w002; s "WAIT-003" w003; s "WAIT-004" w004; s "WAIT-005" w005;
    l "WAIT-006" [ "TR1"; "TR2"; "TR3" ] (w006 ~late:false);
    l "WAIT-007" [ "k1"; "k4"; "k7" ] w007; s "WAIT-008" w008;
    l "WAIT-009" [ "met"; "unmet" ] (tr0 ~ts:false);
    s "WAIT-010" w010; s "WAIT-011" w011;
    l "WAIT-012" [ "jmp"; "wait" ] w012; s "WAIT-013" w013; s "WAIT-015" w015;
    l "WAIT-016" [ "before"; "x+1" ] w016;
    l "WAIT-017" [ "kept"; "wait-tick"; "outb" ] w017;
    l "WAIT-018" [ "tick"; "not-tick" ] w018;
    l "WAIT-019" ([ "rise-0"; "rise-1"; "rise-2"; "rise-3"; "fall-0"; "fall-1"; "fall-2"; "fall-3" ] @ [ "at-issue" ]) (w019 ~swap:false);
    s "WAIT-020" w020;
    l "WAIT-021" [ "single"; "multi"; "all"; "unmasked" ] w021;
    l "WAIT-023" [ "edge"; "chg" ] w023;
    l "WAIT-024" [ "issue"; "detect" ] w024;
    l "WAIT-025" [ "edge"; "chg" ] w025;
    s "WAIT-028" w028;
    l "WAIT-029" [ "m01-met"; "m10-met"; "m01-timeout"; "m10-unmet" ] w029;
    s "WAIT-030" w030;
    l "WAIT-031" [ "TXNE-empty"; "TXNE-partial"; "TXNE-full"; "RXNF-empty"; "RXNF-partial"; "RXNF-full" ] w031;
    s "WAIT-032" w032;
    l "WAIT-033" [ "LDI"; "MOV"; "PULL"; "during" ] w033;
    l "WAIT-034" [ "TR0"; "TR1"; "TRn" ] w034;
    l "WAIT-035" w035_labels w035;
    l "WAIT-036" [ "edge"; "chg" ] (w036 ~first:false);
    l "WAIT-037" [ "edge"; "chg" ] (w036 ~first:true);
    l "WAIT-038" [ "met"; "unmet" ] (tr0 ~ts:true) ]

let inr c a b = c >= a && c <= b
let b2i b = if b then 1 else 0

(* ---- stimulus wait-a (offsets from the START counters; Pv.row c = c + 3) ----
   core0 (START s0 = 340: refetch +1, PC 0 at +2), program PC: 0 LDI TR,3; 1 WAIT P0,TR; 2 JMP ALWAYS,4; 3 NOP; 4 LDI
   TR,1; 5 WAIT P0,TR; 6 WAIT ALWAYS,POLL; 7 NOP; 8 LDI TR,2; 9 WAIT P0,TR; 10 NOP; 11 WAIT P0; 12 WAIT P0; 13 LDI TR,5;
   14 WAIT P0,TR; 15 NOP; 16 WAIT !P0,TR; 17 NOP; 18 LDI TR,4; 19 WAIT P0,TR; 20 NOP; 21 LDI TR,0; 22 WAIT P0,TR; 23 NOP;
   24 WAIT !P0,TR; 25 NOP; 26 WAIT P0,POLL; 27 NOP; 28 WAIT !P0,POLL; 29 NOP; 30 DELAY; 31 NOP; 32 LDI TR,1; 33 DELAY;
   34 NOP; 35 LDI TR,3; 36 DELAY; 37 NOP; 38 LDI X,1; 39 CFGW T_CFG,X; 40 LDI TR,2; 41 WAIT P0,TR; 42 NOP; 43 LDI X,4;
   44 CFGW; 45 LDI TR,1; 46 WAIT P0,TR; 47 NOP; 48 LDI X,7; 49 CFGW; 50 LDI TR,1; 51 WAIT P0,TR; 52 NOP; 53 LDI X,0;
   54 CFGW; 55 PARK. P0 = V bit 0: high in +19..+24 and +30..+36, low otherwise. Rows: PC1 e +3, timeout +5 (TR 3);
   JMP slot +6; PC5 D = 1 timeout +8; POLL slot +9 (met, PC 8); PC9 e +11, timeout +12 (TOUT 1); PC11 e +14, met +19
   (5 stalls, TOUT stays 1); PC12 met at issue +20; PC14 met at issue +22 (m 01, n2); PC16 e +23, met +25 (D 5);
   PC19 e +27, met in the expiry cycle +30; PC22 +32 (TR 0, met), PC24 +33 (TR 0, unmet), PC26 +35 (POLL met), PC28
   +36 (POLL unmet); DELAY TR 0 +38, TR 1 +41, TR 3 e +44 retire +46; k_T 1: PC41 e +51, D 4, +54; k_T 4: PC46 e +59,
   D 16, +74; k_T 7: PC51 e +79, D 128, +206; PARK from +210; STOP +225.
   core1 (START s1 = 440, P0 = INSEL0 3 = V bit 3 = 0), PC: 0 LDI TR,10; 1 WAIT P0,TR; 2 NOP; 3 LDI X,3; 4 MOV TR,X;
   5 WAIT P0,TR; 6 NOP; 7 PULL TR (TX FIFO holds 2); 8 WAIT P0,TR; 9 NOP; 10 LDI TR,4; 11 WAIT P0,TR; 12 NOP; 13 PARK.
   PC1 e +3, STOP +8 (stalled); START +20: refetch +21, PC1 again at +22, timeout +31; MOV +34, PC5 e +35, +37; PULL
   +39, PC8 e +40, +41; LDI TR,4 +43, PC11 e +44, WREG TR = 50 in +45, timeout +47 (from TR(e) = 4).
   core2 (START s2 = 500, INSEL0 2 = V bit 2, INSEL1 1 = V bit 1), PC: 0 WAIT EDGE RISE vp0; 1 WAIT CHG vp0; 2 PARK.
   PC0 issues +2, STOP +5, bit 2 rises +10 (in the halt), START +15: first issue +17 (no edge); STOP +20, bit 2 falls
   +22, START +30: first issue +32 with the rise in +32 (met); PC1 issues +33; V bit 1 pulse +36..+37 (unmasked);
   STOP +40, bit 2 falls +45, START +50: first issue +52 (no change); STOP +55, START +60: first issue +62 with the
   rise in +62 (met); PARK +63. *)
let a0 = 340
let a1 = 440
let a2 = 500

let prog_a0 =
  [ 0x9003; 0x4920; 0x0504; 0x2500; 0x9001; 0x4920; 0x4540; 0x2500; 0x9002; 0x4920; 0x2500; 0x4900; 0x4900; 0x9005; 0x4920; 0x2500;
    0x6920; 0x2500; 0x9004; 0x4920; 0x2500; 0x9000; 0x4920; 0x2500; 0x6920; 0x2500; 0x4940; 0x2500; 0x6940; 0x2500; 0x6520; 0x2500;
    0x9001; 0x6520; 0x2500; 0x9003; 0x6520; 0x2500; 0x8001; 0xD001; 0x9002; 0x4920; 0x2500; 0x8004; 0xD001; 0x9001; 0x4920; 0x2500;
    0x8007; 0xD001; 0x9001; 0x4920; 0x2500; 0x8000; 0xD001; 0x6500 ]

let prog_a1 = [ 0x900A; 0x4920; 0x2500; 0x8003; 0xCF20; 0x4920; 0x2500; 0xC660; 0x4920; 0x2500; 0x9004; 0x4920; 0x2500; 0x6500 ]
let prog_a2 = [ 0x4302; 0x4401; 0x6500 ]

let vs_a c =
  let o0 = c - a0 and o2 = c - a2 in
  b2i (inr o0 19 24 || inr o0 30 36) lor (b2i (inr o2 36 37) lsl 1) lor (b2i (inr o2 10 21 || inr o2 32 44 || o2 >= 62) lsl 2)

let s_a_of prog_a2 =
  stim ~len:600 ~vs:vs_a
    (prog 0 0 256 prog_a0 @ prog 1 0 312 prog_a1 @ prog 2 0 326 prog_a2
     @ [ (329, B.wcfg 1 0x11 0x0003); (330, B.wcfg 2 0x11 0x0012); (331, B.push 1 2); (a0, B.ctrl 0 1); (a0 + 225, B.ctrl 0 2);
         (a1, B.ctrl 1 1); (a1 + 8, B.ctrl 1 2); (a1 + 20, B.ctrl 1 1); (a1 + 45, B.wreg 1 2 50) ]
     @ List.map (fun (o, s) -> (a2 + o, B.ctrl 2 s)) [ (0, 1); (5, 2); (15, 1); (20, 2); (30, 1); (40, 2); (50, 1); (55, 2); (60, 1) ])

let s_a = s_a_of prog_a2

(* ---- stimulus wait-e (fix 5, 2026-11-23; review docs/plans/w4-n-pred3-review/review.md 2.7, ruling 80): wait-a with
   core2's PC 0 a WAIT EDGE FALL vp0 (0x4300) in place of the RISE; the same V (bit 2 rises in the halt at +10, falls
   in the halt at +45). First issue +17 after a rise in the halt: the FALL WAIT is not met, and a design whose VIS_PREV
   froze at the STOP sees a rise, not a fall, so it is not met either (the old reading counted it). PC 0 stays stalled
   (+32: a rise; no fall before the STOP of +40); first issue +52 after a fall in the halt (+45), level 0 from the START
   row on: not met, where a frozen VIS_PREV would see the fall: WAIT-036 edge in +52 *)
let s_e = s_a_of [ 0x4300; 0x4401; 0x6500 ]

(* ---- stimulus wait-b ----
   core0 (NCO_PER 8.0, NCO_H 3.0, VPIN_IN 0x3210: vp k = V bit k; START b0 = 290: refetch +1, PC 0 at +2), PC: 0 WAIT
   P0,ANC; 1 WAIT P1,ANC; 2 WAIT EDGE RISE vp2,ANC; 3 WAIT CHG vp3,ANC; 4 WAIT ALWAYS,ANC (ANCHOR); 5 WAIT TICK; 6 LDI
   TR,5; 7 WAIT P0,TR,ANC; 8 NOP; 9 WAIT P0,POLL,ANC; 10 NOP; 11 WAIT !P0,TR,ANC; 12 NOP; 13 WAIT !P0,POLL,ANC; 14 NOP;
   15 WAIT TICK; 16 WAIT !TICK; 17 WAIT !EDGE RISE vp2; 18 WAIT !CHG vp3; 19 WAIT TXNE,POLL; 20 NOP; 21 WAIT RXNF,POLL;
   22 NOP; 23 WAIT EDGE RISE vp1; 24 WAIT EDGE FALL vp3; 25 PARK. V bit 0 = 1; bit 1 from +6, low +40..+42, high
   from +43; bit 2 from +10; bit 3 in +14..+46. NCO (ACC in 1/256): running from +1; anchors at +2 (issue), +6 (P1
   detected), +10 (edge), +14 (chg), +15 (ANCHOR) set ACC = 0x500 and tick 3 cycles later (+5, +9, +13, +18); WAIT
   TICK e +16 met +19 (TICKP from the tick of +18); anchors +21 (m 01 met at issue), +22 (POLL met); PC11 e +23, timeout
   +27 (tick +25 between: TICKP stays 1, no anchor); POLL unmet +29; WAIT TICK +31 consumes the tick of +25; WAIT !TICK
   +32 (met at issue, TICKP 0); +33, +34 inverted EDGE / CHG met; TXNE POLL +35 (empty, unmet); RXNF POLL +37 (empty,
   met); EDGE vp1 issues +38 with vp1 already high (missed), met at the rise +43; EDGE FALL vp3 +44, met +47.
   core1 (NCO_PER 8.0, NCO_H 2.0, T_CFG 0x13: T_SRC 1 with k_T 3, which tick units ignore (T-014 of b13-t); START
   b1 = 350, d = b1 + 2), PC: 0 ANCHOR (d: ticks at d+2, d+10, d+18,
   d+26); 1 LDI TR,1; 2 DELAY (tick units, e = d+2 with the tick of d+2: timeout d+3, TICKP kept); 3 WAIT TICK (slot,
   d+4, consumes it); 4 LDI TR,0; 5 WAIT ALWAYS,TR (TR 0: met, d+6); 6 NOP; 7 WAIT !ALWAYS,TR (TR 0: unmet, d+7); 8 NOP;
   9 LDI TR,3; 10 WAIT EV0,TR (e d+10; host sets EV0 in d+15: met d+16, before the 3rd tick); 11 NOP; 12 LDI TR,2 (host
   clears EV0 in d+17); 13 WAIT EV0,TR (e d+18, 2nd tick d+26 = x; host sets EV0 in d+26: met in x+1 = d+27); 14 NOP;
   15 PARK.
   core2 (NCO_PER 8.0, NCO_H 2.0, T_SRC 1; START b2 = 400, d2 = b2 + 2), PC: 0 ANCHOR; 1 LDI TR,2; 2 DELAY (e d2+2 with
   the tick of d2+2); 3 NOP; 4 PARK. Host NCO_PER_L in d2+10 (a case-5 tick cycle: restart, tick suppressed); next tick
   d2+18 (the 2nd): timeout d2+19. *)
let b0 = 290
let b1 = 350
let b2 = 400

let prog_b0 =
  [ 0x4910; 0x4A10; 0x431A; 0x4418; 0x4510; 0x4000; 0x9005; 0x4930; 0x2500; 0x4950; 0x2500; 0x6930; 0x2500; 0x6950; 0x2500; 0x4000;
    0x6000; 0x630A; 0x6408; 0x4140; 0x2500; 0x4240; 0x2500; 0x4306; 0x430C; 0x6500 ]

let prog_b1 = [ 0x4510; 0x9001; 0x6520; 0x4000; 0x9000; 0x4520; 0x2500; 0x6520; 0x2500; 0x9003; 0x5820; 0x2500; 0x9002; 0x5820; 0x2500; 0x6500 ]
let prog_b2 = [ 0x4510; 0x9002; 0x6520; 0x2500; 0x6500 ]

let vs_b c =
  let o = c - b0 in
  b2i (c >= 2) lor (b2i (inr o 6 39 || o >= 43) lsl 1) lor (b2i (o >= 10) lsl 2) lor (b2i (inr o 14 46) lsl 3)

let s_b =
  let d1 = b1 + 2 and d2 = b2 + 2 in
  stim ~len:460 ~vs:vs_b
    (prog 0 0 256 prog_b0
     @ [ (282, B.wcfg 0 0x02 0x0800); (283, B.wcfg 0 0x04 0x0300); (284, B.wcfg 0 0x11 0x3210); (285, B.wcfg 1 0x02 0x0800);
         (286, B.wcfg 1 0x04 0x0200); (287, B.wcfg 1 0x01 0x0013); (b0, B.ctrl 0 1) ]
     @ prog 1 0 300 prog_b1
     @ [ (316, B.wcfg 2 0x02 0x0800); (317, B.wcfg 2 0x04 0x0200); (318, B.wcfg 2 0x01 0x0010) ]
     @ prog 2 0 319 prog_b2
     @ [ (b1, B.ctrl 1 1); (d1 + 15, B.wevt ~set:1 ~clr:0); (d1 + 17, B.wevt ~set:0 ~clr:1); (d1 + 26, B.wevt ~set:1 ~clr:0); (b2, B.ctrl 2 1);
         (d2 + 10, B.wcfg 2 0x02 0x0800) ])

(* ---- stimulus wait-c (fix 3, 2026-11-22; review 3.17): core0, two clock-unit DELAYs with one k_T back to back, so
   that the second issues with PS = 2^k_T - 1 <> 0: the first one's timeout leaves PS as its last stall cycle wrote it
   (the retire cycle writes neither T nor PS, isa 7.8.2, 7.8.3). START 300: PC p in 302 + p up to PC 3: 0 LDI X,#1; 1
   CFGW T_CFG,X (303: k_T 1, PS cleared); 2 LDI TR,#2; 3 DELAY (e 305, D 4, PS 0 at issue, retire 308); 4 NOP (309); 5
   DELAY (e 310, PS 1 at issue, retire 313: WAIT-007 k1); 6 NOP; 7 LDI X,#4; 8 CFGW (316); 9 LDI TR,#1; 10 DELAY (e 318,
   D 16, retire 333); 11 NOP; 12 DELAY (e 335, PS 15 at issue, retire 350: k4); 13 NOP; 14 LDI X,#7; 15 CFGW (353); 16
   LDI TR,#1; 17 DELAY (e 355, D 128, retire 482); 18 NOP; 19 DELAY (e 484, PS 127 at issue, retire 611: k7); 20 NOP;
   21 PARK. *)
let wc0 = 300
let prog_c0 =
  [ 0x8001; 0xD001; 0x9002; 0x6520; 0x2500; 0x6520; 0x2500; 0x8004; 0xD001; 0x9001; 0x6520; 0x2500; 0x6520; 0x2500; 0x8007; 0xD001; 0x9001;
    0x6520; 0x2500; 0x6520; 0x2500; 0x6500 ]

let s_c = stim ~len:640 (prog 0 0 256 prog_c0 @ [ (wc0, B.ctrl 0 1) ])

(* ---- stimulus wait-d (fix 4, 2026-11-22; review 3.16, 3.18-3.21, ruling 69): each new case after a case that only
   the batch-2 reading accepts ----
   core0 (clock units, k_T 0; P0 = V bit 0, low until 308, high from 309; START 300: PC p in 302 + p): 0 LDI TR,#2; 1
   WAIT P0,TR (e 303, D 2: timeout in 304, TOUT 1); 2 NOP; 3 LDI TR,#5; 4 WAIT P0,TR (e 307, met in 309 < e + D - 1 =
   311 with TOUT 1 before: WAIT-005); 5 (skipped); 6 PARK.
   core1 (T_CFG 0x10: tick units; NCO P = 1.0 from reset, a tick in every running cycle; START 320: PC p in 322 + p): 0
   LDI TR,#1; 1 DELAY (e 323: the tick of 323 is the TR-th, x = e; retire 324); host NCO_PER_L 0x0100 in 324, the
   retire row (a restart with a case-5 tick: the old WAIT-015 only); 2 NOP; 3 LDI TR,#3; 4 DELAY (e 327: tick 1 in 327;
   host NCO_PER_L in 328 suppresses the tick of 328 with 1 < TR ticks counted; ticks 329, 330 = x; retire 331:
   WAIT-015); 5 NOP (332); 6 WAIT !TICK (issue 333, TICKP 1: stalls; host NCO_PER_H 0x0001 in 336: restart, TICKP 0,
   P 257.0; met in 337: WAIT-018 not-tick); 7 PARK.
   core2 (VPIN_IN 0x0032: vp0 = V bit 2, vp1 = V bit 3; START 340: PC p in 342 + p): 0 WAIT EDGE RISE vp0 (342; bit 2
   rises in 350: met 350); 1 WAIT EDGE RISE vp0 (351: the pin high since 350, but that rise was seen by PC 0: the old
   WAIT-020 only; bit 2 low 355-359, rises 360: met 360); 2 LDI TR,#10; 3 DELAY (e 362, retire 371; bit 2 falls 364,
   rises 367 while no WAIT on vp0 runs); 4 WAIT EDGE RISE vp0 (372: WAIT-020; bit 2 low 374-375, met 376); 5 PARK; STOP
   390, WREG PC 6 in 393, START 400: bit 3 rises in 401 (the refetch row, after the halt); 6 WAIT CHG vp1 (402: the old
   WAIT-036 chg only; bit 3 falls 405: met 405); 7 PARK; STOP 410, bit 3 rises 415 (in the halt), WREG PC 6 in 413,
   START 420: PC 6 issues in 422 (WAIT-036 chg). *)
let wd_vs c =
  b2i (c >= 309) lor (b2i (inr c 350 354 || inr c 360 363 || inr c 367 373 || c >= 376) lsl 2) lor (b2i (inr c 401 404 || c >= 415) lsl 3)

let s_d =
  stim ~len:440 ~vs:wd_vs
    (prog 0 0 256 [ 0x9002; 0x4920; 0x2500; 0x9005; 0x4920; 0x2500; 0x6500 ]
     @ prog 1 0 263 [ 0x9001; 0x6520; 0x2500; 0x9003; 0x6520; 0x2500; 0x6000; 0x6500 ]
     @ prog 2 0 271 [ 0x4302; 0x4302; 0x900A; 0x6520; 0x4302; 0x6500; 0x4402; 0x6500 ]
     @ seq 280 [ B.wcfg 1 0x01 0x0010; B.wcfg 2 0x11 0x0032 ]
     @ [ (300, B.ctrl 0 1); (320, B.ctrl 1 1); (324, B.wcfg 1 0x02 0x0100); (328, B.wcfg 1 0x02 0x0100); (336, B.wcfg 1 0x03 0x0001);
         (340, B.ctrl 2 1); (390, B.ctrl 2 2); (393, B.wreg 2 3 6); (400, B.ctrl 2 1); (410, B.ctrl 2 2); (413, B.wreg 2 3 6); (420, B.ctrl 2 1) ])

(* ---- W6-D1 (2026-12-01; W4 ruling 91 (d), W6 ruling W6-3): stimuli wait-f to wait-j, written before the fix of
   WAIT-004, WAIT-017 and WAIT-018 (red on the W4 predicates). isa 7.4.1: TICKP(c+1) = 0 after a restart or an anchor
   in c, = tick_d(c) OR (TICKP(c) AND NOT cons(c)) otherwise, so in a row with a delivered tick, an anchor or an NCO
   restart TICKP(c+1) does not show whether the row consumed. isa 7.3.1: p = max(NCO_PER, 1.0); a running row ticks iff
   ACC + 256 >= p; NCO_PER written while HALTED restarts the NCO (ACC 0), the refetch row is the first running row.
   isa 7.8.2: tick units (T_CFG 0x10) time out one cycle after the TR-th delivered tick among e, e+1, ... (a tick in
   e counts); the slot at n1 then executes. Every stimulus: core0 START 300 (refetch 301, PC p of 1-cycle words in
   302 + p), programs from counter 256, configuration 270-271.
   wait-f (NCO_PER 0: p = 1.0, a tick in every running row; P0 = V bit 0 = 0): 0 LDI TR,#1 (302); 1 WAIT P0,TR (e 303,
   its tick is the TR-th: timeout in 304, a tick row); 2 OUTB vp1 (the slot, 305, a tick row); 3 PARK. Neither 'kept'
   nor 'outb' of WAIT-017 is shown (TICKP(305) = 1 and TICKP(306) = 1 by the ticks of 304 and 305).
   wait-g (NCO_PER 2.0: ticks in 302, 304, ...): 0 LDI TR,#1 (302); 1 DELAY (e 303, tick 304, timeout 305: 'kept',
   TICKP(306) = 1); 2 WAIT TICK (306, met at issue, a tick row); 3 LDI TR,#1 (307); 4 DELAY (e 308 with the tick of
   308, timeout 309: 'kept'); 5 OUTB vp0 (310, a tick row); 6 PARK. 'wait-tick' and 'outb' are not shown.
   wait-h (NCO_PER 4.0: ticks in 304, 308, ...): 0 LDI TR,#1; 1 DELAY (e 303, timeout 305: 'kept'); 2 WAIT TICK,ANC
   (0x4010, 306: met at issue with TICKP 1, anchor d = 306, TICKP(307) = 0 either way); 3 PARK. Neither WAIT-017
   'wait-tick' nor WAIT-018 'tick' is shown.
   wait-i (NCO_PER 4.0): as wait-h with 2 WAIT TICK (306) and the host NCO_PER_L 0x0400 in 306 (a restart, isa 7.6:
   TICKP(307) = 0 either way); 3 LDI TR,#1 (307); 4 DELAY (e 308, tick 310, timeout 311: 'kept'); 5 OUTB vp0 (312) with
   the host NCO_PER_L 0x0400 in 312 (restart); 6 PARK. Neither 'wait-tick', 'outb' nor WAIT-018 'tick' is shown.
   wait-j (WAIT-004; V bit 0 = 1, P0 met): core1 START 300 and core0 START 320 run the same program: 0 LDI X,#1; 1 CFGW
   T_CFG,X (k_T 1); 2 LDI TR,#2; 3 DELAY (e = s + 5, D 4: stall rows write PS 1, 0, 1, retire s + 8 writes neither: PS 1,
   T 1 after); 4 WAIT P0,TR (s + 9: met at issue, NA n2, TOUT 0); 5 NOP (skipped); 6 PARK. The host writes T_CFG
   0x0001 to core1 in 309, the row of core1's WAIT: PS(310) = 0 by the write (isa 7.8.3: every T_CFG write clears PS
   at edge w+1) while T stays 1, so that row does not show "T and PS unchanged"; core0's WAIT in 329 does (PS 1, T 1
   before and after).
   W6-D1 round 2 (2026-12-01; review row WAIT-017, low notes 1 and 2), NCO_PER 4.0 and T_CFG 0x10 as wait-h (ticks in
   304, 308, 312, ...): wait-k: 0 LDI TR,#1 (302); 1 DELAY (e 303, timeout 305: 'kept'); 2 OUTB vp0 (306, no tick in
   306: TICKP 1 -> 0, 'outb'); 3 PARK. wait-l: 0 LDI TR,#1; 1 DELAY ('kept' 305); 2, 3 LDI X,#0 (306, 307); 4 INB vp1
   (308: it consumes the pending tick, and the tick of 308 sets TICKP(309) = 1 again); 5 OUTB vp0 (309: it consumes
   the tick of 308, not the one kept in 305: no 'outb'); 6 PARK. *)
let vs_j c = b2i (c >= 2)

let s_wf = stim ~len:330 (prog 0 0 256 [ 0x9001; 0x4920; 0xC420; 0x6500 ] @ [ (270, B.wcfg 0 0x01 0x0010); (300, B.ctrl 0 1) ])

let s_wg =
  stim ~len:330
    (prog 0 0 256 [ 0x9001; 0x6520; 0x4000; 0x9001; 0x6520; 0xC400; 0x6500 ]
     @ [ (270, B.wcfg 0 0x02 0x0200); (271, B.wcfg 0 0x01 0x0010); (300, B.ctrl 0 1) ])

let s_wh =
  stim ~len:330 (prog 0 0 256 [ 0x9001; 0x6520; 0x4010; 0x6500 ] @ [ (270, B.wcfg 0 0x02 0x0400); (271, B.wcfg 0 0x01 0x0010); (300, B.ctrl 0 1) ])

let s_wi =
  stim ~len:330
    (prog 0 0 256 [ 0x9001; 0x6520; 0x4000; 0x9001; 0x6520; 0xC400; 0x6500 ]
     @ [ (270, B.wcfg 0 0x02 0x0400); (271, B.wcfg 0 0x01 0x0010); (300, B.ctrl 0 1); (306, B.wcfg 0 0x02 0x0400); (312, B.wcfg 0 0x02 0x0400) ])

let s_wk =
  stim ~len:330 (prog 0 0 256 [ 0x9001; 0x6520; 0xC400; 0x6500 ] @ [ (270, B.wcfg 0 0x02 0x0400); (271, B.wcfg 0 0x01 0x0010); (300, B.ctrl 0 1) ])

let s_wl =
  stim ~len:330
    (prog 0 0 256 [ 0x9001; 0x6520; 0x8000; 0x8000; 0xC520; 0xC400; 0x6500 ]
     @ [ (270, B.wcfg 0 0x02 0x0400); (271, B.wcfg 0 0x01 0x0010); (300, B.ctrl 0 1) ])

let prog_j = [ 0x8001; 0xD001; 0x9002; 0x6520; 0x4920; 0x2500; 0x6500 ]

let s_wj =
  stim ~len:350 ~vs:vs_j (prog 1 0 256 prog_j @ prog 0 0 264 prog_j @ [ (300, B.ctrl 1 1); (309, B.wcfg 1 0x01 0x0001); (320, B.ctrl 0 1) ])

let expects : P.expect list =
  let a = ex "wait-a" and b = ex "wait-b" in
  let f c = P.First (row c) in
  let d1 = b1 + 2 and d2 = b2 + 2 in
  [ a "WAIT-001" "-" (f (a0 + 20)); a "WAIT-002" "-" (f (a0 + 19)); a "WAIT-003" "-" (f (a0 + 225)); a "WAIT-004" "-" (f (a0 + 22));
    a "WAIT-005" "-" P.Never (* fix 4, corrected (was a0 + 25): review 3.16 / ruling 69, TOUT 1 before is required;
       PC 14 (met at issue in +22) left TOUT 0; the case is in wait-d *); a "WAIT-006" "TR3" (f (a0 + 5)); a "WAIT-006" "TR1" (f (a0 + 8)); a "WAIT-006" "TR2" (f (a0 + 12));
    a "WAIT-007" "k1" P.Never; a "WAIT-007" "k4" P.Never; a "WAIT-007" "k7" P.Never (* fix 3, corrected (were a0 + 54, 74, 206): review 3.17, PS(e) <> 0 is required; each of these WAITs follows a CFGW T_CFG, which leaves PS 0 *); a "WAIT-008" "-" (f (a0 + 30));
    a "WAIT-009" "met" (f (a0 + 32)); a "WAIT-009" "unmet" (f (a0 + 33)); a "WAIT-010" "-" (f (a0 + 9)) (* the POLL ALWAYS slot at PC 6 *);
    a "WAIT-011" "-" (f (a0 + 36)); a "WAIT-012" "jmp" (f (a0 + 6)); a "WAIT-012" "wait" (f (a0 + 9)); a "WAIT-030" "-" (f (a0 + 19));
    a "WAIT-032" "-" (f (a1 + 31)); a "WAIT-033" "LDI" (f (a0 + 5)); a "WAIT-033" "MOV" (f (a1 + 37)); a "WAIT-033" "PULL" (f (a1 + 41));
    a "WAIT-033" "during" (f (a1 + 47)); a "WAIT-034" "TR0" (f (a0 + 38)); a "WAIT-034" "TR1" (f (a0 + 41)); a "WAIT-034" "TRn" (f (a0 + 46));
    a "WAIT-035" "c9-i0-unmet" (f (a0 + 3)); a "WAIT-035" "c9-i0-met" (f (a0 + 19)); a "WAIT-035" "c9-i1-unmet" (f (a0 + 23)); a "WAIT-035" "c5-i0-met" (f (a0 + 9));
    a "WAIT-036" "edge" (f (a2 + 17)); a "WAIT-036" "chg" (f (a2 + 52)); a "WAIT-037" "edge" (f (a2 + 32)); a "WAIT-037" "chg" (f (a2 + 62));
    a "WAIT-019" "rise-0" (f (a2 + 32)); a "WAIT-019" "at-issue" (f (a2 + 32)); a "WAIT-020" "-" (f (a2 + 17));
    a "WAIT-021" "unmasked" (f (a2 + 36)); a "WAIT-021" "single" (f (a2 + 62));
    b "WAIT-024" "issue" (f (b0 + 2)); b "WAIT-024" "detect" (f (b0 + 6)); b "WAIT-025" "edge" (f (b0 + 10)); b "WAIT-025" "chg" (f (b0 + 14));
    b "WAIT-028" "-" (f (b0 + 15)); b "WAIT-018" "tick" (f (b0 + 19)); b "WAIT-018" "not-tick" P.Never (* fix 4, corrected (was b0 + 32): review 3.19 / ruling 69, the WAIT !TICK must have
       stalled (waited for TICKP 0); PC 16 is met at issue; the case is in wait-d *);
    b "WAIT-029" "m01-met" (f (b0 + 21)); b "WAIT-029" "m10-met" (f (b0 + 22)); b "WAIT-029" "m01-timeout" (f (b0 + 27)); b "WAIT-029" "m10-unmet" (f (b0 + 29));
    b "WAIT-023" "edge" (f (b0 + 33)); b "WAIT-023" "chg" (f (b0 + 34)); b "WAIT-031" "TXNE-empty" (f (b0 + 35)); b "WAIT-031" "RXNF-empty" (f (b0 + 37));
    b "WAIT-020" "-" (f (b0 + 38)); b "WAIT-019" "rise-1" (f (b0 + 43)); b "WAIT-019" "fall-3" (f (b0 + 47));
    b "WAIT-013" "-" (f (d1 + 3)); b "WAIT-017" "kept" (f (d1 + 3)); b "WAIT-017" "wait-tick" (f (d1 + 4));
    b "WAIT-038" "met" (f (d1 + 6)); b "WAIT-038" "unmet" (f (d1 + 7)); b "WAIT-016" "before" (f (d1 + 16)); b "WAIT-016" "x+1" (f (d1 + 27));
    b "WAIT-008" "-" (f (d1 + 27)); b "WAIT-015" "-" (f (d2 + 19)) ]
  (* fix 3 (2026-11-22): wait-c, written before the predicate was changed (red on the old one: k1 first in 308, k4 in
     333, k7 in 482, the first DELAY of each pair) *)
  @ (let c = ex "wait-c" in [ c "WAIT-007" "k1" (f 313); c "WAIT-007" "k4" (f 350); c "WAIT-007" "k7" (f 611) ])
  (* fix 4 (2026-11-22): wait-d, written before the predicates were changed (red on the old ones: WAIT-015 first in
     324, WAIT-020 in 351, WAIT-036 chg in 402) *)
  @ (let d = ex "wait-d" in
     [ d "WAIT-005" "-" (f 309); d "WAIT-015" "-" (f 331); d "WAIT-018" "not-tick" (f 337); d "WAIT-020" "-" (f 372); d "WAIT-036" "chg" (f 422) ])
  (* fix 5 (2026-11-23): wait-e, written before the predicate was changed (red on the old one: WAIT-036 edge first in
     a2 + 17, the first issue after a rise in the halt of a WAIT EDGE FALL) *)
  @ [ ex "wait-e" "WAIT-036" "edge" (f (a2 + 52)) ]
  (* W6-D1 (2026-12-01): wait-f to wait-j, written before the predicates were changed (red on the W4 ones, predicted
     in docs/plans/w6-d1/red-expect.txt) *)
  @ (let ef = ex "wait-f" and eg = ex "wait-g" and eh = ex "wait-h" and ei = ex "wait-i" in
     [ ef "WAIT-017" "kept" P.Never; ef "WAIT-017" "outb" P.Never;
       eg "WAIT-017" "kept" (f 305); eg "WAIT-017" "wait-tick" P.Never; eg "WAIT-017" "outb" P.Never;
       eh "WAIT-017" "kept" (f 305); eh "WAIT-017" "wait-tick" P.Never; eh "WAIT-018" "tick" P.Never;
       ei "WAIT-017" "kept" (f 305); ei "WAIT-017" "wait-tick" P.Never; ei "WAIT-017" "outb" P.Never; ei "WAIT-018" "tick" P.Never;
       ex "wait-j" "WAIT-004" "-" (f 329) ])
  (* W6-D1 round 2 (2026-12-01): wait-k and wait-l, written before the predicate was changed (red on the round-1
     one: wait-l 'outb' first in 309, docs/plans/w6-d1/red/r6.txt) *)
  @ [ ex "wait-k" "WAIT-017" "kept" (f 305); ex "wait-k" "WAIT-017" "outb" (f 306); ex "wait-l" "WAIT-017" "kept" (f 305);
      ex "wait-l" "WAIT-017" "outb" P.Never ]

let plants : P.plant list =
  [ { P.plant = "wait019-rise-fall-swapped"; target = "WAIT-019"; wrong = w019 ~swap:true };
    { P.plant = "wait006-expiry-late"; target = "WAIT-006"; wrong = w006 ~late:true };
    (* W6-D1 (2026-12-01): each restores one W4 condition of WAIT-004, WAIT-017, WAIT-018 *)
    { P.plant = "wait004-ps-unchecked"; target = "WAIT-004"; wrong = w004x ~regs:[ "T" ] };
    { P.plant = "wait017-tick-rows"; target = "WAIT-017"; wrong = w017x ~keep:"tick" };
    { P.plant = "wait017-anchor-rows"; target = "WAIT-017"; wrong = w017x ~keep:"anchor" };
    { P.plant = "wait017-restart-rows"; target = "WAIT-017"; wrong = w017x ~keep:"restart" };
    { P.plant = "wait018-anchor-rows"; target = "WAIT-018"; wrong = w018x ~keep:"anchor" };
    { P.plant = "wait018-restart-rows"; target = "WAIT-018"; wrong = w018x ~keep:"restart" };
    (* W6-D1 round 2: the round-1 consumer list (INB, INBC not consumers), and no OUTB label *)
    { P.plant = "wait017-inb-ignored"; target = "WAIT-017"; wrong = w017y ~inb:false ~outb:true ~keep:"" };
    { P.plant = "wait017-outb-missed"; target = "WAIT-017"; wrong = w017y ~inb:true ~outb:false ~keep:"" } ]

(* stated before the run (plan 定19) *)
let predict =
  [ pr "wait019-rise-fall-swapped" "wait-a" "WAIT-019" "rise-0" (Some (row (a2 + 32))) None;
    pr "wait019-rise-fall-swapped" "wait-a" "WAIT-019" "fall-0" None (Some (row (a2 + 32)));
    pr "wait006-expiry-late" "wait-a" "WAIT-006" "TR3" (Some (row (a0 + 5))) None;
    (* W6-D1 (2026-12-01): counters from the stimulus comment of wait-f to wait-j *)
    pr "wait004-ps-unchecked" "wait-j" "WAIT-004" "-" (Some (row 329)) (Some (row 309));
    pr "wait017-tick-rows" "wait-f" "WAIT-017" "kept" None (Some (row 304));
    pr "wait017-tick-rows" "wait-f" "WAIT-017" "outb" None (Some (row 305));
    pr "wait017-tick-rows" "wait-g" "WAIT-017" "wait-tick" None (Some (row 306));
    pr "wait017-tick-rows" "wait-g" "WAIT-017" "outb" None (Some (row 310));
    pr "wait017-anchor-rows" "wait-h" "WAIT-017" "wait-tick" None (Some (row 306));
    pr "wait017-restart-rows" "wait-i" "WAIT-017" "wait-tick" None (Some (row 306));
    pr "wait017-restart-rows" "wait-i" "WAIT-017" "outb" None (Some (row 312));
    pr "wait018-anchor-rows" "wait-h" "WAIT-018" "tick" None (Some (row 306));
    pr "wait018-restart-rows" "wait-i" "WAIT-018" "tick" None (Some (row 306));
    (* W6-D1 round 2: counters from the stimulus comment of wait-k and wait-l *)
    pr "wait017-inb-ignored" "wait-l" "WAIT-017" "outb" None (Some (row 309));
    pr "wait017-outb-missed" "wait-k" "WAIT-017" "outb" (Some (row 306)) None ]

let batch : P.batch = { P.batch = "b11-wait"; preds; stims =
      [ ("wait-a", s_a); ("wait-b", s_b); ("wait-c", s_c); ("wait-d", s_d); ("wait-e", s_e); ("wait-f", s_wf); ("wait-g", s_wg); ("wait-h", s_wh);
        ("wait-i", s_wi); ("wait-j", s_wj); ("wait-k", s_wk); ("wait-l", s_wl) ];
    expects; plants }
