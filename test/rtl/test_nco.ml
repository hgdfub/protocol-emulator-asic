(* W4-E step E1: V1 Cyclesim test of the NCO block hw/rtl/nco.ml (hw/README.md section 15.11.4), written from the
   contract of section 15.11 and docs/specs/isa.md at tag s13-w4a (line numbers of that tag): §7.2 L6229-6252, §7.3.1
   L6256-6276, §7.3.2 L6278-6311, §7.3.3 L6313-6334, §7.3.4 L6336-6347, §7.4.1 L6367-6402, §7.5 L6440-6621, §7.6
   L6623-6642, §7.7 L6644-6665, §6.11 L5178-5277, Timing contract §3.8.1-3.8.2 L1981-2014; rd RD-10, RD-11, RD-13,
   RD-30, RD-89; W4 plan 定4.

   The circuit is Nco.create alone (index 0), every input a port. Two kinds of expected values:
   - closed forms and literal values of the isa text (groups schedule, phase, tickp, rephase): the tick schedule
     x_k = d + ⌈(h_e + k·p)/256⌉ of §7.3.2 (h_e = p after a restart, max(H, 0x100) after an anchor), the count
     ⌊256·n/p⌋, the m5 table of §3.8.2, the re-phase value min(⌊p/2⌋ + 256·CLKREC_ADV, p − 256) of §6.11 and the
     next tick d + ⌈(p − ACC(d+1))/256⌉;
   - a per-cycle transcription of §7.3.1 and §7.4.1 (case 4 under MODE) compared in every cycle of every group with
     tick, tick_u, tick_d, tickp and acc (group random: biased random inputs).
   Stimuli keep the core's invariants: NCO_PER changes only in the cycle after a restart (the write cycle), a retire
   only in a running cycle, a WAIT m = 00 retires only when met, and met of a WAIT on TICK is TICKP XOR i.

   W4-E step E2 (hw/README.md sections 15.12.3, 15.12.6; isa §7.5.6 L6574-6600, §8.11.3 L7682-7781, §8.11.4
   L7782-7804, §7.5.8 L6608-6622): the reference gains the INIT anchor (init_anchor, offset h' = max((H - 0x300) mod
   2^24, 0x100)) and the FOLLOW row (follow = FOLLOW_EN & MODE & ACCEPT when the circuit is built with FOLLOW_RTL 1:
   ACC(c+1) = min(max(ACC* - 256 err, min(ACC*, 0)), max(ACC*, p - 1)); FOLLOW beats a re-phase, err = 0 included).
   group init (default build): literal ACC(d+1) and tick schedules after INIT anchors, priorities, and the default
   build reads no FOLLOW input; group follow (FOLLOW_RTL 1 build, index 0): literal corrections, clamps, err sign and
   width, priorities, gates; both end with random cycles (2 seeds) against the per-cycle reference. init_anchor is
   driven only in running cycles (the input contract of section 15.12.3).

   usage: test_nco.exe GROUP MODE [good|VARIANT]
     GROUP   = schedule phase tickp rephase random init follow
     MODE    = suppress | frozen: the case-4 rule of the reference and the clkrec_tick of the circuit
     VARIANT = a planted defect of Nco.Variant.planted, or other_mode (the circuit built with the other
               clkrec_tick): must FAIL *)

open Hardcaml
module Nco = Protoemu_rtl.Nco
module Params = Protoemu_rtl.Params

type mode =
  | Suppress
  | Frozen

let b2i b = if b then 1 else 0
let bit v k = (v lsr k) land 1 = 1
let cdiv a b = (a + b - 1) / b

(* every "until" loop of the directed groups stops after this many cycles and fails there: on a bad NCO (the stub of
   the red run never ticks) a loop that waits for a tick would not end (docs/plans/w4-e/MAIN-NOTE-2026-11-21.txt) *)
let loop_limit = 1000

(* ------------------------------------------------------------------------------------------------ *)
(* words (literal bit positions of isa §4: WAIT 01iccccc0mmaoooo, INBC 01iccccc100essss, OUTB 110001000vvessss,
   INB 110001010vvessss); conditions: 0 TICK, 5 ALWAYS, 9 P0 (isa §5.4) *)

