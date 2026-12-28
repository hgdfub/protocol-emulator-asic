(* protoemu_chip: the Hardcaml top that the thin TT wrapper tt/src/tt_um_hgdfub_protoemu.v instantiates as
   "core" (isa §9.2; design v1 §3.7). Ports, connected by name in the wrapper: clk, rst_n, ui_in[7:0],
   uio_in[7:0] in; uo_out[7:0], uio_out[7:0], uio_oe[7:0] out. ena never reaches this module.

   rst_n -> Reset_sync -> rst_sync_n -> four blocks:
     u_host_if   (hw/rtl/host_if.ml, since W4-H) SCK ui_in[7], CS_n ui_in[6], MOSI ui_in[5] (raw pads, its own
                 synchronisers) -> MISO uo_out[7]; the OP bus to the boundary and the recorder; the host_if-local
                 strobes, the held REC_CFG0/1 and the RDBOOT read to the recorder; reads the boundary exports and the
                 recorder status
     u_recorder  (hw/rtl/recorder.ml, since W6-A2; hw/README.md sections 20, 22.3) record macro rec_sram; REC_STAT,
                 REC_WCNT, DOUT to host_if; reads M, OP, the boundary exports, the host_if strobes and u_trace's
                 may_consume / ser_ready / ser_idle
     u_trace     (hw/rtl/recorder_trace.ml, since W6-A2; 22.2) the serializer, the mapping interlock and the
                 TRACE/FRAME legs of uo_out[6:0]: takes the recorder's words, reads the boundary's selects and
                 uo_out[6:0]
     u_boundary  (hw/rtl/boundary.ml, since W4-G step G2) inputs M, OP, clk, rst_sync only; program macros
                 prog_sram_0/1/2 -> uo_out[6:0] (the legs added in u_trace), uio_out, uio_oe
   (u_recorder and u_trace are built by hw/rtl/recorder_port.ml in this scope.) Outside the boundary (hw/README.md
   16.3, 16.9.6, 17.10): M = V AND NOT (mask << 5), V = the 2-stage synchroniser chip_sync1 -> chip_sync2 (R+C, reset
   0, tape §9.6) of {uio_in, ui_in[4:0]}, so pad to V is 2 cycles (isa §9.4 P3) and V(R) = V(R+1) = 0; uo_out[k] =
   the boundary's uo_out_lo[k] OR the leg (FRAME for select 15, TRACE[s-16] for 16..19, in u_trace). ui_in and
   uio_in fan out only into chip_sync1 and host_if's first synchroniser stage (tape §2.1 R-c).

   Generation is flat (RD-76): the scope always flattens, so the Verilog is one module protoemu_chip
   whose register and wire names carry their block path (u_boundary$..., u_reset_sync$rs_sync); the four
   macro instances keep the names prog_sram_0, prog_sram_1, prog_sram_2 and rec_sram (the config.json
   keys core.prog_sram_0 ... core.rec_sram). Hardcaml passes an instance name through the same name
   mangler as the signals, so no signal may be named like an instance; test/rtl checks the names in the
   generated Verilog.

   [Config.synth] instantiates the macros (Verilog generation); [Config.sim] uses the Cyclesim stand-ins.
   Other values of [storage] and [reset_sync] are planted defects for negative controls. *)

open! Base
open! Hardcaml
open! Signal

module I = struct
  type 'a t =
    { clk : 'a
    ; rst_n : 'a
    ; ui_in : 'a [@bits 8]
    ; uio_in : 'a [@bits 8]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { uo_out : 'a [@bits 8]
    ; uio_out : 'a [@bits 8]
    ; uio_oe : 'a [@bits 8]
    }
  [@@deriving hardcaml]
end

module Config = struct
  type t =
    { params : Params.t
    ; storage : Sram.Impl.t
    ; reset_sync : Reset_sync.Variant.t
    }
  [@@deriving sexp_of]

  let synth =
    { params = Params.w4_w5; storage = Sram.Impl.Macro Sram.Ties.product; reset_sync = Reset_sync.Variant.Good }
  ;;

  let sim = { synth with storage = Sram.Impl.Standin Sram.Standin_variant.Good }
end

let name = "protoemu_chip"
let prog_instances = Boundary.prog_instances
let rec_instance = Recorder.sram_instance

(* [design_id] goes to host_if (READ 0x38/0x39, O7) and to the recorder (the RESET record, RD-105). [rec_variant],
   [trace_variant], [port_variant]: the planted defects of hw/README.md 20.7 and 22.7, tests only. *)
