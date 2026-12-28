(* The chip's recorder subsystem (hw/README.md 22.3; W6-A2, role 甲, 2026-12-01): the recorder core u_recorder
   (hw/rtl/recorder.ml, section 20) and the trace port u_trace (hw/rtl/recorder_trace.ml, 22.2) wired to each other
   in the caller's scope, so that the chip's names are u_recorder$..., u_trace$... (no hierarchy level of its own).

   u_recorder: m, the OP bus, the boundary's read-only exports, the host_if strobes and RDBOOT read from the ports;
   P_STREAM = rec_cfg0[8:6], P_BOOT = rec_cfg0[11:9], the pair configuration = rec_cfg1 (host_if's held REC_CFG0/1,
   RD-51, RD-108); may_consume, ser_ready, ser_idle from u_trace. u_trace: TRACE_EN = rec_cfg0[0], TRACE_W =
   rec_cfg0[2:1], k_trace = rec_cfg0[5:3]; the boundary's selects and uo_out[6:0]; take and DOUT from u_recorder.
   Outputs: the recorder status for host_if and uo_out[6:0] with the TRACE/FRAME legs.

   [design_id] goes to the recorder's RESET record (RD-105); the chip gives host_if the same value. [variant] (tests
   only, 22.7): Ser_idle_tied gives the recorder ser_idle = 1; Id_not_passed gives it Design_id.value instead of
   [design_id]. [rec_variant], [trace_variant]: the planted defects of the two blocks (tests only). *)

open! Base
open! Hardcaml
open! Signal

module Variant = struct
  type t =
    | Good
    | Ser_idle_tied
    | Id_not_passed
  [@@deriving sexp_of, equal]

  let planted = [ "ser_idle_tied", Ser_idle_tied; "id_not_passed", Id_not_passed ]
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; m : 'a [@bits 13]
    ; op_valid : 'a
    ; op_type : 'a [@bits 3]
    ; op_addr : 'a [@bits 10]
    ; op_data : 'a [@bits 16]
    ; uo_out_lo : 'a [@bits 7]
    ; uio_out : 'a [@bits 8]
    ; uio_oe : 'a [@bits 8]
    ; pc : 'a [@bits 24]
    ; cnt : 'a [@bits 32]
    ; osel_uo : 'a [@bits 35]
    ; arm : 'a
    ; recclose : 'a
    ; mark : 'a
    ; mark_tag : 'a [@bits 16]
    ; reccfg : 'a
    ; reccfg_pair : 'a [@bits 9]
    ; rec_cfg0 : 'a [@bits 12]
    ; rec_cfg1 : 'a [@bits 9]
    ; rdb_req : 'a
    ; rdb_addr : 'a [@bits 9]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { rec_state : 'a [@bits 2]
    ; rec_ovf : 'a
    ; chain_empty : 'a
    ; rec_wcnt : 'a [@bits 10]
    ; rec_dout : 'a [@bits 16]
    ; uo_lo : 'a [@bits 7]
    }
  [@@deriving hardcaml]
end

let create
  ?(variant = Variant.Good)
  ?rec_variant
  ?trace_variant
  ~params
  ~design_id
  storage
  scope
  (i : Signal.t I.t)
  : Signal.t O.t
  =
  let tr = Recorder_trace.O.map Recorder_trace.O.port_widths ~f:wire in
  let recorder =
    Recorder.hierarchical
      ?variant:rec_variant
      ~params
      ~design_id:(if Variant.equal variant Id_not_passed then Design_id.value else design_id)
      storage
      scope
      { Recorder.I.clock = i.clock
      ; rst_sync_n = i.rst_sync_n
      ; m = i.m
      ; op_valid = i.op_valid
      ; op_type = i.op_type
      ; op_addr = i.op_addr
      ; op_data = i.op_data
      ; uo_out_lo = i.uo_out_lo
      ; uio_out = i.uio_out
      ; uio_oe = i.uio_oe
      ; pc = i.pc
      ; cnt = i.cnt
      ; osel_uo = i.osel_uo
      ; arm = i.arm
      ; recclose = i.recclose
      ; mark = i.mark
      ; mark_tag = i.mark_tag
      ; reccfg = i.reccfg
      ; reccfg_pair = i.reccfg_pair
      ; p_stream = select i.rec_cfg0 8 6
      ; p_boot = select i.rec_cfg0 11 9
      ; pair_cfg = i.rec_cfg1
      ; rdb_req = i.rdb_req
      ; rdb_addr = i.rdb_addr
      ; may_consume = tr.may_consume
      ; ser_ready = tr.ser_ready
      ; ser_idle = (if Variant.equal variant Ser_idle_tied then vdd else tr.ser_idle)
      }
  in
  let trace =
    Recorder_trace.hierarchical
      ?variant:trace_variant
      scope
      { Recorder_trace.I.clock = i.clock
      ; rst_sync_n = i.rst_sync_n
      ; trace_en = bit i.rec_cfg0 0
      ; trace_w = select i.rec_cfg0 2 1
      ; k_trace = select i.rec_cfg0 5 3
      ; osel_uo = i.osel_uo
      ; uo_out_lo = i.uo_out_lo
      ; take = recorder.take
      ; word = recorder.rec_dout
      }
  in
  Recorder_trace.O.iter2 tr trace ~f:( <== );
  { O.rec_state = recorder.rec_state
  ; rec_ovf = recorder.rec_ovf
  ; chain_empty = recorder.chain_empty
  ; rec_wcnt = recorder.rec_wcnt
  ; rec_dout = recorder.rec_dout
  ; uo_lo = trace.uo_lo
  }
;;

(* flattened, the ports of 22.3; storage default the good Cyclesim stand-in (the V1 unit circuit) *)
let circuit
  ?variant
  ?rec_variant
  ?trace_variant
  ?(params = Params.w4_w5)
  ?(design_id = Design_id.value)
  ?(storage = Sram.Impl.Standin Sram.Standin_variant.Good)
  ()
  =
  let module C = Circuit.With_interface (I) (O) in
  C.create_exn
    ~name:"protoemu_recorder_port"
    (create ?variant ?rec_variant ?trace_variant ~params ~design_id storage (Scope.create ~flatten_design:true ()))
;;
