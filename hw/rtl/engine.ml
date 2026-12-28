(* The bit engine of one core, W4-F: generic mode (step F1, hw/README.md sections 18.1-18.9) and USB packet mode
   (step F2, section 18.10); isa.md at tag s13-w4a, chapter 6 L4404-5666, §2.4, §3.9.2-3.9.4, §3.15.4; rd RD-14,
   RD-15, RD-31, RD-32, RD-33, RD-34, RD-84, RD-85, RD-86, RD-87, RD-88, RD-89.

   Replaces Core_stubs.Engine in Boundary (section 18.2): it reads the unit's outputs (core, configuration
   table, FIFOs, NCO) and the crossbar's VIS, and drives the unit's env engine fields. Registers (all R+C, reset 0,
   cleared by the per-core RESET OP), named core<n>_<name> of tools/lockstep/MAPPING.md and classified by
   [classify] (section 18.7): TXHOLD (①), the request registers (②), CRC_OK, STUFF_ERR, PKT_EOP, BARE_EOP (③), the
   B1 registers NRZI_ST, STUFF_CNT, CRC_R, TX_PH, SLOT_CNT, CRC_P, END_P, RXBIT, TXCLS, SYNC_Z, PIDREG, RX_BITS, HB,
   CRC_BB, STF_PEND, STF_STK, ACC_L, and SE0_CNT, EOPQ, RX_PH, LAST_JK (④). Every B1 register changes only at an
   edge ending a cycle with a tick event ([tick] of the NCO, after every suppression) or through reset.

   Per tick (§6.4.2): step 2 applies the requests held in the tick's cycle (BE_RESET, CRC_INIT, PKT_TX_START, the
   END_P and OUTCRC latches and the discards); step 3 the slot of that tick with the step-2 values (generic transmit:
   rows 1-6 of §6.5.2; packet transmit: section 18.10.5; receive: §6.6 and 18.10.6); step 4 the vpin latch writes and
   the flags. Per cycle: the packet line monitor (18.10.3), LAST_JK, the close and BARE_EOP.

   On a core without packet hardware (bit [index] of PKT_HW clear, §6.18.1) PKT_MODE reads 0 and the 15 packet
   registers are not built (18.10.2).

   [Variant] values other than [Good] are planted defects for test/rtl/test_engine.ml only (sections 18.8, 18.10.9); the
   W6-B2 values after Idle_from_txhold (not in [planted]) for test/rtl/shadow/test_learn.ml through Boundary.Variant;
   Crc_ok_after_slot (W7-R1, in [planted]) for test/rtl/test_crc_ok.ml.
   W6-B2 engine learn (hw/README-shadow.md 9.6; isa §8.10.3 L7649-L7677, §6.2.3): while [lrn_on] (the shadow unit's
   engine-learn condition) a tick first processes the learn register as the receive line sample (NRZI, destuffing,
   CRC, RXBIT, a LEARN insert of a data bit; whatever RX_EN), then decides the transmit slot with STUFF_CNT as updated;
   the transmit side keeps its sequencing but writes no vpin latch and leaves NRZI_ST, STUFF_CNT and CRC_R to the
   receive side; data (kind DATA), stuff and CRC slots are learn slots ([lrn_slot]). *)

open! Base
open Hardcaml
open Signal
module E = Protoemu_isa.Encoding
module G = E.Gates (Signal)

