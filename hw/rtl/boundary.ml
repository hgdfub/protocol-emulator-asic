(* The chip boundary (W4-G step G2; hw/README.md sections 16.3, 16.9.5, 16.10; tape.md §2; isa.md at tag s13-w4a §1.5,
   §3.3.3, §3.13.3, A.8, A.9; rd RD-72, RD-38). Its input ports are only M (ext), the OP bus, clk and rst_sync (RD-72);
   every other port is a read-only output (pads, mask, CNT, OSEL_UO, PCs, RAN, BUSY, the host_if fields and the A.9 read
   map). It owns the three program macros prog_sram_0/1/2 (RD-76) and holds the three core units (Core_units.create,
   section 15.10.4), the OP decode (hw/rtl/op_decode.ml), the scrub and the program-port multiplexer (scrub.ml), the
   chip configuration table (chip_cfg.ml), the crossbar (crossbar.ml), the cycle counter, the chip EVT register (in
   Core_units) and the divergence latch (div_latch.ml).

   The bit engine (hw/rtl/engine.ml, W4-F step F1, section 18.2) replaces Core_stubs.Engine: one per core, reading
   the unit's outputs and driving its env engine fields. The shadow unit (hw/rtl/shadow.ml, W6-B1) is built inside
   each shadow core's unit; its pin events (Core_units.Unit_o.shd) go to the divergence latch. Still a stub: the ACCEPT
   hook of a FOLLOW core (Core_stubs.Shadow, W6). Up to b84d0f4d every core and block output also joined the boundary
   sink, whose unfoldable 0 was ORed into the pads (as in Stubs.Boundary since D1); since W7-R4 (hw/README.md 26.2) the
   pads are the crossbar's outputs alone, and logic that no output reaches is dropped (the list is in 26.2).

   [Variant] values other than [Good] are planted wiring defects for test/rtl/test_boundary_g2.ml only; the W6-B2
   values (after Pidreg_not_routed, not in [planted]) select an engine planted defect for test/rtl/shadow/test_learn.ml.
   W6-B2: each engine also reads its core's LEARN state (From_shadow.eng_learn, learn_lvl, learn_valid; 0 on a core
   without a shadow unit) and Core.O.txh_lrn, and drives the env fields eng_lrn_slot, eng_lrn_ins, eng_lrn_bit
   (hw/README-shadow.md 9.2). *)

(* [open Hardcaml] shadows hw/rtl/fifo.ml with Hardcaml.Fifo: bind the FIFO block first (as in core_units.ml) *)
module Rtl_fifo = Fifo
open! Base
open Hardcaml
open Signal
module Fifo = Rtl_fifo

