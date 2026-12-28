(* Batch b05-wrap: the 12 SIM bins of area WRAP (W4-N role 己, 2026-11-21; contract tools/coverage/pred/README.md
   P.3-P.5). WS, WE: CFG.0x10 as held in the cycle (Pv.wrap); next(p) = WS if p = WE else p+1 mod 256 (isa 3.3.2).
   "Met" of a WAIT is c of isa 5.8 (Pv.cval). *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Pv

let hit b = if b then P.one else []
let any f = List.exists f cores
let pc v i = cb v i "PC"

(* f v i w (ws, we) p for every core retiring word w at PC p in this row *)
let on_retire f v =
  List.concat_map
    (fun i -> match word v i, wrap v i, pc v i with Some w, Some wr, Some p when retire v i -> f v i w wr p | _ -> [])
    cores

let twait w = is_wait w && (wait_m w = 1 || wait_m w = 2)
let mlabel w = if wait_m w = 1 then "WAIT" else "POLL"

(* WRAP-001: at the reset wrap (WS 0, WE 255) an instruction falls through from PC 255 to 0 (not a taken jump, X4). [pc0] (plant): PC 0
   to 1 *)
let wrap001 ~pc0 () v =
  hit
    (on_retire
       (fun v i w (ws, we) p ->
          if ws = 0 && we = 255 && (not (taken v i w)) && (if pc0 then p = 0 && ca v i "PC" = Some 1 else p = 255 && ca v i "PC" = Some 0) then P.one else [])
       v
     <> [])

(* WRAP-002: the instruction at WE retires (after PC = WS, not a taken jump, X4) and the instruction at WS issues in
   the next row *)
let wrap002 () =
  let pend = Array.make 3 None in
  fun v ->
    let r =
      List.concat_map
        (fun i ->
           match pend.(i) with
           | Some (ws, l) when first_exec v i && pc v i = Some ws -> [ l ]
           | _ -> [])
        cores
    in
    List.iter
      (fun i ->
         pend.(i) <-
           (match wrap v i, pc v i with
            | Some (ws, we), Some p when retire v i && p = we && ca v i "PC" = Some ws && (match word v i with Some w -> not (taken v i w) | None -> false) -> Some (ws, if issue v i then "1-cycle" else "stalled")
            | _ -> None))
      cores;
    uniq r

let met v i w = cval v i w = Some true

(* WRAP-009: a timeout WAIT or POLL at WE on its timeout path, the slot n1 = WS not WE+1. [met_path] (plant) *)
let wrap009 ~met_path () v =
  hit (on_retire (fun v i w (ws, we) p -> if twait w && p = we && ws <> (we + 1) land 0xFF && (if met_path then met v i w else cval v i w = Some false) then P.one else []) v <> [])

(* WRAP-005 (D-W005, both paths, ruling 38): a timeout WAIT or POLL (m = 01, 10) at WE with WS = WE, retiring on the
   met path and on the timeout path (each seen in the run) *)
let wrap005 () =
  let seen = Hashtbl.create 2 in
  fun v ->
    let ks =
      on_retire
        (fun v i w (ws, we) p ->
           if twait w && p = we && ws = we then (match cval v i w with Some true -> [ "met" ] | Some false -> [ "timeout" ] | None -> []) else [])
        v
    in
    List.iter (fun k -> Hashtbl.replace seen k ()) ks;
    hit (ks <> [] && Hashtbl.mem seen "met" && Hashtbl.mem seen "timeout")

(* WRAP-006 (U-W006 reading B, ruling 38): with WS > WE, a retire at WE going to WS (the equality test acting) and a
   sequential retire elsewhere (PC + 1), neither a taken jump (X4); each seen in the run. After the second review
   (docs/plans/w4-n-pred1-review2/review.md 2.4): the retire at WE needs WS <> WE + 1 (else it is linear flow) *)
let wrap006 () =
  let seen = Hashtbl.create 2 in
  fun v ->
    let ks =
      on_retire
        (fun v i w (ws, we) p ->
           if ws <= we || taken v i w then []
           else if p = we && ws <> (we + 1) land 0xFF && ca v i "PC" = Some ws then [ "WE" ]
           else if p <> we && ca v i "PC" = Some ((p + 1) land 0xFF) then [ "seq" ]
           else [])
        v
    in
    List.iter (fun k -> Hashtbl.replace seen k ()) ks;
    hit (ks <> [] && Hashtbl.mem seen "WE" && Hashtbl.mem seen "seq")

(* WRAP-007 (U-W007 reading B, ruling 38): taken JMP or DJNZ (Pv.taken) with WS <= WE, each seen in the run: from
   inside [WS, WE] to outside, from outside to inside, and a target equal to WE *)
let wrap007 () =
  let seen = Hashtbl.create 3 in
  fun v ->
    let ks =
      on_retire
        (fun v i w (ws, we) p ->
           if ws > we || not (taken v i w) then []
           else
             match ca v i "PC" with
             | Some t ->
               let ins x = ws <= x && x <= we in
               (if ins p && not (ins t) then [ "out" ] else [])
               @ (if (not (ins p)) && ins t then [ "in" ] else [])
               @ if t = we then [ "WE" ] else []
             | None -> [])
        v
    in
    List.iter (fun k -> Hashtbl.replace seen k ()) ks;
    hit (ks <> [] && List.for_all (Hashtbl.mem seen) [ "out"; "in"; "WE" ])

(* WRAP-012 (U-W012 reading B, ruling 38): per class, a timeout WAIT or POLL at 255 (WE not 255, not 0) on both
   paths: the timeout path (slot n1 = 0: PC after 0) and the met path (skip n2 = 1: PC after 1), each seen *)
let wrap012 () =
  let seen = Hashtbl.create 4 in
  fun v ->
    uniq
      (on_retire
         (fun v i w (_, we) p ->
            if twait w && p = 255 && we < 255 && we <> 0 then begin
              let l = mlabel w in
              (match cval v i w, ca v i "PC" with
               | Some true, Some 1 -> Hashtbl.replace seen (l, "met") ()
               | Some false, Some 0 -> Hashtbl.replace seen (l, "timeout") ()
               | _ -> ());
              if Hashtbl.mem seen (l, "met") && Hashtbl.mem seen (l, "timeout") then [ l ] else []
            end
            else [])
         v)

let preds : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } in
  let l id ls f = { P.id; cases = P.Labels ls; make = f } in
  [ s "WRAP-001" (wrap001 ~pc0:false);
    l "WRAP-002" [ "1-cycle"; "stalled" ] wrap002;
    s "WRAP-003" (fun () v -> hit (on_retire (fun v i w wr p -> if twait w && p <> snd wr && next_pc wr p = snd wr && met v i w then P.one else []) v <> []));
    (* D-W004 (ruling 38): WS <> WE (with WS = WE, n2 = WS: WRAP-005) *)
    s "WRAP-004" (fun () v -> hit (on_retire (fun v i w (ws, we) p -> if twait w && p = we && ws <> we && met v i w then P.one else []) v <> []));
    s "WRAP-005" wrap005;
    s "WRAP-006" wrap006;
    s "WRAP-007" wrap007;
    s "WRAP-008"
      (fun () v ->
         hit
           (match wcfg v with
            (* D-W008 (ruling 38): the instruction at old WE retires (uses a next address) and the write changes WE;
               after the second review (docs/plans/w4-n-pred1-review2/review.md 2.5): not a taken jump (the target
               ignores both values) and old WS <> old WE + 1 (else the old next WS equals the new next p + 1) *)
            | Some (i, 0x10, d) when i <= 2 ->
              retire v i
              && (match wrap v i, pc v i, word v i with
                  | Some (ws, we), Some p, Some w -> p = we && (d lsr 8) land 0xFF <> we && (not (taken v i w)) && ws <> (we + 1) land 0xFF
                  | _ -> false)
            | _ -> false));
    s "WRAP-009" (wrap009 ~met_path:false);
    s "WRAP-010" (fun () v -> hit (on_retire (fun v i w (_, we) p -> if we < 255 && (not (taken v i w)) && p = 255 && ca v i "PC" = Some 0 && n1 v i = Some 0 then P.one else []) v <> []));
    l "WRAP-011" [ "WAIT"; "POLL" ] (fun () v -> uniq (on_retire (fun v i w (_, we) p -> if twait w && p = 254 && we < 254 && met v i w then [ mlabel w ] else []) v));
    l "WRAP-012" [ "WAIT"; "POLL" ] wrap012 ]

