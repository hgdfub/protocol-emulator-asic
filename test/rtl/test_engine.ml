(* W4-F steps F1 and F2: V1 Cyclesim tests of the bit engine hw/rtl/engine.ml, generic mode (hw/README.md section
   18.8) and, since step F2, USB packet mode (section 18.10.9), written from the contracts of sections 18.4-18.7 and
   18.10 and docs/specs/isa.md at tag s13-w4a: chapter 6 (§6.2.3, §6.4, §6.5.1-6.5.5, §6.6, §6.7, §6.9.1-6.9.4,
   §6.10, §6.11, §6.12, §6.13, §6.18.1), §2.7, §3.9.2-3.9.4, §3.15.4, §4.17, §4.18; rd RD-15, RD-31, RD-32, RD-33,
   RD-34, RD-84, RD-85, RD-86, RD-87, RD-88, RD-89 and the readings R-F1..R-F5 (18.9) and R-F8..R-F14 (18.10.10).

   Groups tx stuff crc req rx clkrec owned b1 ptx abort mon prx close mask random: Engine.circuit alone (index 0),
   every Engine.I field a port, against [eref], a per-cycle transcription of sections 18.5 and 18.10.3-18.10.6 written
   here; in every cycle every output (out_val, oe_val, eng_ins_bit, eng_push_word where their strobes are 1) and,
   after the edge, every register by its MAPPING name are compared, and every B1 register of the circuit must keep its
   value in a cycle without tick and op_reset. Each group adds directed checks with literal values (the USB vectors of
   §6.9.3, the parity of §6.9.4, the handshake reply of checklist 04s 13.3, the close table of §6.13.5). The retiring
   word is decoded by the fixed bits of the §5.2 rows (CTL 11010001b00sssss, OUTCRC 110100100000nnnn), as the core
   only retires legal words. Every loop runs a fixed number of cycles; every wait has a bound and fails at it.
   Group pkthw: the engine of core 1 built with PKT_HW 0b001 (18.10.2): no packet register, PKT_MODE read as 0.
   Group chip: Boundary.circuit through its input ports (OPs, M): core 0 sends 0xA7 through OUTB on its engine vpin
   with even parity by OUTCRC 1 after CTL CRC_INIT (the out latch over the tick edges), core 1 receives a level from
   M through INB of RXBIT; since F2 (a second chip) core 2 sends an ACK packet and core 1 receives one from M. The
   planted wiring defects rxbit_not_routed and pidreg_not_routed (Boundary.Variant) must make it FAIL.

   usage: test_engine.exe GROUP [good|VARIANT]
     GROUP   = tx stuff crc req rx clkrec owned b1 ptx abort mon prx close mask random pkthw chip
     VARIANT = a planted defect of Engine.Variant.planted (groups other than chip), rxbit_not_routed,
               pidreg_not_routed (chip): must FAIL *)

open Hardcaml
module Engine = Protoemu_rtl.Engine
module Boundary = Protoemu_rtl.Boundary

let b2i b = if b then 1 else 0
let bit v k = (v lsr k) land 1 = 1

(* ------------------------------------------------------------------------------------------------ *)
(* inputs and the reference                                                                          *)

type inp =
  { mutable op_reset : bool
  ; mutable halted : bool
  ; mutable retire : bool
  ; mutable dout : int
  ; mutable osr_cnt : int
  ; mutable isr_cnt : int
  ; mutable vout : int
  ; mutable txh_wr : bool
  ; mutable txh_bit : bool
  ; mutable txh_idle : bool
  ; mutable tick : bool
  ; mutable tick_u : bool
  ; mutable vis : int
  ; mutable vis_prev : int
  ; mutable shift_ctl : int
  ; mutable be_ctl : int
  ; mutable be_fmt : int
  ; mutable be_pins : int
  ; mutable nco_ctl : int
  ; mutable crc_poly : int
  ; mutable crc_init : int
  ; mutable crc_xorout : int
  ; mutable crc_resid : int
  ; mutable pkt_ctl : int
  ; mutable pkt_cfg : int
  ; mutable tx_empty : bool
  ; mutable rx_full : bool
  ; mutable isr : int (* step F2: Core.O.isr (the dribble removal of the close) *)
  }

let inp_reset () =
  { op_reset = false
  ; halted = false
  ; retire = false
  ; dout = 0
  ; osr_cnt = 0
  ; isr_cnt = 0
  ; vout = 0
  ; txh_wr = false
  ; txh_bit = false
  ; txh_idle = false
  ; tick = false
  ; tick_u = false
  ; vis = 0
  ; vis_prev = 0
  ; shift_ctl = 0
  ; be_ctl = 0
  ; be_fmt = 0
  ; be_pins = 0
  ; nco_ctl = 0
  ; crc_poly = 0
  ; crc_init = 0
  ; crc_xorout = 0
  ; crc_resid = 0
  ; pkt_ctl = 0
  ; pkt_cfg = 0
  ; tx_empty = true
  ; rx_full = false
  ; isr = 0
  }
;;

let ports (i : inp) =
  [ "op_reset", 1, b2i i.op_reset
  ; "halted", 1, b2i i.halted
  ; "retire", 1, b2i i.retire
  ; "dout", 16, i.dout
  ; "osr_cnt", 5, i.osr_cnt
  ; "isr_cnt", 5, i.isr_cnt
  ; "vout", 4, i.vout
  ; "txh_wr", 1, b2i i.txh_wr
  ; "txh_bit", 1, b2i i.txh_bit
  ; "txh_idle", 1, b2i i.txh_idle
  ; "tick", 1, b2i i.tick
  ; "tick_u", 1, b2i i.tick_u
  ; "vis", 4, i.vis
  ; "vis_prev", 4, i.vis_prev
  ; "shift_ctl", 16, i.shift_ctl
  ; "be_ctl", 16, i.be_ctl
  ; "be_fmt", 16, i.be_fmt
  ; "be_pins", 16, i.be_pins
  ; "nco_ctl", 16, i.nco_ctl
  ; "crc_poly", 16, i.crc_poly
  ; "crc_init", 16, i.crc_init
  ; "crc_xorout", 16, i.crc_xorout
  ; "crc_resid", 16, i.crc_resid
  ; "pkt_ctl", 16, i.pkt_ctl
  ; "pkt_cfg", 16, i.pkt_cfg
  ; "tx_empty", 1, b2i i.tx_empty
  ; "rx_full", 1, b2i i.rx_full
  ; "isr", 16, i.isr
  ]
;;

type st =
  { txv : bool
  ; txval : bool
  ; txidle : bool
  ; txf : bool
  ; rq_init : bool
  ; rq_ber : bool
  ; rq_start : bool
  ; rq_end : bool
  ; rq_oc : int
  ; crc_ok : bool
  ; stuff_err : bool
  ; nrzi : bool
  ; scnt : int
  ; crc : int
  ; tx_ph : int
  ; slot : int
  ; crc_p : bool
  ; rxbit : bool
  ; last_jk : bool
  (* step F2: the 15 packet registers (section 18.10.8) *)
  ; pkt_eop : bool
  ; bare_eop : bool
  ; end_p : bool
  ; txcls : int
  ; sync_z : int
  ; pidreg : int
  ; rx_bits : int
  ; hb : int
  ; crc_bb : bool
  ; stf_pend : bool
  ; stf_stk : bool
  ; acc_l : bool
  ; se0_cnt : int
  ; eopq : bool
  ; rx_ph : int
  }

let st_reset =
  { txv = false
  ; txval = false
  ; txidle = false
  ; txf = false
  ; rq_init = false
  ; rq_ber = false
  ; rq_start = false
  ; rq_end = false
  ; rq_oc = 0
  ; crc_ok = false
  ; stuff_err = false
  ; nrzi = false
  ; scnt = 0
  ; crc = 0
  ; tx_ph = 0
  ; slot = 0
  ; crc_p = false
  ; rxbit = false
  ; last_jk = false
  ; pkt_eop = false
  ; bare_eop = false
  ; end_p = false
  ; txcls = 0
  ; sync_z = 0
  ; pidreg = 0
  ; rx_bits = 0
  ; hb = 0
  ; crc_bb = false
  ; stf_pend = false
  ; stf_stk = false
  ; acc_l = false
  ; se0_cnt = 0
  ; eopq = false
  ; rx_ph = 0
  }
;;

(* the registers by their MAPPING names (section 18.6) and the B1 ones among them (section 18.7); the 15 packet
   registers only on a core with packet hardware (18.10.2) *)
let regs ~has_pkt (s : st) =
  [ "txhold_valid", b2i s.txv
  ; "txhold_value", b2i s.txval
  ; "txhold_idle", b2i s.txidle
  ; "txhold_f", b2i s.txf
  ; "req_crc_init", b2i s.rq_init
  ; "req_be_reset", b2i s.rq_ber
  ; "req_pkt_tx_start", b2i s.rq_start
  ; "req_pkt_tx_end", b2i s.rq_end
  ; "req_outcrc", s.rq_oc
  ; "crc_ok", b2i s.crc_ok
  ; "stuff_err", b2i s.stuff_err
  ; "nrzi_st", b2i s.nrzi
  ; "stuff_cnt", s.scnt
  ; "crc_r", s.crc
  ; "tx_ph", s.tx_ph
  ; "slot_cnt", s.slot
  ; "crc_p", b2i s.crc_p
  ; "rxbit", b2i s.rxbit
  ; "last_jk", b2i s.last_jk
  ]
  @
  if has_pkt
  then
    [ "pkt_eop", b2i s.pkt_eop
    ; "bare_eop", b2i s.bare_eop
    ; "end_p", b2i s.end_p
    ; "txcls", s.txcls
    ; "sync_z", s.sync_z
    ; "pidreg", s.pidreg
    ; "rx_bits", s.rx_bits
    ; "hb", s.hb
    ; "crc_bb", b2i s.crc_bb
    ; "stf_pend", b2i s.stf_pend
    ; "stf_stk", b2i s.stf_stk
    ; "acc_l", b2i s.acc_l
    ; "se0_cnt", s.se0_cnt
    ; "eopq", b2i s.eopq
    ; "rx_ph", s.rx_ph
    ]
  else []
;;

let packet_names = List.map fst (List.filteri (fun k _ -> k >= 19) (regs ~has_pkt:true st_reset))

let b1_names ~has_pkt =
  [ "nrzi_st"; "stuff_cnt"; "crc_r"; "tx_ph"; "slot_cnt"; "crc_p"; "rxbit" ]
  @
  if has_pkt
  then [ "end_p"; "txcls"; "sync_z"; "pidreg"; "rx_bits"; "hb"; "crc_bb"; "stf_pend"; "stf_stk"; "acc_l" ]
  else []
;;

