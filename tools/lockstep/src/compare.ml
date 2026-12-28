(* Rule helpers of the comparator (README H.5). *)
open Modelrun_model

let sext ~width x =
  let m = x land ((1 lsl width) - 1) in
  if m land (1 lsl (width - 1)) <> 0 then m - (1 lsl width) else m

let value ex name = match List.assoc_opt name ex with Some (Model.V x) -> Some x | _ -> None

let nco_per ex ~core =
  match value ex (Printf.sprintf "core%d.CFG.0x03" core), value ex (Printf.sprintf "core%d.CFG.0x02" core) with
  | Some h, Some l -> Some (((h land 0xFF) lsl 16) lor l)
  | _ -> None

let expected_r ex ~core =
  match nco_per ex ~core, value ex (Printf.sprintf "core%d.ACC" core) with
  | Some p, Some acc -> Some (max p 0x100 - acc)
  | _ -> None

let model_logical name x = if name = "LATCH.ERR" then sext ~width:9 x else x

let is_core_field ~field name =
  String.length name > 6 && String.sub name 0 4 = "core" && name.[5] = '.'
  && (let l = String.sub name 6 (String.length name - 6) in
      String.length l > String.length field && String.sub l 0 (String.length field) = field)

(* README H.5 rule 14 since W6-C4 (2026-12-01; plan W6 W定2, rulings W6-15 and W6-27 (3); docs/plans/w6-c4/README.md
   section 2): core1's and core2's SHD.* and LEARN.* are asserted 0 (no shadow unit, isa §8.2.3). core0's SHD.* and
   LEARN.* (the W6-B1 and W6-B2 registers) and core0 in SHADOW with any CHECK and LEARN are compared like every other
   row. (W6-C1 to W6-C4: core0's LEARN.* were asserted 0 too, and a row with core0 in SHADOW, LEARN = 1 and CHECK <> 0
   was INVALID; W4 plan 定3 before W6-C1: also SHADOW with CHECK <> 0 and every SHD.*.) *)
let d3_violation ex =
  let core0 n = String.length n > 5 && String.sub n 0 5 = "core0" in
  List.find_map
    (fun (n, f) ->
       match f with
       | Model.V x when x <> 0 && (is_core_field ~field:"SHD." n || is_core_field ~field:"LEARN." n) && not (core0 n) ->
         Some (Printf.sprintf "定3: %s = 0x%X (no shadow unit on that core; must be 0)" n x)
       | _ -> None)
    ex

let dout_core name =
  if String.length name = 10 && String.sub name 0 4 = "core" && String.sub name 5 5 = ".DOUT" then
    Some (Char.code name.[4] - Char.code '0')
  else None

let x_problems ex ~window =
  List.filter_map
    (fun (n, f) ->
       match f with
       | Model.NM -> Some (Printf.sprintf "NM (not modelled) in %s (rule 3)" n)
       | Model.X -> (
           match dout_core n with
           | Some c when c >= 0 && c < Array.length window && window.(c) -> None
           | Some _ -> Some (Printf.sprintf "X in %s outside its window (rule 2)" n)
           | None -> Some (Printf.sprintf "X in %s (rule 3: X only in DOUT)" n))
       | Model.V _ -> None)
    ex
