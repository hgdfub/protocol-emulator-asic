(* One protoemu core, step D1 of W4-D (hw/README.md section 15; isa.md at tag s13-w4a): fetch and the isa
   §5.8 path (Next_addr), PC, run control (HALTED / FETCH / RUN; START, STOP, STEP, per-core RESET; the
   write-register OP), traps and the illegal-word detector (Decoder), the stalling register (RD-01, RD-80,
   RD-81), the P1 monitor names (isa §3.14.8, RD-07) and the instructions LDI, ALU, DJNZ, JMP, MOV, SETV,
   SETD, SETX, EXT, EVTW, EVTS, EVTC. Step D2 (section 15.9) adds the core side of PULL and PUSH (destination
   and OSR_CNT, the ISR clear of PUSH ISR, the PULLPUSH side-set), the input tx_head and the output met. The
   sources owned by other blocks (FIFOs, timer, configuration table, divergence: hw/rtl/fifo.ml, timer.ml,
   cfg_table.ml, divergence.ml; NCO, bit engine, VIS: stubs in hw/rtl/core_stubs.ml) are inputs.

   Every register is R+C (Rst.spec) with reset value 0 and carries the name core<index>_<name> of
   tools/lockstep/MAPPING.md. Multiplexers are mux2 trees and every name is given once (section 15.7).
   [Variant] values other than [Good] are planted defects for the negative controls of test/rtl/test_core.ml only
   (one each, section 15.8; [Pull_ignores_txne] for test/rtl/test_core_unit.ml, section 15.9.6; the W6-B2 values
   after Clr_drops_engine_bit, not in [planted], for test/rtl/shadow/test_learn.ml).

   W6-B2 (LEARN; hw/README-shadow.md sections 9.2-9.5; isa §8.10 L7611-L7648, §2.4 L779-L801; rd RD-22): the learn
   OUTB (mask bit of its vpin from the shadow unit: no OSR, OSR_CNT or TX FIFO access, never blocks, no latch write,
   a learn slot start or TXHOLD valid without data), the learned write of out (below every instruction and engine
   write) and the LEARN insert into ISR with its §2.4 precedence. *)

open! Base
open Hardcaml
open Signal
module E = Protoemu_isa.Encoding