(* what one cycle's slot was, for coverage and directed checks (P_: packet mode, section 18.10) *)
type slot_kind =
  | No_tick
  | Hold
  | Data
  | Idle
  | Stuff
  | Crc
  | Rx_data
  | Rx_stuff
  | Rx_nobit
  | No_dir
  | P_stuff
  | P_sync
  | P_data
  | P_first_pcrc
  | P_pcrc
  | P_first_eop
  | P_eop
  | P_underrun
  | P_abort
  | P_release
  | P_ph3
  | P_idle
  | P_rx_hunt
  | P_rx_pid
  | P_rx_pay
  | P_rx_stuff
  | P_rx_nobit

(* one cycle of sections 18.5 and 18.10: (outputs by port name, the slot, the state after the edge, the named events
   of the cycle (coverage)). [has_pkt]: bit [index] of PKT_HW (18.10.2). *)
let eref ~has_pkt (s : st) (i : inp) =
  let reset = i.op_reset in
  let fx = i.retire && not reset in
  let d = i.dout in
  let ctl = fx && d land 0xFF60 = 0xD100 in
  let bank1 k = ctl && bit d 7 && bit d k
  and bank0 k = ctl && (not (bit d 7)) && bit d k in
  let outcrc = fx && d land 0xFFF0 = 0xD200 in
  let clr_pkt = bank0 4 in
  (* configuration as held (§6.3) *)
  let tx_en = bit i.be_ctl 0
  and rx_en = bit i.be_ctl 1
  and nrzi_en = bit i.be_ctl 2
  and stuff_en = bit i.be_ctl 3
  and crc_en = bit i.be_ctl 4 in
  let n_run = (i.be_fmt land 7) + 1
  and runval = bit i.be_fmt 3
  and insval = bit i.be_fmt 4
  and msb_out = bit i.be_fmt 5
  and w = ((i.be_fmt lsr 6) land 15) + 1 in
  let mask = (1 lsl w) - 1 in
  let vp_a = i.be_pins land 3
  and vp_b = (i.be_pins lsr 2) land 3
  and diff = bit i.be_pins 4
  and pkt = has_pkt && bit i.be_pins 5 in
  let gen = not pkt in
  let clkrec = bit i.nco_ctl 0 in
  let autopull = bit i.shift_ctl 10
  and autopush = bit i.shift_ctl 11
  and nostall = bit i.shift_ctl 12
  and isr_thr = (i.shift_ctl lsr 4) land 15 in
  (* the block sources (§2.4, §5.8) *)
  let outb_blk = autopull && i.osr_cnt = 0 && i.tx_empty && not nostall in
  let ithr = if isr_thr = 0 then 16 else isr_thr in
  let inb_blk = autopush && i.isr_cnt < 16 && i.isr_cnt + 1 = ithr && i.rx_full && not nostall in
  (* VIS, J, K, SE0 and the latches of VP_A, VP_B (§6.10) *)
  let va = bit i.vis vp_a
  and vb = bit i.vis vp_b
  and vbp = bit i.vis_prev vp_b in
  let jst = (not va) && vb
  and kst = va && not vb
  and se0 = (not va) && not vb in
  let oa = bit i.vout vp_a
  and ob = bit i.vout vp_b in
  (* the packet line monitor (18.10.3), per cycle, values held in this cycle *)
  let running = not i.halted in
  let masked = pkt && (s.tx_ph <> 0 || (i.tick_u && s.rq_start && tx_en && s.tx_ph = 0)) in
  let mon = running && pkt && rx_en && not masked in
  let se0_min = max (i.pkt_cfg land 0x3F) 1 in
  let e = mon && s.eopq && not se0 in
  let close = e && s.rx_ph <> 0 in
  let bare = e && s.rx_ph = 0 && jst in
  let se0_cnt', eopq' =
    if reset
    then 0, false
    else if not running
    then s.se0_cnt, s.eopq
    else if mon && se0
    then min (s.se0_cnt + 1) 63, s.eopq || s.se0_cnt + 1 >= se0_min
    else 0, false
  in
  (* step 2: the requests held in this cycle (§6.4.2; packet: 18.10.4) *)
  let oc_pend = s.rq_oc land 16 <> 0 in
  let oc_latch = oc_pend && s.tx_ph = 0 && gen in
  let transmit = gen && tx_en
  and receive = gen && (not tx_en) && rx_en in
  let start = pkt && s.rq_start && tx_en && s.tx_ph = 0 in
  let end_ok = pkt && s.rq_end && s.tx_ph = 2 in
  let ptx = pkt && (s.tx_ph <> 0 || start) in
  let prx = pkt && (not ptx) && rx_en in
  let tx_level = if diff then oa && not ob else oa
  and rx_level = if diff then kst else vb in
  let be_level = if receive || prx then rx_level else tx_level in
  let nrzi1 = if s.rq_ber then be_level else s.nrzi in
  let scnt1 = if s.rq_ber then 0 else s.scnt in
  let crc_p1 = oc_latch || (s.crc_p && not s.rq_ber) in
  let tx_ph1 = if s.rq_ber && s.tx_ph = 3 then 0 else s.tx_ph in
  let slot1 = if oc_latch then s.rq_oc land 15 else s.slot in
  let crc1 = if s.rq_init then i.crc_init land mask else s.crc in
  (* PKT_TX_START after BE_RESET and CRC_INIT; END_P latched *)
  let nrzi2 = (not start) && nrzi1 in
  let scnt2 = if start then 0 else scnt1 in
  let tx_ph2 = if start then 1 else tx_ph1 in
  let slot2 = if start then 7 else slot1 in
  let end_p1 = s.end_p || end_ok in
  let top r = bit r (w - 1) in
  let shl r = (r lsl 1) land mask in
  let crc_step r b = shl r lxor if top r <> b then i.crc_poly land mask else 0 in
  (* step 3, generic transmit (§6.5.2 rows 1-6) *)
  let stuff_due = stuff_en && scnt1 = n_run in
  let in_crc = tx_ph1 = 3 in
  let row1 = stuff_due in
  let free = (not row1) && not in_crc in
  let row2 = (not row1) && in_crc in
  let row4 = free && (not (s.txv && s.txf)) && crc_p1 in
  let data = free && s.txv && (s.txf || not crc_p1) in
  let crc_slot = row2 || row4 in
  let src = if row4 then (crc1 lxor i.crc_xorout) land mask else crc1 in
  let crc_bit = if msb_out then top src else bit src 0 in
  let crc_sh = if msb_out then shl src else (src lsr 1) land mask in
  let phase_end = slot1 = 0 in
  let tx_bit = if row1 then insval else if crc_slot then crc_bit else s.txval in
  let idle = data && s.txidle in
  let coded = if nrzi_en then if tx_bit then nrzi1 else not nrzi1 else tx_bit in
  (* the idle slot (§6.5.3): pair J; single-ended "out[VP_A] <- TX_IDLE (SHIFT_CTL field)" as held in the tick's
     cycle (§6.1 "computed from the state in cycle x"), not TXHOLD.value; expectation corrected in the V2 fix round
     (R-F1 revised, hw/README.md 18.9) *)
  let tx_idle = bit i.shift_ctl 13 in
  let level = if idle then if diff then false else tx_idle else coded in
  let emits = row1 || crc_slot || data in
  let tx_data_bit = data && not s.txidle in
  (* step 3, generic receive (§6.6) *)
  let nobit = diff && not (jst || kst) in
  let sv = rx_level in
  let dbit = if nrzi_en then sv = nrzi1 else sv in
  let rx_stuff = (not nobit) && stuff_due in
  let rx_data = (not nobit) && not rx_stuff in
  (* the class CRC of packet mode (§6.12.2, §6.13.4): W 5 / 16, poly 0x05 / 0x8005 *)
  let wm d16 = if d16 then 0xFFFF else 0x1F in
  let wtop r d16 = if d16 then bit r 15 else bit r 4 in
  let crc_cls d16 r b = ((r lsl 1) land wm d16) lxor if wtop r d16 <> b then if d16 then 0x8005 else 0x05 else 0 in
  (* step 3, packet transmit (18.10.5): N = 6, run value 1, inserted 0, NRZI *)
  let ph2 k = tx_ph2 = k in
  let p_stuffing = ph2 1 || ph2 2 || ph2 7 || (ph2 4 && slot2 = 2) in
  let prow1 = p_stuffing && scnt2 = 6 in
  let prow2 = (not prow1) && List.mem tx_ph2 [ 1; 4; 5; 6; 7 ] in
  let pdat = (not prow1) && ph2 2 in
  let r3 = pdat && s.txv && s.txf in
  let r4 = pdat && (not r3) && end_p1 in
  let r5 = pdat && (not r3) && (not r4) && s.txv in
  let r6 = pdat && not (r3 || r4 || r5) in
  let pbit_slot = r3 || r5 in
  let pdata = pbit_slot && not s.txidle in
  let pabort = (pbit_slot && s.txidle) || r6 in
  let tok = s.txcls = 1
  and dat = s.txcls = 3 in
  let tmask = wm dat in
  let to_pcrc = r4 && slot2 = 8 && (tok || dat) in
  let first_eop = r4 && not to_pcrc in
  let pcrc_src = if to_pcrc then (crc1 lxor tmask) land tmask else crc1 in
  let pcrc_slot = (prow2 && ph2 7) || to_pcrc in
  let sync_slot = prow2 && ph2 1 in
  let eop_slot = (prow2 && ph2 4) || first_eop in
  let abort_slot = (prow2 && ph2 5) || pabort in
  let rel_slot = prow2 && ph2 6 in
  let pend = prow2 && slot2 = 0 in
  let pbit =
    if prow1 then false else if sync_slot then slot2 = 0 else if pcrc_slot then wtop pcrc_src dat else s.txval
  in
  let pcoded = prow1 || sync_slot || pcrc_slot || pdata in
  let plevel = if pbit then nrzi2 else not nrzi2 in
  (* step 3, packet receive (18.10.6) *)
  let nobit_p = nobit || e in
  let dp = sv = nrzi1 in
  let hunt = s.rx_ph = 0
  and in_pid = s.rx_ph = 1
  and in_pay = s.rx_ph = 2 in
  let prx_stuff = (not nobit_p) && (not hunt) && scnt1 = 6 in
  let prx_data = (not nobit_p) && not prx_stuff in
  let sync_det = prx_data && hunt && dp && s.sync_z = 3 in
  let bitn = s.rx_bits land 7
  and nbytes = s.rx_bits lsr 3 in
  let pid8 = prx_data && in_pid && bitn = 7 in
  let pid' = (b2i dp lsl 7) lor (s.pidreg lsr 1) in
  let c_new = pid' land 3 in
  let acc_new = bit i.pkt_ctl 0 in
  let pid_clr = pid8 && (c_new = 1 || (c_new = 3 && acc_new)) in
  let rtok = s.pidreg land 3 = 1
  and rdat = s.pidreg land 3 = 3 in
  let pay = prx_data && in_pay in
  let byte_done = pay && bitn = 7 in
  let rx_crc' = if rtok || rdat then crc_cls rdat crc1 dp else crc1 in
  let resid = if rdat then 0x800D else 0x000C in
  let ins_tok = pay && rtok && (not s.stf_stk) && (nbytes = 0 || (nbytes = 1 && bitn < 3)) in
  let hb_on = pay && rdat && s.acc_l in
  let ins_dat = hb_on && (not s.stf_stk) && nbytes >= 2 in
  let ins_bit = if ins_tok then dp else bit s.hb 0 in
  (* the close (cycle e, RX_PH <> 0), with the values held in e *)
  let pid_ok = s.pidreg land 0xF = lnot (s.pidreg lsr 4) land 0xF in
  let verdict =
    in_pay
    && pid_ok
    && (not s.stf_stk)
    && jst
    && if rtok then nbytes = 2 && s.crc_bb else if rdat then nbytes >= 2 && nbytes <= 10 && s.crc_bb else nbytes = 0
  in
  let status = close && in_pay && rdat && s.acc_l in
  let n = if nbytes >= 2 then nbytes - 2 else 0 in
  let kept = max (i.isr_cnt - bitn) 0 in
  let low = if verdict && n land 1 = 1 then i.isr land ((1 lsl kept) - 1) land 0xFF else 0 in
  let status_word =
    (b2i s.stf_stk lsl 15) lor (b2i verdict lsl 14) lor (((s.pidreg lsr 2) land 3) lsl 12) lor (n lsl 8) lor low
  in
  (* the tick update *)
  let ttx = i.tick && transmit
  and trx = i.tick && receive
  and tptx = i.tick && ptx
  and tprx = i.tick && prx in
  let count b = if b = runval then min (scnt1 + 1) 15 else 0 in
  let pcount b = if b then min (scnt2 + 1) 15 else 0 in
  let scnt_t =
    if ttx && row1
    then 0
    else if ttx && (crc_slot || tx_data_bit) && stuff_en
    then count tx_bit
    else if trx && rx_stuff
    then 0
    else if trx && rx_data && stuff_en
    then count dbit
    else if tptx && prow1
    then 0
    else if tptx && (sync_slot || pcrc_slot || pdata)
    then pcount pbit
    else if tprx && prx_stuff
    then 0
    else if tprx && sync_det
    then 1
    else if tprx && prx_data && not hunt
    then pcount dp
    else scnt2
  in
  let crc_t =
    if ttx && crc_slot
    then crc_sh
    else if ttx && tx_data_bit && crc_en
    then crc_step crc1 s.txval
    else if trx && rx_data && crc_en
    then crc_step crc1 dbit
    else if tptx && pcrc_slot
    then (pcrc_src lsl 1) land tmask
    else if tptx && pdata && slot2 = 7 && (tok || dat)
    then tmask
    else if tptx && pdata && slot2 = 8 && (tok || dat)
    then crc_cls dat crc1 s.txval
    else if tprx && pid8 && (c_new = 1 || c_new = 3)
    then wm (c_new = 3)
    else if tprx && pay
    then rx_crc'
    else crc1
  in
  let nrzi_t =
    if ttx && emits
    then level
    else if trx && not nobit
    then sv
    else if tptx && pcoded
    then plevel
    else if tprx && not nobit_p
    then sv
    else nrzi2
  in
  let tx_ph_t =
    if ttx && crc_slot
    then if phase_end then 0 else 3
    else if tptx && rel_slot
    then 0
    else if tptx && pend && ph2 1
    then 2
    else if tptx && pend && (ph2 7 || ph2 5)
    then 4
    else if tptx && pend && ph2 4
    then 6
    else if tptx && r4
    then if to_pcrc then 7 else 4
    else if tptx && pabort
    then 5
    else tx_ph2
  in
  let slot_t =
    if ttx && crc_slot
    then if phase_end then 0 else slot1 - 1
    else if tptx && rel_slot
    then 0
    else if tptx && pend
    then if ph2 7 || ph2 5 then 2 else 0
    else if tptx && prow2
    then slot2 - 1
    else if tptx && r4
    then if to_pcrc then if dat then 14 else 3 else 1
    else if tptx && pabort
    then 5
    else if tptx && pdata && slot2 < 8
    then slot2 + 1
    else slot2
  in
  let crc_p_t = if ttx && row4 then false else crc_p1 in
  let end_p_t = if tptx && (r4 || pabort) then false else end_p1 in
  let txcls_t =
    if tptx && pdata && slot2 = 0
    then s.txcls land 2 lor b2i s.txval
    else if tptx && pdata && slot2 = 1
    then s.txcls land 1 lor (b2i s.txval lsl 1)
    else s.txcls
  in
  let sync_z_t =
    if start then 0 else if tprx && prx_data && hunt then if dp then 0 else min (s.sync_z + 1) 3 else s.sync_z
  in
  let pidreg_t = if tprx && sync_det then 0 else if tprx && prx_data && in_pid then pid' else s.pidreg in
  let rx_bits_t =
    if tprx && (sync_det || pid8)
    then 0
    else if tprx && prx_data && in_pid
    then (nbytes lsl 3) lor (bitn + 1)
    else if tprx && pay
    then ((if byte_done then min (nbytes + 1) 15 else nbytes) lsl 3) lor ((bitn + 1) land 7)
    else s.rx_bits
  in
  let hb_t = if tprx && hb_on then (b2i dp lsl 15) lor (s.hb lsr 1) else s.hb in
  let crc_bb_t = if tprx && byte_done then (rtok || rdat) && rx_crc' = resid else s.crc_bb in
  let stf_pend_t =
    if tprx && sync_det
    then false
    else if tprx && prx_stuff && dp
    then true
    else if tprx && (pid8 || byte_done)
    then false
    else s.stf_pend
  in
  let stf_stk_t =
    if tprx && sync_det then false else if tprx && (pid8 || byte_done) then s.stf_stk || s.stf_pend else s.stf_stk
  in
  let acc_l_t = if tprx && pid8 && c_new = 3 then acc_new else s.acc_l in
  let b1 cur nxt = if reset then 0 else if i.tick then nxt else cur in
  let b1b cur nxt = (not reset) && if i.tick then nxt else cur in
  (* ③ (§6.9.2, §6.8, §6.13.8): an event beats a clear (CTL CLR_PKT; packet: PKT_TX_START applied, SYNC
     detection); a CRC_INIT application recomputes CRC_OK only in generic mode (§6.5.5, §6.9.2 packet row) *)
  let crc_event = (i.tick && s.rq_init && gen) || (ttx && tx_data_bit && crc_en) || (trx && rx_data && crc_en) in
  (* the value compared is CRC_R after the tick's last CRC_OK event (§6.9.2 L5088 "with the new value"; rows 159, 346:
     the XOROUT step and the shift of a CRC slot are not events): at a transmit CRC slot CRC_R after step 2 (crc1, the
     CRC_INIT value when CRC_INIT is applied); expectation corrected in W7-R1 (hw/README.md section 24) from crc_t *)
  let crc_ok_v = if ttx && crc_slot then crc1 else crc_t in
  let pclr = clr_pkt || (i.tick && start) || (tprx && sync_det) in
  let crc_ok' =
    (not reset)
    &&
    if crc_event
    then crc_ok_v land mask = i.crc_resid land mask
    else if close
    then verdict
    else if pclr
    then false
    else s.crc_ok
  in
  let stuff_event = trx && rx_stuff && dbit <> insval in
  let stuff_err' =
    (not reset) && if stuff_event then true else if close then s.stf_stk else if pclr then false else s.stuff_err
  in
  let pkt_eop' = (not reset) && (close || ((not pclr) && s.pkt_eop)) in
  let bare_eop' = (not reset) && (bare || ((not pclr) && s.bare_eop)) in
  let rx_ph' =
    if reset || close || (i.tick && start)
    then 0
    else if tprx && sync_det
    then 1
    else if tprx && pid8
    then 2
    else s.rx_ph
  in
  (* ② (RD-15) *)
  let req q set = (not reset) && (set || (q && not i.tick)) in
  let rq_oc' =
    if reset
    then 0
    else if outcrc
    then 16 + (d land 15)
    else if oc_pend && i.tick && s.tx_ph = 0
    then 0
    else s.rq_oc
  in
  (* ① TXHOLD (§6.5.1, §6.12.5, RD-86): packet mode discards it at every tick that is not a transmit slot *)
  let consumed = (ttx && data) || (tptx && (pdata || pabort)) || (i.tick && pkt && not ptx) in
  let still = s.txv && not consumed in
  let mark = (outcrc && gen) || (bank1 3 && pkt) in
  let txv' = (not reset) && (i.txh_wr || still) in
  let txval' = (not reset) && if i.txh_wr then i.txh_bit else s.txval in
  let txidle' = (not reset) && if i.txh_wr then i.txh_idle else s.txidle in
  let txf' = (not reset) && if i.txh_wr then s.txf && still else if mark && still then true else s.txf in
  (* ④ LAST_JK (§6.11) *)
  let last_jk' = (not reset) && if i.halted then s.last_jk else if jst then false else if kst then true else s.last_jk in
  let rxbit' = (not reset) && if trx && rx_data then dbit else if tprx && prx_data then dp else s.rxbit in
  (* outputs: the latch writes (§6.10.3; packet 18.10.5: level 1 K, 0 J, EOP SE0 / J, ABORT the level NRZI_ST; DIFF
     = 0 only VP_A; VP_A = VP_B with DIFF: the VP_B value) *)
  let both = (1 lsl vp_a) lor if diff then 1 lsl vp_b else 0 in
  let p_we = tptx && (pcoded || abort_slot || eop_slot) in
  let out_we = if (ttx && emits) || p_we then both else 0 in
  let out_val =
    if pkt
    then (
      let a = if eop_slot then false else if abort_slot then nrzi2 else plevel in
      let b = if eop_slot then prow2 && ph2 4 && slot2 = 0 else not a in
      let v = if a then 1 lsl vp_a else 0 in
      if diff then v land lnot (1 lsl vp_b) lor if b then 1 lsl vp_b else 0 else v)
    else (if level then 0xF else 0) lxor if diff then 1 lsl vp_b else 0
  in
  let oe_set = i.tick && start
  and oe_clr = tptx && rel_slot in
  let oe_we = if oe_set || oe_clr then both else 0 in
  let trigger = if diff then (jst || kst) && kst <> s.last_jk else vb <> vbp in
  let rephase = (gen && clkrec && (not tx_en) && rx_en && trigger) || (pkt && rx_en && (not masked) && trigger) in
  let engine_owned =
    (transmit && (row1 || crc_slot))
    || (receive && (nobit || rx_stuff))
    || (ptx && (prow1 || prow2 || r4 || pabort))
    || (prx && (nobit_p || prx_stuff))
  in
  let eng_ins = tprx && (ins_tok || ins_dat) in
  let outs =
    [ "outb_blk", b2i outb_blk
    ; "inb_blk", b2i inb_blk
    ; "crcok", b2i s.crc_ok
    ; "stufferr", b2i s.stuff_err
    ; "pkteop", b2i s.pkt_eop
    ; "bareeop", b2i s.bare_eop
    ; "pidreg", s.pidreg
    ; "rxbit", b2i s.rxbit
    ; "out_we", out_we
    ; "out_val", out_val land out_we
    ; "oe_we", oe_we
    ; "oe_val", (if oe_set then 0xF else 0) land oe_we
    ; "rephase", b2i rephase
    ; "engine_owned", b2i engine_owned
    ; "flag_set", b2i (tptx && pabort)
    ; "flag_clr", (b2i (bank0 1) lsl 1) lor b2i (bank0 0)
    ; "eng_ins", b2i eng_ins
    ; "eng_ins_bit", (if eng_ins then b2i ins_bit else 0)
    ; "eng_clr", b2i ((tprx && pid_clr) || status)
    ; "eng_close", b2i close
    ; "eng_push", b2i status
    ; "eng_push_word", (if status then status_word else 0)
    ]
  in
  let kind =
    if not i.tick
    then No_tick
    else if transmit
    then if row1 then Stuff else if crc_slot then Crc else if idle then Idle else if data then Data else Hold
    else if receive
    then if nobit then Rx_nobit else if rx_stuff then Rx_stuff else Rx_data
    else if ptx
    then
      if prow1
      then P_stuff
      else if sync_slot
      then P_sync
      else if to_pcrc
      then P_first_pcrc
      else if pcrc_slot
      then P_pcrc
      else if first_eop
      then P_first_eop
      else if eop_slot
      then P_eop
      else if pabort
      then P_underrun
      else if abort_slot
      then P_abort
      else if rel_slot
      then P_release
      else if pdata
      then P_data
      else P_ph3
    else if prx
    then
      if nobit_p
      then P_rx_nobit
      else if prx_stuff
      then P_rx_stuff
      else if hunt
      then P_rx_hunt
      else if in_pid
      then P_rx_pid
      else P_rx_pay
    else if pkt
    then P_idle
    else No_dir
  in
  let evs =
    List.filter_map
      (fun (c, nm) -> if c then Some nm else None)
      [ close, "close"
      ; close && verdict, "valid close"
      ; close && s.rx_ph = 1, "close in PID"
      ; bare, "bare EOP"
      ; e && s.rx_ph = 0 && not jst, "invalid EOP in HUNT"
      ; status, "status push"
      ; status && verdict && n land 1 = 1, "status with a byte"
      ; eng_ins, "engine insert"
      ; tprx && sync_det, "SYNC detected"
      ; tprx && pid_clr, "PID engine clear"
      ; tprx && prx_stuff && dp, "receive stuff error"
      ; i.tick && start, "PKT_TX_START applied"
      ; tptx && pabort && pbit_slot, "abort of an IDLE kind"
      ; tptx && r6, "abort of an empty TXHOLD"
      ; i.tick && pkt && (not ptx) && s.txv, "packet-idle discard"
      ; masked && i.tick_u && not i.tick, "masked by a suppressed tick"
      ; i.halted && pkt && (s.se0_cnt <> 0 || s.eopq), "monitor held while halted"
      ; i.tick && transmit && idle && (not diff) && tx_idle <> s.txval, "idle slot with TX_IDLE <> TXHOLD.value"
      ]
  in
  let s' =
    { txv = txv'
    ; txval = txval'
    ; txidle = txidle'
    ; txf = txf'
    ; rq_init = req s.rq_init (bank1 0)
    ; rq_ber = req s.rq_ber (bank1 1)
    ; rq_start = req s.rq_start (bank1 2)
    ; rq_end = req s.rq_end (bank1 3)
    ; rq_oc = rq_oc'
    ; crc_ok = crc_ok'
    ; stuff_err = stuff_err'
    ; nrzi = b1b s.nrzi nrzi_t
    ; scnt = b1 s.scnt scnt_t
    ; crc = b1 s.crc crc_t
    ; tx_ph = b1 s.tx_ph tx_ph_t
    ; slot = b1 s.slot slot_t
    ; crc_p = b1b s.crc_p crc_p_t
    ; rxbit = rxbit'
    ; last_jk = last_jk'
    ; pkt_eop = pkt_eop'
    ; bare_eop = bare_eop'
    ; end_p = b1b s.end_p end_p_t
    ; txcls = b1 s.txcls txcls_t
    ; sync_z = b1 s.sync_z sync_z_t
    ; pidreg = b1 s.pidreg pidreg_t
    ; rx_bits = b1 s.rx_bits rx_bits_t
    ; hb = b1 s.hb hb_t
    ; crc_bb = b1b s.crc_bb crc_bb_t
    ; stf_pend = b1b s.stf_pend stf_pend_t
    ; stf_stk = b1b s.stf_stk stf_stk_t
    ; acc_l = b1b s.acc_l acc_l_t
    ; se0_cnt = se0_cnt'
    ; eopq = eopq'
    ; rx_ph = rx_ph'
    }
  in
  outs, kind, s', evs
