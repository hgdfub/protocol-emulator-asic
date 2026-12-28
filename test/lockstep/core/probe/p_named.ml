(* Unit_o.named and the output names the bench reads: ren, addr, div_fw_event *)
let f (u : Hardcaml.Signal.t Protoemu_rtl.Core_units.Unit_o.t) = List.map fst (Protoemu_rtl.Core_units.Unit_o.named u)