module Variant = struct
  type t =
    | Good
    | Prog_addr_swapped (* macro 1 gets core 2's request address *)
    | Mode_val_inverted (* sub 5 selects SHADOW, sub 6 DRIVE *)
    | Rmap_ill_bit3 (* FLAGS: ILL at bit 3, OVERRUN at bit 4 *)
    | Attn_not_routed (* the crossbar's ATTN source is 0 *)
    | Latch_raw_trap (* the latch takes core<n>_trap without the RESET gate (OP-21) *)
    | Rxbit_not_routed (* W4-F: the core's INB reads 0 instead of the engine's RXBIT *)
    | Pidreg_not_routed (* W4-F step F2: the unit's PIDREG (MOV source, PUSH PIDREG, read map) is 0 *)
    (* W6-B2: every engine built with this Engine.Variant *)
    | Engine of Engine.Variant.t
  [@@deriving sexp_of]

  let planted =
    [ "prog_addr_swapped", Prog_addr_swapped
    ; "mode_val_inverted", Mode_val_inverted
    ; "rmap_ill_bit3", Rmap_ill_bit3
    ; "attn_not_routed", Attn_not_routed
    ; "latch_raw_trap", Latch_raw_trap
    ; "rxbit_not_routed", Rxbit_not_routed
    ; "pidreg_not_routed", Pidreg_not_routed
    ]
  ;;
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; ext : 'a [@bits 13] (* M (isa §1.5, tape §2.3); bit order of isa §9.4 *)
    ; op_valid : 'a
    ; op_type : 'a [@bits 3]
    ; op_addr : 'a [@bits 10]
    ; op_data : 'a [@bits 16]
    }
  [@@deriving hardcaml]
end

let rmap_words = 64

module O = struct
  type 'a t =
    { uo_out_lo : 'a [@bits 7]
    ; uio_out : 'a [@bits 8]
    ; uio_oe : 'a [@bits 8]
    ; mask : 'a [@bits 8] (* chip_rbe2, to the M former *)
    ; cnt : 'a [@bits 32] (* chip_cycle *)
    ; osel_uo : 'a [@bits 35]
    ; pc : 'a [@bits 24] (* core<n>_pc at [8n+7:8n] *)
    ; ran : 'a [@bits 3]
    ; busy : 'a (* chip_scrub_active *)
    ; halted : 'a [@bits 3]
    ; ill : 'a [@bits 3]
    ; op_rej : 'a
    ; attn : 'a
    ; tx_count : 'a [@bits 12]
    ; rx_count : 'a [@bits 12]
    ; rx_head : 'a [@bits 48]
    ; rmap : 'a [@bits 1024] (* A.9 word RA at [16 RA + 15 : 16 RA] *)
    }
  [@@deriving hardcaml]
end

let prog_instances = [ "prog_sram_0"; "prog_sram_1"; "prog_sram_2" ]

(* a constant as a named wire (a node the MAPPING rows resolve) *)
let named_const scope name ~width v =
  let w = Scope.naming scope (wire width) name in
  w <== of_int ~width v;
  w
;;

let create ?(variant = Variant.Good) ?(core_variants = Core_units.Variants.good) ?(params = Params.w4_w5) storage scope (i : Signal.t I.t)
  : Signal.t O.t
  =
  let ( -- ) = Scope.naming scope in
  let is v = Poly.equal variant v in
  let n_cores = Params.n_cores in
  let clock = i.clock
  and rst_sync_n = i.rst_sync_n in
  (* the core units, every environment input through a wire assigned below *)
  let env_w = List.init n_cores ~f:(fun _ -> Core_units.Env.map Core_units.Env.port_widths ~f:wire) in
  let host_set_w = wire Evt.width
  and host_clr_w = wire Evt.width in
  let hooks =
    List.init n_cores ~f:(fun index ->
      if Cfg_table.has_follow params ~index
      then (
        let sh = Core_stubs.Shadow.create scope { Core_stubs.Shadow.I.clock; rst_sync_n } in
        { Core_units.Hook.accept = sh.Core_stubs.Shadow.O.accept; accept_err = sh.Core_stubs.Shadow.O.accept_err })
      else Core_units.Hook.none)
  in
  let cu =
    Core_units.create ~variants:core_variants ~params ~hooks scope ~clock ~rst_sync_n ~env:env_w ~host_evt_set:host_set_w ~host_evt_clr:host_clr_w
  in
  let units = cu.Core_units.O.units in
  let core n = (List.nth_exn units n).Core_units.Unit_o.core in
  let cat f = concat_lsb (List.map units ~f) in
  let cat_core f = cat (fun (u : Signal.t Core_units.Unit_o.t) -> f u.Core_units.Unit_o.core) in
  let cat_fifo f = cat (fun (u : Signal.t Core_units.Unit_o.t) -> f u.Core_units.Unit_o.fifo) in
  (* the scrub *)
  let active, scrub_addr = Scrub.controller scope ~clock ~rst_sync_n in
  (* the chip configuration table, written by the OP decode *)
  let cfg_wr = wire 1
  and cfg_a = wire 6
  and cfg_data = wire 16 in
  let cfg = Chip_cfg.create scope { Chip_cfg.I.clock; rst_sync_n; wr = cfg_wr; a = cfg_a; data = cfg_data } in
  let vpin_od = cat (fun (u : Signal.t Core_units.Unit_o.t) -> sel_bottom u.Core_units.Unit_o.cfg.Cfg_table.O.vpin_od 4) in
  let od =
    Op_decode.create
      ~params
      scope
      { Op_decode.I.clock
      ; rst_sync_n
      ; op_valid = i.op_valid
      ; op_type = i.op_type
      ; op_addr = i.op_addr
      ; op_data = i.op_data
      ; scrub = active
      ; halted = cat_core (fun c -> c.Core.O.halted)
      ; tx_count = cat_fifo (fun f -> f.Fifo.O.tx_count)
      ; rx_count = cat_fifo (fun f -> f.Fifo.O.rx_count)
      ; osel_uo = cfg.Chip_cfg.O.osel_uo
      ; vpin_od
      }
  in
  cfg_wr <== od.Op_decode.O.chip_wr;
  cfg_a <== od.Op_decode.O.wcfg_addr;
  cfg_data <== od.Op_decode.O.wcfg_data;
  host_set_w <== od.Op_decode.O.host_set;
  host_clr_w <== od.Op_decode.O.host_clr;
  let mode_val = if is Variant.Mode_val_inverted then ~:(od.Op_decode.O.mode_val) else od.Op_decode.O.mode_val in
  (* the program macros behind the program-port multiplexer, on the named wires prog<n>_* (16.2.6) *)
  let douts =
    List.mapi prog_instances ~f:(fun n instance ->
      let c = core n in
      (* the core's own request, named for the tests and the harness (16.11): core<n>_req_ren, core<n>_req_addr *)
      let req field s =
        let w = wire (width s) -- Printf.sprintf "core%d_req_%s" n field in
        w <== s;
        w
      in
      let req_ren = req "ren" c.Core.O.ren
      and req_addr = req "addr" c.Core.O.addr in
      let core_addr = if is Variant.Prog_addr_swapped && n = 1 then (core 2).Core.O.addr else req_addr in
      let p =
        Scrub.port
          ~rst_sync_n
          ~active
          ~scrub_addr
          ~wprog:(bit od.Op_decode.O.wprog n)
          ~wprog_addr:od.Op_decode.O.prog_addr
          ~wprog_data:od.Op_decode.O.prog_data
          ~core_ren:req_ren
          ~core_addr
          ()
      in
      let named field s =
        let w = wire (width s) -- Printf.sprintf "prog%d_%s" n field in
        w <== s;
        w
      in
      (Sram.Prog.create
         storage
         ~instance
         scope
         { Sram.Prog.I.clock
         ; men = named "men" p.Scrub.Port.men
         ; wen = named "wen" p.Scrub.Port.wen
         ; ren = named "ren" p.Scrub.Port.ren
         ; addr = named "addr" p.Scrub.Port.addr
         ; din = named "din" p.Scrub.Port.din
         })
        .dout)
  in
  let cycle = Cycle_counter.create scope ~clock ~rst_sync_n in
  (* the crossbar *)
  let latch_attn = wire 1
  and latch_trig = wire 1 in
  let cb =
    Crossbar.create
      scope
      { Crossbar.I.clock
      ; rst_sync_n
      ; m = i.ext
      ; listen_en = cfg.Chip_cfg.O.listen_en
      ; osel_uo = cfg.Chip_cfg.O.osel_uo
      ; osel_uio = cfg.Chip_cfg.O.osel_uio
      ; vout = cat_core (fun c -> c.Core.O.vout)
      ; voe = cat_core (fun c -> c.Core.O.voe)
      ; od = vpin_od
      ; shadow = cat (fun (u : Signal.t Core_units.Unit_o.t) -> u.Core_units.Unit_o.mi.Mode_init.O.mode)
      ; insel = cat (fun (u : Signal.t Core_units.Unit_o.t) -> u.Core_units.Unit_o.cfg.Cfg_table.O.vpin_in)
      ; attn = (if is Variant.Attn_not_routed then gnd else latch_attn)
      ; trig_out = latch_trig
      }
  in
  (* the pin-event slot of each core with a shadow unit (W6-B1: Core_units.Unit_o.shd, hw/README-shadow.md section 3) *)
  let pins =
    List.mapi units ~f:(fun index (u : Signal.t Core_units.Unit_o.t) ->
      if Cfg_table.has_shadow params ~index
      then (
        let s = Option.value_exn ~message:"Boundary: a shadow core without Unit_o.shd" u.Core_units.Unit_o.shd in
        Some s.Shadow_hook.From_shadow.pins)
      else None)
  in
  let fw_event =
    cat (fun (u : Signal.t Core_units.Unit_o.t) ->
      let e = u.Core_units.Unit_o.div.Divergence.O.fw_event in
      if is Variant.Latch_raw_trap then e |: u.Core_units.Unit_o.core.Core.O.trap else e)
  in
  let latch =
    Div_latch.create
      ~params
      scope
      ~clock
      ~rst_sync_n
      ~cnt:cycle
      ~pc:(cat_core (fun c -> c.Core.O.pc))
      ~op_reset:od.Op_decode.O.reset
      ~fw_event
      ~fw_code:(cat (fun (u : Signal.t Core_units.Unit_o.t) -> u.Core_units.Unit_o.div.Divergence.O.fw_code))
      ~pins
      ~clear:od.Op_decode.O.clear_latch
  in
  latch_attn <== latch.Div_latch.O.attn;
  latch_trig <== latch.Div_latch.O.trig_out;
  (* the environment of core n (16.10) *)
  List.iteri env_w ~f:(fun n (w : Signal.t Core_units.Env.t) ->
    let u = List.nth_exn units n in
    let c = u.Core_units.Unit_o.core in
    let dout = List.nth_exn douts n in
    (* VIS and VIS_PREV of the core's vpins on the named wires core<n>_vis, core<n>_vis_prev (since G1, 16.6) *)
    let named name s =
      let x = wire (width s) -- Printf.sprintf "core%d_%s" n name in
      x <== s;
      x
    in
    let vis_n = named "vis" (select cb.Crossbar.O.vis ((4 * n) + 3) (4 * n))
    and vis_prev_n = named "vis_prev" (select cb.Crossbar.O.vis_prev ((4 * n) + 3) (4 * n)) in
    (* the bit engine of core n (W4-F, hw/README.md 18.2): reads the unit's outputs, drives its env fields *)
    let cfg_n = u.Core_units.Unit_o.cfg
    and fifo_n = u.Core_units.Unit_o.fifo in
    let shd_bit f = Option.value_map u.Core_units.Unit_o.shd ~default:gnd ~f in
    let eng =
      Engine.create
        ~variant:(match variant with Variant.Engine ev -> ev | _ -> Engine.Variant.Good)
        ~params
        ~index:n
        scope
        { Engine.I.clock
        ; rst_sync_n
        ; op_reset = bit od.Op_decode.O.reset n
        ; halted = c.Core.O.halted
        ; retire = c.Core.O.retire
        ; dout
        ; osr_cnt = c.Core.O.osr_cnt
        ; isr_cnt = c.Core.O.isr_cnt
        ; vout = c.Core.O.vout
        ; txh_wr = c.Core.O.txh_wr
        ; txh_bit = c.Core.O.txh_bit
        ; txh_idle = c.Core.O.txh_idle
        ; tick = u.Core_units.Unit_o.nco.Nco.O.tick
        ; tick_u = u.Core_units.Unit_o.nco.Nco.O.tick_u
        ; vis = vis_n
        ; vis_prev = vis_prev_n
        ; shift_ctl = cfg_n.Cfg_table.O.shift_ctl
        ; be_ctl = cfg_n.Cfg_table.O.be_ctl
        ; be_fmt = cfg_n.Cfg_table.O.be_fmt
        ; be_pins = cfg_n.Cfg_table.O.be_pins
        ; nco_ctl = cfg_n.Cfg_table.O.nco_ctl
        ; crc_poly = cfg_n.Cfg_table.O.crc_poly
        ; crc_init = cfg_n.Cfg_table.O.crc_init
        ; crc_xorout = cfg_n.Cfg_table.O.crc_xorout
        ; crc_resid = cfg_n.Cfg_table.O.crc_resid
        ; pkt_ctl = cfg_n.Cfg_table.O.pkt_ctl
        ; pkt_cfg = cfg_n.Cfg_table.O.pkt_cfg
        ; tx_empty = ~:(fifo_n.Fifo.O.txne)
        ; rx_full = ~:(fifo_n.Fifo.O.rxnf)
        ; isr = c.Core.O.isr
        ; lrn_on = shd_bit (fun s -> s.Shadow_hook.From_shadow.eng_learn)
        ; lrn_lvl = shd_bit (fun s -> s.Shadow_hook.From_shadow.learn_lvl)
        ; lrn_valid = shd_bit (fun s -> s.Shadow_hook.From_shadow.learn_valid)
        ; txh_lrn = c.Core.O.txh_lrn
        }
    in
    let b v = bit v n in
    let drv =
      { Core_units.Env.dout
      ; op_start = b od.Op_decode.O.start
      ; op_stop = b od.Op_decode.O.stop
      ; op_step = b od.Op_decode.O.step
      ; op_reset = b od.Op_decode.O.reset
      ; op_wr = b od.Op_decode.O.wr
      ; op_wr_idx = od.Op_decode.O.wr_idx
      ; op_wr_data = od.Op_decode.O.wr_data
      ; wcfg = b od.Op_decode.O.wcfg
      ; wcfg_addr = od.Op_decode.O.wcfg_addr
      ; wcfg_data = od.Op_decode.O.wcfg_data
      ; push_tx = b od.Op_decode.O.push
      ; push_data = od.Op_decode.O.push_data
      ; pop_rx = b od.Op_decode.O.pop
      ; latched = b latch.Div_latch.O.latched
      ; vis = vis_n
      ; vis_prev = vis_prev_n
      ; op_mode = b od.Op_decode.O.mode
      ; op_mode_val = mode_val
      ; rephase = eng.Engine.O.rephase
      ; engine_owned = eng.Engine.O.engine_owned
      ; outb_blk = eng.Engine.O.outb_blk
      ; inb_blk = eng.Engine.O.inb_blk
      ; crcok = eng.Engine.O.crcok
      ; stufferr = eng.Engine.O.stufferr
      ; pkteop = eng.Engine.O.pkteop
      ; bareeop = eng.Engine.O.bareeop
      ; pidreg = (if is Variant.Pidreg_not_routed then zero 8 else eng.Engine.O.pidreg)
      ; flag_set = eng.Engine.O.flag_set
      ; flag_clr = eng.Engine.O.flag_clr
      ; rxbit = (if is Variant.Rxbit_not_routed then gnd else eng.Engine.O.rxbit)
      ; eng_out_we = eng.Engine.O.out_we
      ; eng_out_val = eng.Engine.O.out_val
      ; eng_oe_we = eng.Engine.O.oe_we
      ; eng_oe_val = eng.Engine.O.oe_val
      ; eng_ins = eng.Engine.O.eng_ins
      ; eng_ins_bit = eng.Engine.O.eng_ins_bit
      ; eng_clr = eng.Engine.O.eng_clr
      ; eng_close = eng.Engine.O.eng_close
      ; eng_push = eng.Engine.O.eng_push
      ; eng_push_word = eng.Engine.O.eng_push_word
      ; eng_lrn_slot = eng.Engine.O.lrn_slot
      ; eng_lrn_ins = eng.Engine.O.lrn_ins
      ; eng_lrn_bit = eng.Engine.O.lrn_bit
      }
    in
    Core_units.Env.iter2 w drv ~f:( <== ));
  (* the A.9 read map (16.9.5) *)
  let words = Array.create ~len:rmap_words (zero 16) in
  let set ra s =
    if width s > 16 then Stdlib.invalid_arg "Boundary: read-map word wider than 16 bits";
    words.(ra) <- uresize s 16
  in
  List.iteri units ~f:(fun n (u : Signal.t Core_units.Unit_o.t) ->
    let c = u.Core_units.Unit_o.core
    and f = u.Core_units.Unit_o.fifo
    and e = List.nth_exn env_w n in
    let base = 16 * n in
    set base (concat_msb [ u.Core_units.Unit_o.mi.Mode_init.O.mode; c.Core.O.ran; c.Core.O.step; c.Core.O.run ]);
    set (base + 1) c.Core.O.pc;
    set (base + 2) c.Core.O.x;
    set (base + 3) c.Core.O.y;
    set (base + 4) c.Core.O.tr;
    set (base + 5) c.Core.O.isr;
    set (base + 6) c.Core.O.osr;
    set (base + 7) (concat_msb [ zero 3; c.Core.O.osr_cnt; zero 3; c.Core.O.isr_cnt ]);
    set (base + 8) (concat_msb [ f.Fifo.O.rx_count; f.Fifo.O.tx_count ]);
    let ill, ovr = if is Variant.Rmap_ill_bit3 then f.Fifo.O.overrun, c.Core.O.ill else c.Core.O.ill, f.Fifo.O.overrun in
    set
      (base + 9)
      (concat_msb
         [ e.Core_units.Env.bareeop
         ; e.Core_units.Env.pkteop
         ; e.Core_units.Env.stufferr
         ; e.Core_units.Env.crcok
         ; ill
         ; ovr
         ; f.Fifo.O.underrun
         ; c.Core.O.bitc
         ; u.Core_units.Unit_o.timer.Timer.O.tout
         ]);
    set (base + 10) e.Core_units.Env.pidreg);
  let l = latch in
  set 0x30 cu.Core_units.O.evt;
  set 0x31 (concat_msb [ l.Div_latch.O.attn; cb.Crossbar.O.listen; active; od.Op_decode.O.op_rej ]);
  set 0x32 (select l.Div_latch.O.cycle 31 16);
  set 0x33 (select l.Div_latch.O.cycle 15 0);
  set
    0x34
    (concat_msb
       [ l.Div_latch.O.kind
       ; l.Div_latch.O.core
       ; l.Div_latch.O.vpin
       ; l.Div_latch.O.expected
       ; l.Div_latch.O.observed
       ; l.Div_latch.O.pc
       ]);
  set 0x35 (sresize l.Div_latch.O.err 16);
  set 0x36 (concat_msb [ l.Div_latch.O.divcnt; l.Div_latch.O.code ]);
  set 0x3A (named_const scope "chip_param" ~width:16 (Params.param_word params));
  set 0x3B (named_const scope "chip_param2" ~width:16 (Params.param2_word params));
  let rmap = concat_lsb (Array.to_list words) in
  (* W7-R4 (hw/README.md 26.2; owner rulings Q18/Q19, Q22): no skeleton sink is ORed into the pads any more; the pads are
     the crossbar's outputs, and a signal no output reaches is not in the netlist *)
  { O.uo_out_lo = cb.Crossbar.O.uo_out_lo
  ; uio_out = cb.Crossbar.O.uio_out
  ; uio_oe = cb.Crossbar.O.uio_oe
  ; mask = cb.Crossbar.O.mask
  ; cnt = cycle
  ; osel_uo = cfg.Chip_cfg.O.osel_uo
  ; pc = cat_core (fun c -> c.Core.O.pc)
  ; ran = cat_core (fun c -> c.Core.O.ran)
  ; busy = active
  ; halted = cat_core (fun c -> c.Core.O.halted)
  ; ill = cat_core (fun c -> c.Core.O.ill)
  ; op_rej = od.Op_decode.O.op_rej
  ; attn = latch.Div_latch.O.attn
  ; tx_count = cat_fifo (fun f -> f.Fifo.O.tx_count)
  ; rx_count = cat_fifo (fun f -> f.Fifo.O.rx_count)
  ; rx_head = cat_fifo (fun f -> f.Fifo.O.rx_head)
  ; rmap
  }
;;

let hierarchical ?variant ?core_variants ?params storage scope i =
  let module H = Hierarchy.In_scope (I) (O) in
  H.hierarchical ~scope ~name:"protoemu_boundary" ~instance:"u_boundary" (create ?variant ?core_variants ?params storage) i
;;

(* the boundary alone, flattened, every I field an input port and every O field an output port: the build of the
   lockstep harness's --rtl cyclesim (storage default: the good Cyclesim stand-ins) *)
let circuit ?variant ?core_variants ?params ?(storage = Sram.Impl.Standin Sram.Standin_variant.Good) () =
  let scope = Scope.create ~flatten_design:true () in
  let i = I.map2 I.port_names I.port_widths ~f:Signal.input in
  let o = create ?variant ?core_variants ?params storage scope i in
  Circuit.create_exn ~name:"protoemu_boundary" (O.to_list (O.map2 O.port_names o ~f:Signal.output))
;;