;;

(* ------------------------------------------------------------------------------------------------ *)
(* the engine alone                                                                                  *)

type env =
  { sim : Cyclesim.t_port_list
  ; ins : (string, Bits.t ref) Hashtbl.t
  ; i : inp
  ; mutable st : st
  ; mutable cyc : int
  ; mutable outs : (string * int) list (* the reference outputs of the last cycle (equal to the RTL's) *)
  ; mutable kind : slot_kind
  ; mutable evs : string list (* the reference events of the last cycle *)
  ; tag : string
  ; rng : Random.State.t
  ; kinds : (slot_kind, int) Hashtbl.t
  ; events : (string, int) Hashtbl.t
  ; found : (string, Cyclesim.Traced.internal_signal option) Hashtbl.t (* the register of each name, looked up once *)
  ; prefix : string (* core<index>_ *)
  ; has_pkt : bool (* bit [index] of PKT_HW (18.10.2) *)
  }

let chk env cond msg = Check.check cond "%s: %s" env.tag msg
let reg_value env n =
  let s =
    match Hashtbl.find_opt env.found n with
    | Some s -> s
    | None ->
      let s =
        match Lookup.find env.sim (env.prefix ^ n) with
        | [ s ] -> Some s
        | _ -> None
      in
      Hashtbl.replace env.found n s;
      s
  in
  Option.bind s (Lookup.read_signal env.sim)

(* [index], [params]: the engine of core [index] built with [params] (group pkthw); default core 0 of the W4-W5
   build (PKT_HW 0b111) *)
let make_env ?(index = 0) ?(params = Protoemu_rtl.Params.w4_w5) variant ~seed ~tag =
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all (Engine.circuit ~variant ~params ~index ()) in
  let ins = Hashtbl.of_seq (List.to_seq (Cyclesim.in_ports sim)) in
  let has_pkt = (params.Protoemu_rtl.Params.pkt_hw lsr index) land 1 = 1 in
  let env =
    { sim
    ; ins
    ; i = inp_reset ()
    ; st = st_reset
    ; cyc = 0
    ; outs = []
    ; kind = No_tick
    ; evs = []
    ; tag
    ; rng = Random.State.make [| seed; 0xF1 |]
    ; kinds = Hashtbl.create 16
    ; events = Hashtbl.create 16
    ; found = Hashtbl.create 32
    ; prefix = Printf.sprintf "core%d_" index
    ; has_pkt
    }
  in
  let missing = List.filter_map (fun (n, _, _) -> if Hashtbl.mem ins n then None else Some n) (ports env.i) in
  (* F2 (section 18.10) reads every input, tick_u, pkt_ctl, pkt_cfg and isr included, on a core with packet
     hardware *)
  if variant = Engine.Variant.Good && has_pkt
  then Check.check (missing = []) "%s: inputs not in the circuit: %s (want none)" tag (String.concat " " missing)
  else if missing <> []
  then Printf.printf "   note: inputs not read: %s\n%!" (String.concat " " missing);
  (* chip reset: rst_sync_n low for 2 cycles (a circuit without registers has no rst_sync_n port: checked, no crash) *)
  let rst = Hashtbl.find_opt ins "rst_sync_n" in
  Check.check (rst <> None) "%s: no input rst_sync_n (the engine has no register)" tag;
  Option.iter (fun r -> r := Bits.gnd) rst;
  Cyclesim.reset sim;
  Cyclesim.cycle sim;
  Cyclesim.cycle sim;
  Option.iter (fun r -> r := Bits.vdd) rst;
  env
;;

let bump tbl k = Hashtbl.replace tbl k (1 + Option.value (Hashtbl.find_opt tbl k) ~default:0)

(* one cycle: drive, simulate, compare every output and register with the reference, check B1, advance *)
let cycle env =
  List.iter
    (fun (n, w, v) ->
      match Hashtbl.find_opt env.ins n with
      | Some r -> r := Bits.of_int ~width:w (v land ((1 lsl w) - 1))
      | None -> ())
    (ports env.i);
  let outs, kind, s', evs = eref ~has_pkt:env.has_pkt env.st env.i in
  let b1_before = List.map (fun n -> n, reg_value env n) (b1_names ~has_pkt:env.has_pkt) in
  Cyclesim.cycle env.sim;
  let g n = Bits.to_int !(Cyclesim.out_port ~clock_edge:Before env.sim n) in
  (* the values of out_val, oe_val, eng_ins_bit, eng_push_word count only with their strobes *)
  let got =
    List.map
      (fun (n, _) ->
        match n with
        | "out_val" -> n, g n land g "out_we"
        | "oe_val" -> n, g n land g "oe_we"
        | "eng_ins_bit" -> n, g n land g "eng_ins"
        | "eng_push_word" -> n, if g "eng_push" = 1 then g n else 0
        | _ -> n, g n)
      outs
  in
  let diffs =
    List.filter_map
      (fun ((n, w), (_, v)) -> if w = v then None else Some (Printf.sprintf "%s=%x (isa: %x)" n v w))
      (List.combine outs got)
    @ List.filter_map
        (fun (n, w) ->
          match reg_value env n with
          | Some v when v = w -> None
          | Some v -> Some (Printf.sprintf "%s%s=%x (isa: %x)" env.prefix n v w)
          | None -> Some (Printf.sprintf "%s%s missing" env.prefix n))
        (regs ~has_pkt:env.has_pkt s')
  in
  Check.check
    (diffs = [])
    "%s cycle %d: RTL differs from the transcription: %s"
    env.tag
    env.cyc
    (String.concat ", " diffs);
  (* B1 (§6.4.3, section 18.7): without a tick and without op_reset every B1 register keeps its value *)
  if not (env.i.tick || env.i.op_reset)
  then
    List.iter
      (fun (n, v0) ->
        let v1 = reg_value env n in
        Check.check (v0 = v1) "%s cycle %d: B1 register %s%s changed without a tick" env.tag env.cyc env.prefix n)
      b1_before;
  bump env.kinds kind;
  List.iter (bump env.events) evs;
  env.st <- s';
  env.outs <- outs;
  env.kind <- kind;
  env.evs <- evs;
  env.cyc <- env.cyc + 1
;;

let out env n = List.assoc n env.outs

(* stimulus helpers: one cycle with a tick, an OUTB to the engine, a retiring word; the strobes last one cycle.
   [tick_u] (step F2): the unsuppressed tick, default [tick] *)
let step ?(tick = false) ?tick_u ?txh ?word env =
  let i = env.i in
  i.tick <- tick;
  i.tick_u <- Option.value tick_u ~default:tick;
  (match txh with
   | Some (b, idle) ->
     i.txh_wr <- true;
     i.txh_bit <- b;
     i.txh_idle <- idle
   | None -> i.txh_wr <- false);
  (match word with
   | Some w ->
     i.retire <- true;
     i.dout <- w
   | None -> i.retire <- false);
  cycle env;
  i.tick <- false;
  i.tick_u <- false;
  i.txh_wr <- false;
  i.retire <- false
;;

let tick env = step ~tick:true env
let send env b = step ~txh:(b, false) env

(* the level written to vpin [v] by the last cycle, None when it wrote none *)
let wrote env v = if bit (out env "out_we") v then Some (bit (out env "out_val") v) else None

let ctl b s = Core_ref.ctl b s
let crc_init_w = ctl 1 0x01
let be_reset_w = ctl 1 0x02
let clr_pkt_w = ctl 0 0x10
let bstr l = String.concat "" (List.map (fun b -> if b then "1" else "0") l)
let bits_of s = List.init (String.length s) (fun k -> s.[k] = '1')

(* BE_CTL bits: [0] TX_EN [1] RX_EN [2] NRZI_EN [3] STUFF_EN [4] CRC_EN; BE_FMT: [2:0] STUFF_RUN [3] RUNVAL [4] INSVAL
   [5] CRC_MSB_OUT [9:6] CRC_W; BE_PINS: [1:0] VP_A [3:2] VP_B [4] DIFF [5] PKT_MODE *)
let be ?(tx = false) ?(rx = false) ?(nrzi = false) ?(stuff = false) ?(crc = false) () =
  b2i tx lor (b2i rx lsl 1) lor (b2i nrzi lsl 2) lor (b2i stuff lsl 3) lor (b2i crc lsl 4)
;;

let fmt ?(run = 0) ?(runval = false) ?(insval = false) ?(msb = false) ?(w = 1) () =
  run lor (b2i runval lsl 3) lor (b2i insval lsl 4) lor (b2i msb lsl 5) lor ((w - 1) lsl 6)
;;

let pins ?(a = 0) ?(b = 0) ?(diff = false) ?(pkt = false) () = a lor (b lsl 2) lor (b2i diff lsl 4) lor (b2i pkt lsl 5)

(* ------------------------------------------------------------------------------------------------ *)
(* groups                                                                                            *)

(* tx: §6.5.1-6.5.3, §6.7, §6.10, §3.9.2 *)
let group_tx env =
  let i = env.i in
  i.be_ctl <- be ~tx:true ();
  i.be_pins <- pins ~a:1 ();
  send env true;
  chk env (env.st.txv && env.st.txval) "OUTB to the engine: TXHOLD valid, value 1";
  tick env;
  chk env (wrote env 1 = Some true && out env "out_we" = 0x2) "data slot: out[1] <- 1";
  chk env ((not env.st.txv) && env.st.txval && env.st.nrzi) "consumed: valid 0, value kept, NRZI_ST = level 1";
  tick env;
  chk env (env.kind = Hold && out env "out_we" = 0) "hold slot with TXHOLD empty: no write";
  (* NRZI (§6.7): bit 0 toggles the level, bit 1 keeps it *)
  i.be_ctl <- be ~tx:true ~nrzi:true ();
  let levels = ref [] in
  List.iter
    (fun b ->
      send env b;
      tick env;
      levels := Option.value (wrote env 1) ~default:false :: !levels)
    [ false; true; false; false; true ];
  chk env (bstr (List.rev !levels) = "00100") (Printf.sprintf "NRZI levels %s (from 1: 0 0 1 0 0)" (bstr (List.rev !levels)));
  (* idle slot (§6.5.3, R-F1 as revised in the V2 fix round): SHIFT_CTL.TX_IDLE without NRZI; NRZI_ST <- level.
     SHIFT_CTL.TX_IDLE = 1 as a core has it when its underrunning OUTB loads TXHOLD.value 1 (§6.5.1) *)
  i.shift_ctl <- 0x2000;
  step ~txh:(true, true) env;
  tick env;
  chk env (env.kind = Idle && wrote env 1 = Some true && env.st.nrzi) "idle slot: out[1] <- TX_IDLE 1, no NRZI";
  (* V2 fix round (engine V2 run b2, f-rf1-idle, docs/plans/w4-f-v2/mismatch/r1.md): SHIFT_CTL.TX_IDLE written
     between the underrunning OUTB and its tick. The idle slot drives TX_IDLE as held at the tick; TXHOLD.value keeps
     the TX_IDLE of the OUTB (§6.5.1 L4815; consumed: only valid <- 0, §6.4.3 L4775-4776) *)
  step ~txh:(true, true) env (* TX_IDLE 1 at the OUTB *);
  i.shift_ctl <- 0 (* the write: TX_IDLE 0 held from the next cycle *);
  step env;
  tick env;
  chk
    env
    (env.kind = Idle && wrote env 1 = Some false && (not env.st.nrzi) && env.st.txval && not env.st.txv)
    "TX_IDLE 1 -> 0 after the underrunning OUTB: the idle slot drives 0 and NRZI_ST 0, TXHOLD.value keeps 1";
  step ~txh:(false, true) env (* TX_IDLE 0 at the OUTB *);
  i.shift_ctl <- 0x2000 (* TX_IDLE 1 held in the tick's cycle *);
  tick env;
  chk
    env
    (env.kind = Idle && wrote env 1 = Some true && env.st.nrzi && (not env.st.txval) && not env.st.txv)
    "TX_IDLE 0 -> 1 after the underrunning OUTB: the idle slot drives 1 and NRZI_ST 1, TXHOLD.value keeps 0";
  i.shift_ctl <- 0;
  (* pair (§6.10): out[VP_A] <- level, out[VP_B] <- not level; an idle slot drives J *)
  i.be_ctl <- be ~tx:true ();
  i.be_pins <- pins ~a:1 ~b:2 ~diff:true ();
  send env true;
  tick env;
  chk env (out env "out_we" = 0x6 && out env "out_val" = 0x2) "pair, bit 1: K (out[1] 1, out[2] 0)";
  send env false;
  tick env;
  chk env (out env "out_val" = 0x4) "pair, bit 0: J";
  step ~txh:(true, true) env;
  tick env;
  chk env (env.kind = Idle && out env "out_val" = 0x4) "pair idle slot: J";
  (* VP_A = VP_B in a pair: the VP_B value (not level) *)
  i.be_pins <- pins ~a:1 ~b:1 ~diff:true ();
  send env true;
  tick env;
  chk env (out env "out_we" = 0x2 && out env "out_val" = 0x0) "pair with VP_A = VP_B: the VP_B value wins";
  i.be_pins <- pins ~a:1 ();
  (* overwrite and mark F (§3.9.2, §6.5.1) *)
  send env true;
  send env false;
  chk env (env.st.txv && not env.st.txval) "a second OUTB overwrites the value";
  step ~word:(Core_ref.outcrc 0) env;
  chk env env.st.txf "OUTCRC with TXHOLD valid: F = 1";
  send env true;
  chk env (env.st.txf && env.st.txval) "overwrite keeps F";
  tick env;
  chk env (env.kind = Data && (not env.st.txv) && env.st.txf) "the marked bit is emitted before the CRC; F kept";
  tick env;
  chk env (env.kind = Crc) "then the CRC slot";
  send env false;
  chk env (not env.st.txf) "writing an empty TXHOLD sets F = 0";
  (* TX_EN = 0 keeps TXHOLD (§6.2.3) *)
  i.be_ctl <- 0;
  tick env;
  chk env (env.kind = No_dir && env.st.txv) "TX_EN = 0: TXHOLD kept";
  i.be_ctl <- be ~tx:true ();
  tick env;
  chk env (env.kind = Data && wrote env 1 = Some false && not env.st.txv) "TX_EN = 1 again: emitted"
;;

(* stuff: §6.7 *)
let group_stuff env =
  let i = env.i in
  i.be_pins <- pins ~a:0 ();
  for n = 1 to 8 do
    i.be_ctl <- be ~tx:true ~stuff:true ();
    i.be_fmt <- fmt ~run:(n - 1) ~runval:true ~insval:false ();
    step ~word:be_reset_w env;
    tick env;
    for _k = 1 to n do
      send env true;
      tick env;
      chk env (env.kind = Data) (Printf.sprintf "N = %d: data slot" n)
    done;
    chk env (env.st.scnt = n) (Printf.sprintf "N = %d: STUFF_CNT %d" n env.st.scnt);
    send env true;
    chk env (out env "engine_owned" = 1) (Printf.sprintf "N = %d: the stuff slot is engine-owned" n);
    tick env;
    chk env
      (env.kind = Stuff && wrote env 0 = Some false && env.st.txv && env.st.scnt = 0)
      (Printf.sprintf "N = %d: stuff slot emits INSVAL 0, TXHOLD kept, STUFF_CNT 0" n);
    tick env;
    chk env (env.kind = Data && wrote env 0 = Some true) (Printf.sprintf "N = %d: then the held bit" n)
  done;
  (* RUNVAL 0, INSVAL 1 *)
  i.be_fmt <- fmt ~run:1 ~runval:false ~insval:true ();
  List.iter
    (fun b ->
      send env b;
      tick env)
    [ true; false; false ];
  tick env;
  chk env (env.kind = Stuff && wrote env 0 = Some true) "RUNVAL 0: two zeros, then INSVAL 1";
  (* saturation at 15 and a lowered N (STUFF_CNT = N exactly) *)
  i.be_fmt <- fmt ~run:7 ~runval:true ();
  step ~word:be_reset_w env;
  tick env;
  for _k = 1 to 7 do
    send env true;
    tick env
  done;
  i.be_fmt <- fmt ~run:1 ~runval:true ();
  for _k = 1 to 10 do
    send env true;
    tick env
  done;
  chk env (env.st.scnt = 15) (Printf.sprintf "a lowered N: no stuff slot, STUFF_CNT saturates at 15 (%d)" env.st.scnt);
  send env false;
  tick env;
  chk env (env.st.scnt = 0) "a bit other than RUNVAL clears STUFF_CNT";
  (* receive destuff (§6.6): after N bits equal to RUNVAL the next sample is a stuff bit; d <> INSVAL: STUFF_ERR *)
  i.be_ctl <- be ~rx:true ~stuff:true ();
  i.be_fmt <- fmt ~run:2 ~runval:true ~insval:false ();
  i.be_pins <- pins ~b:0 ();
  step ~word:be_reset_w env;
  tick env;
  i.vis <- 1;
  for _k = 1 to 3 do
    tick env
  done;
  chk env (env.st.scnt = 3 && env.st.rxbit) "receive: three ones counted";
  i.vis <- 0;
  chk env (out env "engine_owned" = 0) "before the stuff tick";
  tick env;
  chk env (env.kind = Rx_stuff && env.st.rxbit && not env.st.stuff_err) "receive stuff slot: RXBIT kept, no error";
  i.vis <- 1;
  for _k = 1 to 4 do
    tick env
  done;
  chk env (env.kind = Rx_stuff && env.st.stuff_err) "a stuff bit other than INSVAL sets STUFF_ERR";
  step ~word:clr_pkt_w env;
  chk env (not env.st.stuff_err) "CTL CLR_PKT clears STUFF_ERR"
;;

(* transmit [bits] as data slots, then OUTCRC n; returns the CRC bits emitted on VP_A (vpin 0) *)
let send_crc env bits n =
  List.iter
    (fun b ->
      send env b;
      tick env)
    bits;
  step ~word:(Core_ref.outcrc (n - 1)) env;
  let got = ref [] in
  for _k = 1 to n do
    tick env;
    chk env (env.kind = Crc) "CRC slot";
    got := Option.value (wrote env 0) ~default:false :: !got
  done;
  chk env (env.st.tx_ph = 0 && not env.st.crc_p) "the CRC phase ends";
  List.rev !got
;;

(* crc: §6.9.1-6.9.4, §6.5.4, rows 2 and 4 of §6.5.2, RD-85 *)
let group_crc env =
  let i = env.i in
  i.be_pins <- pins ~a:0 ~b:0 ();
  (* USB CRC5 (§6.9.3): poly 0x05, init 0x1F, xorout 0x1F, residual 0x0C, MSB out *)
  let usb5 what input want =
    i.be_ctl <- be ~tx:true ~crc:true ();
    i.be_fmt <- fmt ~msb:true ~w:5 ();
    i.crc_poly <- 0x05;
    i.crc_init <- 0x1F;
    i.crc_xorout <- 0x1F;
    i.crc_resid <- 0x0C;
    step ~word:crc_init_w env;
    let got = send_crc env (bits_of input) 5 in
    chk env (bstr got = want) (Printf.sprintf "CRC5 %s: %s (§6.9.3: %s)" what (bstr got) want);
    (* receive the same 16 bits: CRC_OK *)
    i.be_ctl <- be ~rx:true ~crc:true ();
    step ~word:crc_init_w env;
    List.iter
      (fun b ->
        i.vis <- b2i b;
        tick env)
      (bits_of input @ got);
    chk env env.st.crc_ok (Printf.sprintf "CRC5 %s received: CRC_OK (residual 0x0C)" what);
    step ~word:clr_pkt_w env;
    chk env (not env.st.crc_ok) "CLR_PKT clears CRC_OK"
  in
  usb5 "SOF 0x710" "00001000111" "10100";
  usb5 "SOF 0x001" "10000000000" "10111";
  usb5 "SETUP 0x15/0xE" "10101000111" "10111";
  usb5 "OUT 0x3A/0xA" "01011100101" "11100";
  usb5 "IN 0x70/0x4" "00001110010" "01110";
  (* USB CRC16 (§6.9.3): poly 0x8005, init 0xFFFF, xorout 0xFFFF, residual 0x800D; bytes LSb first *)
  let usb16 what bytes want =
    i.be_ctl <- be ~tx:true ~crc:true ();
    i.be_fmt <- fmt ~msb:true ~w:16 ();
    i.crc_poly <- 0x8005;
    i.crc_init <- 0xFFFF;
    i.crc_xorout <- 0xFFFF;
    i.crc_resid <- 0x800D;
    step ~word:crc_init_w env;
    let input = List.concat_map (fun b -> List.init 8 (fun k -> bit b k)) bytes in
    let got = send_crc env input 16 in
    chk env (bstr got = want) (Printf.sprintf "CRC16 %s: %s (§6.9.3: %s)" what (bstr got) want);
    i.be_ctl <- be ~rx:true ~crc:true ();
    step ~word:crc_init_w env;
    List.iter
      (fun b ->
        i.vis <- b2i b;
        tick env)
      (input @ got);
    chk env env.st.crc_ok (Printf.sprintf "CRC16 %s received: CRC_OK (residual 0x800D)" what)
  in
  usb16 "DATA0 00 01 02 03" [ 0x00; 0x01; 0x02; 0x03 ] "1111011101011110";
  usb16 "DATA1 23 45 67 89" [ 0x23; 0x45; 0x67; 0x89 ] "0111000000111000";
  usb16 "DATA0 empty" [] "0000000000000000";
  (* parity (§6.9.4): W = 1, POLY = 1; even parity of 0xA7 (five ones) is 1; n = 1 *)
  i.be_ctl <- be ~tx:true ~crc:true ();
  i.be_fmt <- fmt ~w:1 ();
  i.crc_poly <- 1;
  i.crc_init <- 0;
  i.crc_xorout <- 0;
  step ~word:crc_init_w env;
  let got = send_crc env (List.init 8 (fun k -> bit 0xA7 k)) 1 in
  chk env (got = [ true ]) "even parity of 0xA7: 1";
  (* n < W and n > W, LSB out (CRC_MSB_OUT = 0): R[0] first, R >> 1; after W slots zeros follow *)
  i.be_fmt <- fmt ~w:5 ();
  i.crc_poly <- 0x05;
  i.crc_init <- 0x16;
  i.crc_xorout <- 0x00;
  step ~word:crc_init_w env;
  let got = send_crc env [] 3 in
  chk env (bstr got = "011") (Printf.sprintf "n = 3 < W = 5, LSB out of 0x16: %s (011)" (bstr got));
  chk env (env.st.crc = 0x02) (Printf.sprintf "the rest stays in CRC_R: %x (0x02)" env.st.crc);
  step ~word:crc_init_w env;
  let got = send_crc env [] 7 in
  chk env (bstr got = "0110100") (Printf.sprintf "n = 7 > W = 5: %s (0110100)" (bstr got));
  (* XOROUT once, at the first CRC slot (§6.5.4); W = 4: CRC_W masks the register (§6.9.1) *)
  i.be_fmt <- fmt ~msb:true ~w:4 ();
  i.crc_init <- 0xFFF5;
  i.crc_xorout <- 0xFFF3;
  step ~word:crc_init_w env;
  let got = send_crc env [] 4 in
  chk env (bstr got = "0110") (Printf.sprintf "W = 4, init 0x5 xor 0x3 = 0x6 MSB out: %s (0110)" (bstr got));
  (* the first CRC slot does not consume an unmarked TXHOLD (row 4 before row 5) *)
  i.be_fmt <- fmt ~msb:true ~w:5 ();
  step ~word:crc_init_w env;
  step ~word:(Core_ref.outcrc 1) env;
  send env true;
  tick env;
  chk env (env.kind = Crc && env.st.txv) "an OUTCRC before an unmarked OUTB: the CRC slot first, TXHOLD kept";
  tick env;
  tick env;
  chk env (env.kind = Data && not env.st.txv) "then the data bit";
  (* stuffing inside the CRC phase: a stuff slot leaves SLOT_CNT; TX_EN = 0 suspends the phase *)
  i.be_ctl <- be ~tx:true ~crc:true ~stuff:true ();
  i.be_fmt <- fmt ~msb:true ~w:16 ~run:0 ~runval:true ();
  i.crc_init <- 0xFFFF;
  i.crc_xorout <- 0;
  step ~word:be_reset_w env;
  step ~word:crc_init_w env;
  tick env;
  step ~word:(Core_ref.outcrc 7) env;
  tick env;
  chk env (env.kind = Crc && env.st.tx_ph = 3 && env.st.slot = 6) "first CRC slot of 8: SLOT_CNT 6";
  tick env;
  chk env (env.kind = Stuff && env.st.slot = 6 && env.st.tx_ph = 3) "a stuff slot in the CRC phase keeps SLOT_CNT";
  i.be_ctl <- 0;
  tick env;
  chk env (env.kind = No_dir && env.st.tx_ph = 3 && env.st.slot = 6) "TX_EN = 0 suspends the CRC phase";
  i.be_ctl <- be ~tx:true ~crc:true ~stuff:true ();
  for _k = 1 to 40 do
    tick env
  done;
  chk env (env.st.tx_ph = 0) "the CRC phase ends after 8 CRC slots"
;;

(* req: §6.4.2 step 2, RD-15, §6.5.5 (RD-33, R-F3), §4.17, §4.18 *)
let group_req env =
  let i = env.i in
  i.be_ctl <- be ~tx:true ~crc:true ();
  i.be_fmt <- fmt ~w:8 ();
  i.crc_init <- 0xA5;
  i.crc_resid <- 0xA5;
  (* accumulation: two requests in two cycles without a tick, applied by the next tick *)
  step ~word:crc_init_w env;
  step ~word:be_reset_w env;
  chk env (env.st.rq_init && env.st.rq_ber && env.st.crc = 0) "two pending requests";
  tick env;
  chk env ((not env.st.rq_init) && (not env.st.rq_ber) && env.st.crc = 0xA5 && env.st.crc_ok) "applied at the tick; CRC_OK event";
  (* a request retiring in a tick cycle is applied at the next tick *)
  i.crc_init <- 0x3C;
  step ~tick:true ~word:crc_init_w env;
  chk env (env.st.rq_init && env.st.crc = 0xA5) "CRC_INIT in a tick cycle: still pending";
  tick env;
  chk env (env.st.crc = 0x3C && not env.st.crc_ok) "applied at the next tick";
  (* CLR_PKT against an event in the same cycle: the event wins (§6.9.2) *)
  i.crc_resid <- 0x3C;
  step ~word:crc_init_w env;
  step ~tick:true ~word:clr_pkt_w env;
  chk env env.st.crc_ok "CLR_PKT and a CRC_OK event in one cycle: the event wins";
  (* BE_RESET derivations: transmit from out[VP_A]; pair K -> 1, J -> 0; receive from VIS[VP_B]; neither: transmit *)
  let ber what ~ctl ~pinsv ~vout ~vis want =
    i.be_ctl <- ctl;
    i.be_pins <- pinsv;
    i.vout <- vout;
    i.vis <- vis;
    step ~word:be_reset_w env;
    tick env;
    chk env (env.st.nrzi = want && env.st.scnt = 0) (Printf.sprintf "BE_RESET %s: NRZI_ST %b" what env.st.nrzi)
  in
  ber "transmit single-ended, out[2] 1" ~ctl:(be ~tx:true ()) ~pinsv:(pins ~a:2 ~b:1 ()) ~vout:0x4 ~vis:0x2 true;
  ber "transmit single-ended, out[2] 0" ~ctl:(be ~tx:true ()) ~pinsv:(pins ~a:2 ~b:1 ()) ~vout:0x0 ~vis:0x2 false;
  ber "transmit pair K" ~ctl:(be ~tx:true ()) ~pinsv:(pins ~a:2 ~b:1 ~diff:true ()) ~vout:0x4 ~vis:0 true;
  ber "transmit pair SE1" ~ctl:(be ~tx:true ()) ~pinsv:(pins ~a:2 ~b:1 ~diff:true ()) ~vout:0x6 ~vis:0 false;
  ber "receive single-ended VIS[1] 1" ~ctl:(be ~rx:true ()) ~pinsv:(pins ~a:2 ~b:1 ()) ~vout:0 ~vis:0x2 true;
  ber "receive pair K" ~ctl:(be ~rx:true ()) ~pinsv:(pins ~a:2 ~b:1 ~diff:true ()) ~vout:0 ~vis:0x4 true;
  ber "receive pair J" ~ctl:(be ~rx:true ()) ~pinsv:(pins ~a:2 ~b:1 ~diff:true ()) ~vout:0x4 ~vis:0x2 false;
  ber "receive pair SE0 (a no-bit slot keeps it): 0, not the latches' K" ~ctl:(be ~rx:true ()) ~pinsv:(pins ~a:2 ~b:1 ~diff:true ()) ~vout:0x4 ~vis:0x0 false;
  ber "TX_EN = RX_EN = 0: transmit derivation" ~ctl:0 ~pinsv:(pins ~a:2 ~b:1 ()) ~vout:0x4 ~vis:0 true;
  ber "TX_EN = RX_EN = 1: transmit derivation" ~ctl:(be ~tx:true ~rx:true ()) ~pinsv:(pins ~a:2 ~b:1 ()) ~vout:0 ~vis:0x2 false;
  i.vout <- 0;
  i.vis <- 0;
  i.be_pins <- pins ();
  (* OUTCRC pending through a CRC phase: latched only at a tick with TX_PH = 0 (R-F2) *)
  i.be_ctl <- be ~tx:true ~crc:true ();
  i.be_fmt <- fmt ~w:8 ();
  step ~word:(Core_ref.outcrc 2) env;
  tick env;
  chk env (env.st.tx_ph = 3 && env.st.slot = 1 && env.st.rq_oc = 0) "OUTCRC 3 latched: TX_PH 3";
  step ~word:(Core_ref.outcrc 1) env;
  tick env;
  tick env;
  chk env (env.st.tx_ph = 0 && env.st.rq_oc = 16 + 1) "an OUTCRC retiring in the CRC phase stays pending";
  tick env;
  chk env (env.st.tx_ph = 3 && env.st.rq_oc = 0 && env.st.slot = 0) "and is latched at the next tick with TX_PH 0";
  tick env;
  chk env (env.st.tx_ph = 0) "two slots";
  (* OUTCRC and BE_RESET at one tick in the CRC phase: BE_RESET ends the phase; the OUTCRC waits for TX_PH = 0 *)
  step ~word:(Core_ref.outcrc 3) env;
  tick env;
  step ~word:be_reset_w env;
  step ~word:(Core_ref.outcrc 0) env;
  tick env;
  chk env (env.st.tx_ph = 0 && env.st.rq_oc = 16 && not env.st.crc_p) "BE_RESET in the CRC phase: phase ended, OUTCRC pending";
  tick env;
  chk env (env.kind = Crc && env.st.tx_ph = 0 && env.st.rq_oc = 0) "the OUTCRC 1 then";
  (* PKT_MODE = 1 (F1): the packet requests and an OUTCRC are discarded at the tick; PKT_TX_END marks F *)
  i.be_pins <- pins ~pkt:true ();
  step ~word:(ctl 1 0x04) env;
  step ~word:(ctl 1 0x08) env;
  step ~word:(Core_ref.outcrc 0) env;
  chk env (env.st.rq_start && env.st.rq_end && env.st.rq_oc = 16) "packet requests pending";
  tick env;
  chk env ((not env.st.rq_start) && (not env.st.rq_end) && env.st.rq_oc = 0 && not env.st.crc_p) "discarded at the tick";
  send env true;
  step ~word:(ctl 1 0x08) env;
  chk env env.st.txf "PKT_TX_END with PKT_MODE = 1 marks F";
  i.be_pins <- pins ();
  step ~word:(ctl 1 0x08) env;
  tick env;
  chk env (not env.st.rq_end) "PKT_TX_END with PKT_MODE = 0: discarded";
  (* CRC_INIT with PKT_MODE = 1 loads CRC_R (mask of CRC_W) but does not recompute CRC_OK (§6.5.5, §6.9.2) *)
  i.be_fmt <- fmt ~w:8 ();
  i.crc_init <- 0x5A;
  i.crc_resid <- 0x5A;
  step ~word:crc_init_w env;
  tick env;
  chk env (env.st.crc = 0x5A && env.st.crc_ok) "generic CRC_INIT = RESID: CRC_OK 1";
  i.be_pins <- pins ~pkt:true ();
  i.crc_init <- 0x1C3;
  step ~word:crc_init_w env;
  tick env;
  chk env (env.st.crc = 0xC3 && env.st.crc_ok) "packet-mode CRC_INIT: CRC_R 0xC3 (8-bit mask), CRC_OK kept 1";
  step ~word:clr_pkt_w env;
  chk env (not env.st.crc_ok) "CLR_PKT (packet mode) clears CRC_OK";
  i.crc_resid <- 0x3C;
  i.crc_init <- 0x13C;
  step ~word:crc_init_w env;
  tick env;
  chk env (env.st.crc = 0x3C && not env.st.crc_ok) "packet-mode CRC_INIT = RESID: CRC_R 0x3C, CRC_OK stays 0";
  i.be_pins <- pins ()
;;

(* rx: §6.6, §6.10.1 *)
let group_rx env =
  let i = env.i in
  i.be_ctl <- be ~rx:true ();
  i.be_pins <- pins ~a:3 ~b:1 ();
  let rx what vis want =
    i.vis <- vis;
    tick env;
    chk env (env.kind = Rx_data && env.st.rxbit = want) (Printf.sprintf "%s: RXBIT %b" what env.st.rxbit)
  in
  rx "single-ended VIS[1] 1" 0x2 true;
  rx "single-ended VIS[1] 0" 0xD false;
  (* NRZI decode: no transition 1, transition 0 *)
  i.be_ctl <- be ~rx:true ~nrzi:true ();
  rx "NRZI from 0 to 0" 0x0 true;
  rx "NRZI 0 to 1" 0x2 false;
  rx "NRZI 1 to 1" 0x2 true;
  rx "NRZI 1 to 0" 0x0 false;
  (* pair (VP_A 3, VP_B 1): K -> 1, J -> 0, SE0/SE1 no bit (owned, nothing else) *)
  i.be_ctl <- be ~rx:true ();
  i.be_pins <- pins ~a:3 ~b:1 ~diff:true ();
  rx "pair K" 0x8 true;
  rx "pair J" 0x2 false;
  i.vis <- 0x0;
  chk env (out env "engine_owned" = 0) "(engine_owned is read before the tick)";
  tick env;
  chk env (env.kind = Rx_nobit && out env "engine_owned" = 1 && not env.st.rxbit) "pair SE0: no-bit slot";
  i.vis <- 0xA;
  tick env;
  chk env (env.kind = Rx_nobit) "pair SE1: no-bit slot";
  (* NRZI_ST: updated by data and stuff slots, not by a no-bit slot (R-F5) *)
  i.be_ctl <- be ~rx:true ~nrzi:true ~stuff:true ();
  i.be_fmt <- fmt ~run:0 ~runval:true ~insval:false ();
  step ~word:be_reset_w env;
  i.vis <- 0x2;
  tick env;
  chk env (env.kind = Rx_data && not env.st.nrzi) "BE_RESET with J: NRZI_ST 0; J again: data 1, NRZI_ST 0";
  i.vis <- 0x8;
  tick env;
  chk env (env.kind = Rx_stuff && env.st.nrzi && not env.st.stuff_err) "stuff slot (K, a transition, 0 = INSVAL): NRZI_ST <- 1";
  i.vis <- 0x0;
  tick env;
  chk env (env.kind = Rx_nobit && env.st.nrzi) "SE0: NRZI_ST kept"
;;

(* clkrec: §6.11, RD-31, RD-32, R-F4 *)
let group_clkrec env =
  let i = env.i in
  i.nco_ctl <- 1;
  i.be_ctl <- be ~rx:true ();
  i.be_pins <- pins ~a:0 ~b:2 ();
  let ph what vis vis_prev want =
    i.vis <- vis;
    i.vis_prev <- vis_prev;
    step env;
    chk env (out env "rephase" = b2i want) (Printf.sprintf "%s: rephase %b" what want)
  in
  ph "single-ended edge on VIS[2]" 0x4 0x0 true;
  ph "single-ended, no edge" 0x4 0x4 false;
  ph "an edge on another vpin" 0x1 0x0 false;
  i.nco_ctl <- 0;
  ph "CLKREC_EN = 0" 0x4 0x0 false;
  i.nco_ctl <- 1;
  i.be_ctl <- be ~tx:true ~rx:true ();
  ph "TX_EN = 1" 0x4 0x0 false;
  i.be_ctl <- be ~rx:true ();
  i.be_pins <- pins ~a:0 ~b:2 ~pkt:true ();
  (* expectation changed in step F2: packet-mode clock recovery is forced on (isa §6.11; hw/README.md 18.10.6) *)
  ph "PKT_MODE = 1: forced on" 0x4 0x0 true;
  (* pair: (J or K) and the state differs from LAST_JK; LAST_JK follows J/K in every running cycle *)
  i.be_pins <- pins ~a:0 ~b:2 ~diff:true ();
  ph "pair J with LAST_JK 0" 0x4 0x4 false;
  ph "pair K with LAST_JK 0" 0x1 0x4 true;
  chk env env.st.last_jk "LAST_JK <- 1 at K";
  ph "pair K again" 0x1 0x1 false;
  ph "pair SE0" 0x0 0x1 false;
  chk env env.st.last_jk "SE0 keeps LAST_JK";
  ph "pair SE1" 0x5 0x0 false;
  i.halted <- true;
  ph "pair J while halted (the NCO gates rephase, R-F4)" 0x4 0x0 true;
  chk env env.st.last_jk "LAST_JK held while halted";
  i.halted <- false;
  ph "pair J running" 0x4 0x4 true;
  chk env (not env.st.last_jk) "LAST_JK <- 0 at J"
;;

(* owned: §6.4.1, from the state of the cycle, never from tick *)
let group_owned env =
  let i = env.i in
  let ow what want =
    let o = out env "engine_owned" in
    chk env (o = b2i want) (Printf.sprintf "%s: engine_owned %d" what o)
  in
  i.be_ctl <- be ~tx:true ~stuff:true ~crc:true ();
  i.be_fmt <- fmt ~run:0 ~runval:true ~w:4 ();
  step ~word:be_reset_w env;
  ow "no tick" false;
  send env true;
  ow "TXHOLD valid: a data slot follows" false;
  tick env;
  ow "the data slot's cycle" false;
  step env;
  ow "STUFF_CNT = N: a stuff slot is due" true;
  tick env;
  ow "the stuff slot's cycle" true;
  step env;
  ow "hold" false;
  step ~word:(Core_ref.outcrc 0) env;
  step env;
  ow "an OUTCRC pending at TX_PH 0: a tick here is the first CRC slot" true;
  tick env;
  ow "the first CRC slot's cycle (owned when the tick comes)" true;
  step env;
  ow "after the CRC phase" false;
  step ~txh:(true, true) env;
  step env;
  ow "an idle slot due" false;
  tick env;
  i.be_ctl <- be ~rx:true ~stuff:true ();
  i.be_pins <- pins ~a:1 ~b:0 ~diff:true ();
  step ~word:be_reset_w env;
  i.vis <- 0x0;
  step env;
  ow "receive SE0" true;
  i.vis <- 0x1;
  step env;
  ow "receive J, no stuff due" false;
  i.be_ctl <- 0;
  i.vis <- 0x0;
  step env;
  ow "no direction, SE0" false
;;

(* b1: section 18.7: every register classifies, the MAPPING names exist, B1 holds without a tick (checked every cycle
   by [cycle]; here with random inputs and rare ticks) *)
let group_b1 env =
  let traced = (Cyclesim.traced env.sim).Cyclesim.Traced.internal_signals in
  let strip n =
    match String.rindex_opt n '$' with
    | Some k -> String.sub n (k + 1) (String.length n - k - 1)
    | None -> n
  in
  let nregs = ref 0 in
  List.iter
    (fun (s : Cyclesim.Traced.internal_signal) ->
      match Cyclesim.lookup_reg env.sim s with
      | None -> ()
      | Some _ ->
        incr nregs;
        let names = List.map strip s.Cyclesim.Traced.mangled_names in
        chk env
          (List.exists (fun n -> Engine.classify ~index:0 n <> None) names)
          (Printf.sprintf "register %s is in no class of section 18.7" (String.concat "," names)))
    traced;
  (* expectation changed in step F2: 19 + the 15 packet registers of hw/README.md 18.10.8 *)
  chk env (!nregs = 34) (Printf.sprintf "%d registers (F2 builds 34)" !nregs);
  List.iter
    (fun (n, _) -> chk env (Lookup.value env.sim ("core0_" ^ n) <> None) ("MAPPING name core0_" ^ n))
    (regs ~has_pkt:env.has_pkt env.st);
  List.iter
    (fun n -> chk env (Engine.classify ~index:0 ("core0_" ^ n) = Some "B1") (n ^ " is B1"))
    (b1_names ~has_pkt:env.has_pkt);
  (* step F2: the packet registers of the RTL's list are those of hw/README.md 18.10.8 *)
  chk env
    (List.sort compare Engine.packet_regs = List.sort compare packet_names)
    ("Engine.packet_regs: " ^ String.concat " " Engine.packet_regs);
  let i = env.i in
  let r = env.rng in
  for _k = 1 to 3000 do
    i.be_ctl <- Random.State.int r 32;
    i.be_pins <- Random.State.int r 64 (* step F2: packet mode included *);
    i.pkt_cfg <- Random.State.int r 4;
    i.pkt_ctl <- Random.State.int r 2;
    i.isr <- Random.State.int r 0x10000;
    i.isr_cnt <- Random.State.int r 17;
    i.be_fmt <- Random.State.int r 1024;
    i.vis <- Random.State.int r 16;
    i.vis_prev <- Random.State.int r 16;
    i.crc_poly <- Random.State.int r 0x10000;
    i.crc_init <- Random.State.int r 0x10000;
    let word = if Random.State.int r 4 = 0 then Some (ctl (Random.State.int r 2) (1 + Random.State.int r 15)) else None in
    step ~tick:(Random.State.int r 10 = 0) ?txh:(if Random.State.bool r then Some (Random.State.bool r, false) else None) ?word env
  done
;;

(* ------------------------------------------------------------------------------------------------ *)
(* packet mode (step F2, hw/README.md 18.10; isa §6.12, §6.13; checklist 04s sections 13, 14)          *)

let pkt_start_w = ctl 1 0x04
let pkt_end_w = ctl 1 0x08

(* the line on VIS with VP_A = vpin 0 (D+) and VP_B = vpin 1 (D-) (§6.10.1: J = D- high, K = D+ high) *)
let vj = 0x2
let vk = 0x1
let vse0 = 0x0

let vis_of = function
  | 'K' -> vk
  | 'J' -> vj
  | '0' -> vse0
  | _ -> 0x3
;;

(* the pair written to vpins 0, 1 by the last cycle: K, J, 0 (SE0), 1 (SE1); - no write; ? one pin only *)
let pair_w env =
  let we = out env "out_we" land 3
  and v = out env "out_val" land 3 in
  if we = 0
  then '-'
  else if we <> 3
  then '?'
  else (
    match v with
    | 1 -> 'K'
    | 2 -> 'J'
    | 0 -> '0'
    | _ -> '1')
;;

(* vpin 0 alone (DIFF = 0): 1, 0; - no write; ? another pin written *)
let a_w env =
  match out env "out_we" land 0xF with
  | 0 -> '-'
  | 1 -> if out env "out_val" land 1 = 1 then '1' else '0'
  | _ -> '?'
;;

(* USB on vpins 0/1 in packet mode; SE0_MIN 2; the line idle J *)
let usb ?(diff = true) ?(tx = true) ?(rx = true) env =
  let i = env.i in
  i.be_ctl <- be ~tx ~rx ();
  i.be_pins <- pins ~a:0 ~b:1 ~diff ~pkt:true ();
  i.pkt_cfg <- 2;
  i.vis <- vj;
  i.vis_prev <- vj
;;

(* the test's own USB stream from the isa text (§6.7, §6.8, §6.9.3; 04s 10.3): fields LSB first; the class CRCs
   (MSb first, inverted; checked against the official vectors in group ptx); stuffing from the start of SYNC (after
   six 1s a 0; [bad]: the index of a stuff bit sent as 1, a stuff error); NRZI levels from J *)
let lsb v n = List.init n (fun k -> bit v k)
let bytes_bits l = List.concat_map (fun b -> lsb b 8) l
let sync = lsb 0x80 8

let crc_bits ~w ~poly ~init bits =
  let m = (1 lsl w) - 1 in
  let r = List.fold_left (fun r b -> ((r lsl 1) land m) lxor if bit r (w - 1) <> b then poly else 0) init bits in
  List.init w (fun k -> bit (r lxor m) (w - 1 - k))
;;

let crc5 = crc_bits ~w:5 ~poly:0x05 ~init:0x1F
let crc16 = crc_bits ~w:16 ~poly:0x8005 ~init:0xFFFF

(* a token's PID and 11 payload bits, a data packet's PID and bytes; [_wire] adds the CRC *)
let tok_body pid v = lsb pid 8 @ lsb v 11
let tok_wire pid v = tok_body pid v @ crc5 (lsb v 11)
let dat_body pid l = lsb pid 8 @ bytes_bits l
let dat_wire pid l = dat_body pid l @ crc16 (bytes_bits l)

let stuff ?(bad = -1) bits =
  let rec go acc run k = function
    | [] -> List.rev acc, run
    | b :: t as l ->
      if run = 6 then go ((k = bad) :: acc) 0 (k + 1) l else go (b :: acc) (if b then run + 1 else 0) k t
  in
  go [] 0 0 bits
;;

let nrzi_line bits =
  let _, acc =
    List.fold_left
      (fun (lv, acc) b ->
        let lv = if b then lv else not lv in
        lv, (if lv then 'K' else 'J') :: acc)
      (false, [])
      bits
  in
  String.of_seq (List.to_seq (List.rev acc))
;;

(* the pair per tick of a transmit of [wire] (SYNC, NRZI, stuffing, a stuff bit before the EOP when the run is six),
   the EOP SE0 SE0 J and the release slot (no write) *)
let tx_line wire =
  let st, run = stuff (sync @ wire) in
  nrzi_line (if run = 6 then st @ [ false ] else st) ^ "00J-"
;;

(* the firmware of a transmit (04s 13.1): CTL PKT_TX_START, the first OUTB, one OUTB after each data slot, CTL
   PKT_TX_END after the last; one idle cycle before each tick. Returns what [w] reads per tick and the slots, up to the
   release slot (bounded: 600 ticks, fails at the bound). *)
let send_packet ?(w = pair_w) env body =
  let pending = ref body in
  let next () =
    match !pending with
    | b :: t ->
      pending := t;
      send env b;
      true
    | [] -> false
  in
  step ~word:pkt_start_w env;
  let ended = ref (not (next ())) in
  if !ended then step ~word:pkt_end_w env;
  let line = Buffer.create 80 in
  let kinds = ref [] in
  let k = ref 0 in
  while env.kind <> P_release && !k < 600 do
    incr k;
    step env;
    tick env;
    Buffer.add_char line (w env);
    kinds := env.kind :: !kinds;
    if env.kind = P_data && (not (next ())) && not !ended
    then (
      step ~word:pkt_end_w env;
      ended := true)
  done;
  chk env (env.kind = P_release) "send_packet: no release slot within 600 ticks";
  Buffer.contents line, List.rev !kinds
;;

(* tick until TX_PH = 0 (bounded: 80 ticks, fails at the bound) *)
let finish env =
  let k = ref 0 in
  while env.st.tx_ph <> 0 && !k < 80 do
    incr k;
    tick env
  done;
  chk env (env.st.tx_ph = 0) "the transmit ends within 80 ticks"
;;

let count k l = List.length (List.filter (( = ) k) l)

(* ptx: §6.12, 18.10.5; 04s 13 *)
let group_ptx env =
  let i = env.i in
  (* the test's CRCs against the official vectors (isa §6.9.3, 04s 10.3) *)
  let vec what got want = chk env (bstr got = want) (Printf.sprintf "%s: %s (isa: %s)" what (bstr got) want) in
  vec "CRC5 SOF 0x710" (crc5 (lsb 0x710 11)) "10100";
  vec "CRC5 SOF 0x001" (crc5 (lsb 0x001 11)) "10111";
  vec "CRC5 SETUP 0x15/0xE" (crc5 (lsb (0x15 lor (0xE lsl 7)) 11)) "10111";
  vec "CRC5 OUT 0x3A/0xA" (crc5 (lsb (0x3A lor (0xA lsl 7)) 11)) "11100";
  vec "CRC5 IN 0x70/0x4" (crc5 (lsb (0x70 lor (0x4 lsl 7)) 11)) "01110";
  vec "CRC16 DATA0 00 01 02 03" (crc16 (bytes_bits [ 0; 1; 2; 3 ])) "1111011101011110";
  vec "CRC16 DATA1 23 45 67 89" (crc16 (bytes_bits [ 0x23; 0x45; 0x67; 0x89 ])) "0111000000111000";
  vec "CRC16 DATA0 empty" (crc16 []) "0000000000000000";
  (* the handshake reply of 04s 13.3, tick by tick *)
  usb env;
  step ~word:pkt_start_w env;
  chk env env.st.rq_start "CTL PKT_TX_START pending";
  let pid = lsb 0xD2 8 in
  send env (List.hd pid);
  step env;
  let line = Buffer.create 24 in
  let t () =
    tick env;
    Buffer.add_char line (pair_w env)
  in
  t ();
  chk
    env
    (env.kind = P_sync
     && out env "oe_we" = 3
     && out env "oe_val" = 3
     && out env "engine_owned" = 1
     && env.st.tx_ph = 1
     && env.st.slot = 6
     && env.st.txv)
    "s0: the first SYNC slot (owned), OE <- 1 on both pins, TX_PH SYNC, SLOT_CNT 6, TXHOLD kept";
  for _k = 1 to 7 do
    t ();
    chk env (env.kind = P_sync && out env "oe_we" = 0) "s1-s7: SYNC slots"
  done;
  chk env (env.st.tx_ph = 2 && env.st.slot = 0 && env.st.scnt = 1 && env.st.txv) "after s7: DATA, SLOT_CNT 0, STUFF_CNT 1";
  List.iteri
    (fun k b ->
      if k > 0 then send env b;
      step env;
      t ();
      chk env (env.kind = P_data && out env "engine_owned" = 0 && not env.st.txv) "s8-s15: data slots (delivered)";
      if k = 0 then chk env (env.st.txcls = 0) "s8: TXCLS[0] <- 0";
      if k = 1 then chk env (env.st.txcls = 2) "s9: TXCLS 10 (handshake)")
    pid;
  chk env (env.st.slot = 8 && env.st.crc = 0) "s15: SLOT_CNT 8; a handshake loads no CRC";
  step ~word:pkt_end_w env;
  chk env env.st.rq_end "CTL PKT_TX_END pending";
  t ();
  chk
    env
    (env.kind = P_first_eop && out env "engine_owned" = 1 && env.st.tx_ph = 4 && env.st.slot = 1 && not env.st.end_p)
    "s16: row 4, the first EOP slot (SE0), TX_PH EOP, SLOT_CNT 1, END_P 0";
  t ();
  t ();
  chk env (env.st.tx_ph = 6 && env.st.slot = 0) "s18: J, then RELEASE";
  t ();
  chk
    env
    (env.kind = P_release && out env "oe_we" = 3 && out env "oe_val" = 0 && env.st.tx_ph = 0)
    "s19: the release slot, OE <- 0 on both pins, TX_PH IDLE";
  t ();
  chk env (env.kind = P_rx_hunt && out env "engine_owned" = 0) "s20: a receive slot (delivered)";
  chk
    env
    (Buffer.contents line = "KJKJKJKKJJKJJKKK00J--")
    (Printf.sprintf "ACK pair per tick %s (04s 13.3: KJKJKJKK JJKJJKKK 00J -)" (Buffer.contents line));
  (* tokens and data with the class CRC (RD-87: inverted, MSb first), stuffing, the PID class *)
  let pk what ?(w = pair_w) ?want body wire =
    let line, kinds = send_packet ~w env body in
    let want = Option.value want ~default:(tx_line wire) in
    chk env (line = want) (Printf.sprintf "%s: per tick %s (want %s)" what line want);
    kinds
  in
  let kinds = pk "SETUP 0x15/0xE" (tok_body 0x2D (0x15 lor (0xE lsl 7))) (tok_wire 0x2D (0x15 lor (0xE lsl 7))) in
  chk env (count P_first_pcrc kinds = 1 && count P_pcrc kinds = 4) "token: 5 PCRC slots (the first by row 4)";
  let kinds = pk "DATA0 00 01 02 03" (dat_body 0xC3 [ 0; 1; 2; 3 ]) (dat_wire 0xC3 [ 0; 1; 2; 3 ]) in
  chk env (count P_first_pcrc kinds = 1 && count P_pcrc kinds = 15) "data: 16 PCRC slots";
  let kinds = pk "DATA0 empty" (dat_body 0xC3 []) (dat_wire 0xC3 []) in
  chk env (count P_pcrc kinds = 15) "empty data: the 16 CRC bits 0";
  let kinds = pk "DATA1 FF FF 7E" (dat_body 0x4B [ 0xFF; 0xFF; 0x7E ]) (dat_wire 0x4B [ 0xFF; 0xFF; 0x7E ]) in
  chk env (count P_stuff kinds >= 4) "stuff slots in DATA";
  (* a stuff slot before the EOP: the run is six after the last CRC bit (RD-85 (c)), found among the OUT tokens *)
  let rec find v =
    if v >= 2048
    then None
    else if snd (stuff (sync @ tok_wire 0xE1 v)) = 6
    then Some v
    else find (v + 1)
  in
  (match find 0 with
   | None -> chk env false "no OUT token ends with a run of six (bounded search)"
   | Some v ->
     let kinds = pk (Printf.sprintf "OUT token 0x%03x" v) (tok_body 0xE1 v) (tok_wire 0xE1 v) in
     let rec before_eop = function
       | a :: b :: P_eop :: _ when b = P_stuff -> Some a
       | _ :: t -> before_eop t
       | [] -> None
     in
     chk env (before_eop kinds = Some P_pcrc) "the last PCRC slot, a stuff slot, then the EOP");
  (* no CRC: a run of six at the end of the PID, a stuff slot before row 4 *)
  let kinds = pk "PID 0xFC (special, ends with six 1s)" (lsb 0xFC 8) (lsb 0xFC 8) in
  let rec before_first = function
    | P_stuff :: P_first_eop :: _ -> true
    | _ :: t -> before_first t
    | [] -> false
  in
  chk env (before_first kinds) "a stuff slot before the first EOP slot";
  (* PKT_TX_END before the PID is complete: no CRC, the EOP *)
  let kinds = pk "PKT_TX_END after 3 PID bits" (lsb 0xC3 3) (lsb 0xC3 3) in
  chk env (count P_data kinds = 3 && count P_first_eop kinds = 1 && count P_pcrc kinds = 0) "3 data slots, then the EOP";
  (* the packet-idle discard (§6.12.5): a tick with TX_PH IDLE discards a valid TXHOLD, whatever TX_EN *)
  send env true;
  tick env;
  chk env (env.kind = P_rx_hunt && not env.st.txv) "packet idle, receive slot: TXHOLD discarded";
  i.be_ctl <- 0;
  send env true;
  tick env;
  chk env (env.kind = P_idle && out env "engine_owned" = 0 && not env.st.txv) "packet idle, TX_EN = RX_EN = 0: discarded";
  i.be_ctl <- be ~tx:true ();
  send env true;
  tick env;
  chk env (env.kind = P_idle && not env.st.txv) "packet idle, TX_EN = 1, RX_EN = 0: discarded";
  i.be_ctl <- be ~tx:true ~rx:true ();
  (* DIFF = 0: only VP_A, with its pair value (K 1, J 0, SE0 0) *)
  usb ~diff:false env;
  ignore
    (pk "ACK single-ended" ~w:a_w ~want:"1010101100100111000-" (lsb 0xD2 8) (lsb 0xD2 8) : slot_kind list);
  (* VP_A = VP_B with DIFF: the VP_B value *)
  i.be_pins <- pins ~a:0 ~b:0 ~diff:true ~pkt:true ();
  step ~word:pkt_start_w env;
  send env true;
  tick env;
  chk env (out env "out_we" = 1 && out env "out_val" = 0) "VP_A = VP_B: s0 writes the VP_B value of K (0)";
  finish env;
  (* TX_PH = 3 with PKT_MODE = 1 (host error, R-F14): a transmit slot that changes nothing *)
  usb env;
  i.be_pins <- pins ~a:0 ~b:1 ~diff:true ();
  i.be_ctl <- be ~tx:true ~crc:true ();
  i.be_fmt <- fmt ~w:4 ();
  step ~word:(Core_ref.outcrc 3) env;
  tick env;
  chk env (env.st.tx_ph = 3) "generic CRC phase";
  i.be_pins <- pins ~a:0 ~b:1 ~diff:true ~pkt:true ();
  send env true;
  tick env;
  chk
    env
    (env.kind = P_ph3 && env.st.tx_ph = 3 && env.st.txv && out env "out_we" = 0 && out env "engine_owned" = 0)
    "PKT_MODE 1 at TX_PH 3: a delivered transmit slot that changes nothing";
  step ~word:be_reset_w env;
  tick env;
  chk env (env.st.tx_ph = 0) "BE_RESET ends TX_PH 3";
  i.be_fmt <- fmt ();
  i.be_ctl <- be ~tx:true ~rx:true ()
;;

(* into the DATA phase of a transmit with the PID bits [bits] sent *)
let to_data env bits =
  step ~word:pkt_start_w env;
  List.iteri
    (fun k b ->
      send env b;
      for _t = 1 to if k = 0 then 9 else 1 do
        tick env
      done)
    bits;
  chk env (env.st.tx_ph = 2 && env.kind = P_data) "in DATA after the data slots"
;;

(* abort: §6.12.4, 18.10.5 rows 3/5 with kind IDLE and 6; 04s 13.4 *)
let group_abort env =
  usb env;
  (* row 6: TXHOLD empty and no END_P *)
  to_data env [ false; true ];
  let lvl = pair_w env in
  step env;
  tick env;
  chk
    env
    (env.kind = P_underrun && out env "engine_owned" = 1 && out env "flag_set" = 1 && pair_w env = lvl)
    "row 6: the abort slot (owned) holds the line level, UNDERRUN set";
  chk env (env.st.tx_ph = 5 && env.st.slot = 5 && not env.st.txv) "TX_PH ABORT, SLOT_CNT 5";
  let sc = env.st.scnt
  and nz = env.st.nrzi in
  let l = Buffer.create 8 in
  for _k = 1 to 6 do
    tick env;
    Buffer.add_char l (pair_w env);
    chk env (env.kind = P_abort && out env "flag_set" = 0 && out env "engine_owned" = 1) "ABORT slots"
  done;
  chk
    env
    (Buffer.contents l = String.make 6 lvl && env.st.scnt = sc && env.st.nrzi = nz)
    (Printf.sprintf "seven slots of the level %c (%c + %s), STUFF_CNT and NRZI_ST kept" lvl lvl (Buffer.contents l));
  let l = Buffer.create 4 in
  for _k = 1 to 4 do
    tick env;
    Buffer.add_char l (pair_w env)
  done;
  chk env (Buffer.contents l = "00J-" && env.st.tx_ph = 0) ("then the EOP and the release: " ^ Buffer.contents l);
  (* row 5 with kind IDLE *)
  to_data env [ true ];
  step ~txh:(false, true) env;
  tick env;
  chk
    env
    (env.kind = P_underrun && out env "flag_set" = 1 && (not env.st.txv) && env.st.tx_ph = 5)
    "row 5 with kind IDLE: the abort, TXHOLD consumed";
  finish env;
  (* row 3 with kind IDLE (F marked by PKT_TX_END) and END_P latched at the same tick: END_P <- 0 *)
  to_data env [ true; false ];
  send env true;
  step ~word:pkt_end_w env;
  step ~txh:(true, true) env;
  chk env (env.st.txf && env.st.txidle && env.st.rq_end) "F kept by the overwrite of kind IDLE, PKT_TX_END pending";
  tick env;
  chk
    env
    (env.kind = P_underrun && (not env.st.end_p) && (not env.st.txv) && out env "flag_set" = 1)
    "row 3 with kind IDLE: the abort, END_P <- 0";
  finish env;
  chk env (not env.st.end_p) "END_P 0 after the aborted packet";
  (* an abort after the PID of a data packet: no CRC follows *)
  to_data env (lsb 0xC3 8);
  step env;
  tick env;
  chk env (env.kind = P_underrun) "abort after a complete data PID";
  finish env
;;

(* mon: the line monitor, 18.10.3, §6.13.2, RD-88, R-F8; 04s 14.1 *)
let group_mon env =
  let i = env.i in
  usb ~tx:false env;
  let hold v n =
    i.vis <- v;
    for _k = 1 to n do
      step env
    done
  in
  hold vj 3;
  i.pkt_cfg <- 22;
  hold vse0 21;
  chk env (env.st.se0_cnt = 21 && not env.st.eopq) "SE0_MIN 22: 21 SE0 cycles do not qualify";
  hold vj 1;
  chk env ((not env.st.bare_eop) && env.st.se0_cnt = 0) "J after 21 SE0 cycles: no EOP";
  hold vse0 22;
  chk env env.st.eopq "SE0_MIN 22: 22 SE0 cycles qualify";
  hold vj 1;
  chk env (env.st.bare_eop && List.mem "bare EOP" env.evs && env.st.se0_cnt = 0) "then J: BARE_EOP (HUNT, valid)";
  hold vj 2;
  step ~word:clr_pkt_w env;
  chk env (not env.st.bare_eop) "CTL CLR_PKT clears BARE_EOP";
  (* SE0_MIN 0 and 1: one SE0 cycle qualifies (max(SE0_MIN, 1)); PKT_CFG[15:6] not read *)
  List.iter
    (fun m ->
      i.pkt_cfg <- m;
      hold vse0 1;
      chk env env.st.eopq (Printf.sprintf "PKT_CFG 0x%04x: one SE0 cycle qualifies" m);
      hold vj 1;
      chk env env.st.bare_eop (Printf.sprintf "PKT_CFG 0x%04x: a bare EOP" m);
      step ~word:clr_pkt_w env)
    [ 0; 1; 0xFFC1 ];
  (* SE0_CNT saturates at 63 *)
  i.pkt_cfg <- 2;
  hold vse0 70;
  chk env (env.st.se0_cnt = 63 && env.st.eopq) "SE0_CNT saturates at 63";
  hold vj 1;
  step ~word:clr_pkt_w env;
  (* an invalid EOP (K or SE1 in e) clears EOPQ: the next J is no EOP *)
  List.iter
    (fun (what, v) ->
      hold vse0 2;
      hold v 1;
      chk
        env
        ((not env.st.eopq) && (not env.st.bare_eop) && List.mem "invalid EOP in HUNT" env.evs)
        (what ^ " after the SE0: an invalid EOP, EOPQ 0");
      hold vj 1;
      chk env (not env.st.bare_eop) (what ^ ": the J after it is no EOP"))
    [ "K", vk; "SE1", 0x3 ];
  (* halted (R-F8): SE0_CNT and EOPQ hold *)
  i.pkt_cfg <- 3;
  hold vse0 2;
  i.halted <- true;
  hold vse0 5;
  chk env (env.st.se0_cnt = 2 && not env.st.eopq) "halted: SE0_CNT 2, EOPQ 0 held";
  i.halted <- false;
  hold vse0 1;
  chk env (env.st.se0_cnt = 3 && env.st.eopq) "running: the third SE0 cycle qualifies";
  i.halted <- true;
  hold vj 3;
  chk env (env.st.eopq && env.st.se0_cnt = 3 && not env.st.bare_eop) "halted with J: no EOP cycle, held";
  i.halted <- false;
  hold vj 1;
  chk env env.st.bare_eop "the first running J: the EOP";
  step ~word:clr_pkt_w env;
  (* off: RX_EN = 0, PKT_MODE = 0; the raw pair whatever DIFF *)
  i.be_ctl <- 0;
  hold vse0 5;
  chk env (env.st.se0_cnt = 0 && not env.st.eopq) "RX_EN = 0: monitor off";
  i.be_ctl <- be ~rx:true ();
  i.be_pins <- pins ~a:0 ~b:1 ~diff:true ();
  hold vse0 5;
  chk env (env.st.se0_cnt = 0) "PKT_MODE = 0: monitor off";
  i.be_pins <- pins ~a:0 ~b:1 ~pkt:true ();
  hold vse0 3;
  hold vj 1;
  chk env env.st.bare_eop "DIFF = 0: the monitor decodes the raw pair"
;;

(* the receive side of a test: the line per tick (one tick per cycle) and a stand-in for the core's ISR (ISR_DIR 0;
   [thr] Some n: autopush at n bits; None: no autopush, an insert at ISR_CNT 16 changes nothing), with the engine's
   inserts, clears, closes and the RX FIFO words (autopushes and status words) in order *)
type rxlog =
  { mutable ins : bool list
  ; mutable words : int list
  ; mutable clrs : int
  ; mutable closes : int
  ; mutable isr : int
  ; mutable cnt : int
  }

let newlog () = { ins = []; words = []; clrs = 0; closes = 0; isr = 0; cnt = 0 }

let rx_drive ?(thr = Some 16) env (lg : rxlog) line =
  String.iter
    (fun c ->
      env.i.vis_prev <- env.i.vis;
      env.i.vis <- vis_of c;
      env.i.isr <- lg.isr;
      env.i.isr_cnt <- lg.cnt;
      tick env;
      if out env "eng_close" = 1 then lg.closes <- lg.closes + 1;
      if out env "eng_push" = 1 then lg.words <- lg.words @ [ out env "eng_push_word" ];
      if out env "eng_clr" = 1
      then (
        lg.clrs <- lg.clrs + 1;
        lg.isr <- 0;
        lg.cnt <- 0)
      else if out env "eng_ins" = 1
      then (
        let b = out env "eng_ins_bit" = 1 in
        lg.ins <- lg.ins @ [ b ];
        if lg.cnt < 16
        then (
          if b then lg.isr <- lg.isr lor (1 lsl lg.cnt);
          lg.cnt <- lg.cnt + 1);
        match thr with
        | Some n when lg.cnt = n ->
          lg.words <- lg.words @ [ lg.isr ];
          lg.isr <- 0;
          lg.cnt <- 0
        | _ -> ()))
    line
;;

(* a received packet: idle J, SYNC and [bits] (stuffed, [bad] as for [stuff]) and [dribble], the EOP [eop], idle J *)
let rx_packet ?thr ?bad ?(dribble = []) ?(eop = "00J") env lg bits =
  rx_drive ?thr env lg ("JJJJ" ^ nrzi_line (fst (stuff ?bad (sync @ bits @ dribble))) ^ eop ^ "JJJ")
;;

let in_tok = tok_wire 0x69 (0x70 lor (0x4 lsl 7))

(* prx: 18.10.6, §6.13.3, §6.13.4; 04s 14.3, 14.4 *)
let group_prx env =
  let i = env.i in
  usb ~tx:false env;
  (* SYNC: k zeros then a 1; detected iff k >= 3 (SYNC_Z = 3) *)
  for k = 2 to 8 do
    let lg = newlog () in
    rx_drive env lg ("JJJJ" ^ nrzi_line (List.init k (fun _ -> false) @ [ true ]));
    chk env (env.st.rx_ph = b2i (k >= 3)) (Printf.sprintf "SYNC with %d zeros: RX_PH %d" k env.st.rx_ph);
    if k >= 3
    then
      chk
        env
        (env.st.scnt = 1 && env.st.pidreg = 0 && env.st.rx_bits = 0 && env.st.sync_z = 0)
        "at the SYNC detection: STUFF_CNT 1, PIDREG 0, RX_BITS 0, SYNC_Z 0";
    rx_drive env lg "00JJ";
    chk env (env.st.rx_ph = 0) "the EOP: back to HUNT"
  done;
  (* IN token: PIDREG 0x69, the 11 payload bits inserted, CRC5 good *)
  let lg = newlog () in
  rx_packet env lg in_tok;
  chk env (env.st.pidreg = 0x69) (Printf.sprintf "PIDREG 0x%02x (IN 0x69)" env.st.pidreg);
  chk
    env
    (bstr lg.ins = bstr (lsb (0x70 lor (0x4 lsl 7)) 11) && lg.isr = 0x270 && lg.cnt = 11)
    (Printf.sprintf "token: the 11 payload bits inserted (%s), ISR 0x%x" (bstr lg.ins) lg.isr);
  chk env (lg.clrs = 1 && lg.closes = 1 && lg.words = []) "token: one engine clear (8th PID bit), one close, no push";
  chk env (env.st.crc_ok && env.st.pkt_eop && (not env.st.stuff_err) && env.st.crc_bb) "token valid: CRC_OK, PKT_EOP";
  (* data with RX_ACCEPT: hold-back, autopush at 16, the status word *)
  i.pkt_ctl <- 1;
  let lg = newlog () in
  rx_packet env lg (dat_wire 0xC3 [ 0; 1; 2; 3 ]);
  chk env (bstr lg.ins = bstr (bytes_bits [ 0; 1; 2; 3 ])) "data: the 32 data bits inserted, the CRC held back";
  chk
    env
    (lg.words = [ 0x0100; 0x0302; 0x4400 ])
    (Printf.sprintf "data: words %s (0100 0302 4400)" (String.concat " " (List.map (Printf.sprintf "%04x") lg.words)));
  chk env (lg.clrs = 2 && env.st.crc_ok && env.st.acc_l) "data: engine clears at the PID and the close; CRC_OK";
  (* RX_ACCEPT 0: nothing inserted, no clear, no push *)
  i.pkt_ctl <- 0;
  let lg = newlog () in
  rx_packet env lg (dat_wire 0xC3 [ 0; 1; 2; 3 ]);
  chk env (lg.ins = [] && lg.words = [] && lg.clrs = 0 && env.st.crc_ok && not env.st.acc_l) "ACC_L 0: no insert";
  (* a stuff error in the PID (the first stuff bit sent as 1): STF_STK, no insert, STUFF_ERR *)
  i.pkt_ctl <- 1;
  let lg = newlog () in
  rx_packet env lg ~bad:0 (dat_wire 0x1F [ 0x55; 0x55 ]);
  chk
    env
    (lg.ins = [] && lg.words = [ 0xB200 ] && env.st.stuff_err && not env.st.crc_ok)
    (Printf.sprintf "stuff error in the PID: no insert, status %s (B200), STUFF_ERR"
       (String.concat " " (List.map (Printf.sprintf "%04x") lg.words)));
  (* a stuff error in the first payload byte of a token: the bits of that byte still inserted (STF_STK as held) *)
  let lg = newlog () in
  rx_packet env lg ~bad:0 (tok_wire 0xE1 0x3F);
  chk
    env
    (List.length lg.ins = 8 && env.st.stuff_err && not env.st.crc_ok)
    (Printf.sprintf "stuff error in payload byte 0: %d inserts (8), STUFF_ERR" (List.length lg.ins));
  (* a CRC error *)
  let lg = newlog () in
  let bad_crc = List.mapi (fun k b -> if k = List.length in_tok - 1 then not b else b) in_tok in
  rx_packet env lg bad_crc;
  chk env ((not env.st.crc_ok) && (not env.st.stuff_err) && env.st.pkt_eop && not env.st.crc_bb) "CRC5 error: CRC_OK 0"
;;

(* close: the verdict, the flags, the status word and the dribble removal (18.10.6, §6.13.4, §6.13.5; 04s 14.5) *)
let group_close env =
  let i = env.i in
  usb ~tx:false env;
  i.pkt_ctl <- 1;
  let verdict what ?eop bits want =
    let lg = newlog () in
    rx_packet ?eop env lg bits;
    chk
      env
      (env.st.pkt_eop && env.st.crc_ok = want && lg.closes = 1 && env.st.rx_ph = 0)
      (Printf.sprintf "%s: CRC_OK %b (want %b)" what env.st.crc_ok want);
    step ~word:clr_pkt_w env
  in
  verdict "IN token (2 bytes)" in_tok true;
  verdict "IN token with a third byte" (in_tok @ lsb 0x5A 8) false;
  verdict "DATA0 empty (2 bytes)" (dat_wire 0xC3 []) true;
  verdict "DATA1 8 bytes (10)" (dat_wire 0x4B [ 1; 2; 3; 4; 5; 6; 7; 8 ]) true;
  verdict "DATA1 9 bytes (11)" (dat_wire 0x4B [ 1; 2; 3; 4; 5; 6; 7; 8; 9 ]) false;
  verdict "DATA0 one byte, no CRC" (lsb 0xC3 8 @ lsb 0x12 8) false;
  verdict "ACK" (lsb 0xD2 8) true;
  verdict "ACK with a byte" (lsb 0xD2 8 @ lsb 0 8) false;
  verdict "PID check fails (0x52)" (lsb 0x52 8) false;
  verdict "special PRE 0x3C" (lsb 0x3C 8) true;
  verdict "invalid EOP (K after the SE0)" ~eop:"00K" (lsb 0xD2 8) false;
  (* a close in the PID: verdict 0, STUFF_ERR 0, no push *)
  let lg = newlog () in
  rx_drive env lg ("JJJJ" ^ nrzi_line (sync @ lsb 0xC3 4) ^ "00JJJ");
  chk
    env
    (env.st.pkt_eop && (not env.st.crc_ok) && (not env.st.stuff_err) && lg.words = [] && lg.closes = 1)
    "a close in the PID: PKT_EOP, CRC_OK 0, STUFF_ERR 0, no status word";
  (* the status word: DATA1 23 45 67 (n 3, odd): [7:0] the last byte, [11:8] n, [13:12] PIDREG[3:2] 10, [14] valid *)
  let lg = newlog () in
  rx_packet env lg (dat_wire 0x4B [ 0x23; 0x45; 0x67 ]);
  chk
    env
    (lg.words = [ 0x4523; 0x6367 ])
    (Printf.sprintf "DATA1 23 45 67: words %s (4523 6367)" (String.concat " " (List.map (Printf.sprintf "%04x") lg.words)));
  (* n even: the low byte 0 even with ISR full (no autopush) *)
  let lg = newlog () in
  rx_packet ~thr:None env lg (dat_wire 0xC3 [ 0x12; 0x34 ]);
  chk
    env
    (lg.words = [ 0x4200 ] && lg.isr = 0)
    (Printf.sprintf "n 2: status %s (4200)" (String.concat " " (List.map (Printf.sprintf "%04x") lg.words)));
  (* dribble t = 0..7: the verdict from CRC_BB; ISR_CNT - t kept *)
  List.iter
    (fun db ->
      for t = 0 to 7 do
        let dr = List.init t (fun k -> k land 1 = 0) in
        let lg = newlog () in
        rx_packet ~dribble:dr env lg (dat_wire 0xC3 [ db ]);
        chk
          env
          (env.st.crc_ok && lg.words = [ 0x4100 lor db ])
          (Printf.sprintf "byte %02x, %d dribble bits (USB): valid, words %s (%04x)" db t
             (String.concat " " (List.map (Printf.sprintf "%04x") lg.words)) (0x4100 lor db));
        let lg = newlog () in
        rx_packet ~thr:(Some 8) ~dribble:dr env lg (dat_wire 0xC3 [ db ]);
        chk
          env
          (lg.words = [ db; 0x4100 ])
          (Printf.sprintf "byte %02x, %d dribble bits, ISR_THR 8: words %s (%02x 4100: the t CRC bits removed)" db t
             (String.concat " " (List.map (Printf.sprintf "%04x") lg.words)) db)
      done)
    [ 0xA5; 0x3C ];
  (* PKT_TX_START applied clears the four flags *)
  let lg = newlog () in
  rx_packet env lg (lsb 0xD2 8);
  chk env (env.st.pkt_eop && env.st.crc_ok) "ACK received";
  i.be_ctl <- be ~tx:true ~rx:true ();
  step ~word:pkt_start_w env;
  tick env;
  chk env ((not env.st.pkt_eop) && (not env.st.crc_ok) && env.st.tx_ph = 1) "PKT_TX_START applied: flags cleared";
  finish env
;;

(* mask: §6.13.7, RD-89 (1), §6.11; 04s 14.7 *)
let group_mask env =
  let i = env.i in
  usb env;
  let hold v n =
    i.vis_prev <- i.vis;
    i.vis <- v;
    for _k = 1 to n do
      step env
    done
  in
  (* s0: the applying tick masks the monitor combinationally; an EOP in s0 is none *)
  step ~word:pkt_start_w env;
  hold vse0 2;
  chk env env.st.eopq "EOPQ with the request pending (no tick: not masked)";
  i.vis <- vj;
  tick env;
  chk env (env.st.tx_ph = 1 && (not env.st.bare_eop) && not env.st.eopq) "J in s0: masked, no bare EOP, EOPQ 0";
  (* while masked (TX_PH <> 0, through the release slot's cycle): monitor held, no re-phase *)
  let k = ref 0 in
  while env.st.tx_ph <> 0 && !k < 60 do
    incr k;
    hold [| vk; vj; vse0; vse0; vj |].(!k mod 5) 1;
    chk env (out env "rephase" = 0 && env.st.se0_cnt = 0 && not env.st.bare_eop) "masked: no re-phase, monitor held";
    i.vis_prev <- i.vis;
    i.vis <- [| vj; vse0; vk |].(!k mod 3);
    tick env;
    chk env (out env "rephase" = 0 && env.st.se0_cnt = 0 && not env.st.bare_eop) "masked tick: no re-phase"
  done;
  chk env (env.st.tx_ph = 0 && env.kind = P_release) "the aborted packet ends with its release slot (bounded)";
  hold vse0 2;
  hold vj 1;
  chk env env.st.bare_eop "after the release the monitor runs";
  step ~word:clr_pkt_w env;
  (* a suppressed tick (tick_u, no tick) also masks; the request stays pending *)
  step ~word:pkt_start_w env;
  hold vse0 2;
  i.vis <- vj;
  step ~tick_u:true env;
  chk
    env
    ((not env.st.bare_eop) && env.st.rq_start && env.st.tx_ph = 0 && List.mem "masked by a suppressed tick" env.evs)
    "tick_u without a tick: masked, no start";
  i.be_ctl <- be ~rx:true ();
  tick env;
  chk env ((not env.st.rq_start) && env.st.tx_ph = 0) "PKT_TX_START with TX_EN 0: discarded";
  (* packet clock recovery is forced on: CLKREC_EN 0, TX_EN 1 *)
  i.nco_ctl <- 0;
  i.be_ctl <- be ~tx:true ~rx:true ();
  let ph what vis vis_prev want =
    i.vis <- vis;
    i.vis_prev <- vis_prev;
    step env;
    chk env (out env "rephase" = b2i want) (Printf.sprintf "%s: rephase %b" what want)
  in
  i.be_pins <- pins ~a:0 ~b:1 ~pkt:true ();
  ph "packet, CLKREC_EN 0, TX_EN 1: an edge on VP_B" 0x2 0x0 true;
  ph "no edge" 0x2 0x2 false;
  i.be_ctl <- be ~tx:true ();
  ph "RX_EN 0" 0x2 0x0 false;
  i.be_ctl <- be ~tx:true ~rx:true ();
  i.be_pins <- pins ~a:0 ~b:1 ~diff:true ~pkt:true ();
  ph "pair J" vj vj false;
  ph "pair K after J" vk vj true;
  (* masked by the pending start and tick_u: no re-phase *)
  step ~word:pkt_start_w env;
  i.vis <- vj;
  step env;
  i.vis_prev <- vj;
  i.vis <- vk;
  step ~tick_u:true env;
  chk env (out env "rephase" = 0) "pair K in a cycle masked by tick_u: no re-phase";
  i.be_ctl <- be ~rx:true ();
  tick env;
  i.be_ctl <- be ~tx:true ~rx:true ();
  (* a reference point for the receive below: the K of the masked cycle above counted SYNC zeros, so that the idle J
     would complete a SYNC; a transmit started (SYNC_Z <- 0) and ended *)
  i.vis_prev <- i.vis;
  i.vis <- vj;
  step ~word:pkt_start_w env;
  tick env;
  finish env;
  (* PKT_TX_START abandons a packet in progress: RX_PH, SYNC_Z <- 0 *)
  let lg = newlog () in
  rx_drive env lg ("JJJJ" ^ nrzi_line (sync @ [ true; false; true ]));
  chk
    env
    (env.st.rx_ph = 1)
    (Printf.sprintf
       "receiving a PID: RX_PH %d SYNC_Z %d TX_PH %d EOPQ %b SE0_CNT %d STUFF_CNT %d"
       env.st.rx_ph
       env.st.sync_z
       env.st.tx_ph
       env.st.eopq
       env.st.se0_cnt
       env.st.scnt);
  step ~word:pkt_start_w env;
  tick env;
  chk env (env.st.rx_ph = 0 && env.st.tx_ph = 1) "PKT_TX_START applied: RX_PH HUNT";
  finish env;
  let lg = newlog () in
  rx_drive env lg "JJJJ";
  rx_drive env lg (String.sub (nrzi_line [ true; false; false ]) 0 3);
  chk env (env.st.sync_z = 2) "two SYNC zeros";
  step ~word:pkt_start_w env;
  tick env;
  chk env (env.st.sync_z = 0) "PKT_TX_START applied: SYNC_Z 0";
  finish env
;;

(* pkthw: 18.10.2, §6.18.1; the engine of core 1 with PKT_HW 0b001 *)
let pkthw_params = { Protoemu_rtl.Params.w4_w5 with Protoemu_rtl.Params.pkt_hw = 0b001 }

let group_pkthw env =
  let i = env.i in
  List.iter
    (fun n -> chk env (Lookup.find env.sim (env.prefix ^ n) = []) ("no packet register " ^ env.prefix ^ n))
    packet_names;
  let nregs =
    List.length
      (List.filter
         (fun s -> Cyclesim.lookup_reg env.sim s <> None)
         (Cyclesim.traced env.sim).Cyclesim.Traced.internal_signals)
  in
  chk env (nregs = 19) (Printf.sprintf "%d registers (19 without packet hardware)" nregs);
  (* BE_PINS[5] set: read as 0, generic slots *)
  i.be_ctl <- be ~tx:true ();
  i.be_pins <- pins ~a:0 ~b:1 ~diff:true ~pkt:true ();
  step ~word:pkt_start_w env;
  send env true;
  tick env;
  chk env (env.kind = Data && out env "out_we" = 3 && env.st.tx_ph = 0) "PKT_MODE read as 0: a generic data slot";
  i.be_ctl <- be ~rx:true ();
  i.vis <- vse0;
  step env;
  step env;
  i.vis <- vj;
  tick env;
  chk env (env.kind = Rx_nobit || env.kind = Rx_data) "receive: generic slots";
  let r = env.rng in
  for _k = 1 to 3000 do
    i.be_ctl <- Random.State.int r 32;
    i.be_pins <- 0x20 lor Random.State.int r 32;
    i.vis_prev <- i.vis;
    i.vis <- Random.State.int r 16;
    i.pkt_cfg <- Random.State.int r 4;
    i.isr <- Random.State.int r 0x10000;
    let word = if Random.State.int r 4 = 0 then Some (ctl (Random.State.int r 2) (1 + Random.State.int r 31)) else None in
    step
      ~tick:(Random.State.int r 3 = 0)
      ?txh:(if Random.State.bool r then Some (Random.State.bool r, Random.State.int r 6 = 0) else None)
      ?word
      env;
    chk env (out env "pkteop" = 0 && out env "bareeop" = 0 && out env "pidreg" = 0) "no packet outputs"
  done
;;

(* random: biased random inputs (2 seeds): part 1 the F1 loop (20000 cycles, its stimulus unchanged); part 2 (step
   F2, 30000 cycles, a second generator) packet mode: well-formed USB packets on the line (one level per tick;
   random class, PID check errors, PIDs cut short, CRC errors, stuff errors, dribble bits, EOP lengths, invalid EOPs),
   packet transmits fed by OUTB (random lengths, IDLE kinds, PKT_TX_END after the last bit), the packet requests,
   halts, suppressed ticks and ISR values *)
let group_random env =
  let i = env.i in
  let r = env.rng in
  let p n = Random.State.int r n = 0 in
  (* part 1: the F1 loop, its stimulus unchanged (generic mode, PKT_MODE now and then) *)
  for _k = 1 to 20000 do
    if p 300 then i.be_ctl <- Random.State.int r 32;
    if p 300 then i.be_pins <- Random.State.int r 64 land if p 3 then 0x3F else 0x1F;
    if p 400 then i.be_fmt <- Random.State.int r 1024;
    if p 400 then i.crc_poly <- Random.State.int r 0x10000;
    if p 400 then i.crc_init <- Random.State.int r 0x10000;
    if p 400 then i.crc_xorout <- Random.State.int r 0x10000;
    if p 200 then i.crc_resid <- (if p 2 then 0 else Random.State.int r 0x10000);
    if p 300 then i.nco_ctl <- Random.State.int r 2;
    if p 500 then i.pkt_ctl <- Random.State.int r 0x10000;
    if p 500 then i.pkt_cfg <- Random.State.int r 0x10000;
    if p 200 then i.shift_ctl <- Random.State.int r 0x4000;
    if p 50 then i.osr_cnt <- Random.State.int r 17;
    if p 50 then i.isr_cnt <- Random.State.int r 17;
    if p 20 then i.tx_empty <- not i.tx_empty;
    if p 20 then i.rx_full <- not i.rx_full;
    if p 8 then i.vout <- Random.State.int r 16;
    i.vis_prev <- i.vis;
    if p 3 then i.vis <- Random.State.int r 16;
    i.halted <- p 30;
    i.op_reset <- p 500;
    let word =
      match Random.State.int r 40 with
      | 0 -> Some (ctl 0 (1 + Random.State.int r 31))
      | 1 | 2 -> Some (ctl 1 (1 + Random.State.int r 15))
      | 3 | 4 -> Some (Core_ref.outcrc (Random.State.int r 16))
      | 5 -> Some (Random.State.int r 0x10000)
      | _ -> None
    in
    let txh = if p 3 then Some (Random.State.bool r, p 6) else None in
    step ~tick:(p 3) ?txh ?word env;
    i.op_reset <- false
  done;
  (* part 2 (step F2): packet mode from a second generator *)
  let r = Random.State.make [| Random.State.bits env.rng; 0xF2 |] in
  let p n = Random.State.int r n = 0 in
  let ri n = Random.State.int r n in
  let lineq = Queue.create () in
  let tx_left = ref 0
  and tx_end = ref false
  and last_tick = ref false
  and tx_q = Queue.create ()
  and prev_pk = ref No_tick
  and stuff_eop = ref 0
  and stuff_pcrc_eop = ref 0 in
  let gen_packet () =
    let c = [| 1; 1; 3; 3; 3; 3; 2; 2; 0 |].(ri 9) in
    let lo = (ri 4 lsl 2) lor c in
    let hi = if p 10 then ri 16 else lnot lo land 0xF in
    let cut = if p 12 then ri 8 else 8 in
    let body =
      if cut < 8
      then []
      else (
        match c with
        | 1 -> List.filteri (fun k _ -> k >= 8) (tok_wire 0 (ri 2048))
        | 3 -> List.filteri (fun k _ -> k >= 8) (dat_wire 0 (List.init (ri 10) (fun _ -> ri 256)))
        | _ -> List.init (if p 6 then 8 else 0) (fun _ -> p 2))
    in
    let body =
      if p 8 && body <> []
      then (
        let x = ri (List.length body) in
        List.mapi (fun k b -> if k = x then not b else b) body)
      else body
    in
    let dribble = if p 5 then List.init (ri 8) (fun _ -> p 2) else [] in
    let pid = List.filteri (fun k _ -> k < cut) (lsb ((hi lsl 4) lor lo) 8) in
    let st, _ = stuff ~bad:(if p 8 then ri 3 else -1) (sync @ pid @ body @ dribble) in
    String.iter (fun ch -> Queue.add (vis_of ch) lineq) ("JJJ" ^ nrzi_line st);
    for _k = 1 to 1 + ri 4 do
      Queue.add vse0 lineq
    done;
    Queue.add (if p 10 then vk else vj) lineq;
    for _k = 1 to 2 + ri 4 do
      Queue.add vj lineq
    done;
    if p 3 then i.pkt_ctl <- i.pkt_ctl land lnot 1 else i.pkt_ctl <- i.pkt_ctl lor 1
  in
  for _k = 1 to 30000 do
    let busy = (not (Queue.is_empty lineq)) || !tx_left > 0 || !tx_end in
    if (not busy) && p 300 then i.be_ctl <- Random.State.int r 32;
    if (not busy) && p 300 then i.be_pins <- Random.State.int r 64 land if p 3 then 0x3F else 0x1F;
    if (not busy) && p 400 then i.be_fmt <- Random.State.int r 1024;
    if p 400 then i.crc_poly <- Random.State.int r 0x10000;
    if p 400 then i.crc_init <- Random.State.int r 0x10000;
    if p 400 then i.crc_xorout <- Random.State.int r 0x10000;
    if p 200 then i.crc_resid <- (if p 2 then 0 else Random.State.int r 0x10000);
    if p 300 then i.nco_ctl <- Random.State.int r 2;
    if p 500 then i.pkt_ctl <- Random.State.int r 0x10000;
    if p 500 then i.pkt_cfg <- (if p 4 then Random.State.int r 0x10000 else Random.State.int r 4);
    if p 200 then i.shift_ctl <- Random.State.int r 0x4000;
    if p 50 then i.osr_cnt <- Random.State.int r 17;
    if p 50 then i.isr_cnt <- Random.State.int r 17;
    if p 50 then i.isr <- Random.State.int r 0x10000;
    if p 20 then i.tx_empty <- not i.tx_empty;
    if p 20 then i.rx_full <- not i.rx_full;
    if p 8 then i.vout <- Random.State.int r 16;
    (* a packet on the line (USB pins, PKT_MODE, RX_EN), or a transmit fed by OUTB *)
    let start_tx = (not busy) && p 60 in
    if (not busy) && (not start_tx) && p 40
    then (
      i.be_pins <- pins ~a:0 ~b:1 ~diff:(not (p 6)) ~pkt:true ();
      i.be_ctl <- be ~tx:(p 4) ~rx:true ();
      gen_packet ());
    if start_tx
    then (
      i.be_pins <- pins ~a:0 ~b:1 ~diff:(not (p 6)) ~pkt:true ();
      i.be_ctl <- be ~tx:true ~rx:(not (p 3)) ();
      (* one transmit in four: PID bits 0, 0 (special class, no CRC) and 6k ones (a stuff slot before the first EOP,
         row 4); one in four: a token whose wire ends with a run of six (a stuff slot after the PCRC, before the EOP);
         the others random bits *)
      Queue.clear tx_q;
      (match ri 4 with
       | 0 -> List.iter (fun b -> Queue.add b tx_q) ([ false; false ] @ List.init (6 * (1 + ri 4)) (fun _ -> true))
       | 1 ->
         let pid = [| 0xE1; 0x69; 0x2D; 0xA5 |].(ri 4)
         and v0 = ri 2048 in
         let rec find k =
           if k >= 2048
           then None
           else (
             let v = (v0 + k) land 2047 in
             if snd (stuff (sync @ tok_wire pid v)) = 6 then Some v else find (k + 1))
         in
         Option.iter (fun v -> List.iter (fun b -> Queue.add b tx_q) (tok_body pid v)) (find 0)
       | _ -> ());
      tx_left := if Queue.is_empty tx_q then 1 + ri 40 else Queue.length tx_q);
    let busy = (not (Queue.is_empty lineq)) || !tx_left > 0 || !tx_end in
    (* while a transmit is fed, no tick right after a tick (the OUTB of that cycle refills TXHOLD, as firmware with
       WAIT TICK does); rarely the underrun anyway *)
    let tick =
      if !tx_left > 0 || !tx_end then (not !last_tick || p 40) && p 2 else if busy then p 2 else p 3
    in
    last_tick := tick;
    i.vis_prev <- i.vis;
    if not (Queue.is_empty lineq)
    then (if tick then i.vis <- Queue.take lineq)
    else if p 3
    then i.vis <- Random.State.int r 16;
    i.halted <- p 30;
    i.op_reset <- p (if busy then 5000 else 500);
    let word =
      if start_tx
      then Some pkt_start_w
      else if !tx_end
      then (
        tx_end := false;
        Some pkt_end_w)
      else if busy && not (p 50)
      then None
      else (
        match Random.State.int r 40 with
        | 0 -> Some (ctl 0 (1 + Random.State.int r 31))
        | 1 | 2 -> Some (ctl 1 (1 + Random.State.int r 15))
        | 3 | 4 -> Some (Core_ref.outcrc (Random.State.int r 16))
        | 5 -> Some (Random.State.int r 0x10000)
        | _ -> None)
    in
    let txh =
      if !tx_left > 0 && (not start_tx) && not env.st.txv
      then (
        decr tx_left;
        if !tx_left = 0 then tx_end := true;
        match Queue.take_opt tx_q with
        | Some b -> Some (b, false)
        | None -> Some (Random.State.bool r, p 60))
      else if !tx_left = 0 && p 3
      then Some (Random.State.bool r, p 6)
      else None
    in
    step ~tick ~tick_u:(tick || p 20) ?txh ?word env;
    if tick
    then (
      if env.kind = P_first_eop && !prev_pk = P_stuff then incr stuff_eop;
      if env.kind = P_eop && !prev_pk = P_stuff then incr stuff_pcrc_eop;
      prev_pk := env.kind);
    i.op_reset <- false
  done;
  Check.covered (env.tag ^ " packet stuff slots before the first EOP (row 4)") !stuff_eop;
  Check.covered (env.tag ^ " packet stuff slots after the PCRC, before the EOP") !stuff_pcrc_eop;
  List.iter
    (fun (k, n) -> Check.covered (Printf.sprintf "%s %s slots" env.tag n) (Option.value (Hashtbl.find_opt env.kinds k) ~default:0))
    [ Hold, "hold"; Data, "data"; Idle, "idle"; Stuff, "stuff"; Crc, "CRC"; Rx_data, "receive data"; Rx_stuff, "receive stuff"
    ; Rx_nobit, "no-bit"; No_dir, "no-direction"; P_stuff, "packet stuff"; P_sync, "SYNC"; P_data, "packet data"
    ; P_first_pcrc, "first PCRC"; P_pcrc, "PCRC"; P_first_eop, "first EOP (row 4)"; P_eop, "EOP"; P_underrun, "abort start"
    ; P_abort, "ABORT"; P_release, "release"; P_idle, "packet idle"; P_rx_hunt, "HUNT"; P_rx_pid, "PID"
    ; P_rx_pay, "PAYLOAD"; P_rx_stuff, "packet receive stuff"; P_rx_nobit, "packet no-bit" ];
  List.iter
    (fun n -> Check.covered (Printf.sprintf "%s %s" env.tag n) (Option.value (Hashtbl.find_opt env.events n) ~default:0))
    [ "close"; "valid close"; "close in PID"; "bare EOP"; "invalid EOP in HUNT"; "status push"; "status with a byte"
    ; "engine insert"; "SYNC detected"; "PID engine clear"; "receive stuff error"; "PKT_TX_START applied"
    ; "abort of an IDLE kind"; "abort of an empty TXHOLD"; "packet-idle discard"; "masked by a suppressed tick"
    ; "monitor held while halted"
      (* V2 fix round: the case that tells SHIFT_CTL.TX_IDLE from TXHOLD.value (R-F1 revised) *)
    ; "idle slot with TX_IDLE <> TXHOLD.value" ]
;;


(* ------------------------------------------------------------------------------------------------ *)
(* chip: Boundary.circuit through its input ports                                                    *)

let group_chip ~variant =
  let tag = "chip" in
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all (Boundary.circuit ~variant ()) in
  let ins = Hashtbl.of_seq (List.to_seq (Cyclesim.in_ports sim)) in
  let set n w v =
    match Hashtbl.find_opt ins n with
    | Some r -> r := Bits.of_int ~width:w (v land ((1 lsl w) - 1))
    | None -> Check.check false "%s: no input %s" tag n
  in
  let node n =
    match Lookup.value sim n with
    | Some v -> v
    | None ->
      Check.check false "%s: no unique signal %s" tag n;
      -1
  in
  let ops = Queue.create () in
  let cyc = ref 0 in
  let one () =
    (match Queue.take_opt ops with
     | Some (ty, addr, data) ->
       set "op_valid" 1 1;
       set "op_type" 3 ty;
       set "op_addr" 10 addr;
       set "op_data" 16 data
     | None -> set "op_valid" 1 0);
    Cyclesim.cycle sim;
    incr cyc
  in
  let busy () = Bits.to_int !(Cyclesim.out_port ~clock_edge:Before sim "busy") <> 0 in
  set "ext" 13 0x1FFF;
  set "op_valid" 1 0;
  set "rst_sync_n" 1 0;
  Cyclesim.reset sim;
  one ();
  one ();
  set "rst_sync_n" 1 1;
  (* the scrub after reset (bounded) *)
  let k = ref 0 in
  while busy () || !k < 4 do
    one ();
    incr k;
    if !k > 600 then failwith "chip: the scrub did not end within 600 cycles"
  done;
  (* OPs (isa A.6.5: type 0 write program, 1 write config, 2 control; addr = unit << 8 | index) *)
  let op ty u a d = Queue.add (ty, (u lsl 8) lor a, d) ops in
  let prog n words = List.iteri (fun pc w -> op 0 n pc w) words in
  (* core 0 sends 0xA7 LSB first on vpin 0 (VP_A 0, TX_EN, CRC_EN, W = 1, POLY 1), then its even parity (OUTCRC 1) *)
  prog 0 ([ Core_ref.ctl 1 0x01; Core_ref.ldi 3 0xA7 ] @ List.init 8 (fun _ -> Core_ref.outb 0) @ [ Core_ref.outcrc 0; Core_ref.jmp 5 11 ]);
  op 1 0 0x00 0x0008 (* SHIFT_CTL: OSR_THR 8 *);
  op 1 0 0x08 0x0011 (* BE_CTL: TX_EN, CRC_EN *);
  op 1 0 0x09 0x0001 (* CRC_POLY 1 *);
  (* core 1 receives VIS[0] (INSEL0 = 0: M bit 0, held 1) through RXBIT (VP_B 0, RX_EN) with four INB vp0 *)
  prog 1 ([ Core_ref.nop; Core_ref.nop; Core_ref.nop ] @ List.init 4 (fun _ -> Core_ref.inb 0) @ [ Core_ref.jmp 5 7 ]);
  op 1 1 0x08 0x0002 (* BE_CTL: RX_EN *);
  while not (Queue.is_empty ops) do
    one ()
  done;
  (* NCO_PER 0 (reset): a tick in every running cycle *)
  op 2 0 1 0;
  op 2 1 1 0;
  let outs = ref [] in
  for _k = 1 to 40 do
    one ();
    outs := (node "core0_out" land 1 = 1) :: !outs
  done;
  let outs = List.rev !outs in
  (* the stream: from the first cycle with out[0] = 1, one bit per cycle (a tick in every cycle, one OUTB per cycle) *)
  let rec from l =
    match l with
    | true :: _ -> l
    | _ :: t -> from t
    | [] -> []
  in
  let stream = List.filteri (fun k _ -> k < 12) (from outs) in
  Check.check
    (bstr stream = "111001011111")
    "%s: core 0 out[0] per cycle %s (0xA7 LSB first 11100101, parity 1, then held: 111001011111)"
    tag
    (bstr stream);
  Check.check (node "core1_isr" = 0xF && node "core1_isr_cnt" = 4) "%s: core 1 ISR %x count %d after four INB of RXBIT 1 (0xF, 4)" tag
    (node "core1_isr") (node "core1_isr_cnt");
  Check.check (node "core1_rxbit" = 1) "%s: core 1 RXBIT 1" tag;
  Check.covered "chip cycles" !cyc
;;


(* step F2 (hw/README.md 18.10.9): core 2 sends an ACK with the firmware of 04s 13.3 (vpins 0/1 a pair, NCO period
   8): its out and oe latches after each of its ticks from s0 to s19; core 1 receives an ACK from M (bits 0/1 as D+/D-
   through INSEL, NCO period 4 with the forced clock recovery, SE0_MIN 5) and runs WAIT PKTEOP; MOV X, PIDREG: X =
   0xD2, PKT_EOP, CRC_OK. The planted wiring defect pidreg_not_routed (Boundary.Variant) must make it FAIL. *)
let chip_packets ~variant =
  let tag = "chip packets" in
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all (Boundary.circuit ~variant ()) in
  let ins = Hashtbl.of_seq (List.to_seq (Cyclesim.in_ports sim)) in
  let set n w v =
    match Hashtbl.find_opt ins n with
    | Some r -> r := Bits.of_int ~width:w (v land ((1 lsl w) - 1))
    | None -> Check.check false "%s: no input %s" tag n
  in
  let node n =
    match Lookup.value sim n with
    | Some v -> v
    | None ->
      Check.check false "%s: no unique signal %s" tag n;
      -1
  in
  let ops = Queue.create () in
  let cyc = ref 0 in
  let m = ref vj in
  let one () =
    (match Queue.take_opt ops with
     | Some (ty, addr, data) ->
       set "op_valid" 1 1;
       set "op_type" 3 ty;
       set "op_addr" 10 addr;
       set "op_data" 16 data
     | None -> set "op_valid" 1 0);
    set "ext" 13 (0x1FFC lor !m);
    Cyclesim.cycle sim;
    incr cyc
  in
  let busy () = Bits.to_int !(Cyclesim.out_port ~clock_edge:Before sim "busy") <> 0 in
  set "op_valid" 1 0;
  set "rst_sync_n" 1 0;
  Cyclesim.reset sim;
  one ();
  one ();
  set "rst_sync_n" 1 1;
  let k = ref 0 in
  while busy () || !k < 4 do
    one ();
    incr k;
    if !k > 600 then failwith "chip packets: the scrub did not end within 600 cycles"
  done;
  let op ty u a d = Queue.add (ty, (u lsl 8) lor a, d) ops in
  let prog n words = List.iteri (fun pc w -> op 0 n pc w) words in
  prog
    2
    [ Core_ref.ctl 1 0x04 (* CTL PKT_TX_START *)
    ; Core_ref.ldi 3 0xD2 (* LDI OSR, #0xD2 *)
    ; Core_ref.ldi 0 8 (* LDI X, #8 *)
    ; Core_ref.outb 0 (* hs: OUTB vp0 *)
    ; Core_ref.wait 0 (* WAIT TICK *)
    ; Core_ref.djnz 3 (* DJNZ X, hs *)
    ; Core_ref.ctl 1 0x08 (* CTL PKT_TX_END *)
    ; Core_ref.ctl 0 0x08 (* CTL CLR_OSR *)
    ; Core_ref.wait 0 (* WAIT TICK *)
    ; Core_ref.jmp 5 9
    ];
  op 1 2 0x00 0x0008 (* SHIFT_CTL: OSR_THR 8, LSB first *);
  op 1 2 0x08 0x0001 (* BE_CTL: TX_EN *);
  op 1 2 0x13 0x0034 (* BE_PINS: VP_A 0, VP_B 1, DIFF, PKT_MODE *);
  op 1 2 0x02 0x0800 (* NCO_PER_L: 8 cycles *);
  prog 1 [ Core_ref.wait 19 (* WAIT PKTEOP *); Core_ref.mov 0 5 (* MOV X, PIDREG *); Core_ref.jmp 5 2 ];
  op 1 1 0x08 0x0002 (* BE_CTL: RX_EN *);
  op 1 1 0x13 0x0034 (* BE_PINS: VP_A 0, VP_B 1, DIFF, PKT_MODE *);
  op 1 1 0x11 0x0010 (* VPIN_IN: INSEL0 = M0, INSEL1 = M1 *);
  op 1 1 0x02 0x0400 (* NCO_PER_L: 4 cycles *);
  op 1 1 0x14 0x0005 (* PKT_CFG: SE0_MIN 5 *);
  while not (Queue.is_empty ops) do
    one ()
  done;
  op 2 2 1 0;
  op 2 1 1 0;
  (* M: idle J, the ACK (SYNC, PID 0xD2 LSB first, NRZI) 4 cycles per bit, SE0 8 cycles, then J *)
  let lineq = Queue.create () in
  let push c n =
    for _k = 1 to n do
      Queue.add (vis_of c) lineq
    done
  in
  push 'J' 40;
  String.iter (fun c -> push c 4) (nrzi_line (sync @ lsb 0xD2 8));
  push '0' 8;
  let rec2 = ref [] in
  for _k = 1 to 500 do
    let t2 = node "core2_tick" = 1 in
    m := Option.value (Queue.take_opt lineq) ~default:vj;
    one ();
    if t2 then rec2 := (node "core2_out" land 3, node "core2_oe" land 3) :: !rec2
  done;
  let rec from = function
    | (_, 3) :: _ as l -> l
    | _ :: t -> from t
    | [] -> []
  in
  let s = List.filteri (fun k _ -> k < 20) (from (List.rev !rec2)) in
  let chs f = String.of_seq (List.to_seq (List.map f s)) in
  let outs =
    chs (fun (o, _) ->
      match o with
      | 1 -> 'K'
      | 2 -> 'J'
      | 0 -> '0'
      | _ -> '1')
  and oes = chs (fun (_, e) -> Char.chr (48 + e)) in
  Check.check
    (outs = "KJKJKJKKJJKJJKKK00JJ" && oes = String.make 19 '3' ^ "0")
    "%s: core 2 pair after its ticks s0-s19 %s (KJKJKJKK JJKJJKKK 00J J), oe %s (3 x 19, then 0)"
    tag
    outs
    oes;
  Check.check (node "core2_pc" = 9) "%s: core 2 PC %d (9: WAIT TICK released after the release slot)" tag (node "core2_pc");
  Check.check
    (node "core1_pkt_eop" = 1 && node "core1_crc_ok" = 1 && node "core1_pidreg" = 0xD2)
    "%s: core 1 PKT_EOP %d CRC_OK %d PIDREG %x (1, 1, d2)"
    tag
    (node "core1_pkt_eop")
    (node "core1_crc_ok")
    (node "core1_pidreg");
  Check.check (node "core1_x" = 0xD2) "%s: core 1 X %x after WAIT PKTEOP; MOV X, PIDREG (d2)" tag (node "core1_x");
  Check.covered "chip packets cycles" !cyc
;;
(* ------------------------------------------------------------------------------------------------ *)

let groups =
  [ "tx", group_tx
  ; "stuff", group_stuff
  ; "crc", group_crc
  ; "req", group_req
  ; "rx", group_rx
  ; "clkrec", group_clkrec
  ; "owned", group_owned
  ; "b1", group_b1
  ; "ptx", group_ptx
  ; "abort", group_abort
  ; "mon", group_mon
  ; "prx", group_prx
  ; "close", group_close
  ; "mask", group_mask
  ; "random", group_random
  ]
;;

let usage () =
  Printf.eprintf
    "usage: %s GROUP [good|VARIANT]\n  GROUP: %s pkthw chip\n  VARIANT: %s (chip: rxbit_not_routed pidreg_not_routed)\n"
    Sys.argv.(0)
    (String.concat " " (List.map fst groups))
    (String.concat " " (List.map fst Engine.Variant.planted));
  exit 2
;;

let () =
  let group, vname =
    match Sys.argv with
    | [| _; g |] -> g, "good"
    | [| _; g; v |] -> g, v
    | _ -> usage ()
  in
  if group = "chip"
  then (
    let variant =
      match vname with
      | "good" -> Boundary.Variant.Good
      | "rxbit_not_routed" -> Boundary.Variant.Rxbit_not_routed
      | "pidreg_not_routed" -> Boundary.Variant.Pidreg_not_routed
      | _ -> usage ()
    in
    Check.start (Printf.sprintf "engine/chip/%s" vname);
    group_chip ~variant;
    chip_packets ~variant;
    Check.finish ())
  else (
    let run =
      match List.assoc_opt group groups with
      | Some f -> f
      | None -> if group = "pkthw" then group_pkthw else usage ()
    in
    let variant =
      if vname = "good"
      then Engine.Variant.Good
      else (
        match List.assoc_opt vname Engine.Variant.planted with
        | Some v -> v
        | None -> usage ())
    in
    Check.start (Printf.sprintf "engine/%s/%s" group vname);
    List.iter
      (fun seed ->
        let tag = Printf.sprintf "%s seed %d" group seed in
        (* pkthw: the engine of core 1 with PKT_HW 0b001 (no packet hardware) *)
        let env =
          if group = "pkthw" then make_env ~index:1 ~params:pkthw_params variant ~seed ~tag else make_env variant ~seed ~tag
        in
        run env;
        Check.covered (Printf.sprintf "%s seed %d cycles" group seed) env.cyc)
      [ 1; 2 ];
    Check.finish ())
;;
