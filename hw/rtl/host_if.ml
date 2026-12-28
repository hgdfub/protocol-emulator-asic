(* host_if (isa.md Appendix A at tag s13-w4a; pins isa §9.3; O7 §9.14 (C)): the SPI slave between the host and the
   chip, written from the contract of hw/README.md section 17 (17.2 ports, 17.3 registers, 17.4-17.8 behaviour).

   SCK ui_in[7], CS_n ui_in[6], MOSI ui_in[5] in (raw pads; the three 2-stage synchronisers are here, group P of
   17.3), MISO uo_out[7] out. Every output is a function of the registers of 17.3 and of the inputs of the same cycle:
   the OP bus (A.8) and the host_if-local strobes (ARM, RECCLOSE, MARK, RECCFG, HIFCLR) carry their value in their
   action cycle; HIF_ERR, HIF_CRC, REC_CFG0/1 are the registers as held. Since W6-T1 (section 23) the OP bus and the
   strobes are computed one cycle ahead from the next-state values and held in the registers hif_op_*, hif_pop_now,
   hif_act_* (23.3); only the terms of 23.4 follow them. Every register is R+C on rst_sync_n (Rst.spec); non-zero reset
   values are stored complemented (RD-41: hif_cs1_cpl, hif_cs_s_cpl, hif_cs_p_cpl, hif_crc_cpl, hif_rec_cfg0_cpl). The
   design ID ([design_id], default Design_id.value) is read at 0x38, 0x39 and by O7.

   [Variant] values other than [Good] are for tests only: [Comb_ref] is the reference of test/rtl/hostif_retime (the
   OP bus and the strobes computed in their own cycle as before W6-T1, 23.6); the others are planted defects for
   test/rtl/test_host_if.ml (17.12) and test/rtl/hostif_retime (23.6). A variant may add registers named hif_v_*, which
   the Good build never has. *)

open! Base
open Hardcaml
open Signal

module Variant = struct
  type t =
    | Good
    | Ack_not_inverted (* byte 1 of an accepted command = C, not NOT C *)
    | Op_registered (* the OP bus one cycle late *)
    | No_halted_check (* P5: WPROG refused only while BUSY *)
    | Refbit_on_illegal (* a refused header with an illegal argument still sets BUSY_REF *)
    | Rdboot_no_past (* RDBOOT's address wraps from 0xFFFF to 0 (no past bit) *)
    | Pop_at_3 (* the XFER pop 3 cycles after the launch *)
    | Pop_at_5 (* the XFER pop 5 cycles after the launch *)
    | Snapshot_at_byte1 (* eff_rx, eff_tx from the counts of the byte-1 cycle *)
    | Xfer_wrap (* rxl, txl count down through 0 (wrap to 15) *)
    | Cfg0_early (* REC_CFG0 written at R0L *)
    | Crc_swapped (* the CRC over WL before WH *)
    | Read_torn (* READ copies the low byte at its own launch *)
    | Read_clears (* a READ of 0x40 clears HIF_ERR *)
    | Hifclr_crc_ignored (* HIFCLR M[7] does not reset HIF_CRC *)
    | Busy_at_byte0 (* BUSY sampled at byte 0, not at the CS_n fall *)
    | Bitc_not_cleared (* the bit counter survives CS_n high *)
    | Miso_two_regs (* MISO through a second register *)
    | Mark_no_recheck (* MARK not re-checked at its action point *)
    | Err_no_hiferr (* S.ERR without the HIF_ERR term *)
    | Mark_ref_00 (* a MARK refused at its action point answers 0x00 *)
    | O7_no_reset (* O7 IDX not reset at ST entry *)
    | Op_early (* W6-T1 23.6: the D inputs of hif_op_*, hif_pop_now, hif_act_* in place of the registers *)
    | Rdboot_no_chain_empty (* W7-R2 25: RDBOOT refused only for rec_state <> 3 (the condition before design v1 §13 S82) *)
    | Comb_ref (* W6-T1 23.6: not a defect; the OP bus and the strobes computed in their own cycle (the reference) *)
  [@@deriving sexp_of]

  let planted =
    [ "ack_not_inverted", Ack_not_inverted
    ; "op_registered", Op_registered
    ; "no_halted_check", No_halted_check
    ; "refbit_on_illegal", Refbit_on_illegal
    ; "rdboot_no_past", Rdboot_no_past
    ; "pop_at_3", Pop_at_3
    ; "pop_at_5", Pop_at_5
    ; "snapshot_at_byte1", Snapshot_at_byte1
    ; "xfer_wrap", Xfer_wrap
    ; "cfg0_early", Cfg0_early
    ; "crc_swapped", Crc_swapped
    ; "read_torn", Read_torn
    ; "read_clears", Read_clears
    ; "hifclr_crc_ignored", Hifclr_crc_ignored
    ; "busy_at_byte0", Busy_at_byte0
    ; "bitc_not_cleared", Bitc_not_cleared
    ; "miso_two_regs", Miso_two_regs
    ; "mark_no_recheck", Mark_no_recheck
    ; "err_no_hiferr", Err_no_hiferr
    ; "mark_ref_00", Mark_ref_00
    ; "o7_no_reset", O7_no_reset
    ; "op_early", Op_early
    ; "comb_ref", Comb_ref
    ; "rdboot_no_chain_empty", Rdboot_no_chain_empty
    ]
  ;;
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; sck : 'a
    ; cs_n : 'a
    ; mosi : 'a
    ; busy : 'a
    ; halted : 'a [@bits 3]
    ; ran : 'a [@bits 3]
    ; ill : 'a [@bits 3]
    ; op_rej : 'a
    ; attn : 'a
    ; tx_count : 'a [@bits 12]
    ; rx_count : 'a [@bits 12]
    ; rx_head : 'a [@bits 48]
    ; rmap : 'a [@bits 1024]
    ; rec_state : 'a [@bits 2]
    ; rec_ovf : 'a
    ; chain_empty : 'a
    ; rec_wcnt : 'a [@bits 10]
    ; rec_dout : 'a [@bits 16]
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
    ; arm : 'a
    ; recclose : 'a
    ; mark : 'a
    ; mark_tag : 'a [@bits 16]
    ; reccfg : 'a
    ; hifclr : 'a
    ; hifclr_m : 'a [@bits 8]
    ; rec_cfg0 : 'a [@bits 16]
    ; rec_cfg1 : 'a [@bits 16]
    ; reccfg_pair : 'a [@bits 9]
    ; rec_cfg0_q : 'a [@bits 12]
    ; rec_cfg1_q : 'a [@bits 9]
    ; err : 'a [@bits 5]
    ; crc : 'a [@bits 16]
    ; rdb_req : 'a
    ; rdb_addr : 'a [@bits 9]
    }
  [@@deriving hardcaml]
