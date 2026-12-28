(* W4-D step D3: V1 Cyclesim test of the core-unit entry point hw/rtl/core_units.ml (hw/README.md section 15.10.3),
   written from the contract in section 15.10 and docs/specs/isa.md at tag s13-w4a (line numbers of that tag).

   run: Core_units.circuit with every environment input driven by the test. A memory per core lives outside the
   circuit, as in a bench: DOUT(t+1) = REN(t) ? mem[ADDR(t)] : DOUT(t) (isa §3.3.2-3.3.3), DOUT powered up by seed;
   it feeds env<n>_dout from the core's own ren/addr outputs. Each core gets its own program at its own address
   and its own environment values, so a value that reaches the wrong core shows:
     setup (one host OP per cycle): write-config SHIFT_CTL (OSR_THR 5/6/7), T_CFG (T_SRC = 1 on cores 0, 1),
       CORE_OPT (HALT_ON_DIV on core 2) (isa §2.15.3); push TX; write-register TR and PC (§2.15.5); START.
     program at B = 0x10/0x40/0x70: for k = 0..7: JMP !c_k, a+2 / ADD X, #(1<<k) with c_k = P0..P3 (9-12),
       CRCOK, STUFFERR, PKTEOP, BAREEOP (17-20) (§4.2 L2662-2715, §5.4 L3935-3976: X = the core's probe mask);
       WAIT TICK (released by a one-cycle TICKP pulse at a per-core cycle), OUTB vp0, INB vp0 (stalled by
       outb_blk / inb_blk until a per-core cycle: §5.8 block sources), PUSH X, PULL Y (§4.11), LDI OSR (§4.6),
       MOV X, PIDREG (§4.15), EVTS (1 << n) (§4.12), FAIL #(n+1) (§4.5; latched = that core's fw_event in the same
       cycle, so only core 2 with HALT_ON_DIV halts, §3.14.5 L2365), WAIT !ALWAYS, TR (m = 01; tick_d = 1 on core
       1 only, so with T_SRC = 1 only core 1 times out: §7.8.3), WAIT !ALWAYS (park).
     then host pop RX, flag_set / FLAG_CLR (write-register index 4) / flag_clr, the host EVT pair, INIT_HOLD, STOP,
       STEP, per-core RESET (§3.14.7 L2393-2400) and host writes of X and Y, each on one core, the other two checked
       unchanged.
   boundary: building Chip.circuit Chip.Config.sim calls Core_units.create once, and the flattened chip has exactly
   one register for each of core<n>_pc _x _t _txf_count _cfg_0x00 and chip_evt.

   W4-E step E1 (hw/README.md sections 15.10.3, 15.11.4): the NCO is in the unit, so env tickp and tick_d are gone and
   the ticks above come from each core's own NCO: setup writes NCO_PER_L = 44, 48, 37 cycles; host writes restart
   core 0 in run cycle 45 (NCO_PER_H = 0xFF) and core 1 in 50 (NCO_PER_L = 0: a tick in every running cycle, the old
   tick_d = 1). In every cycle of groups run and nco each core's tick, tick_u, tick_d, TICKP and ACC are compared
   with [Nref], the NCO from the closed forms of isa §7.3.2 (tick in running cycle c iff rho(c) = ceil((h_e + k p)
   / 256), ACC(c+1) = p - h_e + 256 rho(c) - n p) and the TICKP equation of §7.4.1, driven by the stimulus and the
   core's observed halted, retire, met, DOUT, X, Y.
   nco: the NCO in the unit with programs and host OPs (section 15.11.4): core 0 host restarts of both halves with
   the held values, STOP (freeze), a restart while halted, START; core 1 CFGW restarts of both halves; core 2 ANCHOR
   (P = 4, H = 2.5) and WAIT TICK releases with OUTB, INB, INBC consuming and an OUTB in a tick cycle (m5); then
   engine_owned on core 1 and a re-phase on core 2.

   W4-E step E2 (hw/README.md sections 15.12.5, 15.12.6; isa §4.19 L3446-3514, §8.2 L6981-7040, §8.11.3 L7682-7781,
   §8.11.4 L7782-7804, §3.14.6 L2368, §7.8.3 L6703): env init_hold is gone (INIT_HOLD is Mode_init's register) and env
   op_mode, op_mode_val switch MODE. In every cycle of every group each core's u<n>_mi_* outputs are compared with
   [Iref], a transcription of the INIT rules (MODE, INIT_HOLD, O, P, V, TR0, the peer edge), driven by the stimulus and
   the core's observed retire, DOUT, halted and TR; in group init also T, PS, TOUT and texp from Iref's own timer (the
   group's programs have no WAIT with m = 01 or 10). Nref gains the INIT anchor (h') and the FOLLOW row.
     run: the D3 block that drove env init_hold on core 1 is replaced (the port is gone; the hold-cycle checks moved to
       group init on core 0 with a real INIT): core 1 is switched to SHADOW at setup, keeps MODE over its per-core
       RESET, and cores 1 and 2 never hold.
     init: core 0 with programs INIT; LDI X; park and host OPs: INIT in DRIVE, the switch to SHADOW, timeouts in clock
       and tick units, TR = 0, edge and timeout in one cycle, the peer edge after a held level, an edge on another vpin
       and one to the other level, STOP during the hold (edge while halted, edge and timeout counted in the refetch
       cycle), an edge in a STOP cycle, INIT by STEP, per-core RESET and a MODE switch during the hold; core 1 in SHADOW
       executes INIT as a 1-cycle no-op. Literal cycle counts and values from the isa text.
       V2 fix round 1 (2026-11-21, W4 chip V2 round 1 mismatch groups core0.INIT_HOLD.O/.P): every hold end (edge d+1)
       clears O, P, V, TR0 with INIT_HOLD (isa §8.2.1 L6994 "cleared with INIT_HOLD", §8.11.3 L7717), in Iref and as
       directed checks after each hold end (ops_cleared); the E2 reading "kept at the hold end" is withdrawn.
     follow: the FOLLOW_RTL 1 circuit, hook0_accept / hook0_accept_err driven, FOLLOW_EN through NCO_CTL bit 1.

   usage: test_core_units.exe run|boundary|nco|init|follow [good|VARIANT]   (VARIANT: run: a planted Core_units.Wiring
   defect; nco: a restart defect of Cfg_table or a planted Nco defect (section 15.11.3); init, follow: section 15.12.6;
   each must FAIL) *)

open Hardcaml
module Cu = Protoemu_rtl.Core_units
module Chip = Protoemu_rtl.Chip
module Nco = Protoemu_rtl.Nco
module Cfg = Protoemu_rtl.Cfg_table

let n_cores = 3

(* ------------------------------------------------------------------------------------------------ *)
(* stimulus: literal values                                                                          *)

let base = [| 0x10; 0x40; 0x70 |]
let mask = [| 0x5A; 0xA5; 0x3C |] (* probe results: bits 0-3 VIS, 4 CRCOK, 5 STUFFERR, 6 PKTEOP, 7 BAREEOP *)
let probe_conds = [| 9; 10; 11; 12; 17; 18; 19; 20 |]
let pid = [| 0x31; 0x72; 0xB3 |]
let txw = [| 0xA001; 0xB002; 0xC003 |]
let osr_imm = [| 0x123; 0x234; 0x345 |]
let thr = [| 5; 6; 7 |]
let trv = [| 40; 41; 42 |]
let r_tick = [| 45; 50; 40 |] (* run cycle of the WAIT TICK retire *)
let per_run = [| 44; 48; 37 |] (* NCO_PER_L in cycles: the first tick after START in run cycle n falls in n + P *)
let r_outb = [| 48; 53; 43 |] (* first run cycle with outb_blk = 0 *)
let r_inb = [| 51; 56; 46 |] (* first run cycle with inb_blk = 0 *)
let run_len = 150

(* program offsets *)
let o_tick = 16
let o_outb = 17
let o_inb = 18
let o_delay = 25
let o_park = 26
let park = 0x6500 (* WAIT !ALWAYS: 01 i=1 c=00101 0 m=00 a=0 o=0000 (isa §4.3 L2730) *)
let delay = 0x6520 (* WAIT !ALWAYS with m = 01 (timeout from TR) *)
let wait_tick = 0x4000 (* WAIT TICK: c = 0 *)
let outb_vp0 = 0xC400 (* OUTB vp0: 11000100 0 vv=00 e=0 s=0000 (isa §4.9 L3006) *)
let inb_vp0 = 0xC500 (* INB vp0: 11000101 0 vv=00 e=0 s=0000 (isa §4.10 L3072) *)
let step_at = 0xC0 (* core 0: LDI X, #0x5A5 for the STEP check *)

let program n =
  let b = base.(n) in
  List.concat
    (List.init 8 (fun k ->
       let a = b + (2 * k) in
       [ Core_ref.jmp ~inv:true probe_conds.(k) (a + 2); Core_ref.alu 0 0 (1 lsl k) ]))
  @ [ wait_tick
    ; outb_vp0
    ; inb_vp0
    ; Core_ref.push 1 (* PUSH X *)
    ; Core_ref.pull 2 (* PULL Y *)
    ; Core_ref.ldi 3 osr_imm.(n) (* LDI OSR *)
    ; Core_ref.mov 0 5 (* MOV X, PIDREG *)
    ; Core_ref.evts (1 lsl n)
    ; Core_ref.fail (n + 1)
    ; delay
    ; park
    ]
;;

let run_programs = List.init n_cores program

let bit v k = (v lsr k) land 1 = 1
let b2i b = if b then 1 else 0

(* ------------------------------------------------------------------------------------------------ *)
(* environment                                                                                       *)

(* the host or engine action of one cycle on one core (at most one per cycle) *)
type act =
  | Start
  | Stop
  | Step
  | Reset
  | Wr of int * int (* write-register: index, data *)
  | Wcfg of int * int (* write-config: address, data *)
  | Push of int
  | Pop
  | Fset of int (* engine hook flag_set *)
  | Fclr of int (* engine hook flag_clr *)
  | Mode of bool (* switch-MODE OP (W4-E step E2): the new MODE, true = SHADOW *)

(* per-core inputs held from cycle to cycle *)
type stat =
  { mutable vis : int
  ; mutable vis_prev : int
  ; mutable rephase : bool
  ; mutable eo : bool (* engine_owned *)
  ; mutable outb_blk : bool
  ; mutable inb_blk : bool
  ; mutable crcok : bool
  ; mutable stufferr : bool
  ; mutable pkteop : bool
  ; mutable bareeop : bool
  ; mutable pidreg : int
  ; mutable accept : bool (* the ACCEPT hook (W4-E step E2; a core with FOLLOW only) *)
  ; mutable err : int
  }

let stat_zero () =
  { vis = 0
  ; vis_prev = 0
  ; rephase = false
  ; eo = false
  ; outb_blk = false
  ; inb_blk = false
  ; crcok = false
  ; stufferr = false
  ; pkteop = false
  ; bareeop = false
  ; pidreg = 0
  ; accept = false
  ; err = 0
  }
;;

(* per-core outputs of one cycle, before the edge *)
type cobs =
  { ren : bool
  ; addr : int
  ; pc : int
  ; retire : bool
  ; hold : bool
  ; exec : bool
  ; fw_event : bool
  ; fw_code : int
  ; div_halt : bool
  ; halted : bool
  ; met : bool
  ; tick : bool (* nco_tick *)
  }

(* ------------------------------------------------------------------------------------------------ *)
(* Nref: the NCO of one core from the closed forms (W4-E step E1). Since the last phase event d (restart, per-core
   reset or chip reset: offset h_e = p; anchor: h_e = max(H, 0x100); re-phase: h_e = p - min(p/2 + 256 ADV, p - 256))
   with rho(c) the running cycles in d+1..c (isa §7.3.2): case 5 ticks in running cycle c iff
   n(rho(c)) > n(rho(c) - 1), n(r) = #{k >= 0 : h_e + k p <= 256 r}; ACC(c+1) = p - h_e + 256 rho(c) - n(rho(c)) p.
   Restart, anchor and the re-phase cycle itself: tick 0 (default build: Suppress; tick_u is case 5's tick in the
   re-phase cycle); a halted cycle: tick 0, nothing moves. TICKP: §7.4.1. Configuration writes (NCO_PER, H,
   CLKREC_ADV) take effect from the next cycle; NCO_PER only with a restart (isa §7.6). *)
module Nref = struct
  type t =
    { mutable per_l : int
    ; mutable per_h : int
    ; mutable hreg : int
    ; mutable adv : int
    ; mutable p : int
    ; mutable he : int
    ; mutable rho : int
    ; mutable tp : bool
    ; mutable fen : bool (* FOLLOW_EN (NCO_CTL[1]); written only on a core with FOLLOW (W4-E step E2) *)
    }

  let zero () = { per_l = 0; per_h = 0; hreg = 0; adv = 0; p = 0x100; he = 0x100; rho = 0; tp = false; fen = false }
  let held_p t = max ((t.per_h lsl 16) lor t.per_l) 0x100
  let n_ticks t r = if 256 * r < t.he then 0 else (((256 * r) - t.he) / t.p) + 1
  let acc t = t.p - t.he + (256 * t.rho) - (n_ticks t t.rho * t.p)

  type ev =
    { running : bool
    ; restart : bool
    ; op_reset : bool
    ; anchor : bool
    ; rephase : bool
    ; eo : bool
    ; cons : bool
    ; writes : (int * int) list (* configuration writes of this cycle: address, data *)
    ; init_anchor : bool (* W4-E step E2: the INIT peer edge (offset h') *)
    ; follow : int option (* W4-E step E2: a FOLLOW correction with this err *)
    ; with_follow : bool (* FOLLOW_EN is stored (a core with FOLLOW) *)
    }

  type out =
    { tick : bool
    ; tick_u : bool
    ; tick_d : bool
    ; tickp : bool (* TICKP(c) *)
    ; acc : int (* ACC(c) *)
    }

  let step t e =
    let o_acc = acc t
    and tp = t.tp in
    let anchor = e.anchor || e.init_anchor in
    let follow = e.follow <> None in
    let t5 = e.running && n_ticks t (t.rho + 1) > n_ticks t t.rho in
    let rph = e.rephase && e.running && (not e.restart) && (not anchor) && not follow in
    let tick_u = e.running && (not e.restart) && (not anchor) && t5 in
    let tick = tick_u && not rph in
    let tick_d = tick && not e.eo in
    let next_tp = tick_d || (tp && not e.cons) in
    if e.restart || e.op_reset
    then t.tp <- false
    else if not e.running
    then ()
    else if anchor
    then (
      (* the INIT anchor: h' = max((H - 0x300) mod 2^24, 0x100) (isa §7.5.6) *)
      t.he <- (if e.init_anchor then max ((t.hreg - 0x300) land 0xFFFFFF) 0x100 else max t.hreg 0x100);
      t.rho <- 0;
      t.tp <- false)
    else if follow
    then (
      (* ACC(c+1) = min(max(ACC* - 256 err, min(ACC*, 0)), max(ACC*, p - 1)) (isa §8.11.4), as h_e = p - ACC(c+1) *)
      let err = Option.get e.follow in
      let s = o_acc + 256 in
      let acc_star = if s >= t.p then s - t.p else s in
      let v = min (max (acc_star - (256 * err)) (min acc_star 0)) (max acc_star (t.p - 1)) in
      t.he <- t.p - v;
      t.rho <- 0;
      t.tp <- next_tp)
    else if rph
    then (
      t.he <- t.p - min ((t.p / 2) + (256 * t.adv)) (t.p - 256);
      t.rho <- 0;
      t.tp <- next_tp)
    else (
      t.rho <- t.rho + 1;
      t.tp <- next_tp);
    List.iter
      (fun (a, d) ->
        match a with
        | 0x02 -> t.per_l <- d land 0xFFFF
        | 0x03 -> t.per_h <- d land 0xFF
        | 0x04 -> t.hreg <- (t.hreg land 0xFF0000) lor (d land 0xFFFF)
        | 0x05 -> t.hreg <- (t.hreg land 0xFFFF) lor ((d land 0xFF) lsl 16)
        | 0x06 ->
          t.adv <- (d lsr 4) land 0xF;
          if e.with_follow then t.fen <- d land 2 <> 0
        | _ -> ())
      e.writes;
    if e.restart || e.op_reset
    then (
      t.p <- held_p t;
      t.he <- t.p;
      t.rho <- 0);
    { tick; tick_u; tick_d; tickp = tp; acc = o_acc }
  ;;
end

(* ------------------------------------------------------------------------------------------------ *)
(* Iref: MODE and INIT of one core (W4-E step E2), transcribed from isa §8.2.1-8.2.3 and §8.11.3 (hw/README.md
   15.12.1): MODE(c+1) = switch-MODE OP ? its value : MODE; on a core with INIT, INIT in SHADOW retiring in c sets
   INIT_HOLD and O, P, V, TR0 = (o and TR(c) = 0) at c+1; the hold logic runs in every running cycle with INIT_HOLD = 1
   (hold cycles and the refetch cycle); it ends in d on the peer edge VIS[V](d) = P and VIS_PREV[V](d) <> P or, with
   O = 1, on the timeout (TR0, or expire(d) of §7.8.3); a per-core RESET or a switch-MODE OP clears INIT_HOLD and the
   operands. Its own T, PS, TOUT (group init only: no WAIT with m = 01 or 10 there): T <- TR, PS <- 0 at INIT's retire
   with o = 1 and TR >= 1; hold cycles before d with O = 1, TR0 = 0 count as a WAIT m = 01 stall cycle (clock units:
   PS = mask ? (PS <- 0, T <- T - 1) : PS <- PS + 1; tick units: T <- T - tick_d); TOUT(d+1) = (timeout and no edge)
   with O = 1; a T_CFG write clears PS; RESET clears T, PS, TOUT. *)
module Iref = struct
  type t =
    { mutable mode : bool
    ; mutable hold : bool
    ; mutable o : bool
    ; mutable p : bool
    ; mutable v : int
    ; mutable tr0 : bool
    ; mutable t : int
    ; mutable ps : int
    ; mutable tout : bool
    ; mutable k_t : int
    ; mutable t_src : bool
    }

  let zero () =
    { mode = false; hold = false; o = false; p = false; v = 0; tr0 = false; t = 0; ps = 0; tout = false; k_t = 0
    ; t_src = false }
  ;;

  type ev =
    { has_init : bool
    ; running : bool
    ; retire : bool
    ; dout : int
    ; tr : int
    ; vis : int
    ; vis_prev : int
    ; op_reset : bool
    ; op_mode : bool option
    ; writes : (int * int) list
    }

  type pre =
    { ini : bool
    ; runs : bool
    ; edge : bool
    ; tmo : bool
    ; texp : bool
    }

  let is_init w = w land 0xFFF0 = 0xD300 (* INIT 110100110000opvv *)
  let mask t = (1 lsl t.k_t) - 1
  let texp t = if t.t_src then t.t = 0 else t.t = 0 || (t.t = 1 && t.ps = mask t)

  let eval t e =
    let texp = texp t in
    if not e.has_init
    then { ini = false; runs = false; edge = false; tmo = false; texp }
    else (
      let ini = e.retire && is_init e.dout && t.mode in
      let runs = t.hold && e.running in
      let vb x = (x lsr t.v) land 1 = 1 in
      let edge = runs && vb e.vis = t.p && vb e.vis_prev <> t.p in
      let tmo = runs && t.o && (t.tr0 || texp) in
      { ini; runs; edge; tmo; texp })
  ;;

  let update t e (q : pre) ~tick_d =
    let fin = q.edge || q.tmo in
    let w = e.dout in
    let w_o = w land 8 <> 0 in
    let t_load = q.ini && w_o && e.tr <> 0 in
    let t_count = q.runs && t.o && (not t.tr0) && not fin in
    let tcfg_wr = List.mem_assoc 0x01 e.writes in
    let t_next, ps_next =
      if e.op_reset
      then 0, 0
      else if t_load
      then e.tr, 0
      else if t_count
      then
        if t.t_src
        then (if tick_d then (t.t - 1) land 0xFFFF else t.t), t.ps
        else if t.ps = mask t
        then (t.t - 1) land 0xFFFF, 0
        else t.t, t.ps + 1
      else t.t, t.ps
    in
    t.t <- t_next;
    t.ps <- (if tcfg_wr then 0 else ps_next);
    t.tout <- (if e.op_reset then false else if fin && t.o then not q.edge else t.tout);
    let clear = e.op_reset || e.op_mode <> None in
    if clear
    then (
      t.hold <- false;
      t.o <- false;
      t.p <- false;
      t.v <- 0;
      t.tr0 <- false)
    else if q.ini
    then (
      t.hold <- true;
      t.o <- w_o;
      t.p <- w land 4 <> 0;
      t.v <- w land 3;
      t.tr0 <- w_o && e.tr = 0)
    else if fin
    then (
      (* the hold end (edge d+1) clears INIT_HOLD and with it the operand registers: isa §8.2.1 L6994 "cleared with
         INIT_HOLD", §8.11.3 L7717 "INIT_HOLD is cleared ... at edge d+1" (V2 fix round 1, 2026-11-21; the E2
         reading "kept at the hold end" is withdrawn: docs/plans/w4-g/STATUS.txt) *)
      t.hold <- false;
      t.o <- false;
      t.p <- false;
      t.v <- 0;
      t.tr0 <- false);
    (match e.op_mode with
     | Some m -> t.mode <- m
     | None -> ());
    List.iter
      (fun (a, d) ->
        if a = 0x01
        then (
          t.k_t <- d land 0xF;
          t.t_src <- d land 0x10 <> 0))
      e.writes
  ;;
end

(* word classes (fixed bits of isa §5.2 rows): WAIT 01iccccc0mmaoooo, OUTB 110001000vvessss, INB 110001010vvessss,
   INBC 01iccccc100essss, CFGW 110100000gaaaaaa *)
let w_is_wait w = w land 0xC080 = 0x4000
let w_cons w met = (w_is_wait w && (w lsr 8) land 0x1F = 0 && w land 0x2000 = 0 && met)
                   || w land 0xFF80 = 0xC400 || w land 0xFF80 = 0xC500 || w land 0xC0E0 = 0x4080
let w_anchor w met = w_is_wait w && w land 0x10 <> 0 && met
let w_is_cfgw w = w land 0xFF80 = 0xD000

type env =
  { sim : Cyclesim.t_port_list
  ; ports : (string, Bits.t ref) Hashtbl.t
  ; missing : (string, unit) Hashtbl.t
  ; mem : int array array (* the program memory of each core, outside the circuit *)
  ; dout : int array (* its DOUT register *)
  ; st : stat array
  ; mutable cyc : int
  ; tag : string
  ; nref : Nref.t array (* W4-E step E1: the closed-form NCO of each core *)
  ; mutable track : bool (* compare the NCO outputs with nref in every cycle *)
  ; iref : Iref.t array (* W4-E step E2: MODE and INIT of each core *)
  ; mutable track_timer : bool (* also compare core 0's T, PS, TOUT, texp with iref (group init) *)
  ; follow_built : bool (* the circuit is built with FOLLOW_RTL 1: core 0 has FOLLOW and the hook ports *)
  ; has_init : bool array
  }

let u n f = Cu.unit_port n f
let ob env name = Bits.to_int !(Cyclesim.out_port ~clock_edge:Before env.sim name)
let oa env name = Bits.to_int !(Cyclesim.out_port ~clock_edge:After env.sim name)

let set env name w v =
  match Hashtbl.find_opt env.ports name with
  | Some r -> r := Bits.of_int ~width:w (v land ((1 lsl w) - 1))
  | None -> Hashtbl.replace env.missing name ()
;;

let drive env op (hset, hclr) =
  for n = 0 to n_cores - 1 do
    let p f w v = set env (Cu.env_port n f) w v in
    let pb f b = p f 1 (b2i b) in
    let a =
      match op with
      | Some (k, a) when k = n -> Some a
      | _ -> None
    in
    pb "op_start" (a = Some Start);
    pb "op_stop" (a = Some Stop);
    pb "op_step" (a = Some Step);
    pb "op_reset" (a = Some Reset);
    (match a with
     | Some (Wr (i, d)) ->
       pb "op_wr" true;
       p "op_wr_idx" 3 i;
       p "op_wr_data" 16 d
     | _ ->
       pb "op_wr" false;
       p "op_wr_idx" 3 0;
       p "op_wr_data" 16 0);
    (match a with
     | Some (Wcfg (ad, d)) ->
       pb "wcfg" true;
       p "wcfg_addr" 6 ad;
       p "wcfg_data" 16 d
     | _ ->
       pb "wcfg" false;
       p "wcfg_addr" 6 0;
       p "wcfg_data" 16 0);
    (match a with
     | Some (Push d) ->
       pb "push_tx" true;
       p "push_data" 16 d
     | _ ->
       pb "push_tx" false;
       p "push_data" 16 0);
    pb "pop_rx" (a = Some Pop);
    (match a with
     | Some (Mode m) ->
       pb "op_mode" true;
       pb "op_mode_val" m
     | _ ->
       pb "op_mode" false;
       pb "op_mode_val" false);
    p
      "flag_set"
      2
      (match a with
       | Some (Fset m) -> m
       | _ -> 0);
    p
      "flag_clr"
      2
      (match a with
       | Some (Fclr m) -> m
       | _ -> 0);
    p "dout" 16 env.dout.(n);
    pb "latched" false;
    let s = env.st.(n) in
    p "vis" 4 s.vis;
    p "vis_prev" 4 s.vis_prev;
    pb "rephase" s.rephase;
    pb "engine_owned" s.eo;
    pb "outb_blk" s.outb_blk;
    pb "inb_blk" s.inb_blk;
    pb "crcok" s.crcok;
    pb "stufferr" s.stufferr;
    pb "pkteop" s.pkteop;
    pb "bareeop" s.bareeop;
    p "pidreg" 8 s.pidreg;
    if env.follow_built && n = 0
    then (
      set env (Cu.hook_port n "accept") 1 (b2i s.accept);
      set env (Cu.hook_port n "accept_err") 9 s.err)
  done;
  set env "host_evt_set" 8 hset;
  set env "host_evt_clr" 8 hclr
;;

(* one cycle. The divergence-latch stand-in: latched = the core's own fw_event of this cycle (read from a first
   evaluation before the edge; fw_event does not depend on latched). Then the memory model loads DOUT. *)
(* W4-E step E1: the events of this cycle for core n's NCO, from the stimulus (host OP, rephase, engine_owned) and
   the core's observed halted, retire, met, DOUT, X and Y (before the edge); compare tick, tick_u, tick_d, TICKP, ACC *)
let ref_check env op (o : cobs array) =
  for n = 0 to n_cores - 1 do
    let c = o.(n) in
    let a =
      match op with
      | Some (k, a) when k = n -> Some a
      | _ -> None
    in
    let op_reset = a = Some Reset in
    let w = env.dout.(n) in
    let host = match a with Some (Wcfg (ad, d)) -> [ ad, d ] | _ -> [] in
    let fw =
      if c.retire && w_is_cfgw w && not op_reset
      then [ w land 0x3F, ob env (u n (if w land 0x40 <> 0 then "y" else "x")) ]
      else []
    in
    (* host beats CFGW at one address (isa §2.15.2); each write lands once *)
    let writes = host @ List.filter (fun (ad, _) -> not (List.mem_assoc ad host)) fw in
    let restart = List.exists (fun (ad, _) -> ad = 0x02 || ad = 0x03) writes in
    let s = env.st.(n) in
    (* W4-E step E2: MODE and INIT first (the INIT anchor is an NCO event of this cycle) *)
    let ir = env.iref.(n) in
    let ie =
      { Iref.has_init = env.has_init.(n)
      ; running = not c.halted
      ; retire = c.retire
      ; dout = w
      ; tr = ob env (u n "tr")
      ; vis = s.vis
      ; vis_prev = s.vis_prev
      ; op_reset
      ; op_mode =
          (match a with
           | Some (Mode m) -> Some m
           | _ -> None)
      ; writes
      }
    in
    let q = Iref.eval ir ie in
    let chk_i f got wv = Check.check (got = wv) "%s: cycle %d: %s = %d (want %d)" env.tag env.cyc (u n f) got wv in
    chk_i "mi_mode" (ob env (u n "mi_mode")) (b2i ir.Iref.mode);
    chk_i "mi_init_hold" (ob env (u n "mi_init_hold")) (b2i ir.Iref.hold);
    chk_i "mi_init_o" (ob env (u n "mi_init_o")) (b2i ir.Iref.o);
    chk_i "mi_init_p" (ob env (u n "mi_init_p")) (b2i ir.Iref.p);
    chk_i "mi_init_v" (ob env (u n "mi_init_v")) ir.Iref.v;
    chk_i "mi_init_tr0" (ob env (u n "mi_init_tr0")) (b2i ir.Iref.tr0);
    chk_i "mi_init_anchor" (ob env (u n "mi_init_anchor")) (b2i q.Iref.edge);
    (* the hold cycle class (isa §3.1.2): INIT_HOLD in RUN; REN 0, nothing retires *)
    let in_run = ob env (u n "run") = 2 in
    chk_i "hold" (b2i c.hold) (b2i (ir.Iref.hold && in_run));
    if c.hold
    then (
      chk_i "ren (hold cycle)" (b2i c.ren) 0;
      chk_i "exec (hold cycle)" (b2i c.exec) 0;
      chk_i "retire (hold cycle)" (b2i c.retire) 0);
    if env.track_timer && n = 0
    then (
      chk_i "tmr_t" (ob env (u n "tmr_t")) ir.Iref.t;
      chk_i "tmr_ps" (ob env (u n "tmr_ps")) ir.Iref.ps;
      chk_i "tmr_tout" (ob env (u n "tmr_tout")) (b2i ir.Iref.tout);
      if q.Iref.runs then chk_i "tmr_texp (hold logic)" (ob env (u n "tmr_texp")) (b2i q.Iref.texp));
    let nr = env.nref.(n) in
    let e =
      { Nref.running = not c.halted
      ; restart
      ; op_reset
      ; anchor = c.retire && w_anchor w c.met
      ; rephase = s.rephase
      ; eo = s.eo
      ; cons = c.retire && w_cons w c.met
      ; writes
      ; init_anchor = q.Iref.edge
      ; follow =
          (if env.follow_built && n = 0 && nr.Nref.fen && ir.Iref.mode && s.accept then Some s.err else None)
      ; with_follow = env.follow_built && n = 0
      }
    in
    let want = Nref.step nr e in
    Iref.update ir ie q ~tick_d:want.Nref.tick_d;
    let chk f got wv = Check.check (got = wv) "%s: cycle %d: %s = %b (want %b)" env.tag env.cyc (u n f) got wv in
    chk "nco_tick" c.tick want.Nref.tick;
    chk "nco_tick_u" (ob env (u n "nco_tick_u") = 1) want.Nref.tick_u;
    chk "nco_tick_d" (ob env (u n "nco_tick_d") = 1) want.Nref.tick_d;
    chk "nco_tickp" (ob env (u n "nco_tickp") = 1) want.Nref.tickp;
    let acc = ob env (u n "nco_acc") in
    let acc = if acc >= 1 lsl 24 then acc - (1 lsl 25) else acc in
    Check.check (acc = want.Nref.acc) "%s: cycle %d: %s = %d (want %d)" env.tag env.cyc (u n "nco_acc") acc want.Nref.acc
  done
;;

let cycle ?op ?(hevt = (0, 0)) env =
  drive env op hevt;
  Cyclesim.cycle_before_clock_edge env.sim;
  for n = 0 to n_cores - 1 do
    set env (Cu.env_port n "latched") 1 (ob env (u n "div_fw_event"))
  done;
  Cyclesim.cycle env.sim;
  let o =
    Array.init n_cores (fun n ->
      { ren = ob env (u n "ren") = 1
      ; addr = ob env (u n "addr")
      ; pc = ob env (u n "pc")
      ; retire = ob env (u n "retire") = 1
      ; hold = ob env (u n "hold") = 1
      ; exec = ob env (u n "exec") = 1
      ; fw_event = ob env (u n "div_fw_event") = 1
      ; fw_code = ob env (u n "div_fw_code")
      ; div_halt = ob env (u n "div_div_halt") = 1
      ; halted = ob env (u n "halted") = 1
      ; met = ob env (u n "met") = 1
      ; tick = ob env (u n "nco_tick") = 1
      })
  in
  if env.track then ref_check env op o;
  Array.iteri (fun n c -> if c.ren then env.dout.(n) <- env.mem.(n).(c.addr land 0xFF)) o;
  env.cyc <- env.cyc + 1;
  o
;;

let cyc env = ignore (cycle env : cobs array)
let act env n a = ignore (cycle ~op:(n, a) env : cobs array)

let chip_reset env =
  set env "rst_sync_n" 1 0;
  Cyclesim.reset env.sim;
  cyc env;
  cyc env;
  set env "rst_sync_n" 1 1
;;

(* every input port of the circuit: clock and reset, the host EVT pair, env<n>_<field> *)
let all_inputs ~follow =
  [ "rst_sync_n"; "host_evt_set"; "host_evt_clr" ]
  @ List.concat
      (List.init n_cores (fun n -> List.map (Cu.env_port n) (Cu.Env.to_list Cu.Env.port_names)))
  @ if follow then List.map (Cu.hook_port 0) (Cu.Hook.to_list Cu.Hook.port_names) else []
;;

let make_env
  ?(programs = run_programs)
  ?(prog_base = base)
  ?(params = Protoemu_rtl.Params.w4_w5)
  (v : Cu.Variants.t)
  ~seed
  ~tag
  =
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all (Cu.circuit ~variants:v ~params ()) in
  let follow_built = Cfg.has_follow params ~index:0 in
  let rng = Random.State.make [| seed; 4711 |] in
  let env =
    { sim
    ; ports = Hashtbl.of_seq (List.to_seq (Cyclesim.in_ports sim))
    ; missing = Hashtbl.create 4
    ; mem = Array.init n_cores (fun _ -> Array.make 256 park)
    ; dout = Array.init n_cores (fun _ -> Random.State.int rng 0x10000)
    ; st = Array.init n_cores (fun _ -> stat_zero ())
    ; cyc = 0
    ; tag
    ; nref = Array.init n_cores (fun _ -> Nref.zero ())
    ; track = false
    ; iref = Array.init n_cores (fun _ -> Iref.zero ())
    ; track_timer = false
    ; follow_built
    ; has_init = Array.init n_cores (fun index -> Protoemu_rtl.Mode_init.has_init params ~index)
    }
  in
  List.iteri (fun n prog -> List.iteri (fun k w -> env.mem.(n).(prog_base.(n) + k) <- w) prog) programs;
  if programs == run_programs then env.mem.(0).(step_at) <- Core_ref.ldi 0 0x5A5;
  List.iter
    (fun name -> if not (Hashtbl.mem env.ports name) then Hashtbl.replace env.missing name ())
    (all_inputs ~follow:follow_built);
  chip_reset env;
  env.track <- true;
  let missing = List.sort compare (List.of_seq (Hashtbl.to_seq_keys env.missing)) in
  if missing <> [] then Printf.printf "   note: inputs not read by this variant: %s\n%!" (String.concat " " missing);
  if v = Cu.Variants.good
  then Check.check (missing = []) "%s: inputs missing from the good circuit: %s" tag (String.concat " " missing);
  env
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group run                                                                                         *)

let group_run env =
  let eq what got want =
    Check.check (got = want) "%s: %s = %d = 0x%x (want %d = 0x%x)" env.tag what got got want want
  in
  let reg n f want = eq (Printf.sprintf "%s after cycle %d" (u n f) env.cyc) (oa env (u n f)) want in
  let each f want = for n = 0 to n_cores - 1 do reg n f (want n) done in
  (* setup: one host OP per cycle *)
  (* W4-E step E2: MODE is DRIVE after chip reset; a switch-MODE OP (all cores HALTED) puts core 1 in SHADOW *)
  each "mi_mode" (fun _ -> 0);
  act env 1 (Mode true);
  each "mi_mode" (fun n -> b2i (n = 1));
  for n = 0 to n_cores - 1 do
    act env n (Wcfg (0x00, thr.(n)))
  done;
  (* W4-E step E1: NCO_PER_L = P cycles (a restart while halted, isa §7.6) *)
  for n = 0 to n_cores - 1 do
    act env n (Wcfg (0x02, per_run.(n) * 256))
  done;
  act env 0 (Wcfg (0x01, 0x10));
  act env 1 (Wcfg (0x01, 0x10));
  act env 2 (Wcfg (0x15, 0x01));
  for n = 0 to n_cores - 1 do
    act env n (Push txw.(n))
  done;
  for n = 0 to n_cores - 1 do
    act env n (Wr (2, trv.(n)));
    act env n (Wr (3, base.(n)))
  done;
  cyc env;
  each "cfg_shift_ctl" (fun n -> thr.(n));
  each "cfg_nco_per_l" (fun n -> per_run.(n) * 256);
  each "nco_acc" (fun _ -> 0);
  each "nco_tickp" (fun _ -> 0);
  each "cfg_t_cfg" (fun n -> if n < 2 then 0x10 else 0);
  each "cfg_core_opt" (fun n -> if n = 2 then 1 else 0);
  each "fifo_tx_count" (fun _ -> 1);
  each "fifo_tx_head" (fun n -> txw.(n));
  each "tr" (fun n -> trv.(n));
  each "pc" (fun n -> base.(n));
  each "run" (fun _ -> 0);
  (* run: START core 0, 1, 2 in run cycles 0, 1, 2 *)
  for n = 0 to n_cores - 1 do
    let s = env.st.(n)
    and m = mask.(n) in
    s.vis <- m land 0xF;
    s.crcok <- bit m 4;
    s.stufferr <- bit m 5;
    s.pkteop <- bit m 6;
    s.bareeop <- bit m 7;
    s.vis_prev <- (5 * (n + 1)) land 0xF;
    s.pidreg <- pid.(n)
  done;
  let retires = Array.make n_cores 0
  and tick_at = Array.make n_cores (-1)
  and outb_at = Array.make n_cores (-1)
  and inb_at = Array.make n_cores (-1)
  and fw = Array.make n_cores []
  and halts = Array.make n_cores [] in
  for r = 0 to run_len - 1 do
    for n = 0 to n_cores - 1 do
      let s = env.st.(n) in
      s.outb_blk <- r < r_outb.(n);
      s.inb_blk <- r < r_inb.(n)
    done;
    (* starts in run cycles 0, 1, 2; restarts of core 0 in r_tick.(0) (NCO_PER_H = 0xFF: P > 65000 cycles, no further
       tick in the run) and core 1 in r_tick.(1) (NCO_PER_L = 0: p = 0x100, a tick in every running cycle) *)
    let op =
      if r < n_cores
      then Some (r, Start)
      else if r = r_tick.(0)
      then Some (0, Wcfg (0x03, 0xFF))
      else if r = r_tick.(1)
      then Some (1, Wcfg (0x02, 0))
      else None
    in
    let o = cycle ?op env in
    Array.iteri
      (fun n c ->
        if c.retire
        then (
          retires.(n) <- retires.(n) + 1;
          if c.pc = base.(n) + o_tick then tick_at.(n) <- r;
          if c.pc = base.(n) + o_outb then outb_at.(n) <- r;
          if c.pc = base.(n) + o_inb then inb_at.(n) <- r);
        if c.fw_event then fw.(n) <- (r, c.fw_code) :: fw.(n);
        if c.div_halt then halts.(n) <- r :: halts.(n))
      o
  done;
  for n = 0 to n_cores - 1 do
    let tag = Printf.sprintf "core %d" n in
    eq (tag ^ ": run cycle of the WAIT TICK retire (first tick after START in n + P)") tick_at.(n) r_tick.(n);
    eq (tag ^ ": run cycle of the OUTB retire (first cycle with outb_blk = 0)") outb_at.(n) r_outb.(n);
    eq (tag ^ ": run cycle of the INB retire (first cycle with inb_blk = 0)") inb_at.(n) r_inb.(n);
    Check.check
      (fw.(n) = [ r_inb.(n) + 6, n + 1 ])
      "%s: %s: FW events (run cycle, code) = [%s] (want [(%d, %d)]: FAIL #%d)"
      env.tag
      tag
      (String.concat "; " (List.map (fun (c, k) -> Printf.sprintf "(%d, %d)" c k) (List.rev fw.(n))))
      (r_inb.(n) + 6)
      (n + 1)
      (n + 1);
    let want_halts = if n = 2 then [ r_inb.(n) + 6 ] else [] in
    Check.check
      (halts.(n) = want_halts)
      "%s: %s: div_halt in run cycles [%s] (want [%s]: HALT_ON_DIV only on core 2)"
      env.tag
      tag
      (String.concat "; " (List.map string_of_int (List.rev halts.(n))))
      (String.concat "; " (List.map string_of_int want_halts));
    (* 8 JMP + 4 ADD (each mask has 4 bits) + WAIT TICK, OUTB, INB + 6; core 1 also retires its timeout WAIT *)
    eq (tag ^ ": retire cycles") retires.(n) (if n = 1 then 22 else 21)
  done;
  each "pc" (fun n -> base.(n) + if n = 1 then o_park else o_delay);
  (* W4-E step E1, the closed forms of isa §7.3.2 (ACC(c+1) = 256 rho - n p after a restart): core 0 restarted in
     run cycle r_tick.(0) with P > 65000 runs to the end without a tick; core 1 at p = 0x100 holds 0; core 2 ran in
     run cycles 3 .. r_inb.(2) + 6 (its divergence halt) with one tick (P = 37) and is frozen since *)
  let acc2 = 256 * (r_inb.(2) + 6 - 2 - per_run.(2)) in
  each "nco_acc" (fun n -> [| 256 * (run_len - 1 - r_tick.(0)); 0; acc2 |].(n));
  each "nco_tickp" (fun n -> if n = 1 then 1 else 0);
  each "run" (fun n -> if n = 2 then 0 else 2);
  each "stalling" (fun n -> if n = 2 then 0 else 1);
  each "x" (fun n -> pid.(n));
  each "y" (fun n -> txw.(n));
  each "osr" (fun n -> osr_imm.(n));
  each "osr_cnt" (fun n -> thr.(n));
  each "tr" (fun n -> trv.(n));
  each "tmr_t" (fun n -> if n = 0 then trv.(0) else 0);
  each "tmr_tout" (fun n -> if n = 1 then 1 else 0);
  each "ill" (fun _ -> 0);
  each "fifo_tx_count" (fun _ -> 0);
  each "fifo_rx_count" (fun _ -> 1);
  each "fifo_rx_head" (fun n -> mask.(n));
  eq "evt_q after the run (EVTS 1 << n on each core)" (oa env "evt_q") 0x07;
  (* host pop RX, one core at a time *)
  for n = 0 to n_cores - 1 do
    act env n Pop;
    each "fifo_rx_count" (fun k -> if k <= n then 0 else 1)
  done;
  (* engine flag hooks and FLAG_CLR (write-register index 4), one core at a time *)
  for n = 0 to n_cores - 1 do
    act env n (Fset 0b01);
    each "fifo_underrun" (fun k -> b2i (k = n));
    act env n (Wr (4, 0b001));
    each "fifo_underrun" (fun _ -> 0);
    act env n (Fset 0b10);
    each "fifo_overrun" (fun k -> b2i (k = n));
    act env n (Fclr 0b10);
    each "fifo_overrun" (fun _ -> 0)
  done;
  (* the host EVT writer pair: set bit 7, then clear bit 0 *)
  ignore (cycle ~hevt:(0x80, 0) env : cobs array);
  eq "evt_q after the host set 0x80" (oa env "evt_q") 0x87;
  ignore (cycle ~hevt:(0, 0x01) env : cobs array);
  eq "evt_q after the host clear 0x01" (oa env "evt_q") 0x86;
  (* W4-E step E2: env init_hold is gone (INIT_HOLD is core 0's Mode_init register; the hold-cycle checks are in group
     init with a real INIT). Core 1 is in SHADOW (mute) since setup and has no INIT: it never holds, nor does core 2 *)
  for _ = 1 to 3 do
    let o = cycle env in
    Check.check
      ((not o.(0).hold) && (not o.(1).hold) && not o.(2).hold)
      "%s: hold %b %b %b (want false false false: no INIT ran)" env.tag o.(0).hold o.(1).hold o.(2).hold
  done;
  each "mi_init_hold" (fun _ -> 0);
  each "mi_mode" (fun n -> b2i (n = 1));
  reg 1 "pc" (base.(1) + o_park);
  (* STOP core 0 (stalled in the timeout WAIT: PC kept), set its PC, STEP one instruction *)
  act env 0 Stop;
  reg 0 "run" 0;
  reg 0 "pc" (base.(0) + o_delay);
  act env 0 (Wr (3, step_at));
  reg 0 "pc" step_at;
  let n_ret = ref 0 in
  let count o = if o.(0).retire then incr n_ret in
  count (cycle ~op:(0, Step) env);
  for _ = 1 to 3 do
    count (cycle env)
  done;
  eq "core 0: retires after STEP" !n_ret 1;
  reg 0 "run" 0;
  reg 0 "pc" (step_at + 1);
  reg 0 "x" 0x5A5;
  reg 1 "run" 2;
  reg 2 "run" 0;
  (* per-core RESET of core 1 (isa §3.14.7): state reset, configuration and RAN kept, other cores untouched *)
  act env 1 (Push 0x7777);
  reg 1 "fifo_tx_count" 1;
  reg 1 "nco_tickp" 1;
  act env 1 Reset;
  reg 1 "nco_tickp" 0;
  reg 1 "nco_acc" 0;
  List.iter (fun f -> reg 1 f 0) [ "run"; "pc"; "x"; "y"; "tr"; "tmr_t"; "tmr_tout"; "fifo_tx_count"; "fifo_rx_count" ];
  reg 1 "ran" 1;
  reg 1 "mi_mode" 1 (* the per-core RESET keeps MODE (isa §8.2.1) *);
  reg 1 "cfg_shift_ctl" thr.(1);
  reg 1 "cfg_t_cfg" 0x10;
  reg 0 "x" 0x5A5;
  reg 0 "y" txw.(0);
  reg 2 "x" pid.(2);
  reg 2 "tr" trv.(2);
  (* host writes of X and Y on core 2 (halted) *)
  act env 2 (Wr (0, 0x1234));
  act env 2 (Wr (1, 0x5678));
  reg 2 "x" 0x1234;
  reg 2 "y" 0x5678;
  reg 0 "x" 0x5A5;
  reg 1 "x" 0;
  reg 2 "nco_acc" acc2
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group boundary                                                                                    *)

let base_name m =
  match String.rindex_opt m '$' with
  | Some i -> String.sub m (i + 1) (String.length m - i - 1)
  | None -> m
;;

(* [name] itself or a mangled duplicate name_<digits> *)
let is_copy ~name m =
  let b = base_name m
  and l = String.length name in
  b = name
  || String.length b > l + 1
     && String.sub b 0 (l + 1) = name ^ "_"
     && String.for_all (fun c -> c >= '0' && c <= '9') (String.sub b (l + 1) (String.length b - l - 1))
;;

let group_boundary () =
  let before = !Cu.elaborations in
  let c = Chip.circuit Chip.Config.sim in
  let calls = !Cu.elaborations - before in
  Check.check (calls = 1) "building Chip.circuit Chip.Config.sim called Core_units.create %d times (want 1)" calls;
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all c in
  let signals = (Cyclesim.traced sim).Cyclesim.Traced.internal_signals in
  let names =
    "chip_evt"
    :: List.concat
         (List.init n_cores (fun n ->
            List.map (fun f -> Printf.sprintf "core%d_%s" n f) [ "pc"; "x"; "t"; "txf_count"; "cfg_0x00" ]))
  in
  List.iter
    (fun name ->
      let found =
        List.filter (fun s -> List.exists (is_copy ~name) s.Cyclesim.Traced.mangled_names) signals
      in
      Check.check
        (List.length found = 1)
        "chip: %d signals named %s or %s_<k> (want exactly 1): %s"
        (List.length found)
        name
        name
        (String.concat " " (List.map Lookup.name_of found)))
    names
;;

(* ------------------------------------------------------------------------------------------------ *)

(* ------------------------------------------------------------------------------------------------ *)
(* group nco (W4-E step E1; hw/README.md section 15.11.4)                                            *)

let nbase = [| 0x20; 0x50; 0x90 |]
let anchor_w = 0x4510 (* ANCHOR = WAIT ALWAYS, ANC (isa §7.5.1) *)
let inbc_always = 0x4580 (* INBC ALWAYS: 01 i=0 c=00101 100 e=0 s=0000 *)

let nco_programs =
  let nops k = List.init k (fun _ -> Core_ref.nop) in
  [ [ park ]
  ; [ Core_ref.ldi 0 0x380; Core_ref.cfgw 0 0x02; Core_ref.ldi 0 0; Core_ref.cfgw 0 0x03; park ]
  ; nops 6
    @ [ anchor_w; wait_tick ]
    @ nops 3
    @ [ outb_vp0; wait_tick ]
    @ nops 3
    @ [ inb_vp0; wait_tick ]
    @ nops 3
    @ [ inbc_always; wait_tick ]
    @ nops 2
    @ [ outb_vp0; wait_tick; park ]
  ]
;;

(* x_k - d = ceil((h_e + k p) / 256), k = 0, 1, ... (isa §7.3.2), as absolute cycles d + x in (lo, hi) *)
let schedule ~d ~he ~p ~lo ~hi =
  let rec go k acc =
    let x = d + ((he + (k * p) + 255) / 256) in
    if x >= hi then List.rev acc else go (k + 1) (if x > lo then x :: acc else acc)
  in
  go 0 []
;;

let group_nco env =
  let eq what got want =
    Check.check (got = want) "%s: %s = %d = 0x%x (want %d = 0x%x)" env.tag what got got want want
  in
  let lst l = String.concat " " (List.map string_of_int l) in
  let eql what got want = Check.check (got = want) "%s: %s = [%s] (want [%s])" env.tag what (lst got) (lst want) in
  let signed v = if v >= 1 lsl 24 then v - (1 lsl 25) else v in
  (* setup, all cores halted: NCO_PER_L 3.5 / 3.0 / 4.0 cycles, H of core 2 = 2.5 cycles, PC *)
  act env 0 (Wcfg (0x02, 0x0380));
  act env 1 (Wcfg (0x02, 0x0300));
  act env 2 (Wcfg (0x02, 0x0400));
  act env 2 (Wcfg (0x04, 0x0280));
  for n = 0 to n_cores - 1 do
    act env n (Wr (3, nbase.(n)))
  done;
  cyc env;
  (* scenario cycles k = 0 .. len - 1 *)
  let len = 80 in
  let schedule_ops =
    [ 0, (0, Start)
    ; 1, (1, Start)
    ; 2, (2, Start)
    ; 9, (0, Wcfg (0x03, 0x00)) (* NCO_PER_H with its held value: restarts *)
    ; 14, (0, Wcfg (0x02, 0x0380)) (* NCO_PER_L with its held value: restarts *)
    ; 26, (0, Stop) (* running in 26, HALTED from 27 *)
    ; 31, (0, Wcfg (0x02, 0x0500)) (* restart while halted: ACC, TICKP 0 *)
    ; 35, (0, Start) (* refetch in 36 counts *)
    ]
  in
  let eo_window k = k >= 52 && k <= 60 in
  let rephase_at = ref (-1) in
  let ticks = Array.make n_cores []
  and acc_b = Array.make_matrix n_cores len 0
  and tickp_b = Array.make_matrix n_cores len false
  and tick_u_b = Array.make_matrix n_cores len false
  and tick_d_b = Array.make_matrix n_cores len false
  and cfgw_at = ref []
  and anchor_at = ref (-1)
  and wait_tick_at = ref [] in
  for k = 0 to len - 1 do
    env.st.(1).eo <- eo_window k;
    (* the re-phase on core 2: the first cycle from 64 on in which its case 5 ticks (from the closed form) *)
    let t2 = env.nref.(2) in
    env.st.(2).rephase
    <- !rephase_at < 0 && k >= 64 && Nref.n_ticks t2 (t2.Nref.rho + 1) > Nref.n_ticks t2 t2.Nref.rho;
    if env.st.(2).rephase then rephase_at := k;
    let op = List.assoc_opt k schedule_ops in
    let words = Array.copy env.dout in
    let o = cycle ?op env in
    for n = 0 to n_cores - 1 do
      if o.(n).tick then ticks.(n) <- k :: ticks.(n);
      acc_b.(n).(k) <- signed (ob env (u n "nco_acc"));
      tickp_b.(n).(k) <- ob env (u n "nco_tickp") = 1;
      tick_u_b.(n).(k) <- ob env (u n "nco_tick_u") = 1;
      tick_d_b.(n).(k) <- ob env (u n "nco_tick_d") = 1
    done;
    if o.(1).retire && w_is_cfgw words.(1) then cfgw_at := k :: !cfgw_at;
    if o.(2).retire && words.(2) = anchor_w then anchor_at := k;
    if o.(2).retire && words.(2) = wait_tick && !anchor_at >= 0 then wait_tick_at := (k - !anchor_at) :: !wait_tick_at
  done;
  env.st.(1).eo <- false;
  env.st.(2).rephase <- false;
  let ticks = Array.map List.rev ticks in
  (* core 0: P = 3.5 from the setup restart, running from 1: ticks at 4, 7; restart 9: 13; restart 14: 18, 21, 25;
     STOP 26 (halted 27-35, restart in 31 with P = 5); START 35, running from 36: 40, 45, 50, ... *)
  eql "core 0 tick cycles" ticks.(0) ([ 4; 7; 13; 18; 21; 25 ] @ List.init 8 (fun j -> 40 + (5 * j)));
  for k = 27 to 31 do
    eq (Printf.sprintf "core 0 ACC in halted cycle %d (12 running cycles since 14, 3 ticks: 12*256 - 3*0x380)" k)
      acc_b.(0).(k) 0x180;
    Check.check tickp_b.(0).(k) "%s: core 0 TICKP in halted cycle %d = false (want true: the tick of 25 held)" env.tag k
  done;
  for k = 32 to 35 do
    eq (Printf.sprintf "core 0 ACC after the restart while halted, cycle %d" k) acc_b.(0).(k) 0;
    Check.check (not tickp_b.(0).(k)) "%s: core 0 TICKP after the restart while halted, cycle %d" env.tag k
  done;
  (* core 1: P = 3.0 from START in 1 (running from 2), CFGW restarts in c1 (NCO_PER_L = 0x380) and c2 (NCO_PER_H) *)
  (match List.rev !cfgw_at with
   | [ c1; c2 ] ->
     let want =
       schedule ~d:1 ~he:0x300 ~p:0x300 ~lo:1 ~hi:c1
       @ schedule ~d:c1 ~he:0x380 ~p:0x380 ~lo:c1 ~hi:c2
       @ schedule ~d:c2 ~he:0x380 ~p:0x380 ~lo:c2 ~hi:len
     in
     eql (Printf.sprintf "core 1 tick cycles (CFGW restarts in %d, %d)" c1 c2) ticks.(1) want
   | l -> Check.check false "%s: core 1 CFGW retire cycles [%s] (want two)" env.tag (lst (List.rev l)));
  for k = 52 to 60 do
    if List.mem k ticks.(1)
    then Check.check (not tick_d_b.(1).(k)) "%s: core 1 tick_d in engine-owned cycle %d with a tick" env.tag k
  done;
  Check.check (List.exists eo_window ticks.(1)) "%s: no core 1 tick in the engine-owned window" env.tag;
  (* core 2: anchor in d (ticks of P = 4 at 6 and d = 10 before, the second suppressed); after d: x_k = d + ceil(2.5
     + 4k); the WAIT TICKs retire in d + 4, 12, 20, 28, 32; the re-phase in r (a case-5 tick): tick 0, tick_u 1,
     ACC(r+1) = min(0x400/2 + 0, 0x300) = 0x200, the next tick in r + 2, then every 4 *)
  let d = !anchor_at
  and r = !rephase_at in
  Check.check (d > 0 && r > d) "%s: core 2 anchor in %d, re-phase in %d" env.tag d r;
  if d > 0 && r > d
  then (
    eql "core 2 WAIT TICK retire cycles - d" (List.rev !wait_tick_at) [ 4; 12; 20; 28; 32 ];
    Check.check (not (List.mem d ticks.(2))) "%s: core 2 tick in the anchor cycle %d" env.tag d;
    eq "core 2 ACC after the anchor (p - h = 0x400 - 0x280)" acc_b.(2).(d + 1) 0x180;
    Check.check (not tickp_b.(2).(d + 1)) "%s: core 2 TICKP after the anchor" env.tag;
    Check.check tickp_b.(2).(d) "%s: core 2 TICKP before the anchor (stale tick of 6) = false" env.tag;
    Check.check tick_u_b.(2).(r) "%s: core 2 tick_u in the re-phase cycle %d = false (want true)" env.tag r;
    eq "core 2 ACC after the re-phase" acc_b.(2).(r + 1) 0x200;
    let want =
      schedule ~d:2 ~he:0x400 ~p:0x400 ~lo:2 ~hi:d
      @ schedule ~d ~he:0x280 ~p:0x400 ~lo:d ~hi:r
      @ schedule ~d:r ~he:0x200 ~p:0x400 ~lo:r ~hi:len
    in
    eql (Printf.sprintf "core 2 tick cycles (anchor %d, re-phase %d)" d r) ticks.(2) want)
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group init (W4-E step E2; hw/README.md section 15.12.6)                                          *)

let ibase = 0x20 (* core 0's program address in group init *)
let ldi_x k = Core_ref.ldi 0 k
let init_w ?(o = false) ~p ~v () = 0xD300 lor (b2i o lsl 3) lor (b2i p lsl 2) lor v (* INIT 110100110000opvv *)

let group_init env =
  let eq what got want =
    Check.check (got = want) "%s: cycle %d: %s = %d = 0x%x (want %d = 0x%x)" env.tag env.cyc what got got want want
  in
  let eqb what got want = Check.check (got = want) "%s: cycle %d: %s = %b (want %b)" env.tag env.cyc what got want in
  let reg n f want = eq (Printf.sprintf "%s after cycle %d" (u n f) (env.cyc - 1)) (oa env (u n f)) want in
  let s0 = env.st.(0) in
  (* one cycle of group init: VIS_PREV(t) = VIS(t-1) for core 0's stimulus, [v] the new VIS *)
  let ic ?op ?v () =
    let prev = s0.vis in
    s0.vis <- Option.value v ~default:prev;
    s0.vis_prev <- prev;
    cycle ?op env
  in
  let iop n a = ignore (ic ~op:(n, a) () : cobs array) in
  let idle k =
    for _ = 1 to k do
      ignore (ic () : cobs array)
    done
  in
  (* load [words] at ibase on core 0 (halted), write PC, START (or STEP); return the cycle of the first retire *)
  let start ?(how = Start) ?(tag = "") words =
    List.iteri (fun k w -> env.mem.(0).(ibase + k) <- w) words;
    iop 0 (Wr (3, ibase));
    iop 0 how;
    let c = ref (-1)
    and n = ref 0 in
    while !c < 0 && !n < 10 do
      let o = ic () in
      if o.(0).retire
      then (
        c := env.cyc - 1;
        Check.check (o.(0).pc = ibase) "%s: %s: the first retire is at PC 0x%x (want the INIT at 0x%x)" env.tag tag
          o.(0).pc ibase);
      incr n
    done;
    Check.check (!c >= 0) "%s: %s: core 0 retired nothing within 10 cycles of the start" env.tag tag;
    !c
  in
  (* the hold cycles of core 0 from now on: [k] cycles with hold, then the cycle in which I1 retires *)
  let holds ~tag k =
    for j = 1 to k do
      let o = ic () in
      eqb (Printf.sprintf "%s: hold cycle %d of %d: hold" tag j k) o.(0).hold true
    done
  in
  let i1_retires ~tag =
    let o = ic () in
    eqb (tag ^ ": I1 retires in d+1") o.(0).retire true;
    eqb (tag ^ ": no hold in d+1") o.(0).hold false
  in
  (* after the hold end: O, P, V, TR0 are 0 (cleared with INIT_HOLD at edge d+1: isa §8.2.1 L6994, §8.11.3 L7717;
     V2 fix round 1) *)
  let ops_cleared ~tag =
    List.iter
      (fun f ->
        eq (Printf.sprintf "%s: %s after cycle %d (the hold end clears the operands)" tag (u 0 f) (env.cyc - 1))
          (oa env (u 0 f)) 0)
      [ "mi_init_o"; "mi_init_p"; "mi_init_v"; "mi_init_tr0" ]
  in
  env.track_timer <- true;
  (* setup (every core HALTED after chip reset): NCO_PER = 4.0, H = 7.0 on core 0 (h' = 4.0, ACC(d+1) = 0) *)
  iop 0 (Wcfg (0x02, 0x0400));
  iop 0 (Wcfg (0x04, 0x0700));
  (* S0: INIT in DRIVE is a 1-cycle no-op (isa §8.11.3): no hold, TOUT and T unchanged *)
  iop 0 (Wr (2, 5));
  let _c = start ~tag:"DRIVE" [ init_w ~o:true ~p:true ~v:1 (); ldi_x 0x01; park ] in
  let o = ic () in
  eqb "DRIVE: I1 retires in c+1" o.(0).retire true;
  eqb "DRIVE: no hold in c+1" o.(0).hold false;
  reg 0 "mi_init_hold" 0;
  reg 0 "tmr_t" 0;
  reg 0 "tmr_tout" 0;
  iop 0 Stop;
  (* the switch to SHADOW while HALTED: core 0 only, then core 1 (isa §8.2.2) *)
  reg 0 "run" 0;
  iop 0 (Mode true);
  reg 0 "mi_mode" 1;
  reg 1 "mi_mode" 0;
  reg 2 "mi_mode" 0;
  iop 1 (Mode true);
  reg 1 "mi_mode" 1;
  (* core 1 in SHADOW has no INIT: a 1-cycle no-op (isa §8.2.3) *)
  List.iteri (fun k w -> env.mem.(1).(base.(1) + k) <- w) [ init_w ~p:true ~v:1 (); ldi_x 0x11; park ];
  iop 1 (Wr (3, base.(1)));
  iop 1 Start;
  let r1 = ref [] in
  for k = 1 to 5 do
    let o = ic () in
    if o.(1).retire then r1 := k :: !r1;
    eqb "core 1: no hold" o.(1).hold false
  done;
  Check.check (List.rev !r1 = [ 2; 3 ]) "%s: core 1 (SHADOW, no INIT): retires after START in [%s] (want [2; 3])" env.tag
    (String.concat "; " (List.map string_of_int (List.rev !r1)));
  reg 1 "x" 0x11;
  (* S3: INIT vp0, LOW, TR with TR = 5, clock units (k_T = 0): T(c+1) = 5 and PS(c+1) = 0, the timeout expires in
     c + 5 (isa §8.11.3: c + TR·2^k_T), d = c + 5 writes neither T nor PS, TOUT(d+1) = 1, no anchor; a host TR write
     during the hold leaves TR0 *)
  idle 1;
  ignore (ic ~v:0b0001 () : cobs array);
  ignore (ic () : cobs array);
  let tag = "S3 timeout TR = 5" in
  let c = start ~tag [ init_w ~o:true ~p:false ~v:0 (); ldi_x 0x33; park ] in
  ignore c;
  reg 0 "tmr_t" 5;
  reg 0 "tmr_ps" 0;
  reg 0 "mi_init_hold" 1;
  reg 0 "mi_init_o" 1;
  reg 0 "mi_init_tr0" 0;
  List.iter
    (fun (j, t_after) ->
      let o = if j = 2 then ic ~op:(0, Wr (2, 0)) () else ic () in
      eqb (Printf.sprintf "%s: hold in c+%d" tag j) o.(0).hold true;
      eqb (Printf.sprintf "%s: no retire in c+%d" tag j) o.(0).retire false;
      reg 0 "tmr_t" t_after)
    [ 1, 4; 2, 3; 3, 2; 4, 1; 5, 1 ];
  reg 0 "mi_init_hold" 0;
  reg 0 "tmr_tout" 1;
  ops_cleared ~tag (* V2 fix round 1: was "mi_init_o 1, the operands are kept after the hold" (E2 reading, withdrawn) *);
  i1_retires ~tag;
  iop 0 Stop;
  (* S5: edge and timeout in the same cycle: INIT vp2, HIGH, TR with TR = 3: d = c + 3 by both; the edge wins
     (TOUT <- 0, anchor: ACC(d+1) = p - h' = 0) *)
  iop 0 (Wr (2, 3));
  let tag = "S5 edge and timeout in one cycle" in
  let _c = start ~tag [ init_w ~o:true ~p:true ~v:2 (); ldi_x 0x55; park ] in
  holds ~tag 2;
  reg 0 "mi_init_o" 1;
  reg 0 "mi_init_p" 1;
  reg 0 "mi_init_v" 2;
  let o = ic ~v:(s0.vis lor 0b0100) () in
  eqb (tag ^ ": hold in d") o.(0).hold true;
  reg 0 "mi_init_hold" 0;
  ops_cleared ~tag;
  reg 0 "tmr_tout" 0;
  reg 0 "tmr_t" 1;
  reg 0 "nco_acc" 0;
  reg 0 "nco_tickp" 0;
  i1_retires ~tag;
  iop 0 Stop;
  (* S4: TR = 0 with o = 1: TR0 = 1, the hold ends in c+1 (one hold cycle), T and PS unchanged, TOUT <- 1 *)
  iop 0 (Wr (2, 0));
  let tag = "S4 TR = 0" in
  let _c = start ~tag [ init_w ~o:true ~p:false ~v:0 (); ldi_x 0x44; park ] in
  reg 0 "mi_init_tr0" 1;
  reg 0 "mi_init_o" 1;
  reg 0 "tmr_t" 1;
  holds ~tag 1;
  reg 0 "mi_init_hold" 0;
  reg 0 "tmr_tout" 1;
  reg 0 "tmr_t" 1;
  ops_cleared ~tag;
  i1_retires ~tag;
  iop 0 Stop;
  (* S2: INIT vp1, HIGH (o = 0): a held HIGH level, an edge on vp0 and an edge to LOW on vp1 do not end the hold; the
     edge to HIGH in d does: ACC(d+1) = p - h' = 0, TICKP(d+1) = 0, TOUT unchanged; I1 issues in d+1 *)
  idle 1;
  ignore (ic ~v:0b0010 () : cobs array);
  idle 1;
  let tag = "S2 peer edge" in
  let _c = start ~tag [ init_w ~p:true ~v:1 (); ldi_x 0x22; park ] in
  reg 0 "mi_init_p" 1;
  reg 0 "mi_init_v" 1;
  (* c+1: vp0 rises, vp1 held HIGH; c+2: vp1 falls (an edge to LOW); c+3: LOW; d = c+4: vp1 rises *)
  List.iteri
    (fun j v ->
      let o = ic ~v () in
      eqb (Printf.sprintf "%s: hold in c+%d" tag (j + 1)) o.(0).hold true)
    [ 0b0011; 0b0001; 0b0001 ];
  let o = ic ~v:0b0011 () in
  eqb (tag ^ ": hold in d") o.(0).hold true;
  eqb (tag ^ ": TICKP(d) pending (setup)") (ob env (u 0 "nco_tickp") = 1) true;
  reg 0 "mi_init_hold" 0;
  reg 0 "nco_acc" 0;
  reg 0 "nco_tickp" 0;
  reg 0 "tmr_tout" 1;
  ops_cleared ~tag;
  i1_retires ~tag;
  ops_cleared ~tag (* V2 fix round 1: was "mi_init_p 1, mi_init_v 1" after I1 (E2 reading, withdrawn) *);
  reg 0 "x" 0x22;
  iop 0 Stop;
  (* S6: tick units (T_SRC = 1), TR = 2: T counts delivered ticks; the timeout expires in x + 1, x the cycle of the
     2nd delivered tick after c (isa §8.11.3) *)
  iop 0 (Wcfg (0x01, 0x10));
  iop 0 (Wr (2, 2));
  ignore (ic ~v:0b1000 () : cobs array);
  let tag = "S6 tick units TR = 2" in
  let c = start ~tag [ init_w ~o:true ~p:false ~v:3 (); ldi_x 0x66; park ] in
  reg 0 "tmr_t" 2;
  reg 0 "mi_init_o" 1;
  reg 0 "mi_init_v" 3;
  let ticks = ref []
  and fin = ref (-1)
  and k = ref 0 in
  while !fin < 0 && !k < 40 do
    incr k;
    let o = ic () in
    if ob env (u 0 "nco_tick_d") = 1 then ticks := (env.cyc - 1) :: !ticks;
    if not o.(0).hold then fin := env.cyc - 1
  done;
  (match List.rev !ticks with
   | _ :: x :: _ -> eq (tag ^ ": first cycle without hold = x + 2 (d = x + 1)") !fin (x + 2)
   | l -> Check.check false "%s: %s: fewer than 2 delivered ticks after c = %d: [%s]" env.tag tag c
            (String.concat "; " (List.map string_of_int l)));
  reg 0 "tmr_tout" 1;
  reg 0 "tmr_t" 0;
  ops_cleared ~tag;
  iop 0 Stop;
  iop 0 (Wcfg (0x01, 0));
  (* S7: STOP during the hold (o = 0): an edge while HALTED does not end it (frozen); after START the hold logic runs
     in the refetch cycle, so an edge there ends it (d = refetch) and I1 issues in d+1 *)
  idle 1;
  ignore (ic ~v:0b0000 () : cobs array);
  let tag = "S7 STOP, edge in the refetch cycle" in
  let _c = start ~tag [ init_w ~p:true ~v:1 (); ldi_x 0x77; park ] in
  holds ~tag 1;
  ignore (ic ~op:(0, Stop) () : cobs array);
  let o = ic ~v:0b0010 () in
  eqb (tag ^ ": halted") o.(0).halted true;
  idle 1;
  ignore (ic ~v:0b0000 () : cobs array);
  reg 0 "mi_init_hold" 1;
  reg 0 "mi_init_p" 1;
  ignore (ic ~op:(0, Start) () : cobs array);
  let o = ic ~v:0b0010 () in
  eqb (tag ^ ": refetch cycle (no hold class)") o.(0).hold false;
  eqb (tag ^ ": refetch cycle not halted") o.(0).halted false;
  reg 0 "mi_init_hold" 0;
  reg 0 "nco_acc" 0;
  ops_cleared ~tag;
  i1_retires ~tag;
  iop 0 Stop;
  (* S7b: TR = 6 in clock units with a halt: T counts in c+1, c+2 (the STOP cycle), is frozen while HALTED, counts in
     the refetch cycle and after it; the timeout expires in the 6th running cycle after c *)
  iop 0 (Wr (2, 6));
  ignore (ic ~v:0b0000 () : cobs array);
  let tag = "S7b timeout across a halt" in
  let _c = start ~tag [ init_w ~o:true ~p:true ~v:1 (); ldi_x 0x78; park ] in
  ignore (ic () : cobs array);
  reg 0 "tmr_t" 5;
  ignore (ic ~op:(0, Stop) () : cobs array);
  reg 0 "tmr_t" 4;
  idle 3;
  reg 0 "tmr_t" 4;
  ignore (ic ~op:(0, Start) () : cobs array);
  reg 0 "tmr_t" 4;
  ignore (ic () : cobs array);
  reg 0 "tmr_t" 3 (* the refetch cycle counts *);
  reg 0 "mi_init_o" 1;
  reg 0 "mi_init_p" 1;
  reg 0 "mi_init_v" 1;
  holds ~tag 3;
  reg 0 "mi_init_hold" 0;
  reg 0 "tmr_t" 1;
  reg 0 "tmr_tout" 1;
  ops_cleared ~tag;
  i1_retires ~tag;
  iop 0 Stop;
  (* S8: the peer edge in a cycle with a STOP OP: INIT's effects still happen at d+1 (INIT_HOLD 0, TOUT 0, the anchor);
     after START I1 is refetched without hold *)
  iop 0 (Wr (2, 9));
  let tag = "S8 edge in a STOP cycle" in
  let _c = start ~tag [ init_w ~o:true ~p:true ~v:1 (); ldi_x 0x88; park ] in
  holds ~tag 1;
  reg 0 "mi_init_o" 1;
  reg 0 "mi_init_p" 1;
  reg 0 "mi_init_v" 1;
  let o = ic ~op:(0, Stop) ~v:0b0010 () in
  eqb (tag ^ ": hold in d") o.(0).hold true;
  reg 0 "mi_init_hold" 0;
  reg 0 "tmr_tout" 0;
  reg 0 "nco_acc" 0;
  reg 0 "run" 0;
  ops_cleared ~tag (* an end-of-hold effect at d+1 although the core halts there (isa §8.11.3 L7744-7748) *);
  idle 2;
  ignore (ic ~op:(0, Start) () : cobs array);
  let o = ic () in
  eqb (tag ^ ": refetch") o.(0).hold false;
  i1_retires ~tag;
  reg 0 "x" 0x88;
  iop 0 Stop;
  (* S9: INIT executed by STEP with TR = 0: the core halts at c+1 with INIT_HOLD = 1; after START the hold ends in
     the refetch cycle (TR0), TOUT <- 1, I1 issues in the next cycle *)
  iop 0 (Wr (2, 0));
  ignore (ic ~v:0b0000 () : cobs array);
  let tag = "S9 INIT by STEP" in
  let _c = start ~how:Step ~tag [ init_w ~o:true ~p:true ~v:1 (); ldi_x 0x99; park ] in
  idle 2;
  reg 0 "run" 0;
  reg 0 "mi_init_hold" 1;
  reg 0 "mi_init_tr0" 1;
  reg 0 "tmr_tout" 0;
  ignore (ic ~op:(0, Start) () : cobs array);
  let o = ic () in
  eqb (tag ^ ": refetch") o.(0).hold false;
  reg 0 "mi_init_hold" 0;
  reg 0 "tmr_tout" 1;
  ops_cleared ~tag;
  i1_retires ~tag;
  iop 0 Stop;
  (* S11: a switch-MODE OP during a hold (core HALTED) clears INIT_HOLD and the operands; I1 then issues after the
     refetch without hold *)
  iop 0 (Wr (2, 9));
  let tag = "S11 MODE switch during the hold" in
  let _c = start ~tag [ init_w ~o:true ~p:true ~v:1 (); ldi_x 0xBB; park ] in
  holds ~tag 1;
  ignore (ic ~op:(0, Stop) () : cobs array);
  iop 0 (Mode true);
  reg 0 "mi_init_hold" 0;
  reg 0 "mi_init_o" 0;
  reg 0 "mi_init_p" 0;
  reg 0 "mi_init_v" 0;
  reg 0 "mi_mode" 1;
  ignore (ic ~op:(0, Start) () : cobs array);
  ignore (ic () : cobs array);
  i1_retires ~tag;
  iop 0 Stop;
  (* S10: a per-core RESET during the hold clears INIT_HOLD, the operands, T, PS and TOUT; MODE is kept *)
  iop 0 (Wr (2, 9));
  let tag = "S10 RESET during the hold" in
  let _c = start ~tag [ init_w ~o:true ~p:true ~v:1 (); ldi_x 0xAA; park ] in
  holds ~tag 2;
  reg 0 "tmr_t" 7;
  ignore (ic ~op:(0, Reset) () : cobs array);
  List.iter (fun f -> reg 0 f 0) [ "mi_init_hold"; "mi_init_o"; "mi_init_p"; "mi_init_v"; "tmr_t"; "tmr_ps"; "tmr_tout"; "run" ];
  reg 0 "mi_mode" 1;
  (* back to DRIVE *)
  iop 0 (Mode false);
  reg 0 "mi_mode" 0;
  idle 3
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group follow (W4-E step E2; section 15.12.6): the FOLLOW_RTL 1 circuit                            *)

let group_follow env =
  let eq what got want =
    Check.check (got = want) "%s: cycle %d: %s = %d = 0x%x (want %d = 0x%x)" env.tag env.cyc what got got want want
  in
  let reg n f want = eq (Printf.sprintf "%s after cycle %d" (u n f) (env.cyc - 1)) (oa env (u n f)) want in
  let acc0 () =
    let a = oa env (u 0 "nco_acc") in
    if a >= 1 lsl 24 then a - (1 lsl 25) else a
  in
  (* the default build has no hook ports (FOLLOW_RTL 0: no FOLLOW logic) *)
  let default_ports = Circuit.inputs (Cu.circuit ()) |> List.map (fun s -> List.hd (Signal.names s)) in
  Check.check
    (not (List.exists (fun n -> String.length n >= 4 && String.sub n 0 4 = "hook") default_ports))
    "%s: the FOLLOW_RTL 1 hook ports exist in the default circuit" env.tag;
  let s0 = env.st.(0) in
  (* setup (HALTED): NCO_PER 4.0, FOLLOW_EN (NCO_CTL[1]), SHADOW, the park word, START *)
  act env 0 (Wcfg (0x02, 0x0400));
  act env 0 (Wcfg (0x06, 0x0002));
  reg 0 "cfg_nco_ctl" 0x0002;
  act env 0 (Mode true);
  env.mem.(0).(0x20) <- park;
  act env 0 (Wr (3, 0x20));
  (* a FOLLOW in the refetch cycle after START: ACC = 0, ACC* = 0x100, err -2: ACC(c+1) = 0x300 (isa §8.11.4) *)
  act env 0 Start;
  reg 0 "nco_acc" 0;
  s0.accept <- true;
  s0.err <- -2;
  cyc env;
  s0.accept <- false;
  eq "ACC after FOLLOW err -2 (ACC* = 0x100)" (acc0 ()) 0x300;
  (* err sign: a late peer (err = 1) delays: from ACC(c) = v, ACC(c+1) = ACC* - 256 *)
  let follow_once ?(rephase = false) err =
    let a = acc0 () in
    let s = a + 256 in
    let acc_star = if s >= 0x400 then s - 0x400 else s in
    s0.accept <- true;
    s0.err <- err;
    s0.rephase <- rephase;
    cyc env;
    s0.accept <- false;
    s0.rephase <- false;
    acc_star
  in
  for _ = 1 to 2 do
    cyc env
  done;
  let a = acc0 () in
  Check.check (a = 0x100) "%s: setup: ACC = 0x%x before the err = 1 FOLLOW (want 0x100)" env.tag a;
  let acc_star = follow_once 1 in
  eq "ACC after FOLLOW err 1 (ACC* = 0x200)" (acc0 ()) (acc_star - 256);
  (* the Q72 reading: err = 0 with a re-phase: ACC*, no re-phase (re-phase value with CLKREC_ADV 0: 0x200) *)
  cyc env;
  let acc_star = follow_once ~rephase:true 0 in
  eq "ACC after FOLLOW err 0 with a re-phase (ACC*)" (acc0 ()) acc_star;
  Check.check (acc_star <> 0x200) "%s: setup: ACC* = the re-phase value" env.tag;
  (* NCO_CTL = 0x0001 (bit 0 only): FOLLOW_EN = 0, an ACCEPT does not correct *)
  act env 0 (Wcfg (0x06, 0x0001));
  let acc_star = follow_once (-3) in
  eq "ACC after an ACCEPT with NCO_CTL = 0x0001 (no FOLLOW)" (acc0 ()) acc_star;
  act env 0 (Wcfg (0x06, 0x0002));
  (* MODE = DRIVE: no FOLLOW *)
  act env 0 Stop;
  act env 0 (Mode false);
  reg 0 "mi_mode" 0;
  act env 0 Start;
  cyc env;
  let acc_star = follow_once (-3) in
  eq "ACC after an ACCEPT in DRIVE (no FOLLOW)" (acc0 ()) acc_star;
  (* and back in SHADOW: err = -1 advances by 256 (clamped at p - 1 = 0x3FF) *)
  act env 0 Stop;
  act env 0 (Mode true);
  act env 0 Start;
  cyc env;
  let acc_star = follow_once (-1) in
  eq "ACC after FOLLOW err -1 in SHADOW" (acc0 ()) (min (acc_star + 256) 0x3FF);
  for _ = 1 to 8 do
    cyc env
  done
;;

let nco_planted =
  [ "restart_low_only", { Cu.Variants.good with Cu.Variants.cfg = Cfg.Variant.Restart_low_only }
  ; "restart_host_only", { Cu.Variants.good with Cu.Variants.cfg = Cfg.Variant.Restart_host_only }
  ; "restart_on_change", { Cu.Variants.good with Cu.Variants.cfg = Cfg.Variant.Restart_on_change }
  ]
  @ List.map (fun (name, x) -> name, { Cu.Variants.good with Cu.Variants.nco = x }) Nco.Variant.planted
;;

(* W4-E step E2 (section 15.12.6) *)
let init_planted =
  List.map (fun (name, x) -> name, { Cu.Variants.good with Cu.Variants.mi = x }) Protoemu_rtl.Mode_init.Variant.planted
  @ [ "init_uses_h", { Cu.Variants.good with Cu.Variants.nco = Nco.Variant.Init_uses_h }
    ; "init_keeps_tickp", { Cu.Variants.good with Cu.Variants.nco = Nco.Variant.Init_keeps_tickp }
    ]
;;

let follow_planted =
  [ "follow_ignores_en", { Cu.Variants.good with Cu.Variants.nco = Nco.Variant.Follow_ignores_en }
  ; "follow_ignores_mode", { Cu.Variants.good with Cu.Variants.nco = Nco.Variant.Follow_ignores_mode }
  ; "follow_err_sign", { Cu.Variants.good with Cu.Variants.nco = Nco.Variant.Follow_err_sign }
  ]
;;

let usage () =
  Printf.eprintf
    "usage: %s run|boundary|nco|init|follow [good|VARIANT]\n  VARIANT (run): %s\n  VARIANT (nco): %s\n  VARIANT (init): %s\n  VARIANT (follow): %s\n"
    Sys.argv.(0)
    (String.concat " " (List.map fst Cu.Wiring.planted))
    (String.concat " " (List.map fst nco_planted))
    (String.concat " " (List.map fst init_planted))
    (String.concat " " (List.map fst follow_planted));
  exit 2
;;

let () =
  let group, vname =
    match Sys.argv with
    | [| _; g |] -> g, "good"
    | [| _; g; v |] -> g, v
    | _ -> usage ()
  in
  let v =
    if vname = "good"
    then Cu.Variants.good
    else (
      match List.assoc_opt vname Cu.Wiring.planted, List.assoc_opt vname nco_planted with
      | Some w, _ when group = "run" -> { Cu.Variants.good with Cu.Variants.wiring = w }
      | _, Some x when group = "nco" -> x
      | _ ->
        (match group, List.assoc_opt vname init_planted, List.assoc_opt vname follow_planted with
         | "init", Some x, _ -> x
         | "follow", _, Some x -> x
         | _ -> usage ()))
  in
  Check.start (Printf.sprintf "coreunits/%s/%s" group vname);
  (match group with
   | "run" ->
     List.iter
       (fun seed ->
         let env = make_env v ~seed ~tag:(Printf.sprintf "run seed %d" seed) in
         group_run env;
         Check.covered (Printf.sprintf "run seed %d cycles" seed) env.cyc)
       [ 1; 2 ]
   | "boundary" -> group_boundary ()
   | "nco" ->
     List.iter
       (fun seed ->
         let env =
           make_env ~programs:nco_programs ~prog_base:nbase v ~seed ~tag:(Printf.sprintf "nco seed %d" seed)
         in
         group_nco env;
         Check.covered (Printf.sprintf "nco seed %d cycles" seed) env.cyc)
       [ 1; 2 ]
   | "init" ->
     List.iter
       (fun seed ->
         let env = make_env ~programs:[] v ~seed ~tag:(Printf.sprintf "init seed %d" seed) in
         group_init env;
         Check.covered (Printf.sprintf "init seed %d cycles" seed) env.cyc)
       [ 1; 2 ]
   | "follow" ->
     let params = { Protoemu_rtl.Params.w4_w5 with Protoemu_rtl.Params.follow_rtl = true } in
     List.iter
       (fun seed ->
         let env = make_env ~programs:[] ~params v ~seed ~tag:(Printf.sprintf "follow seed %d" seed) in
         group_follow env;
         Check.covered (Printf.sprintf "follow seed %d cycles" seed) env.cyc)
       [ 1; 2 ]
   | _ -> usage ());
  Check.finish ()
;;
