(* The Cyclesim RTL side (tools/lockstep/README.md section H.6). A Cyclesim of any circuit (Config.trace_all),
   presented as Lockstep.Rtl.t: inputs bound by the mapping's input rows, names resolved by exact Cyclesim
   name or by a unique "$<name>" suffix, registers and memories = the internal signals Cyclesim can read as
   such. Reset (README H.4): Cyclesim.reset before the first row of every reset block, rst_sync_n = 0 in every
   row of the block. *)
open Hardcaml
module L = Lockstep

let sp = Printf.sprintf

let standins = [ "good"; "comb_read"; "ren_no_hold"; "no_write_through" ]

let variant = function
  | "good" -> Protoemu_rtl.Sram.Standin_variant.Good
  | "comb_read" -> Protoemu_rtl.Sram.Standin_variant.Comb_read
  | "ren_no_hold" -> Protoemu_rtl.Sram.Standin_variant.Ren_no_hold
  | "no_write_through" -> Protoemu_rtl.Sram.Standin_variant.No_write_through
  | s -> invalid_arg (sp "unknown stand-in variant %S (%s)" s (String.concat ", " standins))

let ends_with ~suffix s =
  let n = String.length s and k = String.length suffix in
  n >= k && String.sub s (n - k) k = suffix

type kind = Reg of Cyclesim.Reg.t | Mem of Cyclesim.Memory.t | Node of Cyclesim.Node.t | Plain