let wait ?(inv = false) ?(m = 0) ?(a = false) c = 0x4000 lor (b2i inv lsl 13) lor (c lsl 8) lor (m lsl 5) lor (b2i a lsl 4)
let anchor_w = 0x4510 (* ANCHOR = WAIT ALWAYS, ANC (isa §7.5.1) *)
let outb ?(vv = 0) ?(e = 0) ?(s = 0) () = 0xC400 lor (vv lsl 5) lor (e lsl 4) lor s
let inb ?(vv = 0) ?(e = 0) ?(s = 0) () = 0xC500 lor (vv lsl 5) lor (e lsl 4) lor s
let inbc ?(inv = false) ?(e = 0) ?(s = 0) c = 0x4080 lor (b2i inv lsl 13) lor (c lsl 8) lor (e lsl 4) lor s
let nop = 0x2500 (* JMP NEVER *)
let ldi = 0x8123 (* LDI X, #0x123 *)
let pullpush = 0xC680 (* PUSH X *)
let setv = 0xC811 (* SETV m = 1, v = 1 *)
let evts = 0xCC01
let c_tick = 0
let c_always = 5
let c_p0 = 9

(* the word classes of the reference (fixed bits of the Encoding rows) *)
let is_wait w = w land 0xC080 = 0x4000
let is_outb w = w land 0xFF80 = 0xC400
let is_inb w = w land 0xFF80 = 0xC500
let is_inbc w = w land 0xC0E0 = 0x4080
let wait_m w = (w lsr 5) land 3
let wait_c w = (w lsr 8) land 0x1F

(* ------------------------------------------------------------------------------------------------ *)
(* inputs, reference                                                                                 *)

type inp =
  { mutable op_reset : bool
  ; mutable halted : bool
  ; mutable retire : bool
  ; mutable dout : int
  ; mutable met : bool
  ; mutable restart : bool
  ; mutable per : int
  ; mutable h : int
  ; mutable adv : int
  ; mutable rephase : bool
  ; mutable eo : bool
  ; mutable init_anchor : bool (* W4-E step E2 *)
  ; mutable follow_en : bool
  ; mutable mode : bool (* MODE = SHADOW *)
  ; mutable accept : bool
  ; mutable err : int (* -256 .. 255 *)
  }

type out =
  { tick : bool
  ; tick_u : bool
  ; tick_d : bool
  ; tickp : bool (* TICKP(c) *)
  ; acc : int (* ACC(c), signed *)
  }

type rst =
  { mutable racc : int
  ; mutable rtickp : bool
  }

(* W4-E step E2: the INIT anchor offset h' = max((H - 0x000300) mod 2^24, 0x000100) (isa §7.5.6, §8.11.3) and the
   FOLLOW value min(max(ACC* - 256 err, min(ACC*, 0)), max(ACC*, p - 1)) (isa §8.11.4) *)
let h_init h = max ((h - 0x300) land 0xFFFFFF) 0x100
let follow_value ~p ~acc_star ~err = min (max (acc_star - (256 * err)) (min acc_star 0)) (max acc_star (p - 1))

type info =
  { cons : bool
  ; anchor : bool
  ; rph : bool
  ; t5 : bool
  ; follow : bool
  ; clamp_lo : bool (* the FOLLOW value was clamped up to min(ACC*, 0) *)
  ; clamp_hi : bool (* ... down to max(ACC*, p - 1) *)
  }

(* §7.3.1, §7.4.1, §6.11 case 4 (and since E2 §7.5.6, §8.11.4): the outputs of cycle c and the state of c+1 *)
let ref_step mode ~follow_built (r : rst) (i : inp) =
  let p = max i.per 0x100
  and h = max i.h 0x100 in
  let running = not i.halted in
  let w = i.dout in
  let wait_anchor = i.retire && is_wait w && bit w 4 && i.met in
  let anchor = wait_anchor || i.init_anchor in
  let ha = if i.init_anchor then h_init i.h else h in
  let follow = follow_built && i.follow_en && i.mode && i.accept in
  let cons =
    i.retire && ((is_wait w && wait_c w = 0 && (not (bit w 13)) && i.met) || is_outb w || is_inb w || is_inbc w)
  in
  let s = r.racc + 256 in
  let t5 = s >= p in
  let acc_star = if t5 then s - p else s in
  let rph = i.rephase && running && (not i.restart) && (not anchor) && not follow in
  let tick_u = running && (not i.restart) && (not anchor) && t5 in
  let tick =
    match mode with
    | Suppress -> tick_u && not rph
    | Frozen -> tick_u
  in
  let tick_d = tick && not i.eo in
  let o = { tick; tick_u; tick_d; tickp = r.rtickp; acc = r.racc } in
  let fv = follow_value ~p ~acc_star ~err:i.err in
  let acc' =
    if i.op_reset || i.restart
    then 0
    else if not running
    then r.racc
    else if anchor
    then p - ha
    else if follow
    then fv
    else if rph
    then min ((p / 2) + (256 * i.adv)) (p - 256)
    else acc_star
  in
  let tickp' =
    if i.op_reset || i.restart || anchor
    then false
    else if not running
    then r.rtickp
    else tick_d || (r.rtickp && not cons)
  in
  r.racc <- acc';
  r.rtickp <- tickp';
  let cand = acc_star - (256 * i.err) in
  ( o
  , { cons
    ; anchor
    ; rph
    ; t5
    ; follow
    ; clamp_lo = follow && cand < min acc_star 0
    ; clamp_hi = follow && cand > max acc_star (p - 1)
    } )
;;

(* ------------------------------------------------------------------------------------------------ *)
(* the simulation                                                                                    *)

type env =
  { sim : Cyclesim.t_port_list
  ; ports : (string, Bits.t ref) Hashtbl.t
  ; missing : (string, unit) Hashtbl.t
  ; i : inp
  ; r : rst
  ; mode : mode
  ; follow_built : bool (* the circuit is built with FOLLOW_RTL 1 (group follow) *)
  ; mutable cyc : int
  ; tag : string
  ; cover : (string, int) Hashtbl.t
  }

let circuit ~variant ~cmode ~follow =
  let params =
    { Params.w4_w5 with
      Params.follow_rtl = follow
    ; clkrec_tick =
        (match cmode with
         | Suppress -> Params.Clkrec_tick.Suppress
         | Frozen -> Params.Clkrec_tick.Frozen)
    }
  in
  let scope = Scope.create ~flatten_design:true () in
  let i = Nco.I.map2 Nco.I.port_names Nco.I.port_widths ~f:Signal.input in
  let o = Nco.create ~variant ~params ~index:0 scope i in
  Circuit.create_exn ~name:"nco_test" (Nco.O.to_list (Nco.O.map2 Nco.O.port_names o ~f:Signal.output))
;;

let inp_zero () =
  { op_reset = false
  ; halted = false
  ; retire = false
  ; dout = nop
  ; met = false
  ; restart = false
  ; per = 0
  ; h = 0
  ; adv = 0
  ; rephase = false
  ; eo = false
  ; init_anchor = false
  ; follow_en = false
  ; mode = false
  ; accept = false
  ; err = 0
  }
;;

let set env name w v =
  match Hashtbl.find_opt env.ports name with
  | Some r -> r := Bits.of_int ~width:w (v land ((1 lsl w) - 1))
  | None -> Hashtbl.replace env.missing name ()
;;

let ob env name = Bits.to_int !(Cyclesim.out_port ~clock_edge:Before env.sim name)
let signed25 v = if v >= 1 lsl 24 then v - (1 lsl 25) else v
let cover env name = Hashtbl.replace env.cover name (1 + Option.value ~default:0 (Hashtbl.find_opt env.cover name))

let drive env =
  let i = env.i in
  let pb n b = set env n 1 (b2i b) in
  pb "op_reset" i.op_reset;
  pb "halted" i.halted;
  pb "retire" i.retire;
  set env "dout" 16 i.dout;
  pb "met" i.met;
  pb "nco_restart" i.restart;
  set env "nco_per" 24 i.per;
  set env "nco_h" 24 i.h;
  set env "clkrec_adv" 4 i.adv;
  pb "rephase" i.rephase;
  pb "engine_owned" i.eo;
  pb "init_anchor" i.init_anchor;
  (* the FOLLOW inputs exist only in the FOLLOW_RTL 1 build (setting them elsewhere would list them as missing) *)
  if env.follow_built
  then (
    pb "follow_en" i.follow_en;
    pb "mode" i.mode;
    pb "accept" i.accept;
    set env "accept_err" 9 i.err)
;;

(* one cycle with the inputs in env.i: the RTL's outputs before the edge, compared with the reference *)
let step env =
  drive env;
  Cyclesim.cycle env.sim;
  let got =
    { tick = ob env "tick" = 1
    ; tick_u = ob env "tick_u" = 1
    ; tick_d = ob env "tick_d" = 1
    ; tickp = ob env "tickp" = 1
    ; acc = signed25 (ob env "acc")
    }
  in
  let want, { cons; anchor; rph; t5; follow; clamp_lo; clamp_hi } =
    ref_step env.mode ~follow_built:env.follow_built env.r env.i
  in
  let c = env.cyc in
  let eqb what g w = Check.check (g = w) "%s: cycle %d: %s = %b (want %b)" env.tag c what g w in
  eqb "tick" got.tick want.tick;
  eqb "tick_u" got.tick_u want.tick_u;
  eqb "tick_d" got.tick_d want.tick_d;
  eqb "tickp" got.tickp want.tickp;
  Check.check (got.acc = want.acc) "%s: cycle %d: acc = %d = 0x%x (want %d = 0x%x)" env.tag c got.acc
    (got.acc land 0x1FFFFFF) want.acc (want.acc land 0x1FFFFFF);
  if anchor then cover env "anchor";
  if env.i.restart then cover env "restart";
  if env.i.restart && env.i.halted then cover env "restart while halted";
  if rph && t5 then cover env "re-phase on a case-5 tick";
  if env.i.rephase && not rph then cover env "re-phase without effect";
  if cons && want.tickp then cover env "consumption of a pending tick";
  if cons && want.tick_d then cover env "consumption with a same-cycle tick (m5)";
  if want.tick && env.i.eo then cover env "engine-owned tick";
  if env.i.halted then cover env "halted cycle";
  if env.i.op_reset then cover env "per-core reset";
  if want.acc < 0 then cover env "negative ACC";
  if (not env.i.halted) && want.acc + 256 >= 1 lsl 24 then cover env "carry of ACC + 256 (s >= 2^24)";
  if env.i.init_anchor then cover env "INIT anchor";
  if env.i.init_anchor && env.i.h < 0x300 then cover env "INIT anchor with a wrapped h'";
  if env.i.init_anchor && env.i.h >= 0x300 && env.i.h < 0x400 then cover env "INIT anchor with a clamped h'";
  if follow then cover env "FOLLOW";
  if follow && env.i.rephase && not env.i.halted then cover env "FOLLOW beats a re-phase";
  if follow && t5 && not anchor then cover env "FOLLOW in a case-5 tick cycle";
  if follow && env.i.err = 0 then cover env "FOLLOW with err = 0";
  if follow && env.i.err < 0 then cover env "FOLLOW with err < 0";
  if clamp_lo then cover env "FOLLOW clamped at min(ACC*, 0)";
  if clamp_hi then cover env "FOLLOW clamped at max(ACC*, p - 1)";
  if env.i.accept && not follow then cover env "ACCEPT without FOLLOW";
  env.cyc <- env.cyc + 1;
  got
;;

let follow_inputs = [ "follow_en"; "mode"; "accept"; "accept_err" ]

let make_env ?(follow = false) ~variant ~cmode ~mode ~tag () =
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all (circuit ~variant ~cmode ~follow) in
  let env =
    { sim
    ; ports = Hashtbl.of_seq (List.to_seq (Cyclesim.in_ports sim))
    ; missing = Hashtbl.create 4
    ; i = inp_zero ()
    ; r = { racc = 0; rtickp = false }
    ; mode
    ; follow_built = follow
    ; cyc = 0
    ; tag
    ; cover = Hashtbl.create 16
    }
  in
  let all =
    [ "rst_sync_n"; "op_reset"; "halted"; "retire"; "dout"; "met"; "nco_restart"; "nco_per"; "nco_h"; "clkrec_adv"
    ; "rephase"; "engine_owned"; "init_anchor"
    ]
    @ (if follow then follow_inputs else [])
  in
  (* W4-E step E2: the default build (FOLLOW_RTL 0) has no FOLLOW logic, so it reads no FOLLOW input *)
  if not follow
  then
    List.iter
      (fun n -> Check.check (not (Hashtbl.mem env.ports n)) "%s: the FOLLOW_RTL 0 build reads the FOLLOW input %s" tag n)
      follow_inputs;
  List.iter (fun n -> if not (Hashtbl.mem env.ports n) then Hashtbl.replace env.missing n ()) all;
  (* chip reset (R+C): rst_sync_n low over Cyclesim.reset and two cycles *)
  set env "rst_sync_n" 1 0;
  drive env;
  Cyclesim.reset sim;
  Cyclesim.cycle sim;
  Cyclesim.cycle sim;
  set env "rst_sync_n" 1 1;
  let missing = List.sort compare (List.of_seq (Hashtbl.to_seq_keys env.missing)) in
  if missing <> [] then Printf.printf "   note: inputs not read by this variant: %s\n%!" (String.concat " " missing);
  if variant = Nco.Variant.Good
  then Check.check (missing = []) "%s: inputs missing from the good circuit: %s" tag (String.concat " " missing);
  env
;;

(* drive one cycle with the inputs reset to "running, nothing" plus [f] applied, return the outputs *)
let idle env =
  let i = env.i in
  i.op_reset <- false;
  i.retire <- false;
  i.dout <- nop;
  i.met <- false;
  i.restart <- false;
  i.rephase <- false;
  i.init_anchor <- false;
  i.accept <- false;
  i.err <- 0
;;

let cyc ?(f = fun _ -> ()) env =
  idle env;
  f env.i;
  step env
;;

(* a restart in this cycle with the new period from the next one (the write cycle of isa §7.6) *)
let restart_cycle env ~per =
  let o = cyc env ~f:(fun i -> i.restart <- true) in
  env.i.per <- per;
  o
;;

let retire_word ?(met = true) w i =
  i.retire <- true;
  i.dout <- w;
  i.met <- met
;;

(* the met value a core gives for a WAIT on TICK: TICKP(c) XOR i (Core.O.met = cond XOR D[13]) *)
let tick_met env w = env.r.rtickp <> bit w 13

let eq env what got want =
  Check.check (got = want) "%s: cycle %d: %s = %d = 0x%x (want %d = 0x%x)" env.tag env.cyc what got got want want
;;

let eqb env what got want = Check.check (got = want) "%s: cycle %d: %s = %b (want %b)" env.tag env.cyc what got want

let list_str l = String.concat " " (List.map string_of_int l)

let eq_list env what got want =
  Check.check (got = want) "%s: %s = [%s] (want [%s])" env.tag what (list_str got) (list_str want)
;;

let finish_cover env names =
  List.iter
    (fun n -> Check.covered (env.tag ^ ": " ^ n) (Option.value ~default:0 (Hashtbl.find_opt env.cover n)))
    names
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group schedule                                                                                    *)

(* run [n] cycles (running unless [halt c] for the cycle index c after the start), return the cycle offsets
   (1-based from the event cycle) with tick = 1 *)
let ticks_after ?(halt = fun _ -> false) env n =
  let l = ref [] in
  for k = 1 to n do
    let o = cyc env ~f:(fun i -> i.halted <- halt k) in
    if o.tick then l := k :: !l;
    if halt k then eqb env (Printf.sprintf "tick in halted cycle +%d" k) o.tick false
  done;
  env.i.halted <- false;
  List.rev !l
;;

(* x_k - d = ⌈(h_e + k·p)/256⌉ for every k with value <= n (§7.3.2) *)
let closed_form ~he ~p n =
  let rec go k acc =
    let x = cdiv (he + (k * p)) 256 in
    if x > n then List.rev acc else go (k + 1) (x :: acc)
  in
  go 0 []
;;

let group_schedule env =
  (* restart schedules: ticks at t + ⌈(k+1)·P⌉ (h_e = p); count ⌊256·n/p⌋ *)
  List.iter
    (fun per ->
      for _ = 1 to 5 do
        ignore (cyc env : out)
      done;
      ignore (restart_cycle env ~per : out);
      let p = max per 0x100 in
      let n = min 2000 (max 40 (3 * cdiv p 256)) in
      let got = ticks_after env n in
      eq_list env (Printf.sprintf "ticks after a restart, NCO_PER 0x%06x" per) got (closed_form ~he:p ~p n);
      eq env (Printf.sprintf "tick count in %d running cycles, NCO_PER 0x%06x" n per) (List.length got) (256 * n / p))
    [ 0; 0xFF; 0x100; 0x101; 0x180; 0x1FF; 0x300; 0x380; 0x2C00; 0x3F7F; 0x1234; 0x10000 ];
  (* anchor schedules: x_k = d + ⌈(max(H, 1.0) + k·P)⌉, tick(d) suppressed *)
  List.iter
    (fun (per, h) ->
      ignore (restart_cycle env ~per : out);
      env.i.h <- h;
      for _ = 1 to 7 do
        ignore (cyc env : out)
      done;
      let o = cyc env ~f:(retire_word anchor_w) in
      eqb env (Printf.sprintf "tick in the anchor cycle (NCO_PER 0x%x, H 0x%x)" per h) o.tick false;
      let p = max per 0x100
      and he = max h 0x100 in
      let n = min 3000 (cdiv (he + (4 * p)) 256) in
      let got = ticks_after env n in
      eq_list env (Printf.sprintf "ticks after an anchor, NCO_PER 0x%06x, H 0x%06x" per h) got (closed_form ~he ~p n))
    [ 0x400, 0x280
    ; 0x400, 0x400
    ; 0x400, 0x0
    ; 0x200, 0x0
    ; 0x200, 0xFF
    ; 0x100, 0x0
    ; 0x380, 0xB00 (* H > 3P: ACC(d+1) = p - h < 0 *)
    ; 0x300, 0x9000
    ; 0x2C00, 0x2B00
    ; 0x180, 0x100
    ; 0xFF, 0x50 (* both clamped *)
    ; 0x1000, 0xFFFFFF (* the largest H *)
    ];
  (* NCO_PER = 0xFFFFFF: adjacent ticks ⌊P⌋ = 65535 or ⌈P⌉ = 65536 running cycles apart; with H = 0xFF01 the first
     two intervals are 65535 and 65536 (x_0 = d+256, x_1 = d+65791, x_2 = d+131327) *)
  ignore (restart_cycle env ~per:0xFFFFFF : out);
  env.i.h <- 0xFF01;
  ignore (cyc env ~f:(retire_word anchor_w) : out);
  let got = ticks_after env 131400 in
  eq_list env "ticks after an anchor, NCO_PER 0xFFFFFF, H 0xFF01" got [ 256; 65791; 131327 ];
  (* and after a restart: t + 65536, t + 131072 *)
  ignore (restart_cycle env ~per:0xFFFFFF : out);
  let got = ticks_after env 131100 in
  eq_list env "ticks after a restart, NCO_PER 0xFFFFFF" got [ 65536; 131072 ];
  (* halts shift ticks by their length and lose none (§7.3.2, §7.7): P = 3.5, halted in cycles 6-15 and 30-32 *)
  ignore (restart_cycle env ~per:0x380 : out);
  let halt k = (k >= 6 && k <= 15) || (k >= 30 && k <= 32) in
  let got = ticks_after env 60 ~halt in
  let running_index =
    (* the cycle offset of the rho-th running cycle *)
    let tbl = Hashtbl.create 64 in
    let rho = ref 0 in
    for k = 1 to 60 do
      if not (halt k)
      then (
        incr rho;
        Hashtbl.replace tbl !rho k)
    done;
    tbl
  in
  let want =
    List.filter_map (fun x -> Hashtbl.find_opt running_index x) (closed_form ~he:0x380 ~p:0x380 60)
  in
  eq_list env "ticks after a restart with two halts, NCO_PER 0x380" got want
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group phase                                                                                       *)

