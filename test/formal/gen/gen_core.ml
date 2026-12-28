(* Single-core formal views (test/formal/README.md section 1.2; W7 plan W定3).

   usage: gen_core.exe DIR
            writes DIR/protoemu_core_units.v: the three core units without the boundary (W7-P2), module
            protoemu_core_units (hw/README.md 15.10.2 port names)
          gen_core.exe view DIR [BLOCK:VARIANT]
            writes DIR/protoemu_core_view.v (W7-F1): V-CORE, module protoemu_core_view = the three core units of
            Core_units.create plus, per core, the bit engine Engine.create wired to its unit exactly as
            hw/rtl/boundary.ml does (Boundary.create, "the bit engine of core n" and the engine fields of "the
            environment of core n"); every other environment field is an input port env<n>_<field>; the outputs are
            u<n>_<field> (Unit_o.named), e<n>_<field> (Engine.O) and evt_q. BLOCK:VARIANT selects one planted hw
            variant for a minimum example or a runner self-test (engine:<name>, core:<name>, nco:<name>, mi:<name>,
            shd:<name> from the blocks' own planted lists; timer:ps_not_restarted, timer:tout_on_m00,
            fifo:push_full_with_pop, fifo:fw_push_kept).
   exit 0 = written, 2 = usage. hw/ is instantiated read-only. *)
open! Base
open Hardcaml
module R = Protoemu_rtl
module CU = R.Core_units

let usage () =
  Stdio.eprintf "usage: gen_core.exe DIR | gen_core.exe view DIR [BLOCK:VARIANT]\n";
  Stdlib.exit 2
;;

let find name l = List.Assoc.find l ~equal:String.equal name

(* the planted variant named on the command line, as (Core_units variants, engine variant) *)
let variants_of arg =
  let g = CU.Variants.good in
  match String.lsplit2 arg ~on:':' with
  | None -> None
  | Some (block, name) ->
    (match block with
     | "engine" -> Option.map (find name R.Engine.Variant.planted) ~f:(fun v -> g, v)
     | "core" -> Option.map (find name R.Core.Variant.planted) ~f:(fun v -> { g with CU.Variants.core = v }, R.Engine.Variant.Good)
     | "nco" -> Option.map (find name R.Nco.Variant.planted) ~f:(fun v -> { g with CU.Variants.nco = v }, R.Engine.Variant.Good)
     | "mi" -> Option.map (find name R.Mode_init.Variant.planted) ~f:(fun v -> { g with CU.Variants.mi = v }, R.Engine.Variant.Good)
     | "shd" ->
       (* the shadow unit's W6-B2 LEARN variants are listed apart (planted_learn) *)
       Option.map (find name (R.Shadow.Variant.planted @ R.Shadow.Variant.planted_learn)) ~f:(fun v ->
         { g with CU.Variants.shd = v }, R.Engine.Variant.Good)
     | "corelrn" ->
       (* W6-B2 LEARN variants of the core, not in Core.Variant.planted (test/rtl/shadow/run.sh lists them) *)
       let lrn = [ "lrn_blocks", R.Core.Variant.Lrn_blocks; "lrn_reads_osr", R.Core.Variant.Lrn_reads_osr;
                   "lrn_no_write", R.Core.Variant.Lrn_no_write ] in
       Option.map (find name lrn) ~f:(fun v -> { g with CU.Variants.core = v }, R.Engine.Variant.Good)
     | "timer" ->
       (match name with
        | "ps_not_restarted" -> Some ({ g with CU.Variants.timer = R.Timer.Variant.Ps_not_restarted }, R.Engine.Variant.Good)
        | "tout_on_m00" -> Some ({ g with CU.Variants.timer = R.Timer.Variant.Tout_on_m00 }, R.Engine.Variant.Good)
        | _ -> None)
     | "fifo" ->
       (match name with
        | "push_full_with_pop" -> Some ({ g with CU.Variants.fifo = R.Fifo.Variant.Push_full_with_pop }, R.Engine.Variant.Good)
        | "fw_push_kept" -> Some ({ g with CU.Variants.fifo = R.Fifo.Variant.Fw_push_kept }, R.Engine.Variant.Good)
        | _ -> None)
     | _ -> None)
;;

(* V-CORE: the units and the engines, wired as in Boundary.create (hw/rtl/boundary.ml); the fields the engine drives
   are not ports *)
let core_view ~variants ~engine_variant () =
  let params = R.Params.w4_w5 in
  let scope = Scope.create ~flatten_design:true () in
  let open Signal in
  let clock = input "clock" 1
  and rst_sync_n = input "rst_sync_n" 1 in
  let n_cores = R.Params.n_cores in
  let env_w = List.init n_cores ~f:(fun _ -> CU.Env.map CU.Env.port_widths ~f:wire) in
  let host_evt_set = input "host_evt_set" R.Evt.width
  and host_evt_clr = input "host_evt_clr" R.Evt.width in
  let hooks =
    List.init n_cores ~f:(fun index ->
      if R.Cfg_table.has_follow params ~index
      then (
        let sh = R.Core_stubs.Shadow.create scope { R.Core_stubs.Shadow.I.clock; rst_sync_n } in
        { CU.Hook.accept = sh.R.Core_stubs.Shadow.O.accept; accept_err = sh.R.Core_stubs.Shadow.O.accept_err })
      else CU.Hook.none)
  in
  let cu = CU.create ~variants ~params ~hooks scope ~clock ~rst_sync_n ~env:env_w ~host_evt_set ~host_evt_clr in
  let units = cu.CU.O.units in
  let engines =
    List.mapi env_w ~f:(fun n (w : Signal.t CU.Env.t) ->
      let u = List.nth_exn units n in
      let c = u.CU.Unit_o.core in
      let inp field width = input (CU.env_port n field) width in
      let dout = inp "dout" 16
      and op_reset = inp "op_reset" 1
      and vis_n = inp "vis" 4
      and vis_prev_n = inp "vis_prev" 4 in
      let cfg_n = u.CU.Unit_o.cfg
      and fifo_n = u.CU.Unit_o.fifo in
      let shd_bit f = Option.value_map u.CU.Unit_o.shd ~default:gnd ~f in
      let eng =
        R.Engine.create
          ~variant:engine_variant
          ~params
          ~index:n
          scope
          { R.Engine.I.clock
          ; rst_sync_n
          ; op_reset
          ; halted = c.R.Core.O.halted
          ; retire = c.R.Core.O.retire
          ; dout
          ; osr_cnt = c.R.Core.O.osr_cnt
          ; isr_cnt = c.R.Core.O.isr_cnt
          ; vout = c.R.Core.O.vout
          ; txh_wr = c.R.Core.O.txh_wr
          ; txh_bit = c.R.Core.O.txh_bit
          ; txh_idle = c.R.Core.O.txh_idle
          ; tick = u.CU.Unit_o.nco.R.Nco.O.tick
          ; tick_u = u.CU.Unit_o.nco.R.Nco.O.tick_u
          ; vis = vis_n
          ; vis_prev = vis_prev_n
          ; shift_ctl = cfg_n.R.Cfg_table.O.shift_ctl
          ; be_ctl = cfg_n.R.Cfg_table.O.be_ctl
          ; be_fmt = cfg_n.R.Cfg_table.O.be_fmt
          ; be_pins = cfg_n.R.Cfg_table.O.be_pins
          ; nco_ctl = cfg_n.R.Cfg_table.O.nco_ctl
          ; crc_poly = cfg_n.R.Cfg_table.O.crc_poly
          ; crc_init = cfg_n.R.Cfg_table.O.crc_init
          ; crc_xorout = cfg_n.R.Cfg_table.O.crc_xorout
          ; crc_resid = cfg_n.R.Cfg_table.O.crc_resid
          ; pkt_ctl = cfg_n.R.Cfg_table.O.pkt_ctl
          ; pkt_cfg = cfg_n.R.Cfg_table.O.pkt_cfg
          ; tx_empty = ~:(fifo_n.R.Fifo.O.txne)
          ; rx_full = ~:(fifo_n.R.Fifo.O.rxnf)
          ; isr = c.R.Core.O.isr
          ; lrn_on = shd_bit (fun s -> s.R.Shadow_hook.From_shadow.eng_learn)
          ; lrn_lvl = shd_bit (fun s -> s.R.Shadow_hook.From_shadow.learn_lvl)
          ; lrn_valid = shd_bit (fun s -> s.R.Shadow_hook.From_shadow.learn_valid)
          ; txh_lrn = c.R.Core.O.txh_lrn
          }
      in
      let drv =
        { CU.Env.dout
        ; op_start = inp "op_start" 1
        ; op_stop = inp "op_stop" 1
        ; op_step = inp "op_step" 1
        ; op_reset
        ; op_wr = inp "op_wr" 1
        ; op_wr_idx = inp "op_wr_idx" 3
        ; op_wr_data = inp "op_wr_data" 16
        ; wcfg = inp "wcfg" 1
        ; wcfg_addr = inp "wcfg_addr" 6
        ; wcfg_data = inp "wcfg_data" 16
        ; push_tx = inp "push_tx" 1
        ; push_data = inp "push_data" 16
        ; pop_rx = inp "pop_rx" 1
        ; latched = inp "latched" 1
        ; vis = vis_n
        ; vis_prev = vis_prev_n
        ; op_mode = inp "op_mode" 1
        ; op_mode_val = inp "op_mode_val" 1
        ; rephase = eng.R.Engine.O.rephase
        ; engine_owned = eng.R.Engine.O.engine_owned
        ; outb_blk = eng.R.Engine.O.outb_blk
        ; inb_blk = eng.R.Engine.O.inb_blk
        ; crcok = eng.R.Engine.O.crcok
        ; stufferr = eng.R.Engine.O.stufferr
        ; pkteop = eng.R.Engine.O.pkteop
        ; bareeop = eng.R.Engine.O.bareeop
        ; pidreg = eng.R.Engine.O.pidreg
        ; flag_set = eng.R.Engine.O.flag_set
        ; flag_clr = eng.R.Engine.O.flag_clr
        ; rxbit = eng.R.Engine.O.rxbit
        ; eng_out_we = eng.R.Engine.O.out_we
        ; eng_out_val = eng.R.Engine.O.out_val
        ; eng_oe_we = eng.R.Engine.O.oe_we
        ; eng_oe_val = eng.R.Engine.O.oe_val
        ; eng_ins = eng.R.Engine.O.eng_ins
        ; eng_ins_bit = eng.R.Engine.O.eng_ins_bit
        ; eng_clr = eng.R.Engine.O.eng_clr
        ; eng_close = eng.R.Engine.O.eng_close
        ; eng_push = eng.R.Engine.O.eng_push
        ; eng_push_word = eng.R.Engine.O.eng_push_word
        ; eng_lrn_slot = eng.R.Engine.O.lrn_slot
        ; eng_lrn_ins = eng.R.Engine.O.lrn_ins
        ; eng_lrn_bit = eng.R.Engine.O.lrn_bit
        }
      in
      CU.Env.iter2 w drv ~f:( <== );
      eng)
  in
  let outs =
    List.concat_mapi units ~f:(fun n u ->
      List.map (CU.Unit_o.named u) ~f:(fun (name, s) -> output (CU.unit_port n name) s))
    @ List.concat_mapi engines ~f:(fun n e ->
      List.map2_exn (R.Engine.O.to_list R.Engine.O.port_names) (R.Engine.O.to_list e) ~f:(fun name s ->
        output (Printf.sprintf "e%d_%s" n name) s))
  in
  Circuit.create_exn ~name:"protoemu_core_view" (outs @ [ output "evt_q" cu.CU.O.evt ])
;;

let () =
  match Stdlib.Sys.argv with
  | [| _; dir |] when not (String.equal dir "view") ->
    let file = Stdlib.Filename.concat dir "protoemu_core_units.v" in
    Rtl.output ~output_mode:(To_file file) Verilog (CU.circuit ());
    Stdio.printf "wrote %s\n" file
  | [| _; "view"; dir |] | [| _; "view"; dir; _ |] ->
    let variants, engine_variant =
      if Array.length Stdlib.Sys.argv = 4
      then (
        match variants_of Stdlib.Sys.argv.(3) with
        | Some v -> v
        | None ->
          Stdio.eprintf "gen_core.exe: unknown variant %s\n" Stdlib.Sys.argv.(3);
          Stdlib.exit 2)
      else CU.Variants.good, R.Engine.Variant.Good
    in
    let file = Stdlib.Filename.concat dir "protoemu_core_view.v" in
    Rtl.output ~output_mode:(To_file file) Verilog (core_view ~variants ~engine_variant ());
    Stdio.printf "wrote %s\n" file
  | _ -> usage ()
;;
