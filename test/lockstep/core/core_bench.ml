(* The W4-D V2 core bench (role 乙, 2026-11-20). Contract: docs/plans/w4-d-v2/README.md section 8 (written before this
   code). Test code, outside hw/: it builds the D3 core units through their entry point (hw/README.md 15.10,
   Protoemu_rtl.Core_units.create), the program-macro stand-ins (hw/README.md 3.4, Sram.Prog, variant Good) and the
   program-port multiplexer of isa §3.3.3 (L1680-1696 at s13-w4a); an environment computed from the stimulus row and
   the state of its own model instance before the row drives the unit inputs that W4-G will drive (README 8.3); the
   latch input of each unit follows isa §8.9.3 (L7477-7487) with the model's LATCH state (ruling 16). The bench is a
   Lockstep.Rtl.t side "bench" (tools/lockstep/README.md H.6): its static part is the harness's own
   Lockstep_cyclesim.Cs_side.of_circuit of the bench circuit, its dynamic part a second Cyclesim of the same circuit
   that also drives the environment ports. *)
open Hardcaml
open Modelrun_model
module L = Lockstep
module CU = Protoemu_rtl.Core_units
module Sram = Protoemu_rtl.Sram
module Core = Protoemu_rtl.Core

let sp = Printf.sprintf

exception Out_of_scope of string

let oos fmt = Printf.ksprintf (fun m -> raise (Out_of_scope m)) fmt

(* ------------------------------------------------------------------ the bench mapping (README 8.4) *)
let port_node n f = sp "prog%d_%s" n (String.lowercase_ascii f)

let mapping =
  let d = L.Mapping.default in
  { d with
    L.Mapping.rows =
      List.map
        (fun (item, src) ->
           match String.split_on_char '.' item with
           | [ "port"; n; f ] -> (item, L.Mapping.Node (port_node (int_of_string n) f))
           | _ -> (item, src))
        d.L.Mapping.rows }