let group_phase env =
  (* a period with TICKP pending: P = 3.0, no consumer *)
  ignore (restart_cycle env ~per:0x300 : out);
  for _ = 1 to 7 do
    ignore (cyc env : out)
  done;
  (* restart in a cycle where case 5 ticks: ACC(c) = 0x200 after the tick of the previous phase. [to_acc v]: idle
     cycles until the reference's ACC of the next cycle is v, at most [loop_limit] (reaching the limit fails) *)
  let to_acc v =
    let n = ref 0 in
    while env.r.racc <> v && !n < loop_limit do
      ignore (cyc env : out);
      incr n
    done;
    Check.check (env.r.racc = v) "%s: cycle %d: setup: ACC 0x%x not reached in %d cycles" env.tag env.cyc v loop_limit
  in
  to_acc 0x200;
  let o = cyc env ~f:(fun i -> i.restart <- true) in
  eqb env "TICKP before the restart" o.tickp true;
  eqb env "tick in the restart cycle (case 5 would tick)" o.tick false;
  eqb env "tick_u in the restart cycle" o.tick_u false;
  let o = cyc env in
  eq env "ACC after a restart" o.acc 0;
  eqb env "TICKP after a restart" o.tickp false;
  (* restart while halted (RD-11): ACC and TICKP cleared. Setup: idle until ACC <> 0 and TICKP pending (at P = 3.0
     ACC runs 0, 0x100, 0x200 and a fixed count of 5 cycles lands on 0) *)
  let n = ref 0 in
  while (env.r.racc = 0 || not env.r.rtickp) && !n < loop_limit do
    ignore (cyc env : out);
    incr n
  done;
  env.i.halted <- true;
  let o = cyc env in
  Check.check (o.acc <> 0 && o.tickp) "%s: setup: ACC %d TICKP %b before the halted restart" env.tag o.acc o.tickp;
  let o = cyc env ~f:(fun i -> i.restart <- true) in
  eqb env "tick in a halted restart cycle" o.tick false;
  let o = cyc env in
  eq env "ACC after a restart while halted" o.acc 0;
  eqb env "TICKP after a restart while halted" o.tickp false;
  env.i.halted <- false;
  (* the halt freeze (H-FREEZE minimal examples): from the first halted cycle ACC and TICKP hold *)
  for _ = 1 to 5 do
    ignore (cyc env : out)
  done;
  ignore (restart_cycle env ~per:0x380 : out);
  for _ = 1 to 6 do
    ignore (cyc env : out)
  done;
  let before = cyc env in
  env.i.halted <- true;
  let frozen_acc = env.r.racc
  and frozen_tickp = env.r.rtickp in
  for k = 1 to 10 do
    let o = cyc env in
    eq env (Printf.sprintf "ACC in halted cycle %d" k) o.acc frozen_acc;
    eqb env (Printf.sprintf "TICKP in halted cycle %d" k) o.tickp frozen_tickp;
    eqb env (Printf.sprintf "tick in halted cycle %d" k) o.tick false
  done;
  ignore before;
  env.i.halted <- false;
  let o = cyc env in
  eq env "ACC in the first running cycle after the halt" o.acc frozen_acc;
  (* anchor: TICKP pending, case 5 ticks in d: tick(d) = 0, ACC(d+1) = p - h, TICKP(d+1) = 0 *)
  ignore (restart_cycle env ~per:0x300 : out);
  env.i.h <- 0x500;
  for _ = 1 to 4 do
    ignore (cyc env : out)
  done;
  to_acc 0x200;
  let o = cyc env ~f:(retire_word anchor_w) in
  eqb env "TICKP before the anchor" o.tickp true;
  eqb env "tick in the anchor cycle (case 5 would tick)" o.tick false;
  eqb env "tick_u in the anchor cycle" o.tick_u false;
  let o = cyc env in
  eq env "ACC after the anchor (p - h = 0x300 - 0x500)" o.acc (-0x200);
  eqb env "TICKP after the anchor" o.tickp false;
  (* a WAIT with a = 1 anchors only on its met path: timeout path (m = 01, met 0), unmet POLL (m = 10), stalled *)
  List.iter
    (fun (what, w, met, retire) ->
      for _ = 1 to 3 do
        ignore (cyc env : out)
      done;
      let acc0 = env.r.racc in
      let o = cyc env ~f:(fun i -> i.retire <- retire; i.dout <- w; i.met <- met) in
      ignore o;
      let o = cyc env in
      let s = acc0 + 256 in
      let want = if s >= 0x300 then s - 0x300 else s in
      eq env (what ^ ": ACC after (case 5, no anchor)") o.acc want)
    [ "WAIT P0, TR, ANC on its timeout path", wait ~m:1 ~a:true c_p0, false, true
    ; "WAIT P0, POLL, ANC not met", wait ~m:2 ~a:true c_p0, false, true
    ; "WAIT P0, ANC stalled (not met, no retire)", wait ~a:true c_p0, false, false
    ; "OUTB with e = 1 (bit 4 set, not a WAIT)", outb ~e:1 ~s:1 (), true, true
    ];
  (* a met POLL with a = 1 anchors (RD-13); a met WAIT with timeout and a = 1 anchors *)
  List.iter
    (fun (what, w) ->
      ignore (cyc env : out);
      ignore (cyc env ~f:(retire_word w) : out);
      let o = cyc env in
      eq env (what ^ ": ACC after the anchor") o.acc (0x300 - 0x500))
    [ "WAIT P0, POLL, ANC met", wait ~m:2 ~a:true c_p0; "WAIT P0, TR, ANC met", wait ~m:1 ~a:true c_p0 ];
  (* priorities: restart beats an anchor in the same cycle *)
  ignore (cyc env : out);
  ignore (cyc env ~f:(fun i -> retire_word anchor_w i; i.restart <- true) : out);
  let o = cyc env in
  eq env "ACC after a restart and an anchor in one cycle" o.acc 0;
  (* per-core RESET OP: ACC and TICKP 0, running or halted; the configuration (NCO_PER) is not the NCO's *)
  for _ = 1 to 7 do
    ignore (cyc env : out)
  done;
  to_acc 0x100;
  Check.check env.r.rtickp "%s: setup: TICKP pending before the per-core reset" env.tag;
  ignore (cyc env ~f:(fun i -> i.op_reset <- true) : out);
  let o = cyc env in
  eq env "ACC after a per-core reset" o.acc 0;
  eqb env "TICKP after a per-core reset" o.tickp false;
  for _ = 1 to 7 do
    ignore (cyc env : out)
  done;
  to_acc 0x100;
  env.i.halted <- true;
  ignore (cyc env ~f:(fun i -> i.op_reset <- true) : out);
  let o = cyc env in
  eq env "ACC after a per-core reset while halted" o.acc 0;
  eqb env "TICKP after a per-core reset while halted" o.tickp false;
  env.i.halted <- false
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group tickp                                                                                       *)

let group_tickp env =
  (* P = 1.0: case 5 ticks in every running cycle; engine_owned decides tick_d *)
  ignore (restart_cycle env ~per:0x100 : out);
  ignore (cyc env : out);
  (* reach TICKP = v: v = 1: a delivered tick, no consumer; v = 0: no delivered tick and an OUTB consuming *)
  let force v =
    if v
    then ignore (cyc env : out)
    else ignore (cyc env ~f:(fun i -> i.eo <- true; retire_word (outb ()) i) : out);
    env.i.eo <- false;
    Check.check (env.r.rtickp = v) "%s: setup: TICKP %b" env.tag v
  in
  (* the m5 table of Timing contract §3.8.2 *)
  List.iter
    (fun (tp, td, cons, want) ->
      force tp;
      let o =
        cyc env ~f:(fun i ->
          i.eo <- not td;
          if cons then retire_word (outb ()) i)
      in
      env.i.eo <- false;
      eqb env (Printf.sprintf "m5 row TICKP %b tick_d %b cons %b: tick_d" tp td cons) o.tick_d td;
      let o = cyc env ~f:(fun i -> i.eo <- true) in
      env.i.eo <- false;
      eqb env (Printf.sprintf "m5 row TICKP %b tick_d %b cons %b: TICKP(c+1)" tp td cons) o.tickp want)
    [ false, false, false, false
    ; false, false, true, false
    ; false, true, false, true
    ; false, true, true, true
    ; true, false, false, true
    ; true, false, true, false
    ; true, true, false, true
    ; true, true, true, true
    ];
  (* consumers: TICKP = 1, no delivered tick in c (engine-owned), the word retires *)
  List.iter
    (fun (what, w) ->
      force true;
      ignore (cyc env ~f:(fun i -> i.eo <- true; retire_word ~met:(tick_met env w) w i) : out);
      let o = cyc env ~f:(fun i -> i.eo <- true) in
      env.i.eo <- false;
      eqb env (what ^ " consumes the pending tick") o.tickp false)
    [ "WAIT TICK (met)", wait c_tick
    ; "WAIT TICK, POLL (met, RD-13)", wait ~m:2 c_tick
    ; "WAIT TICK, TR (met)", wait ~m:1 c_tick
    ; "OUTB vp0", outb ()
    ; "OUTB vp3 with side set", outb ~vv:3 ~e:1 ~s:0xF ()
    ; "INB vp0", inb ()
    ; "INB vp2 with side set", inb ~vv:2 ~e:1 ~s:0x5 ()
    ; "INBC ALWAYS", inbc c_always
    ; "INBC !P0 with side set", inbc ~inv:true ~e:1 ~s:0x3 c_p0
    ];
  (* not consumers: TICKP = 1 stays *)
  List.iter
    (fun (what, w, retire, met) ->
      force true;
      ignore (cyc env ~f:(fun i -> i.eo <- true; i.retire <- retire; i.dout <- w; i.met <- met) : out);
      let o = cyc env ~f:(fun i -> i.eo <- true) in
      env.i.eo <- false;
      eqb env (what ^ " leaves the pending tick") o.tickp true)
    [ "a stalled OUTB (no retire)", outb (), false, false
    ; "a stalled INB (no retire)", inb (), false, false
    ; "a stalled INBC (no retire)", inbc c_always, false, true
    ; "WAIT !TICK, TR on its timeout path", wait ~inv:true ~m:1 c_tick, true, false
    ; "WAIT !TICK, POLL not met", wait ~inv:true ~m:2 c_tick, true, false
    ; "WAIT ALWAYS", wait c_always, true, true
    ; "WAIT P0, POLL met", wait ~m:2 c_p0, true, true
    ; "NOP (JMP NEVER)", nop, true, false
    ; "LDI X", ldi, true, false
    ; "PUSH X", pullpush, true, false
    ; "SETV", setv, true, false
    ; "EVTS", evts, true, false
    ];
  (* engine-owned: the tick event happens (tick 1) but is not delivered: TICKP stays 0, tick_d 0 *)
  force false;
  let o = cyc env ~f:(fun i -> i.eo <- true) in
  eqb env "tick of an engine-owned cycle" o.tick true;
  eqb env "tick_d of an engine-owned cycle" o.tick_d false;
  let o = cyc env ~f:(fun i -> i.eo <- true) in
  env.i.eo <- false;
  eqb env "TICKP after an engine-owned tick" o.tickp false;
  (* "WAIT TICK; OUTB" of Timing contract §3.8.3 with P = 4: tick x, WAIT TICK retires x+1 and consumes, OUTB x+2
     consumes nothing *)
  ignore (restart_cycle env ~per:0x400 : out);
  (* the first tick of the circuit: at most [loop_limit] cycles (a bad NCO may never tick; reaching the limit fails) *)
  let n = ref 0
  and found = ref false in
  while (not !found) && !n < loop_limit do
    incr n;
    if (cyc env).tick then found := true
  done;
  Check.check !found "%s: cycle %d: no tick within %d cycles of a restart with P = 4.0" env.tag env.cyc loop_limit;
  let o = cyc env ~f:(fun i -> retire_word ~met:(tick_met env (wait c_tick)) (wait c_tick) i) in
  eqb env "§3.8.3: TICKP in x+1" o.tickp true;
  let o = cyc env ~f:(retire_word (outb ())) in
  eqb env "§3.8.3: TICKP in x+2" o.tickp false;
  let o = cyc env in
  eqb env "§3.8.3: TICKP in x+3" o.tickp false
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group rephase                                                                                     *)

