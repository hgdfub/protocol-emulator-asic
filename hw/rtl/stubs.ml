(* W4-A skeleton stubs: the blocks that later packages fill in, with their pin-facing outputs tied to
   documented constants (hw/README.md section 4 lists them). No NCO, engine, crossbar, host_if, recorder
   or synchroniser logic exists here; since W4-D step D1 the boundary holds the three cores (section 15.6),
   whose outputs join the boundary sink.

   Keeping the skeleton in the netlist. Hardcaml builds a circuit by tracing back from its outputs, drops
   whatever no output reaches, and rejects a top-level input that nothing uses; its default Signal
   operators also fold constants (x &: gnd becomes gnd). A stub whose outputs were plain constants would
   therefore lose the SRAM instances and the pins. Each stub instead folds every signal it receives into
   one XOR "sink" bit and drives its outputs from (sink AND 0) built with [Signal.Unoptimized] (no
   constant folding). In every simulator, 2-state or 4-state, each output bit is the constant 0
   (x & 0 = 0 for x in {0, 1, X, Z}); the generated Verilog still contains the four macro instances and
   reads every pin. Synthesis folds the AND away; the macros survive it through their (* keep *)
   attribute (src/sram.ml). *)

open! Base
open! Hardcaml
open! Signal

(* the 1-bit tie and the replication (since W4-G step G2 in hw/rtl/tie.ml, shared with hw/rtl/boundary.ml) *)
let tie0 = Tie.tie0
let replicate = Tie.replicate

(* every program SRAM is idle in the skeleton: MEN = WEN = REN = 0, ADDR = 0, DIN = 0 (the isa §3.3.3
   row "rst_sync asserted", held permanently). With [~port_names:n] (the boundary's program macros, since W4-G step
   G1, hw/README.md section 16.2.6; main-session ruling 15) the macro-side port signals are the named wires
   prog<n>_men, prog<n>_wen, prog<n>_ren, prog<n>_addr, prog<n>_din, still carrying the idle values; step G2 drives
   them from the program-port multiplexer. *)
let prog_sram ?port_names storage scope ~clock ~instance =
  let ( -- ) = Scope.naming scope in
  let named field s =
    match port_names with
    | None -> s
    | Some n ->
      let w = wire (width s) -- Printf.sprintf "prog%d_%s" n field in
      w <== s;
      w
  in
  (Sram.Prog.create
     storage
     ~instance
     scope
     { Sram.Prog.I.clock
     ; men = named "men" gnd
     ; wen = named "wen" gnd
     ; ren = named "ren" gnd
     ; addr = named "addr" (zero Sram.Prog.addr_bits)
     ; din = named "din" (zero Sram.data_bits)
     })
    .dout
;;

(* host_if (isa Appendix A; pins isa §9.3): SCK ui_in[7], CS_n ui_in[6], MOSI ui_in[5] in, MISO
   uo_out[7] out. Skeleton: MISO = 0 (also the P7 idle value, isa §2.17). Since W4-G step G2 (hw/README.md section
   16.9.6) it is the OP bus's only driver: op_valid, op_type, op_addr, op_data are unfoldable zeros from a sink of its
   pins only (so no OP reaches the boundary before W4-H), and it reads the boundary's host_if exports (HALTED, RAN,
   BUSY, ILL, OP_REJ, ATTN, the FIFO counts and RX heads, the A.9 read map) into the sink behind MISO. *)
module Host_if = struct
  module I = struct
    type 'a t =
      { rst_sync_n : 'a
      ; sck : 'a
      ; cs_n : 'a
      ; mosi : 'a
      ; halted : 'a [@bits 3]
      ; ran : 'a [@bits 3]
      ; busy : 'a
      ; ill : 'a [@bits 3]
      ; op_rej : 'a
      ; attn : 'a
      ; tx_count : 'a [@bits 12]
      ; rx_count : 'a [@bits 12]
      ; rx_head : 'a [@bits 48]
      ; rmap : 'a [@bits 1024]
      }
    [@@deriving hardcaml]
  end

  module O = struct
    type 'a t =
      { miso : 'a
      ; op_valid : 'a
      ; op_type : 'a [@bits 3]
      ; op_addr : 'a [@bits 10]
      ; op_data : 'a [@bits 16]
      }
    [@@deriving hardcaml]
  end

  let create scope (i : Signal.t I.t) : Signal.t O.t =
    let pins = [ i.rst_sync_n; i.sck; i.cs_n; i.mosi ] in
    let z = tie0 scope ~name:"host_if_op" ~sink_from:pins in
    { O.miso =
        tie0
          scope
          ~name:"host_if"
          ~sink_from:
            (pins @ [ i.halted; i.ran; i.busy; i.ill; i.op_rej; i.attn; i.tx_count; i.rx_count; i.rx_head; i.rmap ])
    ; op_valid = z
    ; op_type = replicate z 3
    ; op_addr = replicate z 10
    ; op_data = replicate z 16
    }
  ;;

  let hierarchical scope i =
    let module H = Hierarchy.In_scope (I) (O) in
    H.hierarchical ~scope ~name:"protoemu_host_if" ~instance:"u_host_if" create i
  ;;
