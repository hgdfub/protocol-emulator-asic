(* tools/lockstep/follow/fside.ml: a Cyclesim of the observer top for the observe-and-follow lockstep
   (docs/plans/w4-h-v2/README.md section 4; role 乙, 2026-11-21). Adapted from Lockstep_cyclesim.Cs_side.of_circuit
   (tools/lockstep/cyclesim/cs_side.ml): Config.trace_all; names resolved by exact Cyclesim name or by a unique
   "$<name>" suffix; registers and memories = the internal signals Cyclesim can read as such; power-up: every memory
   and register whose name ends in "_standin_mem" / "_standin_dout" filled from [seed]. Unlike Cs_side, the inputs are
   the chip's pads (rst_n, ui_in, uio_in), set by the caller; the lockstep side's [apply] is given by the caller. *)
open Hardcaml
module L = Lockstep

let ends_with ~suffix s =
  let n = String.length s and k = String.length suffix in
  n >= k && String.sub s (n - k) k = suffix

let contains ~sub s =
  let n = String.length s and k = String.length sub in
  let rec go i = i + k <= n && (String.sub s i k = sub || go (i + 1)) in
  go 0

type kind = Reg of Cyclesim.Reg.t | Mem of Cyclesim.Memory.t | Node of Cyclesim.Node.t | Plain

type t = {
  sim : Cyclesim.t_port_list;
  sigs : (Cyclesim.Traced.internal_signal * kind) list;
  find : string -> (Cyclesim.Traced.internal_signal * kind) option;
  in_ports : string list;
  out_ports : string list;
}

let create ?(seed = 1) (circuit : Circuit.t) : t =
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all circuit in
  let traced = Cyclesim.traced sim in
  let internals = traced.Cyclesim.Traced.internal_signals in
  let in_ports = List.map fst (Cyclesim.in_ports sim) in
  let out_ports = List.map fst (Cyclesim.out_ports sim) in
  let classify (s : Cyclesim.Traced.internal_signal) =
    match Cyclesim.lookup_mem sim s with
    | Some m -> Mem m
    | None -> (
        match Cyclesim.lookup_reg sim s with
        | Some r -> Reg r
        | None -> ( match Cyclesim.lookup_node sim s with Some n -> Node n | None -> Plain))
  in
  let sigs = List.map (fun (s : Cyclesim.Traced.internal_signal) -> (s, classify s)) internals in
  let find name =
    let has f (s, _) = List.exists f s.Cyclesim.Traced.mangled_names in
    match List.filter (has (fun n -> n = name)) sigs with
    | [ x ] -> Some x
    | _ :: _ :: _ -> None
    | [] -> ( match List.filter (has (ends_with ~suffix:("$" ^ name))) sigs with [ x ] -> Some x | _ -> None)
  in
  let cache = Hashtbl.create 512 in
  let find name =
    match Hashtbl.find_opt cache name with
    | Some r -> r
    | None -> let r = find name in Hashtbl.replace cache name r; r
  in
  let rng = Random.State.make [| seed |] in
  List.iter
    (fun ((s : Cyclesim.Traced.internal_signal), k) ->
       if List.exists (ends_with ~suffix:"_standin_mem") s.Cyclesim.Traced.mangled_names then
         match k with
         | Mem m -> for a = 0 to Cyclesim.Memory.memory_size m - 1 do Cyclesim.Memory.of_int m ~address:a (Random.State.int rng 0x10000) done
         | _ -> ())
    sigs;
  List.iter
    (fun ((s : Cyclesim.Traced.internal_signal), k) ->
       if List.exists (ends_with ~suffix:"_standin_dout") s.Cyclesim.Traced.mangled_names then
         match k with Reg r -> Cyclesim.Reg.of_int r (Random.State.int rng 0x10000) | _ -> ())
    sigs;
  Cyclesim.cycle_after_clock_edge sim;
  { sim; sigs; find; in_ports; out_ports }

let set t name v =
  if not (List.mem name t.in_ports) then invalid_arg ("Fside.set: no input port " ^ name);
  let r = Cyclesim.in_port t.sim name in
  let w = Bits.width !r in
  r := Bits.of_int ~width:w (v land ((1 lsl w) - 1))

let set_pads t ~rst_n ~ui ~uio = set t "rst_n" rst_n; set t "ui_in" ui; set t "uio_in" uio
let reset t = Cyclesim.reset t.sim
let settle t = Cyclesim.cycle_check t.sim; Cyclesim.cycle_before_clock_edge t.sim
let edge t = Cyclesim.cycle_at_clock_edge t.sim; Cyclesim.cycle_after_clock_edge t.sim