let group_rephase env =
  let suppress = env.mode = Suppress in
  (* for several p and CLKREC_ADV: a re-phase in a cycle d where case 5 ticks and in one where it does not *)
  List.iter
    (fun (per, adv) ->
      ignore (restart_cycle env ~per : out);
      env.i.adv <- adv;
      let p = max per 0x100 in
      let want_acc = min ((p / 2) + (256 * adv)) (p - 256) in
      List.iter
        (fun on_tick ->
          (* reach a cycle in which case 5 ticks (on_tick) or does not *)
          let rec seek n =
            let s = env.r.racc + 256 in
            if (s >= p) = on_tick || n > 70000 then () else (ignore (cyc env : out); seek (n + 1))
          in
          seek 0;
          let tp0 = env.r.rtickp in
          let o = cyc env ~f:(fun i -> i.rephase <- true) in
          let tag = Printf.sprintf "re-phase NCO_PER 0x%x CLKREC_ADV %d, case-5 tick %b" per adv on_tick in
          eqb env (tag ^ ": tick_u (the unsuppressed tick)") o.tick_u on_tick;
          eqb env (tag ^ ": tick") o.tick (on_tick && not suppress);
          let o = cyc env in
          eq env (tag ^ ": ACC(d+1) = min(p/2 + 256 ADV, p - 256)") o.acc want_acc;
          (* TICKP: not cleared; set by the tick of d only under Frozen *)
          eqb env (tag ^ ": TICKP(d+1)") o.tickp (tp0 || (on_tick && not suppress));
          (* the first tick after d: d + ⌈(p - ACC(d+1))/256⌉ *)
          let m = cdiv (p - want_acc) 256 in
          let first = ref 0 in
          let k = ref 1 in
          if o.tick then first := 1;
          while !first = 0 && !k < m + 2 do
            incr k;
            let o = cyc env in
            if o.tick then first := !k
          done;
          eq env (tag ^ ": cycles from d to the first tick") !first m)
        (if p <= 0x100 then [ true ] else [ true; false ]))
    [ 0x100, 0; 0x100, 15; 0x180, 1; 0x400, 0; 0x400, 1; 0x400, 7; 0x2C00, 1; 0x2C00, 15; 0x10000, 3; 0xFFFFFF, 15 ];
  (* a re-phase keeps a pending tick when nothing consumes it (both rules) *)
  ignore (restart_cycle env ~per:0x400 : out);
  env.i.adv <- 1;
  for _ = 1 to 6 do
    ignore (cyc env : out)
  done;
  Check.check env.r.rtickp "%s: setup: TICKP pending" env.tag;
  ignore (cyc env ~f:(fun i -> i.rephase <- true) : out);
  let o = cyc env in
  eqb env "TICKP after a re-phase with a pending tick" o.tickp true;
  (* a re-phase that loses to a restart or an anchor, or falls in a halted cycle, has no effect *)
  ignore (cyc env : out);
  ignore (cyc env ~f:(fun i -> i.rephase <- true; i.restart <- true) : out);
  let o = cyc env in
  eq env "ACC after a restart with a re-phase" o.acc 0;
  env.i.h <- 0x700;
  for _ = 1 to 3 do
    ignore (cyc env : out)
  done;
  ignore (cyc env ~f:(fun i -> i.rephase <- true; retire_word anchor_w i) : out);
  let o = cyc env in
  eq env "ACC after an anchor with a re-phase (p - h)" o.acc (0x400 - 0x700);
  eqb env "TICKP after an anchor with a re-phase" o.tickp false;
  for _ = 1 to 9 do
    ignore (cyc env : out)
  done;
  (* setup: the frozen ACC must differ from the re-phase value min(0x400/2 + 0x100, 0x300) = 0x300, or a re-phase
     acting while halted would not show (after the 9 cycles above ACC is exactly 0x300: the planted defect
     rephase_while_halted survived this group in run e1rg1) *)
  let n = ref 0 in
  while env.r.racc = 0x300 && !n < loop_limit do
    ignore (cyc env : out);
    incr n
  done;
  Check.check (env.r.racc <> 0x300) "%s: cycle %d: setup: ACC before the halted re-phase = the re-phase value" env.tag
    env.cyc;
  env.i.halted <- true;
  let a0 = env.r.racc
  and t0 = env.r.rtickp in
  let o = cyc env ~f:(fun i -> i.rephase <- true) in
  eqb env "tick_u of a halted re-phase cycle" o.tick_u false;
  let o = cyc env in
  eq env "ACC after a re-phase in a halted cycle" o.acc a0;
  eqb env "TICKP after a re-phase in a halted cycle" o.tickp t0;
  env.i.halted <- false
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group random                                                                                      *)