end

(* recorder and trace port (tape.md): owns the record macro, instance rec_sram (RD-76), whose type
   follows the record depth (Params.rec_macro_name). Skeleton: TRACE[3:0] = 0 and FRAME = 0 (RD-38: in W4-W5 TRACE
   and FRAME are 0). Since W4-G step G2 (hw/README.md section 16.9.6) it reads what the W6 recorder records (tape §2,
   §6.2): M, the OP bus and the boundary's recorder exports (pads, PCs, mask, CNT, OSEL_UO, RAN, BUSY), into the sink
   behind TRACE and FRAME. Since W4-H (hw/README.md 17.9) it has its final host_if ports: the strobes ARM, RECCLOSE,
   MARK (+ tag), RECCFG (+ REC_CFG0/1) and the RDBOOT read (rdb_req, rdb_addr) in; REC_STAT (state, OVF, CHAIN_EMPTY),
   REC_WCNT and the macro's DOUT out. Stub behaviour: rec_stub_state (reset 0) <- 1 on ARM, 0 -> 2 and 1 -> 3 on
   RECCLOSE, else held; rec_stub_ovf, rec_stub_chain_empty, rec_stub_wcnt (reset 0) hold their value (d = q, no
   enable, so a test sets them by poking); the macro is read only by RDBOOT: MEN = REN = rdb_req, WEN = 0, ADDR =
   rdb_addr (its low 8 bits at record depth 256), DIN = 0. *)
module Recorder = struct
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
      ; mask : 'a [@bits 8]
      ; cnt : 'a [@bits 32]
      ; osel_uo : 'a [@bits 35]
      ; ran : 'a [@bits 3]
      ; busy : 'a
      ; arm : 'a
      ; recclose : 'a
      ; mark : 'a
      ; mark_tag : 'a [@bits 16]
      ; reccfg : 'a
      ; rec_cfg0 : 'a [@bits 16]
      ; rec_cfg1 : 'a [@bits 16]
      ; rdb_req : 'a
      ; rdb_addr : 'a [@bits 9]
      }
    [@@deriving hardcaml]
  end

  module O = struct
    type 'a t =
      { trace : 'a [@bits 4]
      ; frame : 'a
      ; rec_state : 'a [@bits 2]
      ; rec_ovf : 'a
      ; chain_empty : 'a
      ; rec_wcnt : 'a [@bits 10]
      ; rec_dout : 'a [@bits 16]
      }
    [@@deriving hardcaml]
  end

  let rec_instance = "rec_sram"

  let create (params : Params.t) storage scope (i : Signal.t I.t) : Signal.t O.t =
    let ( -- ) = Scope.naming scope in
    let dout =
      match params.rec_depth_log2 with
      | 9 ->
        (Sram.Rec_512.create
           storage
           ~instance:rec_instance
           scope
           { Sram.Rec_512.I.clock = i.clock
           ; men = i.rdb_req
           ; wen = gnd
           ; ren = i.rdb_req
           ; addr = i.rdb_addr
           ; din = zero Sram.data_bits
           })
          .dout
      | 8 ->
        (Sram.Prog.create
           storage
           ~instance:rec_instance
           scope
           { Sram.Prog.I.clock = i.clock
           ; men = i.rdb_req
           ; wen = gnd
           ; ren = i.rdb_req
           ; addr = sel_bottom i.rdb_addr Sram.Prog.addr_bits
           ; din = zero Sram.data_bits
           })
          .dout
      | n -> raise_s [%message "Stubs.Recorder: record depth log2 not 8 or 9" (n : int)]
    in
    let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
    let held nm w =
      let q = wire w in
      let r = reg spec q -- nm in
      q <== r;
      r
    in
    let state_q = wire 2 in
    let state =
      reg
        spec
        (mux2
           i.arm
           (of_int ~width:2 1)
           (mux2
              (i.recclose &: (state_q ==:. 0))
              (of_int ~width:2 2)
              (mux2 (i.recclose &: (state_q ==:. 1)) (of_int ~width:2 3) state_q)))
      -- "rec_stub_state"
    in
    state_q <== state;
    let z =
      tie0
        scope
        ~name:"recorder"
        ~sink_from:
          [ i.rst_sync_n; i.m; i.op_valid; i.op_type; i.op_addr; i.op_data; i.uo_out_lo; i.uio_out; i.uio_oe; i.pc
          ; i.mask; i.cnt; i.osel_uo; i.ran; i.busy; i.mark; i.mark_tag; i.reccfg; i.rec_cfg0; i.rec_cfg1; i.rdb_addr
          ]
    in
    { O.trace = replicate z 4
    ; frame = z
    ; rec_state = state
    ; rec_ovf = held "rec_stub_ovf" 1
    ; chain_empty = held "rec_stub_chain_empty" 1
    ; rec_wcnt = held "rec_stub_wcnt" 10
    ; rec_dout = dout
    }
  ;;

  let hierarchical params storage scope i =
    let module H = Hierarchy.In_scope (I) (O) in
    H.hierarchical ~scope ~name:"protoemu_recorder" ~instance:"u_recorder" (create params storage) i
  ;;