(* wr-a: core0 in 14 segments k, base b = 300 + 30k: b WCFG WRAP, b+1.. WPROG (at most 6 words), b+8 WREG PC, b+9
   START (refetch b+10, the first word issues in b+11 = row b+14), b+25 STOP (HALTED from b+26).
   0 (0xFF00): 254 NOP, 255 NOP, 0 NOP, 1 PARK; from 254: 255 retires in b+12 (PC 0), 0 issues b+13.
   1 (0x1410: WS 0x10, WE 0x14): 0x10-0x12 NOP, 0x13 WAIT ALWAYS,TR, 0x14 PARK; from 0x10: the WAIT at WE-1 is met in
     b+14 (skip to n2 = WS).
   2: 0x13 NOP, 0x14 WAIT ALWAYS,TR; from 0x13: met at WE in b+12 (n2 = 0x11).
   3: 0x14 DELAY (TR = 0); from 0x14: timeout at WE in b+11, slot n1 = WS 0x10.
   4: 0x14 PULL OSR; from 0x14: stalls (TX empty); host push in b+14: retires b+15 at WE, WS issues b+16.
   5 (0x1414: WS = WE = 0x14): 0x14 WAIT ALWAYS,TR; from 0x14: b+11.
   6 (0x0530: WS 0x30 > WE 0x05): 0x20 NOP, 0x21 PARK; from 0x20: NOP retires b+11.
   7 (0x1410): 0x20 JMP ALWAYS,0x14, 0x14 PARK; from 0x20: taken to WE in b+11.
   8 (0x1410): 0x10-0x14 NOP, 0x15 PARK; from 0x10: 0x14 (WE) in b+15, host WCFG WRAP 0x1810 in b+15.
   9 (0x1410): 254 WAIT ALWAYS,TR; from 254: met in b+11 (n2 = 0). 10: 254 WAIT ALWAYS,POLL (0x4540): met b+11.
   11: 255 WAIT ALWAYS,TR; from 255: b+11 (n2 = 1). 12: 255 POLL. 13: 254 NOP, 255 NOP; from 254: 255 retires b+12.
   Segments 14-18 added after the independent review (ruling 38): 14 (0x1414): 0x14 DELAY (0x6520, TR = 0): the
   timeout path at WE = WS in b+11 (D-W005, both paths: segment 5 is the met path). 15 (0x0530): 0x05 NOP, 0x30 PARK;
   from 0x05: the NOP at WE retires to WS 0x30 in b+11 (U-W006 reading B; segment 6 is the sequential retire).
   16 (0x1410): 0x12 JMP ALWAYS,0x20 (0x0520), 0x20 PARK; from 0x12: a taken jump from inside [WS, WE] to outside in
   b+11 (U-W007 reading B; segment 7 is outside to inside with target WE). 17 (0x1410): 255 DELAY, 0 PARK: the timeout
   path at 255, slot n1 = 0 in b+11 (U-W012 reading B; segment 11 is the met path). 18 (0x1410): 255 WAIT !ALWAYS,POLL
   (0x6540: never met), 0 PARK: the POLL timeout path in b+11 (segment 12 is the met path). *)