module Variant = struct
  type t =
    | Good
    | Nrzi_inverted
    | Stuff_off_by_one
    | Crc_no_mask
    | Xorout_every_slot
    | Crc_ok_on_shift
    | Outcrc_in_crc_phase
    | Req_same_tick
    | Be_reset_rx_from_latch
    | F_not_kept
    | Crc_start_consumes
    | Pair_vp_a_wins
    | Rx_no_nrzi_update
    | Owned_data_slot
    | Rephase_while_tx
    | Last_jk_se0
    | B1_off_tick
    | Extra_reg
    | Crc_init_ok_pkt
    (* step F2 (section 18.10.9) *)
    | Pcrc_not_inverted
    | Eop_writes_nrzi
    | No_stuff_before_eop
    | Idle_keeps_txhold
    | Abort_delivered
    | Abort_keeps_end_p
    | Se0_qual_late
    | Eopq_kept_invalid
    | Monitor_runs_halted
    | Sync_two_zeros
    | Pid_msb_first
    | Token_12_bits
    | No_holdback
    | Stf_stk_new
    | Verdict_crc_now
    | Dribble_kept
    | Status_byte_even
    | Mask_no_s0
    | Pclk_needs_clkrec_en
    | Start_keeps_rx
    | Pkt_regs_everywhere
    (* V2 fix round (section 18.8) *)
    | Idle_from_txhold
    (* W6-B2 *)
    | Learn_tx_first (* engine learn: the transmit slot decision reads STUFF_CNT before the receive update *)
    | Learn_writes_latch (* engine learn: the transmit side still writes the vpin latch *)
    | Learn_rx_en (* engine learn: the learned level is processed only with RX_EN *)
    | Learn_ignores_off (* a valid learned level is inserted at a tick where engine learn no longer holds *)
    (* W7-R1 (hw/README.md section 24) *)
    | Crc_ok_after_slot
    (* at a tick that applies CRC_INIT in a CRC slot, CRC_OK compares CRC_R after the slot (XOROUT step and shift):
       the RTL up to 73915844 *)
  [@@deriving sexp_of]

  let planted =
    [ "nrzi_inverted", Nrzi_inverted
    ; "stuff_off_by_one", Stuff_off_by_one
    ; "crc_no_mask", Crc_no_mask
    ; "xorout_every_slot", Xorout_every_slot
    ; "crc_ok_on_shift", Crc_ok_on_shift
    ; "outcrc_in_crc_phase", Outcrc_in_crc_phase
    ; "req_same_tick", Req_same_tick
    ; "be_reset_rx_from_latch", Be_reset_rx_from_latch
    ; "f_not_kept", F_not_kept
    ; "crc_start_consumes", Crc_start_consumes
    ; "pair_vp_a_wins", Pair_vp_a_wins
    ; "rx_no_nrzi_update", Rx_no_nrzi_update
    ; "owned_data_slot", Owned_data_slot
    ; "rephase_while_tx", Rephase_while_tx
    ; "last_jk_se0", Last_jk_se0
    ; "b1_off_tick", B1_off_tick
    ; "extra_reg", Extra_reg
    ; "crc_init_ok_pkt", Crc_init_ok_pkt
    ; "pcrc_not_inverted", Pcrc_not_inverted
    ; "eop_writes_nrzi", Eop_writes_nrzi
    ; "no_stuff_before_eop", No_stuff_before_eop
    ; "idle_keeps_txhold", Idle_keeps_txhold
    ; "abort_delivered", Abort_delivered
    ; "abort_keeps_end_p", Abort_keeps_end_p
    ; "se0_qual_late", Se0_qual_late
    ; "eopq_kept_invalid", Eopq_kept_invalid
    ; "monitor_runs_halted", Monitor_runs_halted
    ; "sync_two_zeros", Sync_two_zeros
    ; "pid_msb_first", Pid_msb_first
    ; "token_12_bits", Token_12_bits
    ; "no_holdback", No_holdback
    ; "stf_stk_new", Stf_stk_new
    ; "verdict_crc_now", Verdict_crc_now
    ; "dribble_kept", Dribble_kept
    ; "status_byte_even", Status_byte_even
    ; "mask_no_s0", Mask_no_s0
    ; "pclk_needs_clkrec_en", Pclk_needs_clkrec_en
    ; "start_keeps_rx", Start_keeps_rx
    ; "pkt_regs_everywhere", Pkt_regs_everywhere
    ; "idle_from_txhold", Idle_from_txhold
    ; "crc_ok_after_slot", Crc_ok_after_slot
    ]
  ;;
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; op_reset : 'a
    ; halted : 'a
    ; retire : 'a
    ; dout : 'a [@bits 16]
    ; osr_cnt : 'a [@bits 5]
    ; isr_cnt : 'a [@bits 5]
    ; vout : 'a [@bits 4]
    ; txh_wr : 'a
    ; txh_bit : 'a
    ; txh_idle : 'a
    ; tick : 'a
    ; tick_u : 'a
    ; vis : 'a [@bits 4]
    ; vis_prev : 'a [@bits 4]
    (* configuration (5) from Cfg_table.O at the stored width of the address (W7-R4, hw/README.md 26.2): bits above
       it are not stored and read 0 (isa L1211-1212), and the engine reads none of them *)
    ; shift_ctl : 'a [@bits 14]
    ; be_ctl : 'a [@bits 5]
    ; be_fmt : 'a [@bits 10]
    ; be_pins : 'a [@bits 6]
    ; nco_ctl : 'a [@bits 8]
    ; crc_poly : 'a [@bits 16]
    ; crc_init : 'a [@bits 16]
    ; crc_xorout : 'a [@bits 16]
    ; crc_resid : 'a [@bits 16]
    ; pkt_ctl : 'a [@bits 1]
    ; pkt_cfg : 'a [@bits 6]
    ; tx_empty : 'a
    ; rx_full : 'a
    ; isr : 'a [@bits 16] (* step F2: Core.O.isr, for the dribble removal of the close *)
    ; lrn_on : 'a (* W6-B2: engine learn holds (From_shadow.eng_learn; 0 without a shadow unit) *)
    ; lrn_lvl : 'a (* the learn register (From_shadow.learn_lvl, learn_valid) *)
    ; lrn_valid : 'a
    ; txh_lrn : 'a (* Core.O.txh_lrn: the OUTB of txh_wr is a learn OUTB (VALUE kept) *)
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { outb_blk : 'a
    ; inb_blk : 'a
    ; crcok : 'a
    ; stufferr : 'a
    ; pkteop : 'a
    ; bareeop : 'a
    ; pidreg : 'a [@bits 8]
    ; rxbit : 'a
    ; out_we : 'a [@bits 4]
    ; out_val : 'a [@bits 4]
    ; oe_we : 'a [@bits 4]
    ; oe_val : 'a [@bits 4]
    ; rephase : 'a
    ; engine_owned : 'a
    ; flag_set : 'a [@bits 2]
    ; flag_clr : 'a [@bits 2]
    ; eng_ins : 'a (* step F2 (section 18.10.1): a packet insert of eng_ins_bit into ISR *)
    ; eng_ins_bit : 'a
    ; eng_clr : 'a (* the engine clears ISR, ISR_CNT, BITC *)
    ; eng_close : 'a (* a packet close in this cycle *)
    ; eng_push : 'a (* the status word into the RX FIFO *)
    ; eng_push_word : 'a [@bits 16]
    ; lrn_slot : 'a (* W6-B2: a learn slot on VP_A with reference cycle this tick (engine learn) *)
    ; lrn_ins : 'a (* the learned level processed at this tick is a data bit: a LEARN insert of lrn_bit *)
    ; lrn_bit : 'a
    }
  [@@deriving hardcaml]
end

(* the closed classes of §6.4.3 / §3.15.4 by register-name suffix (section 18.7); ⑤ and ⑥ are not engine-module
   registers (Cfg_table's cfg_0x.., W6's learn registers) *)
let classes =
  [ ( "B1"
    , [ "nrzi_st"
      ; "stuff_cnt"
      ; "crc_r"
      ; "tx_ph"
      ; "slot_cnt"
      ; "crc_p"
      ; "end_p"
      ; "rxbit"
      ; "txcls"
      ; "sync_z"
      ; "pidreg"
      ; "rx_bits"
      ; "hb"
      ; "crc_bb"
      ; "stf_pend"
      ; "stf_stk"
      ; "acc_l"
      ] )
  ; "1", [ "txhold_valid"; "txhold_value"; "txhold_idle"; "txhold_f" ]
  ; "2", [ "req_crc_init"; "req_be_reset"; "req_pkt_tx_start"; "req_pkt_tx_end"; "req_outcrc" ]
  ; "3", [ "crc_ok"; "stuff_err"; "pkt_eop"; "bare_eop" ]
  ; "4", [ "se0_cnt"; "eopq"; "rx_ph"; "last_jk" ]
  ]
;;

(* the 15 registers of packet mode (section 18.6), absent on a core without packet hardware (18.10.2) *)
let packet_regs =
  [ "pkt_eop"
  ; "bare_eop"
  ; "end_p"
  ; "txcls"
  ; "sync_z"
  ; "pidreg"
  ; "rx_bits"
  ; "hb"
  ; "crc_bb"
  ; "stf_pend"
  ; "stf_stk"
  ; "acc_l"
  ; "se0_cnt"
  ; "eopq"
  ; "rx_ph"
  ]
;;

(* the class of register [name] of core [index], None when the name is in no class *)
let classify ~index name =
  match String.chop_prefix name ~prefix:(Printf.sprintf "core%d_" index) with
  | None -> None
  | Some s ->
    List.find_map classes ~f:(fun (c, l) -> if List.mem l s ~equal:String.equal then Some c else None)
;;