(* ------------------------------------------------------------------ planted defects (README 8.6, 8.7) *)
(* the Core.Variant values of hw/README.md 15.8 and 15.9.6 under the names test/rtl's runner prints *)
let core_variants =
  [ ("wrap_ignored", Core.Variant.Wrap_ignored); ("step_no_halt", Core.Variant.Step_no_halt);
    ("reset_keeps_evt", Core.Variant.Reset_keeps_evt); ("trap_gates_ren", Core.Variant.Trap_gates_ren);
    ("stalling_on_trap", Core.Variant.Stalling_on_trap); ("alu_sub_swapped", Core.Variant.Alu_sub_swapped);
    ("djnz_x_ne_0", Core.Variant.Djnz_x_ne_0); ("jk_swapped", Core.Variant.Jk_swapped);
    ("ext_off_by_one", Core.Variant.Ext_off_by_one); ("setx_no_oe", Core.Variant.Setx_no_oe);
    ("evt_clear_wins", Core.Variant.Evt_clear_wins); ("fw_beats_host", Core.Variant.Fw_beats_host);
    ("mov_osr_keeps_cnt", Core.Variant.Mov_osr_keeps_cnt); ("pull_ignores_txne", Core.Variant.Pull_ignores_txne) ]

let core_variant_names = List.map fst core_variants
let wiring_variant_names = List.map fst CU.Wiring.planted

let variant_of_string s =
  let good = CU.Variants.good in
  let unknown () = failwith (sp "unknown variant %S (good, core=<%s>, wiring=<%s>)" s (String.concat "|" core_variant_names) (String.concat "|" wiring_variant_names)) in
  if s = "good" then good
  else
    match String.index_opt s '=' with
    | None -> unknown ()
    | Some i -> (
        let k = String.sub s 0 i and v = String.sub s (i + 1) (String.length s - i - 1) in
        match k with
        | "core" -> (match List.assoc_opt v core_variants with Some c -> { good with CU.Variants.core = c } | None -> unknown ())
        | "wiring" -> (match List.assoc_opt v CU.Wiring.planted with Some w -> { good with CU.Variants.wiring = w } | None -> unknown ())
        | _ -> unknown ())

type env_fault = Wprog_dropped | Op_core_swap | Latch_never

let env_faults = [ ("wprog_dropped", Wprog_dropped); ("op_core_swap", Op_core_swap); ("latch_never", Latch_never) ]
let env_fault_names = List.map fst env_faults

let env_fault_of_string s =
  match List.assoc_opt s env_faults with
  | Some f -> f
  | None -> failwith (sp "unknown environment fault %S (%s)" s (String.concat ", " env_fault_names))

(* ------------------------------------------------------------------ the environment (README 8.3) *)
type env = {
  core : (string * int) list array;
  host_set : int;
  host_clr : int;
  wr : (int * int) option array;
  latch_full : bool;
}

let idle () = { core = Array.make 3 []; host_set = 0; host_clr = 0; wr = Array.make 3 None; latch_full = false }

(* scope rule D3 (README section 3): the core inputs the bench ties to 0 must be 0 in the model *)
let guard_state (s : Model.t) =
  Array.iteri
    (fun n (c : Model.core) ->
       let bad =
         List.filter_map
           (fun (name, b) -> if b then Some name else None)
           [ ("PIDREG", c.Model.pidreg <> 0); ("CRC_OK", c.Model.crc_ok); ("STUFF_ERR", c.Model.stuff_err); ("PKT_EOP", c.Model.pkt_eop);
             ("BARE_EOP", c.Model.bare_eop); ("INIT_HOLD", c.Model.ih.Model.active); ("MODE", c.Model.shadow);
             (* engine V2 (README 8.16): the engine Env fields are tied 0 *)
             ("RXBIT", c.Model.rxbit <> 0); ("BE_CTL.TX_EN", c.Model.cfg.(0x08) land 1 <> 0);
             ("BE_CTL.RX_EN", c.Model.cfg.(0x08) land 2 <> 0); ("BE_PINS.PKT_MODE", c.Model.cfg.(0x13) land 0x20 <> 0) ]
       in
       if bad <> [] then
         oos "core%d: %s not 0 in the model before cycle %d (scope rule D3: the bench ties these core inputs to 0)" n (String.concat ", " bad)
           s.Model.counter)
    s.Model.cores;
  if s.Model.vis_prev <> 0 || s.Model.rbe1 <> 0 || s.Model.rbe2 <> 0 then
    oos "VIS_PREV = 0x%X, RBE1 = 0x%X, RBE2 = 0x%X in the model before cycle %d (scope rule D3: VIS and VIS_PREV are tied to 0)" s.Model.vis_prev
      s.Model.rbe1 s.Model.rbe2 s.Model.counter

let environment ?env_fault (s : Model.t) ~rst ~m ~op =
  let latch_never = env_fault = Some Latch_never in
  if rst || s.Model.stopped <> None then { (idle ()) with latch_full = latch_never }
  else begin
    if m <> 0 then oos "M = 0x%04X in cycle %d (scope rule D1: VIS is tied to 0 in the bench)" m s.Model.counter;
    guard_state s;
    let eff = match op with Some o when not s.Model.scrub_active -> Model.check_op s o | _ -> Model.ONone in
    let raw = match op with Some (o : Model.op) -> o.Model.data land 0xFFFF | None -> 0 in
    let core = Array.make 3 [] and wr = Array.make 3 None and host = ref (0, 0) in
    let nz l = List.filter (fun (_, v) -> v <> 0) l in
    if s.Model.scrub_active then Array.fill wr 0 3 (Some (s.Model.scrub_addr, 0));
    (match eff with
     | Model.ONone | Model.OReject -> ()
     | Model.OProg (n, pc, w) -> if env_fault <> Some Wprog_dropped then wr.(n) <- Some (pc, w)
     | Model.OStart (n, false) -> core.(n) <- [ ("op_start", 1) ]
     | Model.OStart (n, true) -> core.(n) <- [ ("op_step", 1) ]
     | Model.OStop n -> core.(n) <- [ ("op_stop", 1) ]
     | Model.OReset n -> core.(n) <- [ ("op_reset", 1) ]
     | Model.OCfg (n, a, _) -> core.(n) <- nz [ ("wcfg", 1); ("wcfg_addr", a); ("wcfg_data", raw) ]
     | Model.OPush (n, d) -> core.(n) <- nz [ ("push_tx", 1); ("push_data", d) ]
     | Model.OPop n -> core.(n) <- [ ("pop_rx", 1) ]
     | Model.OReg (n, i, d) -> core.(n) <- nz [ ("op_wr", 1); ("op_wr_idx", i); ("op_wr_data", d) ]
     | Model.OEvt (st, cl) -> host := (st, cl)
     | Model.OChip (a, _) -> oos "chip configuration write 0x%02X accepted in cycle %d (scope rule D2: chip OPs are W4-G's)" a s.Model.counter
     | Model.OClearLatch -> oos "latch clear accepted in cycle %d (scope rule D2: the latch is W4-G's)" s.Model.counter
     | Model.OMode (n, _) -> oos "MODE write of core %d accepted in cycle %d (scope rule D2: MODE is W4-G/W6's)" n s.Model.counter
     | Model.OErrClr _ -> oos "ERR_CLR write accepted in cycle %d (scope rule D2)" s.Model.counter);
    if env_fault = Some Op_core_swap then begin
      let t = core.(0) in
      core.(0) <- core.(1);
      core.(1) <- t
    end;
    { core; host_set = fst !host; host_clr = snd !host; wr; latch_full = latch_never || s.Model.latch.Model.kind <> 0 }
  end

(* ------------------------------------------------------------------ the bench circuit (README 8.2) *)
let env_port n f = sp "env%d_%s" n f

(* the Env fields the environment drives (README 8.3): the OP strobes, and the stub-owned fields at 0 *)
let op_fields =
  [ "op_start"; "op_stop"; "op_step"; "op_reset"; "op_wr"; "op_wr_idx"; "op_wr_data"; "wcfg"; "wcfg_addr"; "wcfg_data"; "push_tx"; "push_data"; "pop_rx" ]

(* round 2 (2026-11-21, README 8.3, 8.13): the Env of the pin 3bd3614 (hw/README.md 15.10 port changes of E1 and E2,
   15.12.5): tickp, tick_d (E1) and init_hold (E2) are no longer Env fields; rephase, engine_owned (E1) are 0 as on the
   chip until W4-F; op_mode, op_mode_val (E2) are 0: the bench never switches MODE (a MODE OP is out of scope D,
   environment raises Out_of_scope), as the chip until W4-G *)
(* engine V2 (2026-11-21, docs/plans/w4-d-v2/README.md 8.16): the Env fields of W4-F F1 (rxbit, eng_out_we/val,
   eng_oe_we/val; hw/README.md 18.3) and F2 (eng_ins .. eng_push_word; 18.10.1) are 0: the bench does not model the
   engine, and the environment keeps the model's engine without a direction (guard_state) *)
let zero_fields =
  [ "vis"; "vis_prev"; "outb_blk"; "inb_blk"; "crcok"; "stufferr"; "pkteop"; "bareeop"; "pidreg"; "flag_set"; "flag_clr";
    "rephase"; "engine_owned"; "op_mode"; "op_mode_val"; "rxbit"; "eng_out_we"; "eng_out_val"; "eng_oe_we"; "eng_oe_val";
    "eng_ins"; "eng_ins_bit"; "eng_clr"; "eng_close"; "eng_push"; "eng_push_word";
    (* W7-N3 (2026-12-14): the engine's LEARN slot of W6-B2 (8b9015ee; hw/README-shadow.md 9.2), Env fields without a
       source since then (red: test circuit.env_fields_at_pin, docs/plans/w7-n3 run n3ls-20261214003339). Tied to 0
       like the other engine fields (README 8.16): the bench does not model the engine, and LEARN needs a MODE OP,
       which is out of scope D (README 8.3) *)
    "eng_lrn_slot"; "eng_lrn_ins"; "eng_lrn_bit" ]

let env_fields = List.filter (fun f -> f <> "dout" && f <> "latched") (CU.Env.to_list CU.Env.port_names)

(* host EVT pair: 8 bits each (hw/README.md 15.5, 15.10.1) *)
let evt_width = 8

let circuit ?(variants = CU.Variants.good) () =
  let open Signal in
  let scope = Scope.create ~flatten_design:true () in
  let clock = input "clock" 1 and rst_sync_n = input "rst_sync_n" 1 in
  (* the harness input bindings of MAPPING.md section 3: read only by bench_sink, the XOR of their bit 0 (README 8.2) *)
  let sink_in = [ input "ext" 13; input "op_valid" 1; input "op_type" 3; input "op_addr" 10; input "op_data" 16; input "trace" 4; input "frame" 1 ] in
  let latch_full = input "bench_latch_full" 1 in
  let host_evt_set = input "host_evt_set" evt_width and host_evt_clr = input "host_evt_clr" evt_width in
  let dout_w = Array.init 3 (fun _ -> wire 16) and latched_w = Array.init 3 (fun _ -> wire 1) in
  let env =
    List.init 3 (fun n ->
        CU.Env.map2 CU.Env.port_names CU.Env.port_widths ~f:(fun f w ->
            if f = "dout" then begin
              if w <> 16 then failwith (sp "Core_bench.circuit: Env.dout has %d bits, the program macro's DOUT 16" w);
              dout_w.(n)
            end
            else if f = "latched" then latched_w.(n)
            else if List.mem f op_fields || List.mem f zero_fields then input (env_port n f) w
            else
              failwith
                (sp "Core_bench.circuit: the environment input %s of Core_units.Env has no source in the bench (docs/plans/w4-d-v2/README.md 8.2)" f)))
  in
  let o = CU.create ~variants scope ~clock ~rst_sync_n ~env ~host_evt_set ~host_evt_clr in
  let units = Array.of_list o.CU.O.units in
  if Array.length units <> 3 then failwith (sp "Core_bench.circuit: %d units" (Array.length units));
  let get n name =
    match List.assoc_opt name (CU.Unit_o.named units.(n)) with
    | Some s -> s
    | None -> failwith (sp "Core_bench.circuit: unit %d has no output %s" n name)
  in
  (* program-port multiplexer (isa §3.3.3) and the stand-ins *)
  for n = 0 to 2 do
    let wr = input (sp "bench%d_wr" n) 1 and waddr = input (sp "bench%d_waddr" n) 8 and wdata = input (sp "bench%d_wdata" n) 16 in
    let men = wire 1 -- port_node n "MEN" and wen = wire 1 -- port_node n "WEN" and ren = wire 1 -- port_node n "REN" in
    let addr = wire 8 -- port_node n "ADDR" and din = wire 16 -- port_node n "DIN" in
    men <== rst_sync_n;
    wen <== (rst_sync_n &: wr);
    ren <== (rst_sync_n &: ~:wr &: get n "ren");
    addr <== mux2 wr waddr (get n "addr");
    din <== mux2 wr wdata (zero 16);
    let so =
      Sram.Prog.create (Sram.Impl.Standin Sram.Standin_variant.Good) ~instance:(sp "prog_sram_%d" n) scope
        { Sram.Prog.I.clock; men; wen; ren; addr; din }
    in
    dout_w.(n) <== so.Sram.Prog.O.dout
  done;
  (* latch take (isa §8.9.3): latch empty before the row, lower core first; scope D has no pin events *)
  let fw = Array.init 3 (fun n -> get n "div_fw_event") in
  latched_w.(0) <== (~:latch_full &: fw.(0));
  latched_w.(1) <== (~:latch_full &: fw.(1) &: ~:(fw.(0)));
  latched_w.(2) <== (~:latch_full &: fw.(2) &: ~:(fw.(0)) &: ~:(fw.(1)));
  let outs =
    List.concat (List.mapi (fun n u -> List.map (fun (name, s) -> output (sp "u%d_%s" n name) s) (CU.Unit_o.named u)) o.CU.O.units)
  in
  let sink = reduce ~f:( ^: ) (List.map lsb sink_in) in
  Circuit.create_exn ~name:"protoemu_core_bench"
    (outs
     @ [ output "evt_q" o.CU.O.evt; output "bench_sink" sink; output "bench_latched" (concat_msb [ latched_w.(2); latched_w.(1); latched_w.(0) ]) ])

(* ------------------------------------------------------------------ the RTL side (README 8.5) *)
let ends_with ~suffix s =
  let n = String.length s and k = String.length suffix in
  n >= k && String.sub s (n - k) k = suffix

type kind = Reg of Cyclesim.Reg.t | Mem of Cyclesim.Memory.t | Node of Cyclesim.Node.t | Plain

let side ?(seed = 1) ?(variants = CU.Variants.good) ?env_fault ~build ~mapping () =
  if build <> L.Stim.w4w5_build then
    raise
      (Out_of_scope
         (sp "the stimulus build is %s; the bench builds the core units with the W4-W5 build %s" (L.Stim.build_to_string build)
            (L.Stim.build_to_string L.Stim.w4w5_build)));
  let c = circuit ~variants () in
  (* the static part: the harness's own Cyclesim side of the same circuit *)
  let st = Lockstep_cyclesim.Cs_side.of_circuit ~seed ~mapping c in
  (* the dynamic part: as Cs_side.of_circuit (tools/lockstep/cyclesim/cs_side.ml), plus the environment ports *)
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all c in
  let internals = (Cyclesim.traced sim).Cyclesim.Traced.internal_signals in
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
    | None ->
      let r = find name in
      Hashtbl.replace cache name r;
      r
  in
  (* power-up as Cs_side: every stand-in memory, then every stand-in dout register, from [seed] *)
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
  let reg_array_regs m =
    let rec go s acc =
      let r = L.Mapping.reg_array_name m s in
      if find r <> None then go (s + 1) (r :: acc) else List.rev acc
    in
    go 0 []
  in
  let set name v =
    if List.mem name in_ports then begin
      let r = Cyclesim.in_port sim name in
      let w = Bits.width !r in
      r := Bits.of_int ~width:w (v land ((1 lsl w) - 1))
    end
  in
  let read_internal name =
    match find name with
    | Some (_, Node n) -> Some (Cyclesim.Node.to_int n)
    | Some (_, Reg r) -> Some (Cyclesim.Reg.to_int r)
    | _ -> None
  in
  let read edge name =
    if List.mem name out_ports then Some (Bits.to_int !(Cyclesim.out_port ~clock_edge:edge sim name))
    else if List.mem name in_ports then Some (Bits.to_int !(Cyclesim.in_port sim name))
    else read_internal name
  in
  let mem name = match find name with Some (_, Mem m) -> Some m | _ -> None in
  let envm = Model.create ~build () in
  let inp = mapping.L.Mapping.inputs in
  let apply ~row:_ ~rst ~first ~m ~op =
    if first then Cyclesim.reset sim;
    let is_reset = rst <> L.Stim.Run in
    (* the environment of the row from the model state before the row, then the model steps through the row *)
    let e = environment ?env_fault envm ~rst:is_reset ~m ~op in
    ignore (Model.step envm ~rst:is_reset ~v:m ?op ());
    Option.iter (fun n -> set n (if is_reset then 0 else 1)) inp.L.Mapping.rst_sync_n;
    Option.iter (fun n -> set n m) inp.L.Mapping.m;
    (match inp.L.Mapping.op with
     | Some (v, t, a, d) -> (
         match op with
         | Some (o : Model.op) -> set v 1; set t o.Model.typ; set a o.Model.addr; set d o.Model.data
         | None -> set v 0; set t 0; set a 0; set d 0)
     | None -> ());
    List.iter (fun n -> set n 0) inp.L.Mapping.zeros;
    for n = 0 to 2 do
      List.iter (fun f -> set (env_port n f) (match List.assoc_opt f e.core.(n) with Some v -> v | None -> 0)) env_fields;
      let w, a, d = match e.wr.(n) with Some (a, d) -> (1, a, d) | None -> (0, 0, 0) in
      set (sp "bench%d_wr" n) w;
      set (sp "bench%d_waddr" n) a;
      set (sp "bench%d_wdata" n) d
    done;
    set "host_evt_set" e.host_set;
    set "host_evt_clr" e.host_clr;
    set "bench_latch_full" (if e.latch_full then 1 else 0);
    Cyclesim.cycle_check sim;
    Cyclesim.cycle_before_clock_edge sim
  in
  { L.Rtl.side = "bench";
    registers = st.L.Rtl.registers;
    input_ports = st.L.Rtl.input_ports;
    resolves = st.L.Rtl.resolves;
    width = st.L.Rtl.width;
    apply;
    read_pre = read Side.Before;
    edge =
      (fun () ->
         Cyclesim.cycle_at_clock_edge sim;
         Cyclesim.cycle_after_clock_edge sim);
    read_post = read Side.After;
    read_mem =
      (fun n a ->
         if L.Mapping.reg_array n <> None then if a < 0 then None else read_internal (L.Mapping.reg_array_name n a)
         else
           match mem n with
           | Some m when a >= 0 && a < Cyclesim.Memory.memory_size m -> Some (Cyclesim.Memory.to_int m ~address:a)
           | _ -> None);
    mem_size =
      (fun n ->
         if L.Mapping.reg_array n <> None then match List.length (reg_array_regs n) with 0 -> None | k -> Some k
         else Option.map Cyclesim.Memory.memory_size (mem n)) }
