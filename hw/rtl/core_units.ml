(* The core-unit entry point (W4-D step D3; hw/README.md section 15.10; main-session ruling 12): the three core
   units (core, configuration table, FIFOs, timer, divergence outlet) and the chip EVT register, with every
   environment input of a unit as an input and every core and block output as an output. The chip
   (Stubs.Boundary) and the V2 core bench build the cores only through [create], so a bench result is about the
   chip's own wiring. No hierarchy level of its own: every register keeps its tools/lockstep/MAPPING.md name
   (core<n>_..., chip_evt).

   The wiring of one unit is D2's Core_stubs.core_unit (section 15.9.5), moved here unchanged; since W4-E step E1 the
   unit also holds the core's NCO (hw/rtl/nco.ml, section 15.11), and since step E2 the core's MODE and, on a core with
   INIT, INIT_HOLD and INIT's operand registers (hw/rtl/mode_init.ml, section 15.12); since W6-B1, on a core with a
   shadow unit, the shadow unit (hw/rtl/shadow.ml, hw/README-shadow.md), whose pin events leave through [Unit_o.shd]. What the chip does not drive yet
   (OP decode, the divergence latch, the bit engine, VIS) is an environment input ([Env]); Stubs.Boundary drives those
   with zeros and with the outputs of the Engine and Vis stubs (15.10.4). The shadow unit's ACCEPT (W6) enters a core
   with FOLLOW through [hooks] (section 15.12.5).

   [Variants] other than [Variants.good] are planted defects for the tests: the block variants of sections 15.8
   and 15.9.6 (all three units; the NCO's of 15.11.3 since W4-E step E1), and [Wiring] (test/rtl/test_core_units.ml, section 15.10.3; one line each, none
   drops a port). *)

(* [open Hardcaml] shadows hw/rtl/fifo.ml with Hardcaml.Fifo: bind the FIFO block first (as in core_stubs.ml) *)
module Rtl_fifo = Fifo
open! Base
open Hardcaml
open Signal
module Fifo = Rtl_fifo

(* the environment inputs of one core unit (hw/README.md section 15.10.1) *)
module Env = struct
  type 'a t =
    { dout : 'a [@bits 16] (* DOUT of the core's program macro *)
    ; op_start : 'a
    ; op_stop : 'a
    ; op_step : 'a
    ; op_reset : 'a
    ; op_wr : 'a (* write-register OP: X, Y, TR, PC, FLAG_CLR *)
    ; op_wr_idx : 'a [@bits 3]
    ; op_wr_data : 'a [@bits 16]
    ; wcfg : 'a (* write-config OP *)
    ; wcfg_addr : 'a [@bits 6]
    ; wcfg_data : 'a [@bits 16]
    ; push_tx : 'a (* push-TX OP *)
    ; push_data : 'a [@bits 16]
    ; pop_rx : 'a (* pop-RX OP *)
    ; latched : 'a (* the divergence latch takes this core's FW entry in this cycle *)
    ; vis : 'a [@bits 4]
    ; vis_prev : 'a [@bits 4]
    ; op_mode : 'a (* an accepted switch-MODE OP (W4-G; since W4-E step E2, section 15.12.5) *)
    ; op_mode_val : 'a (* its new MODE, 1 = SHADOW *)
    ; rephase : 'a (* W4-F: a clock-recovery re-phase acts in this cycle (since W4-E step E1; section 15.11.1) *)
    ; engine_owned : 'a (* W4-F: an engine-owned slot (since W4-E step E1) *)
    ; outb_blk : 'a
    ; inb_blk : 'a
    ; crcok : 'a
    ; stufferr : 'a
    ; pkteop : 'a
    ; bareeop : 'a
    ; pidreg : 'a [@bits 8]
    ; flag_set : 'a [@bits 2] (* engine hooks: [0] UNDERRUN, [1] OVERRUN *)
    ; flag_clr : 'a [@bits 2]
    ; rxbit : 'a (* W4-F step F1 (hw/README.md 18.3): the engine's RXBIT and its vpin latch write *)
    ; eng_out_we : 'a [@bits 4]
    ; eng_out_val : 'a [@bits 4]
    ; eng_oe_we : 'a [@bits 4]
    ; eng_oe_val : 'a [@bits 4]
    ; eng_ins : 'a (* W4-F step F2 (hw/README.md 18.10.1): the packet engine's ISR and RX-FIFO actions *)
    ; eng_ins_bit : 'a
    ; eng_clr : 'a
    ; eng_close : 'a
    ; eng_push : 'a
    ; eng_push_word : 'a [@bits 16]
    ; eng_lrn_slot : 'a (* W6-B2 (hw/README-shadow.md 9.2): the engine's learn slot, LEARN insert and its bit *)
    ; eng_lrn_ins : 'a
    ; eng_lrn_bit : 'a
    }
  [@@deriving hardcaml]
