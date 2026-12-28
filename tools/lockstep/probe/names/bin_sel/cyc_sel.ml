(* W4-A2 task 4, observation only: instead of Cyclesim.Config.trace_all (every internal signal kept), keep only
   signals that carry a name. Do the named registers stay reachable by lookup_reg_by_name, and which internal
   signals remain? Prints LOOKUP lines; exit 0. *)
open! Base
open Hardcaml
open Lockstep_probe_names

let () =
  let circuit, _ = Probe_names.circuit ~flatten:true () in
  let named s = not (List.is_empty (Signal.names s)) in
  let config = { Cyclesim.Config.default with is_internal_port = Some named } in
  let sim = Cyclesim.create ~config circuit in
  List.iter [ "cnt"; "acc"; "flag"; "u_sub$sreg" ] ~f:(fun nm ->
    Stdio.printf "LOOKUP is_internal_port=named lookup_reg_by_name %S -> %s\n" nm
      (if Option.is_some (Cyclesim.lookup_reg_by_name sim nm) then "Some" else "None"));
  let internal =
    List.concat_map (Cyclesim.traced sim).Cyclesim.Traced.internal_signals ~f:(fun s ->
      s.Cyclesim.Traced.mangled_names)
  in
  Stdio.printf "LOOKUP is_internal_port=named internal signal names: %s\n" (String.concat ~sep:" " internal)
;;
