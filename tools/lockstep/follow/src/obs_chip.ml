(* tools/lockstep/follow/obs_chip.ml: the observer top of the observe-and-follow lockstep (docs/plans/w4-h-v2/README.md
   section 3; role 乙, 2026-11-21). A copy of Protoemu_rtl.Chip.create (hw/rtl/chip.ml at the pin 12281ae, whose hw/rtl
   equals 7185c30) with two changes only: Host_if.hierarchical gets [~variant:host_variant] (Chip.create passes none,
   i.e. Host_if's default Good), and [create] also returns the signals the follow pass observes. [circuit ~observe:false]
   is the product circuit's twin: job.sh step faithful checks that its Verilog equals Chip.circuit Chip.Config.sim's
   byte for byte; [circuit ~observe:true] adds the output ports obs_rst_sync_n, obs_v, obs_m, obs_op_valid, obs_op_type,
   obs_op_addr, obs_op_data, top_uo_lo (every one already drives logic of the product chip, so no logic is added).
   The statements below are in the order of hw/rtl/chip.ml (signal creation order). Not product RTL. *)
open! Base
open! Hardcaml
open! Signal
open Protoemu_rtl

let variants = "good" :: List.map Host_if.Variant.planted ~f:fst

let variant_of_string s =
  if String.equal s "good" then Host_if.Variant.Good
  else
    match List.Assoc.find Host_if.Variant.planted ~equal:String.equal s with
    | Some v -> v
    | None -> failwith ("unknown host_if variant " ^ s ^ " (" ^ String.concat ~sep:", " variants ^ ")")
;;

type obs =
  { o_rst_sync_n : Signal.t
  ; o_v : Signal.t
  ; o_m : Signal.t
  ; o_op_valid : Signal.t
  ; o_op_type : Signal.t
  ; o_op_addr : Signal.t
  ; o_op_data : Signal.t
  ; o_uo_lo : Signal.t
  }

let create ?(design_id = Design_id.value) ?(host_variant = Host_if.Variant.Good) (cfg : Chip.Config.t) (scope : Scope.t)
  (i : Signal.t Chip.I.t) : Signal.t Chip.O.t * obs
  =
  (match Params.validate cfg.params with
   | [] -> ()
   | problems -> failwith ("Obs_chip.create: invalid build parameters: " ^ String.concat ~sep:"; " problems));
  let { Reset_sync.O.rst_sync_n } =
    Reset_sync.hierarchical ~variant:cfg.reset_sync scope { Reset_sync.I.clock = i.clk; rst_n = i.rst_n }
  in
  let bo = Boundary.O.map Boundary.O.port_widths ~f:wire in
  let ro = Stubs.Recorder.O.map Stubs.Recorder.O.port_widths ~f:wire in
  let host =
    Host_if.hierarchical
      ~variant:host_variant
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
  let spec = Rst.spec ~clock:i.clk ~rst_sync_n () in
  let sync1 = Scope.naming scope (reg spec (i.uio_in @: sel_bottom i.ui_in 5)) "chip_sync1" in
  let v = Scope.naming scope (reg spec sync1) "chip_sync2" in
  let m = Scope.naming scope (v &: ~:(bo.mask @: zero 5)) "chip_m" in
  let recorder =
    Stubs.Recorder.hierarchical
      cfg.params
      cfg.storage
      scope
      { Stubs.Recorder.I.clock = i.clk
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
      ; mask = bo.mask
      ; cnt = bo.cnt
      ; osel_uo = bo.osel_uo
      ; ran = bo.ran
      ; busy = bo.busy
      ; arm = host.arm
      ; recclose = host.recclose
      ; mark = host.mark
      ; mark_tag = host.mark_tag
      ; reccfg = host.reccfg
      ; rec_cfg0 = host.rec_cfg0
      ; rec_cfg1 = host.rec_cfg1
      ; rdb_req = host.rdb_req
      ; rdb_addr = host.rdb_addr
      }
  in
  Stubs.Recorder.O.iter2 ro recorder ~f:( <== );
  let boundary =
    Boundary.hierarchical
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
  let uo_lo =
    concat_lsb
      (List.init 7 ~f:(fun k ->
         bit boundary.uo_out_lo k
         |: Chip.leg ~sel:(select boundary.osel_uo ((5 * k) + 4) (5 * k)) ~trace:recorder.trace ~frame:recorder.frame))
  in
  ( { Chip.O.uo_out = host.miso @: uo_lo; uio_out = boundary.uio_out; uio_oe = boundary.uio_oe }
  , { o_rst_sync_n = rst_sync_n
    ; o_v = v
    ; o_m = m
    ; o_op_valid = host.op_valid
    ; o_op_type = host.op_type
    ; o_op_addr = host.op_addr
    ; o_op_data = host.op_data
    ; o_uo_lo = uo_lo
    } )
;;

(* the circuit on Chip.Config.sim: [~observe:false] = Chip.circuit_with_id's construction (Circuit.With_interface of
   Chip.I, Chip.O); [~observe:true] the same top with the observation ports *)
let circuit ?(design_id = Design_id.value) ?(host_variant = "good") ~observe () =
  let host_variant = variant_of_string host_variant in
  let cfg = Chip.Config.sim in
  if not observe
  then (
    let module C = Circuit.With_interface (Chip.I) (Chip.O) in
    C.create_exn
      ~name:Chip.name
      (fun i -> fst (create ~design_id ~host_variant cfg (Scope.create ~flatten_design:true ()) i)))
  else (
    let scope = Scope.create ~flatten_design:true () in
    let i = Chip.I.map2 Chip.I.port_names Chip.I.port_widths ~f:Signal.input in
    let o, ob = create ~design_id ~host_variant cfg scope i in
    let outs =
      Chip.O.to_list (Chip.O.map2 Chip.O.port_names o ~f:Signal.output)
      @ [ Signal.output "obs_rst_sync_n" ob.o_rst_sync_n
        ; Signal.output "obs_v" ob.o_v
        ; Signal.output "obs_m" ob.o_m
        ; Signal.output "obs_op_valid" ob.o_op_valid
        ; Signal.output "obs_op_type" ob.o_op_type
        ; Signal.output "obs_op_addr" ob.o_op_addr
        ; Signal.output "obs_op_data" ob.o_op_data
        ; Signal.output "top_uo_lo" ob.o_uo_lo
        ]
    in
    Circuit.create_exn ~name:Chip.name outs)
;;

let product () = Chip.circuit Chip.Config.sim

let write_verilog file c = Rtl.output ~output_mode:(To_file file) Verilog c