end

let name = "protoemu_host_if"
let instance = "u_host_if"

(* the command classes of a command byte (A.5); illegal bytes are excluded by [legal] / hif_ign, not here *)
type dec =
  { nop : Signal.t
  ; read : Signal.t
  ; rdboot : Signal.t
  ; hifclr : Signal.t
  ; reccfg : Signal.t
  ; arm : Signal.t
  ; mark : Signal.t
  ; recclose : Signal.t
  ; wprog : Signal.t
  ; wcfg : Signal.t
  ; ctrl : Signal.t
  ; wevt : Signal.t
  ; wreg : Signal.t
  ; xfer : Signal.t
  }

let decode c =
  let t6 = select c 7 2 in
  { nop = c ==:. 0x01
  ; read = c ==:. 0x02
  ; rdboot = c ==:. 0x03
  ; hifclr = c ==:. 0x04
  ; reccfg = c ==:. 0x05
  ; arm = c ==:. 0x06
  ; mark = c ==:. 0x07
  ; recclose = c ==:. 0x08
  ; wprog = t6 ==:. 0x04
  ; wcfg = t6 ==:. 0x08
  ; ctrl = t6 ==:. 0x0C
  ; wevt = c ==:. 0x40
  ; wreg = t6 ==:. 0x14
  ; xfer = (select c 7 6 ==:. 2) &: (select c 1 0 ==:. 0)
  }
;;

(* the 39 legal command bytes of A.5 *)
let legal b =
  let range lo hi = (b >=:. lo) &: (b <=:. hi) in
  range 0x01 0x08
  |: range 0x10 0x12
  |: range 0x20 0x23
  |: range 0x30 0x33
  |: (b ==:. 0x40)
  |: range 0x50 0x53
  |: ((decode b).xfer &: (b <>:. 0xBC))
;;

(* the byte-step terms T(bdone, b) of hw/README.md 23.2: 17.5 and 17.8 terms that read only group-F registers other
   than hif_misosh and hif_busyf, the byte value b and its completion bdone *)