module Variant = struct
  type t =
    | Good
    | Wrap_ignored
    | Step_no_halt
    | Reset_keeps_evt
    | Trap_gates_ren
    | Stalling_on_trap
    | Alu_sub_swapped
    | Djnz_x_ne_0
    | Jk_swapped
    | Ext_off_by_one
    | Setx_no_oe
    | Evt_clear_wins
    | Fw_beats_host
    | Mov_osr_keeps_cnt
    | Pull_ignores_txne
    | Outb_lsb_wrong_end
    | Engine_beats_direct
    | Fw_insert_beats_engine
    | Clr_drops_engine_bit
    (* W6-B2 *)
    | Lrn_blocks (* no RD-22 term: a learn OUTB stalls like an ordinary one *)
    | Lrn_reads_osr (* a learn OUTB autopulls, shifts and writes like an ordinary one *)
    | Lrn_txh_data (* a learn OUTB to the transmit vpin loads TXHOLD.value with its OSR bit *)
    | Lrn_no_write (* no learned write of out *)
    | Lrn_beats_fw (* a LEARN insert is not dropped by a retiring INB/INBC: it takes the insert *)
    | Lrn_clear_after (* MOV ISR / CTL CLR_ISR is not applied before a LEARN insert *)
  [@@deriving sexp_of]

  (* the planted defects by their test-argument names (hw/README.md section 15.8) *)
  let planted =
    [ "wrap_ignored", Wrap_ignored
    ; "step_no_halt", Step_no_halt
    ; "reset_keeps_evt", Reset_keeps_evt
    ; "trap_gates_ren", Trap_gates_ren
    ; "stalling_on_trap", Stalling_on_trap
    ; "alu_sub_swapped", Alu_sub_swapped
    ; "djnz_x_ne_0", Djnz_x_ne_0
    ; "jk_swapped", Jk_swapped
    ; "ext_off_by_one", Ext_off_by_one
    ; "setx_no_oe", Setx_no_oe
    ; "evt_clear_wins", Evt_clear_wins
    ; "fw_beats_host", Fw_beats_host
    ; "mov_osr_keeps_cnt", Mov_osr_keeps_cnt
    ; "pull_ignores_txne", Pull_ignores_txne
    ; "outb_lsb_wrong_end", Outb_lsb_wrong_end
    ; "engine_beats_direct", Engine_beats_direct
    ; "fw_insert_beats_engine", Fw_insert_beats_engine
    ; "clr_drops_engine_bit", Clr_drops_engine_bit
    ]
  ;;

  (* the chip EVT register's variant for a core variant (the harness of test/rtl/test_core.ml builds it) *)
  let evt = function
    | Evt_clear_wins -> Evt.Variant.Clear_wins
    | _ -> Evt.Variant.Good
  ;;
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; dout : 'a [@bits 16]
    ; op_start : 'a
    ; op_stop : 'a
    ; op_step : 'a
    ; op_reset : 'a
    ; op_wr : 'a
    ; op_wr_idx : 'a [@bits 3]
    ; op_wr_data : 'a [@bits 16]
    ; evt : 'a [@bits 8]
    ; vis : 'a [@bits 4]
    ; vis_prev : 'a [@bits 4]
    ; cfg_ws : 'a [@bits 8]
    ; cfg_we : 'a [@bits 8]
    ; cfg_osr_thr : 'a [@bits 4]
    ; cfg_vp_a : 'a [@bits 2]
    ; cfg_vp_b : 'a [@bits 2]
    ; txne : 'a
    ; rxnf : 'a
    ; tx_head : 'a [@bits 16]
    ; tx_empty_b : 'a
    ; rx_full_b : 'a
    ; underrun : 'a
    ; overrun : 'a
    ; texp : 'a
    ; tout : 'a
    ; div_halt : 'a
    ; tickp : 'a
    ; init_hold : 'a
    ; outb_blk : 'a
    ; inb_blk : 'a
    ; crcok : 'a
    ; stufferr : 'a
    ; pkteop : 'a
    ; bareeop : 'a
    ; pidreg : 'a [@bits 8]
    ; cfg_isr_thr : 'a [@bits 4] (* W4-F step F1 (hw/README.md 18.3): SHIFT_CTL fields, BE_CTL[0], [1] *)
    ; cfg_osr_dir : 'a
    ; cfg_isr_dir : 'a
    ; cfg_autopull : 'a
    ; cfg_autopush : 'a
    ; cfg_tx_idle : 'a
    ; cfg_tx_en : 'a
    ; cfg_rx_en : 'a
    ; rxbit : 'a (* W4-F: the engine's RXBIT and its vpin latch write (env) *)
    ; eng_out_we : 'a [@bits 4]
    ; eng_out_val : 'a [@bits 4]
    ; eng_oe_we : 'a [@bits 4]
    ; eng_oe_val : 'a [@bits 4]
    ; eng_ins : 'a (* W4-F step F2 (hw/README.md 18.10.7): the packet engine's ISR actions *)
    ; eng_ins_bit : 'a
    ; eng_clr : 'a
    ; eng_close : 'a
    ; eng_push : 'a
    }
  [@@deriving hardcaml]
end

(* W6-B2 (hw/README-shadow.md 9.2): the LEARN inputs, the optional [?learn] of [create] (not in [I], so that the core
   benches that build [I] keep their ports); default [none], all 0 (a core without a shadow unit, the core benches) *)
module Learn_i = struct
  type 'a t =
    { lrn_mask : 'a [@bits 4] (* the shadow unit's learn-OUTB mask *)
    ; lrn_we : 'a [@bits 4] (* the learned write of out[v] at the edge (LEARN_SAMPLE in this cycle), level VIS[v] *)
    ; lrn_ins : 'a [@bits 4] (* direct-vpin LEARN inserts of VIS[v] *)
    ; eng_lrn_slot : 'a (* the engine's learn slot on VP_A (reference cycle this cycle) *)
    ; eng_lrn_ins : 'a (* the engine-learn LEARN insert of eng_lrn_bit *)
    ; eng_lrn_bit : 'a
    }
  [@@deriving hardcaml]

  let none = map port_widths ~f:zero
end

