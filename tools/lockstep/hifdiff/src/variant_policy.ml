(* Variant_policy (W7-HDX, role 乙, 2026-12-12; docs/plans/w4-i/diff/README.md section 9). See variant_policy.mli. *)

let excluded =
  [ ( "comb_ref",
      "not a defect: hw/README.md 23.6 (cd8edb4b) 'Comb_ref: the OP bus and the five strobes computed in their own \
       cycle exactly as before W6-T1 (17.8): the reference of 23.7'; 23.5 wants every output equal to the good \
       build's in every cycle; host_if.ml Variant comment 'not a defect'" ) ]

let is_excluded v = List.mem_assoc v excluded
let defects names = List.filter (fun v -> not (is_excluded v)) names
