(* Internal state of a Cyclesim simulation by name (needs Cyclesim.Config.trace_all). With a flattened
   scope Hardcaml names a signal "<instance path>$<name>"; [find sim name] returns the signals one of
   whose mangled names is [name] or ends in "$" ^ [name]. *)
open! Base
open Hardcaml

let matches ~name n = String.equal n name || String.is_suffix n ~suffix:("$" ^ name)

let find sim name =
  List.filter (Cyclesim.traced sim).Cyclesim.Traced.internal_signals ~f:(fun s ->
    List.exists s.Cyclesim.Traced.mangled_names ~f:(matches ~name))
;;

(* signals with a mangled name ending in [suffix] (any prefix) *)
let find_suffix sim suffix =
  List.filter (Cyclesim.traced sim).Cyclesim.Traced.internal_signals ~f:(fun s ->
    List.exists s.Cyclesim.Traced.mangled_names ~f:(String.is_suffix ~suffix))
;;

let name_of (s : Cyclesim.Traced.internal_signal) = String.concat ~sep:"," s.mangled_names

let read_signal sim s =
  match Cyclesim.lookup_node sim s with
  | Some n -> Some (Cyclesim.Node.to_int n)
  | None ->
    (match Cyclesim.lookup_reg sim s with
     | Some r -> Some (Cyclesim.Reg.to_int r)
     | None -> None)
;;

(* the value of the one signal called [name]; None when there is not exactly one or it cannot be read *)
let value sim name =
  match find sim name with
  | [ s ] -> read_signal sim s
  | _ -> None
;;