let of_circuit ?(seed = 1) ?(async_reset_emulation = true) ?dout_preset ~(mapping : L.Mapping.t) (circuit : Circuit.t) : L.Rtl.t =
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
  (* exact name, else the unique signal with a "$name" suffix *)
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
  (* power-up: every stand-in memory and dout register filled from [seed] (test/rtl/powerup.ml); under a stimulus's
     dout_preset D every dout register holds D instead, the memories as without it (README H.2, H.6; W4 checker fixes 2,
     ruling 38, bin RUN-032) *)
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
         match k with
         | Reg r -> Cyclesim.Reg.of_int r (match dout_preset with Some d -> d | None -> Random.State.int rng 0x10000)
         | _ -> ())
    sigs;
  Cyclesim.cycle_after_clock_edge sim;
  (* a register-array FIFO storage MEM_<k> (MAPPING.md section 3): its registers MEM_0, MEM_1, ... as far as they
     resolve (README H.6) *)
  let reg_array_regs m =
    let rec go s acc = let r = L.Mapping.reg_array_name m s in if find r <> None then go (s + 1) (r :: acc) else List.rev acc in
    go 0 []
  in
  (* the names the mapping uses, for the register list *)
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
      sigs
    |> List.sort_uniq compare
  in
  let port_width ports name = match List.assoc_opt name ports with Some r -> Some (Bits.width !r) | None -> None in
  let set name v =
    if List.mem name in_ports then
      let r = Cyclesim.in_port sim name in
      let w = Bits.width !r in
      r := Bits.of_int ~width:w (v land ((1 lsl w) - 1))
  in
  let inp = mapping.L.Mapping.inputs in
  let read_internal name =
    match find name with
    | Some (_, Node n) -> Some (Cyclesim.Node.to_int n)
    | Some (_, Reg r) -> Some (Cyclesim.Reg.to_int r)
    | _ -> None
  in
  (* README H.11 "Bit select" (W4-J fix round, 2026-11-22): P[i] of an input or output port P, 0 <= i < width(P) *)
  let port_bit name =
    match L.Mapping.bit_select name with
    | Some (p, i) -> (
        match port_width (Cyclesim.in_ports sim) p, port_width (Cyclesim.out_ports sim) p with
        | Some w, _ | None, Some w -> if i < w then Some (p, i) else None
        | None, None -> None)
    | None -> None
  in
  let port_value edge p =
    if List.mem p out_ports then !(Cyclesim.out_port ~clock_edge:edge sim p) else !(Cyclesim.in_port sim p)
  in
  let read edge name =
    if List.mem name out_ports then Some (Bits.to_int !(Cyclesim.out_port ~clock_edge:edge sim name))
    else if List.mem name in_ports then Some (Bits.to_int !(Cyclesim.in_port sim name))
    else
      match port_bit name with
      | Some (p, i) -> Some (Bits.to_int (Bits.select (port_value edge p) i i))
      | None -> read_internal name
  in
  let mem name = match find name with Some (_, Mem m) -> Some m | _ -> None in
  { L.Rtl.side = "cyclesim";
    registers;
    input_ports = in_ports;
    resolves = (fun n -> List.mem n in_ports || List.mem n out_ports || find n <> None || port_bit n <> None);
    width =
      (fun n ->
         if port_bit n <> None then Some 1
         else
         match port_width (Cyclesim.in_ports sim) n with
         | Some w -> Some w
         | None -> (
             match port_width (Cyclesim.out_ports sim) n with
             | Some w -> Some w
             | None -> (match find n with Some (s, _) -> Some (Signal.width s.Cyclesim.Traced.signal) | None -> None)));
    apply =
      (fun ~row:_ ~rst ~first ~m ~op ->
         if first && async_reset_emulation then Cyclesim.reset sim;
         Option.iter (fun n -> set n (if rst = L.Stim.Run then 1 else 0)) inp.L.Mapping.rst_sync_n;
         Option.iter (fun n -> set n m) inp.L.Mapping.m;
         (match inp.L.Mapping.op with
          | Some (v, t, a, d) ->
            (match op with
             | Some (o : Modelrun_model.Model.op) ->
               set v 1; set t o.Modelrun_model.Model.typ; set a o.Modelrun_model.Model.addr; set d o.Modelrun_model.Model.data
             | None -> set v 0; set t 0; set a 0; set d 0)
          | None -> ());
         List.iter (fun n -> set n 0) inp.L.Mapping.zeros;
         Cyclesim.cycle_check sim;
         Cyclesim.cycle_before_clock_edge sim);
    read_pre = read Side.Before;
    edge =
      (fun () ->
         Cyclesim.cycle_at_clock_edge sim;
         Cyclesim.cycle_after_clock_edge sim);
    read_post = read Side.After;
    read_mem =
      (fun n a ->
         if L.Mapping.reg_array n <> None then
           (if a < 0 then None else read_internal (L.Mapping.reg_array_name n a))
         else
           match mem n with
           | Some m when a >= 0 && a < Cyclesim.Memory.memory_size m -> Some (Cyclesim.Memory.to_int m ~address:a)
           | _ -> None);
    mem_size =
      (fun n ->
         if L.Mapping.reg_array n <> None then (match List.length (reg_array_regs n) with 0 -> None | k -> Some k)
         else Option.map Cyclesim.Memory.memory_size (mem n)) }

