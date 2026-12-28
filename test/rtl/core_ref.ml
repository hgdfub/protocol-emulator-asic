(* The cycle-level transcription of the isa text for one core, shared by test/rtl/test_core.ml (W4-D step D1,
   moved here unchanged in step D2) and test/rtl/test_core_unit.ml (step D2); hw/README.md sections 15.8, 15.9.6.
   Written from docs/specs/isa.md at tag s13-w4a (line numbers of that tag).

   [ref_cycle] transcribes the per-cycle behaviour of a core: cycle classes (§3.1.2 L1557-1576), the §5.8
   equations with the literal bit positions of the isa text (L4090-4145), run control (§2.16 L1326-1362, §3.14
   L2299-2400), traps (§2.13.1 L1096-1117), stalling (RD-01, RD-80, RD-81), the D1 instructions (§4.2, §4.6-4.8,
   §4.12-4.15), the host write-register OP (§2.15.5 L1310-1323, RD-02) and, since step D2, the core side of PULL
   and PUSH (§4.11 L3139-3147: destination and OSR_CNT from the TX head iff TXNE, the ISR clear of PUSH ISR, the
   side-set of §5.3 item 5 L2603-2606 at retire only) and the condition result [met] (§5.8 c). The sources of
   other blocks are the fields of [blk]. Since W4-F step F1 (hw/README.md 18.4) also OUTB, INB, INBC, CTL bank 0
   CLR_ISR/CLR_OSR, the side-sets of OUTB, INB, INBC and the per-bit latch priority with the engine's write (RESET,
   side-set, direct write, engine, hold), with the outputs txh_wr/bit/idle, apull, apush, apush_word. Legality is
   Encoding.decode (the single source, checked against the isa
   §5.2 table by W4-B). *)

module E = Protoemu_isa.Encoding

(* ------------------------------------------------------------------------------------------------ *)
(* stimulus and observations                                                                        *)