end

(* the outputs of one core unit *)
module Unit_o = struct
  type 'a t =
    { core : 'a Core.O.t
    ; cfg : 'a Cfg_table.O.t
    ; fifo : 'a Fifo.O.t
    ; timer : 'a Timer.O.t
    ; div : 'a Divergence.O.t
    ; nco : 'a Nco.O.t (* since W4-E step E1 *)
    ; mi : 'a Mode_init.O.t (* since W4-E step E2 *)
    ; shd : 'a Shadow_hook.From_shadow.t option (* W6-B1: Some on a core with a shadow unit (hw/README-shadow.md section 3) *)
    }

  (* every output with its port-name suffix: Core.O names as they are, the blocks' prefixed (section 15.10.2) *)
  let named (u : 'a t) =
    let with_prefix p names values = List.zip_exn (List.map names ~f:(fun n -> p ^ n)) values in
    with_prefix "" (Core.O.to_list Core.O.port_names) (Core.O.to_list u.core)
    @ with_prefix "cfg_" (Cfg_table.O.to_list Cfg_table.O.port_names) (Cfg_table.O.to_list u.cfg)
    @ with_prefix "fifo_" (Fifo.O.to_list Fifo.O.port_names) (Fifo.O.to_list u.fifo)
    @ with_prefix "tmr_" (Timer.O.to_list Timer.O.port_names) (Timer.O.to_list u.timer)
    @ with_prefix "div_" (Divergence.O.to_list Divergence.O.port_names) (Divergence.O.to_list u.div)
    @ with_prefix "nco_" (Nco.O.to_list Nco.O.port_names) (Nco.O.to_list u.nco)
    @ with_prefix "mi_" (Mode_init.O.to_list Mode_init.O.port_names) (Mode_init.O.to_list u.mi)
    @ Option.value_map u.shd ~default:[] ~f:(fun s ->
      with_prefix "shd_" (Shadow_hook.From_shadow.to_list Shadow_hook.From_shadow.port_names)
        (Shadow_hook.From_shadow.to_list s))
  ;;
end

(* the ACCEPT hook of one core (W6's shadow unit; W4-E step E2, section 15.12.5): read only on a core with FOLLOW *)
module Hook = struct
  type 'a t =
    { accept : 'a
    ; accept_err : 'a [@bits 9]
    }
  [@@deriving hardcaml]

  let none = { accept = Signal.gnd; accept_err = Signal.zero 9 }
end

module O = struct
  type 'a t =
    { units : 'a Unit_o.t list (* core n at position n *)
    ; evt : 'a (* chip_evt *)
    }
end

(* planted wiring defects (section 15.10.3) *)
module Wiring = struct
  type t =
    | Good
    | Dout_swapped (* cores 0 and 1 read each other's DOUT *)
    | Latched_swapped (* cores 0 and 2 exchange the latch input *)
    | Env_swapped (* cores 1 and 2 exchange every env input except DOUT and latched *)
    | Host_evt_swapped (* the host EVT set and clear masks exchanged *)
  [@@deriving sexp_of]

  let planted =
    [ "dout_swapped", Dout_swapped
    ; "latched_swapped", Latched_swapped
    ; "env_swapped", Env_swapped
    ; "host_evt_swapped", Host_evt_swapped
    ]
  ;;
end

module Variants = struct
  type t =
    { core : Core.Variant.t
    ; cfg : Cfg_table.Variant.t
    ; fifo : Fifo.Variant.t
    ; timer : Timer.Variant.t
    ; div : Divergence.Variant.t
    ; nco : Nco.Variant.t
    ; mi : Mode_init.Variant.t
    ; wiring : Wiring.t
    ; shd : Shadow.Variant.t (* W6-B1: the shadow unit (hw/rtl/shadow.ml) and its unit wiring *)
    }
  [@@deriving sexp_of]

  let good =
    { core = Core.Variant.Good
    ; cfg = Cfg_table.Variant.Good
    ; fifo = Fifo.Variant.Good
    ; timer = Timer.Variant.Good
    ; div = Divergence.Variant.Good
    ; nco = Nco.Variant.Good
    ; mi = Mode_init.Variant.Good
    ; wiring = Wiring.Good
    ; shd = Shadow.Variant.Good
    }
  ;;
end

(* calls of [create] in this process: test instrumentation for section 15.10.4, no logic *)
let elaborations = ref 0

(* one unit: the core and its four blocks (section 15.9.5), every environment input from [e] *)
let unit_ (v : Variants.t) ~params ~index scope ~clock ~rst_sync_n ~(e : Signal.t Env.t) ~(hook : Signal.t Hook.t) ~evt
  : Signal.t Unit_o.t
  =
  let co = Core.O.map Core.O.port_widths ~f:wire in
  let dout = e.dout in
  let texp = wire 1 in
  (* MODE, INIT_HOLD and INIT's operands (W4-E step E2, section 15.12.1) *)
  let mi =
    Mode_init.create
      ~variant:v.mi
      ~params
      ~index
      scope
      { Mode_init.I.clock
      ; rst_sync_n
      ; op_reset = e.op_reset
      ; op_mode = e.op_mode
      ; op_mode_val = e.op_mode_val
      ; halted = co.halted
      ; refetch = co.refetch
      ; retire = co.retire
      ; tr = co.tr
      ; dout
      ; vis = e.vis
      ; vis_prev = e.vis_prev
      ; texp
      }
  in
  let cfg =
    Cfg_table.create
      ~variant:v.cfg
      ~params
      ~index
      scope
      { Cfg_table.I.clock
      ; rst_sync_n
      ; op_reset = e.op_reset
      ; wcfg = e.wcfg
      ; wcfg_addr = e.wcfg_addr
      ; wcfg_data = e.wcfg_data
      ; retire = co.retire
      ; dout
      ; x = co.x
      ; y = co.y
      }
  in
  let fifo =
    Fifo.create
      ~variant:v.fifo
      ~params
      ~index
      scope
      { Fifo.I.clock
      ; rst_sync_n
      ; op_reset = e.op_reset
      ; push_tx = e.push_tx
      ; push_data = e.push_data
      ; pop_rx = e.pop_rx
      ; op_wr = e.op_wr
      ; op_wr_idx = e.op_wr_idx
      ; op_wr_data = e.op_wr_data
      ; retire = co.retire
      ; dout
      ; x = co.x
      ; y = co.y
      ; isr = co.isr
      ; pidreg = e.pidreg
      ; nostall = cfg.nostall
      ; isr_thr = cfg.isr_thr
      ; flag_set = e.flag_set |: concat_msb [ co.lrn_lost; gnd ] (* W6-B2: a dropped learned bit sets OVERRUN *)
      ; flag_clr = e.flag_clr
      ; apull = co.apull
      ; apush = co.apush
      ; apush_word = co.apush_word
      ; fw_lost = co.fw_lost (* W4-F step F2 *)
      ; epush = e.eng_push
      ; epush_word = e.eng_push_word
      }
  in
  let nco =
    Nco.create
      ~variant:v.nco
      ~params
      ~index
      scope
      { Nco.I.clock
      ; rst_sync_n
      ; op_reset = e.op_reset
      ; halted = co.halted
      ; retire = co.retire
      ; dout
      ; met = co.met
      ; nco_restart = cfg.nco_restart
      ; nco_per = cfg.nco_per_h @: cfg.nco_per_l
      ; nco_h = cfg.nco_h_h @: cfg.nco_h_l
      ; clkrec_adv = select cfg.nco_ctl 7 4
      ; rephase = e.rephase
      ; engine_owned = e.engine_owned
      ; init_anchor = mi.init_anchor
      ; follow_en = bit cfg.nco_ctl 1
      ; mode = mi.mode
      ; accept = hook.accept
      ; accept_err = hook.accept_err
      }
  in
  let timer =
    Timer.create
      ~variant:v.timer
      ~index
      scope
      { Timer.I.clock
      ; rst_sync_n
      ; op_reset = e.op_reset
      ; issue = co.issue
      ; stall = co.stall
      ; retire = co.retire
      ; exec = co.exec
      ; dout
      ; tr = co.tr
      ; met = co.met
      ; k_t = cfg.k_t
      ; t_src = cfg.t_src
      ; tcfg_wr = cfg.tcfg_wr
      ; tick_d = nco.tick_d
      ; init_load = mi.t_load
      ; init_count = mi.t_count
      ; init_tout_wr = mi.tout_wr
      ; init_tout = mi.tout_val
      }
  in
  texp <== timer.texp;
  let div =
    Divergence.create
      ~variant:v.div
      ~params
      ~index
      scope
      { Divergence.I.clock
      ; rst_sync_n
      ; op_reset = e.op_reset
      ; fw_trap = co.fw_trap
      ; retire = co.retire
      ; dout
      ; met = co.met
      ; halt_on_div = cfg.halt_on_div
      ; latched = e.latched
      }
  in
  (* W6-B2: the shadow unit's LEARN outputs to the core (0 on a core without a shadow unit) *)
  let lrn_mask_w = wire 4
  and lrn_we_w = wire 4
  and lrn_ins_w = wire 4 in
  let o =
    Core.create
      ~variant:v.core
      ~learn:
        { Core.Learn_i.lrn_mask = lrn_mask_w
        ; lrn_we = lrn_we_w
        ; lrn_ins = lrn_ins_w
        ; eng_lrn_slot = e.eng_lrn_slot
        ; eng_lrn_ins = e.eng_lrn_ins
        ; eng_lrn_bit = e.eng_lrn_bit
        }
      ~index
      scope
      { Core.I.clock
      ; rst_sync_n
      ; dout
      ; op_start = e.op_start
      ; op_stop = e.op_stop
      ; op_step = e.op_step
      ; op_reset = e.op_reset
      ; op_wr = e.op_wr
      ; op_wr_idx = e.op_wr_idx
      ; op_wr_data = e.op_wr_data
      ; evt
      ; vis = e.vis
      ; vis_prev = e.vis_prev
      ; cfg_ws = cfg.ws
      ; cfg_we = cfg.we
      ; cfg_osr_thr = cfg.osr_thr
      ; cfg_vp_a = cfg.vp_a
      ; cfg_vp_b = cfg.vp_b
      ; txne = fifo.txne
      ; rxnf = fifo.rxnf
      ; tx_head = fifo.tx_head
      ; tx_empty_b = fifo.tx_empty_b
      ; rx_full_b = fifo.rx_full_b
      ; underrun = fifo.underrun
      ; overrun = fifo.overrun
      ; texp = timer.texp
      ; tout = timer.tout
      ; div_halt = div.div_halt
      ; tickp = nco.tickp
      ; init_hold = mi.init_hold
      ; outb_blk = e.outb_blk
      ; inb_blk = e.inb_blk
      ; crcok = e.crcok
      ; stufferr = e.stufferr
      ; pkteop = e.pkteop
      ; bareeop = e.bareeop
      ; pidreg = e.pidreg
      ; cfg_isr_thr = cfg.isr_thr
      ; cfg_osr_dir = bit cfg.shift_ctl 8
      ; cfg_isr_dir = bit cfg.shift_ctl 9
      ; cfg_autopull = bit cfg.shift_ctl 10
      ; cfg_autopush = bit cfg.shift_ctl 11
      ; cfg_tx_idle = bit cfg.shift_ctl 13
      ; cfg_tx_en = bit cfg.be_ctl 0
      ; cfg_rx_en = bit cfg.be_ctl 1
      ; rxbit = e.rxbit
      ; eng_out_we = e.eng_out_we
      ; eng_out_val = e.eng_out_val
      ; eng_oe_we = e.eng_oe_we
      ; eng_oe_val = e.eng_oe_val
      ; eng_ins = e.eng_ins (* W4-F step F2 *)
      ; eng_ins_bit = e.eng_ins_bit
      ; eng_clr = e.eng_clr
      ; eng_close = e.eng_close
      ; eng_push = e.eng_push
      }
  in
  Core.O.iter2 co o ~f:( <== );
  (* the shadow unit (W6-B1; hw/README-shadow.md sections 1-3, the To_shadow sources of section 2) on a core with a
     shadow unit; the LEARN fields since W6-B2 (README-shadow 9.2). Planted: Mn_is_md feeds the latches as held to mn;
     Shd_everywhere builds the unit on every core and gives it its own CHECK copy, written by SHADOW_A write OPs, in
     place of Cfg_table's (a unit whose CHECK is Cfg_table's constant 0 is removed by constant folding, so building
     it alone is no defect) *)
  let shd =
    let everywhere = Poly.equal v.shd Shadow.Variant.Shd_everywhere in
    if Cfg_table.has_shadow params ~index || everywhere
    then (
      let mn_is_md = Poly.equal v.shd Shadow.Variant.Mn_is_md in
      let shadow_a_wr = e.wcfg &: (e.wcfg_addr ==:. 0x18) in
      let check =
        if everywhere
        then (
          let q = wire 4 in
          q <== reg (Rst.spec ~clock ~rst_sync_n ()) (mux2 shadow_a_wr (sel_bottom e.wcfg_data 4) q);
          q)
        else sel_bottom cfg.shadow_a 4
      in
      Some
        (Shadow.create
           ~variant:v.shd
           ~index
           scope
           ~clock
           ~rst_sync_n
           { Shadow_hook.To_shadow.processed = ~:(co.halted) &: ~:(e.op_reset)
           ; mode = mi.mode
           ; check
           ; learn = bit cfg.shadow_a 4
           ; e = sel_bottom cfg.shadow_el 8
           ; l = select cfg.shadow_el 15 8
           ; od = sel_bottom cfg.vpin_od 4
           ; vis = e.vis
           ; vis_prev = e.vis_prev
           ; vout = co.vout
           ; voe = co.voe
           ; vout_mn = (if mn_is_md then co.vout else co.vout_mn)
           ; voe_mn = (if mn_is_md then co.voe else co.voe_mn)
           ; init_anchor = mi.init_anchor
           ; init_v = mi.init_v
           ; mode_switch = e.op_mode
           ; mode_new = e.op_mode_val
           ; shadow_a_wr
           ; check_new = sel_bottom e.wcfg_data 4
           ; core_reset = e.op_reset
           ; lrn_start = co.lrn_start
           ; lrn_eng = e.eng_lrn_slot
           ; vp_a = cfg.vp_a
           ; pkt_mode = (if (params.Params.pkt_hw lsr index) land 1 = 1 then bit cfg.be_pins 5 else gnd)
           ; diff = bit cfg.be_pins 4
           ; tx_en = bit cfg.be_ctl 0
           ; tick = nco.tick
           }))
    else None
  in
  (match shd with
   | Some s ->
     lrn_mask_w <== s.Shadow_hook.From_shadow.lrn_mask;
     lrn_we_w <== s.Shadow_hook.From_shadow.lrn_sample;
     lrn_ins_w <== s.Shadow_hook.From_shadow.lrn_ins
   | None ->
     lrn_mask_w <== zero 4;
     lrn_we_w <== zero 4;
     lrn_ins_w <== zero 4);
  { Unit_o.core = o; cfg; fifo; timer; div; nco; mi; shd }
;;

let swap a b n = if n = a then b else if n = b then a else n

let create
  ?(variants = Variants.good)
  ?(params = Params.w4_w5)
  ?hooks
  scope
  ~clock
  ~rst_sync_n
  ~(env : Signal.t Env.t list)
  ~host_evt_set
  ~host_evt_clr
  : Signal.t O.t
  =
  if List.length env <> Params.n_cores
  then Stdlib.invalid_arg (Printf.sprintf "Core_units.create: %d environments, want 3" (List.length env));
  let hooks = Option.value hooks ~default:(List.init Params.n_cores ~f:(fun _ -> Hook.none)) in
  if List.length hooks <> Params.n_cores
  then Stdlib.invalid_arg (Printf.sprintf "Core_units.create: %d hooks, want 3" (List.length hooks));
  Int.incr elaborations;
  let env = Array.of_list env in
  let hooks = Array.of_list hooks in
  let v = variants in
  (* the environment of unit n: env n, except where a planted wiring defect takes another core's input *)
  let env_of n =
    let src_env, src_dout, src_latched =
      match v.wiring with
      | Wiring.Env_swapped -> swap 1 2 n, n, n
      | Wiring.Dout_swapped -> n, swap 0 1 n, n
      | Wiring.Latched_swapped -> n, n, swap 0 2 n
      | Wiring.Good | Wiring.Host_evt_swapped -> n, n, n
    in
    { env.(src_env) with Env.dout = env.(src_dout).dout; latched = env.(src_latched).latched }
  in
  let evt = wire Evt.width in
  let units =
    List.init Params.n_cores ~f:(fun index ->
      unit_ v ~params ~index scope ~clock ~rst_sync_n ~e:(env_of index) ~hook:hooks.(index) ~evt)
  in
  let host_set, host_clr =
    match v.wiring with
    | Wiring.Host_evt_swapped -> host_evt_clr, host_evt_set
    | Wiring.Good | Wiring.Dout_swapped | Wiring.Latched_swapped | Wiring.Env_swapped -> host_evt_set, host_evt_clr
  in
  let evt_q =
    Evt.create
      ~variant:(Core.Variant.evt v.core)
      scope
      ~clock
      ~rst_sync_n
      ~sets:(List.map units ~f:(fun u -> u.Unit_o.core.Core.O.evt_set) @ [ host_set ])
      ~clrs:(List.map units ~f:(fun u -> u.Unit_o.core.Core.O.evt_clr) @ [ host_clr ])
  in
  evt <== evt_q;
  { O.units; evt = evt_q }
;;

let env_port n name = Printf.sprintf "env%d_%s" n name
let hook_port n name = Printf.sprintf "hook%d_%s" n name
let unit_port n name = Printf.sprintf "u%d_%s" n name

(* the entry point as a circuit: every environment input and the host EVT pair an input port, the ACCEPT hook an
   input port on a core with FOLLOW (since W4-E step E2), every unit output and chip_evt an output port (section
   15.10.2) *)
let circuit ?variants ?(params = Params.w4_w5) () =
  let scope = Scope.create ~flatten_design:true () in
  let clock = input "clock" 1
  and rst_sync_n = input "rst_sync_n" 1 in
  let env =
    List.init Params.n_cores ~f:(fun n ->
      Env.map2 Env.port_names Env.port_widths ~f:(fun name w -> input (env_port n name) w))
  in
  let host_evt_set = input "host_evt_set" Evt.width
  and host_evt_clr = input "host_evt_clr" Evt.width in
  let hooks =
    List.init Params.n_cores ~f:(fun n ->
      if Cfg_table.has_follow params ~index:n
      then Hook.map2 Hook.port_names Hook.port_widths ~f:(fun name w -> input (hook_port n name) w)
      else Hook.none)
  in
  let o = create ?variants ~params ~hooks scope ~clock ~rst_sync_n ~env ~host_evt_set ~host_evt_clr in
  let outs =
    List.concat_mapi o.units ~f:(fun n u ->
      List.map (Unit_o.named u) ~f:(fun (name, s) -> output (unit_port n name) s))
  in
  Circuit.create_exn ~name:"protoemu_core_units" (outs @ [ output "evt_q" o.evt ])
;;
