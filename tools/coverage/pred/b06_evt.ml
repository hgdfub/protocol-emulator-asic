(* Batch b06-evt: the 4 SIM bins of area EVT (W4-N role 己, 2026-11-21; contract tools/coverage/pred/README.md
   P.3-P.5). EVT(t+1) = (EVT & ~C) | S (isa 4.12): S, C from the EVTS / EVTC words retiring in t (rows 23, 24 of isa
   5.2, mask D[7:0]) and the host WEVT of t (data [7:0] set, [15:8] clear). *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Modelrun_model
open Pv

let hit b = if b then P.one else []
let any f = List.exists f cores

(* the EVT writers of the row: (set, clear) per source; a core under a per-core RESET is left out (isa 3.14.7) *)
let writers v =
  List.filter_map
    (fun i ->
       if retire v i && not (reset_op v i) then
         match word v i with
         | Some w when row_of w = Some 23 -> Some (w land 0xFF, 0)
         | Some w when row_of w = Some 24 -> Some (0, w land 0xFF)
         | _ -> None
       else None)
    cores
  @ (match wevt v with Some (s, c) -> [ (s, c) ] | None -> [])

(* EVT-001 (D-E001, ruling 38): set and clear masks from at least two cores and the host WEVT in one row, a set bit
   also cleared *)
let evt001 () v =
  let ws = writers v in
  let s = List.fold_left (fun a (x, _) -> a lor x) 0 ws and c = List.fold_left (fun a (_, y) -> a lor y) 0 ws in
  let host = wevt v <> None in
  hit (host && List.length ws - 1 >= 2 && s land c <> 0)

let evt002 ~swap () v =
  match op v with
  | Some o when typ o = 5 && o.Model.addr land 0x3FF = 0 && data o <> 0 ->
    let d = data o in
    let s, c = if swap then (d lsr 8, d land 0xFF) else (d land 0xFF, d lsr 8) in
    [ (if s <> 0 && c <> 0 then "both" else if s <> 0 then "set" else "clear") ]
  | _ -> []

(* a core reads EVT in this row: an EVTW in an execute cycle, or a condition EV0-EV7 (index 24-31) *)
let reads_evt v i = match word v i with Some w -> row_of w = Some 18 || (reads_cond w && cidx w >= 24) | None -> false

(* EVT-003: EVT changed at the edge before r, and all three cores read EVT in r (D-E003, ruling 38). [same_row]
   (plant): the change row itself *)
let evt003 ~same_row () =
  let prev = ref None in
  fun v ->
    let cur = if live v then bv v "EVT" else None in
    let changed =
      if same_row then (match cur, av v "EVT" with Some a, Some b -> a <> b | _ -> false)
      else (match !prev, cur with Some a, Some b -> a <> b | _ -> false)
    in
    prev := cur;
    hit (changed && List.for_all (reads_evt v) cores)

let preds : P.pred list =
  [ { P.id = "EVT-001"; cases = P.Single; make = evt001 };
    { P.id = "EVT-002"; cases = P.Labels [ "set"; "clear"; "both" ]; make = evt002 ~swap:false };
    { P.id = "EVT-003"; cases = P.Single; make = evt003 ~same_row:false };
    { P.id = "EVT-004"; cases = P.Single;
      make = (fun () v -> hit (any (fun i -> reset_op v i && retire v i && match word v i with Some w -> row_of w = Some 23 || row_of w = Some 24 | None -> false))) } ]

(* ev-a (Pv.row c = c + 3): core0 0 NOP, 1 EVTS EV0|EV1, 2 EVTW EV0, 3 PARK; core1 0 EVTC EV1, 1 EVTW EV2, 2 PARK;
   core2 0 EVTW EV0, 1 PARK (256-264). START core0 300 (refetch 301, NOP 302, EVTS 303), core1 301 (refetch 302, EVTC
   303), core2 302 (refetch 303, EVTW 304); host WEVT set EV2, clear EV0 in 303: S = 0x07, C = 0x03 in 303, EVT 0x07
   from 304, where the three EVTWs read it. Host WEVT set-only (EV4) 310, clear-only (EV4) 311. STOP core0 315 (PC 3);
   EVTS EV5 at 3 (316); START 317: refetch 318, EVTS retires 319 with a per-core RESET of core0 in 319. *)
let s_a =
  stim ~len:330
    (prog 0 0 256 [ 0x2500; 0xCC03; 0xC701; 0x6500 ]
     @ prog 1 0 260 [ 0xCD02; 0xC704; 0x6500 ]
     @ prog 2 0 263 [ 0xC701; 0x6500 ]
     @ [ (300, B.ctrl 0 1); (301, B.ctrl 1 1); (302, B.ctrl 2 1); (303, B.wevt ~set:0x04 ~clr:0x01); (310, B.wevt ~set:0x10 ~clr:0);
         (311, B.wevt ~set:0 ~clr:0x10); (315, B.ctrl 0 2); (316, B.wprog 0 3 0xCC20); (317, B.ctrl 0 1); (319, B.ctrl 0 4) ])

(* ---- stimulus added after the independent review (docs/plans/w4-n-pred1-review/review.md, ruling 38) ----
   ev-b: core0 0 EVTW EV0 (0xC701), 1 EVTS EV1 (0xCC02), 2 PARK; core1 0 EVTW EV0, 1 PARK (256-260); core2 never
   started. START core0 300 (refetch 301, EVTW stalls from 302), core1 301 (refetch 302, stalls from 303). Host WEVT
   set EV0 in 306: EV0 = 1 from 307, read there by core0 and core1 only (D-E003: not all cores). Core0's EVTS EV1
   retires 308 with a host WEVT clear EV1 in 308: one core and the host (D-E001: not several cores). *)
let s_b =
  stim ~len:330
    (prog 0 0 256 [ 0xC701; 0xCC02; 0x6500 ]
     @ prog 1 0 259 [ 0xC701; 0x6500 ]
     @ [ (300, B.ctrl 0 1); (301, B.ctrl 1 1); (306, B.wevt ~set:0x01 ~clr:0); (308, B.wevt ~set:0 ~clr:0x02) ])

let new_expects : P.expect list = let b = ex "ev-b" in [ b "EVT-001" "-" P.Never; b "EVT-003" "-" P.Never; b "EVT-002" "set" (P.First 309) ]

let expects : P.expect list =
  let a = ex "ev-a" in
  [ a "EVT-001" "-" (P.First 306); a "EVT-002" "both" (P.First 306); a "EVT-002" "set" (P.First 313); a "EVT-002" "clear" (P.First 314);
    a "EVT-003" "-" (P.First 307); a "EVT-004" "-" (P.First 322) ]
  @ new_expects

let plants : P.plant list =
  [ { P.plant = "evt002-bytes-swapped"; target = "EVT-002"; wrong = evt002 ~swap:true };
    { P.plant = "evt003-change-row"; target = "EVT-003"; wrong = evt003 ~same_row:true } ]

(* evt002 with the data bytes swapped: the set-only write of 310 reads as clear-only and the clear-only write of 311
   as set-only: "set" first in row 314. evt003 in the change row 303: no core reads EVT there (EVTS, EVTC, refetch):
   never. *)
let predict =
  [ pr "evt002-bytes-swapped" "ev-a" "EVT-002" "set" (Some 313) (Some 314);
    pr "evt003-change-row" "ev-a" "EVT-003" "-" (Some 307) None ]

let batch : P.batch = { P.batch = "b06-evt"; preds; stims = [ ("ev-a", s_a); ("ev-b", s_b) ]; expects; plants }
