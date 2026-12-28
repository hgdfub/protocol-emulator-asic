(* protoemu reference model, parts 2a and 2b1: the replay boundary of isa.md 1.4, one [step] per cycle.

   Modelled: the decoder (Decode), the three cores' fetch, run control, every instruction class with its
   cycle count (stall, hold and trap cycles included), NCO ticks, the sticky tick, anchors, T and the
   prescaler, INIT holds, FIFOs, event flags, the divergence latch with counter, ATTN and TRIG_OUT (ASSERT
   and trap entries), configuration, the crossbar and pad equations, LISTEN, the readback delay and VIS,
   the scrub, the cycle counter, every host OP of isa A.8 with its rejections, and the host-error stop of
   isa 6.2.3 (WP7 Q33 reading A).

   Part 2b1 adds the bit engine of isa chapter 6 in both modes: slots and ticks, TXHOLD, stuffing, NRZI,
   generic CRC and OUTCRC, packet SYNC/PID/CRC5/CRC16/EOP/abort/release, the receive path with SYNC
   detection, hold-back, dribble removal and the close, the line monitor, clock recovery, LAST_JK, the
   flags, DIFF pairs, the engine-to-latch path with direct-write priority, the ISR collision rules, and the
   host-error stop with the full engine state (Vcd: the VCD export).

   Part 2b2 (delivery 1 of W3, specification tag s13-w3a) adds the shadow unit of isa chapter 8 without
   INIT claims and FOLLOW: per-pin state START/EDGE/LEVEL/REL/LRN/CLAIM with the E/L windows of the normative
   algorithm of isa 8.6.3, the pin events in the divergence latch and counter with their priority and
   HALT_ON_DIV, LEARN on direct vpins and engine learn (isa 8.10), the run-time reports of isa 5.10.6 and of
   chapters 3, 6 and 8 that the model owes, PARAM/PARAM2, and the s13-w3a changes (WP7 Q46, Q48-Q55).

   Part 2c (delivery 2) adds INIT claims (ICLAIM, isa 8.11.3 with step 2 of 8.6.3) and FOLLOW (isa 8.11.4).
   Delivery 6 (the A2 rulings of 2026-11-15): an INIT anchor ends the INIT k count (Q68 B); several LEARN inserts
   in one cycle keep the engine's bit, else the lowest vpin's, and drop the others with OVERRUN (Q63); a
   CHECK[VP_A] 1 -> 0 write clears the engine learn request (Q71).
   Delivery 7 (W4-0d): the shadow-unit and LEARN names are exported on every core, as 0 on a core without a shadow
   unit, so the export list is the same for every core and every build (isa 1.1; A2 ruling A10, Q71).
   Delivery 8 (W4, tag s13-w4a): rule (a) of C3 (owner ruling 2026-11-19, design v1 S59): a clock-recovery re-phase
   suppresses the tick of its cycle (isa 6.11, 7.3.1 case 4, 7.3.4); the receive mask is taken with the unsuppressed
   tick; a FOLLOW correction in the same cycle wins and nothing is suppressed (see [core_cycle]).
   Delivery 9 (W4, tag s13-w4a): a packet close of every class, not only a data close with ACC_L = 1, beats a MOV ISR
   or CTL CLR_ISR in the same cycle: the close acts alone, the firmware write is not performed, OVERRUN <- 1 (isa 2.4
   table); firmware inserts and pushes are still blocked only by an engine insert, clear or push.
   Delivery 10 (W6-M1, tag s13-w5a): the engine learn request REQ (isa 8.10.3 L7678-L7684) is written by every learn
   slot that starts on VP_A, also in its pin's step-0 cycle (readings register RD-117) and when ldrop drops it (RD-123),
   after the cycle's sample or overlap clear. *)

exception Not_modelled of string

type build = {
  fifo_depth : int;     (* FIFO_DEPTH: 8, or 6 under area-ladder step 4 *)
  init_rtl : bool;      (* INIT_RTL *)
  follow_rtl : bool;    (* FOLLOW_RTL *)
  shd_present : int;    (* SHD_PRESENT[2:0], bit n = core n has a shadow unit *)
  latch_present : bool; (* LATCH_PRESENT *)
  pkt_hw : int;         (* PKT_HW[2:0], bit n = core n has packet hardware *)
  rec_depth_log2 : int; (* PARAM2[3:0]: log2 of the record-SRAM depth (9 for 512x16, 8 for 256x16) *)
}

let default_build =
  { fifo_depth = 8; init_rtl = true; follow_rtl = true; shd_present = 1; latch_present = true; pkt_hw = 7;
    rec_depth_log2 = 9 }

type op = { typ : int; addr : int; data : int }

type run = Halted | Fetch | Run

(* TXHOLD (B1 exception 1): value, valid, kind IDLE, mark F *)
type txhold = { tv : bool; tvalue : int; tidle : bool; tf : bool }

(* INIT_HOLD and the INIT operands it needs while the hold runs (WP7 Q35) *)
type ihold = { active : bool; io : bool; ip : int; iv : int; itr0 : bool }

(* per-pin shadow state (isa 8.6.1): K (codes below), Y, A *)
type spin = { pk : int; py : int; pa : int }

let lam = 3                                     (* λ, isa 8.1.3 *)
let k_none = 0
let k_start = 1
let k_edge = 2
let k_level = 3
let k_rel = 4
let k_lrn = 5
let k_claim = 6
let k_iclaim = 7
let spin_none = { pk = k_none; py = 0; pa = 0 }
let spin_start = { pk = k_start; py = 0; pa = 0 }

(* J of isa 3.3.8: the extra cycle of a taken jump; the model implements J = 1 only (isa 1.10) *)
let j_taken = 1

type core = {
  mutable pc : int; mutable run : run; mutable step : bool; mutable ran : bool;
  mutable dout : int option;                         (* None = X (no fetch since power-up) *)
  mutable x : int; mutable y : int;
  mutable isr : int; mutable isr_cnt : int; mutable bitc : bool;
  mutable osr : int; mutable osr_cnt : int;
  mutable t : int; mutable ps : int; mutable tr : int; mutable tout : bool;
  mutable acc : int; mutable tickp : bool;
  mutable merged : bool;                             (* model diagnostic: TICKP holds merged ticks *)
  mutable txhold : txhold;
  mutable rq_crc_init : bool; mutable rq_be_reset : bool; mutable rq_pkt_start : bool;
  mutable rq_pkt_end : bool; mutable rq_outcrc : int option;
  mutable crc_ok : bool; mutable stuff_err : bool; mutable pkt_eop : bool; mutable bare_eop : bool;
  mutable pidreg : int; mutable rxbit : int;
  (* the B1 set of isa 6.4.3 (PIDREG and RXBIT above) *)
  mutable nrzi_st : int; mutable stuff_cnt : int; mutable crc_r : int; mutable tx_ph : int; mutable slot_cnt : int;
  mutable crc_p : bool; mutable end_p : bool; mutable txcls : int; mutable sync_z : int; mutable rx_bits : int;
  mutable hb : int; mutable crc_bb : bool; mutable stf_pend : bool; mutable stf_stk : bool; mutable acc_l : bool;
  (* B1 exception 4: the packet-mode line monitor and LAST_JK *)
  mutable se0_cnt : int; mutable eopq : bool; mutable rx_ph : int; mutable last_jk : int;
  mutable out : int; mutable oe : int;
  mutable txf : int list; mutable rxf : int list;    (* head first *)
  mutable underrun : bool; mutable overrun : bool; mutable ill : bool;
  cfg : int array;                                   (* 64 configuration registers *)
  mutable shadow : bool;                             (* MODE: false DRIVE, true SHADOW *)
  mutable ih : ihold;
  mutable stalling : bool;  (* the instruction in DOUT stalled in the previous cycle (it has issued) *)
  (* the shadow unit (cores with SHD_PRESENT[n] = 1), isa 8.6, 8.10 *)
  mutable shd : spin array;                          (* per-pin state of vpins 0..3 *)
  mutable lrn_lvl : int; mutable lrn_valid : bool;   (* LEARN interface: learned level and valid (isa 8.10.3) *)
  mutable lrn_req : bool;                            (* engine learn request: the learn slot pending on VP_A is
                                                        the engine's (questions.txt Q62) *)
  (* model diagnostics without hardware state (isa 5.10.6), never compared *)
  mutable rc : int;                                  (* running cycles so far (INIT anchor lag k) *)
  mutable last_anchor : int option;                  (* rc before the last WAIT anchor; None after restart/reset *)
  mutable slot_pending : bool;                       (* a timeout WAIT retired on its timeout path *)
  mutable dw_prev : (int * int * int * int * int) option;  (* direct writes of the previous retire cycle *)
  mutable cfg_held : string list;                    (* configuration reports whose condition held at the last tick *)
  mutable susp : bool;                               (* a generic CRC phase suspension already reported *)
}

type latch = {
  kind : int; lcycle : int; lcore : int; lpc : int; lvpin : int;
  expected : int; observed : int; err : int; code : int;
}

let latch_empty =
  { kind = 0; lcycle = 0; lcore = 0; lpc = 0; lvpin = 0; expected = 0; observed = 0; err = 0; code = 0 }

type t = {
  b : build;
  mem : int array array;
  mutable cores : core array;
  mutable evt : int;
  mutable counter : int;
  mutable vis_prev : int;
  mutable rbv1 : int; mutable rbv2 : int; mutable rbe1 : int; mutable rbe2 : int;
  mutable latch : latch;
  mutable divcnt : int;
  mutable tp0 : bool; mutable tp1 : bool;
  mutable op_rej : bool;
  osel_uo : int array;   (* select of uo_out[0..6] *)
  osel_uio : int array;  (* select of uio[0..7] *)
  mutable listen_en : bool;
  mutable scrub_active : bool;
  mutable scrub_addr : int;
  mutable stopped : string option;   (* host error (isa 6.2.3): the chip is no longer stepped *)
  mutable cyc : int;                 (* model steps since creation (diagnostic) *)
  mutable warnings : (int * string) list;  (* (cycle counter, report), newest first *)
}

(* program-macro port of one core in one cycle (isa 3.3.3); paddr = None: don't care *)
type port = { men : bool; wen : bool; ren : bool; paddr : int option; din : int }

(* the P1 monitor signals of isa 3.14.8 for one core in one cycle *)
type mon = {
  refetch : bool; issue : bool; stall : bool; retire : bool; trap : bool; hold : bool; halted_c : bool;
  tick : bool;    (* an NCO tick event of the core in this cycle (after suppression by a restart, an anchor or a
                     clock-recovery re-phase, isa 7.3.4) *)
  tick_d : bool;  (* the tick is delivered (not an engine-owned slot) *)
}

type outputs = {
  uo_out : int; uio_out : int; uio_oe : int; pcs : int array; valid : bool; warn : string list;
  ports : port array; mons : mon array;
  events : latch list;                (* every divergence event of the cycle, in latch priority order *)
  accepts : (int * int * int) list;   (* ACCEPTs of the shadow unit: (core, vpin, err) *)
}

let port_off = { men = false; wen = false; ren = false; paddr = None; din = 0 }
let mon_halted =
  { refetch = false; issue = false; stall = false; retire = false; trap = false; hold = false; halted_c = true;
    tick = false; tick_d = false }

let prog_depth = 256
let scrub_cycles = 256

let ihold0 = { active = false; io = false; ip = 0; iv = 0; itr0 = false }
let txhold0 = { tv = false; tvalue = 0; tidle = false; tf = false }

let cfg_reset () =
  let a = Array.make 64 0 in
  a.(0x10) <- (prog_depth - 1) lsl 8;  (* WRAP_END = PROG_DEPTH - 1 *)
  a

let core_reset () = {
  pc = 0; run = Halted; step = false; ran = false; dout = None;
  x = 0; y = 0; isr = 0; isr_cnt = 0; bitc = false; osr = 0; osr_cnt = 0;
  t = 0; ps = 0; tr = 0; tout = false; acc = 0; tickp = false; merged = false;
  txhold = txhold0;
  rq_crc_init = false; rq_be_reset = false; rq_pkt_start = false; rq_pkt_end = false; rq_outcrc = None;
  crc_ok = false; stuff_err = false; pkt_eop = false; bare_eop = false; pidreg = 0; rxbit = 0;
  nrzi_st = 0; stuff_cnt = 0; crc_r = 0; tx_ph = 0; slot_cnt = 0; crc_p = false; end_p = false; txcls = 0;
  sync_z = 0; rx_bits = 0; hb = 0; crc_bb = false; stf_pend = false; stf_stk = false; acc_l = false;
  se0_cnt = 0; eopq = false; rx_ph = 0; last_jk = 0;
  out = 0; oe = 0; txf = []; rxf = []; underrun = false; overrun = false; ill = false;
  cfg = cfg_reset (); shadow = false; ih = ihold0; stalling = false;
  shd = Array.make 4 spin_none; lrn_lvl = 0; lrn_valid = false; lrn_req = false;
  rc = 0; last_anchor = None; slot_pending = false; dw_prev = None; cfg_held = []; susp = false;
}

let copy_core c = { c with cfg = Array.copy c.cfg; shd = Array.copy c.shd }

let create ?(build = default_build) () =
  if (not build.latch_present) && build.shd_present land 7 <> 0 then
    invalid_arg "Model.create: LATCH_PRESENT = 0 only together with SHD_PRESENT = 0b000 (isa 1.10)";
  {
  b = build;
  mem = Array.init 3 (fun _ -> Array.make prog_depth 0);
  cores = Array.init 3 (fun _ -> core_reset ());
  evt = 0; counter = 0; vis_prev = 0; rbv1 = 0; rbv2 = 0; rbe1 = 0; rbe2 = 0;
  latch = latch_empty; divcnt = 0; tp0 = false; tp1 = false; op_rej = false;
  osel_uo = Array.make 7 0; osel_uio = Array.make 8 0; listen_en = true;
  scrub_active = true; scrub_addr = 0; stopped = None; cyc = 0; warnings = [];
}

let busy s = s.scrub_active
let attn s = s.b.latch_present && s.latch.kind <> 0
let trig s = s.tp0 || s.tp1

(* ------------------------------------------------------------------ configuration fields (isa 2.15.3) *)

let bitv w i = (w lsr i) land 1
let bset w i = (w lsr i) land 1 = 1
let thr_of f = if f = 0 then 16 else f
let osr_thr c = thr_of (c.cfg.(0) land 0xF)
let isr_thr c = thr_of ((c.cfg.(0) lsr 4) land 0xF)
let osr_msb c = bset c.cfg.(0) 8
let isr_msb c = bset c.cfg.(0) 9
let autopull c = bset c.cfg.(0) 10
let autopush c = bset c.cfg.(0) 11
let nostall c = bset c.cfg.(0) 12
let tx_idle c = bitv c.cfg.(0) 13
let k_t c = c.cfg.(1) land 0xF
let t_src_tick c = bset c.cfg.(1) 4
let nco_per c = ((c.cfg.(3) land 0xFF) lsl 16) lor c.cfg.(2)
let nco_h c = ((c.cfg.(5) land 0xFF) lsl 16) lor c.cfg.(4)
let clkrec_en c = bset c.cfg.(6) 0
let tx_en c = bset c.cfg.(8) 0
let rx_en c = bset c.cfg.(8) 1
let wrap_start c = c.cfg.(0x10) land 0xFF
let wrap_end c = (c.cfg.(0x10) lsr 8) land 0xFF
let insel c i = (c.cfg.(0x11) lsr (4 * i)) land 0xF
let od c i = bset c.cfg.(0x12) i
let vp_a c = c.cfg.(0x13) land 3
let vp_b c = (c.cfg.(0x13) lsr 2) land 3
let pkt_mode c = bset c.cfg.(0x13) 5
let halt_on_div c = bset c.cfg.(0x15) 0
let check_mask c = c.cfg.(0x18) land 0xF
let learn_bit c = bset c.cfg.(0x18) 4
let follow_en c = bset c.cfg.(0x06) 1

let shd s n = bset s.b.shd_present n
let follow_present s n = s.b.follow_rtl && shd s n

(* storage mask of a per-core address; None = unused address (rejected) *)
let core_cfg_mask s n a =
  match a with
  | 0x00 -> Some 0x3FFF | 0x01 -> Some 0x1F | 0x02 -> Some 0xFFFF | 0x03 -> Some 0xFF
  | 0x04 -> Some 0xFFFF | 0x05 -> Some 0xFF
  | 0x06 -> Some (if follow_present s n then 0xF3 else 0xF1)
  | 0x08 -> Some 0x1F | 0x09 | 0x0A | 0x0B | 0x0C -> Some 0xFFFF | 0x0D -> Some 0x3FF | 0x0E -> Some 0x1
  | 0x10 -> Some 0xFFFF | 0x11 -> Some 0xFFFF | 0x12 -> Some 0xF | 0x13 -> Some 0x3F | 0x14 -> Some 0x3F
  | 0x15 -> Some 0x1 | 0x18 -> Some 0x1F | 0x19 -> Some 0xFFFF
  | _ -> None

let next c p = if p = wrap_end c then wrap_start c else (p + 1) mod prog_depth

(* ------------------------------------------------------------------ pads (isa 9.6) and VIS (isa 3.11) *)

let vbit v i = (v lsr i) land 1

let listen_active s v = s.listen_en && vbit v 4 = 1

(* uio pad j: (uio_out, uio_oe, sd) *)
let uio_pad s lis j =
  let code = s.osel_uio.(j) in
  if code = 0 then (0, 0, 0)
  else if code <= 12 then begin
    let n = (code - 1) / 4 and i = (code - 1) mod 4 in
    let c = s.cores.(n) in
    let o = vbit c.out i and e = vbit c.oe i in
    let isod = od c i in
    let eoe = if isod then e land (1 - o) else e in
    let gate = (not c.shadow) && not lis in
    let pe = if gate then eoe else 0 in
    ((if isod then 0 else o), pe, (if isod then 0 else pe))
  end
  else
    let pe = if lis then 0 else 1 in
    let po = if code = 13 then (if attn s then 1 else 0) else (if trig s then 1 else 0) in
    (po, pe, pe)

let uo_pin s lis k =
  let code = s.osel_uo.(k) in
  if code = 0 then 0
  else if code <= 12 then begin
    let n = (code - 1) / 4 and i = (code - 1) mod 4 in
    let c = s.cores.(n) in
    if od c i then 0
    else if (not c.shadow) && not lis then vbit c.out i land vbit c.oe i
    else 0
  end
  else if code = 13 then (if attn s then 1 else 0)
  else if code = 14 then (if trig s then 1 else 0)
  else 0 (* 15-19: FRAME/TRACE legs are outside the boundary; the boundary drives 0 *)

let pads s v =
  let lis = listen_active s v in
  let uo = ref 0 and po = ref 0 and pe = ref 0 and sd = ref 0 in
  for k = 0 to 6 do uo := !uo lor (uo_pin s lis k lsl k) done;
  for j = 0 to 7 do
    let o, e, d = uio_pad s lis j in
    po := !po lor (o lsl j); pe := !pe lor (e lsl j); sd := !sd lor (d lsl j)
  done;
  (!uo, !po, !pe, !sd)

let vis_of s v =
  let v = v land 0x1FFF in
  let low = v land 0x1F and hi = (v lsr 5) land 0xFF in
  let hi' = (s.rbe2 land s.rbv2) lor (lnot s.rbe2 land hi) in
  low lor ((hi' land 0xFF) lsl 5)

(* ------------------------------------------------------------------ conditions (isa 5.4) *)

let cond s o vis idx dlow =
  let vin i = vbit vis (insel o i) in
  let prev i = vbit s.vis_prev (insel o i) in
  match idx with
  | 0 -> o.tickp
  | 1 -> o.txf <> []
  | 2 -> List.length o.rxf <> s.b.fifo_depth
  | 3 ->
    let v = (dlow lsr 2) land 3 and l = (dlow lsr 1) land 1 in
    vin v = l && prev v <> l
  | 4 ->
    let r = ref false in
    for v = 0 to 3 do if bset dlow v && vin v <> prev v then r := true done;
    !r
  | 5 -> true
  | 6 -> o.x = 0
  | 7 -> o.y = 0
  | 8 -> o.x <> o.y
  | 9 | 10 | 11 | 12 -> vin (idx - 9) = 1
  | 13 -> o.bitc
  | 14 | 15 | 16 ->
    let a = vin (vp_a o) and b = vin (vp_b o) in
    (match idx with 14 -> a = 0 && b = 1 | 15 -> a = 1 && b = 0 | _ -> a = 0 && b = 0)
  | 17 -> o.crc_ok
  | 18 -> o.stuff_err
  | 19 -> o.pkt_eop
  | 20 -> o.bare_eop
  | 21 -> o.underrun
  | 22 -> o.overrun
  | 23 -> o.tout
  | _ -> bset s.evt (idx - 24)

(* ------------------------------------------------------------------ host OPs (isa A.8) *)

type opeff =
  | ONone
  | OReject
  | OProg of int * int * int          (* core, pc, word *)
  | OCfg of int * int * int           (* core, address, stored value *)
  | OChip of int * int                (* chip address, stored value *)
  | OStart of int * bool              (* core, step *)
  | OStop of int
  | OReset of int
  | OMode of int * bool               (* core, SHADOW *)
  | OClearLatch
  | OPush of int * int
  | OPop of int
  | OEvt of int * int                 (* set, clear *)
  | OReg of int * int * int           (* core, index, data *)
  | OErrClr of int                    (* data of the ERR_CLR write *)

let halted c = c.run = Halted

let uo_selects_vpin s n i = Array.exists (fun code -> code = 1 + (4 * n) + i) s.osel_uo

let check_chip_cfg s a d =
  let od_code code = code >= 1 && code <= 12 && od s.cores.((code - 1) / 4) ((code - 1) mod 4) in
  let uo_fields nf =
    let fs = List.init nf (fun k -> (d lsr (5 * k)) land 0x1F) in
    if List.exists (fun f -> f >= 20 || od_code f) fs then OReject
    else OChip (a, d land ((1 lsl (5 * nf)) - 1))
  in
  match a with
  | 0x00 | 0x01 -> uo_fields 3
  | 0x02 -> uo_fields 1
  | 0x03 | 0x04 ->
    if List.exists (fun k -> (d lsr (4 * k)) land 0xF = 15) [ 0; 1; 2; 3 ] then OReject else OChip (a, d)
  | 0x05 -> OChip (a, d land 1)
  | _ -> OReject

let check_core_cfg s n a d =
  match core_cfg_mask s n a with
  | None -> OReject
  | Some m ->
    let v = d land m in
    let c = s.cores.(n) in
    let bad =
      match a with
      | 0x11 -> List.exists (fun k -> (v lsr (4 * k)) land 0xF >= 13) [ 0; 1; 2; 3 ]
      | 0x12 -> List.exists (fun i -> bset v i && (not (od c i)) && uo_selects_vpin s n i) [ 0; 1; 2; 3 ]
      | 0x13 -> bset v 5 && not (bset s.b.pkt_hw n)
      | 0x18 | 0x19 -> not (shd s n)
      | _ -> false
    in
    if bad then OReject else OCfg (n, a, v)

let check_op s (op : op) =
  let addr = op.addr land 0x3FF and data = op.data land 0xFFFF in
  let unit = addr lsr 8 and low = addr land 0xFF in
  match op.typ land 7 with
  | 0 -> if unit = 3 || not (halted s.cores.(unit)) then OReject else OProg (unit, low, data)
  | 1 ->
    if low land 0xC0 <> 0 then OReject
    else if unit = 3 then check_chip_cfg s (low land 0x3F) data
    else check_core_cfg s unit (low land 0x3F) data
  | 2 ->
    if low land 0xF0 <> 0 || data <> 0 then OReject
    else begin
      let sub = low land 0xF in
      if unit = 3 then (if sub = 1 then OClearLatch else OReject)
      else
        let h = halted s.cores.(unit) in
        match sub with
        | 1 -> if h then OStart (unit, false) else OReject
        | 2 -> OStop unit
        | 3 -> if h then OStart (unit, true) else OReject
        | 4 -> OReset unit
        | 5 | 6 -> if h then OMode (unit, sub = 6) else OReject
        | _ -> OReject
    end
  | 3 ->
    if unit = 3 || low <> 0 || List.length s.cores.(unit).txf >= s.b.fifo_depth then OReject
    else OPush (unit, data)
  | 4 -> if unit = 3 || low <> 0 || data <> 0 || s.cores.(unit).rxf = [] then OReject else OPop unit
  | 5 -> if addr <> 0 || data = 0 then OReject else OEvt (data land 0xFF, data lsr 8)
  | 6 ->
    if unit = 3 then (if low = 0 then OErrClr data else OReject)
    else begin
      match low with
      | 0 | 1 | 2 | 4 -> OReg (unit, low, data)
      | 3 -> if halted s.cores.(unit) then OReg (unit, 3, data) else OReject
      | _ -> OReject
    end
  | _ -> OReject

(* ------------------------------------------------------------------ bit engine helpers (isa chapter 6) *)

let nrzi_en c = bset c.cfg.(8) 2
let stuff_en c = bset c.cfg.(8) 3
let crc_en c = bset c.cfg.(8) 4
let stuff_run_n c = (c.cfg.(0x0D) land 7) + 1
let stuff_runval c = bitv c.cfg.(0x0D) 3
let stuff_insval c = bitv c.cfg.(0x0D) 4
let crc_msb_out c = bset c.cfg.(0x0D) 5
let crc_width c = ((c.cfg.(0x0D) lsr 6) land 0xF) + 1
let diff c = bset c.cfg.(0x13) 4
let rx_accept c = bset c.cfg.(0x0E) 0
let se0_min c = max (c.cfg.(0x14) land 0x3F) 1
let clkrec_adv c = (c.cfg.(6) lsr 4) land 0xF

(* TX_PH codes (isa 6.4.3) and RX_PH *)
let ph_idle = 0
let ph_sync = 1
let ph_data = 2
let ph_crc = 3
let ph_eop = 4
let ph_abort = 5
let ph_release = 6
let ph_pcrc = 7
let rx_hunt = 0
let rx_pid = 1
let rx_payload = 2

(* isa 6.9.1 *)
let crc_step w poly r b =
  let mask = (1 lsl w) - 1 in
  let fb = ((r lsr (w - 1)) land 1) lxor b in
  ((r lsl 1) land mask) lxor (if fb = 1 then poly land mask else 0)

(* pair state of two levels (isa 6.10.1): 0 J, 1 K, 2 SE0, 3 SE1 *)
let pair_state a b = if a = 0 && b = 1 then 0 else if a = 1 && b = 0 then 1 else if a = 0 then 2 else 3

(* one ISR insert by the INB rules (isa 2.4): (ISR, ISR_CNT, BITC, autopush word) *)
let isr_insert c ~isr ~cnt b =
  let thr = isr_thr c in
  let trg = cnt < 16 && cnt + 1 = thr in
  let isr' =
    if isr_msb c then ((isr lsl 1) land 0xFFFF) lor b
    else if cnt < 16 then (isr land lnot (1 lsl cnt)) lor (b lsl cnt)
    else isr
  in
  if autopush c && trg then (0, 0, true, Some (isr' land ((1 lsl thr) - 1))) else (isr', min (cnt + 1) 16, trg, None)

(* ------------------------------------------------------------------ one core in one cycle *)

(* the firmware's and the engine's action on ISR and the RX FIFO write port in one cycle (isa 2.4 table) *)
type fw_isr = FwNone | FwInsPush | FwClear

type eng_isr =
  | ENone
  | EInsert of int                 (* hardware insert of one bit *)
  | EClear                         (* ISR, ISR_CNT, BITC <- 0 at the 8th PID bit *)
  | EClose of int * int * bool     (* dribble t, status word without [7:0], last byte goes to [7:0] *)

type cres = {
  n : core;                          (* the core's state at the next edge, before host overrides *)
  mutable ev : (int * bool) option;  (* divergence event of this core: (code, from ASSERT) *)
  mutable evts : int; mutable evtc : int;
  mutable restart_fw : bool;         (* CFGW to NCO_PER_L/H *)
  mutable tcfg_fw : bool;            (* CFGW to T_CFG *)
  mutable tx_pop : bool;             (* PULL or autopull took the TX head *)
  mutable rx_push : int option;      (* the one RX FIFO push of the cycle (firmware or engine), accepted *)
  mutable set_under : bool; mutable set_over : bool; mutable set_ill : bool;
  mutable warns : string list;
  mutable pin_evs : latch list;      (* LATE / EXTRA / FW 0x41 of this core's shadow unit, in latch priority
                                        order; cycle, core and PC are filled in by [step] *)
  mutable accepts : (int * int) list;  (* ACCEPTs of this cycle: (vpin, err), vpin order *)
  mutable retired : bool;            (* an instruction retired in this cycle *)
  mutable port : port;               (* program-macro port of this cycle *)
  mutable mn : mon;                  (* P1 monitor signals of this cycle *)
}

let sext10 n = if n land 0x200 <> 0 then n - 0x400 else n

(* clock-unit or tick-unit expiry of the reference implementation of isa 7.8.3 *)
let t_expire c ~t_eff ~ps_eff =
  if t_src_tick c then t_eff = 0 else t_eff = 0 || (t_eff = 1 && ps_eff = (1 lsl k_t c) - 1)

let core_cycle_once s i (o : core) vis ~host_restart ~host_tcfg ~follow_wins =
  let n = copy_core o in
  let r = { n; ev = None; evts = 0; evtc = 0; restart_fw = false; tcfg_fw = false; tx_pop = false;
            rx_push = None; set_under = false; set_over = false; set_ill = false; warns = []; pin_evs = []; accepts = [];
            retired = false;
            port = { men = true; wen = false; ren = false; paddr = None; din = 0 };
            mn = { mon_halted with halted_c = o.run = Halted } } in
  let warn m = r.warns <- Printf.sprintf "core%d: %s" i m :: r.warns in
  let running = o.run <> Halted in
  let cons = ref false in
  let anchor = ref None in               (* Some h: anchor with offset h (1/256 cycle) *)
  let t_tick_update = ref None in        (* Some t_eff: tick-unit T bookkeeping waits for tick_d *)
  let depth = s.b.fifo_depth in
  let rx_full = List.length o.rxf >= depth in
  let pm = pkt_mode o in
  (* LEARN (isa 8.10): a learn OUTB, and engine learn, as held in this cycle *)
  let learn_on = shd s i && o.shadow && learn_bit o in
  let learn_outb v = learn_on && bset (check_mask o) v && not (v = vp_a o && tx_en o && (pm || diff o)) in
  let elearn = learn_on && (not pm) && (not (diff o)) && tx_en o && bset (check_mask o) (vp_a o) in
  let lrn_start = ref None      (* a learn slot with reference this cycle on a direct vpin *)
  and eng_lrn = ref false       (* this cycle's tick is an engine learn slot on VP_A *)
  and lrn_ins_eng = ref None    (* LEARN insert of a learned data bit at the sample tick *)
  and iend_v = ref None in      (* the INIT hold ends here through the peer edge, on this vpin *)
  (* what the instruction does to state the engine shares; resolved after the engine update *)
  let fw_isr = ref FwNone and fw_push = ref None in
  let new_ctl1 = ref 0 and new_outcrc = ref None and outb_hold = ref None and markf = ref false in
  let im_out = ref 0 and im_oe = ref 0 in
  let set_out k b = n.out <- (n.out land lnot (1 lsl k)) lor (b lsl k); im_out := !im_out lor (1 lsl k) in
  let set_oe k b = n.oe <- (n.oe land lnot (1 lsl k)) lor (b lsl k); im_oe := !im_oe lor (1 lsl k) in
  if running then begin
    n.rc <- o.rc + 1;
    (* INIT hold logic: every running cycle with INIT_HOLD = 1, the refetch cycle included (isa 8.11.3) *)
    if o.ih.active then begin
      let ih = o.ih in
      let sel = insel o ih.iv in
      let edge = vbit vis sel = ih.ip && vbit s.vis_prev sel <> ih.ip in
      let expired = ih.io && (ih.itr0 || t_expire o ~t_eff:o.t ~ps_eff:o.ps) in
      if edge then begin
        n.ih <- ihold0;
        iend_v := Some ih.iv;
        n.last_anchor <- None;   (* Q68 B: an INIT anchor ends the INIT k count, like a restart or reset *)
        let hd = nco_h o in
        let h' = max ((hd - 0x300) land 0xFFFFFF) 0x100 in
        anchor := Some h';
        if ih.io then n.tout <- false;
        if hd < 0x400 then warn (Printf.sprintf "firmware error: INIT anchor with H < 4.0 (H = 0x%06X)" hd)
      end
      else if expired then begin n.ih <- ihold0; n.tout <- true end
      else if ih.io && not ih.itr0 then begin
        if t_src_tick o then t_tick_update := Some o.t
        else if o.ps = (1 lsl k_t o) - 1 then begin n.ps <- 0; n.t <- o.t - 1 end
        else n.ps <- o.ps + 1
      end
    end;
    if o.run = Fetch then begin
      (* refetch cycle: ADDR = PC, REN = 1; nothing issues *)
      n.dout <- Some s.mem.(i).(o.pc);
      n.run <- Run;
      n.stalling <- false;
      r.port <- { r.port with ren = true; paddr = Some o.pc };
      r.mn <- { r.mn with refetch = true }
    end
    else if o.ih.active then begin
      (* hold cycle: REN = 0; no field of DOUT acts *)
      n.stalling <- false;
      r.mn <- { r.mn with hold = true }
    end
    else begin
      let d = match o.dout with Some d -> d | None -> failwith "internal: execute cycle with DOUT = X" in
      let instr = Decode.decode d in
      let lrn_outb = match instr with Decode.Outb { v; _ } -> learn_outb v | _ -> false in
      let q00 = d lsr 14 = 0 and q01 = d lsr 14 = 1 in
      let inv = bset d 13 and idx = (d lsr 8) land 0x1F in
      let cval = cond s o vis idx (d land 0xF) <> inv in
      let n1 = next o o.pc in
      let n2 = next o n1 in
      let issue = not o.stalling in
      let texp =
        if issue then o.tr = 0 || ((not (t_src_tick o)) && t_expire o ~t_eff:o.tr ~ps_eff:0)
        else t_expire o ~t_eff:o.t ~ps_eff:o.ps
      in
      let d7 = bset d 7 and d6 = bset d 6 and d5 = bset d 5 in
      let ns = nostall o in
      let trig_pre = o.isr_cnt < 16 && o.isr_cnt + 1 = isr_thr o in
      let outb_blk = autopull o && o.osr_cnt = 0 && o.txf = [] && not ns in
      let inb_blk = autopush o && trig_pre && rx_full && not ns in
      let stall =
        (q01 && (not d7) && (not cval) && (((not d6) && not d5) || ((not d6) && d5 && not texp)))
        || (q01 && d7 && (not d6) && (not d5) && inb_blk)
        || (d lsr 10 = 0b110001
            && (match (d lsr 8) land 3 with
                | 0 -> outb_blk && not lrn_outb   (* a learn OUTB never blocks (isa 8.10.1) *)
                | 1 -> inb_blk
                | 2 -> if d7 then rx_full && not ns else o.txf = [] && not ns
                | _ -> s.evt land d land 0xFF = 0))
      in
      let selt = (q00 && cval) || (d lsr 8 = 0xC0 && o.x <> 1) in
      let sels = q01 && (not d7) && cval && (d6 || d5) in
      let addr = if selt then d land 0xFF else if sels then n2 else n1 in
      if not stall then n.dout <- Some s.mem.(i).(addr);
      r.port <- { r.port with ren = not stall; paddr = Some addr };
      let is_trap = match instr with Decode.Illegal _ -> true | _ -> false in
      r.mn <- { r.mn with issue; trap = is_trap; stall = stall && not is_trap; retire = (not stall) && not is_trap };
      (* run-time reports at the issue of a word (isa 5.10.6, WP7 Q49, Q50; isa 8.11.3, Q55) *)
      if issue then begin
        (match instr with
         | Decode.Jmp _ when o.slot_pending ->
           warn (Printf.sprintf "JMP in a timeout slot: the timeout path pays %d cycle (J = %d; isa 5.10.6)" j_taken j_taken)
         | _ -> ());
        n.slot_pending <- false;
        (match instr with
         | Decode.Inbc _ -> warn "every INBC is reported: it consumes a pending tick (isa 5.10.6)"
         | Decode.Wait { inv = true; c = 0; _ } -> warn "WAIT on inverted TICK (isa 5.10.6)"
         | Decode.Wait { inv = true; c = 3; _ } -> warn "WAIT on inverted EDGE (isa 5.10.6)"
         | Decode.Wait { inv = true; c = 4; _ } -> warn "WAIT on inverted CHG (isa 5.10.6)"
         | Decode.Wait { inv = false; c = 5; m = 0; a = false; _ } -> warn "WAIT ALWAYS without timeout or anchor (isa 5.10.6)"
         | Decode.Assert { inv = false; c = 5; _ } -> warn "ASSERT ALWAYS (isa 5.10.6)"
         | Decode.Init _ ->
           warn (match o.last_anchor with
               | Some a -> Printf.sprintf "INIT anchor lag k = %d (isa 8.11.3)" (o.rc + 1 - a)
               | None -> "INIT anchor lag: no anchor (the last phase event is an NCO restart or a reset; isa 8.11.3)")
         | _ -> ())
      end;
      match instr with
      | Decode.Illegal _ ->
        (* trap cycle (isa 4.21): REN and ADDR as in any issue cycle; PC stays; halt; ILL; FW 0x40 *)
        n.run <- Halted; n.step <- false; n.stalling <- false; n.ill <- true; r.set_ill <- true;
        if s.b.latch_present then r.ev <- Some (0x40, false)
      | _ when stall ->
        n.stalling <- true;
        (match instr with
         | Decode.Wait { m = 1; _ } ->
           (* own wait bookkeeping (isa 7.8.3 reference implementation); TR(e) >= 1 here *)
           let t_eff = if issue then o.tr else o.t and ps_eff = if issue then 0 else o.ps in
           if t_src_tick o then begin t_tick_update := Some t_eff; n.ps <- ps_eff end
           else if ps_eff = (1 lsl k_t o) - 1 then begin n.ps <- 0; n.t <- t_eff - 1 end
           else begin n.ps <- ps_eff + 1; n.t <- t_eff end
         | _ -> ())
      | _ ->
        (* retire *)
        r.retired <- true;
        n.pc <- addr; n.stalling <- false;
        if o.step then begin n.run <- Halted; n.step <- false end;
        let sideset e ss =
          if e then begin
            let vp = (ss lsr 2) land 3 and lvl = ss land 1 in
            if bset ss 1 then set_oe vp lvl else set_out vp lvl
          end
        in
        let insert b =
          fw_isr := FwInsPush;
          let isr', cnt', bitc', push = isr_insert o ~isr:o.isr ~cnt:o.isr_cnt b in
          n.isr <- isr'; n.isr_cnt <- cnt'; n.bitc <- bitc';
          match push with
          | Some w -> if not rx_full then fw_push := Some w else begin n.overrun <- true; r.set_over <- true end
          | None -> ()
        in
        let set_reg r' v =
          match r' with 0 -> n.x <- v | 1 -> n.y <- v | 2 -> n.tr <- v
                      | _ -> begin n.osr <- v; n.osr_cnt <- osr_thr o end
        in
        (match instr with
         | Decode.Jmp _ -> ()
         | Decode.Djnz _ -> n.x <- (o.x - 1) land 0xFFFF
         | Decode.Wait { c; a; m; inv; _ } ->
           if m = 1 || m = 2 then n.tout <- not cval;
           if (m = 1 || m = 2) && not cval then n.slot_pending <- true;
           if a && cval then begin anchor := Some (max (nco_h o) 0x100); n.last_anchor <- Some o.rc end;
           if c = 0 && (not inv) && cval then cons := true
         | Decode.Inbc { e; s = ss; _ } -> insert (if cval then 1 else 0); cons := true; sideset e ss
         | Decode.Assert { k; _ } -> if (not cval) && s.b.latch_present then r.ev <- Some (k, true)
         | Decode.Ldi { r = rr; n = imm } -> set_reg rr imm
         | Decode.Alu { p; g; n = imm } ->
           let v = sext10 imm land 0xFFFF in
           let a = if g = 0 then o.x else o.y in
           let res = (match p with 0 -> a + v | 1 -> a - v | 2 -> a land v | _ -> a lxor v) land 0xFFFF in
           if g = 0 then n.x <- res else n.y <- res
         | Decode.Outb { v; e; s = ss } when lrn_outb ->
           (* learn OUTB (isa 8.10.1): no OSR, OSR_CNT, autopull or TX FIFO access, no UNDERRUN, no latch write;
              on the engine's TX vpin a data-less TXHOLD entry (VALUE kept, WP7 Q54), else a learn slot at c *)
           if v = vp_a o && tx_en o then outb_hold := Some (0, false, true) else lrn_start := Some v;
           cons := true;
           sideset e ss
         | Decode.Outb { v; e; s = ss } ->
           if learn_on && bset (check_mask o) v && v = vp_a o && tx_en o && (pm || diff o) then
             warn (Printf.sprintf "OUTB to VP_A (vp%d) outside LEARN's scope (PKT_MODE = 1 or DIFF = 1): an ordinary OUTB, predicted from the latches (isa 8.10.3)" v);
           let osr_l, cnt_l, popped, under =
             if autopull o && o.osr_cnt = 0 then
               match o.txf with w :: _ -> (w, osr_thr o, true, false) | [] -> (o.osr, o.osr_cnt, false, true)
             else (o.osr, o.osr_cnt, false, false)
           in
           let b =
             if under then begin
               n.underrun <- true; r.set_under <- true; tx_idle o
             end
             else begin
               let thr = osr_thr o in
               let b = if osr_msb o then (osr_l lsr (thr - 1)) land 1 else osr_l land 1 in
               n.osr <- (if osr_msb o then (osr_l lsl 1) land 0xFFFF else osr_l lsr 1);
               n.osr_cnt <- max (cnt_l - 1) 0;
               b
             end
           in
           if popped then r.tx_pop <- true;
           if v = vp_a o && tx_en o then outb_hold := Some (b, under, false)
           else begin
             set_out v b;
             (* isa 6.2.2: also with VP_A = VP_B (then TX_EN = 0 here) *)
             if diff o && v = vp_b o then warn (Printf.sprintf "OUTB to VP_B (vp%d) in pair mode is a direct write" v);
             if e && (not (bset ss 1)) && (ss lsr 2) land 3 = v then
               warn (Printf.sprintf "side-set on vp%d beats the OUTB data bit on the same latch" v)
           end;
           cons := true;
           sideset e ss
         | Decode.Inb { v; e; s = ss } ->
           let b = if v = vp_b o && rx_en o then o.rxbit else vbit vis (insel o v) in
           insert b; cons := true; sideset e ss
         | Decode.Pull { r = rr; e; s = ss } ->
           (match o.txf with
            | w :: _ ->
              r.tx_pop <- true;
              (match rr with 0 -> begin n.osr <- w; n.osr_cnt <- osr_thr o end
                           | 1 -> n.x <- w | 2 -> n.y <- w | _ -> n.tr <- w)
            | [] -> begin n.underrun <- true; r.set_under <- true end);
           sideset e ss
         | Decode.Push { r = rr; e; s = ss } ->
           fw_isr := FwInsPush;
           let v =
             match rr with 0 -> o.isr land ((1 lsl isr_thr o) - 1) | 1 -> o.x | 2 -> o.y | _ -> o.pidreg
           in
           if not rx_full then fw_push := Some v else begin n.overrun <- true; r.set_over <- true end;
           if rr = 0 then begin n.isr <- 0; n.isr_cnt <- 0; n.bitc <- false end;
           sideset e ss
         | Decode.Evtw _ -> ()
         | Decode.Evts { m } -> r.evts <- m
         | Decode.Evtc { m } -> r.evtc <- m
         | Decode.Set { kind; m; v } ->
           for k = 0 to 3 do
             if bset m k then begin
               let b = vbit v k in
               if kind = 1 then set_oe k b
               else begin
                 set_out k b;
                 if kind = 2 then set_oe k 1
               end
             end
           done
         | Decode.Ext { g; n = cnt } ->
           let v = o.isr land ((1 lsl (cnt + 1)) - 1) in
           if g = 0 then n.x <- v else n.y <- v
         | Decode.Mov { d = dd; s = src } ->
           let v = match src with 0 -> o.x | 1 -> o.y | 2 -> o.isr | 3 -> o.osr | 4 -> o.tr | _ -> o.pidreg in
           (match dd with
            | 0 -> n.x <- v | 1 -> n.y <- v
            | 2 -> begin fw_isr := FwClear; n.isr <- v; n.isr_cnt <- 0; n.bitc <- false end
            | 3 -> begin n.osr <- v; n.osr_cnt <- osr_thr o end
            | _ -> n.tr <- v)
         | Decode.Cfgw { g; a } ->
           let m = match core_cfg_mask s i a with Some m -> m | None -> 0 in
           n.cfg.(a) <- (if g = 0 then o.x else o.y) land m;
           if a = 0x02 || a = 0x03 then r.restart_fw <- true;
           if a = 0x01 then r.tcfg_fw <- true
         | Decode.Ctl { b = 0; s = ss } ->
           if bset ss 0 then n.underrun <- false;
           if bset ss 1 then n.overrun <- false;
           if bset ss 2 then begin fw_isr := FwClear; n.isr <- 0; n.isr_cnt <- 0; n.bitc <- false end;
           if bset ss 3 then begin n.osr <- 0; n.osr_cnt <- 0 end;
           if bset ss 4 then begin n.crc_ok <- false; n.stuff_err <- false; n.pkt_eop <- false; n.bare_eop <- false end
         | Decode.Ctl { s = ss; _ } ->
           new_ctl1 := !new_ctl1 lor ss;
           if bset ss 3 && pm then markf := true
         | Decode.Outcrc { n = w } ->
           new_outcrc := Some w;
           if not pm then markf := true;
           (* isa 4.18, 5.10.6: reported in both modes (in packet mode the request is also discarded) *)
           if w + 1 <> crc_width o then
             warn (Printf.sprintf "OUTCRC width %d differs from the CRC width W = %d" (w + 1) (crc_width o))
         | Decode.Init { o = io; p; v } ->
           if s.b.init_rtl && shd s i && o.shadow then begin
             n.ih <- { active = true; io; ip = p; iv = v; itr0 = io && o.tr = 0 };
             if io && o.tr >= 1 then begin n.t <- o.tr; n.ps <- 0 end
           end
         | Decode.Illegal _ -> ())
    end
  end;
  (* ---- NCO, part 1: the tick of this cycle (isa 7.3.1, 7.3.4; a FOLLOW correction does not change the tick) ---- *)
  let restart = host_restart || r.restart_fw in
  if restart then n.last_anchor <- None;   (* INIT k report: the last phase event is a restart *)
  let p = max (nco_per o) 0x100 in
  let sum5 = o.acc + 256 in
  (* the unsuppressed tick (isa 6.11): case 5 of isa 7.3.1 after cases 1 (restart), 2 (halted) and 3 (anchor) *)
  let tick5 = running && (not restart) && !anchor = None && sum5 >= p in
  let start_ok = o.rq_pkt_start && pm && tx_en o && o.tx_ph = ph_idle in
  let s0 = tick5 && start_ok in
  (* receive mask (isa 6.13.7): from the applying tick s0 through the release slot's tick; taken with the
     unsuppressed tick (isa 6.11 "When active") *)
  let masked = pm && (o.tx_ph <> ph_idle || s0) in
  let ps = pair_state (vbit vis (insel o (vp_a o))) (vbit vis (insel o (vp_b o))) in
  (* clock-recovery trigger (isa 6.11) *)
  let rec_on = running && (if pm then rx_en o && not masked else clkrec_en o && rx_en o && not (tx_en o)) in
  let trigger =
    rec_on
    && (if diff o then (ps = 0 || ps = 1) && ps <> o.last_jk
        else vbit vis (insel o (vp_b o)) <> vbit s.vis_prev (insel o (vp_b o)))
  in
  (* rule (a) (isa 6.11, 7.3.1 case 4, 7.3.4; design v1 S59): a re-phase suppresses the tick of its cycle. A restart
     or an anchor beats it (tick5 is 0 there), and so does a FOLLOW correction (isa 7.5.8): then no re-phase occurs
     and nothing is suppressed. follow_wins is this cycle's FOLLOW decision, settled by [core_cycle] *)
  let rephase = trigger && not follow_wins in
  let tick = tick5 && not rephase in
  let contested = tick5 && trigger && follow_present s i && follow_en o in
  let mon_on = running && pm && rx_en o && not masked in
  let eop_cycle = mon_on && o.eopq && ps <> 2 in
  (* ---- the engine's tick update (isa 6.4.2) ---- *)
  let owned = ref false and consumed = ref false and eng = ref ENone in
  let em_out = ref 0 and ev_out = ref 0 and em_oe = ref 0 and ev_oe = ref 0 in
  let crcok_ev = ref None and stufferr_ev = ref false and flags_clr = ref false in
  let close_flags = ref None and bare = ref false in
  let outcrc_left = ref o.rq_outcrc in
  if tick then begin
    let ph0 = o.tx_ph in
    let w = crc_width o in
    let wmask = (1 lsl w) - 1 in
    let busy_pkt = pm && (ph0 <> ph_idle || o.rx_ph <> rx_hunt) in
    (* configuration reports, once each time the condition is entered (isa 6.2.3, WP7 Q51) *)
    let conds =
      (if pm && not (rx_en o) then [ "packet mode with RX_EN = 0 (no receive)" ] else [])
      @ (if pm && not (tx_en o) then [ "packet mode with TX_EN = 0 (no transmit)" ] else [])
      @ (if pm && not (diff o) then [ "packet mode with DIFF = 0 (single-ended)" ] else [])
      @ (if (not pm) && tx_en o && rx_en o then [ "generic TX_EN = RX_EN = 1: the receive side is ignored" ] else [])
      @ (if diff o && vp_a o = vp_b o then
           [ "DIFF = 1 with VP_A = VP_B: the VP_B write wins and every receive sample is a no-bit slot" ] else [])
    in
    List.iter (fun m -> if not (List.mem m o.cfg_held) then warn m) conds;
    n.cfg_held <- conds;
    (* a generic CRC phase suspended by TX_EN = 0: once per suspension, at its first tick (isa 6.5.4) *)
    let susp_now = (not pm) && ph0 = ph_crc && not (tx_en o) in
    if susp_now && not o.susp then warn "TX_EN cleared during a generic CRC phase (phase suspended)";
    n.susp <- susp_now;
    let dir_tx_pre = if pm then ph0 <> ph_idle || start_ok else tx_en o in
    let dir_rx_pre = (not dir_tx_pre) && rx_en o in
    let line_tx_level () =
      if diff o then (if pair_state (vbit o.out (vp_a o)) (vbit o.out (vp_b o)) = 1 then 1 else 0)
      else vbit o.out (vp_a o)
    in
    let rx_level () = if diff o then (if ps = 1 then 1 else 0) else vbit vis (insel o (vp_b o)) in
    (* step 2: requests retired in cycles <= x-1 *)
    if o.rq_be_reset then begin
      n.stuff_cnt <- 0;
      n.nrzi_st <- (if dir_rx_pre then rx_level () else line_tx_level ());
      n.crc_p <- false;
      if n.tx_ph = ph_crc then n.tx_ph <- ph_idle;
      if busy_pkt then warn "BE_RESET applied inside a packet"
    end;
    if o.rq_crc_init then begin
      n.crc_r <- o.cfg.(0x0A) land wmask;
      if not pm then crcok_ev := Some (n.crc_r = o.cfg.(0x0C) land wmask);
      if busy_pkt then warn "CRC_INIT applied inside a packet"
    end;
    if o.rq_pkt_start then begin
      if not pm then warn "PKT_TX_START with PKT_MODE = 0 discarded"
      else if not (tx_en o) then warn "PKT_TX_START with TX_EN = 0 discarded"
      else if ph0 <> ph_idle then warn "PKT_TX_START while a packet is being transmitted: no effect"
      else begin
        (* SYNC_Z <- 0 with RX_PH <- HUNT (isa 6.12.1, s13-w3a, WP7 Q46) *)
        n.tx_ph <- ph_sync; n.slot_cnt <- 7; flags_clr := true; n.rx_ph <- rx_hunt; n.sync_z <- 0; n.nrzi_st <- 0;
        n.stuff_cnt <- 0
      end
    end;
    if o.rq_pkt_end then begin
      if not pm then warn "PKT_TX_END with PKT_MODE = 0 discarded"
      else if ph0 <> ph_data then warn "PKT_TX_END outside the DATA phase discarded"
      else n.end_p <- true
    end;
    (match o.rq_outcrc with
     | None -> ()
     | Some nf ->
       if ph0 = ph_idle then begin
         outcrc_left := None;
         if pm then warn "OUTCRC with PKT_MODE = 1 discarded"
         else begin
           if n.crc_p then warn "OUTCRC latched after CRC_P (one CRC phase of the new width follows)";
           n.crc_p <- true; n.slot_cnt <- nf
         end
       end);
    (* step 3: slot decision and data path *)
    let ph = n.tx_ph in
    let dir_tx = if pm then ph <> ph_idle else tx_en o in
    let dir_rx = (not dir_tx) && rx_en o in
    let nrzi = pm || nrzi_en o in
    let write_a lvl = let k = vp_a o in em_out := !em_out lor (1 lsl k); ev_out := (!ev_out land lnot (1 lsl k)) lor (lvl lsl k) in
    let write_b lvl = let k = vp_b o in em_out := !em_out lor (1 lsl k); ev_out := (!ev_out land lnot (1 lsl k)) lor (lvl lsl k) in
    let oe_pins v =
      let set k = em_oe := !em_oe lor (1 lsl k); ev_oe := (!ev_oe land lnot (1 lsl k)) lor (v lsl k) in
      set (vp_a o); if diff o then set (vp_b o)
    in
    (* in engine learn the transmit side does not encode: no NRZI, no line write, no STUFF_CNT or CRC_R change *)
    let tx_enc = not elearn in
    let emit_level lvl = if tx_enc then begin n.nrzi_st <- lvl; write_a lvl; if diff o then write_b (1 - lvl) end in
    let emit_bit b = if tx_enc then emit_level (if nrzi then (if b = 0 then 1 - n.nrzi_st else n.nrzi_st) else b) in
    let sn, srv, siv = if pm then (6, 1, 0) else (stuff_run_n o, stuff_runval o, stuff_insval o) in
    let count_bit b applies = if applies then n.stuff_cnt <- (if b = srv then min (n.stuff_cnt + 1) 15 else 0) in
    let tx_count b applies = if tx_enc then count_bit b applies in
    let next_or_end next_ph next_cnt =
      if n.slot_cnt = 0 then begin n.tx_ph <- next_ph; n.slot_cnt <- next_cnt end else n.slot_cnt <- n.slot_cnt - 1
    in
    (* engine learn (isa 8.10.3): the receive side first processes the learned level of the previous slot,
       whatever RX_EN holds; a level is discarded at a tick at which engine learn no longer holds *)
    if o.lrn_valid then begin
      n.lrn_valid <- false;
      if elearn then begin
        let lvl = o.lrn_lvl in
        let d = if nrzi then (if lvl = n.nrzi_st then 1 else 0) else lvl in
        n.nrzi_st <- lvl;
        let applies = stuff_en o in
        if applies && n.stuff_cnt = sn then begin n.stuff_cnt <- 0; if d <> siv then stufferr_ev := true end
        else begin
          count_bit d applies;
          n.rxbit <- d;
          if crc_en o then begin
            n.crc_r <- crc_step w o.cfg.(0x09) n.crc_r d;
            crcok_ev := Some (n.crc_r = o.cfg.(0x0C) land wmask)
          end;
          lrn_ins_eng := Some d
        end
      end
    end;
    if dir_tx then begin
      let applies =
        if pm then ph = ph_sync || ph = ph_data || ph = ph_pcrc || (ph = ph_eop && n.slot_cnt = 2)
        else stuff_en o && (ph = ph_idle || ph = ph_crc)
      in
      let cls = n.txcls in
      let pkt_w () = if cls = 1 then 5 else 16 in
      let crc_slot_emit wb =
        if tx_enc then begin
          let msb = pm || crc_msb_out o in
          let wm = (1 lsl wb) - 1 in
          let b = if msb then (n.crc_r lsr (wb - 1)) land 1 else n.crc_r land 1 in
          n.crc_r <- (if msb then (n.crc_r lsl 1) land wm else (n.crc_r land wm) lsr 1);
          count_bit b applies; emit_bit b
        end;
        if elearn then eng_lrn := true
      in
      let start_abort () =
        (* isa 6.12.4: the triggering tick is the first of 7 ABORT slots, engine-owned *)
        n.tx_ph <- ph_abort; n.end_p <- false; n.underrun <- true; r.set_under <- true; owned := true;
        emit_level n.nrzi_st; n.slot_cnt <- 5
      in
      let data_slot (hold : txhold) =
        consumed := true;
        if hold.tidle then begin
          if pm then start_abort ()
          else emit_level (if diff o then 0 else tx_idle o)   (* idle slot: raw level, no NRZI, stuffing or CRC *)
        end
        else begin
          let b = hold.tvalue in
          tx_count b applies;
          if elearn then eng_lrn := true;
          if pm then begin
            let sent = n.slot_cnt in
            if sent < 8 then begin
              if sent = 0 then n.txcls <- (n.txcls land 2) lor b;
              if sent = 1 then n.txcls <- (n.txcls land 1) lor (b lsl 1);
              n.slot_cnt <- sent + 1;
              if sent + 1 = 8 then (match n.txcls with 1 -> n.crc_r <- 0x1F | 3 -> n.crc_r <- 0xFFFF | _ -> ())
            end
            else (match n.txcls with
                | 1 -> n.crc_r <- crc_step 5 0x05 n.crc_r b
                | 3 -> n.crc_r <- crc_step 16 0x8005 n.crc_r b
                | _ -> ())
          end
          else if crc_en o && tx_enc then begin
            n.crc_r <- crc_step w o.cfg.(0x09) n.crc_r b;
            crcok_ev := Some (n.crc_r = o.cfg.(0x0C) land wmask)
          end;
          emit_bit b
        end
      in
      if applies && n.stuff_cnt = sn then begin
        (* row 1: stuff slot *)
        owned := true; if tx_enc then n.stuff_cnt <- 0; emit_bit siv;
        if elearn then eng_lrn := true
      end
      else if ph = ph_sync then begin
        owned := true;
        if n.slot_cnt = 7 then oe_pins 1;
        let b = if n.slot_cnt = 0 then 1 else 0 in
        tx_count b applies; emit_bit b; next_or_end ph_data 0
      end
      else if ph = ph_crc then begin owned := true; crc_slot_emit w; next_or_end ph_idle 0 end
      else if ph = ph_pcrc then begin owned := true; crc_slot_emit (pkt_w ()); next_or_end ph_eop 2 end
      else if ph = ph_eop then begin
        owned := true;
        write_a 0; if diff o then write_b (if n.slot_cnt = 0 then 1 else 0);
        next_or_end ph_release 0
      end
      else if ph = ph_abort then begin owned := true; emit_level n.nrzi_st; next_or_end ph_eop 2 end
      else if ph = ph_release then begin owned := true; oe_pins 0; n.tx_ph <- ph_idle; n.slot_cnt <- 0 end
      else if o.txhold.tv && o.txhold.tf then data_slot o.txhold                     (* row 3 *)
      else if n.crc_p || n.end_p then begin
        (* row 4 *)
        owned := true;
        if pm then begin
          n.end_p <- false;
          if n.slot_cnt < 8 || cls = 0 || cls = 2 then begin
            n.tx_ph <- ph_eop; write_a 0; if diff o then write_b 0; n.slot_cnt <- 1
          end
          else begin
            let wb = pkt_w () in
            let wm = (1 lsl wb) - 1 in
            n.tx_ph <- ph_pcrc; n.crc_r <- (n.crc_r lxor wm) land wm; n.slot_cnt <- wb - 1;
            crc_slot_emit wb; next_or_end ph_eop 2
          end
        end
        else begin
          n.crc_p <- false; n.tx_ph <- ph_crc;
          if tx_enc then n.crc_r <- (n.crc_r lxor o.cfg.(0x0B)) land wmask;
          crc_slot_emit w; next_or_end ph_idle 0
        end
      end
      else if o.txhold.tv then data_slot o.txhold                                      (* row 5 *)
      else if pm && ph = ph_data then start_abort ()                                   (* row 6 *)
    end
    else if dir_rx then begin
      if pm && eop_cycle then owned := true
      else begin
        let sample = if diff o then (if ps = 0 then Some 0 else if ps = 1 then Some 1 else None) else Some (rx_level ()) in
        match sample with
        | None -> owned := true
        | Some lvl ->
          let d = if nrzi then (if lvl = n.nrzi_st then 1 else 0) else lvl in
          n.nrzi_st <- lvl;
          let applies = if pm then n.rx_ph <> rx_hunt else stuff_en o in
          if applies && n.stuff_cnt = sn then begin
            owned := true; n.stuff_cnt <- 0;
            if d <> siv then (if pm then n.stf_pend <- true else stufferr_ev := true)
          end
          else begin
            count_bit d applies;
            n.rxbit <- d;
            if not pm then begin
              if crc_en o then begin
                n.crc_r <- crc_step w o.cfg.(0x09) n.crc_r d;
                crcok_ev := Some (n.crc_r = o.cfg.(0x0C) land wmask)
              end
            end
            else if n.rx_ph = rx_hunt then begin
              if d = 0 then n.sync_z <- min (n.sync_z + 1) 3
              else if n.sync_z = 3 then begin
                (* SYNC detected (isa 6.13.3) *)
                n.rx_ph <- rx_pid; n.rx_bits <- 0; n.sync_z <- 0; n.pidreg <- 0; n.stuff_cnt <- 1;
                n.stf_pend <- false; n.stf_stk <- false; flags_clr := true
              end
              else n.sync_z <- 0
            end
            else if n.rx_ph = rx_pid then begin
              n.pidreg <- (n.pidreg lsr 1) lor (d lsl 7);
              let k = n.rx_bits land 7 in
              if k = 7 then begin
                let cls = n.pidreg land 3 in
                if cls = 1 then n.crc_r <- 0x1F else if cls = 3 then n.crc_r <- 0xFFFF;
                if cls = 3 then n.acc_l <- rx_accept o;
                if cls = 1 || (cls = 3 && n.acc_l) then eng := EClear;
                n.stf_stk <- n.stf_stk || n.stf_pend; n.stf_pend <- false;
                n.rx_ph <- rx_payload; n.rx_bits <- 0
              end
              else n.rx_bits <- (n.rx_bits land lnot 7) lor (k + 1)
            end
            else begin
              (* PAYLOAD (isa 6.13.4) *)
              let cls = n.pidreg land 3 in
              let stk_before = n.stf_stk in
              let entered = ((n.rx_bits lsr 3) * 8) + (n.rx_bits land 7) in
              (match cls with
               | 1 -> n.crc_r <- crc_step 5 0x05 n.crc_r d
               | 3 -> n.crc_r <- crc_step 16 0x8005 n.crc_r d
               | _ -> ());
              if cls = 1 then begin if (not stk_before) && entered < 11 then eng := EInsert d end
              else if cls = 3 && n.acc_l then begin
                if (not stk_before) && n.rx_bits lsr 3 >= 2 then eng := EInsert (n.hb land 1);
                n.hb <- (n.hb lsr 1) lor (d lsl 15)
              end;
              let k = n.rx_bits land 7 in
              if k = 7 then begin
                n.rx_bits <- min ((n.rx_bits lsr 3) + 1) 15 lsl 3;
                n.crc_bb <- (match cls with 1 -> n.crc_r = 0x0C | 3 -> n.crc_r = 0x800D | _ -> false);
                n.stf_stk <- n.stf_stk || n.stf_pend; n.stf_pend <- false
              end
              else n.rx_bits <- n.rx_bits + 1
            end
          end
      end
    end;
    if pm && (not dir_tx) && o.txhold.tv then begin
      consumed := true; warn "stray OUTB: TXHOLD discarded at an IDLE-phase tick (isa 6.12.5)"
    end
  end;
  (* ---- packet-mode line monitor (isa 6.13.2): SE0 filter, EOP, close ---- *)
  if running then begin
    if mon_on then begin
      if ps = 2 then begin
        n.se0_cnt <- min (o.se0_cnt + 1) 63;
        n.eopq <- o.eopq || o.se0_cnt + 1 >= se0_min o
      end
      else begin
        n.se0_cnt <- 0; n.eopq <- false;
        if o.eopq then begin
          let valid = ps = 0 in
          if o.rx_ph = rx_hunt then (if valid then bare := true)
          else begin
            (* close (isa 6.13.5) on the state left by the earlier ticks *)
            let nbytes = o.rx_bits lsr 3 and t = o.rx_bits land 7 in
            if o.rx_ph = rx_pid then close_flags := Some (false, o.stf_stk)
            else begin
              let cls = o.pidreg land 3 in
              let pid_ok = o.pidreg land 0xF = (lnot (o.pidreg lsr 4)) land 0xF in
              let base = pid_ok && (not o.stf_stk) && valid in
              let verdict =
                match cls with
                | 1 -> nbytes = 2 && o.crc_bb && base
                | 3 -> nbytes >= 2 && nbytes <= 10 && o.crc_bb && base
                | _ -> nbytes = 0 && base
              in
              close_flags := Some (verdict, o.stf_stk);
              if cls = 3 && o.acc_l then begin
                let npay = if nbytes >= 2 then nbytes - 2 else 0 in
                let st = (npay lsl 8) lor (((o.pidreg lsr 2) land 3) lsl 12)
                         lor ((if verdict then 1 else 0) lsl 14) lor ((if o.stf_stk then 1 else 0) lsl 15) in
                eng := EClose (t, st, verdict && npay land 1 = 1);
                if t > 0 && (isr_msb o || isr_thr o <> 16) then
                  warn "dribble removal with ISR_DIR = 1 or ISR_THR <> 16 (isa 6.13.4)"
              end
            end;
            n.rx_ph <- rx_hunt
          end
        end
      end
    end
    else begin n.se0_cnt <- 0; n.eopq <- false end;
    (* LAST_JK: every running cycle, both modes, during the mask too *)
    if ps = 0 then n.last_jk <- 0 else if ps = 1 then n.last_jk <- 1
  end;
  (* ---- NCO, part 2: ACC (restart > halted > anchor > clock-recovery correction > normal); the trigger is
     computed in part 1 ---- *)
  (* ACC* of isa 8.11.4: the value case 5 of isa 7.3.1 would produce; FOLLOW acts only without a restart or an
     anchor in this cycle and beats a clock-recovery re-phase (isa 7.5.8) *)
  let acc_star = if sum5 >= p then sum5 - p else sum5 in
  let follow_may = running && (not restart) && !anchor = None in
  if restart then n.acc <- 0
  else if running then begin
    match !anchor with
    | Some h -> n.acc <- p - h
    | None ->
      if trigger then n.acc <- min ((p / 2) + (256 * clkrec_adv o)) (p - 256)
      else n.acc <- (if sum5 >= p then sum5 - p else sum5)
  end;
  let tick_d = tick && not !owned in
  r.mn <- { r.mn with tick; tick_d };
  (* sticky tick, isa 7.4.1 *)
  if restart || (running && !anchor <> None) then begin n.tickp <- false; n.merged <- false end
  else if running then begin
    let consumed_tick = !cons && o.tickp in
    if consumed_tick && o.merged then warn "tick overrun (a merged tick was consumed)";
    n.tickp <- tick_d || (o.tickp && not !cons);
    n.merged <- (if consumed_tick then false else (o.tickp && tick_d) || o.merged)
  end;
  (match !t_tick_update with Some te -> n.t <- (if tick_d then te - 1 else te) | None -> ());
  if host_tcfg || r.tcfg_fw then n.ps <- 0;
  (* ---- request registers: applied ones cleared at the tick, new ones from this cycle's instruction ---- *)
  let nb k = !new_ctl1 land (1 lsl k) <> 0 in
  n.rq_crc_init <- (o.rq_crc_init && not tick) || nb 0;
  n.rq_be_reset <- (o.rq_be_reset && not tick) || nb 1;
  n.rq_pkt_start <- (o.rq_pkt_start && not tick) || nb 2;
  n.rq_pkt_end <- (o.rq_pkt_end && not tick) || nb 3;
  let left = if tick then !outcrc_left else o.rq_outcrc in
  n.rq_outcrc <-
    (match !new_outcrc with
     | Some w -> if left <> None then warn "second OUTCRC replaces the pending width"; Some w
     | None -> left);
  (* ---- TXHOLD: the engine's consumption, then this cycle's OUTB or mark F (isa 6.5.1) ---- *)
  let base = if !consumed then { o.txhold with tv = false } else o.txhold in
  (match !outb_hold with
   | Some (b, idle, keep) ->
     if base.tv then warn "second OUTB overwrites TXHOLD before emission";
     n.txhold <- { tv = true; tvalue = (if keep then base.tvalue else b); tidle = idle; tf = base.tv && base.tf }
   | None -> n.txhold <- (if !markf && base.tv then { base with tf = true } else base));
  (* ---- vpin latches: engine writes, then the instruction's direct writes win (isa 3.9.3) ---- *)
  n.out <- ((((o.out land lnot !em_out) lor !ev_out) land lnot !im_out) lor (n.out land !im_out)) land 0xF;
  n.oe <- ((((o.oe land lnot !em_oe) lor !ev_oe) land lnot !im_oe) lor (n.oe land !im_oe)) land 0xF;
  (* ---- toggle limit at run time (isa 5.10.6, 10.10; WP7 Q48 reading B): a direct write in retire cycle c+1
     of a value different from the one a direct write to the same latch of the same vpin wrote in c ---- *)
  (let im_o = !im_out and im_e = !im_oe in
   (match o.dw_prev with
    | Some (cyc, om, ov, em, eo) when (cyc + 1) land 0xFFFF_FFFF = s.counter ->
      for v = 0 to 3 do
        if bset om v && bset im_o v && vbit ov v <> vbit n.out v then
          warn (Printf.sprintf "toggle limit: vp%d out latch written %d and %d in adjacent retire cycles (isa 10.10)" v (vbit ov v) (vbit n.out v));
        if bset em v && bset im_e v && vbit eo v <> vbit n.oe v then
          warn (Printf.sprintf "toggle limit: vp%d oe latch written %d and %d in adjacent retire cycles (isa 10.10)" v (vbit eo v) (vbit n.oe v))
      done
    | _ -> ());
   n.dw_prev <- (if im_o lor im_e <> 0 then Some (s.counter, im_o, n.out land im_o, im_e, n.oe land im_e) else None));
  (* ---- the shadow unit (isa 8.6.3, normative), in processed cycles of a core with a shadow unit in SHADOW;
     the cycle of a per-core RESET OP is discarded by [step] (isa 8.6.5) ---- *)
  let lrn_ins_dir = ref None and lrn_latch = ref [] and lrn_dropped = ref false in
  if running && shd s i && o.shadow then begin
    let e = o.cfg.(0x19) land 0xFF and l = (o.cfg.(0x19) lsr 8) land 0xFF in
    let w0 = lam - e and w1 = lam + l and wc = max (e - lam) 0 in
    (* MD (isa 8.4.1): -1 = Z; VPIN_OD as held in this cycle *)
    let md_of out oe v =
      let ov = vbit out v and ev = vbit oe v in
      if od o v then (if ev = 1 && ov = 0 then 0 else -1) else if ev = 1 then ov else -1
    in
    let accepts = ref [] and pin_evs = ref [] in
    for v = 0 to 3 do
      if bset (check_mask o) v then begin
        let p = o.shd.(v) in
        let sel = insel o v in
        let sv = vbit vis sel in
        let chg = sv <> vbit s.vis_prev sel in
        let md = md_of o.out o.oe v and mn = md_of n.out n.oe v in
        let eng_here = !eng_lrn && v = vp_a o in
        let lrn_here = !lrn_start = Some v || eng_here in
        (* the model event (isa 8.4.2, 8.6.2): 0 NONE, 1 LEVEL(mn), 2 EDGE(mn), 3 REL(md), 4 LRN *)
        let latch_ev = if md = mn then 0 else if md < 0 then 1 else if mn < 0 then 3 else 2 in
        let ev = if latch_ev = 0 && lrn_here then 4 else latch_ev in
        let ldrop = latch_ev <> 0 && lrn_here in
        let iend = !iend_v = Some v in
        let k = ref p.pk and y = ref p.py and a = ref p.pa and used = ref false in
        let ev12 = ref [] and ev34 = ref [] and fw41 = ref None in
        let req_clr = ref false in   (* a sample or overlap clear of REQ in this cycle (isa 8.10.3) *)
        let mk kind ~exp ~err ~code = { latch_empty with kind; lvpin = v; expected = exp; observed = sv; err; code } in
        let late () = mk 1 ~exp:!y ~err:(min (l + 1) 255) ~code:0 in
        let extra err = mk 2 ~exp:(1 - sv) ~err ~code:0 in
        let accept err =
          accepts := (v, err) :: !accepts
        in
        let sample () =
          (* LEARN_SAMPLE (isa 8.10.2, 8.10.3): the out latch at edge c+1, and ISR or the engine's register *)
          lrn_latch := (v, sv) :: !lrn_latch;
          (* REQ is cleared in the sample cycle of a learn slot on the pin that is VP_A in that cycle; VP_A and REQ as
             held route the level (isa 8.10.3 L7680-L7687) *)
          if v = vp_a o then req_clr := true;
          if v = vp_a o && o.lrn_req then begin
            if n.lrn_valid then warn "engine learn: a learned level overwrites an unconsumed one (isa 8.10.3)";
            n.lrn_lvl <- sv; n.lrn_valid <- true
          end
          else begin
            (* Q63: of several direct learn samples the lowest vpin's (the first in vpin order) is kept *)
            if !lrn_ins_dir = None then lrn_ins_dir := Some sv else lrn_dropped := true
          end
        in
        if !k = k_start then begin
          (* step 0 (isa 8.6.5): nothing else for v in this cycle (no LRN state, no FW 0x41); a learn slot that starts
             here still writes REQ below (rd RD-117) *)
          if mn >= 0 then begin k := k_level; y := mn; a := 0 end else k := k_none
        end
        else begin
          (* step 1: the pending prediction or learn slot *)
          (match !k with
           | 2 (* EDGE *) ->
             if chg && !a <= w1 then begin
               used := true;
               if sv = !y && !a >= w0 then accept (!a - lam) else ev12 := extra (!a - lam) :: !ev12;
               k := k_none
             end
             else if !a >= w1 then begin ev12 := late () :: !ev12; k := k_none end
           | 3 (* LEVEL *) ->
             used := chg;
             if !a >= w1 then begin if sv <> !y then ev12 := late () :: !ev12; k := k_none end
           | 4 (* REL *) ->
             if chg && !a <= w0 - 1 then begin used := true; ev12 := extra (!a - lam) :: !ev12; k := k_none end
             else if !a >= w0 - 1 then k := k_none
           | 5 (* LRN *) ->
             if chg && !a <= w1 then begin
               used := true;
               if !a < w0 || !y = 1 then ev12 := extra (!a - lam) :: !ev12 else begin y := 1; accept (!a - lam) end
             end;
             if !a >= w1 then begin sample (); k := k_none end
           | _ -> ());
          (* step 2: an unexplained change *)
          if chg && not !used then begin
            if md < 0 then begin
              (* released: only the INIT edge is kept, as an INIT claim (isa 8.11.3) *)
              if iend then begin k := k_iclaim; a := 0 end
            end
            else if !k = k_claim || !k = k_iclaim then begin
              ev12 := extra (- (min (e + 1) 256)) :: !ev12; k := k_none
            end
            else begin
              k := (if iend then k_iclaim else k_claim); a := 0
            end
          end;
          (* step 3: a new model event, reference t = c *)
          if ev <> 0 then begin
            let newlvl = if ev = 1 || ev = 2 then mn else 0 in
            if !k = k_edge || !k = k_level || !k = k_rel || !k = k_lrn then begin
              fw41 := Some (mk 3 ~exp:newlvl ~err:(!a - lam) ~code:0x41);
              if !k = k_lrn && v = vp_a o then req_clr := true;
              k := k_none
            end
            else if ldrop then fw41 := Some (mk 3 ~exp:newlvl ~err:(- lam) ~code:0x41);
            let claim = !k = k_claim || !k = k_iclaim and ic = !k = k_iclaim and ca = !a in
            let okc = claim && (ic || ca <= e - lam) in
            if ev = 1 then begin k := k_level; y := mn; a := 0 end
            else if ev = 2 then begin
              if claim && sv = mn then begin
                (if okc then (if not ic then accept (- ca - lam)) else ev34 := extra (- ca - lam) :: !ev34);
                k := k_none
              end
              else begin
                if claim then ev34 := extra (- (min (e + 1) 256)) :: !ev34;
                k := k_edge; y := mn; a := 0
              end
            end
            else if ev = 3 then begin
              if claim && not okc then ev34 := extra (- ca - lam) :: !ev34;
              if (not claim) && w0 - 1 >= 1 then begin k := k_rel; y := md; a := 0 end else k := k_none
            end
            else begin
              if claim && not okc then ev34 := extra (- ca - lam) :: !ev34;
              if claim && okc && not ic then accept (- ca - lam);
              k := k_lrn; y := (if claim && okc then 1 else 0); a := 0
            end
          end;
          (* step 4: claim expiry *)
          if !k = k_claim && !a >= wc then begin ev34 := extra (- (min (e + 1) 256)) :: !ev34; k := k_none end
        end;
        (* REQ (isa 8.10.3 L7678-L7684): this cycle's sample or overlap clear, then the write of a learn slot that
           starts on VP_A (1 for an engine learn slot, 0 for any other), also of a slot that starts in a step-0 cycle
           (rd RD-117) or is dropped by ldrop (rd RD-123); the OP clears (CHECK, MODE, reset) act after it, in [step] *)
        if !req_clr then n.lrn_req <- false;
        if lrn_here && v = vp_a o then n.lrn_req <- eng_here;
        (* AGE (edge c+1) *)
        if !k <> k_none then a := min (!a + 1) 511;
        n.shd.(v) <- { pk = !k; py = !y; pa = !a };
        pin_evs := !pin_evs @ List.rev !ev12 @ List.rev !ev34 @ (match !fw41 with Some f -> [ f ] | None -> [])
      end
    done;
    r.pin_evs <- !pin_evs;
    r.accepts <- List.rev !accepts
  end;
  (* FOLLOW (isa 8.11.4): the lowest-numbered vpin's ACCEPT err corrects the phase at edge c+1; only the
     correction is clamped; the tick of cycle c is unaffected *)
  let follow_acted = ref false in
  (match r.accepts with
   | (_, err) :: _ when follow_may && follow_present s i && follow_en o ->
     follow_acted := true;
     n.acc <- min (max (acc_star - (256 * err)) (min acc_star 0)) (max acc_star (p - 1))
   | _ -> ());
  (* the learned level enters the out latch at edge c+1; an instruction or engine write there wins (8.10.2) *)
  List.iter (fun (v, lv) ->
      if not (bset (!im_out lor !em_out) v) then n.out <- (n.out land lnot (1 lsl v)) lor (lv lsl v))
    !lrn_latch;
  (* ---- ISR and the RX FIFO write port: firmware against engine (isa 2.4 precedence table) ---- *)
  (* a packet close of any class (the valid or invalid EOP after a SYNC: token, handshake, special, data, or a close
     in phase PID; isa 6.13.5) and a MOV ISR or CTL CLR_ISR in the same cycle: the close acts alone, on ISR as held;
     the firmware write is not performed and OVERRUN <- 1 (isa 2.4 table; 4.15; 4.17 Bank 0). A data close with
     ACC_L = 1 is an engine action (EClose) and is resolved below. A firmware insert or push is blocked only by an
     engine insert, clear or push (isa 2.4 table; 6.13.5), so a close alone does not block it. *)
  let close_vs_clear = !close_flags <> None && !fw_isr = FwClear && !eng = ENone in
  if close_vs_clear then begin
    n.isr <- o.isr; n.isr_cnt <- o.isr_cnt; n.bitc <- o.bitc;
    n.overrun <- true; r.set_over <- true;
    warn "collision: firmware MOV ISR or CTL CLR_ISR not performed (packet close in the same cycle)"
  end;
  if !eng <> ENone && !fw_isr <> FwNone then begin
    let clear_then_insert = !fw_isr = FwClear && (match !eng with EInsert _ -> true | _ -> false) in
    if not clear_then_insert then begin
      n.isr <- o.isr; n.isr_cnt <- o.isr_cnt; n.bitc <- o.bitc; fw_push := None;
      n.overrun <- true; r.set_over <- true;
      warn "collision: firmware ISR or RX FIFO action not performed (engine action in the same cycle)"
    end
  end;
  (match !eng with
   | ENone -> r.rx_push <- !fw_push
   | EInsert b ->
     let isr', cnt', bitc', push = isr_insert o ~isr:n.isr ~cnt:n.isr_cnt b in
     n.isr <- isr'; n.isr_cnt <- cnt'; n.bitc <- bitc';
     r.rx_push <- None;
     (match push with
      | Some w -> if rx_full then begin n.overrun <- true; r.set_over <- true end else r.rx_push <- Some w
      | None -> ())
   | EClear -> n.isr <- 0; n.isr_cnt <- 0; n.bitc <- false; r.rx_push <- None
   | EClose (t, st, last_byte) ->
     let cnt' = max (o.isr_cnt - t) 0 in
     let isr' = o.isr land ((1 lsl cnt') - 1) in
     let w = st lor (if last_byte then isr' land 0xFF else 0) in
     r.rx_push <- None;
     if rx_full then begin n.overrun <- true; r.set_over <- true end else r.rx_push <- Some w;
     n.isr <- 0; n.isr_cnt <- 0; n.bitc <- false);
  (* LEARN insert (isa 2.4: the engine, then firmware, then LEARN; isa 8.10.3). Q63 (ruled 2026-11-15): of several
     learned bits in one cycle the engine's is inserted, else the lowest vpin's; every other one is dropped and
     OVERRUN <- 1; an inserting INB/INBC, a PUSH or an engine action drops them all (the 2.4 rows apply first) *)
  let extra = !lrn_dropped || (!lrn_ins_eng <> None && !lrn_ins_dir <> None) in
  let learned = match !lrn_ins_eng with Some b -> Some b | None -> !lrn_ins_dir in
  (match learned with
   | Some b ->
     if !eng <> ENone || !fw_isr = FwInsPush then begin n.overrun <- true; r.set_over <- true end
     else begin
       (* alone, or after a firmware clear (MOV ISR, CTL CLR_ISR): the clear first, b the first bit *)
       if extra then begin n.overrun <- true; r.set_over <- true end;   (* Q63: the other learned bits dropped *)
       let isr', cnt', bitc', push = isr_insert o ~isr:n.isr ~cnt:n.isr_cnt b in
       n.isr <- isr'; n.isr_cnt <- cnt'; n.bitc <- bitc';
       match push with
       | Some w -> if rx_full then begin n.overrun <- true; r.set_over <- true end else r.rx_push <- Some w
       | None -> ()
     end
   | None -> ());
  (* ---- flags: engine and monitor events beat the CTL CLR_PKT of this cycle ---- *)
  (match !crcok_ev with Some v -> n.crc_ok <- v | None -> ());
  if !stufferr_ev then n.stuff_err <- true;
  if !flags_clr then begin n.crc_ok <- false; n.stuff_err <- false; n.pkt_eop <- false; n.bare_eop <- false end;
  (match !close_flags with
   | Some (v, se) -> n.crc_ok <- v; n.stuff_err <- se; n.pkt_eop <- true
   | None -> ());
  if !bare then n.bare_eop <- true;
  (r, contested, !follow_acted)

(* Rule (a) of isa 6.11 (7.3.1 case 4; design v1 S59): the tick of a cycle in which a clock-recovery re-phase occurs is
   suppressed; a FOLLOW correction in the same cycle wins, and then no re-phase occurs and nothing is suppressed.
   The shadow unit decides FOLLOW after the engine's tick update, so a cycle in which the trigger meets a due tick
   on a core with FOLLOW enabled is evaluated both ways: re-phase (tick suppressed) and FOLLOW (tick kept). The
   FOLLOW decision must be the same in both; in this model it is, because a trigger needs the receive direction
   (generic TX_EN = 0; packet mode unmasked, so TX_PH = IDLE and no PKT_TX_START applied), in which the engine's
   tick update writes no vpin latch and no engine learn slot, the only tick-dependent inputs of the shadow unit's
   ACCEPTs. isa 6.11 leaves this unchecked for the RTL (questions.txt Q72). *)
let core_cycle s i (o : core) vis ~host_restart ~host_tcfg =
  let r1, contested, fol1 = core_cycle_once s i o vis ~host_restart ~host_tcfg ~follow_wins:false in
  if not contested then r1
  else begin
    let r2, _, fol2 = core_cycle_once s i o vis ~host_restart ~host_tcfg ~follow_wins:true in
    if fol1 <> fol2 then
      failwith (Printf.sprintf "internal: core%d: the FOLLOW decision depends on the tick of a re-phase cycle" i);
    if fol2 then r2 else r1
  end

(* ------------------------------------------------------------------ the cycle *)

let warn_at s m = s.warnings <- (s.counter, m) :: s.warnings

(* the per-pin states a START sets (isa 8.2.2, 8.2.1, 8.6.5): START where SHADOW and CHECK[v], else NONE *)
let start_pins s i shadow cfg =
  Array.init 4 (fun v -> if shd s i && shadow && bset cfg.(0x18) v then spin_start else spin_none)

let reset_state s =
  (* DOUT is undetermined from every chip reset up to the core's first refetch (isa 1.1; takeover M02) *)
  s.cores <- Array.map (fun _ -> core_reset ()) s.cores;
  s.evt <- 0; s.counter <- 0; s.vis_prev <- 0; s.rbv1 <- 0; s.rbv2 <- 0; s.rbe1 <- 0; s.rbe2 <- 0;
  s.latch <- latch_empty; s.divcnt <- 0; s.tp0 <- false; s.tp1 <- false; s.op_rej <- false;
  Array.fill s.osel_uo 0 7 0; Array.fill s.osel_uio 0 8 0; s.listen_en <- true;
  s.scrub_active <- true; s.scrub_addr <- 0; s.stopped <- None

let step s ?(rst = false) ?(v = 0) ?op () =
  s.cyc <- s.cyc + 1;
  if rst then begin
    (* rst_sync asserted: every boundary flip-flop is in reset; the next cycle is R with counter 0 *)
    reset_state s;
    { uo_out = 0; uio_out = 0; uio_oe = 0; pcs = [| 0; 0; 0 |]; valid = true; warn = []; ports = Array.make 3 port_off;
      mons = Array.make 3 mon_halted;
      events = []; accepts = [] }
  end
  else
    match s.stopped with
    | Some _ ->
      { uo_out = 0; uio_out = 0; uio_oe = 0; pcs = Array.map (fun c -> c.pc) s.cores; valid = false; warn = []; ports = Array.make 3 port_off; mons = Array.make 3 mon_halted;
      events = []; accepts = [] }
    | None ->
      let v = v land 0x1FFF in
      let uo, po, pe, sd = pads s v in
      let vis = vis_of s v in
      let pcs = Array.map (fun c -> c.pc) s.cores in
      let eff = match op with Some o when not s.scrub_active -> check_op s o | _ -> ONone in
      let host_restart i = match eff with OCfg (n, a, _) -> n = i && (a = 2 || a = 3) | _ -> false in
      let host_tcfg i = match eff with OCfg (n, a, _) -> n = i && a = 1 | _ -> false in
      let res =
        Array.mapi (fun i o -> core_cycle s i o vis ~host_restart:(host_restart i) ~host_tcfg:(host_tcfg i))
          s.cores
      in
      (* per-core reset discards that core's own activity of this cycle except the DOUT load, its reports
         included (isa 3.14.7); the shadow unit does not process the cycle and its pins restart (isa 8.6.5) *)
      (match eff with
       | OReset i ->
         let r = res.(i) and o = s.cores.(i) in
         let nc = { (core_reset ()) with dout = r.n.dout; cfg = Array.copy o.cfg; shadow = o.shadow; ran = o.ran;
                                         cfg_held = o.cfg_held; shd = start_pins s i o.shadow o.cfg } in
         res.(i) <- { r with n = nc; ev = None; evts = 0; evtc = 0; restart_fw = false; tcfg_fw = false;
                             tx_pop = false; rx_push = None; set_under = false; set_over = false;
                             set_ill = false; retired = false; warns = []; pin_evs = []; accepts = [] }
       | _ -> ());
      let cycle_warns = ref [] in
      Array.iter (fun r -> List.iter (fun m -> cycle_warns := m :: !cycle_warns) (List.rev r.warns)) res;
      (* FIFOs: push accepted iff not full at the start of the cycle, pop iff not empty; no fall-through *)
      Array.iteri
        (fun i r ->
           let o = s.cores.(i) and n = r.n in
           match eff with
           | OReset j when j = i -> ()
           | _ ->
             let tx = if r.tx_pop then List.tl o.txf else o.txf in
             let tx = match eff with OPush (j, w) when j = i -> tx @ [ w ] | _ -> tx in
             let rx = match eff with OPop j when j = i -> List.tl o.rxf | _ -> o.rxf in
             let rx = match r.rx_push with Some w -> rx @ [ w ] | None -> rx in
             n.txf <- tx; n.rxf <- rx)
        res;
      (* host OPs acting on a core *)
      (match eff with
       | OCfg (i, a, value) ->
         let n = res.(i).n in
         n.cfg.(a) <- value;
         (* a CHECK[v] change sets pin v's state at the edge of the write (isa 8.2.1) *)
         if a = 0x18 && shd s i then begin
           let old = s.cores.(i).cfg.(0x18) in
           for v = 0 to 3 do
             if bset old v && not (bset value v) then n.shd.(v) <- spin_none
             else if (not (bset old v)) && bset value v && s.cores.(i).shadow then n.shd.(v) <- spin_start
           done;
           (* Q71 (ruled 2026-11-15): CHECK[VP_A] 1 -> 0 clears the engine learn request *)
           let va = vp_a s.cores.(i) in
           if bset old va && not (bset value va) then n.lrn_req <- false
         end
       | OStart (i, stp) ->
         let n = res.(i).n in
         n.run <- Fetch; n.step <- stp; n.ran <- true
       | OStop i ->
         let n = res.(i).n in
         if s.cores.(i).run <> Halted then begin n.run <- Halted; n.step <- false end
       | OMode (i, sh) ->
         (* isa 8.2.2: per-pin state START/NONE, INIT_HOLD and its operands, the LEARN interface cleared *)
         let n = res.(i).n in
         n.shadow <- sh; n.ih <- ihold0; n.shd <- start_pins s i sh n.cfg;
         n.lrn_lvl <- 0; n.lrn_valid <- false; n.lrn_req <- false
       | OReg (i, idx, d) ->
         let r = res.(i) in
         let n = r.n in
         (match idx with
          | 0 -> n.x <- d | 1 -> n.y <- d | 2 -> n.tr <- d | 3 -> n.pc <- d land (prog_depth - 1)
          | _ ->
            if bset d 0 && not r.set_under then n.underrun <- false;
            if bset d 1 && not r.set_over then n.overrun <- false;
            if bset d 2 && not r.set_ill then n.ill <- false)
       | _ -> ());
      (* event flags: set beats clear *)
      let set_m = Array.fold_left (fun a r -> a lor r.evts) 0 res
      and clr_m = Array.fold_left (fun a r -> a lor r.evtc) 0 res in
      let set_m, clr_m = match eff with OEvt (st, cl) -> (set_m lor st, clr_m lor cl) | _ -> (set_m, clr_m) in
      let evt' = (s.evt land lnot clr_m) lor set_m in
      (* divergence latch, counter, TRIG_OUT (isa 8.9): lower core first; within a core its pin events (vpin
         0..3, LATE/EXTRA before FW 0x41), then its one instruction event (ASSERT or trap) *)
      let events =
        List.concat
          (List.mapi
             (fun i r ->
                let fill e = { e with lcycle = s.counter; lcore = i; lpc = s.cores.(i).pc } in
                List.map (fun e -> (i, `Pin, fill e)) r.pin_evs
                @ (match r.ev with
                    | Some (code, isa) -> [ (i, (if isa then `Assert else `Trap), fill { latch_empty with kind = 3; code }) ]
                    | None -> []))
             (Array.to_list res))
      in
      let clear = eff = OClearLatch in
      let empty = s.latch.kind = 0 || clear in
      let latch', written =
        match events with
        | (i, src, e) :: _ when empty -> (e, Some (i, src))
        | _ -> ((if clear then latch_empty else s.latch), None)
      in
      let divcnt' = min 255 ((if clear then 0 else s.divcnt) + List.length events) in
      (* HALT_ON_DIV (isa 8.9.6, 3.14.5): a latched ASSERT completes; a latched pin event acts like a STOP *)
      (match written with
       | Some (i, (`Assert | `Pin)) when halt_on_div s.cores.(i) ->
         let n = res.(i).n in n.run <- Halted; n.step <- false
       | _ -> ());
      (* host error of isa 6.2.3 (B row 372): a BE_PINS write changing PKT_MODE or DIFF, judged in t+1 *)
      let host_error =
        match eff with
        | OCfg (i, 0x13, value) ->
          let old = s.cores.(i).cfg.(0x13) in
          let n = res.(i).n in
          if (old lxor value) land 0x30 <> 0
             && (n.tx_ph <> 0 || n.rx_ph <> 0 || n.rq_outcrc <> None || n.crc_p) then
            Some (Printf.sprintf "core%d: host error: BE_PINS write changes PKT_MODE or DIFF during a packet or CRC phase (TX_PH %d, RX_PH %d, OUTCRC pending %b, CRC_P %b; isa 6.2.3); model-only run until the next chip reset" i n.tx_ph n.rx_ph (n.rq_outcrc <> None) n.crc_p)
          else None
        | _ -> None
      in
      let ports =
        Array.mapi
          (fun i r ->
             if s.scrub_active then { men = true; wen = true; ren = false; paddr = Some s.scrub_addr; din = 0 }
             else match eff with
               | OProg (j, pc, w) when j = i -> { men = true; wen = true; ren = false; paddr = Some pc; din = w }
               | _ -> r.port)
          res
      in
      (* report a write that changes RX_EN, judged by RX_PH in the cycle it takes effect (isa 6.2.3, WP7 Q52) *)
      Array.iteri
        (fun i r ->
           let o = s.cores.(i) in
           if (o.cfg.(8) lxor r.n.cfg.(8)) land 2 <> 0 && r.n.rx_ph <> 0 then
             cycle_warns := Printf.sprintf "core%d: RX_EN written during a receive packet" i :: !cycle_warns)
        res;
      (* commit *)
      (match eff with
       | OProg (i, pc, w) -> s.mem.(i).(pc) <- w
       | OChip (a, value) ->
         (match a with
          | 0x00 | 0x01 -> for k = 0 to 2 do s.osel_uo.((3 * a) + k) <- (value lsr (5 * k)) land 0x1F done
          | 0x02 -> s.osel_uo.(6) <- value land 0x1F
          | 0x03 | 0x04 -> for k = 0 to 3 do s.osel_uio.((4 * (a - 3)) + k) <- (value lsr (4 * k)) land 0xF done
          | _ -> s.listen_en <- value land 1 = 1)
       | _ -> ());
      if s.scrub_active then begin
        for i = 0 to 2 do s.mem.(i).(s.scrub_addr) <- 0 done;
        s.scrub_addr <- s.scrub_addr + 1;
        if s.scrub_addr >= scrub_cycles then s.scrub_active <- false
      end;
      s.cores <- Array.map (fun r -> r.n) res;
      s.evt <- evt';
      s.tp1 <- s.tp0; s.tp0 <- written <> None;
      if s.b.latch_present then begin s.latch <- latch'; s.divcnt <- divcnt' end;
      (* ERR_CLR is write-1-to-clear: data[0] = 1 clears OP_REJ, data[15:1] ignored (isa 2.15.5; takeover M01) *)
      (match eff with OReject -> s.op_rej <- true | OErrClr d -> if d land 1 = 1 then s.op_rej <- false | _ -> ());
      s.rbv2 <- s.rbv1; s.rbv1 <- po; s.rbe2 <- s.rbe1; s.rbe1 <- sd;
      s.vis_prev <- vis;
      List.iter (fun m -> warn_at s m) (List.rev !cycle_warns);
      (match host_error with
       | Some m -> warn_at s m; s.stopped <- Some m; cycle_warns := m :: !cycle_warns
       | None -> ());
      s.counter <- (s.counter + 1) land 0xFFFF_FFFF;
      { uo_out = uo; uio_out = po; uio_oe = pe; pcs; valid = true; warn = List.rev !cycle_warns;
        ports; mons = Array.map (fun r -> r.mn) res;
        events = List.map (fun (_, _, e) -> e) events;
        accepts = List.concat (List.mapi (fun i r -> List.map (fun (v, er) -> (i, v, er)) r.accepts) (Array.to_list res)) }

(* ------------------------------------------------------------------ export of the boundary state *)

(* a value, X (undetermined: DOUT before the first fetch), or NM (not modelled yet) *)
type field = V of int | X | NM

(* PARAM and PARAM2 (isa A.9): the read-back of the build constants (isa 1.10; takeover M08) *)
let param s =
  let bi x = if x then 1 else 0 in
  (s.b.fifo_depth land 0xF) lor (8 lsl 4) lor ((s.b.shd_present land 7) lsl 8) lor (bi s.b.init_rtl lsl 11)
  lor (bi s.b.follow_rtl lsl 12) lor (1 lsl 13)

let param2 s = (s.b.rec_depth_log2 land 0xF) lor (2 lsl 4)

let export_values s =
  let b x = V (if x then 1 else 0) in
  let core_fields i c =
    let p name f = (Printf.sprintf "core%d.%s" i name, f) in
    let fifo name l =
      p (name ^ ".COUNT") (V (List.length l))
      :: List.mapi (fun k w -> p (Printf.sprintf "%s.%d" name k) (V w)) l
    in
    [ p "PC" (V c.pc); p "RUN" (V (match c.run with Halted -> 0 | Fetch -> 1 | Run -> 2));
      p "STEP" (b c.step); p "RAN" (b c.ran);
      p "DOUT" (match c.dout with Some d -> V d | None -> X);
      p "X" (V c.x); p "Y" (V c.y); p "ISR" (V c.isr); p "ISR_CNT" (V c.isr_cnt); p "BITC" (b c.bitc);
      p "OSR" (V c.osr); p "OSR_CNT" (V c.osr_cnt); p "T" (V c.t); p "PS" (V c.ps); p "TR" (V c.tr);
      p "TOUT" (b c.tout); p "ACC" (V c.acc); p "TICKP" (b c.tickp);
      p "TXHOLD.VALID" (b c.txhold.tv); p "TXHOLD.VALUE" (V c.txhold.tvalue);
      p "TXHOLD.IDLE" (b c.txhold.tidle); p "TXHOLD.F" (b c.txhold.tf);
      p "REQ.CRC_INIT" (b c.rq_crc_init); p "REQ.BE_RESET" (b c.rq_be_reset);
      p "REQ.PKT_TX_START" (b c.rq_pkt_start); p "REQ.PKT_TX_END" (b c.rq_pkt_end);
      p "REQ.OUTCRC" (match c.rq_outcrc with Some w -> V (16 + w) | None -> V 0);
      p "CRC_OK" (b c.crc_ok); p "STUFF_ERR" (b c.stuff_err); p "PKT_EOP" (b c.pkt_eop);
      p "BARE_EOP" (b c.bare_eop);
      p "OUT" (V c.out); p "OE" (V c.oe);
      p "UNDERRUN" (b c.underrun); p "OVERRUN" (b c.overrun); p "ILL" (b c.ill);
      p "MODE" (b c.shadow);
      p "INIT_HOLD" (b c.ih.active); p "INIT_HOLD.O" (b c.ih.io); p "INIT_HOLD.P" (V c.ih.ip);
      p "INIT_HOLD.V" (V c.ih.iv); p "INIT_HOLD.TR0" (b c.ih.itr0) ]
    @ fifo "TXF" c.txf @ fifo "RXF" c.rxf
    @ List.filter_map
      (fun a -> match core_cfg_mask s i a with
         | Some _ -> Some (p (Printf.sprintf "CFG.0x%02X" a) (V c.cfg.(a)))
         | None -> None)
      (List.init 64 (fun a -> a))
    (* the bit engine's B1 set (isa 6.4.3) and exception 4 (line monitor, LAST_JK) *)
    @ [ p "NRZI_ST" (V c.nrzi_st); p "STUFF_CNT" (V c.stuff_cnt); p "CRC_R" (V c.crc_r); p "TX_PH" (V c.tx_ph);
        p "SLOT_CNT" (V c.slot_cnt); p "CRC_P" (b c.crc_p); p "END_P" (b c.end_p); p "RXBIT" (V c.rxbit);
        p "TXCLS" (V c.txcls); p "SYNC_Z" (V c.sync_z); p "PIDREG" (V c.pidreg); p "RX_BITS" (V c.rx_bits);
        p "HB" (V c.hb); p "CRC_BB" (b c.crc_bb); p "STF_PEND" (b c.stf_pend); p "STF_STK" (b c.stf_stk);
        p "ACC_L" (b c.acc_l); p "SE0_CNT" (V c.se0_cnt); p "EOPQ" (b c.eopq); p "RX_PH" (V c.rx_ph);
        p "LAST_JK" (V c.last_jk) ]
    (* the shadow unit: per-pin state K, Y, A (isa 8.6.1; K codes NONE 0, START 1, EDGE 2, LEVEL 3, REL 4, LRN 5,
       CLAIM 6, ICLAIM 7) and the LEARN interface (isa 8.19); on every core, as 0 on a core without a shadow unit
       (SHD_PRESENT[i] = 0): the list is the same for every core and every build (isa 1.1; A2 ruling A10, WP7 Q71) *)
    @ (let z f = if shd s i then f else V 0 in
       List.concat
         (List.init 4 (fun v ->
              let q = c.shd.(v) in
              [ p (Printf.sprintf "SHD.%d.K" v) (z (V q.pk)); p (Printf.sprintf "SHD.%d.Y" v) (z (V q.py));
                p (Printf.sprintf "SHD.%d.A" v) (z (V q.pa)) ]))
       @ [ p "LEARN.LVL" (z (V c.lrn_lvl)); p "LEARN.VALID" (z (b c.lrn_valid)); p "LEARN.REQ" (z (b c.lrn_req)) ])
  in
  let chip =
    [ ("EVT", V s.evt); ("CYCLE", V s.counter); ("VIS_PREV", V s.vis_prev);
      ("RBV1", V s.rbv1); ("RBV2", V s.rbv2); ("RBE1", V s.rbe1); ("RBE2", V s.rbe2);
      ("LATCH.KIND", V s.latch.kind); ("LATCH.CYCLE", V s.latch.lcycle); ("LATCH.CORE", V s.latch.lcore);
      ("LATCH.PC", V s.latch.lpc); ("LATCH.VPIN", V s.latch.lvpin); ("LATCH.EXPECTED", V s.latch.expected);
      ("LATCH.OBSERVED", V s.latch.observed); ("LATCH.ERR", V (s.latch.err land 0x1FF)); ("LATCH.CODE", V s.latch.code);
      ("DIVCNT", V s.divcnt); ("TP0", b s.tp0); ("TP1", b s.tp1); ("OP_REJ", b s.op_rej);
      ("LISTEN_EN", b s.listen_en); ("SCRUB.ACTIVE", b s.scrub_active); ("SCRUB.ADDR", V s.scrub_addr);
      ("PARAM", V (param s)); ("PARAM2", V (param2 s)) ]
    @ List.init 7 (fun k -> (Printf.sprintf "OSEL_UO.%d" k, V s.osel_uo.(k)))
    @ List.init 8 (fun j -> (Printf.sprintf "OSEL_UIO.%d" j, V s.osel_uio.(j)))
  in
  chip @ List.concat (List.mapi core_fields (Array.to_list s.cores))

(* the state export; after a host error every item is X until the next chip reset (isa 1.1, WP7 Q53) *)
let export s =
  let l = export_values s in
  match s.stopped with None -> l | Some _ -> List.map (fun (name, _) -> (name, X)) l

let compare_field name f v =
  match f with V x -> x = v | X -> true | NM -> raise (Not_modelled ("lockstep compare of " ^ name))