type terms =
  { act : Signal.t
  ; ill_now : Signal.t
  ; acc : Signal.t
  ; go : Signal.t
  ; x_odd : Signal.t
  ; op_wprog : Signal.t
  ; np_valid : Signal.t (* the OP fields without the pop, 17.8's priority *)
  ; np_type : Signal.t
  ; np_addr : Signal.t
  ; np_data : Signal.t
  ; hifclr_t : Signal.t (* acc AND HIFCLR AND k = 1 *)
  ; reccfg_t : Signal.t (* acc AND RECCFG AND k = 4 *)
  ; mark_pre : Signal.t (* acc AND MARK AND k = 2 AND NOT ref: MARK before its rec_state re-check *)
  ; arm_pre : Signal.t (* bdone AND k = 0 AND B = 0x06: ARM before the refusal of byte 0 *)
  ; recclose_pre : Signal.t (* bdone AND k = 0 AND B = 0x08 *)
  }

(* one combinational CRC-16/IBM-3740 step over [bits] (MSB first, A.10.2): x^16 + x^12 + x^5 + 1 *)
let crc_step crc bits =
  List.fold bits ~init:crc ~f:(fun c d ->
    let fb = msb c ^: d in
    let sh = sel_bottom c 15 in
    concat_lsb
      (List.init 16 ~f:(fun k ->
         let base = if k = 0 then gnd else bit sh (k - 1) in
         if k = 0 || k = 5 || k = 12 then base ^: fb else base)))
;;

(* [mux sel items] of Mux_tree with Signal.Unoptimized multiplexers: the constant items (the design ID bits) are not
   folded, so the O7 index stays in the netlist whatever the ID is (the placeholder ID is 0) *)
let rec unfolded_mux sel items =
  let w = width sel in
  match items with
  | [ a; b ] -> Signal.Unoptimized.mux2 sel b a
  | _ ->
    let half = List.length items / 2 in
    let low = sel_bottom sel (w - 1) in
    Signal.Unoptimized.mux2 (msb sel) (unfolded_mux low (List.drop items half)) (unfolded_mux low (List.take items half))
;;

let create ?(variant = Variant.Good) ?(params = Params.w4_w5) ?(design_id = Design_id.value) scope (i : Signal.t I.t)
  : Signal.t O.t
  =
  let ( -- ) = Scope.naming scope in
  let is v = Poly.equal variant v in
  if Params.prog_depth <> 256
  then raise_s [%message "Host_if: only PROG_DEPTH 256 is implemented" (Params.prog_depth : int)];
  let depth = params.Params.fifo_depth in
  let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
  let regw ?(init = 0) nm w =
    let d = wire w in
    Rst.reg_init scope spec ~name:nm ~init d, d
  in
  (* group P: the pad synchronisers x1 <- pad, x_s <- x1, x_p <- x_s (17.4) *)
  let sync nm ~init pad =
    let s1, s1_d = regw ~init (nm ^ "1") 1 in
    let s_s, s_s_d = regw ~init (nm ^ "_s") 1 in
    let s_p, s_p_d = regw ~init (nm ^ "_p") 1 in
    s1_d <== pad;
    s_s_d <== s1;
    s_p_d <== s_s;
    s1, s_s, s_p
  in
  let cs1, cs_s, cs_p = sync "hif_cs" ~init:1 i.cs_n in
  let sck1, sck_s, sck_p = sync "hif_sck" ~init:0 i.sck in
  let mosi1, mosi_s, mosi_p = sync "hif_mosi" ~init:0 i.mosi in
  (* group F *)
  let bitc, bitc_d = regw "hif_bitc" 3 in
  let bytec, bytec_d = regw "hif_bytec" 3 in
  let par, par_d = regw "hif_par" 1 in
  let sh, sh_d = regw "hif_sh" 7 in
  let misosh, misosh_d = regw "hif_misosh" 8 in
  let busyf, busyf_d = regw "hif_busyf" 1 in
  let cmd, cmd_d = regw "hif_cmd" 8 in
  let ign, ign_d = regw "hif_ign" 1 in
  let rf, rf_d = regw "hif_ref" 1 in
  let addr, addr_d = regw "hif_addr" 16 in
  let past, past_d = regw "hif_past" 1 in
  let hi, hi_d = regw "hif_hi" 8 in
  let hold, hold_d = regw "hif_hold" 8 in
  let snap, snap_d = regw "hif_snap" 8 in
  let rxl, rxl_d = regw "hif_rxl" 4 in
  let txl, txl_d = regw "hif_txl" 4 in
  (* group O *)
  let pop_pend, pop_pend_d = regw "hif_pop_pend" 1 in
  let pop_cnt, pop_cnt_d = regw "hif_pop_cnt" 2 in
  let pop_core, pop_core_d = regw "hif_pop_core" 2 in
  let err, err_d = regw "hif_err" 5 in
  let crc, crc_d = regw ~init:0xFFFF "hif_crc" 16 in
  let cfg0, cfg0_d = regw ~init:0xF14 "hif_rec_cfg0" 12 in
  let cfg1, cfg1_d = regw "hif_rec_cfg1" 9 in
  let idx, idx_d = regw "hif_o7_idx" 5 in
  let o7, o7_d = regw "hif_o7_out" 1 in
  (* 17.4: detection *)
  let cs_fall = (cs_p &: ~:cs_s) -- "hif_cs_fall" in
  let rise = (~:cs_s &: ~:sck_p &: sck_s &: ~:cs_fall) -- "hif_rise" in
  let last = bitc ==:. 7 in
  let bdone = (rise &: last) -- "hif_bdone" in
  let b = sh @: mosi_s in
  let k0 = bytec ==:. 0
  and k1 = bytec ==:. 1
  and k2 = bytec ==:. 2
  and k3 = bytec ==:. 3
  and k4 = bytec ==:. 4 in
  let odd3 = par &: (bytec >=:. 3)
  and even2 = ~:par &: (bytec >=:. 2) in
  let st_ge2 = bit i.rec_state 1 in
  let slice s n w = select s ((n * w) + w - 1) (n * w) in
  (* the XFER count byte CNT = {rx_avail, tx_free} of core rr / tt (A.6.8; 3 = none) from the inputs of this cycle *)
  let cnt_of ~tt ~rr =
    let rxc = Mux_tree.mux rr [ slice i.rx_count 0 4; slice i.rx_count 1 4; slice i.rx_count 2 4; zero 4 ] in
    let txc =
      Mux_tree.mux tt [ slice i.tx_count 0 4; slice i.tx_count 1 4; slice i.tx_count 2 4; of_int ~width:4 depth ]
    in
    rxc @: (of_int ~width:4 depth -: txc)
  in
  (* 17.5 byte 0: legality, refusal (from busyf and the inputs of cycle d), response *)
  let bd = decode b in
  let legal0 = legal b in
  let busy_eff = if is Busy_at_byte0 then i.busy else busyf in
  let halted_n = Mux_tree.mux (select b 1 0) [ bit i.halted 0; bit i.halted 1; bit i.halted 2; gnd ] in
  let prog_ref =
    if is No_halted_check
    then busy_eff |: Tie.tie0 scope ~name:"hif_v_halted" ~sink_from:[ halted_n ]
    else busy_eff |: ~:halted_n
  in
  let ref0 =
    (bd.rdboot
     &: ~:((i.rec_state ==:. 3) &: (if is Rdboot_no_chain_empty then vdd else i.chain_empty)))
    |: (bd.arm &: (busy_eff |: (i.ran <>:. 0) |: ~:st_ge2 |: ~:(i.chain_empty)))
    |: ((bd.mark |: bd.recclose) &: st_ge2)
    |: (bd.wprog &: prog_ref)
    |: ((bd.wcfg |: bd.ctrl |: bd.wevt |: bd.wreg |: bd.xfer) &: busy_eff)
  in
  let cnt = cnt_of ~tt:(select b 5 4) ~rr:(select b 3 2) in
  let ack = if is Ack_not_inverted then b else ~:b in
  let resp0 = mux2 ~:legal0 (ones 8) (mux2 ref0 (zero 8) (mux2 bd.xfer cnt ack)) in
  (* bytes k >= 1 *)
  let cd = decode cmd in
  let u = select cmd 1 0
  and tt = select cmd 5 4
  and rr = select cmd 3 2 in
  let ra = sel_bottom addr 8 in
  let pick l ~default = List.fold_right l ~init:default ~f:(fun (c, v) acc -> mux2 c v acc) in
  let t3 n = of_int ~width:3 n in
  (* T(bdone, b) of 23.2: legality (17.5), acceptance, the OP terms and fields of 17.8 without the pop, the strobe
     precursors; evaluated for this cycle (bdone, b) and for the next one (23.2) *)
  let byte_terms ~bdone ~b =
    let act = bdone &: ~:k0 &: ~:ign in
    let pa = select b 4 1
    and pb = bit hi 0 @: select b 7 5 in
    let reccfg_bad =
      (k1 &: (select b 7 4 <>:. 0))
      |: (k2 &: (select b 2 1 ==:. 3))
      |: (k3 &: (select b 7 1 <>:. 0))
      |: (k4 &: bit b 0 &: ((pa >:. 12) |: (pb >:. 12) |: (pa ==: pb)))
    in
    let ctrl_legal = ((u <=:. 2) &: (b >=:. 1) &: (b <=:. 6)) |: ((u ==:. 3) &: (b ==:. 1)) in
    let ill_now =
      (cd.hifclr &: k1 &: ((b ==:. 0) |: (select b 6 5 <>:. 0)))
      |: (cd.reccfg &: reccfg_bad)
      |: (cd.wcfg &: k1 &: (select b 7 6 <>:. 0))
      |: (cd.ctrl &: k1 &: ~:ctrl_legal)
      |: (cd.wevt &: k2 &: (hi ==:. 0) &: (b ==:. 0))
    in
    let acc = act &: ~:ill_now in
    let go = acc &: ~:rf in
    let x_odd = go &: cd.xfer &: odd3 in
    let op_wprog = go &: cd.wprog &: odd3
    and op_wcfg = go &: cd.wcfg &: odd3
    and op_ctrl = go &: cd.ctrl &: k1
    and op_push = x_odd &: (txl <>:. 0)
    and op_wevt = go &: cd.wevt &: k2
    and op_wreg = go &: cd.wreg &: k3 in
    let data_word = hi @: b in
    let bb = decode b in
    { act
    ; ill_now
    ; acc
    ; go
    ; x_odd
    ; op_wprog
    ; np_valid = op_wprog |: op_wcfg |: op_ctrl |: op_push |: op_wevt |: op_wreg
    ; np_type =
        pick
          [ op_wprog, t3 0; op_wcfg, t3 1; op_ctrl, t3 2; op_push, t3 3; op_wevt, t3 5; op_wreg, t3 6 ]
          ~default:(zero 3)
    ; np_addr =
        pick
          [ op_wprog, u @: ra
          ; op_wcfg, u @: zero 2 @: sel_bottom addr 6
          ; op_ctrl, u @: zero 4 @: select b 3 0
          ; op_push, tt @: zero 8
          ; op_wreg, u @: ra
          ]
          ~default:(zero 10)
    ; np_data =
        mux2 (op_wprog |: op_wcfg |: op_push |: op_wreg) data_word (mux2 op_wevt (b @: hi) (zero 16))
    ; hifclr_t = acc &: cd.hifclr &: k1
    ; reccfg_t = acc &: cd.reccfg &: k4
    ; mark_pre = acc &: cd.mark &: k2 &: ~:rf
    ; arm_pre = bdone &: k0 &: bb.arm
    ; recclose_pre = bdone &: k0 &: bb.recclose
    }
  in
  let cur = byte_terms ~bdone ~b in
  let act = cur.act
  and ill_now = cur.ill_now
  and acc = cur.acc
  and go = cur.go in
  (* 17.6: the read map R[ra], ra = addr[7:0], read in the launch cycle *)
  let rword =
    let ra6 = sel_bottom ra 6 in
    let bw = Mux_tree.mux ra6 (List.init 64 ~f:(fun j -> slice i.rmap j 16)) in
    let lo = select ra 3 0
    and h2 = select ra 5 4 in
    let valid = ((h2 <=:. 2) &: (lo <=:. 0xA)) |: ((h2 ==:. 3) &: (lo <=:. 6)) |: (ra6 ==:. 0x3A) |: (ra6 ==:. 0x3B) in
    let idw =
      mux2 (bit ra 0) (of_int ~width:16 (design_id land 0xFFFF)) (of_int ~width:16 ((design_id lsr 16) land 0xFFFF))
    in
    let wb = mux2 (select ra 5 1 ==:. 0x1C) idw (mux2 valid bw (zero 16)) in
    let hw =
      Mux_tree.mux
        (select ra 2 0)
        [ uresize err 16
        ; crc
        ; uresize (i.chain_empty @: i.rec_ovf @: i.rec_state) 16
        ; uresize i.rec_wcnt 16
        ; uresize cfg0 16
        ; uresize cfg1 16
        ; zero 16
        ; zero 16
        ]
    in
    let wh = mux2 (select ra 5 3 ==:. 0) hw (zero 16) in
    Mux_tree.mux (select ra 7 6) [ wb; wh; zero 16; zero 16 ] -- "hif_rword"
  in
  (* RDBOOT: a word exists iff NOT past AND addr < REC_WCNT *)
  let below = addr <: uresize i.rec_wcnt 16 in
  let avail = if is Rdboot_no_past then below else ~:past &: below in
  let rdw = mux2 (avail &: ~:rf) i.rec_dout (zero 16) in
  (* XFER (17.6) *)
  let snap_src = if is Snapshot_at_byte1 then cnt_of ~tt ~rr else snap in
  let min4 x y = mux2 (x <: y) x y in
  let eff_rx = min4 (select b 7 4) (select snap_src 7 4)
  and eff_tx = min4 (select b 3 0) (select snap_src 3 0) in
  let x_has = mux2 k1 (eff_rx <>:. 0) (rxl <>:. 0) in
  let x_launch = cd.xfer &: (k1 |: odd3) &: ~:rf &: x_has in
  let head = Mux_tree.mux rr [ slice i.rx_head 0 16; slice i.rx_head 1 16; slice i.rx_head 2 16; zero 16 ] in
  let xw = mux2 x_launch head (zero 16) in
  (* the word launched now (READ, RDBOOT, XFER) and the responses *)
  let word = mux2 cd.read rword (mux2 cd.rdboot rdw xw) in
  let w_hi = select word 15 8
  and w_lo = select word 7 0 in
  let c5a = of_int ~width:8 0x5A in
  let ok_resp = mux2 rf (zero 8) c5a in
  let r_read = if is Read_torn then mux2 k1 c5a (mux2 even2 w_hi w_lo) else mux2 k1 c5a (mux2 even2 w_hi hold) in
  let r_rdboot = mux2 (k1 |: k2) ok_resp (mux2 odd3 w_hi hold) in
  let r_xfer = mux2 (k1 |: odd3) w_hi hold in
  let r_other =
    if is Mark_ref_00 then mux2 (cd.mark &: k2 &: ~:rf &: st_ge2) (zero 8) ok_resp else ok_resp
  in
  let resp_cmd = mux2 cd.read r_read (mux2 cd.rdboot r_rdboot (mux2 cd.xfer r_xfer r_other)) in
  let resp = mux2 k0 resp0 (mux2 (ign |: ill_now) (ones 8) resp_cmd) -- "hif_resp" in
  (* S (17.7), the inputs and HIF_ERR of the cs_fall cycle *)
  let s_err =
    if is Err_no_hiferr then i.op_rej |: (i.ill <>:. 0) else (err <>:. 0) |: i.op_rej |: (i.ill <>:. 0)
  in
  let rxnz n = slice i.rx_count n 4 <>:. 0 in
  let status = (vdd @: i.busy @: i.attn @: s_err @: st_ge2 @: rxnz 2 @: rxnz 1 @: rxnz 0) -- "hif_status" in
  (* group F next values: 0 after every cycle with cs_s = 1 (H1) *)
  let fclear w q = mux2 cs_s (zero w) q in
  misosh_d <== fclear 8 (mux2 cs_fall status (mux2 rise (mux2 last resp (sel_bottom misosh 7 @: gnd)) misosh));
  bitc_d <== mux2 cs_s (if is Bitc_not_cleared then bitc else zero 3) (mux2 rise (bitc +:. 1) bitc);
  bytec_d <== fclear 3 (mux2 bdone (mux2 (bytec ==:. 7) bytec (bytec +:. 1)) bytec);
  par_d <== fclear 1 (mux2 bdone ~:par par);
  sh_d <== fclear 7 (mux2 rise (sel_bottom sh 6 @: mosi_s) sh);
  busyf_d <== fclear 1 (mux2 cs_fall i.busy busyf);
  cmd_d <== fclear 8 (mux2 (bdone &: k0) b cmd);
  ign_d <== fclear 1 (mux2 bdone (mux2 k0 ~:legal0 (ign |: ill_now)) ign);
  rf_d <== fclear 1 (mux2 (bdone &: k0) (legal0 &: ref0) rf);
  let inc = uresize addr 17 +:. 1 in
  let a_lo = acc &: k1 &: (cd.read |: cd.wprog |: cd.wcfg |: cd.wreg) in
  let a_hi = acc &: k1 &: (cd.rdboot |: cd.reccfg) in
  let a_k2 = acc &: k2 &: (cd.rdboot |: cd.reccfg) in
  let a_inc =
    acc
    &: ((cd.read &: (if is Read_torn then odd3 else even2))
        |: (cd.rdboot &: odd3 &: ~:rf)
        |: ((cd.wprog |: cd.wcfg) &: odd3 &: ~:rf))
  in
  addr_d
  <== fclear
        16
        (mux2
           a_lo
           (uresize b 16)
           (mux2 a_hi (b @: zero 8) (mux2 a_k2 (select addr 15 8 @: b) (mux2 a_inc (select inc 15 0) addr))));
  past_d <== fclear 1 (mux2 a_inc (past |: msb inc) past);
  let hi_load =
    acc
    &: ((cd.reccfg &: k3)
        |: (cd.mark &: k1)
        |: ((cd.wprog |: cd.wcfg |: cd.xfer) &: even2)
        |: (cd.wevt &: k1)
        |: (cd.wreg &: k2))
  in
  hi_d <== fclear 8 (mux2 hi_load b hi);
  let launch_slot = act &: ((cd.read &: even2) |: (cd.rdboot &: odd3) |: (cd.xfer &: (k1 |: odd3))) in
  hold_d <== fclear 8 (mux2 launch_slot w_lo hold);
  snap_d <== fclear 8 (mux2 (bdone &: k0) (mux2 ref0 (zero 8) cnt) snap);
  let x_k1 = go &: cd.xfer &: k1
  and x_odd = cur.x_odd in
  let dec4 x = if is Xfer_wrap then x -:. 1 else mux2 (x <>:. 0) (x -:. 1) x in
  rxl_d <== fclear 4 (mux2 x_k1 (mux2 (eff_rx <>:. 0) (eff_rx -:. 1) (zero 4)) (mux2 x_odd (dec4 rxl) rxl));
  txl_d <== fclear 4 (mux2 x_k1 eff_tx (mux2 x_odd (dec4 txl) txl));
  (* the XFER pop commit (group O): issued 4 cycles after the launch, also after CS_n rises *)
  let pop_commit = go &: x_launch in
  let pop_issue = pop_pend &: (pop_cnt ==:. 0) in
  pop_pend_d <== mux2 pop_commit vdd (mux2 pop_issue gnd pop_pend);
  pop_cnt_d
  <== mux2
        pop_commit
        (of_int ~width:2 (if is Pop_at_3 then 2 else 3))
        (mux2 (pop_pend &: (pop_cnt <>:. 0)) (pop_cnt -:. 1) pop_cnt);
  pop_core_d <== mux2 pop_commit rr pop_core;
  let pop_v = if is Pop_at_5 then reg spec pop_issue -- "hif_v_pop5" else pop_issue in
  (* 17.8: the OP bus (A.8 table u06s §1.6), 0 when no OP, in its issue cycle; [bus] puts the pop first *)
  let op_wprog = cur.op_wprog in
  let data_word = hi @: b in
  let bus ~pop ~pop_core (v, t, a, d) =
    pop |: v, mux2 pop (t3 4) t, mux2 pop (pop_core @: zero 8) a, mux2 pop (zero 16) d
  in
  (* the host_if-local actions in their action cycle (17.5, 17.8): the internal next-state equations below use these *)
  let mark_ok = if is Mark_no_recheck then vdd else ~:st_ge2 in
  let arm_c = bdone &: k0 &: bd.arm &: ~:ref0 in
  let recclose_c = bdone &: k0 &: bd.recclose &: ~:ref0 in
  let mark_c = cur.mark_pre &: mark_ok in
  let reccfg = cur.reccfg_t in
  let hifclr = cur.hifclr_t in
  (* W6-T1 (hw/README.md 23.2-23.4): the same values computed one cycle ahead and held in registers. rise_n, bdone_n,
     b_n are rise, bdone, b of the next cycle; by the lemma of 23.2, T of the next cycle = byte_terms of (bdone_n, b_n)
     on the registers of this cycle, in every state; pop_n is pop_v of the next cycle from the pop commit's D inputs. *)
  let rise_n = (~:cs1 &: ~:cs_s &: ~:sck_s &: sck1) -- "hif_n_rise" in
  let bdone_n = (rise_n &: last) -- "hif_n_bdone" in
  let nxt = byte_terms ~bdone:bdone_n ~b:(sh @: mosi1) in
  let pop_n = if is Pop_at_5 then pop_issue else pop_pend_d &: (pop_cnt_d ==:. 0) in
  let np_mask x = fclear (width x) (mux2 pop_n (zero (width x)) x) in
  let op_valid_d = np_mask nxt.np_valid
  and op_type_d = np_mask nxt.np_type
  and op_addr_d = np_mask nxt.np_addr
  and op_data_d = np_mask nxt.np_data in
  (* the D inputs themselves for Op_early (one cycle early), the registers otherwise *)
  let held nm d = if is Op_early then d else Rst.reg_init scope spec ~name:nm ~init:0 d in
  let op_valid_q = held "hif_op_valid" op_valid_d
  and op_type_q = held "hif_op_type" op_type_d
  and op_addr_q = held "hif_op_addr" op_addr_d
  and op_data_q = held "hif_op_data" op_data_d
  and pop_now = held "hif_pop_now" pop_n
  and act_hifclr = held "hif_act_hifclr" (fclear 1 nxt.hifclr_t)
  and act_reccfg = held "hif_act_reccfg" (fclear 1 nxt.reccfg_t)
  and act_mark = held "hif_act_mark" (fclear 1 nxt.mark_pre)
  and act_arm = held "hif_act_arm" (fclear 1 nxt.arm_pre)
  and act_recclose = held "hif_act_recclose" (fclear 1 nxt.recclose_pre) in
  let arm_refused = busy_eff |: (i.ran <>:. 0) |: ~:st_ge2 |: ~:(i.chain_empty) in
  let op_valid, op_type, op_addr, op_data, arm, recclose, mark, reccfg_o, hifclr_o =
    if is Comb_ref
    then (
      let v, t, a, d = bus ~pop:pop_v ~pop_core (cur.np_valid, cur.np_type, cur.np_addr, cur.np_data) in
      v, t, a, d, arm_c, recclose_c, mark_c, reccfg, hifclr)
    else (
      (* 23.4: the non-pop registers are 0 when hif_pop_now is 1 *)
      let pc = if is Op_early then pop_core_d else pop_core in
      ( pop_now |: op_valid_q
      , (pop_now |: msb op_type_q) @: sel_bottom op_type_q 2
      , (mux2 pop_now pc (zero 2) |: select op_addr_q 9 8) @: sel_bottom op_addr_q 8
      , op_data_q
      , act_arm &: ~:arm_refused
      , act_recclose &: ~:st_ge2
      , act_mark &: mark_ok
      , act_reccfg
      , act_hifclr ))
  in
  let op_valid, op_type, op_addr, op_data =
    if is Op_registered
    then
      ( reg spec op_valid -- "hif_v_op_valid"
      , reg spec op_type -- "hif_v_op_type"
      , reg spec op_addr -- "hif_v_op_addr"
      , reg spec op_data -- "hif_v_op_data" )
    else op_valid, op_type, op_addr, op_data
  in
  (* HIF_ERR (A.10.1): bits set at header completion, cleared by HIFCLR (write 1 to clear) *)
  let bit5 n = of_int ~width:5 (1 lsl n) in
  let set0 = bdone &: k0 &: ref0 in
  let e_k0 = mux2 (set0 &: bd.arm) (mux2 busy_eff (bit5 1) (bit5 2)) (mux2 (set0 &: bd.recclose) (bit5 4) (zero 5)) in
  let hdr = (if is Refbit_on_illegal then act else acc) &: rf in
  let e_hdr =
    mux2
      (hdr &: cd.wprog &: k1)
      (mux2 busy_eff (bit5 1) (bit5 0))
      (mux2
         (hdr &: (((cd.wcfg |: cd.ctrl |: cd.xfer) &: k1) |: (cd.wevt &: k2) |: (cd.wreg &: k3)))
         (bit5 1)
         (zero 5))
  in
  let mark_ref = acc &: cd.mark &: k2 &: (if is Mark_no_recheck then rf else rf |: st_ge2) in
  let e_set = e_k0 |: e_hdr |: mux2 mark_ref (bit5 3) (zero 5) in
  let e_clr = mux2 hifclr (select b 4 0) (zero 5) in
  let e_next = (err &: ~:e_clr) |: e_set in
  err_d
  <== (if is Read_clears then mux2 (act &: cd.read &: even2 &: (ra ==:. 0x40)) (zero 5) e_next else e_next);
  (* HIF_CRC (17.7): the step over {000000, n}, addr[7:0], WH, WL at each accepted WPROG word *)
  let crc_bits =
    List.init 6 ~f:(fun _ -> gnd)
    @ bits_msb u
    @ bits_msb ra
    @ (if is Crc_swapped then bits_msb b @ bits_msb hi else bits_msb hi @ bits_msb b)
  in
  let crc_reset = hifclr &: (if is Hifclr_crc_ignored then gnd else bit b 7) in
  crc_d <== mux2 op_wprog (crc_step crc crc_bits) (mux2 crc_reset (ones 16) crc);
  (* REC_CFG0/1 (A.6.10) *)
  (cfg0_d
   <==
   if is Cfg0_early
   then mux2 (acc &: cd.reccfg &: k2) (select addr 11 8 @: b) cfg0
   else mux2 reccfg (select addr 11 0) cfg0);
  cfg1_d <== mux2 reccfg (bit hi 0 @: b) cfg1;
  (* O7 (17.7, §9.14 (C)) *)
  let st = cs_s &: sck_s in
  let step = st &: mosi_s &: ~:mosi_p in
  (idx_d
   <==
   if is O7_no_reset
   then mux2 step (idx +:. 1) idx
   else mux2 (st &: ~:(cs_p &: sck_p)) (zero 5) (mux2 step (idx +:. 1) idx));
  let id_bit = unfolded_mux idx (List.init 32 ~f:(fun j -> if (design_id lsr (31 - j)) land 1 = 1 then vdd else gnd)) in
  o7_d <== (st &: id_bit);
  let miso = msb misosh |: o7 in
  let miso = if is Miso_two_regs then reg spec miso -- "hif_v_miso2" else miso in
  (* the RDBOOT word read (17.6): at the rise of bit 0 of each byte k odd >= 3 *)
  let rdb_req = rise &: (bitc ==:. 0) &: cd.rdboot &: ~:ign &: ~:rf &: odd3 &: avail in
  { O.miso
  ; op_valid
  ; op_type
  ; op_addr
  ; op_data
  ; arm
  ; recclose
  ; mark
  ; mark_tag = mux2 mark data_word (zero 16)
  ; reccfg = reccfg_o
  ; hifclr = hifclr_o
  ; hifclr_m = mux2 hifclr_o b (zero 8)
  ; rec_cfg0 = zero 4 @: cfg0
  ; rec_cfg1 = zero 7 @: cfg1
  ; reccfg_pair = mux2 reccfg_o (bit hi 0 @: b) (zero 9)
  ; rec_cfg0_q = cfg0
  ; rec_cfg1_q = cfg1
  ; err
  ; crc
  ; rdb_req
  ; rdb_addr = mux2 rdb_req (sel_bottom addr 9) (zero 9)
  }
;;

let hierarchical ?variant ?params ?design_id scope i =
  let module H = Hierarchy.In_scope (I) (O) in
  H.hierarchical ~scope ~name ~instance (create ?variant ?params ?design_id) i
;;

(* the standalone circuit of the V1 tests: every port of 17.2 is a circuit port *)
let circuit ?variant ?params ?design_id () =
  let module C = Circuit.With_interface (I) (O) in
  C.create_exn ~name:"host_if_test" (create ?variant ?params ?design_id (Scope.create ~flatten_design:true ()))
;;