let pick rng l = List.nth l (Random.State.int rng (List.length l))

(* [init], [follow] (W4-E step E2, groups init and follow): also drive init_anchor (running cycles only) and the
   FOLLOW inputs; without them the stimulus is the E1 group's, draw for draw *)
let group_random ?(init = false) ?(follow = false) env ~seed ~n =
  let rng = Random.State.make [| seed; 0x7E1 |] in
  let pers () =
    match Random.State.int rng 10 with
    | 0 -> Random.State.int rng 0x100 (* below 1.0 *)
    | 1 | 2 -> 0xFFFF00 + Random.State.int rng 0x100 (* the top of the range *)
    | 3 -> Random.State.int rng 0x1000000
    | _ -> 0x100 + Random.State.int rng 0x700
  in
  let hs () =
    match Random.State.int rng 8 with
    | 0 -> Random.State.int rng 0x100
    | 1 -> Random.State.int rng 0x1000000
    | 2 -> 0xFFFF00 + Random.State.int rng 0x100
    | _ -> Random.State.int rng 0x1000
  in
  let words =
    [ wait c_tick
    ; wait ~inv:true ~m:1 c_tick
    ; wait ~m:2 c_tick
    ; wait ~m:1 c_tick
    ; wait ~a:true c_always
    ; wait ~m:1 ~a:true c_p0
    ; wait ~m:2 ~a:true c_p0
    ; wait ~a:true c_tick
    ; wait c_always
    ; outb ()
    ; outb ~vv:1 ~e:1 ~s:0x9 ()
    ; inb ()
    ; inbc c_always
    ; inbc ~inv:true ~e:1 ~s:0x2 c_p0
    ; nop
    ; ldi
    ; pullpush
    ; setv
    ; evts
    ]
  in
  env.i.per <- pers ();
  env.i.h <- hs ();
  let next_per = ref None in
  let halted_run = ref 0 in
  for _ = 1 to n do
    let i = env.i in
    (match !next_per with
     | Some p ->
       i.per <- p;
       next_per := None
     | None -> ());
    (* run state: halted runs of 1-6 cycles *)
    if !halted_run > 0
    then decr halted_run
    else if Random.State.int rng 25 = 0
    then halted_run := 1 + Random.State.int rng 6;
    i.halted <- !halted_run > 0;
    i.op_reset <- Random.State.int rng 300 = 0;
    i.restart <- Random.State.int rng 60 = 0;
    if i.restart then next_per := Some (pers ());
    if Random.State.int rng 40 = 0 then i.h <- hs ();
    if Random.State.int rng 30 = 0 then i.adv <- Random.State.int rng 16;
    i.rephase <- Random.State.int rng 8 = 0;
    i.eo <- Random.State.int rng 5 = 0;
    let w = pick rng words in
    i.dout <- w;
    let met =
      if is_wait w && wait_c w = 0
      then env.r.rtickp <> bit w 13
      else if is_wait w
      then wait_c w = c_always || Random.State.bool rng
      else Random.State.bool rng
    in
    i.met <- met;
    let can_retire = (not i.halted) && ((not (is_wait w)) || met || wait_m w <> 0) in
    i.retire <- can_retire && Random.State.int rng 3 > 0;
    if init then i.init_anchor <- (not i.halted) && Random.State.int rng 30 = 0;
    if follow
    then (
      if Random.State.int rng 200 = 0 then i.follow_en <- Random.State.int rng 4 > 0;
      if Random.State.int rng 200 = 0 then i.mode <- Random.State.int rng 4 > 0;
      i.accept <- Random.State.int rng 4 = 0;
      i.err
      <- (match Random.State.int rng 6 with
          | 0 -> 0
          | 1 -> Random.State.int rng 512 - 256
          | 2 -> pick rng [ -256; 255; -1; 1 ]
          | _ -> Random.State.int rng 17 - 8));
    ignore (step env : out)
  done;
  if init
  then finish_cover env [ "INIT anchor"; "INIT anchor with a wrapped h'"; "INIT anchor with a clamped h'" ];
  if follow
  then
    finish_cover
      env
      [ "FOLLOW"
      ; "FOLLOW beats a re-phase"
      ; "FOLLOW in a case-5 tick cycle"
      ; "FOLLOW with err = 0"
      ; "FOLLOW with err < 0"
      ; "FOLLOW clamped at min(ACC*, 0)"
      ; "FOLLOW clamped at max(ACC*, p - 1)"
      ; "ACCEPT without FOLLOW"
      ];
  finish_cover
    env
    [ "anchor"
    ; "restart"
    ; "restart while halted"
    ; "re-phase on a case-5 tick"
    ; "re-phase without effect"
    ; "consumption of a pending tick"
    ; "consumption with a same-cycle tick (m5)"
    ; "engine-owned tick"
    ; "halted cycle"
    ; "per-core reset"
    ; "negative ACC"
    ; "carry of ACC + 256 (s >= 2^24)"
    ]
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group init (W4-E step E2; hw/README.md section 15.12.6): the INIT anchor of the default build      *)