(* vpin latches are vout / voe here (VHDL reserves "out"); their registers are core<n>_out, core<n>_oe *)
module O = struct
  type 'a t =
    { ren : 'a
    ; addr : 'a [@bits 8]
    ; evt_set : 'a [@bits 8]
    ; evt_clr : 'a [@bits 8]
    ; fw_trap : 'a
    ; pc : 'a [@bits 8]
    ; run : 'a [@bits 2]
    ; step : 'a
    ; ran : 'a
    ; x : 'a [@bits 16]
    ; y : 'a [@bits 16]
    ; tr : 'a [@bits 16]
    ; isr : 'a [@bits 16]
    ; isr_cnt : 'a [@bits 5]
    ; bitc : 'a
    ; osr : 'a [@bits 16]
    ; osr_cnt : 'a [@bits 5]
    ; vout : 'a [@bits 4]
    ; voe : 'a [@bits 4]
    ; ill : 'a
    ; stalling : 'a
    ; refetch : 'a
    ; issue : 'a
    ; stall : 'a
    ; retire : 'a
    ; trap : 'a
    ; hold : 'a
    ; halted : 'a
    ; exec : 'a
    ; met : 'a
    ; txh_wr : 'a (* W4-F step F1 (hw/README.md 18.3): OUTB to the engine TX vpin *)
    ; txh_bit : 'a
    ; txh_idle : 'a
    ; apull : 'a (* OUTB with AUTOPULL at OSR_CNT = 0: the FIFO pops, or UNDERRUN *)
    ; apush : 'a (* INB/INBC whose insert triggers with AUTOPUSH *)
    ; apush_word : 'a [@bits 16] (* the ISR after the insert *)
    ; fw_lost : 'a (* W4-F step F2: a firmware ISR or RX-port action lost to the engine (OVERRUN) *)
    ; vout_mn : 'a [@bits 4] (* W6-B1 (hw/README-shadow.md section 4): the latches after the cycle's side-set, direct and
                                    engine writes, without the per-core RESET row: mn of isa L7308-L7310 *)
    ; voe_mn : 'a [@bits 4]
    ; lrn_start : 'a [@bits 4] (* W6-B2: bit v: a learn slot with reference cycle c starts on v (direct learn OUTB
                                     retiring, or the engine's learn slot on VP_A) *)
    ; txh_lrn : 'a (* the OUTB of txh_wr is a learn OUTB: TXHOLD valid, kind DATA, VALUE kept *)
    ; lrn_lost : 'a (* a learned bit is dropped (§2.4): OVERRUN *)
    }
  [@@deriving hardcaml]
end

let pcw = Params.pcw
let tw = Params.tw

(* run states (A.9 CORE_STAT[1:0]) *)
let run_halted = 0
let run_fetch = 1
let run_run = 2

(* [first_of default rows]: the value of the first row whose condition is 1, else [default] *)
let first_of default rows = List.fold_right rows ~init:default ~f:(fun (c, v) acc -> mux2 c v acc)