let segs =
  [ (0xFF00, [ (254, 0x2500); (255, 0x2500); (0, 0x2500); (1, 0x6500) ], 254);
    (0x1410, [ (0x10, 0x2500); (0x11, 0x2500); (0x12, 0x2500); (0x13, 0x4520); (0x14, 0x6500) ], 0x10);
    (0x1410, [ (0x13, 0x2500); (0x14, 0x4520) ], 0x13);
    (0x1410, [ (0x14, 0x6520) ], 0x14);
    (0x1410, [ (0x14, 0xC600) ], 0x14);
    (0x1414, [ (0x14, 0x4520) ], 0x14);
    (0x0530, [ (0x20, 0x2500); (0x21, 0x6500) ], 0x20);
    (0x1410, [ (0x20, 0x0514); (0x14, 0x6500) ], 0x20);
    (0x1410, [ (0x10, 0x2500); (0x11, 0x2500); (0x12, 0x2500); (0x13, 0x2500); (0x14, 0x2500); (0x15, 0x6500) ], 0x10);
    (0x1410, [ (254, 0x4520) ], 254);
    (0x1410, [ (254, 0x4540) ], 254);
    (0x1410, [ (255, 0x4520) ], 255);
    (0x1410, [ (255, 0x4540) ], 255);
    (0x1410, [ (254, 0x2500); (255, 0x2500) ], 254);
    (0x1414, [ (0x14, 0x6520) ], 0x14);
    (0x0530, [ (0x05, 0x2500); (0x30, 0x6500) ], 0x05);
    (0x1410, [ (0x12, 0x0520); (0x20, 0x6500) ], 0x12);
    (0x1410, [ (255, 0x6520); (0, 0x6500) ], 255);
    (0x1410, [ (255, 0x6540); (0, 0x6500) ], 255) ]

let base k = 300 + (30 * k)