type blk =
  { mutable vis : int
  ; mutable vis_prev : int
  ; mutable ws : int
  ; mutable we : int
  ; mutable osr_thr : int
  ; mutable vp_a : int
  ; mutable vp_b : int
  ; mutable txne : bool
  ; mutable rxnf : bool
  ; mutable tx_head : int (* step D2: the TX FIFO head *)
  ; mutable tx_empty_b : bool
  ; mutable rx_full_b : bool
  ; mutable underrun : bool
  ; mutable overrun : bool
  ; mutable texp : bool
  ; mutable tout : bool
  ; mutable div_halt : bool
  ; mutable tickp : bool
  ; mutable init_hold : bool
  ; mutable outb_blk : bool
  ; mutable inb_blk : bool
  ; mutable crcok : bool
  ; mutable stufferr : bool
  ; mutable pkteop : bool
  ; mutable bareeop : bool
  ; mutable pidreg : int
  (* W4-F step F1 (hw/README.md 18.3): SHIFT_CTL fields, BE_CTL[0], [1] as held; the engine's RXBIT and latch write *)
  ; mutable isr_thr : int
  ; mutable osr_dir : bool
  ; mutable isr_dir : bool
  ; mutable autopull : bool
  ; mutable autopush : bool
  ; mutable tx_idle : bool
  ; mutable tx_en : bool
  ; mutable rx_en : bool
  ; mutable rxbit : bool
  ; mutable eng_out_we : int
  ; mutable eng_out_val : int
  ; mutable eng_oe_we : int
  ; mutable eng_oe_val : int
  (* W4-F step F2 (hw/README.md 18.10.7): the packet engine's ISR and RX-port actions of this cycle *)
  ; mutable eng_ins : bool
  ; mutable eng_ins_bit : bool
  ; mutable eng_clr : bool
  ; mutable eng_close : bool
  ; mutable eng_push : bool
  }

(* the reset values of the sources (hw/README.md section 15.1) *)
let blk_reset () =
  { vis = 0
  ; vis_prev = 0
  ; ws = 0
  ; we = 0xFF
  ; osr_thr = 0
  ; vp_a = 0
  ; vp_b = 0
  ; txne = false
  ; rxnf = true
  ; tx_head = 0
  ; tx_empty_b = true
  ; rx_full_b = false
  ; underrun = false
  ; overrun = false
  ; texp = false
  ; tout = false
  ; div_halt = false
  ; tickp = false
  ; init_hold = false
  ; outb_blk = false
  ; inb_blk = false
  ; crcok = false
  ; stufferr = false
  ; pkteop = false
  ; bareeop = false
  ; pidreg = 0
  ; isr_thr = 0
  ; osr_dir = false
  ; isr_dir = false
  ; autopull = false
  ; autopush = false
  ; tx_idle = false
  ; tx_en = false
  ; rx_en = false
  ; rxbit = false
  ; eng_out_we = 0
  ; eng_out_val = 0
  ; eng_oe_we = 0
  ; eng_oe_val = 0
  ; eng_ins = false
  ; eng_ins_bit = false
  ; eng_clr = false
  ; eng_close = false
  ; eng_push = false
  }
;;

type op =
  | No_op
  | Start
  | Stop
  | Step
  | Reset
  | Wr of int * int

type obs =
  { ren : bool
  ; addr : int
  ; evt_set : int
  ; evt_clr : int
  ; fw_trap : bool
  ; pc : int
  ; run : int
  ; step : bool
  ; ran : bool
  ; x : int
  ; y : int
  ; tr : int
  ; isr : int
  ; isr_cnt : int
  ; bitc : bool
  ; osr : int
  ; osr_cnt : int
  ; vout : int
  ; voe : int
  ; ill : bool
  ; stalling : bool
  ; refetch : bool
  ; issue : bool
  ; stall : bool
  ; retire : bool
  ; trap : bool
  ; hold : bool
  ; halted : bool
  ; exec : bool
  ; met : bool (* step D2 *)
  ; txh_wr : bool (* W4-F step F1 (hw/README.md 18.3) *)
  ; txh_bit : bool
  ; txh_idle : bool
  ; apull : bool
  ; apush : bool
  ; apush_word : int
  ; fw_lost : bool (* W4-F step F2 *)
  ; evt : int
  ; dout : int
  }

let b2i b = if b then 1 else 0

let obs_list (o : obs) =
  [ "ren", b2i o.ren
  ; "addr", o.addr
  ; "evt_set", o.evt_set
  ; "evt_clr", o.evt_clr
  ; "fw_trap", b2i o.fw_trap
  ; "pc", o.pc
  ; "run", o.run
  ; "step", b2i o.step
  ; "ran", b2i o.ran
  ; "x", o.x
  ; "y", o.y
  ; "tr", o.tr
  ; "isr", o.isr
  ; "isr_cnt", o.isr_cnt
  ; "bitc", b2i o.bitc
  ; "osr", o.osr
  ; "osr_cnt", o.osr_cnt
  ; "out", o.vout
  ; "oe", o.voe
  ; "ill", b2i o.ill
  ; "stalling", b2i o.stalling
  ; "refetch", b2i o.refetch
  ; "issue", b2i o.issue
  ; "stall", b2i o.stall
  ; "retire", b2i o.retire
  ; "trap", b2i o.trap
  ; "hold", b2i o.hold
  ; "halted", b2i o.halted
  ; "exec", b2i o.exec
  ; "met", b2i o.met
  (* W4-F: the bit and kind of an OUTB to the engine and the autopush word count only with their strobe *)
  ; "txh_wr", b2i o.txh_wr
  ; "txh_bit", (if o.txh_wr then b2i o.txh_bit else 0)
  ; "txh_idle", (if o.txh_wr then b2i o.txh_idle else 0)
  ; "apull", b2i o.apull
  ; "apush", b2i o.apush
  ; "apush_word", (if o.apush then o.apush_word else 0)
  ; "fw_lost", b2i o.fw_lost
  ; "evt", o.evt
  ; "dout", o.dout
  ]
;;

(* ------------------------------------------------------------------------------------------------ *)
(* reference: the isa text, per cycle                                                                *)

type st =
  { qpc : int
  ; qrun : int
  ; qstep : bool
  ; qran : bool
  ; qx : int
  ; qy : int
  ; qtr : int
  ; qisr : int
  ; qisr_cnt : int
  ; qbitc : bool
  ; qosr : int
  ; qosr_cnt : int
  ; qout : int
  ; qoe : int
  ; qill : bool
  ; qstalling : bool
  ; qevt : int
  ; qdout : int
  }

(* isa §2.17 L1385-1391: every register, flag and counter 0, PC 0, RAN 0, EVT 0, HALTED; DOUT no reset *)
let st_reset ~dout =
  { qpc = 0
  ; qrun = 0
  ; qstep = false
  ; qran = false
  ; qx = 0
  ; qy = 0
  ; qtr = 0
  ; qisr = 0
  ; qisr_cnt = 0
  ; qbitc = false
  ; qosr = 0
  ; qosr_cnt = 0
  ; qout = 0
  ; qoe = 0
  ; qill = false
  ; qstalling = false
  ; qevt = 0
  ; qdout = dout
  }
;;

let bit v k = (v lsr k) land 1 = 1

(* the class of a legal word (Encoding.decode: a row of kind Used), None for an illegal word (isa §5.7) *)
let legal_name w =
  match E.decode ~tw:8 w with
  | Some (cls, _) when cls.E.kind = E.Used -> Some cls.E.name
  | _ -> None
;;

(* sext of a 10-bit immediate, as a 16-bit pattern (isa §4.7) *)
let sext10 n = if n land 0x200 <> 0 then (n - 0x400) land 0xFFFF else n

let ref_cycle (s : st) (b : blk) op ~set ~clr ~(mem : int array) : obs * st =
  (* cycle classes, isa §3.1.2 L1557-1576 *)
  let halted = s.qrun = 0
  and refetch = s.qrun = 1
  and inrun = s.qrun = 2 in
  let hold = inrun && b.init_hold
  and exec = inrun && not b.init_hold in
  let d = s.qdout in
  let name = legal_name d in
  let illegal = name = None in
  (* next(p), isa §2.2.3 L705 *)
  let next p = if p = b.we then b.ws else (p + 1) land 0xFF in
  let n1 = next s.qpc in
  let n2 = next n1 in
  (* condition sources, isa §5.4 L3941-3967; J, K, SE0 isa §6.10.1 L5133-5140 *)
  let visb k = bit b.vis k in
  let changed k = bit (b.vis lxor b.vis_prev) k in
  let a = visb b.vp_a
  and bb = visb b.vp_b in
  let source k =
    match k with
    | 0 -> b.tickp
    | 1 -> b.txne
    | 2 -> b.rxnf
    | 3 ->
      let v = (d lsr 2) land 3 in
      changed v && visb v = bit d 1
    | 4 -> List.exists (fun k -> bit d k && changed k) [ 0; 1; 2; 3 ]
    | 5 -> true
    | 6 -> s.qx = 0
    | 7 -> s.qy = 0
    | 8 -> s.qx <> s.qy
    | 9 | 10 | 11 | 12 -> visb (k - 9)
    | 13 -> s.qbitc
    | 14 -> (not a) && bb
    | 15 -> a && not bb
    | 16 -> (not a) && not bb
    | 17 -> b.crcok
    | 18 -> b.stufferr
    | 19 -> b.pkteop
    | 20 -> b.bareeop
    | 21 -> b.underrun
    | 22 -> b.overrun
    | 23 -> b.tout
    | _ -> bit s.qevt (k - 24)
  in
  (* isa §5.8 L4097-4113, literal positions *)
  let c = source ((d lsr 8) land 31) <> bit d 13 in
  let q00 = d lsr 14 = 0
  and q01 = d lsr 14 = 1 in
  let d7 = bit d 7
  and d6 = bit d 6
  and d5 = bit d 5 in
  let sel_t = (q00 && c) || (d lsr 8 = 0xC0 && s.qx <> 1) in
  let sel_s = q01 && (not d7) && c && (d6 || d5) in
  let group =
    d lsr 10 = 0b110001
    && (match (d lsr 8) land 3 with
        | 0 -> b.outb_blk
        | 1 -> b.inb_blk
        | 2 -> if d7 then b.rx_full_b else b.tx_empty_b
        | _ -> s.qevt land d land 0xFF = 0)
  in
  let stall_eq =
    (q01 && (not d7) && (not c) && (((not d6) && not d5) || ((not d6) && d5 && not b.texp)))
    || (q01 && d7 && (not d6) && (not d5) && b.inb_blk)
    || group
    || b.init_hold
  in
  let na_addr = if sel_t then d land 0xFF else if sel_s then n2 else n1 in
  let trap = exec && illegal in
  let stall = exec && (not trap) && stall_eq in
  let retire = exec && (not trap) && not stall_eq in
  let issue = exec && not s.qstalling in
  (* isa §3.3.2 L1655-1676: refetch ADDR = PC, REN = 1; REN = !stall & !halt *)
  let ren = refetch || (inrun && not stall_eq) in
  let addr = if exec then na_addr else s.qpc in
  (* effects: on retire, discarded by a per-core RESET OP (T-3 L1574, §3.14.7 L2393-2400) *)
  let reset = op = Reset in
  let fx = retire && not reset in
  let is n = fx && name = Some n in
  let n11 = d land 0x7FF in
  let r_ldi = (d lsr 11) land 3 in
  let alu r =
    let n = sext10 (d land 0x3FF) in
    match (d lsr 11) land 3 with
    | 0 -> (r + n) land 0xFFFF
    | 1 -> (r - n) land 0xFFFF
    | 2 -> r land n
    | _ -> r lxor n
  in
  let alu_g = bit d 10 in
  let mov_d = (d lsr 3) land 7 in
  let src =
    match d land 7 with
    | 0 -> s.qx
    | 1 -> s.qy
    | 2 -> s.qisr
    | 3 -> s.qosr
    | 4 -> s.qtr
    | 5 -> b.pidreg
    | _ -> 0
  in
  let ext_g = bit d 4 in
  let ext_v = s.qisr land ((1 lsl ((d land 15) + 1)) - 1) in
  let set_m = (d lsr 4) land 15
  and set_v = d land 15 in
  let thr = if b.osr_thr = 0 then 16 else b.osr_thr in
  (* PULL, PUSH (step D2; isa §4.11 L3139-3147): PULL r = 0 OSR, 1 X, 2 Y, 3 TR takes the TX head iff the TX
     FIFO is not empty (TXNE); PUSH ISR (r = 0) clears ISR, ISR_CNT, BITC in every case *)
  let pp = is "PULLPUSH" in
  let pp_r = (d lsr 5) land 3 in
  let pull_to r = pp && (not d7) && b.txne && pp_r = r in
  let push_isr = pp && d7 && pp_r = 0 in
  let fw_x =
    if is "LDI" && r_ldi = 0
    then Some n11
    else if is "ALU" && not alu_g
    then Some (alu s.qx)
    else if is "MOV" && mov_d = 0
    then Some src
    else if is "EXT" && not ext_g
    then Some ext_v
    else if is "DJNZ"
    then Some ((s.qx - 1) land 0xFFFF)
    else if pull_to 1
    then Some b.tx_head
    else None
  in
  let fw_y =
    if is "LDI" && r_ldi = 1
    then Some n11
    else if is "ALU" && alu_g
    then Some (alu s.qy)
    else if is "MOV" && mov_d = 1
    then Some src
    else if is "EXT" && ext_g
    then Some ext_v
    else if pull_to 2
    then Some b.tx_head
    else None
  in
  let fw_tr =
    if is "LDI" && r_ldi = 2
    then Some n11
    else if is "MOV" && mov_d = 4
    then Some src
    else if pull_to 3
    then Some b.tx_head
    else None
  in
  (* host write-register OP: the host value is stored (isa L729-730, L1320) *)
  let host k =
    match op with
    | Wr (i, v) when i = k -> Some v
    | _ -> None
  in
  let pick k cur fw =
    if reset
    then 0
    else (
      match host k with
      | Some v -> v land 0xFFFF
      | None ->
        (match fw with
         | Some v -> v
         | None -> cur))
  in
  (* W4-F step F1 (hw/README.md 18.4; isa §2.4 L750-817, §4.3, §4.9, §4.10, §4.17, §5.3): OUTB, INB, INBC, CTL bank 0 *)
  let outb = is "OUTB"
  and inb = is "INB"
  and inbc = is "INBC"
  and ctl = is "CTL" in
  (* OUTB: autopull at OSR_CNT = 0 loads the TX head (a pop) or, with the TX FIFO empty, underruns: OSR and OSR_CNT
     unchanged, the bit is TX_IDLE *)
  let au = b.autopull && s.qosr_cnt = 0 in
  let ob_pull = outb && au && b.txne in
  let ob_under = outb && au && not b.txne in
  let osr1 = if ob_pull then b.tx_head else s.qosr in
  let cnt1 = if ob_pull then thr else s.qosr_cnt in
  let ob_bit = if ob_under then b.tx_idle else if b.osr_dir then bit osr1 (thr - 1) else bit osr1 0 in
  let ob_shift = outb && not ob_under in
  let osr_sh = if b.osr_dir then (osr1 lsl 1) land 0xFFFF else osr1 lsr 1 in
  let ob_v = (d lsr 5) land 3 in
  let txh_wr = outb && ob_v = b.vp_a && b.tx_en in
  let ob_direct = outb && not txh_wr in
  (* CTL 11010001b00sssss, bank b = 0: s2 CLR_ISR, s3 CLR_OSR in the core *)
  let ctl_b0 k = ctl && (not d7) && bit d k in
  let ctl_clr_isr = ctl_b0 2
  and ctl_clr_osr = ctl_b0 3 in
  (* INB v: RXBIT on the engine's receive vpin (VP_B with RX_EN), else VIS[v]; INBC: the condition result *)
  let ib_v = (d lsr 5) land 3 in
  let ib = if inb then if ib_v = b.vp_b && b.rx_en then b.rxbit else visb ib_v else c in
  let ins = inb || inbc in
  (* W4-F step F2 (hw/README.md 18.10.7; isa §2.4 same-cycle table L776-789, RD-14): the packet engine first. A
     firmware insert (INB, INBC) or RX push (PUSH of any source) in a cycle with an engine insert, clear or push is not
     performed; MOV ISR and CTL CLR_ISR in a cycle with an engine clear or a close are not performed; each sets
     OVERRUN (fw_lost). With an engine insert alone, MOV ISR / CLR_ISR clears first and the engine's bit is inserted
     into src / 0 with ISR_CNT_before = 0. *)
  let mov_isr = is "MOV" && (d lsr 3) land 7 = 2 in
  let eng_act = b.eng_ins || b.eng_clr || b.eng_push in
  let lost_ins = ins && eng_act in
  let lost_push = pp && d7 && eng_act in
  let lost_clr = (mov_isr || ctl_clr_isr) && (b.eng_clr || b.eng_close) in
  let fw_lost = lost_ins || lost_push || lost_clr in
  let ins_f = ins && not lost_ins in
  let push_isr_f = push_isr && not lost_push in
  let mov_f = mov_isr && not lost_clr
  and clr_f = ctl_clr_isr && not lost_clr in
  let e_first = b.eng_ins && (mov_f || clr_f) in
  let base = if e_first then if mov_f then src else 0 else s.qisr in
  let bcnt = if e_first then 0 else s.qisr_cnt in
  let ibit = if b.eng_ins then b.eng_ins_bit else ib in
  let any_ins = ins_f || b.eng_ins in
  let full = bcnt >= 16 in
  let isr_ins =
    if b.isr_dir
    then ((base lsl 1) lor b2i ibit) land 0xFFFF
    else if full
    then base
    else if ibit
    then base lor (1 lsl bcnt)
    else base land lnot (1 lsl bcnt)
  in
  let cnt_ins = if full then 16 else bcnt + 1 in
  let ithr = if b.isr_thr = 0 then 16 else b.isr_thr in
  let trig = (not full) && bcnt + 1 = ithr in
  let apush = any_ins && trig && b.autopush in
  let osr_load = (is "LDI" && r_ldi = 3) || (is "MOV" && mov_d = 3) || pull_to 0 in
  let qosr =
    if reset
    then 0
    else if is "LDI" && r_ldi = 3
    then n11
    else if is "MOV" && mov_d = 3
    then src
    else if pull_to 0
    then b.tx_head
    else if ob_shift
    then osr_sh
    else if ctl_clr_osr
    then 0
    else s.qosr
  in
  let merge cur = cur land lnot set_m lor (set_v land set_m) in
  let merge_mv cur m v = cur land lnot m lor (v land m) in
  (* side-set (isa §5.3 item 5 L2603-2606) of PULLPUSH and, since W4-F, OUTB, INB, INBC: e = d[4]; s = d[3:0]: vpin
     s[3:2], kind s[1] (0 out, 1 oe), level s[0]; only at retire *)
  let ss = (pp || outb || inb || inbc) && bit d 4 in
  let ss_bit = 1 lsl ((d lsr 2) land 3) in
  let ss_set cur = if bit d 0 then cur lor ss_bit else cur land lnot ss_bit in
  (* the latches per bit (isa §3.9.3; hw/README.md 18.4): RESET, side-set, the direct write, the engine's, hold *)
  let eng_out = merge_mv s.qout b.eng_out_we b.eng_out_val
  and eng_oe = merge_mv s.qoe b.eng_oe_we b.eng_oe_val in
  let dir_out =
    if is "SETV" || is "SETX"
    then merge eng_out
    else if ob_direct
    then merge_mv eng_out (1 lsl ob_v) (if ob_bit then 0xF else 0)
    else eng_out
  in
  let dir_oe = if is "SETD" then merge eng_oe else if is "SETX" then eng_oe lor set_m else eng_oe in
  let qout = if reset then 0 else if ss && not (bit d 1) then ss_set dir_out else dir_out in
  let qoe = if reset then 0 else if ss && bit d 1 then ss_set dir_oe else dir_oe in
  let evt_set = if is "EVTS" then d land 0xFF else 0 in
  let evt_clr = if is "EVTC" then d land 0xFF else 0 in
  (* EVT(t+1) = (EVT(t) AND NOT C) OR S, isa §4.12 L3194-3196 *)
  let qevt = s.qevt land lnot (evt_clr lor clr) lor (evt_set lor set) land 0xFF in
  (* run control, isa §2.16 L1332-1340 *)
  let start_any = (op = Start || op = Step) && halted in
  let stop_any = (op = Stop || b.div_halt) && not halted in
  let to_halted = trap || stop_any || (s.qstep && retire) in
  let qrun =
    if reset
    then 0
    else if start_any
    then 1
    else if to_halted
    then 0
    else if refetch
    then 2
    else s.qrun
  in
  let qstep =
    if reset then false else if start_any then op = Step else if to_halted then false else s.qstep
  in
  let qran = if (not reset) && start_any then true else s.qran in
  let qpc =
    if reset
    then 0
    else (
      match op with
      | Wr (3, v) when halted -> v land 0xFF
      | _ -> if retire then na_addr else s.qpc)
  in
  let qill =
    if reset
    then false
    else if trap
    then true
    else (
      match op with
      | Wr (4, v) when bit v 2 -> false
      | _ -> s.qill)
  in
  let qstalling = if reset then false else if halted then s.qstalling else stall in
  let o =
    { ren
    ; addr
    ; evt_set
    ; evt_clr
    ; fw_trap = trap && not reset
    ; pc = s.qpc
    ; run = s.qrun
    ; step = s.qstep
    ; ran = s.qran
    ; x = s.qx
    ; y = s.qy
    ; tr = s.qtr
    ; isr = s.qisr
    ; isr_cnt = s.qisr_cnt
    ; bitc = s.qbitc
    ; osr = s.qosr
    ; osr_cnt = s.qosr_cnt
    ; vout = s.qout
    ; voe = s.qoe
    ; ill = s.qill
    ; stalling = s.qstalling
    ; refetch
    ; issue
    ; stall
    ; retire
    ; trap
    ; hold
    ; halted
    ; exec
    ; met = c
    ; txh_wr
    ; txh_bit = ob_bit
    ; txh_idle = ob_under
    ; apull = outb && au
    ; apush
    ; apush_word = isr_ins
    ; fw_lost
    ; evt = s.qevt
    ; dout = s.qdout
    }
  in
  let s' =
    { qpc
    ; qrun
    ; qstep
    ; qran
    ; qx = pick 0 s.qx fw_x
    ; qy = pick 1 s.qy fw_y
    ; qtr = pick 2 s.qtr fw_tr
    ; qisr =
        (if reset || b.eng_clr
         then 0
         else if any_ins
         then if apush then 0 else isr_ins
         else if push_isr_f || clr_f
         then 0
         else if mov_f
         then src
         else s.qisr)
    ; qisr_cnt =
        (if reset || b.eng_clr
         then 0
         else if any_ins
         then if apush then 0 else cnt_ins
         else if mov_f || push_isr_f || clr_f
         then 0
         else s.qisr_cnt)
    ; qbitc =
        (if reset || b.eng_clr then false else if any_ins then trig else if mov_f || push_isr_f || clr_f then false else s.qbitc)
    ; qosr
    ; qosr_cnt =
        (if reset
         then 0
         else if osr_load
         then thr
         else if ob_shift
         then if cnt1 = 0 then 0 else cnt1 - 1
         else if ctl_clr_osr
         then 0
         else s.qosr_cnt)
    ; qout
    ; qoe
    ; qill
    ; qstalling
    ; qevt
    ; qdout = (if ren then mem.(addr) else s.qdout)
    }
  in
  o, s'
;;

(* isa examples and encodings (literal bit positions of isa §4) *)
let nop = 0x2500 (* JMP NEVER: i = 1, c = ALWAYS (isa §2.9.2) *)
let ldi r n = 0x8000 lor (r lsl 11) lor (n land 0x7FF)
let alu p g n = 0xA000 lor (p lsl 11) lor (g lsl 10) lor (n land 0x3FF)
let djnz t = 0xC000 lor (t land 0xFF)
let jmp ?(inv = false) c t = (b2i inv lsl 13) lor (c lsl 8) lor (t land 0xFF)
let mov d s = 0xCF00 lor (d lsl 3) lor s
let ext g n = 0xCE00 lor (g lsl 4) lor n
let setk k m v = 0xC800 lor (k lsl 8) lor (m lsl 4) lor v
let evtw m = 0xC700 lor m
let evts m = 0xCC00 lor m
let evtc m = 0xCD00 lor m

(* step D2 encodings (literal bit positions of isa §4.11, §4.3, §4.5, §4.16) *)
(* PULLPUSH 11000110drressss; [ss] = Some (vpin, oe, level): e = 1, s = vpin:oe:level *)
let ss_bits = function
  | None -> 0
  | Some (v, oe, l) -> 0x10 lor (v lsl 2) lor (b2i oe lsl 1) lor b2i l
;;

let pull ?ss r = 0xC600 lor (r lsl 5) lor ss_bits ss
let push ?ss r = 0xC680 lor (r lsl 5) lor ss_bits ss

(* WAIT 01iccccc0mmaoooo *)
let wait ?(inv = false) ?(m = 0) ?(o = 0) c = 0x4000 lor (b2i inv lsl 13) lor (c lsl 8) lor (m lsl 5) lor o

(* ASSERT 01iccccc11kkkkkk; FAIL #k = ASSERT !ALWAYS, #k *)
let assert_ ?(inv = false) c k = 0x40C0 lor (b2i inv lsl 13) lor (c lsl 8) lor (k land 0x3F)
let fail k = assert_ ~inv:true 5 k

(* CFGW 110100000gaaaaaa *)
let cfgw g a = 0xD000 lor (g lsl 6) lor (a land 0x3F)

(* condition indices (isa §5.4) *)
let c_txne = 1
let c_rxnf = 2
let c_always = 5
let c_xz = 6
let c_underrun = 21
let c_overrun = 22
let c_tout = 23

(* W4-F step F1 encodings (literal bit positions of isa §4.9, §4.10, §4.3, §4.17, §4.18) *)
(* OUTB 110001000vvessss, INB 110001010vvessss, INBC 01iccccc100essss; [ss] as for PULLPUSH *)
let outb ?ss v = 0xC400 lor (v lsl 5) lor ss_bits ss
let inb ?ss v = 0xC500 lor (v lsl 5) lor ss_bits ss
let inbc ?(inv = false) ?ss c = 0x4080 lor (b2i inv lsl 13) lor (c lsl 8) lor ss_bits ss

(* CTL 11010001b00sssss; OUTCRC 110100100000nnnn (n = the slot count minus 1) *)
let ctl b s = 0xD100 lor (b lsl 7) lor (s land 0x1F)
let outcrc n1 = 0xD200 lor (n1 land 0xF)
