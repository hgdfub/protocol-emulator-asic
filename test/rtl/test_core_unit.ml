(* W4-D step D2: V1 Cyclesim tests of one core with its real D2 blocks (hw/README.md section 15.9.6), written
   from docs/specs/isa.md at tag s13-w4a (line numbers of that tag) and the readings of
   docs/plans/2026-11-19-w4-readings.md (rd).

   Harness (test only): one core (index 0) with Cfg_table, Fifo, Timer and Divergence (hw/rtl), a Sram.Prog
   stand-in, the chip EVT register (Evt) with one extra set/clear pair, and a one-entry stand-in of the W4-G
   divergence latch (latched = fw_event & ~full; full <- 0 on [latch_clr], else full | fw_event). Every other input
   is a port driven by the test: the OPs (core control, write-register, write-config, push TX, pop RX; at most one
   per cycle), VIS, TICKP, INIT_HOLD, the engine sources, PIDREG, tick_d, the FIFO flag hooks.

   Reference: [ref_step] composes the core transcription [Core_ref.ref_cycle] with a transcription of the D2
   blocks from the isa text: the configuration map (§2.15.3 L1220-1276 with the stored bits of RD-82; WRAP reset
   0xFF00; host beats CFGW at one address, L1215 and §4.16 L3339; the per-core RESET OP keeps the configuration
   and kills a CFGW of its cycle, §3.14.7 L2397-2400), the FIFOs (§2.11 L1034-1057: registered count, show-ahead
   head, no fall-through, both emptied by the per-core RESET OP), PULL/PUSH (§4.11 L3139-3147), UNDERRUN/OVERRUN
   (§3.7.3 L1964-1968, FLAG_CLR §2.15.5), T/PS/TOUT (§7.8.3 L6703-6730 reference implementation, §4.3
   L2745-2770, §3.5.5 L1879-1881, RD-12) and ASSERT/FW events/HALT_ON_DIV (§4.5 L2867-2910, §8.9.6 L7519-7530).
   In every cycle every core output, every block output and (after the edge) every D2 register by its
   tools/lockstep/MAPPING.md name is compared with it. Each group adds directed checks with literal values from
   the isa text.

   usage: test_core_unit.exe GROUP [good|VARIANT]
     GROUP = fifo pullpush flags timer tout cfg cfgw assert random auto epush (auto: W4-F step F1, autopull and
             autopush; epush: step F2, the engine's status push and the OVERRUN of a lost firmware action)
     VARIANT = one of [planted] below; each group must FAIL with its own planted defect and with [stub] (the D2
     blocks as they were in D1: the state before this step) *)

open Hardcaml
module E = Protoemu_isa.Encoding
module Core = Protoemu_rtl.Core
module Evt = Protoemu_rtl.Evt
module Sram = Protoemu_rtl.Sram
module Rst = Protoemu_rtl.Rst
module Cfg = Protoemu_rtl.Cfg_table
module Fifo = Protoemu_rtl.Fifo
module Timer = Protoemu_rtl.Timer
module Div = Protoemu_rtl.Divergence
open Core_ref

(* FIFO_DEPTH of the W4-W5 build (W4 plan 定3) *)
let depth = 8

type variants =
  { vcore : Core.Variant.t
  ; vcfg : Cfg.Variant.t
  ; vfifo : Fifo.Variant.t
  ; vtimer : Timer.Variant.t
  ; vdiv : Div.Variant.t
  }

let good = { vcore = Core.Variant.Good; vcfg = Cfg.Variant.Good; vfifo = Fifo.Variant.Good; vtimer = Timer.Variant.Good; vdiv = Div.Variant.Good }

let planted =
  [ "push_full_with_pop", { good with vfifo = Fifo.Variant.Push_full_with_pop }
  ; "pull_ignores_txne", { good with vcore = Core.Variant.Pull_ignores_txne }
  ; "clear_beats_event", { good with vfifo = Fifo.Variant.Clear_beats_event }
  ; "ps_not_restarted", { good with vtimer = Timer.Variant.Ps_not_restarted }
  ; "tout_on_m00", { good with vtimer = Timer.Variant.Tout_on_m00 }
  ; "nco_ctl_follow_bit", { good with vcfg = Cfg.Variant.Nco_ctl_follow_bit }
  ; "cfgw_beats_host", { good with vcfg = Cfg.Variant.Cfgw_beats_host }
  ; "halt_without_latch", { good with vdiv = Div.Variant.Halt_without_latch }
  ; "push_isr_full_width", { good with vfifo = Fifo.Variant.Push_isr_full_width }
  ; "apush_unmasked", { good with vfifo = Fifo.Variant.Apush_unmasked }
  ; "fw_push_kept", { good with vfifo = Fifo.Variant.Fw_push_kept }
  ; ( "stub"
    , { good with vcfg = Cfg.Variant.Stub; vfifo = Fifo.Variant.Stub; vtimer = Timer.Variant.Stub; vdiv = Div.Variant.Stub } )
  ]
;;

(* ------------------------------------------------------------------------------------------------ *)
(* harness                                                                                           *)

let harness (v : variants) =
  let scope = Scope.create ~flatten_design:true () in
  let open Signal in
  let clock = input "clock" 1
  and rst_sync_n = input "rst_sync_n" 1 in
  let op_reset = input "op_reset" 1
  and op_wr = input "op_wr" 1
  and op_wr_idx = input "op_wr_idx" 3
  and op_wr_data = input "op_wr_data" 16
  and pidreg = input "pidreg" 8 in
  (* W4-F step F2: the engine's status-word push feeds the core (collisions) and the FIFO *)
  let eng_push = input "eng_push" 1 in
  let co = Core.O.map Core.O.port_widths ~f:wire in
  let dout = wire 16
  and evt = wire 8 in
  let cfg =
    Cfg.create
      ~variant:v.vcfg
      ~index:0
      scope
      { Cfg.I.clock
      ; rst_sync_n
      ; op_reset
      ; wcfg = input "wcfg" 1
      ; wcfg_addr = input "wcfg_addr" 6
      ; wcfg_data = input "wcfg_data" 16
      ; retire = co.retire
      ; dout
      ; x = co.x
      ; y = co.y
      }
  in
  let fifo =
    Fifo.create
      ~variant:v.vfifo
      ~index:0
      scope
      { Fifo.I.clock
      ; rst_sync_n
      ; op_reset
      ; push_tx = input "push_tx" 1
      ; push_data = input "push_data" 16
      ; pop_rx = input "pop_rx" 1
      ; op_wr
      ; op_wr_idx
      ; op_wr_data
      ; retire = co.retire
      ; dout
      ; x = co.x
      ; y = co.y
      ; isr = co.isr
      ; pidreg
      ; nostall = cfg.nostall
      ; isr_thr = cfg.isr_thr
      ; flag_set = input "flag_set" 2
      ; flag_clr = input "flag_clr" 2
      ; apull = co.apull (* W4-F step F1 *)
      ; apush = co.apush
      ; apush_word = co.apush_word
      ; fw_lost = co.fw_lost (* W4-F step F2 *)
      ; epush = eng_push
      ; epush_word = input "eng_push_word" 16
      }
  in
  let tmr =
    Timer.create
      ~variant:v.vtimer
      ~index:0
      scope
      { Timer.I.clock
      ; rst_sync_n
      ; op_reset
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
      ; tick_d = input "tick_d" 1
      (* W4-E step E2: INIT is not in this harness (hw/README.md section 15.12.6) *)
      ; init_load = Signal.gnd
      ; init_count = Signal.gnd
      ; init_tout_wr = Signal.gnd
      ; init_tout = Signal.gnd
      }
  in
  let latched = wire 1 in
  let div =
    Div.create
      ~variant:v.vdiv
      ~index:0
      scope
      { Div.I.clock
      ; rst_sync_n
      ; op_reset
      ; fw_trap = co.fw_trap
      ; retire = co.retire
      ; dout
      ; met = co.met
      ; halt_on_div = cfg.halt_on_div
      ; latched
      }
  in
  let spec = Rst.spec ~clock ~rst_sync_n () in
  let latch_full = wire 1 in
  latch_full <== reg spec (mux2 (input "latch_clr" 1) gnd (latch_full |: div.fw_event));
  latched <== (div.fw_event &: ~:latch_full);
  let o =
    Core.create
      ~variant:v.vcore
      ~index:0
      scope
      { Core.I.clock
      ; rst_sync_n
      ; dout
      ; op_start = input "op_start" 1
      ; op_stop = input "op_stop" 1
      ; op_step = input "op_step" 1
      ; op_reset
      ; op_wr
      ; op_wr_idx
      ; op_wr_data
      ; evt
      ; vis = input "vis" 4
      ; vis_prev = input "vis_prev" 4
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
      ; texp = tmr.texp
      ; tout = tmr.tout
      ; div_halt = div.div_halt
      ; tickp = input "tickp" 1
      ; init_hold = input "init_hold" 1
      ; outb_blk = input "outb_blk" 1
      ; inb_blk = input "inb_blk" 1
      ; crcok = input "crcok" 1
      ; stufferr = input "stufferr" 1
      ; pkteop = input "pkteop" 1
      ; bareeop = input "bareeop" 1
      ; pidreg
      (* W4-F step F1: the new configuration fields from the table, the engine's by port *)
      ; cfg_isr_thr = cfg.isr_thr
      ; cfg_osr_dir = Signal.bit cfg.shift_ctl 8
      ; cfg_isr_dir = Signal.bit cfg.shift_ctl 9
      ; cfg_autopull = Signal.bit cfg.shift_ctl 10
      ; cfg_autopush = Signal.bit cfg.shift_ctl 11
      ; cfg_tx_idle = Signal.bit cfg.shift_ctl 13
      ; cfg_tx_en = Signal.bit cfg.be_ctl 0
      ; cfg_rx_en = Signal.bit cfg.be_ctl 1
      ; rxbit = input "rxbit" 1
      ; eng_out_we = input "eng_out_we" 4
      ; eng_out_val = input "eng_out_val" 4
      ; eng_oe_we = input "eng_oe_we" 4
      ; eng_oe_val = input "eng_oe_val" 4
      ; eng_ins = input "eng_ins" 1 (* W4-F step F2 *)
      ; eng_ins_bit = input "eng_ins_bit" 1
      ; eng_clr = input "eng_clr" 1
      ; eng_close = input "eng_close" 1
      ; eng_push
      }
  in
  Core.O.iter2 co o ~f:( <== );
  let q =
    Evt.create
      scope
      ~clock
      ~rst_sync_n
      ~sets:[ o.Core.O.evt_set; input "ext_set" 8 ]
      ~clrs:[ o.Core.O.evt_clr; input "ext_clr" 8 ]
  in
  evt <== q;
  let sram =
    Sram.Prog.create
      (Sram.Impl.Standin Sram.Standin_variant.Good)
      ~instance:"prog_sram_0"
      scope
      { Sram.Prog.I.clock; men = vdd; wen = gnd; ren = o.Core.O.ren; addr = o.Core.O.addr; din = zero 16 }
  in
  dout <== sram.Sram.Prog.O.dout;
  let out prefix n s = output (prefix ^ n) s in
  Circuit.create_exn
    ~name:"core_unit_harness"
    (Core.O.to_list (Core.O.map2 Core.O.port_names o ~f:(out "o_"))
     @ Cfg.O.to_list (Cfg.O.map2 Cfg.O.port_names cfg ~f:(out "cfg_"))
     @ Fifo.O.to_list (Fifo.O.map2 Fifo.O.port_names fifo ~f:(out "fifo_"))
     @ Timer.O.to_list (Timer.O.map2 Timer.O.port_names tmr ~f:(out "tmr_"))
     @ Div.O.to_list (Div.O.map2 Div.O.port_names div ~f:(out "div_"))
     @ [ output "evt_q" q; output "dout_q" dout; output "latch_full_q" latch_full ])
;;

(* ------------------------------------------------------------------------------------------------ *)
(* reference of the D2 blocks                                                                        *)

(* stored bits per address of core0 (RD-82; core0 has the shadow unit, FOLLOW_RTL = 0); 0 = no storage *)
let stored a =
  match a with
  | 0x00 -> 0x3FFF
  | 0x01 -> 0x001F
  | 0x02 -> 0xFFFF
  | 0x03 -> 0x00FF
  | 0x04 -> 0xFFFF
  | 0x05 -> 0x00FF
  | 0x06 -> 0x00F1
  | 0x08 -> 0x001F
  | 0x09 | 0x0A | 0x0B | 0x0C -> 0xFFFF
  | 0x0D -> 0x03FF
  | 0x0E -> 0x0001
  | 0x10 | 0x11 -> 0xFFFF
  | 0x12 -> 0x000F
  | 0x13 -> 0x003F
  | 0x14 -> 0x003F
  | 0x15 -> 0x0001
  | 0x18 -> 0x001F
  | 0x19 -> 0xFFFF
  | _ -> 0
;;

(* firmware-writable addresses, isa §2.15.3 L1270-1271 *)
let fw_addr a = (a >= 0x00 && a <= 0x06) || (a >= 0x08 && a <= 0x0E)
let fw_addrs = List.filter fw_addr (List.init 64 Fun.id)

(* the OP of a cycle: at most one *)
type hop =
  | H_none
  | H_core of op
  | H_wcfg of int * int
  | H_push of int
  | H_pop

(* inputs of the D2 harness that Core_ref.blk does not have *)
type xin =
  { mutable tick_d : bool
  ; mutable flag_set : int
  ; mutable flag_clr : int
  ; mutable latch_clr : bool
  ; mutable push_word : int (* W4-F step F2: the engine's status word (push: blk.eng_push) *)
  }

type bst =
  { cfg : int array (* logical value of each address 0x00-0x3F *)
  ; txm : int array
  ; txrd : int
  ; txc : int
  ; rxm : int array
  ; rxrd : int
  ; rxc : int
  ; und : bool
  ; ovr : bool
  ; t : int
  ; ps : int
  ; tout : bool
  ; latch_full : bool
  }

(* isa §2.17, RD-83: every register 0, FIFOs empty, configuration 0 except WRAP_END = 0xFF *)
let bst_reset () =
  { cfg = Array.init 64 (fun a -> if a = 0x10 then 0xFF00 else 0)
  ; txm = Array.make depth 0
  ; txrd = 0
  ; txc = 0
  ; rxm = Array.make depth 0
  ; rxrd = 0
  ; rxc = 0
  ; und = false
  ; ovr = false
  ; t = 0
  ; ps = 0
  ; tout = false
  ; latch_full = false
  }
;;

(* events of a cycle, for coverage *)
type ev =
  { e_pull : bool (* a PULL popped *)
  ; e_underrun : bool
  ; e_push : bool (* a PUSH pushed *)
  ; e_overrun : bool
  ; e_push_isr : bool
  ; e_apull_pop : bool (* W4-F step F1 *)
  ; e_apull_under : bool
  ; e_apush : bool
  ; e_apush_over : bool
  ; e_tout1 : bool
  ; e_tout0 : bool
  ; e_book : bool
  ; e_tcfg_in_wait : bool
  ; e_assert_fail : bool
  ; e_fw_trap : bool
  ; e_div_halt : bool
  ; e_cfgw : bool
  ; e_wcfg : bool
  ; e_tx_full : bool
  ; e_rx_full : bool
  ; e_hostpush_stalled_pull : bool
  }

let no_ev =
  { e_pull = false
  ; e_underrun = false
  ; e_push = false
  ; e_overrun = false
  ; e_push_isr = false
  ; e_apull_pop = false
  ; e_apull_under = false
  ; e_apush = false
  ; e_apush_over = false
  ; e_tout1 = false
  ; e_tout0 = false
  ; e_book = false
  ; e_tcfg_in_wait = false
  ; e_assert_fail = false
  ; e_fw_trap = false
  ; e_div_halt = false
  ; e_cfgw = false
  ; e_wcfg = false
  ; e_tx_full = false
  ; e_rx_full = false
  ; e_hostpush_stalled_pull = false
  }
;;

(* one cycle of core + D2 blocks: (core obs, block outputs (port name, value), next core state, next block
   state, events). Mutates the block-driven fields of [b]. *)
let ref_step (s : st) (k : bst) (b : blk) (x : xin) hop ~set ~clr ~mem =
  let cv a = k.cfg.(a) in
  let shift = cv 0x00
  and tcfg = cv 0x01
  and wrap = cv 0x10
  and pins = cv 0x13
  and opt = cv 0x15 in
  (* fields, isa §2.15.3 L1222-1264 *)
  b.ws <- wrap land 0xFF;
  b.we <- wrap lsr 8;
  b.osr_thr <- shift land 15;
  b.vp_a <- pins land 3;
  b.vp_b <- (pins lsr 2) land 3;
  (* W4-F step F1: the SHIFT_CTL fields [8] OSR_DIR, [9] ISR_DIR, [10] AUTOPULL, [11] AUTOPUSH, [13] TX_IDLE and
     BE_CTL [0] TX_EN, [1] RX_EN (isa §2.15.3) *)
  b.isr_thr <- (shift lsr 4) land 15;
  b.osr_dir <- bit shift 8;
  b.isr_dir <- bit shift 9;
  b.autopull <- bit shift 10;
  b.autopush <- bit shift 11;
  b.tx_idle <- bit shift 13;
  b.tx_en <- bit (cv 0x08) 0;
  b.rx_en <- bit (cv 0x08) 1;
  let isr_thr = (shift lsr 4) land 15
  and nostall = bit shift 12 in
  let k_t = tcfg land 15
  and t_src = bit tcfg 4 in
  let halt_on_div = bit opt 0 in
  (* FIFO sources, §2.11, §5.4 (TXNE, RXNF), §5.8 (blocking) *)
  b.txne <- k.txc > 0;
  b.rxnf <- k.rxc < depth;
  b.tx_empty_b <- k.txc = 0 && not nostall;
  b.rx_full_b <- k.rxc = depth && not nostall;
  b.underrun <- k.und;
  b.overrun <- k.ovr;
  b.tx_head <- k.txm.(k.txrd);
  b.tout <- k.tout;
  (* texp: §7.8.3 expire(c); TR = 0 at issue is a POLL (§4.3 L2756-2757) *)
  let exec = s.qrun = 2 && not b.init_hold in
  let issue = exec && not s.qstalling in
  let pmask = (1 lsl k_t) - 1 in
  let texp =
    if issue
    then s.qtr = 0 || ((not t_src) && s.qtr = 1 && k_t = 0)
    else if t_src
    then k.t = 0
    else k.t = 0 || (k.t = 1 && k.ps = pmask)
  in
  b.texp <- texp;
  b.div_halt <- false;
  let op =
    match hop with
    | H_core o -> o
    | _ -> No_op
  in
  let o0, _ = ref_cycle s b op ~set ~clr ~mem in
  let d = s.qdout in
  let reset = op = Reset in
  let fx = o0.retire && not reset in
  let name = legal_name d in
  let is n = fx && name = Some n in
  (* ASSERT and the FW event, §4.5, §8.8; HALT_ON_DIV §8.9.6 *)
  let assert_fail = is "ASSERT" && not o0.met in
  let fw_event = o0.fw_trap || assert_fail in
  let fw_code = if o0.fw_trap then 0x40 else d land 0x3F in
  let latched = fw_event && not k.latch_full in
  let div_halt = halt_on_div && latched in
  b.div_halt <- div_halt;
  let o, s' = ref_cycle s b op ~set ~clr ~mem in
  (* FIFOs, §2.11 L1040-1046, §4.11 *)
  let pp_d = bit d 7
  and pp_r = (d lsr 5) land 3 in
  (* W4-F step F1 (hw/README.md 18.3): an autopulling OUTB pops like PULL (UNDERRUN when empty); an autopushing
     INB/INBC pushes the inserted ISR masked with ISR_THR like PUSH ISR (OVERRUN when full) *)
  let pull = (is "PULLPUSH" && not pp_d) || o.apull
  and push = (is "PULLPUSH" && pp_d && not o.fw_lost) || o.apush || b.eng_push in
  let tx_full = k.txc = depth
  and tx_empty = k.txc = 0 in
  let tx_push =
    match hop with
    | H_push _ -> not tx_full
    | _ -> false
  in
  let tx_pop = pull && not tx_empty in
  let txm = Array.copy k.txm in
  (match hop with
   | H_push v when tx_push -> txm.((k.txrd + k.txc) mod depth) <- v land 0xFFFF
   | _ -> ());
  let rx_full = k.rxc = depth
  and rx_empty = k.rxc = 0 in
  let rx_push = push && not rx_full in
  let rx_pop = hop = H_pop && not rx_empty in
  let rx_val =
    match pp_r with
    | 0 -> if isr_thr = 0 then s.qisr else s.qisr land ((1 lsl isr_thr) - 1)
    | 1 -> s.qx
    | 2 -> s.qy
    | _ -> b.pidreg
  in
  let thr_mask v = if isr_thr = 0 then v else v land ((1 lsl isr_thr) - 1) in
  (* W4-F step F2 (hw/README.md 18.10.7): a firmware push lost to the engine is not performed and sets OVERRUN; the
     engine's status word is pushed unmasked *)
  let rx_val = if b.eng_push then x.push_word else if o.apush then thr_mask o.apush_word else rx_val in
  let rxm = Array.copy k.rxm in
  if rx_push then rxm.((k.rxrd + k.rxc) mod depth) <- rx_val;
  (* flags, §3.7.3: the event wins over a clear *)
  let host_clr j =
    match op with
    | Wr (4, v) -> bit v j
    | _ -> false
  in
  let flag cur ev j = (not reset) && (ev || bit x.flag_set j || (cur && not (host_clr j || bit x.flag_clr j))) in
  (* timer, §7.8.3 *)
  let wait_m = if name = Some "WAIT" then Some ((d lsr 5) land 3) else None in
  let book = o0.stall && wait_m = Some 1 in
  let t_eff = if issue then s.qtr else k.t
  and ps_eff = if issue then 0 else k.ps in
  let t_st, ps_st =
    if t_src
    then (if x.tick_d then (t_eff - 1) land 0xFFFF else t_eff), ps_eff
    else if ps_eff = pmask
    then (t_eff - 1) land 0xFFFF, 0
    else t_eff, ps_eff + 1
  in
  let cfgw = is "CFGW" in
  let cfgw_a = d land 0x3F in
  let wr_any a =
    (match hop with
     | H_wcfg (a', _) -> a' = a
     | _ -> false)
    || (cfgw && cfgw_a = a && fw_addr a)
  in
  let tcfg_wr = wr_any 0x01 in
  let nco_restart = wr_any 0x02 || wr_any 0x03 in
  let tout_wr = o0.retire && (wait_m = Some 1 || wait_m = Some 2) in
  (* configuration, §2.15.2, §4.16 *)
  let cfg = Array.copy k.cfg in
  let fw_val = if bit d 6 then s.qy else s.qx in
  for a = 0 to 63 do
    let m = stored a in
    if m <> 0
    then (
      let v =
        match hop with
        | H_wcfg (a', v) when a' = a -> Some v
        | _ -> if cfgw && cfgw_a = a && fw_addr a then Some fw_val else None
      in
      match v with
      | Some v -> cfg.(a) <- v land m
      | None -> ())
  done;
  let k' =
    { cfg
    ; txm
    ; txrd = (if reset then 0 else if tx_pop then (k.txrd + 1) mod depth else k.txrd)
    ; txc = (if reset then 0 else k.txc + b2i tx_push - b2i tx_pop)
    ; rxm
    ; rxrd = (if reset then 0 else if rx_pop then (k.rxrd + 1) mod depth else k.rxrd)
    ; rxc = (if reset then 0 else k.rxc + b2i rx_push - b2i rx_pop)
    ; und = flag k.und (pull && tx_empty) 0
    ; ovr = flag k.ovr ((push && rx_full) || o.fw_lost) 1
    ; t = (if reset then 0 else if book then t_st else k.t)
    ; ps = (if reset || tcfg_wr then 0 else if book then ps_st else k.ps)
    ; tout = (if reset then false else if tout_wr then not o0.met else k.tout)
    ; latch_full = (if x.latch_clr then false else k.latch_full || fw_event)
    }
  in
  let blocks =
    [ "cfg_ws", wrap land 0xFF
    ; "cfg_we", wrap lsr 8
    ; "cfg_osr_thr", shift land 15
    ; "cfg_vp_a", pins land 3
    ; "cfg_vp_b", (pins lsr 2) land 3
    ; "cfg_isr_thr", isr_thr
    ; "cfg_nostall", b2i nostall
    ; "cfg_k_t", k_t
    ; "cfg_t_src", b2i t_src
    ; "cfg_halt_on_div", b2i halt_on_div
    ; "cfg_tcfg_wr", b2i tcfg_wr
    ; "cfg_nco_restart", b2i nco_restart
    ; "cfg_shift_ctl", cv 0x00
    ; "cfg_t_cfg", cv 0x01
    ; "cfg_nco_per_l", cv 0x02
    ; "cfg_nco_per_h", cv 0x03
    ; "cfg_nco_h_l", cv 0x04
    ; "cfg_nco_h_h", cv 0x05
    ; "cfg_nco_ctl", cv 0x06
    ; "cfg_be_ctl", cv 0x08
    ; "cfg_crc_poly", cv 0x09
    ; "cfg_crc_init", cv 0x0A
    ; "cfg_crc_xorout", cv 0x0B
    ; "cfg_crc_resid", cv 0x0C
    ; "cfg_be_fmt", cv 0x0D
    ; "cfg_pkt_ctl", cv 0x0E
    ; "cfg_wrap", cv 0x10
    ; "cfg_vpin_in", cv 0x11
    ; "cfg_vpin_od", cv 0x12
    ; "cfg_be_pins", cv 0x13
    ; "cfg_pkt_cfg", cv 0x14
    ; "cfg_core_opt", cv 0x15
    ; "cfg_shadow_a", cv 0x18
    ; "cfg_shadow_el", cv 0x19
    ; "fifo_txne", b2i b.txne
    ; "fifo_rxnf", b2i b.rxnf
    ; "fifo_tx_empty_b", b2i b.tx_empty_b
    ; "fifo_rx_full_b", b2i b.rx_full_b
    ; "fifo_underrun", b2i k.und
    ; "fifo_overrun", b2i k.ovr
    ; "fifo_tx_head", k.txm.(k.txrd)
    ; "fifo_rx_head", k.rxm.(k.rxrd)
    ; "fifo_tx_count", k.txc
    ; "fifo_rx_count", k.rxc
    ; "tmr_texp", b2i texp
    ; "tmr_tout", b2i k.tout
    ; "tmr_t", k.t
    ; "tmr_ps", k.ps
    ; "div_div_halt", b2i div_halt
    ; "div_fw_event", b2i fw_event
    ; "div_fw_code", fw_code
    ; "latch_full_q", b2i k.latch_full
    ]
  in
  let ev =
    { e_pull = tx_pop
    ; e_underrun = pull && tx_empty
    ; e_push = rx_push
    ; e_overrun = push && rx_full
    ; e_push_isr = push && pp_r = 0 && (not o.apush) && not b.eng_push
    ; e_apull_pop = o.apull && not tx_empty
    ; e_apull_under = o.apull && tx_empty
    ; e_apush = o.apush && not rx_full
    ; e_apush_over = o.apush && rx_full
    ; e_tout1 = tout_wr && (not reset) && not o0.met
    ; e_tout0 = tout_wr && (not reset) && o0.met
    ; e_book = book
    ; e_tcfg_in_wait = tcfg_wr && book
    ; e_assert_fail = assert_fail
    ; e_fw_trap = o0.fw_trap
    ; e_div_halt = div_halt
    ; e_cfgw = cfgw
    ; e_wcfg =
        (match hop with
         | H_wcfg _ -> true
         | _ -> false)
    ; e_tx_full = tx_full
    ; e_rx_full = rx_full
    ; e_hostpush_stalled_pull = tx_push && o0.stall && name = Some "PULLPUSH" && not pp_d
    }
  in
  o, blocks, s', k', ev
;;

(* the D2 registers by their MAPPING.md names, after the edge *)
let internal_names =
  List.init depth (fun j -> Printf.sprintf "core0_txf_mem_%d" j)
  @ List.init depth (fun j -> Printf.sprintf "core0_rxf_mem_%d" j)
  @ [ "core0_txf_rd"; "core0_rxf_rd"; "core0_txf_count"; "core0_rxf_count"; "core0_t"; "core0_ps"; "core0_tout"
    ; "core0_underrun"; "core0_overrun" ]
  @ List.filter_map
      (fun a ->
        if stored a = 0
        then None
        else if a = 0x10
        then Some "core0_cfg_0x10_cpl"
        else Some (Printf.sprintf "core0_cfg_0x%02x" a))
      (List.init 64 Fun.id)
;;

let internal_values (k : bst) =
  List.init depth (fun j -> k.txm.(j))
  @ List.init depth (fun j -> k.rxm.(j))
  @ [ k.txrd; k.rxrd; k.txc; k.rxc; k.t; k.ps; b2i k.tout; b2i k.und; b2i k.ovr ]
  @ List.filter_map
      (fun a ->
        if stored a = 0 then None else if a = 0x10 then Some (k.cfg.(a) lxor 0xFF00) else Some k.cfg.(a))
      (List.init 64 Fun.id)
;;

(* ------------------------------------------------------------------------------------------------ *)
(* the simulation environment                                                                        *)

type env =
  { sim : Cyclesim.t_port_list
  ; poke : int -> int -> unit
  ; mem : int array
  ; mutable b : blk
  ; x : xin
  ; mutable st : st
  ; mutable k : bst
  ; mutable cyc : int
  ; mutable last : (string * int) list (* the RTL block outputs of the last cycle *)
  ; mutable ev : ev (* the reference events of the last cycle *)
  ; tag : string
  ; rng : Random.State.t
  ; ports : (string, Bits.t ref) Hashtbl.t
  ; missing : (string, unit) Hashtbl.t
  ; readers : (unit -> int) option list (* one per internal_names *)
  }

let drive env hop ~set ~clr =
  let p n w v =
    match Hashtbl.find_opt env.ports n with
    | Some r -> r := Bits.of_int ~width:w (v land ((1 lsl w) - 1))
    | None -> Hashtbl.replace env.missing n ()
  in
  let pb n v = p n 1 (b2i v) in
  let op =
    match hop with
    | H_core o -> o
    | _ -> No_op
  in
  pb "op_start" (op = Start);
  pb "op_stop" (op = Stop);
  pb "op_step" (op = Step);
  pb "op_reset" (op = Reset);
  (match op with
   | Wr (i, v) ->
     pb "op_wr" true;
     p "op_wr_idx" 3 i;
     p "op_wr_data" 16 v
   | _ ->
     pb "op_wr" false;
     p "op_wr_idx" 3 0;
     p "op_wr_data" 16 0);
  (match hop with
   | H_wcfg (a, v) ->
     pb "wcfg" true;
     p "wcfg_addr" 6 a;
     p "wcfg_data" 16 v
   | _ ->
     pb "wcfg" false;
     p "wcfg_addr" 6 0;
     p "wcfg_data" 16 0);
  (match hop with
   | H_push v ->
     pb "push_tx" true;
     p "push_data" 16 v
   | _ ->
     pb "push_tx" false;
     p "push_data" 16 0);
  pb "pop_rx" (hop = H_pop);
  let b = env.b in
  p "vis" 4 b.vis;
  p "vis_prev" 4 b.vis_prev;
  pb "tickp" b.tickp;
  pb "init_hold" b.init_hold;
  pb "outb_blk" b.outb_blk;
  pb "inb_blk" b.inb_blk;
  pb "crcok" b.crcok;
  pb "stufferr" b.stufferr;
  pb "pkteop" b.pkteop;
  pb "bareeop" b.bareeop;
  p "pidreg" 8 b.pidreg;
  (* W4-F step F1: the engine's RXBIT and vpin latch write (no engine in this harness) *)
  pb "rxbit" b.rxbit;
  p "eng_out_we" 4 b.eng_out_we;
  p "eng_out_val" 4 b.eng_out_val;
  p "eng_oe_we" 4 b.eng_oe_we;
  p "eng_oe_val" 4 b.eng_oe_val;
  (* W4-F step F2: the packet engine's ISR and RX-port actions, the status word *)
  pb "eng_ins" b.eng_ins;
  pb "eng_ins_bit" b.eng_ins_bit;
  pb "eng_clr" b.eng_clr;
  pb "eng_close" b.eng_close;
  pb "eng_push" b.eng_push;
  p "eng_push_word" 16 env.x.push_word;
  pb "tick_d" env.x.tick_d;
  p "flag_set" 2 env.x.flag_set;
  p "flag_clr" 2 env.x.flag_clr;
  pb "latch_clr" env.x.latch_clr;
  p "ext_set" 8 set;
  p "ext_clr" 8 clr
;;

let read_obs sim =
  let g n = Bits.to_int !(Cyclesim.out_port ~clock_edge:Before sim n) in
  let gb n = g n = 1 in
  { ren = gb "o_ren"
  ; addr = g "o_addr"
  ; evt_set = g "o_evt_set"
  ; evt_clr = g "o_evt_clr"
  ; fw_trap = gb "o_fw_trap"
  ; pc = g "o_pc"
  ; run = g "o_run"
  ; step = gb "o_step"
  ; ran = gb "o_ran"
  ; x = g "o_x"
  ; y = g "o_y"
  ; tr = g "o_tr"
  ; isr = g "o_isr"
  ; isr_cnt = g "o_isr_cnt"
  ; bitc = gb "o_bitc"
  ; osr = g "o_osr"
  ; osr_cnt = g "o_osr_cnt"
  ; vout = g "o_vout"
  ; voe = g "o_voe"
  ; ill = gb "o_ill"
  ; stalling = gb "o_stalling"
  ; refetch = gb "o_refetch"
  ; issue = gb "o_issue"
  ; stall = gb "o_stall"
  ; retire = gb "o_retire"
  ; trap = gb "o_trap"
  ; hold = gb "o_hold"
  ; halted = gb "o_halted"
  ; exec = gb "o_exec"
  ; met = gb "o_met"
  ; txh_wr = gb "o_txh_wr" (* W4-F step F1 *)
  ; txh_bit = gb "o_txh_bit"
  ; txh_idle = gb "o_txh_idle"
  ; apull = gb "o_apull"
  ; apush = gb "o_apush"
  ; apush_word = g "o_apush_word"
  ; fw_lost = gb "o_fw_lost" (* W4-F step F2 *)
  ; evt = g "evt_q"
  ; dout = g "dout_q"
  }
;;

let chk env cond msg = Check.check cond "%s: %s" env.tag msg

(* one cycle: drive, simulate, compare every core output, every block output and every D2 register with the
   reference, advance the reference *)
let cycle ?(hop = H_none) ?(set = 0) ?(clr = 0) env =
  drive env hop ~set ~clr;
  let want, wblocks, s', k', ev = ref_step env.st env.k env.b env.x hop ~set ~clr ~mem:env.mem in
  Cyclesim.cycle env.sim;
  let got = read_obs env.sim in
  let gblocks =
    List.map (fun (n, _) -> n, Bits.to_int !(Cyclesim.out_port ~clock_edge:Before env.sim n)) wblocks
  in
  let diffs =
    List.filter_map
      (fun ((n, w), (_, g)) -> if w = g then None else Some (Printf.sprintf "%s=%x (isa: %x)" n g w))
      (List.combine (obs_list want) (obs_list got) @ List.combine wblocks gblocks)
  in
  let idiffs =
    List.filter_map
      (fun ((n, r), w) ->
        match r with
        | None -> Some (n ^ " missing")
        | Some r ->
          let g = r () in
          if g = w then None else Some (Printf.sprintf "%s=%x (isa: %x)" n g w))
      (List.combine (List.combine internal_names env.readers) (internal_values k'))
  in
  Check.check
    (diffs = [] && idiffs = [])
    "%s cycle %d: RTL differs from the isa transcription: %s"
    env.tag
    env.cyc
    (String.concat ", " (diffs @ idiffs));
  env.st <- s';
  env.k <- k';
  env.last <- gblocks;
  env.ev <- ev;
  env.cyc <- env.cyc + 1;
  got
;;

(* an RTL block output of the last cycle *)
let fv env n =
  match List.assoc_opt n env.last with
  | Some v -> v
  | None -> -1
;;

let cyc env = ignore (cycle env : obs)

let idle env n =
  for _i = 1 to n do
    cyc env
  done
;;

let chip_reset env =
  env.b <- blk_reset ();
  env.x.tick_d <- false;
  env.x.flag_set <- 0;
  env.x.flag_clr <- 0;
  env.x.latch_clr <- false;
  env.x.push_word <- 0;
  Cyclesim.in_port env.sim "rst_sync_n" := Bits.gnd;
  Cyclesim.reset env.sim;
  for _i = 1 to 2 do
    drive env H_none ~set:0 ~clr:0;
    Cyclesim.cycle env.sim
  done;
  Cyclesim.in_port env.sim "rst_sync_n" := Bits.vdd;
  env.st <- st_reset ~dout:(Bits.to_int !(Cyclesim.out_port env.sim "dout_q"));
  env.k <- bst_reset ()
;;

let write_word env a w =
  let a = a land 0xFF in
  env.mem.(a) <- w land 0xFFFF;
  env.poke a (w land 0xFFFF)
;;

let load env ~at words = List.iteri (fun k w -> write_word env (at + k) w) words
let park = 0x6500 (* WAIT !ALWAYS, isa §4.3 *)
let delay = 0x6520 (* WAIT !ALWAYS, TR *)

let make_env (v : variants) ~seed ~tag =
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all (harness v) in
  let mems, regs = Powerup.fill sim ~seed in
  Check.check (mems = 1 && regs = 1) "%s: %d stand-in memories, %d dout registers (want 1, 1)" tag mems regs;
  let poke =
    match Lookup.find_suffix sim "_standin_mem" with
    | [ s ] ->
      (match Cyclesim.lookup_mem sim s with
       | Some m -> fun a v -> Cyclesim.Memory.of_int m ~address:a v
       | None -> failwith "stand-in memory not readable")
    | _ -> failwith "stand-in memory not found"
  in
  let reader name =
    match Lookup.find sim name with
    | [ s ] ->
      (match Cyclesim.lookup_reg sim s with
       | Some r -> Some (fun () -> Cyclesim.Reg.to_int r)
       | None ->
         (match Cyclesim.lookup_node sim s with
          | Some n -> Some (fun () -> Cyclesim.Node.to_int n)
          | None -> None))
    | _ -> None
  in
  let readers = List.map reader internal_names in
  let env =
    { sim
    ; poke
    ; mem = Array.make 256 0
    ; b = blk_reset ()
    ; x = { tick_d = false; flag_set = 0; flag_clr = 0; latch_clr = false; push_word = 0 }
    ; st = st_reset ~dout:0
    ; k = bst_reset ()
    ; cyc = 0
    ; last = []
    ; ev = no_ev
    ; tag
    ; rng = Random.State.make [| seed; 4243 |]
    ; ports = Hashtbl.of_seq (List.to_seq (Cyclesim.in_ports sim))
    ; missing = Hashtbl.create 4
    ; readers
    }
  in
  for a = 0 to 255 do
    write_word env a park
  done;
  chip_reset env;
  let missing = List.sort compare (List.of_seq (Hashtbl.to_seq_keys env.missing)) in
  if missing <> [] then Printf.printf "   note: inputs not read by this variant: %s\n%!" (String.concat " " missing);
  let unresolved =
    List.filter_map
      (fun (n, r) ->
        match r with
        | None -> Some n
        | Some _ -> None)
      (List.combine internal_names readers)
  in
  if v = good
  then (
    Check.check (missing = []) "%s: inputs missing from the good circuit: %s" tag (String.concat " " missing);
    Check.check
      (unresolved = [])
      "%s: MAPPING names not found as exactly one register: %s"
      tag
      (String.concat " " unresolved));
  env
;;

(* OP helpers: each is one cycle and returns its obs *)
let hc env o = cycle ~hop:(H_core o) env
let wr env i v = ignore (hc env (Wr (i, v)) : obs)
let set_pc env p = wr env 3 p
let wcfg env a v = ignore (cycle ~hop:(H_wcfg (a, v)) env : obs)
let hpush env v = cycle ~hop:(H_push v) env
let hpop env = cycle ~hop:H_pop env
let reset_core env = ignore (hc env Reset : obs)

(* STOP a running core; returns the first halted cycle's obs *)
let stop env =
  ignore (hc env Stop : obs);
  cycle env
;;

(* START at [at]: cycle h (START), h+1 (refetch); the first instruction issues in h+2 *)
let start_at env at =
  set_pc env at;
  ignore (hc env Start : obs);
  cyc env
;;

(* run a program from [at] until the word at [until] retires (or [max] cycles), then STOP; returns that
   retire cycle's obs (or the last one) *)
let run_to env ~at ~until ?(max = 400) () =
  start_at env at;
  let rec go n =
    let o = cycle env in
    if (o.retire && o.pc = until) || n >= max then o else go (n + 1)
  in
  let o = go 0 in
  chk env (o.retire && o.pc = until) (Printf.sprintf "program from %02x reached %02x" at until);
  ignore (stop env : obs);
  o
;;

(* the WAIT at [at] as first instruction: rel 0 = its issue cycle (START h, refetch h+1, issue h+2). [hook rel]
   gives the OP of cycle rel, [xhook rel] sets inputs before it. Returns (cycles of the WAIT, the obs of the
   cycle after its retire: pc = NA), then STOPs the core. *)
let run_wait env ~at ?(hook = fun (_ : int) -> H_none) ?(xhook = fun (_ : int) -> ()) ?(set = fun (_ : int) -> 0)
  ?(max = 400) () =
  start_at env at;
  let rec go rel =
    xhook rel;
    let o = cycle ~hop:(hook rel) ~set:(set rel) env in
    if o.retire && o.pc = at then rel + 1 else if rel >= max then -1 else go (rel + 1)
  in
  let n = go 0 in
  xhook (-1);
  let o' = cycle env in
  ignore (stop env : obs);
  n, o'
;;

(* ------------------------------------------------------------------------------------------------ *)
(* groups                                                                                            *)

(* FIFOs: isa §2.11 L1034-1057, §3.7.1-3.7.2 L1932-1962, §3.14.7 L2397 *)
let group_fifo env =
  cyc env;
  chk env (fv env "fifo_tx_count" = 0 && fv env "fifo_rx_count" = 0 && fv env "fifo_txne" = 0 && fv env "fifo_rxnf" = 1)
    "after reset both FIFOs are empty (L1057)";
  (* a word pushed in cycle h is counted and at the head from h+1 (L1047, L1962) *)
  ignore (hpush env 0x1111 : obs);
  chk env (fv env "fifo_tx_count" = 0) "push cycle h: count still 0";
  ignore (hpush env 0x2222 : obs);
  chk env (fv env "fifo_tx_count" = 1 && fv env "fifo_tx_head" = 0x1111 && fv env "fifo_txne" = 1)
    (Printf.sprintf "h+1: count 1, head 1111 (count %d head %x)" (fv env "fifo_tx_count") (fv env "fifo_tx_head"));
  List.iter (fun v -> ignore (hpush env v : obs)) [ 0x3333; 0x4444; 0x5555; 0x6666; 0x7777; 0x8888 ];
  cyc env;
  chk env (fv env "fifo_tx_count" = 8 && fv env "fifo_tx_head" = 0x1111) "eight pushes: full, head 1111";
  (* a push into a full FIFO is refused (the boundary rejects it, RD-09; the FIFO does not take it either) *)
  ignore (hpush env 0x9999 : obs);
  cyc env;
  chk env (fv env "fifo_tx_count" = 8 && not (Array.mem 0x9999 env.k.txm)) "push into a full TX FIFO refused";
  (* PULL OSR, X, Y, TR (§4.11): show-ahead head, popped in order *)
  wcfg env 0x00 0x0000;
  load env ~at:0x10 [ pull 1; pull 2; pull 3; pull 0; park ];
  ignore (run_to env ~at:0x10 ~until:0x13 () : obs);
  let s = env.st in
  chk env (s.qx = 0x1111 && s.qy = 0x2222 && s.qtr = 0x3333 && s.qosr = 0x4444 && s.qosr_cnt = 16)
    (Printf.sprintf "PULL X Y TR OSR: %x %x %x %x cnt %d" s.qx s.qy s.qtr s.qosr s.qosr_cnt);
  cyc env;
  chk env (fv env "fifo_tx_count" = 4 && fv env "fifo_tx_head" = 0x5555) "four left, head 5555";
  (* the per-core RESET OP empties both FIFOs and keeps the configuration (§3.14.7 L2397-2398) *)
  wcfg env 0x0A 0x1234;
  reset_core env;
  cyc env;
  chk env (fv env "fifo_tx_count" = 0 && fv env "fifo_rx_count" = 0 && fv env "cfg_crc_init" = 0x1234)
    "RESET empties both FIFOs, keeps CRC_INIT";
  (* stall exit (L1048-1049): PULL stalled on an empty TX FIFO; host push in h; PULL retires in h+1 *)
  load env ~at:0x20 [ pull 1; park ];
  start_at env 0x20;
  idle env 3;
  let o = cycle env in
  chk env (o.stall && o.pc = 0x20) "PULL X stalls on an empty TX FIFO (NOSTALL = 0)";
  let h = hpush env 0xBEEF in
  let h1 = cycle env in
  let h2 = cycle env in
  chk env (h.stall && h1.retire && h1.pc = 0x20 && h2.x = 0xBEEF)
    (Printf.sprintf "push in h: stall h=%b, retire h+1=%b, X(h+2)=%x" h.stall h1.retire h2.x);
  ignore (stop env : obs);
  (* §3.7.2 row 2 with NOSTALL = 1: TX empty, core PULL and host push in one cycle: the pull underruns, the push is
     served *)
  wcfg env 0x00 0x1000;
  load env ~at:0x28 [ pull 1; park ];
  start_at env 0x28;
  let c = hpush env 0x1234 in
  let c1 = cycle env in
  chk env (c.retire && c.pc = 0x28 && c1.x = 0xBEEF && fv env "fifo_underrun" = 1 && fv env "fifo_tx_count" = 1
           && fv env "fifo_tx_head" = 0x1234)
    (Printf.sprintf "empty + PULL + push: retire=%b x=%x underrun=%d count=%d" c.retire c1.x (fv env "fifo_underrun")
       (fv env "fifo_tx_count"));
  ignore (stop env : obs);
  (* §3.7.2 row 1 with NOSTALL = 1: RX full, core PUSH and host pop in one cycle: the push is dropped, OVERRUN set,
     the pop served *)
  wr env 4 3;
  wr env 1 0x5A5A;
  load env ~at:0x30 ([ push 1; push 1; push 1; push 1; push 1; push 1; push 1; push 1 ] @ [ push 2; park ]);
  start_at env 0x30;
  idle env 8;
  let c = hpop env in
  let c1 = cycle env in
  ignore c1;
  chk env (c.retire && c.pc = 0x38 && fv env "fifo_rx_count" = 7 && fv env "fifo_overrun" = 1
           && not (Array.mem 0x5A5A env.k.rxm))
    (Printf.sprintf "full + PUSH + pop: retire=%b pc=%x count=%d overrun=%d" c.retire c.pc (fv env "fifo_rx_count")
       (fv env "fifo_overrun"));
  ignore (stop env : obs);
  (* the same with NOSTALL = 0: the PUSH stalls in c, the pop is served, the PUSH retires in c+1 (L1048-1050) *)
  wcfg env 0x00 0x0000;
  load env ~at:0x40 [ push 2; push 2; park ];
  start_at env 0x40;
  idle env 3;
  let o = cycle env in
  chk env (o.stall && o.pc = 0x41) "second PUSH stalls on a full RX FIFO";
  let c = hpop env in
  let c1 = cycle env in
  chk env (c.stall && c1.retire && c1.pc = 0x41) "host pop in c: the PUSH retires in c+1";
  ignore (stop env : obs);
  (* order through the pointer wrap (P4: no loss, duplication, reordering, L1046): echo loop PULL X; PUSH X *)
  reset_core env;
  load env ~at:0x50 [ pull 1; push 1; jmp c_always 0x50 ];
  start_at env 0x50;
  let sent = ref []
  and got = ref []
  and next = ref 0x100
  and fulls = ref 0
  and rfulls = ref 0 in
  for i = 1 to 400 do
    let k = env.k in
    if k.txc = depth then incr fulls;
    if k.rxc = depth then incr rfulls;
    let r = Random.State.int env.rng 4 in
    if i < 300 && r < 2 && k.txc < depth
    then (
      ignore (hpush env !next : obs);
      sent := !next :: !sent;
      incr next)
    else if (i >= 300 || r = 2) && k.rxc > 0
    then (
      let head = k.rxm.(k.rxrd) in
      ignore (hpop env : obs);
      chk env (fv env "fifo_rx_head" = head) "pop returns the show-ahead head";
      got := head :: !got)
    else cyc env
  done;
  chk env (List.rev !sent = List.rev !got && List.length !sent > 2 * depth)
    (Printf.sprintf "echo: %d words sent, %d received, in order" (List.length !sent) (List.length !got));
  Check.covered (env.tag ^ " echo cycles with TX full") !fulls;
  Check.covered (env.tag ^ " echo cycles with RX full") !rfulls;
  ignore (stop env : obs)
;;

(* PULL and PUSH: isa §4.11 L3139-3160, §3.7.1 L1932-1950, §5.3 item 5 L2603-2606, RD-02 *)
let group_pullpush env =
  (* PULL OSR sets OSR_CNT <- THR (OSR_THR = 5) *)
  wcfg env 0x00 0x0005;
  List.iter (fun v -> ignore (hpush env v : obs)) [ 0xA001; 0xA002; 0xA003; 0xA004; 0xA005 ];
  load env ~at:0x10 [ pull 0; pull 1; pull 2; pull 3; park ];
  ignore (run_to env ~at:0x10 ~until:0x13 () : obs);
  let s = env.st in
  chk env (s.qosr = 0xA001 && s.qosr_cnt = 5 && s.qx = 0xA002 && s.qy = 0xA003 && s.qtr = 0xA004)
    (Printf.sprintf "PULL OSR/X/Y/TR: osr %x cnt %d x %x y %x tr %x" s.qosr s.qosr_cnt s.qx s.qy s.qtr);
  (* OSR_THR 0 = 16 *)
  wcfg env 0x00 0x0000;
  load env ~at:0x18 [ pull 0; park ];
  ignore (run_to env ~at:0x18 ~until:0x18 () : obs);
  chk env (env.st.qosr = 0xA005 && env.st.qosr_cnt = 16) "PULL OSR with OSR_THR = 0: OSR_CNT 16";
  (* NOSTALL = 1, TX empty: the PULL retires, UNDERRUN <- 1, destination and OSR_CNT unchanged (L3141-3143) *)
  wcfg env 0x00 0x1003;
  wr env 0 0x7777;
  load env ~at:0x20 [ pull 1; pull 0; park ];
  ignore (run_to env ~at:0x20 ~until:0x21 () : obs);
  cyc env;
  let s = env.st in
  chk env (s.qx = 0x7777 && s.qosr = 0xA005 && s.qosr_cnt = 16 && fv env "fifo_underrun" = 1)
    (Printf.sprintf "underrun PULL X, PULL OSR: x %x osr %x cnt %d" s.qx s.qosr s.qosr_cnt);
  wr env 4 3;
  (* PUSH ISR pushes zext(ISR[THR-1:0]) and clears ISR; PUSH X, Y, PIDREG (L3144-3147); ISR_THR = 4 *)
  wcfg env 0x00 0x0040;
  wr env 0 0xABCD;
  wr env 1 0x1357;
  env.b.pidreg <- 0x5A;
  load env ~at:0x28 [ mov 2 0; push 0; push 1; push 2; push 3; park ];
  ignore (run_to env ~at:0x28 ~until:0x2C () : obs);
  chk env (env.st.qisr = 0 && env.st.qisr_cnt = 0 && not env.st.qbitc) "PUSH ISR clears ISR, ISR_CNT, BITC";
  cyc env;
  let k = env.k in
  let rx = List.init k.rxc (fun j -> k.rxm.((k.rxrd + j) mod depth)) in
  chk env (rx = [ 0x000D; 0xABCD; 0x1357; 0x005A ])
    (Printf.sprintf "RX words: %s" (String.concat " " (List.map (Printf.sprintf "%04x") rx)));
  (* ISR_THR = 0: 16 bits *)
  wcfg env 0x00 0x0000;
  load env ~at:0x30 [ mov 2 0; push 0; park ];
  ignore (run_to env ~at:0x30 ~until:0x31 () : obs);
  cyc env;
  let k = env.k in
  chk env (k.rxc = 5 && k.rxm.((k.rxrd + 4) mod depth) = 0xABCD) "PUSH ISR with ISR_THR = 0 pushes 16 bits";
  (* full RX FIFO, NOSTALL = 1: PUSH ISR drops the word, sets OVERRUN and still clears ISR (L3146-3147) *)
  wcfg env 0x00 0x1000;
  load env ~at:0x38 [ push 1; push 1; push 1; mov 2 0; push 0; park ];
  ignore (run_to env ~at:0x38 ~until:0x3C () : obs);
  cyc env;
  chk env (env.st.qisr = 0 && fv env "fifo_overrun" = 1 && fv env "fifo_rx_count" = 8)
    "dropped PUSH ISR: ISR cleared, OVERRUN, count 8";
  wr env 4 3;
  (* side-set only at retire (L949-950, L1946-1947): PUSH ISR, ss vp0.OUT=1 blocked on the full RX FIFO; host pop
     in h; the latch is 1 from h+2 *)
  wcfg env 0x00 0x0000;
  load env ~at:0x40 [ push ~ss:(0, false, true) 0; park ];
  start_at env 0x40;
  let ok = ref true in
  for _i = 1 to 4 do
    let o = cycle env in
    if not (o.stall && o.vout land 1 = 0) then ok := false
  done;
  chk env !ok "stalled PUSH: no side-set";
  let h = hpop env in
  let h1 = cycle env in
  let h2 = cycle env in
  chk env (h.stall && h.vout land 1 = 0 && h1.retire && h1.vout land 1 = 0 && h2.vout land 1 = 1)
    (Printf.sprintf "host pop in h: out[0] h=%d h+1=%d h+2=%d" (h.vout land 1) (h1.vout land 1) (h2.vout land 1));
  ignore (stop env : obs);
  (* OE and OUT side-set of other vpins, levels 1 and 0 *)
  for _i = 1 to 8 do
    ignore (hpop env : obs)
  done;
  List.iter (fun v -> ignore (hpush env v : obs)) [ 0x0B01; 0x0B02 ];
  load env ~at:0x48 [ pull ~ss:(2, true, true) 1; push ~ss:(3, false, true) 1; pull ~ss:(2, true, false) 2; park ];
  ignore (run_to env ~at:0x48 ~until:0x4A () : obs);
  chk env (env.st.qoe land 4 = 0 && env.st.qout land 8 = 8)
    (Printf.sprintf "side-set: oe %x out %x (oe[2] 1 then 0, out[3] 1)" env.st.qoe env.st.qout);
  (* RD-02: host write X in the cycle a PULL X retires: X = host value, the word is still popped and lost *)
  List.iter (fun v -> ignore (hpush env v : obs)) [ 0x4242; 0x4343 ];
  cyc env;
  let before = env.k.txc in
  load env ~at:0x50 [ pull 1; park ];
  start_at env 0x50;
  let c = hc env (Wr (0, 0x9999)) in
  ignore (stop env : obs);
  chk env (c.retire && c.pc = 0x50 && env.st.qx = 0x9999 && env.k.txc = before - 1 && env.k.txm.(env.k.txrd) = 0x4343)
    (Printf.sprintf "host write X with PULL X: x %x count %d -> %d" env.st.qx before env.k.txc)
;;

(* UNDERRUN, OVERRUN: isa §3.7.3 L1964-1968, §2.15.5 FLAG_CLR, §2.9 L1006-1009 *)
let group_flags env =
  wcfg env 0x00 0x1000;
  load env ~at:0x10 [ pull 1; jmp c_underrun 0x20; park ];
  load env ~at:0x20 [ park ];
  ignore (run_to env ~at:0x10 ~until:0x11 () : obs);
  chk env (env.st.qpc = 0x20) (Printf.sprintf "JMP UNDERRUN after an underrun taken: pc %x" env.st.qpc);
  idle env 5;
  chk env (fv env "fifo_underrun" = 1) "UNDERRUN is sticky";
  wr env 4 2;
  cyc env;
  chk env (fv env "fifo_underrun" = 1) "FLAG_CLR[1] leaves UNDERRUN";
  wr env 4 1;
  cyc env;
  chk env (fv env "fifo_underrun" = 0) "FLAG_CLR[0] clears UNDERRUN";
  (* OVERRUN *)
  load env ~at:0x28 [ push 1; push 1; push 1; push 1; push 1; push 1; push 1; push 1; push 1; jmp c_overrun 0x20; park ];
  ignore (run_to env ~at:0x28 ~until:0x31 () : obs);
  chk env (env.st.qpc = 0x20 && env.k.ovr) "JMP OVERRUN after an overrun taken";
  wr env 4 1;
  cyc env;
  chk env (fv env "fifo_overrun" = 1) "FLAG_CLR[0] leaves OVERRUN";
  wr env 4 2;
  cyc env;
  chk env (fv env "fifo_overrun" = 0) "FLAG_CLR[1] clears OVERRUN";
  (* an event and a clear in the same cycle: the event wins (L1967) *)
  load env ~at:0x38 [ pull 1; park ];
  start_at env 0x38;
  let c = hc env (Wr (4, 1)) in
  cyc env;
  chk env (c.retire && c.pc = 0x38 && fv env "fifo_underrun" = 1) "underrun event + FLAG_CLR[0] in one cycle: set";
  ignore (stop env : obs);
  wr env 4 1;
  load env ~at:0x40 [ push 1; park ];
  start_at env 0x40;
  let c = hc env (Wr (4, 2)) in
  cyc env;
  chk env (c.retire && c.pc = 0x40 && fv env "fifo_overrun" = 1) "overrun event + FLAG_CLR[1] in one cycle: set";
  ignore (stop env : obs);
  (* the hooks of W4-F: flag_set sets, flag_clr clears, a set wins *)
  env.x.flag_clr <- 3;
  cyc env;
  env.x.flag_clr <- 0;
  cyc env;
  chk env (fv env "fifo_underrun" = 0 && fv env "fifo_overrun" = 0) "flag_clr hook clears both";
  env.x.flag_set <- 2;
  env.x.flag_clr <- 2;
  cyc env;
  env.x.flag_set <- 0;
  env.x.flag_clr <- 0;
  cyc env;
  chk env (fv env "fifo_overrun" = 1 && fv env "fifo_underrun" = 0) "flag_set hook beats flag_clr";
  (* reset clears both (L1968, §3.14.7) *)
  env.x.flag_set <- 1;
  cyc env;
  env.x.flag_set <- 0;
  reset_core env;
  cyc env;
  chk env (fv env "fifo_underrun" = 0 && fv env "fifo_overrun" = 0) "per-core RESET clears both flags"
;;

(* T, PS and the timeout WAIT: isa §4.3 L2745-2770, §7.8.2-7.8.3 L6682-6730, §3.5.3, RD-12 *)
let group_timer env =
  load env ~at:0x10 [ delay; setk 0 1 1; park ];
  (* clock units: TR · 2^k_T cycles, then the slot *)
  List.iter
    (fun (kt, tr, want) ->
      wcfg env 0x01 kt;
      wr env 2 tr;
      let n, o' = run_wait env ~at:0x10 () in
      chk env (n = want && o'.pc = 0x11 && env.k.tout)
        (Printf.sprintf "DELAY TR=%d k_T=%d: %d cycles (want %d), next pc %x, TOUT %b" tr kt n want o'.pc env.k.tout))
    [ 0, 3, 3; 2, 3, 12; 0, 1, 1; 1, 1, 2; 3, 2, 16 ];
  (* TR = 0: a POLL, T and PS untouched *)
  let t0 = env.k.t
  and p0 = env.k.ps in
  wr env 2 0;
  let n, o' = run_wait env ~at:0x10 () in
  chk env (n = 1 && o'.pc = 0x11 && env.k.t = t0 && env.k.ps = p0)
    (Printf.sprintf "TR = 0: %d cycle, T %d -> %d, PS %d -> %d" n t0 env.k.t p0 env.k.ps);
  (* met before expiry: WAIT EV0, TR with TR = 10; EV0 set in rel 3 is seen in rel 4: met path, PC = n2 *)
  load env ~at:0x18 [ wait ~m:1 24; nop; park ];
  wcfg env 0x01 0;
  wr env 2 10;
  let n, o' = run_wait env ~at:0x18 ~set:(fun r -> if r = 3 then 1 else 0) () in
  chk env (n = 5 && o'.pc = 0x1A && not env.k.tout)
    (Printf.sprintf "met in rel 4: %d cycles, next pc %x, TOUT %b" n o'.pc env.k.tout);
  ignore (cycle ~clr:0xFF env : obs);
  (* met and expiry in the same cycle: met wins (TR = 4: expiry in rel 3) *)
  wr env 2 4;
  let n, o' = run_wait env ~at:0x18 ~set:(fun r -> if r = 2 then 1 else 0) () in
  chk env (n = 4 && o'.pc = 0x1A && not env.k.tout) (Printf.sprintf "met at expiry: %d cycles, pc %x" n o'.pc);
  ignore (cycle ~clr:0xFF env : obs);
  (* tick units (T_SRC = 1): retires in x+1, x = the cycle of the TR-th delivered tick; a tick at issue counts *)
  wcfg env 0x01 0x10;
  wr env 2 2;
  let ticks l r = env.x.tick_d <- List.mem r l in
  let n, o' = run_wait env ~at:0x10 ~xhook:(ticks [ 1; 4 ]) () in
  chk env (n = 6 && o'.pc = 0x11) (Printf.sprintf "tick units TR=2, ticks rel 1, 4: %d cycles (want 6)" n);
  wr env 2 1;
  let n, _ = run_wait env ~at:0x10 ~xhook:(ticks [ 0 ]) () in
  chk env (n = 2) (Printf.sprintf "tick units TR=1, tick in the issue cycle: %d cycles (want 2)" n);
  (* a T_CFG write during the stall restarts the unit (§7.8.3): k_T = 2, TR = 2, write in rel 5: 10 cycles *)
  wcfg env 0x01 2;
  wr env 2 2;
  let n, _ = run_wait env ~at:0x10 ~hook:(fun r -> if r = 5 then H_wcfg (0x01, 2) else H_none) () in
  chk env (n = 10) (Printf.sprintf "T_CFG write in rel 5: %d cycles (want 10)" n);
  (* RD-12: the STOP cycle of a stalled timeout WAIT still writes T and PS; the next run counts from TR again *)
  wcfg env 0x01 0;
  wr env 2 10;
  start_at env 0x10;
  idle env 3;
  ignore (hc env Stop : obs);
  cyc env;
  chk env (env.k.t = 6 && fv env "tmr_t" = 6) (Printf.sprintf "T after STOP in rel 3: %d (want 6)" env.k.t);
  let n, _ = run_wait env ~at:0x10 () in
  chk env (n = 10) (Printf.sprintf "re-issued WAIT counts from TR again: %d cycles" n);
  (* the per-core RESET OP clears T and PS *)
  wcfg env 0x01 2;
  wr env 2 5;
  start_at env 0x10;
  idle env 6;
  ignore (stop env : obs);
  chk env (env.k.t <> 0 && env.k.ps <> 0) "T, PS non-zero after a stopped WAIT";
  (* a WAIT issued with PS left non-zero counts from PS = 0 (§7.8.3: PS_eff = 0 in the issue cycle): k_T = 2,
     TR = 5: 20 cycles *)
  let ps_left = env.k.ps in
  let n, _ = run_wait env ~at:0x10 () in
  chk env (n = 20) (Printf.sprintf "WAIT issued with PS = %d left over: %d cycles (want 20)" ps_left n);
  start_at env 0x10;
  idle env 6;
  ignore (stop env : obs);
  reset_core env;
  cyc env;
  chk env (fv env "tmr_t" = 0 && fv env "tmr_ps" = 0) "per-core RESET clears T and PS"
;;

(* TOUT: isa §3.5.5 L1879-1881, §4.3 L2751-2770, §2.9 L1010 *)
let group_tout env =
  (* POLL not met: TOUT <- 1, the slot runs and sees it *)
  load env ~at:0x10 [ wait ~inv:true ~m:2 c_always; jmp c_tout 0x20; park ];
  load env ~at:0x20 [ park ];
  let n, o' = run_wait env ~at:0x10 () in
  ignore n;
  chk env (o'.pc = 0x11 && env.k.tout) "POLL not met: slot at n1, TOUT 1";
  load env ~at:0x18 [ wait ~inv:true ~m:2 c_always; jmp c_tout 0x20; park ];
  ignore (run_to env ~at:0x18 ~until:0x19 () : obs);
  chk env (env.st.qpc = 0x20) "JMP TOUT in the slot sees the new TOUT";
  (* POLL met: TOUT <- 0, PC = n2 *)
  load env ~at:0x28 [ wait ~m:2 c_always; nop; park ];
  let _, o' = run_wait env ~at:0x28 () in
  chk env (o'.pc = 0x2A && not env.k.tout) "POLL met: n2, TOUT 0";
  (* m = 00 does not write TOUT *)
  load env ~at:0x30 [ wait ~inv:true ~m:2 c_always; nop; wait c_always; park ];
  ignore (run_to env ~at:0x30 ~until:0x32 () : obs);
  chk env env.k.tout "WAIT ALWAYS (m = 00) after a POLL timeout: TOUT still 1";
  (* m = 01: timeout 1, met 0 *)
  wr env 2 2;
  load env ~at:0x38 [ wait ~m:1 c_always; nop; delay; nop; park ];
  ignore (run_to env ~at:0x38 ~until:0x38 () : obs);
  chk env (not env.k.tout) "WAIT ALWAYS, TR met at issue: TOUT 0";
  ignore (run_to env ~at:0x3A ~until:0x3A () : obs);
  chk env env.k.tout "DELAY: TOUT 1";
  (* the per-core RESET OP clears TOUT *)
  reset_core env;
  cyc env;
  chk env (fv env "tmr_tout" = 0) "per-core RESET clears TOUT"
;;

(* the configuration table: isa §2.15.1-2.15.3 L1190-1276, RD-82, RD-41 *)
let group_cfg env =
  cyc env;
  chk env (fv env "cfg_wrap" = 0xFF00 && fv env "cfg_ws" = 0 && fv env "cfg_we" = 0xFF && fv env "cfg_shift_ctl" = 0)
    "reset: WRAP 0xFF00, everything else 0";
  (* every address written with 0xFFFF: the stored bits of RD-82; unused addresses store nothing *)
  for a = 0 to 63 do
    wcfg env a 0xFFFF
  done;
  cyc env;
  List.iter
    (fun (n, want) -> chk env (fv env n = want) (Printf.sprintf "%s after 0xFFFF: %x (want %x)" n (fv env n) want))
    [ "cfg_shift_ctl", 0x3FFF; "cfg_t_cfg", 0x001F; "cfg_nco_per_l", 0xFFFF; "cfg_nco_per_h", 0x00FF
    ; "cfg_nco_h_l", 0xFFFF; "cfg_nco_h_h", 0x00FF; "cfg_nco_ctl", 0x00F1; "cfg_be_ctl", 0x001F
    ; "cfg_crc_poly", 0xFFFF; "cfg_crc_init", 0xFFFF; "cfg_crc_xorout", 0xFFFF; "cfg_crc_resid", 0xFFFF
    ; "cfg_be_fmt", 0x03FF; "cfg_pkt_ctl", 0x0001; "cfg_wrap", 0xFFFF; "cfg_vpin_in", 0xFFFF; "cfg_vpin_od", 0x000F
    ; "cfg_be_pins", 0x003F; "cfg_pkt_cfg", 0x003F; "cfg_core_opt", 0x0001; "cfg_shadow_a", 0x001F
    ; "cfg_shadow_el", 0xFFFF; "cfg_isr_thr", 15; "cfg_osr_thr", 15; "cfg_nostall", 1; "cfg_k_t", 15; "cfg_t_src", 1
    ; "cfg_vp_a", 3; "cfg_vp_b", 3; "cfg_halt_on_div", 1 ];
  for a = 0 to 63 do
    wcfg env a 0
  done;
  cyc env;
  chk env (fv env "cfg_wrap" = 0 && fv env "cfg_nco_ctl" = 0 && fv env "cfg_shadow_el" = 0) "every address written with 0";
  chk env
    (match Lookup.value env.sim "core0_cfg_0x10_cpl" with
     | Some v -> v = 0xFF00
     | None -> false)
    "WRAP = 0 is stored complemented: core0_cfg_0x10_cpl = 0xFF00 (RD-41)";
  (* WRAP: next(p) = p == WRAP_END ? WRAP_START : p + 1 from the cycle after the write (isa §2.2.3) *)
  wcfg env 0x10 0x2320;
  load env ~at:0x20 [ ldi 0 1; ldi 0 2; ldi 0 3; ldi 0 4 ];
  start_at env 0x20;
  let pcs = List.init 6 (fun _ -> (cycle env).pc) in
  ignore (stop env : obs);
  chk env (pcs = [ 0x20; 0x21; 0x22; 0x23; 0x20; 0x21 ])
    (Printf.sprintf "WRAP 0x2320 loop: %s" (String.concat " " (List.map (Printf.sprintf "%x") pcs)));
  wcfg env 0x10 0xFF00;
  (* OSR_THR from SHIFT_CTL *)
  wcfg env 0x00 0x0007;
  load env ~at:0x28 [ ldi 3 0x55; park ];
  ignore (run_to env ~at:0x28 ~until:0x28 () : obs);
  chk env (env.st.qosr_cnt = 7) "LDI OSR with OSR_THR 7: OSR_CNT 7";
  (* VP_A, VP_B from BE_PINS: J = !a & b (isa §6.10.1) *)
  wcfg env 0x13 0x09;
  env.b.vis <- 0b0100;
  load env ~at:0x30 [ jmp 14 0x38; park ];
  load env ~at:0x38 [ park ];
  ignore (run_to env ~at:0x30 ~until:0x30 () : obs);
  chk env (env.st.qpc = 0x38) "VP_A 1, VP_B 2, VIS 0100: J holds, JMP J taken";
  wcfg env 0x13 0x06;
  ignore (run_to env ~at:0x30 ~until:0x30 () : obs);
  chk env (env.st.qpc = 0x31) "VP_A 2, VP_B 1: K, JMP J not taken";
  env.b.vis <- 0;
  (* strobes: T_CFG write -> tcfg_wr; NCO_PER_L/H -> nco_restart; others neither *)
  wcfg env 0x01 3;
  chk env (fv env "cfg_tcfg_wr" = 1 && fv env "cfg_nco_restart" = 0) "write to 0x01: tcfg_wr";
  wcfg env 0x02 3;
  chk env (fv env "cfg_tcfg_wr" = 0 && fv env "cfg_nco_restart" = 1) "write to 0x02: nco_restart";
  wcfg env 0x03 3;
  chk env (fv env "cfg_nco_restart" = 1) "write to 0x03: nco_restart";
  wcfg env 0x04 3;
  chk env (fv env "cfg_tcfg_wr" = 0 && fv env "cfg_nco_restart" = 0) "write to 0x04: no strobe";
  (* configuration kept by the per-core RESET OP *)
  wcfg env 0x0B 0xCAFE;
  reset_core env;
  cyc env;
  chk env (fv env "cfg_crc_xorout" = 0xCAFE && fv env "cfg_t_cfg" = 3) "per-core RESET keeps the configuration"
;;

(* CFGW: isa §4.16 L3316-3345, §2.15.2 L1207-1216 *)
let group_cfgw env =
  wr env 0 0xFFFF;
  wr env 1 0xA5A5;
  load env ~at:0x10 (List.map (fun a -> cfgw 0 a) fw_addrs @ [ park ]);
  ignore (run_to env ~at:0x10 ~until:(0x10 + List.length fw_addrs - 1) () : obs);
  cyc env;
  List.iter
    (fun (n, want) -> chk env (fv env n = want) (Printf.sprintf "CFGW X=FFFF: %s %x (want %x)" n (fv env n) want))
    [ "cfg_shift_ctl", 0x3FFF; "cfg_t_cfg", 0x001F; "cfg_nco_per_l", 0xFFFF; "cfg_nco_per_h", 0x00FF
    ; "cfg_nco_h_l", 0xFFFF; "cfg_nco_h_h", 0x00FF; "cfg_nco_ctl", 0x00F1; "cfg_be_ctl", 0x001F
    ; "cfg_crc_poly", 0xFFFF; "cfg_crc_init", 0xFFFF; "cfg_crc_xorout", 0xFFFF; "cfg_crc_resid", 0xFFFF
    ; "cfg_be_fmt", 0x03FF; "cfg_pkt_ctl", 0x0001 ];
  load env ~at:0x20 (List.map (fun a -> cfgw 1 a) fw_addrs @ [ park ]);
  ignore (run_to env ~at:0x20 ~until:(0x20 + List.length fw_addrs - 1) () : obs);
  cyc env;
  chk env (fv env "cfg_crc_poly" = 0xA5A5 && fv env "cfg_nco_ctl" = 0xA1 && fv env "cfg_shift_ctl" = 0x25A5)
    "CFGW Y = A5A5: masked values";
  (* host and CFGW to one address in one cycle: the host value (L3339, L1215) *)
  wr env 0 0x1111;
  load env ~at:0x30 [ cfgw 0 0x09; park ];
  start_at env 0x30;
  let c = cycle ~hop:(H_wcfg (0x09, 0x2222)) env in
  ignore (stop env : obs);
  chk env (c.retire && c.pc = 0x30 && env.k.cfg.(0x09) = 0x2222) "same address: host value stored";
  (* different addresses in one cycle: both *)
  load env ~at:0x34 [ cfgw 0 0x0A; park ];
  start_at env 0x34;
  let c = cycle ~hop:(H_wcfg (0x0B, 0x3333)) env in
  ignore (stop env : obs);
  chk env (c.retire && env.k.cfg.(0x0A) = 0x1111 && env.k.cfg.(0x0B) = 0x3333) "different addresses: both stored";
  (* CFGW in the per-core RESET cycle is discarded (§3.14.7 L2400) *)
  wr env 0 0x4444;
  load env ~at:0x38 [ cfgw 0 0x0C; park ];
  start_at env 0x38;
  let c = hc env Reset in
  cyc env;
  chk env (c.retire && fv env "cfg_crc_resid" = 0xA5A5) "CFGW in the RESET cycle: configuration unchanged";
  (* CFGW to T_CFG clears PS at the next edge (§7.8.3) *)
  wcfg env 0x01 2;
  wr env 2 1;
  wr env 0 2;
  load env ~at:0x40 [ delay; nop; cfgw 0 0x01; park ];
  ignore (run_to env ~at:0x40 ~until:0x40 () : obs);
  chk env (env.k.ps = 3) (Printf.sprintf "after DELAY TR=1 k_T=2: PS %d (want 3)" env.k.ps);
  ignore (run_to env ~at:0x42 ~until:0x42 () : obs);
  chk env (env.k.ps = 0 && env.k.cfg.(0x01) = 2) "CFGW T_CFG clears PS";
  (* CFGW to NCO_PER_L / NCO_PER_H: nco_restart in its retire cycle *)
  load env ~at:0x48 [ cfgw 0 0x02; cfgw 0 0x03; cfgw 0 0x04; park ];
  start_at env 0x48;
  let r = List.init 3 (fun _ -> ignore (cycle env : obs); fv env "cfg_nco_restart") in
  ignore (stop env : obs);
  chk env (r = [ 1; 1; 0 ]) "CFGW 0x02, 0x03: nco_restart; 0x04: none";
  (* CFGW to a host-only address traps (L3334): no write, ILL *)
  load env ~at:0x50 [ cfgw 0 0x10; park ];
  start_at env 0x50;
  idle env 2;
  cyc env;
  chk env (env.st.qill && env.k.cfg.(0x10) = 0xFF00 && env.st.qrun = 0) "CFGW 0x10 traps, WRAP unchanged"
;;

(* ASSERT, FAIL, FW events and HALT_ON_DIV: isa §4.5 L2867-2910, §8.8, §8.9.6 L7519-7530, §3.14.7 L2400 *)
let group_assert env =
  let events = ref [] in
  let watch o = if fv env "div_fw_event" = 1 then events := (o.pc, fv env "div_fw_code") :: !events in
  let run_watch ~at ~until =
    start_at env at;
    let rec go n =
      let o = cycle env in
      watch o;
      if (o.retire && o.pc = until) || n > 100 || o.halted then o else go (n + 1)
    in
    let o = go 0 in
    if not o.halted then ignore (stop env : obs)
  in
  (* passing ASSERT: nothing; FAIL #0x2A: code 0x2A in its retire cycle; the core goes on *)
  wr env 0 0;
  load env ~at:0x10 [ assert_ c_always 5; assert_ c_xz 6; fail 0x2A; assert_ ~inv:true c_xz 0x15; ldi 1 7; park ];
  run_watch ~at:0x10 ~until:0x14;
  chk env (List.rev !events = [ 0x12, 0x2A; 0x13, 0x15 ] && env.st.qy = 7)
    (Printf.sprintf "events: %s" (String.concat " " (List.map (fun (p, c) -> Printf.sprintf "%x:%x" p c) (List.rev !events))));
  cyc env;
  chk env (fv env "latch_full_q" = 1) "the first event filled the latch stand-in";
  (* a trap: FW event code 0x40 *)
  events := [];
  load env ~at:0x18 [ 0x0000 ];
  run_watch ~at:0x18 ~until:0x18;
  chk env (List.rev !events = [ 0x18, 0x40 ] && env.st.qill) "trap: FW event 0x40";
  wr env 4 4;
  (* HALT_ON_DIV, latch empty: the failing ASSERT completes, HALTED from c+1 with PC = n1 *)
  env.x.latch_clr <- true;
  cyc env;
  env.x.latch_clr <- false;
  wcfg env 0x15 1;
  wr env 0 0;
  load env ~at:0x20 [ nop; fail 7; ldi 0 0x55; park ];
  start_at env 0x20;
  let rec until_fail n =
    let o = cycle env in
    if (o.retire && o.pc = 0x21) || n > 20 then o else until_fail (n + 1)
  in
  let c = until_fail 0 in
  let dh = fv env "div_div_halt" in
  let c1 = cycle env in
  chk env (c.retire && dh = 1 && c1.halted && c1.pc = 0x22 && c1.x = 0)
    (Printf.sprintf "HALT_ON_DIV latched: div_halt %d in the retire cycle, then halted %b pc %x x %x" dh c1.halted c1.pc c1.x);
  (* HALT_ON_DIV, latch full (the entry is not this event's): no halt *)
  set_pc env 0x20;
  ignore (hc env Start : obs);
  let rec go n =
    let o = cycle env in
    if o.halted || n > 10 then o else go (n + 1)
  in
  let o = go 0 in
  chk env ((not o.halted) && env.st.qx = 0x55) "HALT_ON_DIV, latch already full: the core runs on";
  ignore (stop env : obs);
  (* HALT_ON_DIV = 0: no halt *)
  wcfg env 0x15 0;
  env.x.latch_clr <- true;
  cyc env;
  env.x.latch_clr <- false;
  wr env 0 0;
  set_pc env 0x20;
  ignore (hc env Start : obs);
  let o = go 0 in
  chk env ((not o.halted) && env.st.qx = 0x55 && env.k.latch_full) "HALT_ON_DIV = 0: latched, no halt";
  ignore (stop env : obs);
  (* a failing ASSERT in the per-core RESET cycle: no event (§3.14.7 L2400) *)
  env.x.latch_clr <- true;
  cyc env;
  env.x.latch_clr <- false;
  load env ~at:0x28 [ fail 9; park ];
  start_at env 0x28;
  let c = hc env Reset in
  chk env (c.retire && fv env "div_fw_event" = 0) "FAIL in the RESET cycle: no FW event";
  cyc env;
  chk env (fv env "latch_full_q" = 0) "latch stand-in still empty"
;;

(* random: every D2 feature with the D1 instructions, OPs and inputs *)
let group_random env =
  let rng = env.rng in
  let ri n = Random.State.int rng n in
  let pick l = List.nth l (ri (List.length l)) in
  let ss () = if ri 2 = 0 then None else Some (ri 4, ri 2 = 0, ri 2 = 0) in
  let burst = 0xF0 in
  let cond () = pick [ c_txne; c_rxnf; c_always; c_xz; 7; 8; c_underrun; c_overrun; c_tout; 24; 25; 9; 10 ] in
  let word () =
    match ri 32 with
    | 0 | 1 ->
      (* TR small: long timeouts would keep the core stalled for most of the run *)
      let r = ri 4 in
      ldi r (if r = 2 then ri 64 else ri 0x800)
    | 2 -> ldi 2 (ri 12)
    | 3 -> alu (ri 4) (ri 2) (ri 0x400)
    | 4 -> djnz (ri 256)
    | 5 | 6 -> jmp ~inv:(ri 2 = 0) (5 + ri 27) (if ri 4 = 0 then burst else ri 256)
    | 7 -> mov (ri 5) (ri 6)
    | 8 -> ext (ri 2) (ri 16)
    | 9 ->
      let m = 1 + ri 15 in
      setk (ri 3) m (ri 16 land m)
    | 10 -> evts (1 + ri 255)
    | 11 -> evtc (1 + ri 255)
    | 12 -> evtw (1 + ri 255)
    | 13 | 14 | 15 -> pull ?ss:(ss ()) (ri 4)
    | 16 | 17 | 18 -> push ?ss:(ss ()) (ri 4)
    | 19 | 20 -> wait ~inv:(ri 2 = 0) ~m:(pick [ 0; 1; 1; 2 ]) (cond ())
    | 21 -> delay
    | 22 | 23 -> assert_ ~inv:(ri 2 = 0) (5 + ri 27) (ri 64)
    | 24 | 25 -> cfgw (ri 2) (if ri 10 = 0 then 0x10 else pick fw_addrs)
    | 26 -> pick [ 0x0000; 0xFFFF; 0xC700 ]
    | 27 -> 0x4000 lor ri 0x4000
    | 28 -> mov 2 (ri 2)
    | _ -> nop
  in
  for a = 0 to 255 do
    write_word env a (word ())
  done;
  (* a push burst that random jumps reach (RX full, overruns with NOSTALL = 1); left by the host's PC writes,
     RESET and the jump in it *)
  load env ~at:burst
    [ push ?ss:(ss ()) 1; push 0; push ?ss:(ss ()) 3; push 2; pull 1; jmp ~inv:true c_xz burst ];
  (* W4-F step F1: OUTB, INB, INBC at some addresses outside the burst and the engine inputs, from a third
     generator (the D2 stimulus of [rng] is unchanged) *)
  let rf = Random.State.make [| 0xF1; env.cyc |] in
  let rfi n = Random.State.int rf n in
  (* W4-F step F2: the packet engine's ISR and RX-port strobes and status word from a fourth generator *)
  let rf2 = Random.State.make [| 0xF2; env.cyc |] in
  let rf2i n = Random.State.int rf2 n in
  let ssf () = if rfi 2 = 0 then None else Some (rfi 4, rfi 2 = 0, rfi 2 = 0) in
  for a = 0 to 255 do
    if (a < burst || a > burst + 5) && rfi 6 = 0
    then
      write_word env a
        (match rfi 3 with
         | 0 -> outb ?ss:(ssf ()) (rfi 4)
         | 1 -> inb ?ss:(ssf ()) (rfi 4)
         | _ -> inbc ~inv:(rfi 2 = 0) ?ss:(ssf ()) (5 + rfi 27))
  done;
  let n = Hashtbl.create 16 in
  let count name c = if c then Hashtbl.replace n name (1 + Option.value (Hashtbl.find_opt n name) ~default:0) in
  for _i = 1 to 20000 do
    let b = env.b in
    if ri 20 = 0 then b.vis <- ri 16;
    if ri 20 = 0 then b.vis_prev <- ri 16;
    let flip () = ri 10 = 0 in
    if flip () then b.tickp <- not b.tickp;
    if flip () then b.outb_blk <- not b.outb_blk;
    if flip () then b.inb_blk <- not b.inb_blk;
    if flip () then b.crcok <- not b.crcok;
    if flip () then b.stufferr <- not b.stufferr;
    if flip () then b.pkteop <- not b.pkteop;
    if flip () then b.bareeop <- not b.bareeop;
    if ri 50 = 0 then b.pidreg <- ri 256;
    b.init_hold <- ri 40 = 0;
    env.x.tick_d <- ri 3 = 0;
    if rfi 5 = 0 then b.rxbit <- not b.rxbit;
    b.eng_out_we <- (if rfi 8 = 0 then rfi 16 else 0);
    if rfi 3 = 0 then b.eng_out_val <- rfi 16;
    b.eng_oe_we <- (if rfi 12 = 0 then rfi 16 else 0);
    if rfi 3 = 0 then b.eng_oe_val <- rfi 16;
    b.eng_ins <- rf2i 6 = 0;
    b.eng_ins_bit <- rf2i 2 = 0;
    b.eng_clr <- rf2i 50 = 0;
    b.eng_close <- rf2i 50 = 0;
    b.eng_push <- rf2i 30 = 0;
    env.x.push_word <- rf2i 0x10000;
    env.x.flag_set <- (if ri 100 = 0 then ri 4 else 0);
    env.x.flag_clr <- (if ri 30 = 0 then ri 4 else 0);
    env.x.latch_clr <- ri 30 = 0;
    let k = env.k in
    let halted = env.st.qrun = 0 in
    (* producer phases (host pushes often) and consumer phases (host pops often), 500 cycles each, so that both
       FIFOs fill and drain *)
    let producer = env.cyc / 500 mod 2 = 0 in
    let hop =
      if (not halted) && ri 3 = 0
      then (
        if producer
        then if k.txc < depth then H_push (ri 0x10000) else H_none
        else if k.rxc > 0
        then H_pop
        else H_none)
      else (
      match ri (if halted then 12 else 60) with
      | 0 | 1 | 2 -> if halted then H_core Start else H_none
      | 3 -> if halted then H_core Step else H_core Stop
      | 4 -> if ri 4 = 0 then H_core Reset else H_none
      | 5 -> H_core (Wr (ri 5, ri 0x10000))
      | 6 | 7 -> if k.txc < depth then H_push (ri 0x10000) else H_none
      | 8 | 9 -> if k.rxc > 0 then H_pop else H_none
      | 10 ->
        (match ri 8 with
         | 0 | 1 -> H_wcfg (0x00, ri 0x4000)
         | 2 -> H_wcfg (0x01, ri 3 lor (ri 2 lsl 4))
         | 3 -> H_wcfg (0x15, ri 2)
         | 4 -> if ri 10 = 0 then H_wcfg (0x10, ri 0x10000) else H_wcfg (0x10, 0xFF00)
         | 5 -> H_wcfg (0x13, ri 0x40)
         | _ -> H_wcfg (ri 64, ri 0x10000))
      | _ -> H_none)
    in
    (* W4-F step F1: SHIFT_CTL writes with AUTOPULL and AUTOPUSH set, from [rf] (the stimulus of [ri] is unchanged) *)
    let hop = if hop = H_none && rfi 150 = 0 then H_wcfg (0x00, 0x0C00 lor rfi 0x4000) else hop in
    let set = if ri 15 = 0 then ri 256 else 0
    and clr = if ri 15 = 0 then ri 256 else 0 in
    let o = cycle ~hop ~set ~clr env in
    let e = env.ev in
    count "PULL pops" e.e_pull;
    count "underruns" e.e_underrun;
    count "PUSH pushes" e.e_push;
    count "overruns" e.e_overrun;
    count "PUSH ISR" e.e_push_isr;
    count "TOUT <- 1" e.e_tout1;
    count "TOUT <- 0" e.e_tout0;
    count "T/PS stall bookkeeping" e.e_book;
    count "T_CFG write in a timeout stall" e.e_tcfg_in_wait;
    count "ASSERT failures" e.e_assert_fail;
    count "traps" e.e_fw_trap;
    count "halts on divergence" e.e_div_halt;
    count "CFGW retires" e.e_cfgw;
    count "host write-config" e.e_wcfg;
    count "cycles with TX full" e.e_tx_full;
    count "cycles with RX full" e.e_rx_full;
    count "host push to a stalled PULL" e.e_hostpush_stalled_pull;
    count "autopull pops" e.e_apull_pop;
    count "autopull underruns" e.e_apull_under;
    count "autopushes" e.e_apush;
    count "autopush overruns" e.e_apush_over;
    count "stall cycles" o.stall;
    count "firmware actions lost to the engine" o.fw_lost;
    count "engine status pushes" b.eng_push
  done;
  List.iter
    (fun name -> Check.covered (Printf.sprintf "%s %s" env.tag name) (Option.value (Hashtbl.find_opt n name) ~default:0))
    [ "PULL pops"; "underruns"; "PUSH pushes"; "overruns"; "PUSH ISR"; "TOUT <- 1"; "TOUT <- 0"; "T/PS stall bookkeeping"
    ; "T_CFG write in a timeout stall"; "ASSERT failures"; "traps"; "halts on divergence"; "CFGW retires"
    ; "host write-config"; "cycles with TX full"; "cycles with RX full"; "host push to a stalled PULL"; "stall cycles"
    ; "autopull pops"; "autopull underruns"; "autopushes"; "firmware actions lost to the engine"; "engine status pushes" ];
  Printf.printf "   info %s autopush overruns %d\n%!" env.tag (Option.value (Hashtbl.find_opt n "autopush overruns") ~default:0)
;;

(* W4-F step F1 (hw/README.md 18.3, 18.4, 18.8; isa §2.4 L750-817, §2.11, §3.7.3, §4.9, §4.10): autopull and autopush
   through the FIFOs, with literal values. SHIFT_CTL: [3:0] OSR_THR, [7:4] ISR_THR, [8] OSR_DIR, [9] ISR_DIR,
   [10] AUTOPULL, [11] AUTOPUSH, [12] NOSTALL, [13] TX_IDLE *)
let group_auto env =
  let one at w =
    load env ~at [ w; park ];
    ignore (run_to env ~at ~until:at () : obs)
  in
  let st what want_out want_osr want_cnt =
    let s = env.st in
    chk env (s.qout = want_out && s.qosr = want_osr && s.qosr_cnt = want_cnt)
      (Printf.sprintf "%s: out %x osr %04x cnt %d (want %x %04x %d)" what s.qout s.qosr s.qosr_cnt want_out want_osr
         want_cnt)
  in
  (* AUTOPULL, OSR_THR = 4, LSB first: OUTB vp1 at OSR_CNT = 0 pops 0x0005 (bit 1), then 0, 1, 0; the fifth pops 0x000A *)
  wcfg env 0x00 0x0404;
  List.iter (fun v -> ignore (hpush env v : obs)) [ 0x0005; 0x000A ];
  one 0x10 (outb 1);
  st "autopull OUTB 1" 0x2 0x0002 3;
  chk env (env.k.txc = 1) "autopull popped one word";
  one 0x12 (outb 1);
  st "OUTB 2" 0x0 0x0001 2;
  one 0x14 (outb 1);
  st "OUTB 3" 0x2 0x0000 1;
  one 0x16 (outb 1);
  st "OUTB 4" 0x0 0x0000 0;
  one 0x18 (outb 1);
  st "autopull OUTB 5 (0x000A)" 0x0 0x0005 3;
  chk env (env.k.txc = 0 && not env.k.und) "TX FIFO empty, no UNDERRUN";
  (* NOSTALL = 1, TX_IDLE = 1: three more bits (1, 0, 1), then an OUTB at OSR_CNT = 0 with the TX FIFO empty underruns:
     out[1] = TX_IDLE, OSR and OSR_CNT unchanged, UNDERRUN set *)
  wcfg env 0x00 0x3404;
  one 0x1A (outb 1);
  one 0x1C (outb 1);
  one 0x1E (outb 1);
  st "three bits" 0x2 0x0000 0;
  wcfg env 0x00 0x3404;
  one 0x20 (outb 0);
  st "underrun OUTB vp0" 0x3 0x0000 0;
  chk env env.k.und "UNDERRUN after the autopull underrun";
  wr env 4 3;
  cyc env;
  chk env (not env.k.und) "FLAG_CLR clears UNDERRUN";
  (* OSR_DIR = 1 (MSB first), OSR_THR = 4: 0x0005 = 0101 goes out 0, 1, 0, 1 from bit 3; OSR <- OSR << 1 *)
  wcfg env 0x00 0x0504;
  ignore (hpush env 0x0005 : obs);
  one 0x22 (outb 2);
  st "MSB-first OUTB 1 (out[2] = 0; out[1:0] from before)" 0x3 0x000A 3;
  one 0x24 (outb 2);
  st "MSB-first OUTB 2" 0x7 0x0014 2;
  (* AUTOPUSH, ISR_THR = 3, LSB first: INB vp2 (VIS[2] = 1), INBC ALWAYS (1), INB vp0 (VIS[0] = 0): the third insert
     triggers, pushes 0b011, clears ISR and ISR_CNT, BITC = 1 *)
  env.b.vis <- 0x4;
  wcfg env 0x00 0x0830;
  one 0x30 (inb 2);
  one 0x32 (inbc c_always);
  chk env (env.st.qisr = 0x3 && env.st.qisr_cnt = 2 && not env.st.qbitc) "two inserts: ISR 0b11, count 2";
  one 0x34 (inb 0);
  chk env (env.st.qisr = 0 && env.st.qisr_cnt = 0 && env.st.qbitc) "autopush: ISR, ISR_CNT 0, BITC 1";
  let rx () =
    let k = env.k in
    List.init k.rxc (fun j -> k.rxm.((k.rxrd + j) mod depth))
  in
  chk env (rx () = [ 0x0003 ]) (Printf.sprintf "autopush LSB first: RX %s" (String.concat " " (List.map (Printf.sprintf "%04x") (rx ()))));
  (* MSB first (ISR_DIR = 1) from ISR = 0xFFF0 (MOV ISR, X): ISR <- (ISR << 1) | b three times = 0xFF86; the RX word is
     masked with ISR_THR = 3: 0x0006 *)
  wcfg env 0x00 0x0A30;
  wr env 0 0xFFF0;
  load env ~at:0x38 [ mov 2 0; inb 2; inbc c_always; inb 0; park ];
  ignore (run_to env ~at:0x38 ~until:0x3B () : obs);
  chk env (rx () = [ 0x0003; 0x0006 ]) (Printf.sprintf "autopush MSB first, masked: RX %s" (String.concat " " (List.map (Printf.sprintf "%04x") (rx ()))));
  (* NOSTALL = 1 and a full RX FIFO: the autopush drops the word and sets OVERRUN; ISR and ISR_CNT still 0 *)
  wcfg env 0x00 0x1830;
  load env ~at:0x40 [ push 1; push 1; push 1; push 1; push 1; push 1; inb 2; inb 2; inb 2; park ];
  ignore (run_to env ~at:0x40 ~until:0x48 () : obs);
  cyc env;
  chk env (env.k.rxc = depth && env.k.ovr && env.st.qisr = 0 && env.st.qisr_cnt = 0)
    (Printf.sprintf "autopush into a full RX FIFO: count %d OVERRUN %b" env.k.rxc env.k.ovr)
;;

(* W4-F step F2 (hw/README.md 18.10.6-18.10.7; isa §6.13.5, §2.11, §2.4 same-cycle table, RD-14): the packet
   engine's status word push into the RX FIFO (eng_push with eng_push_word: not masked with ISR_THR), the firmware
   push lost to an engine action (not performed, OVERRUN), a lost MOV ISR (OVERRUN) and an engine push into a full RX
   FIFO (dropped, OVERRUN); literal values *)
let group_epush env =
  let b = env.b in
  let rx () =
    let k = env.k in
    List.init k.rxc (fun j -> k.rxm.((k.rxrd + j) mod depth))
  in
  let hex l = String.concat " " (List.map (Printf.sprintf "%04x") l) in
  let quiet () =
    b.eng_push <- false;
    b.eng_ins <- false;
    b.eng_ins_bit <- false;
    b.eng_close <- false;
    env.x.push_word <- 0
  in
  let epush w () =
    b.eng_push <- true;
    env.x.push_word <- w
  in
  (* the word at [at] runs alone from START with [eng] set before its issue cycle (rel 0) only; it must retire there *)
  let with_eng what at w eng =
    load env ~at [ w; park ];
    let n, _ = run_wait env ~at ~xhook:(fun rel -> if rel = 0 then eng () else quiet ()) ~max:20 () in
    quiet ();
    chk env (n = 1) (Printf.sprintf "%s: retired %d cycles after its issue (want 1)" what n)
  in
  let flag_clr () =
    wr env 4 3;
    cyc env
  in
  (* ISR_THR 3, NOSTALL 1: an engine push with the core halted, unmasked *)
  wcfg env 0x00 0x1030;
  epush 0xB200 ();
  cyc env;
  quiet ();
  chk env (rx () = [ 0xB200 ] && not env.k.ovr) (Printf.sprintf "engine push B200 (ISR_THR 3): RX %s OVERRUN %b" (hex (rx ())) env.k.ovr);
  (* PUSH X (0x1234) retiring with an engine push of 0x4100: the status word pushed, the firmware's lost: OVERRUN *)
  wr env 0 0x1234;
  with_eng "PUSH X with an engine push" 0x10 (push 1) (epush 0x4100);
  chk env (rx () = [ 0xB200; 0x4100 ] && env.k.ovr)
    (Printf.sprintf "PUSH X with an engine push: RX %s OVERRUN %b (want b200 4100, true)" (hex (rx ())) env.k.ovr);
  flag_clr ();
  chk env (not env.k.ovr) "FLAG_CLR clears OVERRUN";
  (* PUSH X retiring with an engine insert: not performed, OVERRUN, the engine's bit in the ISR *)
  with_eng "PUSH X with an engine insert" 0x14 (push 1) (fun () ->
    b.eng_ins <- true;
    b.eng_ins_bit <- true);
  chk env (rx () = [ 0xB200; 0x4100 ] && env.k.ovr)
    (Printf.sprintf "PUSH X with an engine insert: RX %s OVERRUN %b (want b200 4100, true)" (hex (rx ())) env.k.ovr);
  flag_clr ();
  (* PUSH X alone: pushed, no OVERRUN *)
  with_eng "PUSH X alone" 0x18 (push 1) quiet;
  chk env (rx () = [ 0xB200; 0x4100; 0x1234 ] && not env.k.ovr)
    (Printf.sprintf "PUSH X alone: RX %s OVERRUN %b" (hex (rx ())) env.k.ovr);
  (* MOV ISR, X retiring with a close: not performed, OVERRUN *)
  with_eng "MOV ISR, X with a close" 0x1C (mov 2 0) (fun () -> b.eng_close <- true);
  chk env (env.k.ovr && env.st.qisr <> 0x1234)
    (Printf.sprintf "MOV ISR, X with a close: OVERRUN %b ISR %04x" env.k.ovr env.st.qisr);
  flag_clr ();
  (* engine pushes up to a full RX FIFO (8), then one more: dropped, OVERRUN *)
  for k = 4 to depth do
    epush (0x4000 + k) ();
    cyc env;
    quiet ()
  done;
  chk env (env.k.rxc = depth && not env.k.ovr) (Printf.sprintf "RX full: count %d" env.k.rxc);
  epush 0x4FFF ();
  cyc env;
  quiet ();
  chk env (env.k.rxc = depth && env.k.ovr && not (List.mem 0x4FFF (rx ())))
    (Printf.sprintf "engine push into a full RX FIFO: RX %s OVERRUN %b" (hex (rx ())) env.k.ovr)
;;

let groups =
  [ "fifo", group_fifo
  ; "pullpush", group_pullpush
  ; "flags", group_flags
  ; "timer", group_timer
  ; "tout", group_tout
  ; "cfg", group_cfg
  ; "cfgw", group_cfgw
  ; "assert", group_assert
  ; "random", group_random
  ; "auto", group_auto
  ; "epush", group_epush
  ]
;;

let usage () =
  Printf.eprintf
    "usage: %s GROUP [good|VARIANT]\n  GROUP: %s\n  VARIANT: %s\n"
    Sys.argv.(0)
    (String.concat " " (List.map fst groups))
    (String.concat " " (List.map fst planted));
  exit 2
;;

let () =
  let group, vname =
    match Sys.argv with
    | [| _; g |] -> g, "good"
    | [| _; g; v |] -> g, v
    | _ -> usage ()
  in
  let run =
    match List.assoc_opt group groups with
    | Some f -> f
    | None -> usage ()
  in
  let v =
    if vname = "good"
    then good
    else (
      match List.assoc_opt vname planted with
      | Some v -> v
      | None -> usage ())
  in
  Check.start (Printf.sprintf "coreunit/%s/%s" group vname);
  List.iter
    (fun seed ->
      let env = make_env v ~seed ~tag:(Printf.sprintf "%s seed %d" group seed) in
      run env;
      Check.covered (Printf.sprintf "%s seed %d cycles" group seed) env.cyc)
    [ 1; 2 ];
  Check.finish ()
;;