let seg_stim segs specials =
  stim ~len:(base (List.length segs) + 5)
    (List.concat
       (List.mapi
          (fun k (wr, ws, pc0) ->
             let b = base k in
             [ (b, B.wcfg 0 0x10 wr) ]
             @ List.mapi (fun j (a, w) -> (b + 1 + j, B.wprog 0 a w)) ws
             @ [ (b + 8, B.wreg 0 3 pc0); (b + 9, B.ctrl 0 1); (b + 25, B.ctrl 0 2) ]
             @ List.map (fun (d, o) -> (b + d, o)) (try List.assoc k specials with Not_found -> []))
          segs))

let s_a = seg_stim segs [ (4, [ (14, B.push 0 1) ]); (8, [ (15, B.wcfg 0 0x10 0x1810) ]) ]

(* ---- stimuli added after the independent review (docs/plans/w4-n-pred1-review/review.md, ruling 38), same
   segment layout as wr-a ---- *)

(* wr-b: one over-fire case per segment, every one outside the fixed predicate.
   0 (0xFF00): 255 JMP ALWAYS,0 (0x0500), 0 PARK; from 255: the taken jump to 0 in b+11 (X4: not a wrap of 255 to 0,
     WRAP-001; not a retire at WE going to WS by the wrap, WRAP-002).
   1 (0x1410): 0x14 JMP ALWAYS,0x10 (0x0510), 0x10 PARK; from 0x14: taken to WS in b+11 (X4, WRAP-002); host WCFG WRAP
     0x1410 (the same value) in b+11 while it retires at WE (D-W008: WE unchanged).
   2 (0x1410): 255 JMP ALWAYS,0, 0 PARK; from 255: taken to 0 in b+11 (X4, WRAP-010).
   3 (0x1410): 0x14 PULL OSR; from 0x14: stalls from b+11 (TX empty); host WCFG WRAP 0x1810 in b+13, a stall cycle
     (D-W008: no next address used).
   4 (0x0530: WS 0x30 > WE 0x05): 0x20 NOP, 0x21 PARK; from 0x20: only a sequential retire (U-W006 reading B needs
     also a retire at WE).
   5 (0x1410): 0x20 JMP ALWAYS,0x14 (0x0514), 0x14 PARK; from 0x20: outside to WE only (U-W007 reading B needs also a
     jump from inside to outside).
   6 (0x1410): 255 WAIT ALWAYS,TR (0x4520), 1 PARK; from 255: met, n2 = 1 in b+11 (U-W012 reading B needs also the
     timeout path, n1 = 0). *)
let segs_b =
  [ (0xFF00, [ (255, 0x0500); (0, 0x6500) ], 255);
    (0x1410, [ (0x14, 0x0510); (0x10, 0x6500) ], 0x14);
    (0x1410, [ (255, 0x0500); (0, 0x6500) ], 255);
    (0x1410, [ (0x14, 0xC600) ], 0x14);
    (0x0530, [ (0x20, 0x2500); (0x21, 0x6500) ], 0x20);
    (0x1410, [ (0x20, 0x0514); (0x14, 0x6500) ], 0x20);
    (0x1410, [ (255, 0x4520); (1, 0x6500) ], 255) ]

let s_b = seg_stim segs_b [ (1, [ (11, B.wcfg 0 0x10 0x1410) ]); (3, [ (13, B.wcfg 0 0x10 0x1810) ]) ]

(* wr-c (D-W004, D-W005), WS = WE = 0x14 in every segment, from 0x14:
   0: WAIT !EV0 (0x7800, m = 00; EV0 = 0: met in b+11); 1: DELAY (0x6520, TR = 0: timeout path in b+11, slot n1 = WS);
   2: WAIT ALWAYS,TR (0x4520, m = 01: met in b+11, n2 = WS). WRAP-005 (timeout WAIT or POLL, both paths) first in
   segment 2; WRAP-004 (n2 = WS+1) never, since next(WS) = WS. *)
let segs_c = [ (0x1414, [ (0x14, 0x7800) ], 0x14); (0x1414, [ (0x14, 0x6520) ], 0x14); (0x1414, [ (0x14, 0x4520) ], 0x14) ]
let s_c = seg_stim segs_c []