let create ?(variant = Variant.Good) ?(learn = Learn_i.none) ~index scope (i : Signal.t I.t) : Signal.t O.t =
  if index < 0 || index >= Params.n_cores
  then Stdlib.invalid_arg (Printf.sprintf "Core.create: index %d" index);
  if pcw <> 8 || tw <> 8 then Stdlib.invalid_arg "Core.create: PCW = TW = 8 assumed";
  let is v = Poly.equal variant v in
  let ( -- ) = Scope.naming scope in
  let nm s = Printf.sprintf "core%d_%s" index s in
  (* a combinational value under its own name: a fresh wire, so that no signal gets a second name *)
  let named s e =
    let w = wire (width e) -- nm s in
    w <== e;
    w
  in
  let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
  (* state: wires now, closed by the named registers at the end *)
  let pc = wire pcw
  and run = wire 2
  and step = wire 1
  and ran = wire 1
  and x = wire 16
  and y = wire 16
  and tr = wire 16
  and isr = wire 16
  and isr_cnt = wire 5
  and bitc = wire 1
  and osr = wire 16
  and osr_cnt = wire 5
  and vout = wire 4
  and voe = wire 4
  and ill = wire 1
  and stalling = wire 1 in
  let d = i.dout in
  (* cycle classes (isa §3.1.2 L1557-1576; hw/README.md section 15.2) *)
  let halted = named "halted" (run ==:. run_halted) in
  let refetch = named "refetch" (run ==:. run_fetch) in
  let in_run = run ==:. run_run in
  let hold = named "hold" (in_run &: i.init_hold) in
  let exec = in_run &: ~:(i.init_hold) in
  (* next(p) and n1, n2 (isa §2.2.3 L702-713) *)
  let next p =
    if is Variant.Wrap_ignored then p +:. 1 else mux2 (p ==: i.cfg_we) i.cfg_ws (p +:. 1)
  in
  let n1 = next pc in
  let n2 = next n1 in
  (* condition sources by index (isa §5.4 L3935-3976; §6.10.1 L5131-5146 for J, K, SE0) *)
  let vis_bits = bits_lsb i.vis in
  let a = Mux_tree.mux i.cfg_vp_a vis_bits in
  let b = Mux_tree.mux i.cfg_vp_b vis_bits in
  let j_state = ~:a &: b
  and k_state = a &: ~:b in
  let j_state, k_state =
    if is Variant.Jk_swapped then (k_state, j_state) else (j_state, k_state)
  in
  let source name =
    let numbered prefix =
      Option.map (String.chop_prefix name ~prefix) ~f:(fun rest -> Int.of_string rest)
    in
    match name with
    | "TICK" -> i.tickp
    | "TXNE" -> i.txne
    | "RXNF" -> i.rxnf
    | "EDGE" | "CHG" -> gnd (* computed inside Next_addr from the operand; this slot is not read *)
    | "ALWAYS" -> vdd
    | "XZ" -> x ==:. 0
    | "YZ" -> y ==:. 0
    | "XNEY" -> x <>: y
    | "BITC" -> bitc
    | "J" -> j_state
    | "K" -> k_state
    | "SE0" -> ~:a &: ~:b
    | "CRCOK" -> i.crcok
    | "STUFFERR" -> i.stufferr
    | "PKTEOP" -> i.pkteop
    | "BAREEOP" -> i.bareeop
    | "UNDERRUN" -> i.underrun
    | "OVERRUN" -> i.overrun
    | "TOUT" -> i.tout
    | _ ->
      (match numbered "P", numbered "EV" with
       | Some k, _ when k < 4 -> bit i.vis k
       | _, Some k when k < 8 -> bit i.evt k
       | _ -> Stdlib.invalid_arg ("Core.create: unknown condition " ^ name))
  in
  let cond = concat_lsb (Array.to_list (Array.map E.cond_names ~f:source)) in
  let xne1 = if is Variant.Djnz_x_ne_0 then x <>:. 0 else x <>:. 1 in
  let dec = Decoder.create ~tw d in
  (* W6-B2: the word in DOUT, if an OUTB, is a learn OUTB when the mask bit of its vpin is set (hw/README-shadow.md
     9.3); RD-22: it never blocks *)
  let lrn_v = Mux_tree.mux (dec.field "OUTB" 'v') (bits_lsb learn.lrn_mask) in
  let na =
    Next_addr.create
      ~tw
      { Next_addr.d
      ; cond
      ; vis = i.vis
      ; vis_prev = i.vis_prev
      ; xne1
      ; texp = i.texp
      ; outb_blk = (if is Variant.Lrn_blocks then i.outb_blk else i.outb_blk &: ~:lrn_v)
      ; inb_blk = i.inb_blk
      ; tx_empty_b = i.tx_empty_b
      ; rx_full_b = i.rx_full_b
      ; evt = i.evt
      ; init_hold = i.init_hold
      ; halt = ~:in_run
      ; n1
      ; n2
      }
  in
  let trap = named "trap" (exec &: dec.illegal) in
  let stall = named "stall" (exec &: ~:trap &: na.stall) in
  let retire = named "retire" (exec &: ~:trap &: ~:(na.stall)) in
  let issue = named "issue" (exec &: ~:stalling) in
  (* fetch (isa §3.3.2 L1655-1678, §3.3.6 L1711-1719): the trap gates neither REN nor ADDR *)
  let ren = if is Variant.Trap_gates_ren then refetch |: (na.ren &: ~:trap) else refetch |: na.ren in
  let addr = mux2 exec na.addr pc in
  (* instruction effects: on retire, discarded by a per-core RESET OP (T-2, T-3 L1573-1574; §3.14.7) *)
  let fx = retire &: ~:(i.op_reset) in
  let row name = List.Assoc.find_exn dec.used ~equal:String.equal name in
  let on name = fx &: row name in
  let f = dec.field in
  let ldi = on "LDI"
  and alu = on "ALU"
  and djnz = on "DJNZ"
  and mov = on "MOV"
  and ext = on "EXT"
  and setv = on "SETV"
  and setd = on "SETD"
  and setx = on "SETX"
  and evts_any = retire &: row "EVTS"
  and evtc_any = retire &: row "EVTC" in
  (* LDI (isa §4.6): dest r = X, Y, TR, OSR; zext(imm11) *)
  let ldi_r = f "LDI" 'r' in
  let ldi_to k = ldi &: (ldi_r ==:. k) in
  let ldi_val = uresize (f "LDI" 'n') 16 in
  (* ALU (isa §4.7): R op sext(imm10) *)
  let alu_g = f "ALU" 'g' in
  let simm = sresize (f "ALU" 'n') 16 in
  let alu_res r =
    let sub = if is Variant.Alu_sub_swapped then simm -: r else r -: simm in
    Mux_tree.mux (f "ALU" 'p') [ r +: simm; sub; r &: simm; r ^: simm ]
  in
  (* MOV (isa §4.15): sources X, Y, ISR, OSR, TR, zext(PIDREG); d = X, Y, ISR, OSR, TR *)
  let mov_d = f "MOV" 'd' in
  let mov_to k = mov &: (mov_d ==:. k) in
  let src =
    Mux_tree.mux (f "MOV" 's') [ x; y; isr; osr; tr; uresize i.pidreg 16; zero 16; zero 16 ]
  in
  (* EXT (isa §4.14): zext(ISR[n:0]) *)
  let ext_g = f "EXT" 'g' in
  let ext_val =
    let mask c = if is Variant.Ext_off_by_one then (1 lsl c) - 1 else (1 lsl (c + 1)) - 1 in
    isr &: Mux_tree.mux (f "EXT" 'n') (List.init 16 ~f:(fun c -> of_int ~width:16 (mask c)))
  in
  (* PULL, PUSH (isa §4.11 L3139-3147; step D2): PULL r writes the TX head into OSR (and OSR_CNT <- THR), X, Y,
     TR iff the TX FIFO is not empty (empty: NOSTALL = 1, UNDERRUN, destination unchanged); PUSH ISR clears ISR,
     ISR_CNT, BITC whether or not the word is dropped. The FIFO side is Fifo's (hw/rtl/fifo.ml). *)
  let pp = on "PULLPUSH" in
  let pp_d = f "PULLPUSH" 'd'
  and pp_r = f "PULLPUSH" 'r' in
  let pulled = if is Variant.Pull_ignores_txne then pp &: ~:pp_d else pp &: ~:pp_d &: i.txne in
  let pull_to k = pulled &: (pp_r ==:. k) in
  let push_isr = pp &: pp_d &: (pp_r ==:. 0) in
  (* host write-register OP (isa §2.15.5 L1310-1323): beats a same-cycle firmware write (RD-02) *)
  let host k = i.op_wr &: (i.op_wr_idx ==:. k) in
  let with_host k fw cur =
    (* priority: per-core RESET, host write, firmware write, hold *)
    if is Variant.Fw_beats_host && k = 0
    then first_of cur ((i.op_reset, zero 16) :: (fw @ [ host k, i.op_wr_data ]))
    else first_of cur ((i.op_reset, zero 16) :: (host k, i.op_wr_data) :: fw)
  in
  let x_next =
    with_host
      0
      [ ldi_to 0, ldi_val
      ; alu &: ~:alu_g, alu_res x
      ; mov_to 0, src
      ; ext &: ~:ext_g, ext_val
      ; djnz, x -:. 1
      ; pull_to 1, i.tx_head
      ]
      x
  in
  let y_next =
    with_host
      1
      [ ldi_to 1, ldi_val; alu &: alu_g, alu_res y; mov_to 1, src; ext &: ext_g, ext_val; pull_to 2, i.tx_head ]
      y
  in
  let tr_next = with_host 2 [ ldi_to 2, ldi_val; mov_to 4, src; pull_to 3, i.tx_head ] tr in
  (* OSR (isa §2.4): LDI OSR, MOV OSR, PULL OSR load and set OSR_CNT <- THR (OSR_THR, 0 = 16) *)
  let thr = mux2 (i.cfg_osr_thr ==:. 0) (of_int ~width:5 16) (uresize i.cfg_osr_thr 5) in
  let osr_load = ldi_to 3 |: mov_to 3 |: pull_to 0 in
  (* W4-F step F1 (hw/README.md 18.4): OUTB (isa §2.4 L796-817, §4.9). au: autopull at OSR_CNT = 0; with the TX FIFO
     empty (NOSTALL = 1, else outb_blk stalled it) the OUTB underruns: OSR, OSR_CNT unchanged, output TX_IDLE *)
  let outb = on "OUTB"
  and inb = on "INB"
  and inbc = on "INBC"
  and ctl = on "CTL" in
  let au = i.cfg_autopull &: (osr_cnt ==:. 0) in
  (* W6-B2: ob_osr = an OUTB that reads OSR (every OUTB but a learn OUTB, isa L7615-L7616) *)
  let lrn_ob = outb &: lrn_v in
  let ob_osr = if is Variant.Lrn_reads_osr then outb else outb &: ~:lrn_v in
  let ob_pull = ob_osr &: au &: i.txne in
  let ob_under = ob_osr &: au &: ~:(i.txne) in
  let osr1 = mux2 ob_pull i.tx_head osr in
  let cnt1 = mux2 ob_pull thr osr_cnt in
  let osr_bits = bits_lsb osr1 in
  let b_msb = Mux_tree.mux (i.cfg_osr_thr -:. 1) osr_bits in
  let b_lsb = if is Variant.Outb_lsb_wrong_end then bit osr1 15 else bit osr1 0 in
  let ob_b = mux2 i.cfg_osr_dir b_msb b_lsb in
  let osr_shift = mux2 i.cfg_osr_dir (concat_msb [ select osr1 14 0; gnd ]) (concat_msb [ gnd; select osr1 15 1 ]) in
  let cnt_dec = mux2 (cnt1 ==:. 0) (zero 5) (cnt1 -:. 1) in
  let ob_shift = ob_osr &: ~:ob_under in
  let ob_bit = mux2 ob_under i.cfg_tx_idle ob_b in
  let outb_v = f "OUTB" 'v' in
  let to_eng = (outb_v ==: i.cfg_vp_a) &: i.cfg_tx_en in
  let txh_wr = outb &: to_eng in
  let txh_lrn = if is Variant.Lrn_txh_data then gnd else lrn_ob &: to_eng in
  let ob_direct = ob_osr &: ~:to_eng in
  let lrn_direct = lrn_ob &: ~:to_eng in
  (* CTL bank 0 (isa §4.17): CLR_ISR (s2), CLR_OSR (s3) here; CLR_UNDERRUN, CLR_OVERRUN, CLR_PKT in the engine *)
  (* s[2], s[3] at their literal positions d[2], d[3] (one 5-bit field node per bit would leave unused bits, lint) *)
  let ctl_b0 k = ctl &: ~:(f "CTL" 'b') &: bit d k in
  let clr_isr = ctl_b0 2
  and clr_osr = ctl_b0 3 in
  let osr_next =
    first_of
      osr
      [ i.op_reset, zero 16
      ; ldi_to 3, ldi_val
      ; mov_to 3, src
      ; pull_to 0, i.tx_head
      ; ob_shift, osr_shift
      ; clr_osr, zero 16
      ]
  in
  let osr_cnt_next =
    first_of
      osr_cnt
      [ i.op_reset, zero 5
      ; (if is Variant.Mov_osr_keeps_cnt then ldi_to 3 |: pull_to 0 else osr_load), thr
      ; ob_shift, cnt_dec
      ; clr_osr, zero 5
      ]
  in
  (* INB, INBC (isa §2.4 L750-795, §4.3, §4.10): the bit is RXBIT on the engine's receive vpin (VP_B with RX_EN), else
     VIS[v]; INBC inserts its condition result. Insert, trigger, BITC, autopush *)
  let inb_v = f "INB" 'v' in
  let rx_route = (inb_v ==: i.cfg_vp_b) &: i.cfg_rx_en in
  let ib = mux2 inb (mux2 rx_route i.rxbit (Mux_tree.mux inb_v vis_bits)) na.c in
  let ins = inb |: inbc in
  (* W4-F step F2 (hw/README.md 18.10.7; isa §2.4 same-cycle table, RD-14): the packet engine's insert, clear and push
     come first. A firmware insert or RX push retiring with any of them is not performed; MOV ISR and CTL CLR_ISR are
     not performed with an engine clear or a close; with an engine insert alone the clear acts first and the engine bit
     is inserted into src (MOV) or 0 (CLR_ISR) with ISR_CNT before = 0. Each loss is fw_lost (OVERRUN in the FIFO). *)
  let eng_act = i.eng_ins |: i.eng_clr |: i.eng_push in
  let mov_isr = mov_to 2 in
  let lost_ins = if is Variant.Fw_insert_beats_engine then gnd else ins &: eng_act in
  let lost_push = pp &: pp_d &: eng_act in
  let lost_clr = (mov_isr |: clr_isr) &: (i.eng_clr |: i.eng_close) in
  let fw_lost = lost_ins |: lost_push |: lost_clr in
  let ins_f = ins &: ~:lost_ins in
  let push_isr_f = push_isr &: ~:lost_push in
  let mov_isr_f = mov_isr &: ~:lost_clr in
  let clr_isr_f = clr_isr &: ~:lost_clr in
  let fw_clear = mov_isr_f |: clr_isr_f in
  let e_ins =
    if is Variant.Fw_insert_beats_engine
    then i.eng_ins &: ~:ins
    else if is Variant.Clr_drops_engine_bit
    then i.eng_ins &: ~:fw_clear
    else i.eng_ins
  in
  (* W6-B2 (hw/README-shadow.md 9.5; §2.4 L789-L795): the LEARN inserts of this cycle (direct vpins sampled now, the
     engine's learned data bit); any INB/INBC insert, firmware PUSH or packet-engine insert, clear or push drops them
     (OVERRUN); two or more: the engine's bit, else the lowest vpin's, the others dropped (OVERRUN); otherwise a
     hardware insert like the engine's (clear-first with MOV ISR / CLR_ISR) *)
  let l_any = (learn.lrn_ins <>:. 0) |: learn.eng_lrn_ins in
  let l_n = List.fold (learn.eng_lrn_ins :: bits_lsb learn.lrn_ins) ~init:(zero 3) ~f:(fun acc b -> acc +: uresize b 3) in
  let l_blocked = (if is Variant.Lrn_beats_fw then gnd else ins) |: (pp &: pp_d) |: eng_act in
  let l_ok = l_any &: ~:l_blocked in
  let l_bit = mux2 learn.eng_lrn_ins learn.eng_lrn_bit (first_of gnd (List.init 4 ~f:(fun v -> bit learn.lrn_ins v, bit i.vis v))) in
  let lrn_lost = (l_any &: l_blocked) |: (l_n >=:. 2) in
  let h_ins = e_ins |: l_ok in
  let e_first = (if is Variant.Lrn_clear_after then e_ins else h_ins) &: fw_clear in
  let base = mux2 e_first (mux2 mov_isr_f src (zero 16)) isr in
  let bcnt = mux2 e_first (zero 5) isr_cnt in
  let ins_bit = mux2 e_ins i.eng_ins_bit (mux2 l_ok l_bit ib) in
  let any_ins = ins_f |: h_ins in
  let isr_full = bcnt ==:. 16 in
  let oh16 = Mux_tree.mux (select bcnt 3 0) (List.init 16 ~f:(fun k -> of_int ~width:16 (1 lsl k))) in
  let isr_l = mux2 isr_full base (base &: ~:oh16 |: mux2 ins_bit oh16 (zero 16)) in
  let isr_m = concat_msb [ select base 14 0; ins_bit ] in
  let isr_ins = mux2 i.cfg_isr_dir isr_m isr_l in
  let cnt_ins = mux2 isr_full bcnt (bcnt +:. 1) in
  let ithr = mux2 (i.cfg_isr_thr ==:. 0) (of_int ~width:5 16) (uresize i.cfg_isr_thr 5) in
  let trig = ~:isr_full &: (bcnt +:. 1 ==: ithr) in
  let apush = any_ins &: trig &: i.cfg_autopush in
  (* ISR (isa §2.4, §4.15): MOV ISR <- src, ISR_CNT <- 0, BITC <- 0; PUSH ISR and CTL CLR_ISR clear all three; the
     engine's clear (PID completion, close) clears all three *)
  let isr_next =
    first_of
      isr
      [ i.op_reset |: i.eng_clr, zero 16
      ; any_ins, mux2 apush (zero 16) isr_ins
      ; push_isr_f |: clr_isr_f, zero 16
      ; mov_isr_f, src
      ]
  in
  let isr_cnt_next =
    first_of
      isr_cnt
      [ i.op_reset |: i.eng_clr, zero 5; any_ins, mux2 apush (zero 5) cnt_ins; fw_clear |: push_isr_f, zero 5 ]
  in
  let bitc_next =
    first_of bitc [ i.op_reset |: i.eng_clr, gnd; any_ins, trig; fw_clear |: push_isr_f, gnd ]
  in
  (* SETV, SETD, SETX (isa §4.13): for every i with m[i] = 1 *)
  let set_m r = f r 'm'
  and set_v r = f r 'v' in
  let merge_mv cur m v = cur &: ~:m |: (v &: m) in
  let merge cur r = merge_mv cur (set_m r) (set_v r) in
  (* side-set (isa §5.3 item 5 L2603-2606, L949-950) of PULLPUSH and, since W4-F, OUTB, INB, INBC: e = 1: the latch
     of kind s[1] (0 out, 1 oe) of vpin s[3:2] takes level s[0], only at retire; e and s sit at the same bits ([4],
     [3:0]) in all four rows *)
  let ss_s = f "PULLPUSH" 's' in
  let ss =
    (pp &: f "PULLPUSH" 'e') |: (outb &: f "OUTB" 'e') |: (inb &: f "INB" 'e') |: (inbc &: f "INBC" 'e')
  in
  let onehot4 v = Mux_tree.mux v (List.init 4 ~f:(fun k -> of_int ~width:4 (1 lsl k))) in
  let ss_mask = onehot4 (select ss_s 3 2) in
  let ss_level = concat_msb (List.init 4 ~f:(fun _ -> bit ss_s 0)) in
  let ss_out = ss &: ~:(bit ss_s 1)
  and ss_oe = ss &: bit ss_s 1 in
  (* the latches per bit (isa §3.9.3; hw/README.md 18.4): reset, side-set, the direct write, the engine's, hold *)
  let ob_level = concat_msb (List.init 4 ~f:(fun _ -> ob_bit)) in
  let direct_out cur =
    first_of
      cur
      [ setv, merge cur "SETV"; setx, merge cur "SETX"; ob_direct, merge_mv cur (onehot4 outb_v) ob_level ]
  in
  let direct_oe cur =
    first_of cur ([ setd, merge cur "SETD" ] @ (if is Variant.Setx_no_oe then [] else [ setx, cur |: set_m "SETX" ]))
  in
  let with_engine dir cur we v =
    if is Variant.Engine_beats_direct then merge_mv (dir cur) we v else dir (merge_mv cur we v)
  in
  let vout_d = with_engine direct_out vout i.eng_out_we i.eng_out_val in
  let voe_d = with_engine direct_oe voe i.eng_oe_we i.eng_oe_val in
  let vout_mn = mux2 ss_out (merge_mv vout_d ss_mask ss_level) vout_d in
  let voe_mn = mux2 ss_oe (merge_mv voe_d ss_mask ss_level) voe_d in
  (* W6-B2: the learned write (isa L7636-L7639): out[v] <- VIS[v] where lrn_we[v] and no side-set, direct or engine
     write of out[v] in this cycle (those win); not part of mn *)
  let wmask =
    mux2 setv (set_m "SETV") (zero 4)
    |: mux2 setx (set_m "SETX") (zero 4)
    |: mux2 ob_direct (onehot4 outb_v) (zero 4)
    |: i.eng_out_we
    |: mux2 ss_out ss_mask (zero 4)
  in
  let lw = if is Variant.Lrn_no_write then zero 4 else learn.lrn_we &: ~:wmask in
  let vout_next = mux2 i.op_reset (zero 4) (merge_mv vout_mn lw i.vis) in
  let lrn_start =
    mux2 lrn_direct (onehot4 outb_v) (zero 4) |: mux2 learn.eng_lrn_slot (onehot4 i.cfg_vp_a) (zero 4)
  in
  let voe_next = mux2 i.op_reset (zero 4) voe_mn in
  (* EVTS, EVTC (isa §4.12): masks to the chip EVT register *)
  let evts, evtc =
    if is Variant.Reset_keeps_evt
    then (evts_any, evtc_any)
    else (evts_any &: ~:(i.op_reset), evtc_any &: ~:(i.op_reset))
  in
  let evt_set = mux2 evts (f "EVTS" 'm') (zero 8) in
  let evt_clr = mux2 evtc (f "EVTC" 'm') (zero 8) in
  (* run control (isa §2.16 L1326-1362, §3.14 L2299-2400; hw/README.md section 15.2, first row wins) *)
  let start_any = (i.op_start |: i.op_step) &: halted in
  let stop_any = (i.op_stop |: i.div_halt) &: ~:halted in
  let step_done = if is Variant.Step_no_halt then gnd else step &: retire in
  let to_halted = trap |: stop_any |: step_done in
  let run_next =
    first_of
      run
      [ i.op_reset, of_int ~width:2 run_halted
      ; start_any, of_int ~width:2 run_fetch
      ; to_halted, of_int ~width:2 run_halted
      ; refetch, of_int ~width:2 run_run
      ]
  in
  let step_next = first_of step [ i.op_reset, gnd; start_any, i.op_step; to_halted, gnd ] in
  let ran_next = first_of ran [ i.op_reset, ran; start_any, vdd ] in
  let pc_next =
    first_of
      pc
      [ i.op_reset, zero pcw; host 3 &: halted, sel_bottom i.op_wr_data pcw; retire, na.addr ]
  in
  (* ILL (isa §2.13.1, §2.15.5): the trap wins over FLAG_CLR *)
  let ill_next =
    first_of ill [ i.op_reset, gnd; trap, vdd; host 4 &: bit i.op_wr_data 2, gnd ]
  in
  (* stalling (RD-01, RD-80, RD-81) *)
  let stall_set = if is Variant.Stalling_on_trap then exec &: na.stall else stall in
  let stalling_next = first_of stall_set [ i.op_reset, gnd; halted, stalling ] in
  let close s name next = s <== reg spec next -- nm name in
  close pc "pc" pc_next;
  close run "run" run_next;
  close step "step" step_next;
  close ran "ran" ran_next;
  close x "x" x_next;
  close y "y" y_next;
  close tr "tr" tr_next;
  close isr "isr" isr_next;
  close isr_cnt "isr_cnt" isr_cnt_next;
  close bitc "bitc" bitc_next;
  close osr "osr" osr_next;
  close osr_cnt "osr_cnt" osr_cnt_next;
  close vout "out" vout_next;
  close voe "oe" voe_next;
  close ill "ill" ill_next;
  close stalling "stalling" stalling_next;
  { O.ren
  ; addr
  ; evt_set
  ; evt_clr
  ; fw_trap = trap &: ~:(i.op_reset)
  ; pc
  ; run
  ; step
  ; ran
  ; x
  ; y
  ; tr
  ; isr
  ; isr_cnt
  ; bitc
  ; osr
  ; osr_cnt
  ; vout
  ; voe
  ; ill
  ; stalling
  ; refetch
  ; issue
  ; stall
  ; retire
  ; trap
  ; hold
  ; halted
  ; exec
  ; met = na.c
  ; txh_wr
  ; txh_bit = ob_bit
  ; txh_idle = ob_under
  ; apull = ob_osr &: au
  ; apush
  ; apush_word = isr_ins
  ; fw_lost
  ; vout_mn
  ; voe_mn
  ; lrn_start
  ; txh_lrn
  ; lrn_lost
  }
;;