let create ?(variant = Variant.Good) ?(params = Params.w4_w5) ~index scope (i : Signal.t I.t) : Signal.t O.t =
  if index < 0 || index >= Params.n_cores then Stdlib.invalid_arg (Printf.sprintf "Engine.create: index %d" index);
  let is v = Poly.equal variant v in
  let has_pkt = is Variant.Pkt_regs_everywhere || (params.Params.pkt_hw lsr index) land 1 = 1 in
  let ( -- ) = Scope.naming scope in
  let nm s = Printf.sprintf "core%d_%s" index s in
  let named s e =
    let w = wire (width e) -- nm s in
    w <== e;
    w
  in
  let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
  let first_of default rows = List.fold_right rows ~init:default ~f:(fun (c, v) acc -> mux2 c v acc) in
  let shl1 r = concat_msb [ select r 14 0; gnd ]
  and shr1 r = concat_msb [ gnd; select r 15 1 ] in
  (* state: wires now, closed by the named registers at the end *)
  let txv = wire 1
  and txval = wire 1
  and txidle = wire 1
  and txf = wire 1
  and rq_init = wire 1
  and rq_ber = wire 1
  and rq_start = wire 1
  and rq_end = wire 1
  and rq_oc = wire 5
  and crc_ok = wire 1
  and stuff_err = wire 1
  and nrzi = wire 1
  and scnt = wire 4
  and crc_r = wire 16
  and tx_ph = wire 3
  and slot = wire 4
  and crc_p = wire 1
  and rxbit = wire 1
  and last_jk = wire 1 in
  (* the packet registers (step F2) *)
  let pkt_eop = wire 1
  and bare_eop = wire 1
  and end_p = wire 1
  and txcls = wire 2
  and sync_z = wire 2
  and pidreg = wire 8
  and rx_bits = wire 7
  and hb = wire 16
  and crc_bb = wire 1
  and stf_pend = wire 1
  and stf_stk = wire 1
  and acc_l = wire 1
  and se0_cnt = wire 6
  and eopq = wire 1
  and rx_ph = wire 2 in
  let tick = i.tick in
  (* configuration ⑤ as held in this cycle (§6.3) *)
  let tx_en = bit i.be_ctl 0
  and rx_en = bit i.be_ctl 1
  and nrzi_en = bit i.be_ctl 2
  and stuff_en = bit i.be_ctl 3
  and crc_en = bit i.be_ctl 4 in
  let stuff_run = select i.be_fmt 2 0
  and runval = bit i.be_fmt 3
  and insval = bit i.be_fmt 4
  and msb_out = bit i.be_fmt 5
  and crc_w = select i.be_fmt 9 6 in
  let vp_a = select i.be_pins 1 0
  and vp_b = select i.be_pins 3 2
  and diff = bit i.be_pins 4
  and pkt_mode = if has_pkt then bit i.be_pins 5 else gnd in
  let clkrec_en = bit i.nco_ctl 0 in
  let autopull = bit i.shift_ctl 10
  and autopush = bit i.shift_ctl 11
  and nostall = bit i.shift_ctl 12
  and isr_thr = select i.shift_ctl 7 4 in
  let gen = ~:pkt_mode in
  let pkt = pkt_mode in
  (* block sources (§2.4, §5.8) *)
  let outb_blk = autopull &: (i.osr_cnt ==:. 0) &: i.tx_empty &: ~:nostall in
  let isr_thr5 = mux2 (isr_thr ==:. 0) (of_int ~width:5 16) (uresize isr_thr 5) in
  let isr_trig = (i.isr_cnt <:. 16) &: (i.isr_cnt +:. 1 ==: isr_thr5) in
  let inb_blk = autopush &: isr_trig &: i.rx_full &: ~:nostall in
  (* the retiring instruction (not killed by the per-core RESET OP): CTL (§4.17), OUTCRC (§4.18) *)
  let fx = i.retire &: ~:(i.op_reset) in
  let ctl_row = E.row ~tw:Params.tw "CTL"
  and oc_row = E.row ~tw:Params.tw "OUTCRC" in
  let ctl = fx &: G.fixed ctl_row i.dout in
  let ctl_bank = G.field ctl_row 'b' i.dout
  and ctl_s = G.field ctl_row 's' i.dout in
  let bank0 k = ctl &: ~:ctl_bank &: bit ctl_s k
  and bank1 k = ctl &: ctl_bank &: bit ctl_s k in
  let clr_pkt = bank0 4 in
  let outcrc = fx &: G.fixed oc_row i.dout in
  let oc_n1 = G.field oc_row 'n' i.dout in
  (* mark F (§6.5.1): OUTCRC with PKT_MODE = 0, PKT_TX_END with PKT_MODE = 1, as held in the retire cycle *)
  let mark = (outcrc &: gen) |: (bank1 3 &: pkt) in
  (* VIS and the vpin latches of VP_A, VP_B (§6.10) *)
  let pick v s = Mux_tree.mux v (bits_lsb s) in
  let va = pick vp_a i.vis
  and vb = pick vp_b i.vis
  and vbp = pick vp_b i.vis_prev in
  let jst = ~:va &: vb
  and kst = va &: ~:vb
  and se0 = ~:va &: ~:vb in
  let oa = pick vp_a i.vout
  and ob = pick vp_b i.vout in
  (* the packet line monitor (④, per cycle; section 18.10.3, §6.13.2, §6.13.7, RD-88, RD-89 (1)) *)
  let running = if is Variant.Monitor_runs_halted then vdd else ~:(i.halted) in
  let tx_idle_ph = tx_ph ==:. 0 in
  let s0_term = if is Variant.Mask_no_s0 then gnd else i.tick_u &: rq_start &: tx_en &: tx_idle_ph in
  let masked = named "eng_masked" (pkt &: (~:tx_idle_ph |: s0_term)) in
  let mon_on = running &: pkt &: rx_en &: ~:masked in
  let se0_min = select i.pkt_cfg 5 0 in
  let se0_min1 = uresize (mux2 (se0_min ==:. 0) (of_int ~width:6 1) se0_min) 7 in
  let qual =
    if is Variant.Se0_qual_late then uresize se0_cnt 7 >=: se0_min1 else uresize se0_cnt 7 +:. 1 >=: se0_min1
  in
  let e = named "eng_mon_e" (mon_on &: eopq &: ~:se0) in
  let close = e &: (rx_ph <>:. 0) in
  let bare = e &: (rx_ph ==:. 0) &: jst in
  let se0_cnt_next =
    first_of
      se0_cnt
      [ i.op_reset, zero 6
      ; mon_on &: se0, mux2 (se0_cnt ==:. 63) se0_cnt (se0_cnt +:. 1)
      ; running, zero 6
      ]
  in
  let eopq_next =
    first_of
      eopq
      ([ i.op_reset, gnd; mon_on &: se0, eopq |: qual ]
       @ (if is Variant.Eopq_kept_invalid then [ mon_on &: ~:jst, eopq ] else [])
       @ [ running, gnd ])
  in
  (* step 2 (§6.4.2): the requests held in this cycle; [req_view q set] is what the tick applies *)
  let req_view q set = if is Variant.Req_same_tick then q |: set else q in
  let p_init = req_view rq_init (bank1 0)
  and p_ber = req_view rq_ber (bank1 1) in
  let oc_pend = msb rq_oc in
  let oc_handled = if is Variant.Outcrc_in_crc_phase then vdd else tx_ph ==:. 0 in
  let oc_latch = oc_pend &: oc_handled &: gen in
  (* PKT_TX_START applied (TX_EN, TX_PH = IDLE, PKT_MODE) and PKT_TX_END latched (TX_PH = DATA) (§6.12.1) *)
  let start = pkt &: rq_start &: tx_en &: tx_idle_ph in
  let end_ok = pkt &: rq_end &: (tx_ph ==:. 2) in
  (* direction of the tick (§6.2.3): generic by TX_EN/RX_EN; packet: transmit from s0 to the release slot *)
  let transmit = named "eng_transmit" (gen &: tx_en) in
  let receive = named "eng_receive" (gen &: ~:tx_en &: rx_en) in
  let ptx = named "eng_ptx" (pkt &: (~:tx_idle_ph |: start)) in
  let prx = named "eng_prx" (pkt &: ~:ptx &: rx_en) in
  (* BE_RESET (§6.5.5, RD-33): the line level, transmit derivation from the latches held in this cycle, receive
     derivation from this cycle's sample; pair: K -> 1, J, SE0, SE1 -> 0; the receive derivation for a receive slot *)
  let tx_level = mux2 diff (oa &: ~:ob) oa in
  let rx_level = mux2 diff kst vb in
  let be_level =
    if is Variant.Be_reset_rx_from_latch
    then tx_level
    else mux2 ((gen &: ~:tx_en &: rx_en) |: prx) rx_level tx_level
  in
  let nrzi1 = mux2 p_ber be_level nrzi in
  let scnt1 = mux2 p_ber (zero 4) scnt in
  let crc_p1 = oc_latch |: (crc_p &: ~:p_ber) in
  let tx_ph1 = mux2 (p_ber &: (tx_ph ==:. 3)) (zero 3) tx_ph in
  let slot1 = mux2 oc_latch (select rq_oc 3 0) slot in
  (* PKT_TX_START after BE_RESET and CRC_INIT: NRZI_ST <- J, STUFF_CNT <- 0, SYNC, SLOT_CNT <- 7 *)
  let nrzi2 = mux2 start gnd nrzi1 in
  let scnt2 = mux2 start (zero 4) scnt1 in
  let tx_ph2 = mux2 start (of_int ~width:3 1) tx_ph1 in
  let slot2 = mux2 start (of_int ~width:4 7) slot1 in
  let end_p1 = end_p |: end_ok in
  (* CRC (§6.9.1): W = CRC_W + 1, mask = 2^W - 1 *)
  let mask = Mux_tree.mux crc_w (List.init 16 ~f:(fun k -> of_int ~width:16 ((1 lsl (k + 1)) - 1))) in
  let top r = Mux_tree.mux crc_w (bits_lsb r) in
  let shl r = if is Variant.Crc_no_mask then shl1 r else shl1 r &: mask in
  let crc_step r b =
    let fb = top r ^: b in
    shl r ^: mux2 fb (i.crc_poly &: mask) (zero 16)
  in
  let crc1 = mux2 p_init (i.crc_init &: mask) crc_r in
  (* step 3, generic transmit: the slot decision (§6.5.2, rows 1-6; generic mode reads only TX_PH = 3, RD-34) *)
  let n_run = if is Variant.Stuff_off_by_one then uresize stuff_run 4 else uresize stuff_run 4 +:. 1 in
  let stuff_due = stuff_en &: (scnt1 ==: n_run) in
  let sat_inc c = mux2 (c ==:. 15) c (c +:. 1) in
  let count b = mux2 (b ==: runval) (sat_inc scnt1) (zero 4) in
  (* W6-B2 engine learn (L7658-L7670): el = engine learn in this cycle; lrx = a valid learned level to process (at a
     tick, never read off a tick except through engine_owned's slot type). The receive side first: d, destuffing,
     STUFF_CNT, CRC_R, NRZI_ST from the learned level ls with the step-2 values; the transmit decision then reads
     STUFF_CNT as updated (scnt_a). Not gated by tick, so that engine_owned stays tick-free *)
  let el = i.lrn_on in
  let lrx = el &: i.lrn_valid in
  let ls = i.lrn_lvl in
  let ld = mux2 nrzi_en ~:(ls ^: nrzi1) ls in
  let l_stuff = stuff_due in
  let l_data = ~:l_stuff in
  let scnt_l = mux2 l_stuff (zero 4) (mux2 stuff_en (count ld) scnt1) in
  let scnt_a = mux2 lrx scnt_l scnt1 in
  let in_crc = tx_ph1 ==:. 3 in
  let row1 = if is Variant.Learn_tx_first then stuff_due else stuff_en &: (scnt_a ==: n_run) in
  let row2 = ~:row1 &: in_crc in
  let free = ~:row1 &: ~:in_crc in
  let vf = txv &: txf in
  let row4 = free &: ~:vf &: crc_p1 in
  let data = free &: txv &: (txf |: ~:crc_p1) in
  let crc_slot = row2 |: row4 in
  (* the CRC slot: the first one XORs CRC_XOROUT in before the bit is taken (§6.5.4) *)
  let crc_src =
    if is Variant.Xorout_every_slot
    then (crc1 ^: i.crc_xorout) &: mask
    else mux2 row4 ((crc1 ^: i.crc_xorout) &: mask) crc1
  in
  let crc_bit = mux2 msb_out (top crc_src) (bit crc_src 0) in
  let crc_shifted = mux2 msb_out (shl crc_src) (shr1 crc_src &: mask) in
  let phase_end = slot1 ==:. 0 in
  (* the bit of the slot and the emitted level (§6.7, §6.5.3) *)
  let tx_bit = mux2 row1 insval (mux2 crc_slot crc_bit txval) in
  let idle = data &: txidle in
  let nrzi_level =
    if is Variant.Nrzi_inverted then mux2 tx_bit ~:nrzi1 nrzi1 else mux2 tx_bit nrzi1 ~:nrzi1
  in
  let coded = mux2 nrzi_en nrzi_level tx_bit in
  (* the idle slot (§6.5.3): pair J; single-ended SHIFT_CTL.TX_IDLE as held in this cycle, not TXHOLD.value (R-F1 as
     revised in the V2 fix round, section 18.9) *)
  let idle_lvl = if is Variant.Idle_from_txhold then txval else bit i.shift_ctl 13 in
  let tx_lvl = named "eng_level" (mux2 idle (mux2 diff gnd idle_lvl) coded) in
  let emits = row1 |: crc_slot |: data in
  let tx_data_bit = data &: ~:txidle in
  (* step 3, packet transmit (section 18.10.5): N = 6, run value 1, inserted 0, NRZI *)
  let ph k = tx_ph2 ==:. k in
  let p_sync = ph 1
  and p_data = ph 2
  and p_eop = ph 4
  and p_abort = ph 5
  and p_rel = ph 6
  and p_pcrc = ph 7 in
  let eop_first = if is Variant.No_stuff_before_eop then gnd else p_eop &: (slot2 ==:. 2) in
  let prow1 = (p_sync |: p_data |: p_pcrc |: eop_first) &: (scnt2 ==:. 6) in
  let prow2 = ~:prow1 &: (p_sync |: p_eop |: p_abort |: p_rel |: p_pcrc) in
  let pdat = ~:prow1 &: p_data in
  let prow4 = pdat &: ~:(txv &: txf) &: end_p1 in
  let p_bit_slot = pdat &: txv &: (txf |: ~:end_p1) in
  let pdata = p_bit_slot &: ~:txidle in
  let pabort = (p_bit_slot &: txidle) |: (pdat &: ~:txv &: ~:end_p1) in
  (* the class of the PID sent (TXCLS[0] the first bit): token 01, data 11; W 5 or 16 *)
  let tx_token = txcls ==:. 1
  and tx_dat = txcls ==:. 3 in
  let pmask w16 = mux2 w16 (of_int ~width:16 0xFFFF) (of_int ~width:16 0x1F) in
  let ptop r w16 = mux2 w16 (bit r 15) (bit r 4) in
  let pid_done = slot2 ==:. 8 in
  let to_pcrc = pid_done &: (tx_token |: tx_dat) in
  let tmask = pmask tx_dat in
  (* the PCRC slot (RD-87): the first one (row 4) inverts CRC_R first; then emit bit W-1 and shift *)
  let pcrc_src =
    mux2 prow4 (if is Variant.Pcrc_not_inverted then crc1 &: tmask else (crc1 ^: tmask) &: tmask) crc1
  in
  let pcrc_slot = (prow2 &: p_pcrc) |: (prow4 &: to_pcrc) in
  let p_sync_slot = prow2 &: p_sync in
  let pbit = first_of txval [ prow1, gnd; p_sync_slot, slot2 ==:. 0; pcrc_slot, ptop pcrc_src tx_dat ] in
  let pcrc_shift = shl1 pcrc_src &: tmask in
  let p_coded = prow1 |: p_sync_slot |: pcrc_slot |: pdata in
  let plevel = mux2 pbit nrzi2 ~:nrzi2 in
  let p_eop_slot = (prow2 &: p_eop) |: (prow4 &: ~:to_pcrc) in
  let p_eop_j = prow2 &: p_eop &: (slot2 ==:. 0) in
  let p_abort_slot = (prow2 &: p_abort) |: pabort in
  let p_rel_slot = prow2 &: p_rel in
  let p_end = prow2 &: (slot2 ==:. 0) in
  let p_lvl = mux2 p_abort_slot nrzi2 plevel in
  (* step 3, receive (§6.6): sample, NRZI decode, destuff *)
  let nobit = diff &: ~:(jst |: kst) in
  let s = rx_level in
  let d = mux2 nrzi_en ~:(s ^: nrzi1) s in
  let rx_stuff = ~:nobit &: stuff_due in
  let rx_data = ~:nobit &: ~:rx_stuff in
  (* step 3, packet receive (section 18.10.6) *)
  let nobit_p = nobit |: e in
  let dp = ~:(s ^: nrzi1) in
  let hunt = rx_ph ==:. 0
  and in_pid = rx_ph ==:. 1
  and in_pay = rx_ph ==:. 2 in
  let prx_stuff = ~:nobit_p &: ~:hunt &: (scnt1 ==:. 6) in
  let prx_data = ~:nobit_p &: ~:prx_stuff in
  let sync_det = prx_data &: hunt &: dp &: (sync_z >=:. if is Variant.Sync_two_zeros then 2 else 3) in
  let bitn = select rx_bits 2 0
  and bytes = select rx_bits 6 3 in
  let pid8 = prx_data &: in_pid &: (bitn ==:. 7) in
  let pid_shift =
    if is Variant.Pid_msb_first then concat_msb [ select pidreg 6 0; dp ] else concat_msb [ dp; select pidreg 7 1 ]
  in
  let c_new = select pid_shift 1 0 in
  let cn_token = c_new ==:. 1
  and cn_data = c_new ==:. 3 in
  let rx_accept = bit i.pkt_ctl 0 in
  let pid_clr = pid8 &: (cn_token |: (cn_data &: rx_accept)) in
  let rcls = select pidreg 1 0 in
  let rx_token = rcls ==:. 1
  and rx_dat = rcls ==:. 3 in
  let pay = prx_data &: in_pay in
  let byte_done = pay &: (bitn ==:. 7) in
  let bytes_inc = mux2 (bytes ==:. 15) bytes (bytes +:. 1) in
  let rx_bits_step = concat_msb [ mux2 byte_done bytes_inc bytes; bitn +:. 1 ] in
  let stk_after = stf_stk |: (byte_done &: stf_pend) in
  let stk_view = if is Variant.Stf_stk_new then stk_after else stf_stk in
  let tok_idx = (bytes ==:. 0) |: ((bytes ==:. 1) &: (bitn <:. if is Variant.Token_12_bits then 4 else 3)) in
  let ins_tok = pay &: rx_token &: tok_idx &: ~:stk_view in
  let hb_on = pay &: rx_dat &: acc_l in
  let ins_dat =
    if is Variant.No_holdback then hb_on &: ~:stk_view else hb_on &: ~:stk_view &: (bytes >=:. 2)
  in
  let ins_bit = mux2 ins_tok dp (if is Variant.No_holdback then dp else bit hb 0) in
  (* the class CRC step, one instance for both directions (§6.12.2, §6.13.4): CRC5 0x05 / CRC16 0x8005 *)
  let cls_dat = mux2 ptx tx_dat rx_dat in
  let cls_bit = mux2 ptx txval dp in
  let pcrc_step =
    (shl1 crc1 &: pmask cls_dat)
    ^: mux2 (ptop crc1 cls_dat ^: cls_bit) (mux2 cls_dat (of_int ~width:16 0x8005) (of_int ~width:16 0x05)) (zero 16)
  in
  let resid = mux2 rx_dat (of_int ~width:16 0x800D) (of_int ~width:16 0x000C) in
  (* the close (section 18.10.6, §6.13.5) with the values held in e *)
  let pid_ok = select pidreg 3 0 ==: ~:(select pidreg 7 4) in
  let crc_view = if is Variant.Verdict_crc_now then crc_r ==: resid else crc_bb in
  let verdict =
    in_pay
    &: pid_ok
    &: ~:stf_stk
    &: jst
    &: ((rx_token &: (bytes ==:. 2) &: crc_view)
        |: (rx_dat &: (bytes >=:. 2) &: (bytes <=:. 10) &: crc_view)
        |: (~:rx_token &: ~:rx_dat &: (bytes ==:. 0)))
  in
  let status = close &: in_pay &: rx_dat &: acc_l in
  let t5 = uresize bitn 5 in
  let cnt_d = mux2 (i.isr_cnt >=: t5) (i.isr_cnt -: t5) (zero 5) in
  let keep8 =
    Mux_tree.mux cnt_d (List.init 32 ~f:(fun k -> of_int ~width:8 (if k >= 8 then 0xFF else (1 lsl k) - 1)))
  in
  let isr_lo = select i.isr 7 0 in
  let low = if is Variant.Dribble_kept then isr_lo else isr_lo &: keep8 in
  let n4 = mux2 (bytes >=:. 2) (bytes -:. 2) (zero 4) in
  let low_on = if is Variant.Status_byte_even then verdict else verdict &: bit n4 0 in
  let status_word = concat_msb [ stf_stk; verdict; select pidreg 3 2; n4; mux2 low_on low (zero 8) ] in
  (* the tick update *)
  let ttx = tick &: transmit
  and trx = tick &: receive
  and tptx = tick &: ptx
  and tprx = tick &: prx in
  (* engine learn at a tick: the receive side's values replace the transmit side's (L7655-L7657) *)
  let tel = tick &: el in
  let crc_l = mux2 (l_data &: crc_en) (crc_step crc1 ld) crc1 in
  let crc_a = mux2 lrx crc_l crc1
  and nrzi_a = mux2 lrx ls nrzi1 in
  let lrx_rx = (if is Variant.Learn_ignores_off then i.lrn_valid else lrx) &: if is Variant.Learn_rx_en then rx_en else vdd in
  let l_ins = tick &: lrx_rx &: l_data &: ~:(i.op_reset) in
  let pcount b = mux2 b (sat_inc scnt2) (zero 4) in
  let tx_counted = (crc_slot |: tx_data_bit) &: stuff_en in
  let scnt_tick =
    first_of
      scnt2
      [ tel, scnt_a
      ; ttx &: row1, zero 4
      ; ttx &: tx_counted, count tx_bit
      ; trx &: rx_stuff, zero 4
      ; trx &: rx_data &: stuff_en, count d
      ; tptx &: prow1, zero 4
      ; tptx &: (p_sync_slot |: pcrc_slot |: pdata), pcount pbit
      ; tprx &: prx_stuff, zero 4
      ; tprx &: sync_det, of_int ~width:4 1
      ; tprx &: prx_data &: ~:hunt, pcount dp
      ]
  and crc_tick =
    first_of
      crc1
      [ tel, crc_a
      ; ttx &: crc_slot, crc_shifted
      ; ttx &: tx_data_bit &: crc_en, crc_step crc1 txval
      ; trx &: rx_data &: crc_en, crc_step crc1 d
      ; tptx &: pcrc_slot, pcrc_shift
      ; tptx &: pdata &: (slot2 ==:. 7) &: (tx_token |: tx_dat), tmask
      ; tptx &: pdata &: pid_done &: (tx_token |: tx_dat), pcrc_step
      ; tprx &: pid8 &: (cn_token |: cn_data), pmask cn_data
      ; tprx &: pay &: (rx_token |: rx_dat), pcrc_step
      ]
  and nrzi_tick =
    first_of
      nrzi2
      ([ tel, nrzi_a
       ; ttx &: emits, tx_lvl
       ; trx &: ~:nobit, (if is Variant.Rx_no_nrzi_update then nrzi1 else s)
       ; tptx &: p_coded, plevel
       ; tprx &: ~:nobit_p, s
       ]
       @ if is Variant.Eop_writes_nrzi then [ tptx &: p_eop_slot, gnd ] else [])
  and tx_ph_tick =
    first_of
      tx_ph2
      [ ttx &: crc_slot &: phase_end, zero 3
      ; ttx &: crc_slot, of_int ~width:3 3
      ; tptx &: p_rel_slot, zero 3
      ; tptx &: p_end &: p_sync, of_int ~width:3 2
      ; tptx &: p_end &: (p_pcrc |: p_abort), of_int ~width:3 4
      ; tptx &: p_end &: p_eop, of_int ~width:3 6
      ; tptx &: prow4, mux2 to_pcrc (of_int ~width:3 7) (of_int ~width:3 4)
      ; tptx &: pabort, of_int ~width:3 5
      ]
  and slot_tick =
    first_of
      slot2
      [ ttx &: crc_slot &: phase_end, zero 4
      ; ttx &: crc_slot, slot1 -:. 1
      ; tptx &: p_rel_slot, zero 4
      ; tptx &: p_end, mux2 (p_pcrc |: p_abort) (of_int ~width:4 2) (zero 4)
      ; tptx &: prow2, slot2 -:. 1
      ; tptx &: prow4, mux2 to_pcrc (mux2 tx_dat (of_int ~width:4 14) (of_int ~width:4 3)) (of_int ~width:4 1)
      ; tptx &: pabort, of_int ~width:4 5
      ; tptx &: pdata &: ~:pid_done, slot2 +:. 1
      ]
  and crc_p_tick = mux2 (ttx &: row4) gnd crc_p1
  and end_p_tick =
    mux2 (tptx &: (prow4 |: if is Variant.Abort_keeps_end_p then gnd else pabort)) gnd end_p1
  and txcls_tick =
    first_of
      txcls
      [ tptx &: pdata &: (slot2 ==:. 0), concat_msb [ bit txcls 1; txval ]
      ; tptx &: pdata &: (slot2 ==:. 1), concat_msb [ txval; bit txcls 0 ]
      ]
  and sync_z_tick =
    first_of
      sync_z
      [ (if is Variant.Start_keeps_rx then gnd else start), zero 2
      ; tprx &: prx_data &: hunt &: dp, zero 2
      ; tprx &: prx_data &: hunt, mux2 (sync_z ==:. 3) sync_z (sync_z +:. 1)
      ]
  and pidreg_tick =
    first_of pidreg [ tprx &: sync_det, zero 8; tprx &: prx_data &: in_pid, pid_shift ]
  and rx_bits_tick =
    first_of
      rx_bits
      [ tprx &: (sync_det |: pid8), zero 7
      ; tprx &: prx_data &: in_pid, concat_msb [ bytes; bitn +:. 1 ]
      ; tprx &: pay, rx_bits_step
      ]
  and hb_tick = mux2 (tprx &: hb_on) (concat_msb [ dp; select hb 15 1 ]) hb
  and crc_bb_tick = mux2 (tprx &: byte_done) ((rx_token |: rx_dat) &: (pcrc_step ==: resid)) crc_bb
  and stf_pend_tick =
    first_of
      stf_pend
      [ tprx &: sync_det, gnd; tprx &: prx_stuff &: dp, vdd; tprx &: (pid8 |: byte_done), gnd ]
  and stf_stk_tick =
    first_of stf_stk [ tprx &: sync_det, gnd; tprx &: (pid8 |: byte_done), stf_stk |: stf_pend ]
  and acc_l_tick = mux2 (tprx &: pid8 &: cn_data) rx_accept acc_l in
  let b1 cur next = mux2 i.op_reset (zero (width cur)) (mux2 tick next cur) in
  let rx_upd = if is Variant.B1_off_tick then receive &: rx_data else trx &: rx_data in
  let rxbit_next =
    mux2 i.op_reset gnd (mux2 rx_upd d (mux2 (tprx &: prx_data) dp (mux2 l_ins ld rxbit)))
  in
  (* ③ (§6.9.2, §6.8, §6.13.8): an event beats a clear (CLR_PKT retiring in the same cycle; packet: SYNC detection
     and PKT_TX_START applied) *)
  let crc_event =
    (* a CRC_INIT application recomputes CRC_OK in generic mode only (§6.5.5, §6.9.2 packet row) *)
    (tick &: p_init &: (if is Variant.Crc_init_ok_pkt then vdd else gen))
    |: (ttx &: tx_data_bit &: crc_en &: ~:el)
    |: (trx &: rx_data &: crc_en)
    |: (tick &: lrx &: l_data &: crc_en)
    |: (if is Variant.Crc_ok_on_shift then ttx &: crc_slot else gnd)
  in
  (* the value CRC_OK compares (§6.9.2 L5088, rows 159 and 346; W7-R1, hw/README.md section 24): CRC_R after the
     tick's last CRC_OK event, i.e. after the data step of step 3 when there is one, else after CRC_INIT of step 2
     (crc1); the XOROUT step and the shift of a transmit CRC slot (§6.5.4) are not CRC_OK events. Engine learn keeps
     crc_tick (= crc_a: the receive side's value, RD-121) *)
  let crc_ok_src =
    if is Variant.Crc_ok_after_slot || is Variant.Crc_ok_on_shift
    then crc_tick
    else mux2 (ttx &: crc_slot &: ~:el) crc1 crc_tick
  in
  let crc_cmp = (crc_ok_src &: mask) ==: (i.crc_resid &: mask) in
  let pclr = clr_pkt |: (tick &: start) |: (tprx &: sync_det) in
  let crc_ok_next = first_of crc_ok [ i.op_reset, gnd; crc_event, crc_cmp; close, verdict; pclr, gnd ] in
  let stuff_event = (trx &: rx_stuff &: (d ^: insval)) |: (tick &: lrx &: l_stuff &: (ld ^: insval)) in
  let stuff_err_next = first_of stuff_err [ i.op_reset, gnd; stuff_event, vdd; close, stf_stk; pclr, gnd ] in
  let pkt_eop_next = first_of pkt_eop [ i.op_reset, gnd; close, vdd; pclr, gnd ] in
  let bare_eop_next = first_of bare_eop [ i.op_reset, gnd; bare, vdd; pclr, gnd ] in
  (* ④ RX_PH: the close (per cycle), PKT_TX_START applied, SYNC detection, the 8th PID bit (ticks) *)
  let rx_ph_next =
    first_of
      rx_ph
      [ i.op_reset, zero 2
      ; close, zero 2
      ; (if is Variant.Start_keeps_rx then gnd else tick &: start), zero 2
      ; tprx &: sync_det, of_int ~width:2 1
      ; tprx &: pid8, of_int ~width:2 2
      ]
  in
  (* ② (§3.9.4, RD-15): set from the next cycle, applied and cleared at the next tick event *)
  let req q set =
    let keep = if is Variant.Req_same_tick then (q |: set) &: ~:tick else set |: (q &: ~:tick) in
    mux2 i.op_reset gnd keep
  in
  let oc_next =
    mux2
      i.op_reset
      (zero 5)
      (mux2 outcrc (vdd @: oc_n1) (mux2 (oc_pend &: tick &: oc_handled) (zero 5) rq_oc))
  in
  (* ① TXHOLD (§6.5.1, §6.12.5, RD-86): consumption clears only valid; in packet mode every tick that is not a transmit
     slot discards it *)
  let p_discard = if is Variant.Idle_keeps_txhold then gnd else tick &: pkt &: ~:ptx in
  let consumed =
    (ttx &: if is Variant.Crc_start_consumes then data |: row4 else data) |: (tptx &: (pdata |: pabort)) |: p_discard
  in
  let still = txv &: ~:consumed in
  let txv_next = mux2 i.op_reset gnd (mux2 i.txh_wr vdd still) in
  let txval_next = mux2 i.op_reset gnd (mux2 (i.txh_wr &: ~:(i.txh_lrn)) i.txh_bit txval) in
  let txidle_next = mux2 i.op_reset gnd (mux2 i.txh_wr i.txh_idle txidle) in
  let txf_next =
    mux2
      i.op_reset
      gnd
      (mux2 i.txh_wr (if is Variant.F_not_kept then gnd else txf &: still) (mux2 (mark &: still) vdd txf))
  in
  (* ④ LAST_JK (§6.11): every running cycle, both modes, whatever DIFF *)
  let to_j = if is Variant.Last_jk_se0 then jst |: se0 else jst in
  let last_jk_next =
    mux2 i.op_reset gnd (mux2 i.halted last_jk (mux2 to_j gnd (mux2 kst vdd last_jk)))
  in
  (* step 4: the engine's write of the vpin latches (§6.10.3; generic mode writes only out; packet mode also oe, at s0
     and at the release slot, and SE0 in the EOP) *)
  let onehot v = Mux_tree.mux v (List.init 4 ~f:(fun k -> of_int ~width:4 (1 lsl k))) in
  let oh_a = onehot vp_a
  and oh_b = onehot vp_b in
  let we =
    (ttx &: emits &: if is Variant.Learn_writes_latch then vdd else ~:el)
    |: (tptx &: (p_coded |: p_abort_slot |: p_eop_slot))
  in
  let both = oh_a |: mux2 diff oh_b (zero 4) in
  let out_we = mux2 we both (zero 4) in
  let a_val = mux2 pkt (mux2 p_eop_slot gnd p_lvl) tx_lvl
  and b_val = mux2 pkt (mux2 p_eop_slot p_eop_j ~:p_lvl) ~:tx_lvl in
  let rep4 x = concat_msb (List.init 4 ~f:(fun _ -> x)) in
  let b_side =
    if is Variant.Pair_vp_a_wins then mux2 diff (oh_b &: ~:oh_a) (zero 4) else mux2 diff oh_b (zero 4)
  in
  let out_val = (rep4 a_val &: ~:b_side) |: (rep4 b_val &: b_side) in
  let oe_set = tick &: start
  and oe_clr = tptx &: p_rel_slot in
  let oe_we = mux2 (oe_set |: oe_clr) both (zero 4) in
  let oe_val = mux2 oe_set (ones 4) (zero 4) in
  (* clock recovery (§6.11, RD-31, RD-32): generic with CLKREC_EN and the receive direction; packet forced on while
     RX_EN and not masked *)
  let trigger = mux2 diff ((jst |: kst) &: (kst ^: last_jk)) (vb ^: vbp) in
  let rx_dir = if is Variant.Rephase_while_tx then rx_en else ~:tx_en &: rx_en in
  let pclk_en = if is Variant.Pclk_needs_clkrec_en then clkrec_en else vdd in
  let rephase = (gen &: clkrec_en &: rx_dir &: trigger) |: (pkt &: rx_en &: ~:masked &: pclk_en &: trigger) in
  let rephase =
    if is Variant.Extra_reg
    then (
      let spare = reg spec tick -- nm "eng_spare" in
      rephase |: Signal.Unoptimized.( &: ) spare gnd)
    else rephase
  in
  (* engine-owned slots (§6.4.1), from the state of this cycle, never from tick *)
  let owned_tx = row1 |: crc_slot |: (if is Variant.Owned_data_slot then data else gnd) in
  let p_owned_tx = prow1 |: prow2 |: prow4 |: if is Variant.Abort_delivered then gnd else pabort in
  let engine_owned =
    (transmit &: owned_tx)
    |: (receive &: (nobit |: rx_stuff))
    |: (ptx &: p_owned_tx)
    |: (prx &: (nobit_p |: prx_stuff))
  in
  (* registers *)
  let close_reg s name next = s <== reg spec next -- nm name in
  close_reg txv "txhold_valid" txv_next;
  close_reg txval "txhold_value" txval_next;
  close_reg txidle "txhold_idle" txidle_next;
  close_reg txf "txhold_f" txf_next;
  close_reg rq_init "req_crc_init" (req rq_init (bank1 0));
  close_reg rq_ber "req_be_reset" (req rq_ber (bank1 1));
  close_reg rq_start "req_pkt_tx_start" (req rq_start (bank1 2));
  close_reg rq_end "req_pkt_tx_end" (req rq_end (bank1 3));
  close_reg rq_oc "req_outcrc" oc_next;
  close_reg crc_ok "crc_ok" crc_ok_next;
  close_reg stuff_err "stuff_err" stuff_err_next;
  close_reg nrzi "nrzi_st" (b1 nrzi nrzi_tick);
  close_reg scnt "stuff_cnt" (b1 scnt scnt_tick);
  close_reg crc_r "crc_r" (b1 crc_r crc_tick);
  close_reg tx_ph "tx_ph" (b1 tx_ph tx_ph_tick);
  close_reg slot "slot_cnt" (b1 slot slot_tick);
  close_reg crc_p "crc_p" (b1 crc_p crc_p_tick);
  close_reg rxbit "rxbit" rxbit_next;
  close_reg last_jk "last_jk" last_jk_next;
  (* the packet registers: built only with packet hardware (18.10.2) *)
  let pclose s name next = if has_pkt then s <== reg spec next -- nm name else s <== zero (width s) in
  pclose pkt_eop "pkt_eop" pkt_eop_next;
  pclose bare_eop "bare_eop" bare_eop_next;
  pclose end_p "end_p" (b1 end_p end_p_tick);
  pclose txcls "txcls" (b1 txcls txcls_tick);
  pclose sync_z "sync_z" (b1 sync_z sync_z_tick);
  pclose pidreg "pidreg" (b1 pidreg pidreg_tick);
  pclose rx_bits "rx_bits" (b1 rx_bits rx_bits_tick);
  pclose hb "hb" (b1 hb hb_tick);
  pclose crc_bb "crc_bb" (b1 crc_bb crc_bb_tick);
  pclose stf_pend "stf_pend" (b1 stf_pend stf_pend_tick);
  pclose stf_stk "stf_stk" (b1 stf_stk stf_stk_tick);
  pclose acc_l "acc_l" (b1 acc_l acc_l_tick);
  pclose se0_cnt "se0_cnt" se0_cnt_next;
  pclose eopq "eopq" eopq_next;
  pclose rx_ph "rx_ph" rx_ph_next;
  (* without packet hardware the packet requests are read only by this sink, an unfoldable 0 (Tie, the pattern of
     hw/README.md section 4), so that their registers (MAPPING items REQ.PKT_TX_START, REQ.PKT_TX_END) stay *)
  let pkteop =
    if has_pkt then pkt_eop else Tie.tie0 scope ~name:(nm "eng_pkt") ~sink_from:[ rq_start; rq_end ]
  in
  { O.outb_blk
  ; inb_blk
  ; crcok = crc_ok
  ; stufferr = stuff_err
  ; pkteop
  ; bareeop = bare_eop
  ; pidreg
  ; rxbit
  ; out_we
  ; out_val
  ; oe_we
  ; oe_val
  ; rephase
  ; engine_owned
  ; flag_set = concat_msb [ gnd; tptx &: pabort ]
  ; flag_clr = concat_msb [ bank0 1; bank0 0 ]
  ; eng_ins = tprx &: (ins_tok |: ins_dat)
  ; eng_ins_bit = ins_bit
  ; eng_clr = (tprx &: pid_clr) |: status
  ; eng_close = close
  ; eng_push = status
  ; eng_push_word = status_word
  ; lrn_slot = tick &: el &: ~:(i.op_reset) &: (row1 |: crc_slot |: tx_data_bit)
  ; lrn_ins = l_ins
  ; lrn_bit = ld
  }
;;

(* the configuration fields of I, given to the standalone circuit as 16-bit ports (the logical words that
   test/rtl/test_engine.ml and test_crc_ok.ml drive); the engine reads their stored bits (W7-R4) *)
let cfg_ports =
  [ "shift_ctl"; "be_ctl"; "be_fmt"; "be_pins"; "nco_ctl"; "crc_poly"; "crc_init"; "crc_xorout"; "crc_resid"; "pkt_ctl"
  ; "pkt_cfg" ]
;;

(* the engine alone, flattened, every I field an input port (the configuration fields 16 bits wide, cfg_ports) and
   every O field an output port (test/rtl/test_engine.ml) *)
let circuit ?variant ?params ~index () =
  let scope = Scope.create ~flatten_design:true () in
  let i =
    I.map2 I.port_names I.port_widths ~f:(fun n w ->
      if List.mem cfg_ports n ~equal:String.equal then sel_bottom (Signal.input n 16) w else Signal.input n w)
  in
  let o = create ?variant ?params ~index scope i in
  Circuit.create_exn ~name:"protoemu_engine" (O.to_list (O.map2 O.port_names o ~f:Signal.output))
;;