(* --core-variant V (README H.6, W4-REG1 2026-11-22; hw/README.md 19.1): a planted core or wiring defect built into the
   --rtl cyclesim chip, in the syntax of the core bench (test/lockstep/core/core_bench.ml variant_of_string): "good",
   "core=<name>" (the Core.Variant values of hw/README.md 15.8 and 15.9.6 under test/rtl's names) or "wiring=<name>"
   (Core_units.Wiring.planted) *)
let planted_core =
  let module C = Protoemu_rtl.Core.Variant in
  [ ("wrap_ignored", C.Wrap_ignored); ("step_no_halt", C.Step_no_halt); ("reset_keeps_evt", C.Reset_keeps_evt);
    ("trap_gates_ren", C.Trap_gates_ren); ("stalling_on_trap", C.Stalling_on_trap); ("alu_sub_swapped", C.Alu_sub_swapped);
    ("djnz_x_ne_0", C.Djnz_x_ne_0); ("jk_swapped", C.Jk_swapped); ("ext_off_by_one", C.Ext_off_by_one);
    ("setx_no_oe", C.Setx_no_oe); ("evt_clear_wins", C.Evt_clear_wins); ("fw_beats_host", C.Fw_beats_host);
    ("mov_osr_keeps_cnt", C.Mov_osr_keeps_cnt); ("pull_ignores_txne", C.Pull_ignores_txne) ]

let core_variant_names =
  ("good" :: List.map (fun (n, _) -> "core=" ^ n) planted_core)
  @ List.map (fun (n, _) -> "wiring=" ^ n) Protoemu_rtl.Core_units.Wiring.planted

let core_variants_of_string s =
  let module CU = Protoemu_rtl.Core_units in
  let good = CU.Variants.good in
  let unknown () =
    Error
      (sp "unknown --core-variant %s (good, core=<%s>, wiring=<%s>)" s (String.concat "|" (List.map fst planted_core))
         (String.concat "|" (List.map fst CU.Wiring.planted)))
  in
  if s = "good" then Ok good
  else
    match String.index_opt s '=' with
    | None -> unknown ()
    | Some i -> (
        let k = String.sub s 0 i and v = String.sub s (i + 1) (String.length s - i - 1) in
        match k with
        | "core" -> (match List.assoc_opt v planted_core with Some c -> Ok { good with CU.Variants.core = c } | None -> unknown ())
        | "wiring" -> (match List.assoc_opt v CU.Wiring.planted with Some w -> Ok { good with CU.Variants.wiring = w } | None -> unknown ())
        | _ -> unknown ())

(* --rtl cyclesim (README H.6, since 2026-11-21, W4-G G2): the boundary of hw/README.md 16.3, Boundary.circuit
   (flattened, name protoemu_boundary, inputs clock, rst_sync_n, ext, op_valid, op_type, op_addr, op_data), with the
   stand-in variant [standin] as its storage and [core_variants] (default Core_units.Variants.good, W4-REG1) passed to
   Boundary.circuit ~core_variants (hw/README.md 19.1) *)
let boundary_circuit ?(standin = "good") ?core_variants ?boundary_variant () =
  Protoemu_rtl.Boundary.circuit ?variant:boundary_variant ~storage:(Protoemu_rtl.Sram.Impl.Standin (variant standin)) ?core_variants ()

let boundary ?seed ?standin ?core_variants ?boundary_variant ?dout_preset ~mapping () =
  of_circuit ?seed ?dout_preset ~mapping (boundary_circuit ?standin ?core_variants ?boundary_variant ())

(* --boundary-variant V (README H.11, W4-J 2026-11-22): "good" or a planted wiring defect of Boundary.Variant.planted
   (hw/README.md 16.9.5), built into the --rtl cyclesim boundary as vgen.exe builds it into the Verilator one *)
let boundary_variant_of_string s =
  if s = "good" then Ok Protoemu_rtl.Boundary.Variant.Good
  else
    match List.assoc_opt s Protoemu_rtl.Boundary.Variant.planted with
    | Some v -> Ok v
    | None ->
      Error (sp "unknown --boundary-variant %s (good, %s)" s (String.concat ", " (List.map fst Protoemu_rtl.Boundary.Variant.planted)))

(* --rtl cyclesim-g1 (README H.6): the deprecated G1 compatibility wrapper Stubs.Boundary (hw/README.md 16.9.5: every
   OP input an unfoldable 0; inputs clock, rst_sync_n, ext, trace, frame), the circuit --rtl cyclesim built until
   2026-11-21; kept for the harness's own cases that need a side without OP ports *)
let boundary_g1_circuit ?(standin = "good") () =
  let module B = Protoemu_rtl.Stubs.Boundary in
  let module C = Circuit.With_interface (B.I) (B.O) in
  let scope = Scope.create ~flatten_design:true () in
  C.create_exn ~name:"protoemu_boundary" (B.create (Protoemu_rtl.Sram.Impl.Standin (variant standin)) scope)

let boundary_g1 ?seed ?standin ?dout_preset ~mapping () = of_circuit ?seed ?dout_preset ~mapping (boundary_g1_circuit ?standin ())