(* an output port before the clock edge *)
let out_before t name =
  if not (List.mem name t.out_ports) then invalid_arg ("Fside.out_before: no output port " ^ name);
  Bits.to_int !(Cyclesim.out_port ~clock_edge:Hardcaml.Side.Before t.sim name)

(* every register and memory: (first mangled name, width) *)
let all_registers t =
  List.filter_map
    (fun ((s : Cyclesim.Traced.internal_signal), k) ->
       match k with
       | Reg _ | Mem _ -> Some (List.hd s.Cyclesim.Traced.mangled_names, Signal.width s.Cyclesim.Traced.signal)
       | _ -> None)
    t.sigs
  |> List.sort_uniq compare

let read_internal t name =
  match t.find name with
  | Some (_, Node n) -> Some (Cyclesim.Node.to_int n)
  | Some (_, Reg r) -> Some (Cyclesim.Reg.to_int r)
  | _ -> None

(* the lockstep RTL side: [input_ports] = the observation points the mapping's input rows name (README section 5);
   [after_edge] runs after every clock edge, before the post-edge reads *)
let rtl ?(after_edge = fun () -> ()) t ~(mapping : L.Mapping.t) ~input_ports ~apply : L.Rtl.t =
  let sim = t.sim and find = t.find in
  let reg_array_regs m =
    let rec go s acc = let r = L.Mapping.reg_array_name m s in if find r <> None then go (s + 1) (r :: acc) else List.rev acc in
    go 0 []
  in
  let mapping_names =
    List.concat_map
      (fun (_, src) ->
         List.concat_map (fun n -> if L.Mapping.reg_array n <> None then reg_array_regs n else [ n ]) (L.Mapping.nodes src))
      mapping.L.Mapping.rows
    @ List.map fst mapping.L.Mapping.internal
  in
  let registers =
    let named = Hashtbl.create 64 in
    List.iter
      (fun n -> match find n with Some (s, (Reg _ | Mem _)) -> Hashtbl.replace named (List.hd s.Cyclesim.Traced.mangled_names) n | _ -> ())
      mapping_names;
    List.filter_map
      (fun ((s : Cyclesim.Traced.internal_signal), k) ->
         match k with
         | Reg _ | Mem _ ->
           let m = List.hd s.Cyclesim.Traced.mangled_names in
           Some (match Hashtbl.find_opt named m with Some n -> n | None -> m)
         | _ -> None)
      t.sigs
    |> List.sort_uniq compare
  in
  let port_width ports name = match List.assoc_opt name ports with Some r -> Some (Bits.width !r) | None -> None in
  let read edge name =
    if List.mem name t.out_ports then Some (Bits.to_int !(Cyclesim.out_port ~clock_edge:edge sim name))
    else if List.mem name t.in_ports then Some (Bits.to_int !(Cyclesim.in_port sim name))
    else read_internal t name
  in
  let mem name = match find name with Some (_, Mem m) -> Some m | _ -> None in
  { L.Rtl.side = "follow";
    registers;
    input_ports;
    resolves = (fun n -> List.mem n t.in_ports || List.mem n t.out_ports || find n <> None);
    width =
      (fun n ->
         match port_width (Cyclesim.in_ports sim) n with
         | Some w -> Some w
         | None -> (
             match port_width (Cyclesim.out_ports sim) n with
             | Some w -> Some w
             | None -> (match find n with Some (s, _) -> Some (Signal.width s.Cyclesim.Traced.signal) | None -> None)));
    apply;
    read_pre = read Hardcaml.Side.Before;
    edge = (fun () -> edge t; after_edge ());
    read_post = read Hardcaml.Side.After;
    read_mem =
      (fun n a ->
         if L.Mapping.reg_array n <> None then
           (if a < 0 then None else read_internal t (L.Mapping.reg_array_name n a))
         else
           match mem n with
           | Some m when a >= 0 && a < Cyclesim.Memory.memory_size m -> Some (Cyclesim.Memory.to_int m ~address:a)
           | _ -> None);
    mem_size =
      (fun n ->
         if L.Mapping.reg_array n <> None then (match List.length (reg_array_regs n) with 0 -> None | k -> Some k)
         else Option.map Cyclesim.Memory.memory_size (mem n)) }