end

(* DEPRECATED since W4-G step G2 (hw/README.md section 16.9.5): the G1 boundary interface, kept only so that the
   lockstep harness builds until it moves to Boundary.circuit; the chip does not use it. Inputs clock, rst_sync_n,
   ext[13], trace[4], frame; outputs uo_out_lo[7], uio_out[8], uio_oe[8]. It is the boundary of hw/rtl/boundary.ml with
   every OP input an unfoldable 0 from rst_sync_n (so no OP ever arrives) and trace, frame and the other outputs in a
   sink ORed into the pads (0 in every simulator). Names inside are Boundary's (prog<n>_..., chip_..., core<n>_...). *)
module Boundary = struct
  module I = struct
    type 'a t =
      { clock : 'a
      ; rst_sync_n : 'a
      ; ext : 'a [@bits 13]
      ; trace : 'a [@bits 4]
      ; frame : 'a
      }
    [@@deriving hardcaml]
  end

  module O = struct
    type 'a t =
      { uo_out_lo : 'a [@bits 7]
      ; uio_out : 'a [@bits 8]
      ; uio_oe : 'a [@bits 8]
      }
    [@@deriving hardcaml]
  end

  let prog_instances = Boundary.prog_instances

  let create ?(params = Params.w4_w5) storage scope (i : Signal.t I.t) : Signal.t O.t =
    let zero_unfolded w = concat_lsb (List.init w ~f:(fun _ -> Signal.Unoptimized.( &: ) i.rst_sync_n gnd)) in
    let b =
      Boundary.create
        ~params
        storage
        scope
        { Boundary.I.clock = i.clock
        ; rst_sync_n = i.rst_sync_n
        ; ext = i.ext
        ; op_valid = zero_unfolded 1
        ; op_type = zero_unfolded 3
        ; op_addr = zero_unfolded 10
        ; op_data = zero_unfolded 16
        }
    in
    let rest =
      List.filter_map (Boundary.O.to_list (Boundary.O.zip Boundary.O.port_names b)) ~f:(fun (name, s) ->
        if List.mem [ "uo_out_lo"; "uio_out"; "uio_oe" ] name ~equal:String.equal then None else Some s)
    in
    let z = tie0 scope ~name:"boundary_g1" ~sink_from:([ i.trace; i.frame ] @ rest) in
    { O.uo_out_lo = b.uo_out_lo |: replicate z 7; uio_out = b.uio_out |: replicate z 8; uio_oe = b.uio_oe |: replicate z 8 }
  ;;

  let hierarchical ?params storage scope i =
    let module H = Hierarchy.In_scope (I) (O) in
    H.hierarchical ~scope ~name:"protoemu_boundary" ~instance:"u_boundary" (create ?params storage) i
  ;;
end