(* wr-d (second review, docs/plans/w4-n-pred1-review2/review.md 2.4, 2.5; ruling 38 rules; 2026-11-22, before the
   predicate change), the wr-a segment layout; every case gives the same next address as linear flow or as the old
   value, so none hits:
   0 (0x0506: WS 0x06 = WE + 1 > WE 0x05): 0x05 NOP, 0x06 NOP, 0x07 PARK; from 0x05: the NOP at WE retires to WS = 0x06
     in b+11 (the same as p + 1), the NOP at 0x06 retires sequentially in b+12 (WRAP-006).
   1 (0x1415: WS 0x15 = WE + 1): 0x10-0x14 NOP, 0x15 PARK; from 0x10: the NOP at WE 0x14 retires in b+15 with a host
     WCFG WRAP 0x1815 in b+15: old next = WS = 0x15, new next = 0x15 (p is not the new WE) (WRAP-008).
   2 (0x1410): 0x14 JMP ALWAYS,0x10 (0x0510), 0x10 PARK; from 0x14: the taken jump at WE retires in b+11 with a host
     WCFG WRAP 0x1810 in b+11: the next address is the target under both values (WRAP-008). *)
let segs_d =
  [ (0x0506, [ (0x05, 0x2500); (0x06, 0x2500); (0x07, 0x6500) ], 0x05);
    (0x1415, [ (0x10, 0x2500); (0x11, 0x2500); (0x12, 0x2500); (0x13, 0x2500); (0x14, 0x2500); (0x15, 0x6500) ], 0x10);
    (0x1410, [ (0x14, 0x0510); (0x10, 0x6500) ], 0x14) ]

let s_d = seg_stim segs_d [ (1, [ (15, B.wcfg 0 0x10 0x1815) ]); (2, [ (11, B.wcfg 0 0x10 0x1810) ]) ]

let review2_expects : P.expect list = [ ex "wr-d" "WRAP-006" "-" P.Never; ex "wr-d" "WRAP-008" "-" P.Never ]

let new_expects : P.expect list =
  let b = ex "wr-b" and c = ex "wr-c" in
  let atc k d = P.First (row (base k + d)) in
  List.map (fun (bin, l) -> b bin l P.Never)
    [ ("WRAP-001", "-"); ("WRAP-002", "1-cycle"); ("WRAP-010", "-"); ("WRAP-008", "-"); ("WRAP-006", "-"); ("WRAP-007", "-");
      ("WRAP-012", "WAIT") ]
  @ [ c "WRAP-004" "-" P.Never; c "WRAP-005" "-" (atc 2 11) ]

let expects : P.expect list =
  let a = ex "wr-a" in
  let at k d = P.First (row (base k + d)) in
  [ a "WRAP-001" "-" (at 0 12); a "WRAP-002" "1-cycle" (at 0 13); a "WRAP-002" "stalled" (at 4 16);
    a "WRAP-003" "-" (at 1 14); a "WRAP-004" "-" (at 2 12); a "WRAP-005" "-" (at 14 11) (* corrected after the review (D-W005, both paths): segment 5 the met path, 14 the timeout path *);
    a "WRAP-006" "-" (at 15 11) (* corrected after the review (U-W006 reading B): segment 6 the sequential retire, 15 the retire at WE *);
    a "WRAP-007" "-" (at 16 11) (* corrected after the review (U-W007 reading B): segment 7 outside to WE, 16 inside to outside *); a "WRAP-008" "-" (at 8 15); a "WRAP-009" "-" (at 3 11); a "WRAP-010" "-" (at 13 12);
    a "WRAP-011" "WAIT" (at 9 11); a "WRAP-011" "POLL" (at 10 11); a "WRAP-012" "WAIT" (at 17 11); a "WRAP-012" "POLL" (at 18 11)
    (* both corrected after the review (U-W012 reading B, ruling 38): per class the met path (segments 11, 12: n2 = 1)
       and the timeout path (17, 18: slot n1 = 0) *) ]
  @ new_expects @ review2_expects

let plants : P.plant list =
  [ { P.plant = "wrap001-pc0-to-1"; target = "WRAP-001"; wrong = wrap001 ~pc0:true };
    { P.plant = "wrap009-met-path"; target = "WRAP-009"; wrong = wrap009 ~met_path:true } ]

(* wrap001 at PC 0 -> 1: segment 0's NOP at 0 retires in b+13, one row after the NOP at 255. wrap009 on the met
   path: segment 2's WAIT ALWAYS,TR met at WE in b+12 (WS 0x10 <> WE+1). *)
let predict =
  [ pr "wrap001-pc0-to-1" "wr-a" "WRAP-001" "-" (Some (row (base 0 + 12))) (Some (row (base 0 + 13)));
    pr "wrap009-met-path" "wr-a" "WRAP-009" "-" (Some (row (base 3 + 11))) (Some (row (base 2 + 12))) ]

let batch : P.batch = { P.batch = "b05-wrap"; preds; stims = [ ("wr-a", s_a); ("wr-b", s_b); ("wr-c", s_c); ("wr-d", s_d) ]; expects; plants }