let group_init env =
  (* INIT anchors (isa §7.5.6, §8.11.3): ACC(d+1) = p - h', h' = max((H - 0x300) mod 2^24, 0x100) with H as held in
     d, tick(d) suppressed (also when case 5 ticks), TICKP cleared, then ticks at d + ⌈(h' + k·p)/256⌉ (§7.3.2 with
     h_e = h'). Columns: NCO_PER, H, h' and ACC(d+1) written out from the isa text *)
  List.iter
    (fun (per, h, h', acc1) ->
      ignore (restart_cycle env ~per : out);
      env.i.h <- h;
      let p = max per 0x100 in
      (* setup: TICKP pending and case 5 ticking in the anchor cycle *)
      let n = ref 0 in
      while (not (env.r.rtickp && env.r.racc + 256 >= p)) && !n < loop_limit do
        ignore (cyc env : out);
        incr n
      done;
      Check.check
        (env.r.rtickp && env.r.racc + 256 >= p)
        "%s: cycle %d: setup: no pending TICKP before a case-5 tick"
        env.tag
        env.cyc;
      let tag = Printf.sprintf "INIT anchor, NCO_PER 0x%x, H 0x%x" per h in
      eq env (tag ^ ": h' of the table = the formula") (h_init h) h';
      let o = cyc env ~f:(fun i -> i.init_anchor <- true) in
      eqb env (tag ^ ": tick(d) (case 5 ticks)") o.tick false;
      eqb env (tag ^ ": tick_u(d)") o.tick_u false;
      eqb env (tag ^ ": TICKP(d)") o.tickp true;
      let n = min 70000 (cdiv (h' + (3 * p)) 256) in
      let got = ref [] in
      for k = 1 to n do
        let o = cyc env in
        if k = 1
        then (
          eq env (tag ^ ": ACC(d+1) = p - h'") o.acc acc1;
          eqb env (tag ^ ": TICKP(d+1)") o.tickp false);
        if o.tick then got := k :: !got
      done;
      eq_list env (tag ^ ": ticks after the INIT anchor") (List.rev !got) (closed_form ~he:h' ~p n))
    [ 0x400, 0x700, 0x400, 0
    ; 0x400, 0x400, 0x100, 0x300
    ; 0x400, 0x380, 0x100, 0x300 (* H - 3.0 = 0.5, clamped to 1.0 *)
    ; 0x400, 0x300, 0x100, 0x300
    ; 0x400, 0x2FF, 0xFFFFFF, 0x400 - 0xFFFFFF (* H < 3.0 wraps mod 2^24 *)
    ; 0x400, 0x50, 0xFFFD50, 0x400 - 0xFFFD50
    ; 0x400, 0x0, 0xFFFD00, 0x400 - 0xFFFD00
    ; 0x280, 0x700, 0x400, -0x180 (* H - 3.0 > P: ACC(d+1) < 0 *)
    ; 0x280, 0x580, 0x280, 0
    ; 0x100, 0x480, 0x180, -0x80
    ; 0x1000, 0xFFFFFF, 0xFFFCFF, 0x1000 - 0xFFFCFF
    ];
  (* priorities (§7.5.8): a restart beats the INIT anchor; the INIT anchor beats a re-phase *)
  ignore (restart_cycle env ~per:0x400 : out);
  env.i.h <- 0x700;
  env.i.adv <- 1;
  for _ = 1 to 6 do
    ignore (cyc env : out)
  done;
  ignore (cyc env ~f:(fun i -> i.init_anchor <- true; i.restart <- true) : out);
  let o = cyc env in
  eq env "ACC after a restart with an INIT anchor" o.acc 0;
  eqb env "TICKP after a restart with an INIT anchor" o.tickp false;
  for _ = 1 to 6 do
    ignore (cyc env : out)
  done;
  let o = cyc env ~f:(fun i -> i.init_anchor <- true; i.rephase <- true) in
  eqb env "tick in an INIT anchor cycle with a re-phase" o.tick false;
  let o = cyc env in
  eq env "ACC after an INIT anchor with a re-phase (p - h' = 0)" o.acc 0;
  (* the same H gives the WAIT anchor h = 7.0 and the INIT anchor h' = 4.0 *)
  for _ = 1 to 3 do
    ignore (cyc env : out)
  done;
  ignore (cyc env ~f:(retire_word anchor_w) : out);
  let o = cyc env in
  eq env "ACC after a WAIT anchor, H = 7.0 (p - h)" o.acc (0x400 - 0x700)
;;

(* ------------------------------------------------------------------------------------------------ *)
(* group follow (W4-E step E2; section 15.12.6): the FOLLOW_RTL 1 build                               *)

let group_follow env =
  env.i.follow_en <- true;
  env.i.mode <- true;
  let p = 0x400 in
  let accept err i =
    i.accept <- true;
    i.err <- err
  in
  (* the first cycle after a restart: ACC(c) = 0, ACC* = 0x100; p - 1 = 0x3FF (isa §8.11.4) *)
  List.iter
    (fun (err, want) ->
      for _ = 1 to 3 do
        ignore (cyc env : out)
      done;
      ignore (restart_cycle env ~per:p : out);
      let o = cyc env ~f:(accept err) in
      eq env "ACC(c) of the FOLLOW cycle after a restart" o.acc 0;
      let o = cyc env in
      eq env (Printf.sprintf "ACC after FOLLOW err %d (ACC* = 0x100, p = 0x400)" err) o.acc want)
    [ 0, 0x100; 1, 0; -1, 0x200; -2, 0x300; -3, 0x3FF; -4, 0x3FF; 5, 0; 255, 0; -256, 0x3FF ];
  (* a negative ACC*: after a WAIT anchor with H = 7.0 > P, ACC(d+1) = -0x300 and ACC* = -0x200; the lower bound is
     min(ACC*, 0) = -0x200 *)
  env.i.h <- 0x700;
  List.iter
    (fun (err, want) ->
      ignore (restart_cycle env ~per:p : out);
      for _ = 1 to 2 do
        ignore (cyc env : out)
      done;
      ignore (cyc env ~f:(retire_word anchor_w) : out);
      let o = cyc env ~f:(accept err) in
      eq env "ACC(d+1) after the anchor (H = 7.0)" o.acc (-0x300);
      let o = cyc env in
      eq env (Printf.sprintf "ACC after FOLLOW err %d (ACC* = -0x200)" err) o.acc want)
    [ 0, -0x200; 1, -0x200; -1, -0x100; -2, 0; -3, 0x100; -8, 0x3FF ];
  (* FOLLOW in a cycle where case 5 ticks (ACC(c) = 0x300, ACC* = 0): the tick of c stays *)
  List.iter
    (fun (err, want) ->
      ignore (restart_cycle env ~per:p : out);
      for _ = 1 to 3 do
        ignore (cyc env : out)
      done;
      let o = cyc env ~f:(accept err) in
      eq env "ACC(c) of the FOLLOW tick cycle" o.acc 0x300;
      eqb env (Printf.sprintf "tick in a FOLLOW cycle (err %d)" err) o.tick true;
      eqb env "tick_u in a FOLLOW cycle" o.tick_u true;
      let o = cyc env in
      eq env (Printf.sprintf "ACC after FOLLOW err %d in a tick cycle (ACC* = 0)" err) o.acc want)
    [ -1, 0x100; 1, 0; 0, 0 ];
  (* the Q72 reading: an ACCEPT with err = 0 is a FOLLOW and beats a re-phase in its cycle (§8.11.4, §7.5.8):
     ACC(c+1) = ACC*, the tick of c not suppressed; the re-phase value would be min(0x200 + 0x100, 0x300) = 0x300 *)
  env.i.adv <- 1;
  List.iter
    (fun on_tick ->
      ignore (restart_cycle env ~per:p : out);
      for _ = 1 to (if on_tick then 3 else 1) do
        ignore (cyc env : out)
      done;
      let o = cyc env ~f:(fun i -> accept 0 i; i.rephase <- true) in
      eqb env (Printf.sprintf "tick in a FOLLOW (err 0) cycle with a re-phase, case 5 %b" on_tick) o.tick on_tick;
      let o = cyc env in
      eq env
        (Printf.sprintf "ACC after FOLLOW err 0 with a re-phase, case 5 %b (ACC*, no re-phase)" on_tick)
        o.acc
        (if on_tick then 0 else 0x200))
    [ true; false ];
  (* an anchor and a restart beat FOLLOW; a halted cycle freezes *)
  ignore (restart_cycle env ~per:p : out);
  env.i.h <- 0x280;
  for _ = 1 to 2 do
    ignore (cyc env : out)
  done;
  ignore (cyc env ~f:(fun i -> retire_word anchor_w i; accept (-2) i) : out);
  let o = cyc env in
  eq env "ACC after an anchor with a FOLLOW (p - h)" o.acc (0x400 - 0x280);
  ignore (cyc env : out);
  ignore (cyc env ~f:(fun i -> i.restart <- true; accept (-2) i) : out);
  let o = cyc env in
  eq env "ACC after a restart with a FOLLOW" o.acc 0;
  for _ = 1 to 2 do
    ignore (cyc env : out)
  done;
  env.i.halted <- true;
  let a0 = env.r.racc in
  let o = cyc env ~f:(accept (-1)) in
  eqb env "tick_u in a halted FOLLOW cycle" o.tick_u false;
  let o = cyc env in
  eq env "ACC after a FOLLOW in a halted cycle" o.acc a0;
  env.i.halted <- false;
  (* FOLLOW_EN = 0 or MODE = DRIVE: no FOLLOW, the re-phase acts (ACC* = 0x200, re-phase value 0x300) *)
  List.iter
    (fun (en, md) ->
      env.i.follow_en <- en;
      env.i.mode <- md;
      ignore (restart_cycle env ~per:p : out);
      ignore (cyc env : out);
      ignore (cyc env ~f:(fun i -> accept (-2) i; i.rephase <- true) : out);
      let o = cyc env in
      eq env (Printf.sprintf "ACC after an ACCEPT with FOLLOW_EN %b, MODE %b and a re-phase" en md) o.acc 0x300)
    [ false, true; true, false; false, false ];
  env.i.follow_en <- true;
  env.i.mode <- true;
  (* the next tick after a FOLLOW in cycle d: d + ⌈(p - ACC(d+1))/256⌉ *)
  List.iter
    (fun (err, acc1, first) ->
      ignore (restart_cycle env ~per:p : out);
      ignore (cyc env ~f:(accept err) : out);
      let k = ref 0
      and found = ref 0 in
      while !found = 0 && !k < loop_limit do
        incr k;
        let o = cyc env in
        if !k = 1 then eq env (Printf.sprintf "ACC(d+1) after FOLLOW err %d" err) o.acc acc1;
        if o.tick then found := !k
      done;
      eq env (Printf.sprintf "cycles from the FOLLOW (err %d) to the next tick" err) !found first)
    [ -2, 0x300, 1; 0, 0x100, 3; 1, 0, 4; -3, 0x3FF, 1 ]
;;

(* ------------------------------------------------------------------------------------------------ *)

let groups = [ "schedule"; "phase"; "tickp"; "rephase"; "random"; "init"; "follow" ]

let usage () =
  Printf.eprintf
    "usage: %s GROUP MODE [good|VARIANT]\n  GROUP: %s\n  MODE: suppress frozen\n  VARIANT: other_mode %s\n"
    Sys.argv.(0)
    (String.concat " " groups)
    (String.concat " " (List.map fst Nco.Variant.planted));
  exit 2
;;

let () =
  let group, mname, vname =
    match Sys.argv with
    | [| _; g; m |] -> g, m, "good"
    | [| _; g; m; v |] -> g, m, v
    | _ -> usage ()
  in
  if not (List.mem group groups) then usage ();
  let mode =
    match mname with
    | "suppress" -> Suppress
    | "frozen" -> Frozen
    | _ -> usage ()
  in
  let other =
    match mode with
    | Suppress -> Frozen
    | Frozen -> Suppress
  in
  let variant, cmode =
    match vname with
    | "good" -> Nco.Variant.Good, mode
    | "other_mode" -> Nco.Variant.Good, other
    | v ->
      (match List.assoc_opt v Nco.Variant.planted with
       | Some x -> x, mode
       | None -> usage ())
  in
  Check.start (Printf.sprintf "nco/%s/%s/%s" group mname vname);
  let make ?follow tag = make_env ?follow ~variant ~cmode ~mode ~tag () in
  let randoms ?(init = false) ?(follow = false) ~n name =
    List.iter
      (fun seed ->
        let env = make ~follow (Printf.sprintf "%s seed %d" name seed) in
        group_random ~init ~follow env ~seed ~n;
        Check.covered (Printf.sprintf "%s seed %d cycles" name seed) env.cyc)
      [ 1; 2 ]
  in
  (match group with
   | "schedule" -> group_schedule (make "schedule")
   | "phase" -> group_phase (make "phase")
   | "tickp" -> group_tickp (make "tickp")
   | "rephase" -> group_rephase (make "rephase")
   | "init" ->
     group_init (make "init");
     randoms ~init:true ~n:20000 "init random"
   | "follow" ->
     group_follow (make ~follow:true "follow");
     randoms ~follow:true ~n:20000 "follow random"
   | _ -> randoms ~n:40000 "random");
  Check.finish ()
;;
