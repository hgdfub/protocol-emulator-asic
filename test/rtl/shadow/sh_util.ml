(* Helpers of the W6-B1 shadow-unit tests (test/rtl/shadow/): assertions, the RESULT line, Cyclesim port and
   register access by name. Written for this directory (the same contract as test/rtl/check.ml and lookup.ml:
   one "ASSERT FAIL: ..." line per failed check, at most 40 printed, and one final line
   "RESULT <name>: checks=N failures=M PASS|FAIL"; exit 0 iff M = 0, 1 otherwise, 2 on a usage error). *)

open Hardcaml

let failures = ref 0
let checks = ref 0
let test_name = ref "?"

let start name =
  test_name := name;
  Printf.printf "== %s\n%!" name
;;

let check cond fmt =
  incr checks;
  if cond
  then Printf.ikfprintf (fun () -> ()) () fmt
  else
    Printf.ksprintf
      (fun msg ->
        incr failures;
        if !failures <= 40 then Printf.printf "ASSERT FAIL: %s\n%!" msg)
      fmt
;;

(* stimulus-strength check: a green run must have exercised the named situation *)
let covered name count =
  check (count > 0) "coverage: %s never happened (stimulus too weak)" name;
  Printf.printf "   cover %-52s %d\n%!" name count
;;

let finish () =
  Printf.printf
    "RESULT %s: checks=%d failures=%d %s\n%!"
    !test_name
    !checks
    !failures
    (if !failures = 0 then "PASS" else "FAIL");
  exit (if !failures = 0 then 0 else 1)
;;

let usage_error fmt = Printf.ksprintf (fun msg -> prerr_endline msg; exit 2) fmt
let mask w = if w >= 62 then -1 else (1 lsl w) - 1
let bit v k = (v lsr k) land 1
let b2i b = if b then 1 else 0

(* ---- a Cyclesim simulation driven through a port table ---- *)

type sim =
  { sim : Cyclesim.t_port_list
  ; ins : (string, Bits.t ref) Hashtbl.t
  ; outs : (string * Bits.t ref) list
  ; tag : string
  }

(* [inputs]: every input the good circuit must read; a missing one is noted (a planted defect may drop a port,
   lessons-rtl item 4) and is an assertion failure on the good circuit *)
let make ~tag ~good ~inputs circuit =
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all circuit in
  let ins = Hashtbl.of_seq (List.to_seq (Cyclesim.in_ports sim)) in
  let miss = List.filter (fun n -> not (Hashtbl.mem ins n)) inputs in
  if miss <> [] then Printf.printf "   note: inputs not read by this circuit: %s\n%!" (String.concat " " miss);
  if good then check (miss = []) "%s: inputs missing from the good circuit: %s" tag (String.concat " " miss);
  { sim; ins; outs = Cyclesim.out_ports ~clock_edge:Before sim; tag }
;;

let set s name w v =
  match Hashtbl.find_opt s.ins name with
  | Some r -> r := Bits.of_int ~width:w (v land mask w)
  | None -> ()
;;

let has_out s name = List.mem_assoc name s.outs

let get s name =
  match List.assoc_opt name s.outs with
  | Some r -> Bits.to_int !r
  | None ->
    check false "%s: no output %s" s.tag name;
    0
;;

let get_slice s name ~lo ~w =
  match List.assoc_opt name s.outs with
  | Some r when Bits.width !r >= lo + w -> Bits.to_int (Bits.select !r (lo + w - 1) lo)
  | Some _ ->
    check false "%s: output %s narrower than %d bits" s.tag name (lo + w);
    0
  | None ->
    check false "%s: no output %s" s.tag name;
    0
;;

let before s =
  Cyclesim.cycle_check s.sim;
  Cyclesim.cycle_before_clock_edge s.sim
;;

let edge s =
  Cyclesim.cycle_at_clock_edge s.sim;
  Cyclesim.cycle_after_clock_edge s.sim
;;

let module_reset s =
  set s "rst_sync_n" 1 0;
  Cyclesim.reset s.sim;
  for _ = 1 to 2 do
    before s;
    edge s
  done;
  set s "rst_sync_n" 1 1
;;

(* internal signals by name: exactly [name] or "<path>$<name>" (flattened scopes) *)
let matches ~name n =
  String.equal n name
  || (String.length n > String.length name
      && String.equal (String.sub n (String.length n - String.length name - 1) (String.length name + 1)) ("$" ^ name))
;;

let find s name =
  List.filter
    (fun (t : Cyclesim.Traced.internal_signal) -> List.exists (matches ~name) t.mangled_names)
    (Cyclesim.traced s.sim).Cyclesim.Traced.internal_signals
;;

let read_signal s t =
  match Cyclesim.lookup_node s.sim t with
  | Some n -> Some (Cyclesim.Node.to_int n)
  | None ->
    (match Cyclesim.lookup_reg s.sim t with
     | Some r -> Some (Cyclesim.Reg.to_int r)
     | None -> None)
;;

let node_opt s name =
  match find s name with
  | [ t ] -> read_signal s t
  | _ -> None
;;

(* the value of the one signal [name]; an assertion failure (and -1) if there is not exactly one *)
let node s name =
  match node_opt s name with
  | Some v -> v
  | None ->
    check false "%s: no unique signal %s" s.tag name;
    -1
;;

let exists_signal s name = find s name <> []