let create
  ?(design_id = Design_id.value)
  ?core_variants
  ?rec_variant
  ?trace_variant
  ?port_variant
  (cfg : Config.t)
  (scope : Scope.t)
  (i : Signal.t I.t)
  : Signal.t O.t
  =
  (match Params.validate cfg.params with
   | [] -> ()
   | problems -> raise_s [%message "Chip.create: invalid build parameters" (problems : string list)]);
  let { Reset_sync.O.rst_sync_n } =
    Reset_sync.hierarchical ~variant:cfg.reset_sync scope { Reset_sync.I.clock = i.clk; rst_n = i.rst_n }
  in
  (* the boundary's and the recorder's outputs, read by host_if, the recorder and the M former before they are built *)
  let bo = Boundary.O.map Boundary.O.port_widths ~f:wire in
  let ro = Recorder_port.O.map Recorder_port.O.port_widths ~f:wire in
  let host =
    Host_if.hierarchical
      ~params:cfg.params
      ~design_id
      scope
      { Host_if.I.clock = i.clk
      ; rst_sync_n
      ; sck = bit i.ui_in 7
      ; cs_n = bit i.ui_in 6
      ; mosi = bit i.ui_in 5
      ; busy = bo.busy
      ; halted = bo.halted
      ; ran = bo.ran
      ; ill = bo.ill
      ; op_rej = bo.op_rej
      ; attn = bo.attn
      ; tx_count = bo.tx_count
      ; rx_count = bo.rx_count
      ; rx_head = bo.rx_head
      ; rmap = bo.rmap
      ; rec_state = ro.rec_state
      ; rec_ovf = ro.rec_ovf
      ; chain_empty = ro.chain_empty
      ; rec_wcnt = ro.rec_wcnt
      ; rec_dout = ro.rec_dout
      }
  in
  (* the input synchronisers (17.10; tape §9.6): V = pads of two cycles before, reset 0 *)
  let spec = Rst.spec ~clock:i.clk ~rst_sync_n () in
  let sync1 = Scope.naming scope (reg spec (i.uio_in @: sel_bottom i.ui_in 5)) "chip_sync1" in
  let v = Scope.naming scope (reg spec sync1) "chip_sync2" in
  (* M = V AND NOT SD at the boundary edge (16.3; tape §2.3): SD = mask on the uio bits *)
  let m = Scope.naming scope (v &: ~:(bo.mask @: zero 5)) "chip_m" in
  let recport =
    Recorder_port.create
      ?variant:port_variant
      ?rec_variant
      ?trace_variant
      ~params:cfg.params
      ~design_id
      cfg.storage
      scope
      { Recorder_port.I.clock = i.clk
      ; rst_sync_n
      ; m
      ; op_valid = host.op_valid
      ; op_type = host.op_type
      ; op_addr = host.op_addr
      ; op_data = host.op_data
      ; uo_out_lo = bo.uo_out_lo
      ; uio_out = bo.uio_out
      ; uio_oe = bo.uio_oe
      ; pc = bo.pc
      ; cnt = bo.cnt
      ; osel_uo = bo.osel_uo
      ; arm = host.arm
      ; recclose = host.recclose
      ; mark = host.mark
      ; mark_tag = host.mark_tag
      ; reccfg = host.reccfg
      ; reccfg_pair = host.reccfg_pair
      ; rec_cfg0 = host.rec_cfg0_q
      ; rec_cfg1 = host.rec_cfg1_q
      ; rdb_req = host.rdb_req
      ; rdb_addr = host.rdb_addr
      }
  in
  Recorder_port.O.iter2 ro recport ~f:( <== );
  let boundary =
    Boundary.hierarchical
      ?core_variants
      ~params:cfg.params
      cfg.storage
      scope
      { Boundary.I.clock = i.clk
      ; rst_sync_n
      ; ext = m
      ; op_valid = host.op_valid
      ; op_type = host.op_type
      ; op_addr = host.op_addr
      ; op_data = host.op_data
      }
  in
  Boundary.O.iter2 bo boundary ~f:( <== );
  { O.uo_out = host.miso @: recport.uo_lo; uio_out = boundary.uio_out; uio_oe = boundary.uio_oe }
;;

(* the circuit, always flattened (RD-76); [circuit_with_id] with another design ID is for tests only (the product is
   [circuit], ID = Design_id.value) *)
let circuit_with_id ?core_variants ?rec_variant ?trace_variant ?port_variant ~design_id cfg =
  let module C = Circuit.With_interface (I) (O) in
  C.create_exn
    ~name
    (create
       ~design_id
       ?core_variants
       ?rec_variant
       ?trace_variant
       ?port_variant
       cfg
       (Scope.create ~flatten_design:true ()))
;;

let circuit ?core_variants ?rec_variant ?trace_variant ?port_variant cfg =
  circuit_with_id ?core_variants ?rec_variant ?trace_variant ?port_variant ~design_id:Design_id.value cfg
;;
