(* W4-D step D1: V1 Cyclesim tests of one core (hw/rtl/core.ml; hw/README.md section 15.8), written from
   docs/specs/isa.md at tag s13-w4a (line numbers of that tag).

   Harness: one core (index 0), a Sram.Prog stand-in (MEN = 1, WEN = 0, REN/ADDR from the core; the test
   writes all 256 words), the chip EVT register (Evt) with one extra set/clear pair driven by the test (the
   host or another core); every other core input is a port driven by the test.

   Reference: [ref_cycle] (test/rtl/core_ref.ml since step D2, which also adds the core side of PULL/PUSH and
   the output met) transcribes, from the isa text, the per-cycle behaviour of a core in D1:
   cycle classes (§3.1.2 L1557-1576), the §5.8 equations with the literal bit positions of the isa text
   (L4090-4145), run control (§2.16 L1326-1362, §3.14 L2299-2400), traps (§2.13.1 L1096-1117), stalling
   (RD-01, RD-80, RD-81), the D1 instructions (§4.2, §4.6-4.8, §4.12-4.15) and the host write-register OP
   (§2.15.5 L1310-1323, RD-02). Legality is Encoding.decode (the single source, checked against the isa
   §5.2 table by W4-B). In every cycle every core output and register, EVT and DOUT are compared with it.
   Each group adds directed checks with literal values from the isa text (examples, tables, timelines).

   usage: test_core.exe GROUP [good|VARIANT]
     GROUP = fetch run reset trap monitor alu djnz jmp mov set evt hostwr random shift pktisr (shift: W4-F step F1;
             pktisr: step F2, the packet engine's ISR actions against the firmware's, hw/README.md 18.10.7)
     VARIANT = one of Core.Variant.planted (each group's own planted defect must make it FAIL) *)

open Hardcaml
module E = Protoemu_isa.Encoding
module Core = Protoemu_rtl.Core
module Evt = Protoemu_rtl.Evt
module Sram = Protoemu_rtl.Sram

(* ------------------------------------------------------------------------------------------------ *)
(* harness                                                                                           *)

let harness variant =
  let scope = Scope.create ~flatten_design:true () in
  let open Signal in
  let dout = wire 16 in
  let evt = wire 8 in
  let ci =
    Core.I.map2 Core.I.port_names Core.I.port_widths ~f:(fun n w ->
      if String.equal n "dout" || String.equal n "evt" then zero w else input n w)
  in
  let ci = { ci with Core.I.dout; evt } in
  let o = Core.create ~variant ~index:0 scope ci in
  let ext_set = input "ext_set" 8
  and ext_clr = input "ext_clr" 8 in
  let q =
    Evt.create
      ~variant:(Core.Variant.evt variant)
      scope
      ~clock:ci.Core.I.clock
      ~rst_sync_n:ci.Core.I.rst_sync_n
      ~sets:[ o.Core.O.evt_set; ext_set ]
      ~clrs:[ o.Core.O.evt_clr; ext_clr ]
  in
  evt <== q;
  let sram =
    Sram.Prog.create
      (Sram.Impl.Standin Sram.Standin_variant.Good)
      ~instance:"prog_sram_0"
      scope
      { Sram.Prog.I.clock = ci.Core.I.clock
      ; men = vdd
      ; wen = gnd
      ; ren = o.Core.O.ren
      ; addr = o.Core.O.addr
      ; din = zero 16
      }
  in
  dout <== sram.Sram.Prog.O.dout;
  let outs = Core.O.to_list (Core.O.map2 Core.O.port_names o ~f:(fun n s -> output ("o_" ^ n) s)) in
  Circuit.create_exn ~name:"core_harness" (outs @ [ output "evt_q" q; output "dout_q" dout ])
;;

open Core_ref

(* ------------------------------------------------------------------------------------------------ *)
(* the simulation environment                                                                        *)

type env =
  { sim : Cyclesim.t_port_list
  ; poke : int -> int -> unit
  ; mem : int array
  ; mutable b : blk
  ; mutable st : st
  ; mutable cyc : int
  ; tag : string
  ; rng : Random.State.t
  ; ports : (string, Bits.t ref) Hashtbl.t (* the input ports of the circuit *)
  ; missing : (string, unit) Hashtbl.t
        (* inputs the core of this variant does not read: Hardcaml drops them from the circuit (for example
           cfg_ws and cfg_we with wrap_ignored); none may be missing for the good core (checked) *)
  }

let drive env (b : blk) op ~set ~clr =
  let p n w v =
    match Hashtbl.find_opt env.ports n with
    | Some r -> r := Bits.of_int ~width:w v
    | None -> Hashtbl.replace env.missing n ()
  in
  let pb n v = p n 1 (b2i v) in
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
  p "vis" 4 b.vis;
  p "vis_prev" 4 b.vis_prev;
  p "cfg_ws" 8 b.ws;
  p "cfg_we" 8 b.we;
  p "cfg_osr_thr" 4 b.osr_thr;
  p "cfg_vp_a" 2 b.vp_a;
  p "cfg_vp_b" 2 b.vp_b;
  pb "txne" b.txne;
  pb "rxnf" b.rxnf;
  p "tx_head" 16 b.tx_head;
  pb "tx_empty_b" b.tx_empty_b;
  pb "rx_full_b" b.rx_full_b;
  pb "underrun" b.underrun;
  pb "overrun" b.overrun;
  pb "texp" b.texp;
  pb "tout" b.tout;
  pb "div_halt" b.div_halt;
  pb "tickp" b.tickp;
  pb "init_hold" b.init_hold;
  pb "outb_blk" b.outb_blk;
  pb "inb_blk" b.inb_blk;
  pb "crcok" b.crcok;
  pb "stufferr" b.stufferr;
  pb "pkteop" b.pkteop;
  pb "bareeop" b.bareeop;
  p "pidreg" 8 b.pidreg;
  (* W4-F step F1 (hw/README.md 18.3) *)
  p "cfg_isr_thr" 4 b.isr_thr;
  pb "cfg_osr_dir" b.osr_dir;
  pb "cfg_isr_dir" b.isr_dir;
  pb "cfg_autopull" b.autopull;
  pb "cfg_autopush" b.autopush;
  pb "cfg_tx_idle" b.tx_idle;
  pb "cfg_tx_en" b.tx_en;
  pb "cfg_rx_en" b.rx_en;
  pb "rxbit" b.rxbit;
  p "eng_out_we" 4 b.eng_out_we;
  p "eng_out_val" 4 b.eng_out_val;
  p "eng_oe_we" 4 b.eng_oe_we;
  p "eng_oe_val" 4 b.eng_oe_val;
  (* W4-F step F2 (hw/README.md 18.10.7): the packet engine's ISR and RX-port actions *)
  pb "eng_ins" b.eng_ins;
  pb "eng_ins_bit" b.eng_ins_bit;
  pb "eng_clr" b.eng_clr;
  pb "eng_close" b.eng_close;
  pb "eng_push" b.eng_push;
  p "ext_set" 8 set;
  p "ext_clr" 8 clr
;;

(* the RTL's values in the cycle just simulated (before its closing edge) *)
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

(* one cycle: drive, simulate, compare every output with the reference, advance the reference *)
let cycle ?(op = No_op) ?(set = 0) ?(clr = 0) env =
  drive env env.b op ~set ~clr;
  let want, next = ref_cycle env.st env.b op ~set ~clr ~mem:env.mem in
  Cyclesim.cycle env.sim;
  let got = read_obs env.sim in
  let diffs =
    List.filter_map
      (fun ((n, w), (_, g)) -> if w = g then None else Some (Printf.sprintf "%s=%x (isa: %x)" n g w))
      (List.combine (obs_list want) (obs_list got))
  in
  Check.check
    (diffs = [])
    "%s cycle %d: RTL differs from the isa transcription: %s"
    env.tag
    env.cyc
    (String.concat ", " diffs);
  env.st <- next;
  env.cyc <- env.cyc + 1;
  got
;;

let idle env n =
  for _i = 1 to n do
    ignore (cycle env : obs)
  done
;;

(* rst_sync_n low for 2 cycles (chip reset, R+C), then released; the source inputs at reset values *)
let chip_reset env =
  env.b <- blk_reset ();
  Cyclesim.in_port env.sim "rst_sync_n" := Bits.gnd;
  Cyclesim.reset env.sim;
  for _i = 1 to 2 do
    drive env env.b No_op ~set:0 ~clr:0;
    Cyclesim.cycle env.sim
  done;
  Cyclesim.in_port env.sim "rst_sync_n" := Bits.vdd;
  env.st <- st_reset ~dout:(Bits.to_int !(Cyclesim.out_port env.sim "dout_q"))
;;

let write_word env a w =
  let a = a land 0xFF in
  env.mem.(a) <- w land 0xFFFF;
  env.poke a (w land 0xFFFF)
;;

let load env ~at words = List.iteri (fun k w -> write_word env (at + k) w) words


let make_env variant ~seed ~tag =
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all (harness variant) in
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
  let env =
    { sim
    ; poke
    ; mem = Array.make 256 0
    ; b = blk_reset ()
    ; st = st_reset ~dout:0
    ; cyc = 0
    ; tag
    ; rng = Random.State.make [| seed; 4242 |]
    ; ports = Hashtbl.of_seq (List.to_seq (Cyclesim.in_ports sim))
    ; missing = Hashtbl.create 4
    }
  in
  for a = 0 to 255 do
    write_word env a nop
  done;
  chip_reset env;
  let missing = List.sort compare (List.of_seq (Hashtbl.to_seq_keys env.missing)) in
  if missing <> [] then Printf.printf "   note: inputs not read by this variant: %s\n%!" (String.concat " " missing);
  Check.check
    (variant <> Core.Variant.Good || missing = [])
    "%s: inputs missing from the good core's circuit: %s"
    tag
    (String.concat " " missing);
  env
;;

(* the obs of the first cycle after [op]... helpers *)
let host env idx v = cycle ~op:(Wr (idx, v)) env

let set_pc env p = ignore (host env 3 p : obs)

(* STEP one instruction from the halted core; returns the obs of the first halted cycle after it *)
let step_instr env =
  ignore (cycle ~op:Step env : obs);
  let rec go k =
    let o = cycle env in
    if o.halted || k > 60 then o else go (k + 1)
  in
  go 0
;;

(* halt a running core (STOP) and return the first halted cycle's obs *)
let stop env =
  ignore (cycle ~op:Stop env : obs);
  cycle env
;;

(* ------------------------------------------------------------------------------------------------ *)
(* groups                                                                                            *)

(* fetch: isa §3.3.2 L1655-1678, §2.2.3 L702-713, §3.3.6 L1711-1719, §3.3.7 L1721-1734, §3.14.2 L2320-2330 *)
let group_fetch env =
  (* halted cycles: REN = 0, ADDR = PC whatever DOUT holds (§3.3.6, §3.14.6 L2370) *)
  for k = 1 to 5 do
    let o = cycle env in
    chk env (o.halted && (not o.ren) && o.addr = o.pc) (Printf.sprintf "halted cycle %d: ren=%b addr=%x pc=%x" k o.ren o.addr o.pc)
  done;
  (* §3.3.7 worked example with EVTW ev0 for the blocking word (t = 0x80) *)
  load env ~at:0x40 [ ldi 0 3; jmp 5 0x80 ];
  load env ~at:0x80 [ evtw 0x01; setk 0 1 1 ];
  set_pc env 0x40;
  let h = cycle ~op:Start env in
  chk env (h.halted && not h.ren) "START cycle h: halted, REN = 0 (§3.14.2)";
  let h1 = cycle env in
  chk env (h1.refetch && h1.run = 1 && h1.ren && h1.addr = 0x40 && h1.pc = 0x40 && not h1.issue)
    (Printf.sprintf "h+1 refetch: run=%d ren=%b addr=%x pc=%x (§3.14.2: FETCH, p, 1)" h1.run h1.ren h1.addr h1.pc);
  let c0 = cycle env in
  chk env (c0.run = 2 && c0.pc = 0x40 && c0.dout = ldi 0 3 && c0.retire && c0.ren && c0.addr = 0x41)
    (Printf.sprintf "c: pc=%x dout=%04x retire=%b addr=%x (§3.3.7 row c)" c0.pc c0.dout c0.retire c0.addr);
  let c1 = cycle env in
  chk env (c1.pc = 0x41 && c1.x = 3 && c1.retire && c1.ren && c1.addr = 0x80)
    (Printf.sprintf "c+1: pc=%x x=%d addr=%x (§3.3.7: X = 3 from c+1; taken JMP, ADDR = t)" c1.pc c1.x c1.addr);
  let c2 = cycle env in
  chk env (c2.pc = 0x80 && c2.stall && not c2.ren) (Printf.sprintf "c+2: pc=%x stall=%b ren=%b (blocked, DOUT held)" c2.pc c2.stall c2.ren);
  let c3 = cycle ~set:0x01 env in
  chk env (c3.pc = 0x80 && c3.stall && (not c3.ren) && c3.dout = evtw 1) "c+3: still stalled, DOUT held (§3.3.5)";
  let c4 = cycle env in
  chk env (c4.pc = 0x80 && (not c4.stall) && c4.retire && c4.ren && c4.addr = 0x81)
    (Printf.sprintf "c+4: retires, addr=%x ren=%b (§3.3.7 row c+4)" c4.addr c4.ren);
  let c5 = cycle env in
  chk env (c5.pc = 0x81 && c5.retire && c5.vout = 0) (Printf.sprintf "c+5: pc=%x, SETV retires, out=%x" c5.pc c5.vout);
  let c6 = cycle env in
  chk env (c6.vout = 1) (Printf.sprintf "c+6: out=%x, the direct pin changes at edge c+6 (§3.3.7)" c6.vout);
  ignore (stop env : obs);
  (* wrap: WS = 0x10, WE = 0x12 (isa §2.2.3 L705) *)
  (* the PCs of the next n execute cycles (at most 4n + 20 cycles, so that a defect cannot hang the test) *)
  let pcs ~n =
    let rec go k budget acc =
      if k = 0 || budget = 0
      then List.rev acc
      else (
        let o = cycle env in
        if o.exec then go (k - 1) (budget - 1) (o.pc :: acc) else go k (budget - 1) acc)
    in
    go n ((4 * n) + 20) []
  in
  let show l = String.concat "," (List.map (Printf.sprintf "%x") l) in
  let run_from p ~n =
    set_pc env p;
    ignore (cycle ~op:Start env : obs);
    let l = pcs ~n in
    ignore (stop env : obs);
    l
  in
  env.b.ws <- 0x10;
  env.b.we <- 0x12;
  load env ~at:0x10 [ ldi 0 1; ldi 1 2; ldi 2 3; nop ];
  let l = run_from 0x10 ~n:8 in
  chk env (l = [ 0x10; 0x11; 0x12; 0x10; 0x11; 0x12; 0x10; 0x11 ]) ("WS 0x10, WE 0x12: PC sequence " ^ show l);
  (* a jump target is absolute, not wrapped (L707) *)
  load env ~at:0x11 [ jmp 5 0x13 ];
  let l = run_from 0x10 ~n:4 in
  chk env (l = [ 0x10; 0x11; 0x13; 0x14 ]) ("JMP to WE + 1 is not wrapped: " ^ show l);
  (* WAIT met with m = 01 at WE - 1 skips to next(next(p)) = WS (L706-707): WAIT ALWAYS m=01 = 0x4520 *)
  load env ~at:0x11 [ 0x4520 ];
  let l = run_from 0x10 ~n:3 in
  chk env (l = [ 0x10; 0x11; 0x10 ]) ("WAIT skip at WE - 1 wraps to WS: " ^ show l);
  (* WS > WE is legal, only the equality test (L709) *)
  env.b.ws <- 0x30;
  env.b.we <- 0x05;
  let l = run_from 0x04 ~n:4 in
  chk env (l = [ 0x04; 0x05; 0x30; 0x31 ]) ("WS 0x30 > WE 0x05: " ^ show l);
  (* reset values: plain sequential flow over the whole store (L708) *)
  env.b.ws <- 0;
  env.b.we <- 0xFF;
  let l = run_from 0xFE ~n:4 in
  chk env (l = [ 0xFE; 0xFF; 0x00; 0x01 ]) ("WS 0, WE 0xFF: " ^ show l);
  (* a wrap write in cycle t affects sequencing from t+1 (L710): change WE while running *)
  load env ~at:0x20 [ nop; nop; nop; nop; nop ];
  set_pc env 0x20;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let o = cycle env in
  chk env (o.pc = 0x20 && o.addr = 0x21) "running at 0x20";
  env.b.we <- 0x21;
  env.b.ws <- 0x20;
  let o = cycle env in
  chk env (o.pc = 0x21 && o.addr = 0x20) (Printf.sprintf "new WE in effect: pc=%x addr=%x" o.pc o.addr);
  ignore (stop env : obs);
  env.b.ws <- 0;
  env.b.we <- 0xFF;
  (* refetch cycles: ADDR = PC, REN = 1, whatever DOUT holds (§3.3.2 L1667, §3.3.6) *)
  for k = 1 to 20 do
    let p = Random.State.int env.rng 256 in
    set_pc env p;
    ignore (cycle ~op:Start env : obs);
    let o = cycle env in
    chk env (o.refetch && o.ren && o.addr = p && not o.retire) (Printf.sprintf "refetch %d: ren=%b addr=%x (PC %x)" k o.ren o.addr p);
    ignore (stop env : obs)
  done
;;

(* run control: isa §2.16 L1326-1362, §3.14.1-3.14.4 L2301-2353, §3.14.5 L2363-2366 *)
let group_run env =
  let o = cycle env in
  chk env (o.halted && o.run = 0 && (not o.step) && not o.ran) "after chip reset: HALTED, STEP 0, RAN 0 (§2.17)";
  load env ~at:0x20 [ nop; nop; nop; nop; nop; nop; nop; nop; nop; nop ];
  set_pc env 0x20;
  let o = cycle env in
  chk env (o.pc = 0x20) "PC written while HALTED (§2.15.5)";
  let h = cycle ~op:Start env in
  chk env ((not h.ran) && h.halted) "START cycle: RAN still 0";
  let h1 = cycle env in
  chk env (h1.run = 1 && h1.ran && not h1.step) "START: FETCH in h+1, RAN = 1 from h+1, STEP 0 (L1335, L1342-1344)";
  let h2 = cycle env in
  chk env (h2.run = 2 && h2.issue && h2.pc = 0x20) "START: RUN from h+2, the instruction at PC issues (§3.14.2)";
  (* START while running: never reaches a core (rejected), and a core ignores it *)
  let o = cycle ~op:Start env in
  let o2 = cycle env in
  chk env (o.run = 2 && o2.run = 2 && not o2.refetch) "START while running changes nothing";
  (* STOP while an instruction retires: completes, PC = NA, HALTED from h+1 (§3.14.4) *)
  let o = cycle ~op:Stop env in
  chk env o.retire "STOP cycle: a NOP retires";
  let o1 = cycle env in
  chk env (o1.halted && o1.pc = (o.pc + 1) land 0xFF && not o1.step)
    (Printf.sprintf "after STOP: halted=%b pc=%x (NA = %x)" o1.halted o1.pc ((o.pc + 1) land 0xFF));
  (* STOP while halted: no effect *)
  let p = o1.pc in
  let o = cycle ~op:Stop env in
  let o2 = cycle env in
  chk env (o.halted && o2.halted && o2.pc = p) "STOP while HALTED: no effect";
  (* STEP, 1-cycle instruction: STEP 1 in h+1, h+2; HALTED from h+3, PC = NA (§3.14.3 L2334) *)
  load env ~at:0x30 [ ldi 0 5; nop ];
  set_pc env 0x30;
  let h = cycle ~op:Step env in
  let h1 = cycle env in
  let h2 = cycle env in
  let h3 = cycle env in
  chk env
    (h.halted && h1.refetch && h1.step && h2.retire && h2.step && h3.halted && (not h3.step) && h3.pc = 0x31 && h3.x = 5)
    (Printf.sprintf "STEP 1-cycle: h1 refetch=%b step=%b; h2 retire=%b step=%b; h3 halted=%b step=%b pc=%x x=%d"
       h1.refetch h1.step h2.retire h2.step h3.halted h3.step h3.pc h3.x);
  (* STEP, stalling instruction: running with STEP = 1 until STOP (L2336) *)
  load env ~at:0x40 [ evtw 0x01; nop ];
  set_pc env 0x40;
  ignore (cycle ~op:Step env : obs);
  let ok = ref true in
  for _i = 1 to 10 do
    let o = cycle env in
    if o.halted || not o.step then ok := false
  done;
  chk env !ok "STEP on a stalled EVTW keeps the core running with STEP = 1";
  let o = stop env in
  chk env (o.halted && o.pc = 0x40 && not o.step) (Printf.sprintf "STOP ends the step: halted, pc=%x (the stalled word), STEP 0" o.pc);
  (* STEP again, the event arrives: the EVTW retires, HALTED with PC = NA *)
  ignore (cycle ~op:Step env : obs);
  idle env 4;
  ignore (cycle ~set:0x01 env : obs);
  let rec until_halted k =
    let o = cycle env in
    if o.halted || k > 10 then o else until_halted (k + 1)
  in
  let o = until_halted 0 in
  chk env (o.halted && o.pc = 0x41 && (not o.step) && o.evt = 1) (Printf.sprintf "stepped EVTW retires: pc=%x step=%b" o.pc o.step);
  (* PC write while running: not accepted by a core (only while HALTED, L1316) *)
  load env ~at:0x50 [ nop; nop; nop; nop; nop; nop ];
  set_pc env 0x50;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let o = host env 3 0xEE in
  let o1 = cycle env in
  chk env (o1.pc = (o.pc + 1) land 0xFF) (Printf.sprintf "PC write while running ignored: pc=%x" o1.pc);
  (* halt on divergence: like a STOP in that cycle (§3.14.5 L2363-2366) *)
  env.b.div_halt <- true;
  let o = cycle env in
  env.b.div_halt <- false;
  let o1 = cycle env in
  chk env (o.retire && o1.halted && o1.pc = (o.pc + 1) land 0xFF && not o1.step)
    (Printf.sprintf "div_halt: halted from t+1, pc=%x (NA)" o1.pc);
  (* div_halt during a step *)
  ignore (cycle ~clr:0xFF env : obs);
  set_pc env 0x40;
  ignore (cycle ~op:Step env : obs);
  ignore (cycle env : obs);
  env.b.div_halt <- true;
  ignore (cycle env : obs);
  env.b.div_halt <- false;
  let o = cycle env in
  chk env (o.halted && not o.step) "div_halt ends a step: STEP 0 (L2337)"
;;

(* per-core reset: isa §3.14.7 L2393-2400, §2.16 L1338 *)
let group_reset env =
  (* ILL via a trap *)
  load env ~at:0x60 [ 0x0000 ];
  set_pc env 0x60;
  ignore (cycle ~op:Start env : obs);
  idle env 3;
  load env
    ~at:0x50
    [ ldi 0 0x123; ldi 1 0x45; ldi 2 7; ldi 3 9; mov 2 0; setk 2 0xF 0x5; evts 0x02; evtw 0x80 ];
  set_pc env 0x50;
  ignore (cycle ~op:Start env : obs);
  idle env 12;
  let o = cycle env in
  chk env
    (o.stall && o.x = 0x123 && o.y = 0x45 && o.tr = 7 && o.osr = 9 && o.isr = 0x123 && o.vout = 5 && o.voe = 0xF
     && o.ill && o.evt = 2 && o.ran && o.stalling)
    "state built before RESET";
  let h = cycle ~op:Reset env in
  let o = cycle env in
  chk env
    (h.stall && o.halted && o.pc = 0 && o.x = 0 && o.y = 0 && o.tr = 0 && o.osr = 0 && o.osr_cnt = 0 && o.isr = 0
     && o.vout = 0 && o.voe = 0 && (not o.ill) && (not o.step) && (not o.stalling) && o.ran && o.evt = 2)
    (Printf.sprintf
       "RESET: halted=%b pc=%x x=%x y=%x tr=%x osr=%x isr=%x out=%x oe=%x ill=%b stalling=%b ran=%b evt=%x"
       o.halted o.pc o.x o.y o.tr o.osr o.isr o.vout o.voe o.ill o.stalling o.ran o.evt);
  (* RESET during a step: STEP 0 *)
  set_pc env 0x57;
  ignore (cycle ~op:Step env : obs);
  idle env 3;
  ignore (cycle ~op:Reset env : obs);
  let o = cycle env in
  chk env (o.halted && (not o.step) && o.pc = 0) "RESET during a step: HALTED, STEP 0, PC 0";
  (* the retiring instruction of the RESET cycle is discarded; DOUT loads as REN/ADDR say *)
  load env ~at:0x70 [ ldi 0 0x77; 0x1234 ];
  set_pc env 0x70;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let h = cycle ~op:Reset env in
  let o = cycle env in
  chk env (h.retire && h.ren && h.addr = 0x71 && o.x = 0 && o.pc = 0 && o.dout = 0x1234)
    (Printf.sprintf "RESET with LDI X retiring: x=%x pc=%x dout=%04x (DOUT loaded from ADDR(h) = 71)" o.x o.pc o.dout);
  (* EVTS in the RESET cycle is discarded *)
  load env ~at:0x78 [ evts 0x08 ];
  set_pc env 0x78;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let h = cycle ~op:Reset env in
  let o = cycle env in
  chk env (h.retire && h.evt_set = 0 && o.evt land 0x08 = 0)
    (Printf.sprintf "RESET discards EVTS: evt_set=%x evt=%x" h.evt_set o.evt);
  (* a trap in the RESET cycle: no ILL, no FW event *)
  load env ~at:0x7C [ 0xFFFF ];
  set_pc env 0x7C;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let h = cycle ~op:Reset env in
  let o = cycle env in
  chk env (h.trap && (not h.fw_trap) && (not o.ill) && o.halted && o.pc = 0) "RESET in a trap cycle discards ILL and the FW event";
  (* RESET while HALTED *)
  set_pc env 0x33;
  ignore (cycle ~op:Reset env : obs);
  let o = cycle env in
  chk env (o.halted && o.pc = 0 && o.ran) "RESET while HALTED: PC 0, RAN kept"
;;

(* traps: isa §2.13.1 L1096-1117, §3.14.5 L2354-2366, §3.3.6 L1715-1717, §4.21 L3615-3642 *)
let group_trap env =
  load env ~at:0x10 [ 0x0000; 0x4321 ];
  set_pc env 0x10;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let t = cycle env in
  let o = cycle env in
  chk env (t.trap && t.fw_trap && t.issue && (not t.retire) && (not t.stall) && t.ren && t.addr = 0x11)
    (Printf.sprintf "0x0000 trap cycle: trap=%b fw=%b ren=%b addr=%x (REN, ADDR of an issue cycle)" t.trap t.fw_trap t.ren t.addr);
  chk env (o.halted && o.pc = 0x10 && o.ill && (not o.step) && o.dout = 0x4321)
    (Printf.sprintf "after the trap: halted=%b pc=%x ill=%b dout=%04x (DOUT = mem[ADDR])" o.halted o.pc o.ill o.dout);
  (* resume re-traps (L1115) *)
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let t = cycle env in
  chk env (t.trap && t.pc = 0x10) "resume refetches the same word and traps again";
  ignore (cycle env : obs);
  (* FLAG_CLR: [2] clears ILL; [1:0] do not *)
  ignore (host env 4 0x3 : obs);
  let o = cycle env in
  chk env o.ill "FLAG_CLR [1:0] leaves ILL";
  ignore (host env 4 0x4 : obs);
  let o = cycle env in
  chk env (not o.ill) "FLAG_CLR [2] clears ILL";
  (* 0xFFFF *)
  load env ~at:0x20 [ 0xFFFF ];
  set_pc env 0x20;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let t = cycle env in
  chk env (t.trap && t.ren && t.addr = 0x21) "0xFFFF traps, REN = 1, ADDR = n1";
  ignore (cycle env : obs);
  (* illegal word matching a stall term (EVTW m = 0): REN = 0, DOUT keeps the word; not a stall (RD-81) *)
  load env ~at:0x30 [ 0xC700; 0x1111 ];
  set_pc env 0x30;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let t = cycle env in
  let o = cycle env in
  chk env (t.trap && (not t.ren) && (not t.stall) && o.dout = 0xC700 && o.halted && o.pc = 0x30 && not o.stalling)
    (Printf.sprintf "0xC700: trap=%b ren=%b stall=%b; next dout=%04x stalling=%b" t.trap t.ren t.stall o.dout o.stalling);
  (* an illegal JMP (c = TICK) with the source 1: ADDR = target, as in an issue cycle *)
  env.b.tickp <- true;
  load env ~at:0x38 [ 0x0055 ];
  load env ~at:0x55 [ 0x5A5A ];
  set_pc env 0x38;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let t = cycle env in
  let o = cycle env in
  env.b.tickp <- false;
  chk env (t.trap && t.ren && t.addr = 0x55 && o.dout = 0x5A5A && o.pc = 0x38)
    (Printf.sprintf "JMP TICK (illegal) with TICKP = 1: addr=%x, dout next=%04x, pc=%x" t.addr o.dout o.pc);
  (* no architectural effect: SETV with v outside m, MOV d = 5, EVTS m = 0 *)
  ignore (host env 0 0xAAAA : obs);
  ignore (host env 4 0x4 : obs);
  load env ~at:0x40 [ setk 0 1 1; setk 0 1 2 ];
  set_pc env 0x40;
  ignore (step_instr env : obs);
  let o = step_instr env in
  chk env (o.vout = 1 && o.ill && o.pc = 0x41) (Printf.sprintf "SETV v outside m traps without effect: out=%x" o.vout);
  load env ~at:0x48 [ 0xCF28; 0xCC00 ];
  ignore (host env 4 0x4 : obs);
  set_pc env 0x48;
  let o = step_instr env in
  chk env (o.x = 0xAAAA && o.ill) "MOV d = 5 traps without effect";
  ignore (host env 4 0x4 : obs);
  set_pc env 0x49;
  let o = step_instr env in
  chk env (o.evt = 0 && o.ill) "EVTS m = 0 traps without effect";
  (* a trap and a STOP in the same cycle: the trap takes full effect (§3.14.4 L2349) *)
  ignore (host env 4 0x4 : obs);
  set_pc env 0x10;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let t = cycle ~op:Stop env in
  let o = cycle env in
  chk env (t.trap && t.fw_trap && o.ill && o.halted && o.pc = 0x10) "trap with STOP in the same cycle: ILL, FW event, PC kept";
  (* a trap during a step: STEP 0 *)
  ignore (host env 4 0x4 : obs);
  set_pc env 0x10;
  let o = step_instr env in
  chk env (o.ill && (not o.step) && o.halted && o.pc = 0x10) "trap during a step: STEP 0";
  (* FLAG_CLR in the trap cycle: the event wins (isa §2.15.5) *)
  ignore (host env 4 0x4 : obs);
  set_pc env 0x10;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let t = cycle ~op:(Wr (4, 0x4)) env in
  let o = cycle env in
  chk env (t.trap && o.ill) "FLAG_CLR in the trap cycle: ILL = 1";
  (* every illegal word of a sample traps; legal ones do not *)
  let n_ill = ref 0 in
  for _i = 1 to 120 do
    let w = Random.State.int env.rng 0x10000 in
    if legal_name w = None
    then (
      incr n_ill;
      load env ~at:0x90 [ w ];
      ignore (host env 4 0x4 : obs);
      set_pc env 0x90;
      let o = step_instr env in
      chk env (o.ill && o.pc = 0x90) (Printf.sprintf "illegal %04x: ill=%b pc=%x" w o.ill o.pc))
  done;
  Check.covered (env.tag ^ " random illegal words") !n_ill
;;

(* monitors and stalling: isa §3.1.2 L1557-1576, §3.14.8 L2402-2412, RD-01, RD-80, RD-81 *)
let group_monitor env =
  let mon (o : obs) =
    Printf.sprintf "%d%d%d%d%d%d%d" (b2i o.refetch) (b2i o.issue) (b2i o.stall) (b2i o.retire) (b2i o.trap)
      (b2i o.hold) (b2i o.halted)
  in
  let want env (o : obs) m s what = chk env (mon o = m && o.stalling = s) (Printf.sprintf "%s: monitors %s stalling %b, want %s %b" what (mon o) o.stalling m s) in
  load env ~at:0x10 [ nop; evtw 0x01; nop; nop; nop ];
  set_pc env 0x10;
  (*                  refetch issue stall retire trap hold halted *)
  want env (cycle ~op:Start env) "0000001" false "h (START)";
  want env (cycle env) "1000000" false "h+1 refetch";
  want env (cycle env) "0101000" false "h+2 NOP issue+retire";
  want env (cycle env) "0110000" false "h+3 EVTW issue, stall";
  want env (cycle env) "0010000" true "h+4 stall, no issue";
  want env (cycle ~set:0x01 env) "0010000" true "h+5 stall (event set in this cycle)";
  want env (cycle env) "0001000" true "h+6 EVTW retires (no issue)";
  want env (cycle env) "0101000" false "h+7 NOP issue+retire";
  ignore (stop env : obs);
  (* STOP during a stall: stalling held while HALTED, cleared by the refetch *)
  ignore (cycle ~clr:0x01 env : obs);
  set_pc env 0x11;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  ignore (cycle env : obs);
  let o = cycle ~op:Stop env in
  chk env (o.stall && o.stalling) "stalled EVTW before STOP";
  let o = cycle env in
  want env o "0000001" true "halted after STOP during a stall: stalling held";
  want env (cycle env) "0000001" true "still halted";
  want env (cycle ~op:Start env) "0000001" true "START";
  want env (cycle env) "1000000" true "refetch (stalling still 1 in this cycle)";
  want env (cycle env) "0110000" false "EVTW issues again";
  ignore (stop env : obs);
  (* trap on a stall-matching illegal word: not a stall, stalling stays 0 (RD-81) *)
  load env ~at:0x20 [ 0xC700 ];
  set_pc env 0x20;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  want env (cycle env) "0100100" false "0xC700 trap cycle: issue, trap, no stall";
  want env (cycle env) "0000001" false "halted after the trap: stalling 0";
  ignore (host env 4 0x4 : obs);
  (* hold cycles: init_hold = 1 while running (§3.1.2 hold, §5.8 init_hold) *)
  load env ~at:0x30 [ nop; 0x0000; nop ];
  set_pc env 0x30;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let o = cycle env in
  chk env (o.retire && o.pc = 0x30) "NOP at 0x30 retires";
  env.b.init_hold <- true;
  for k = 1 to 3 do
    let o = cycle env in
    want env o "0000010" false (Printf.sprintf "hold %d with an illegal word in DOUT" k);
    chk env ((not o.ren) && o.pc = 0x31 && not o.fw_trap) "hold: REN = 0, PC held, no trap"
  done;
  env.b.init_hold <- false;
  want env (cycle env) "0100100" false "the illegal word traps after the hold (d+1)";
  ignore (cycle env : obs);
  ignore (host env 4 0x4 : obs);
  (* a stall interrupted by a hold: stalling cleared by the hold cycle *)
  load env ~at:0x38 [ evtw 0x02; nop ];
  set_pc env 0x38;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  ignore (cycle env : obs);
  let o = cycle env in
  chk env (o.stall && o.stalling) "EVTW stalled";
  env.b.init_hold <- true;
  want env (cycle env) "0000010" true "hold during a stall";
  env.b.init_hold <- false;
  want env (cycle env) "0110000" false "after the hold the EVTW issues again";
  ignore (stop env : obs)
;;

(* LDI, ALU: isa §4.6 L2915-2941, §4.7 L2943-2975, §2.3 L715-731 *)
let group_alu env =
  let steps l =
    List.iter
      (fun (w, f, what) ->
        load env ~at:0x10 [ w ];
        set_pc env 0x10;
        let o = step_instr env in
        chk env (f o) (Printf.sprintf "%04x %s: x=%04x y=%04x tr=%04x osr=%04x osr_cnt=%d" w what o.x o.y o.tr o.osr o.osr_cnt))
      l
  in
  steps
    [ 0x8008, (fun o -> o.x = 8), "LDI X,#8 -> 8"
    ; 0xA001, (fun o -> o.x = 9), "ADD X,#1 -> 9"
    ; 0x8FFF, (fun o -> o.y = 0x7FF), "LDI Y,#0x7FF"
    ; 0xAC01, (fun o -> o.y = 0x7FE), "SUB Y,#1 -> 0x7FE"
    ; 0xB380, (fun o -> o.x = 0), "AND X,#-128 (0xFF80) of 9 -> 0"
    ; 0xBBFF, (fun o -> o.x = 0xFFFF), "NOT X -> 0xFFFF"
    ; 0xB869, (fun o -> o.x = 0xFF96), "XOR X,#0x069 -> 0xFF96"
    ; 0x907D, (fun o -> o.tr = 125), "LDI TR,#125"
    ; 0x99FE, (fun o -> o.osr = 0x1FE && o.osr_cnt = 16), "LDI OSR,#0x1FE: OSR_CNT = THR = 16 (OSR_THR 0)"
    ; alu 0 0 0x200, (fun o -> o.x = 0xFD96), "ADD X,#-512"
    ; alu 1 0 0x200, (fun o -> o.x = 0xFF96), "SUB X,#-512"
    ; alu 0 1 0x1FF, (fun o -> o.y = 0x9FD), "ADD Y,#511"
    ; ldi 0 0, (fun o -> o.x = 0), "LDI X,#0"
    ; alu 1 0 1, (fun o -> o.x = 0xFFFF), "SUB X,#1 wraps mod 2^16"
    ; alu 0 0 1, (fun o -> o.x = 0), "ADD X,#1 wraps to 0"
    ; alu 2 1 0x3FF, (fun o -> o.y = 0x9FD), "AND Y,#-1 keeps Y"
    ; alu 3 1 0x155, (fun o -> o.y = 0x9FD lxor 0x155), "XOR Y,#0x155"
    ];
  env.b.osr_thr <- 5;
  steps [ 0x9800, (fun o -> o.osr = 0 && o.osr_cnt = 5), "LDI OSR,#0 with OSR_THR 5: OSR_CNT = 5" ];
  env.b.osr_thr <- 0;
  (* random LDI and ALU words, run continuously, against the transcription *)
  let words = List.init 64 (fun _ -> if Random.State.bool env.rng then 0x8000 lor Random.State.int env.rng 0x2000 else 0xA000 lor Random.State.int env.rng 0x2000) in
  load env ~at:0x40 (words @ [ jmp 5 0x40 ]);
  set_pc env 0x40;
  ignore (cycle ~op:Start env : obs);
  for _i = 1 to 2000 do
    if Random.State.int env.rng 50 = 0 then env.b.osr_thr <- Random.State.int env.rng 16;
    ignore (cycle env : obs)
  done;
  ignore (stop env : obs)
;;

(* DJNZ: isa §4.8 L2977-3000 *)
let group_djnz env =
  load env ~at:0x00 [ ldi 0 3; djnz 0x01; nop; jmp 5 0x03 ];
  set_pc env 0x00;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let trace = List.init 6 (fun _ -> cycle env) in
  let pcs = List.map (fun (o : obs) -> o.pc) trace and xs = List.map (fun (o : obs) -> o.x) trace in
  let show l = String.concat "," (List.map (Printf.sprintf "%x") l) in
  chk env (pcs = [ 0; 1; 1; 1; 2; 3 ] && xs = [ 0; 3; 2; 1; 0; 0 ])
    (Printf.sprintf "LDI X,#3; L: DJNZ X,L: pc %s, x %s (taken while X != 1; 3 iterations)" (show pcs) (show xs));
  ignore (stop env : obs);
  (* X = 0: taken, X wraps to 0xFFFF (L2990) *)
  load env ~at:0x10 [ djnz 0x80 ];
  ignore (host env 0 0 : obs);
  set_pc env 0x10;
  let o = step_instr env in
  chk env (o.pc = 0x80 && o.x = 0xFFFF) (Printf.sprintf "DJNZ with X = 0: pc=%x x=%x" o.pc o.x);
  (* X = 1: not taken, X = 0 *)
  ignore (host env 0 1 : obs);
  set_pc env 0x10;
  let o = step_instr env in
  chk env (o.pc = 0x11 && o.x = 0) (Printf.sprintf "DJNZ with X = 1: pc=%x x=%x" o.pc o.x);
  (* X = 2: taken *)
  ignore (host env 0 2 : obs);
  set_pc env 0x10;
  let o = step_instr env in
  chk env (o.pc = 0x80 && o.x = 1) (Printf.sprintf "DJNZ with X = 2: pc=%x x=%x" o.pc o.x);
  (* a write to X directly before DJNZ needs no bubble (L2993) *)
  load env ~at:0x20 [ ldi 0 1; djnz 0x90; nop ];
  set_pc env 0x20;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  ignore (cycle env : obs);
  let o = cycle env in
  chk env (o.pc = 0x21 && o.addr = 0x22) (Printf.sprintf "LDI X,#1; DJNZ: not taken (addr %x)" o.addr);
  ignore (stop env : obs)
;;

(* JMP and every condition: isa §4.2 L2662-2715, §5.4 L3935-3976, §2.9.2, §6.10.1 L5131-5146 *)
let group_jmp env =
  let n = ref 0 in
  let try_jmp ~c ~inv ~src what =
    load env ~at:0x10 [ jmp ~inv c 0x80 ];
    set_pc env 0x10;
    ignore (cycle ~op:Step env : obs);
    ignore (cycle env : obs);
    let o = cycle env in
    let taken = src <> inv in
    let want = if taken then 0x80 else 0x11 in
    incr n;
    chk env (o.retire && o.addr = want)
      (Printf.sprintf "JMP %s%d (%s, source %b): addr=%x want %x" (if inv then "!" else "") c what src o.addr want);
    ignore (cycle env : obs)
  in
  List.iter
    (fun inv ->
      try_jmp ~c:5 ~inv ~src:true "ALWAYS";
      (* XZ, YZ, XNEY from the registers *)
      List.iter
        (fun (xv, yv) ->
          ignore (host env 0 xv : obs);
          ignore (host env 1 yv : obs);
          try_jmp ~c:6 ~inv ~src:(xv = 0) "XZ";
          try_jmp ~c:7 ~inv ~src:(yv = 0) "YZ";
          try_jmp ~c:8 ~inv ~src:(xv <> yv) "XNEY")
        [ 0, 0; 0, 5; 7, 7; 7, 8; 0x8000, 0 ];
      (* P0-P3 *)
      List.iter
        (fun v ->
          env.b.vis <- v;
          for k = 0 to 3 do
            try_jmp ~c:(9 + k) ~inv ~src:(bit v k) (Printf.sprintf "P%d vis %x" k v)
          done)
        [ 0x0; 0xF; 0x5; 0xA ];
      env.b.vis <- 0;
      try_jmp ~c:13 ~inv ~src:false "BITC (0: no insert exists in D1)";
      (* flags 17-23 *)
      let flag c set name =
        List.iter
          (fun v ->
            set v;
            try_jmp ~c ~inv ~src:v name;
            set false)
          [ false; true ]
      in
      flag 17 (fun v -> env.b.crcok <- v) "CRCOK";
      flag 18 (fun v -> env.b.stufferr <- v) "STUFFERR";
      flag 19 (fun v -> env.b.pkteop <- v) "PKTEOP";
      flag 20 (fun v -> env.b.bareeop <- v) "BAREEOP";
      flag 21 (fun v -> env.b.underrun <- v) "UNDERRUN";
      flag 22 (fun v -> env.b.overrun <- v) "OVERRUN";
      flag 23 (fun v -> env.b.tout <- v) "TOUT";
      (* EV0-EV7 *)
      for k = 0 to 7 do
        ignore (cycle ~set:(1 lsl k) env : obs);
        try_jmp ~c:(24 + k) ~inv ~src:true (Printf.sprintf "EV%d set" k);
        ignore (cycle ~clr:0xFF ~set:(0xFF lxor (1 lsl k)) env : obs);
        try_jmp ~c:(24 + k) ~inv ~src:false (Printf.sprintf "EV%d clear, others set" k);
        ignore (cycle ~clr:0xFF env : obs)
      done)
    [ false; true ];
  (* J, K, SE0 (isa §6.10.1 L5135-5140: a = VIS[VP_A], b = VIS[VP_B]; J = (0,1), K = (1,0), SE0 = (0,0)) *)
  List.iter
    (fun (pa, pb) ->
      env.b.vp_a <- pa;
      env.b.vp_b <- pb;
      for v = 0 to 15 do
        env.b.vis <- v;
        let a = bit v pa
        and b = bit v pb in
        try_jmp ~c:14 ~inv:false ~src:((not a) && b) (Printf.sprintf "J vp_a %d vp_b %d vis %x" pa pb v);
        try_jmp ~c:15 ~inv:false ~src:(a && not b) (Printf.sprintf "K vp_a %d vp_b %d vis %x" pa pb v);
        try_jmp ~c:16 ~inv:false ~src:((not a) && not b) (Printf.sprintf "SE0 vp_a %d vp_b %d vis %x" pa pb v)
      done)
    [ 0, 1; 1, 0; 2, 3; 3, 0 ];
  env.b.vis <- 0;
  env.b.vp_a <- 0;
  env.b.vp_b <- 0;
  (* the canonical NOP 0x2500 never jumps (§2.9.2) *)
  load env ~at:0x10 [ 0x2500 ];
  set_pc env 0x10;
  let o = step_instr env in
  chk env (o.pc = 0x11) "0x2500 (JMP NEVER) falls through";
  Check.covered (env.tag ^ " JMP evaluations") !n
;;

(* MOV, EXT: isa §4.15 L3273-3314, §4.14 L3253-3271 *)
let group_mov env =
  let steps l =
    List.iter
      (fun (w, f, what) ->
        load env ~at:0x10 [ w ];
        set_pc env 0x10;
        let o = step_instr env in
        chk env (f o)
          (Printf.sprintf "%04x %s: x=%04x y=%04x isr=%04x isr_cnt=%d osr=%04x osr_cnt=%d tr=%04x" w what o.x o.y o.isr
             o.isr_cnt o.osr o.osr_cnt o.tr))
      l
  in
  ignore (host env 0 0x1234 : obs);
  ignore (host env 1 0xBEEF : obs);
  env.b.pidreg <- 0xA5;
  steps
    [ 0xCF05, (fun o -> o.x = 0x00A5), "MOV X,PIDREG (zero-extended)"
    ; 0xCF10, (fun o -> o.isr = 0xA5 && o.isr_cnt = 0 && not o.bitc), "MOV ISR,X: ISR_CNT 0, BITC 0"
    ; 0xCF21, (fun o -> o.tr = 0xBEEF), "MOV TR,Y"
    ; mov 3 1, (fun o -> o.osr = 0xBEEF && o.osr_cnt = 16), "MOV OSR,Y: OSR_CNT = THR (16)"
    ; mov 1 4, (fun o -> o.y = 0xBEEF), "MOV Y,TR"
    ; mov 0 2, (fun o -> o.x = 0xA5), "MOV X,ISR"
    ; mov 4 0, (fun o -> o.tr = 0xA5), "MOV TR,X"
    ];
  env.b.osr_thr <- 7;
  steps [ mov 3 3, (fun o -> o.osr = 0xBEEF && o.osr_cnt = 7), "MOV OSR,OSR refills OSR_CNT (THR 7)" ];
  env.b.osr_thr <- 0;
  ignore (host env 0 0xFFFF : obs);
  steps
    [ mov 2 0, (fun o -> o.isr = 0xFFFF), "MOV ISR,X"
    ; 0xCE0A, (fun o -> o.x = 0x07FF && o.isr = 0xFFFF && o.isr_cnt = 0), "EXT X,11 -> 0x07FF, ISR unchanged"
    ; 0xCE1F, (fun o -> o.y = 0xFFFF), "EXT Y,16 -> 0xFFFF"
    ; ext 0 0, (fun o -> o.x = 1), "EXT X,1 -> 1"
    ];
  ignore (host env 0 0xA5A5 : obs);
  steps
    [ mov 2 0, (fun o -> o.isr = 0xA5A5), "MOV ISR,X (0xA5A5)"
    ; ext 1 3, (fun o -> o.y = 5), "EXT Y,4 -> 5"
    ; ext 0 7, (fun o -> o.x = 0xA5), "EXT X,8 -> 0xA5"
    ; ext 0 14, (fun o -> o.x = 0x25A5), "EXT X,15 -> 0x25A5"
    ; mov 2 2, (fun o -> o.isr = 0xA5A5 && o.isr_cnt = 0), "MOV ISR,ISR (d = s legal)"
    ];
  (* every legal MOV and EXT word with random register values, run continuously *)
  let words =
    List.concat
      [ List.concat (List.init 5 (fun d -> List.init 6 (fun s -> mov d s)))
      ; List.init 32 (fun k -> ext (k / 16) (k mod 16))
      ; List.init 20 (fun _ -> ldi (Random.State.int env.rng 4) (Random.State.int env.rng 0x800))
      ]
  in
  let words = List.map snd (List.sort compare (List.map (fun w -> Random.State.bits env.rng, w) words)) in
  load env ~at:0x20 (words @ [ jmp 5 0x20 ]);
  set_pc env 0x20;
  ignore (cycle ~op:Start env : obs);
  for _i = 1 to 1500 do
    if Random.State.int env.rng 40 = 0 then env.b.pidreg <- Random.State.int env.rng 256;
    if Random.State.int env.rng 60 = 0 then env.b.osr_thr <- Random.State.int env.rng 16;
    ignore (cycle env : obs)
  done;
  ignore (stop env : obs)
;;

(* SETV, SETD, SETX: isa §4.13 L3208-3251 *)
let group_set env =
  let steps l =
    List.iter
      (fun (w, out, oe, what) ->
        load env ~at:0x10 [ w ];
        set_pc env 0x10;
        let o = step_instr env in
        chk env (o.vout = out && o.voe = oe) (Printf.sprintf "%04x %s: out=%x oe=%x, want %x %x" w what o.vout o.voe out oe))
      l
  in
  steps
    [ 0xC811, 0x1, 0x0, "SETV vp0=1"
    ; 0xC933, 0x1, 0x3, "SETD vp0=1, vp1=1"
    ; 0xCA44, 0x5, 0x7, "SETX vp2=1: out and oe"
    ; 0xC810, 0x4, 0x7, "SETV vp0=0"
    ; setk 0 0xF 0xA, 0xA, 0x7, "SETV #0xF,#0xA"
    ; setk 1 0x6 0x0, 0xA, 0x1, "SETD #0x6,#0"
    ; setk 2 0x8 0x0, 0x2, 0x9, "SETX #8,#0: out 0, oe 1"
    ; setk 2 0x6 0x4, 0x4, 0xF, "SETX #6,#4"
    ];
  (* every legal SET word, run continuously against the transcription *)
  let words = ref [] in
  for k = 0 to 2 do
    for m = 1 to 15 do
      for v = 0 to 15 do
        if v land lnot m = 0 then words := setk k m v :: !words
      done
    done
  done;
  let words = List.map snd (List.sort compare (List.map (fun w -> Random.State.bits env.rng, w) !words)) in
  load env ~at:0x00 (List.filteri (fun i _ -> i < 254) words @ [ jmp 5 0x00 ]);
  set_pc env 0x00;
  ignore (cycle ~op:Start env : obs);
  idle env 800;
  ignore (stop env : obs)
;;

(* EVTW, EVTS, EVTC and the chip EVT: isa §4.12 L3176-3206, §2.10 L1022-1033 *)
let group_evt env =
  let steps l =
    List.iter
      (fun (w, evt, what) ->
        load env ~at:0x10 [ w ];
        set_pc env 0x10;
        let o = step_instr env in
        chk env (o.evt = evt) (Printf.sprintf "%04x %s: evt=%02x, want %02x" w what o.evt evt))
      l
  in
  steps
    [ 0xCC80, 0x80, "EVTS ev7"
    ; 0xCD80, 0x00, "EVTC ev7"
    ; evts 0x0F, 0x0F, "EVTS #0x0F"
    ; evtc 0x05, 0x0A, "EVTC #0x05"
    ];
  (* set beats clear: an EVTC with a same-cycle set of the same bit by another writer *)
  load env ~at:0x20 [ evtc 0x80; evts 0x04 ];
  ignore (cycle ~set:0x80 env : obs);
  set_pc env 0x20;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let o = cycle ~set:0x80 env in
  let o1 = cycle ~clr:0x04 env in
  let o2 = cycle env in
  chk env (o.evt_clr = 0x80 && o1.evt land 0x80 = 0x80) (Printf.sprintf "EVTC ev7 with a same-cycle set: evt=%02x (set wins)" o1.evt);
  chk env (o1.evt_set = 0x04 && o2.evt land 0x04 = 0x04) (Printf.sprintf "EVTS ev2 with a same-cycle clear: evt=%02x" o2.evt);
  ignore (stop env : obs);
  ignore (cycle ~clr:0xFF env : obs);
  (* EVTW: stalls until (EVT AND m) != 0, retires in the first cycle in which that holds, clears nothing *)
  load env ~at:0x30 [ 0xC703; nop ];
  ignore (cycle ~set:0x0C env : obs);
  set_pc env 0x30;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let stalled = List.init 5 (fun _ -> cycle env) in
  chk env (List.for_all (fun (o : obs) -> o.stall && o.pc = 0x30) stalled) "EVTW ev0|ev1 stalls while EVT = 0x0C";
  let o = cycle ~set:0x02 env in
  chk env o.stall "EVTW: the event set in cycle t is seen from t+1";
  let o = cycle env in
  chk env (o.retire && o.evt = 0x0E) (Printf.sprintf "EVTW retires in t+1, no flag cleared: evt=%02x" o.evt);
  let o = cycle env in
  chk env (o.pc = 0x31 && o.evt = 0x0E) "after EVTW: EVT unchanged";
  ignore (stop env : obs);
  (* EVTW whose condition already holds: 1 cycle *)
  set_pc env 0x30;
  let o = step_instr env in
  chk env (o.pc = 0x31) "EVTW with the event already set retires at once";
  (* random EVT traffic against the transcription *)
  let words = List.init 60 (fun k ->
    let m = 1 + Random.State.int env.rng 255 in
    match k mod 3 with 0 -> evts m | 1 -> evtc m | _ -> evtw m) in
  load env ~at:0x40 (words @ [ jmp 5 0x40 ]);
  set_pc env 0x40;
  ignore (cycle ~op:Start env : obs);
  for _i = 1 to 1500 do
    let set = if Random.State.int env.rng 4 = 0 then Random.State.int env.rng 256 else 0 in
    let clr = if Random.State.int env.rng 4 = 0 then Random.State.int env.rng 256 else 0 in
    ignore (cycle ~set ~clr env : obs)
  done;
  ignore (stop env : obs)
;;

(* host write-register OP: isa §2.15.5 L1310-1323, §2.3 L729-731, RD-02 *)
let group_hostwr env =
  (* any time while HALTED: X, Y, TR from h+1 *)
  ignore (host env 0 0x1111 : obs);
  ignore (host env 1 0x2222 : obs);
  let h = host env 2 0x3333 in
  let o = cycle env in
  chk env (h.tr = 0 && o.x = 0x1111 && o.y = 0x2222 && o.tr = 0x3333) "host X, Y, TR while HALTED, effective from h+1";
  (* host write and a retiring firmware write to the same register: the host value (RD-02) *)
  load env ~at:0x00 [ ldi 0 0x11; ldi 1 0x22; mov 4 0; alu 0 1 1; djnz 0x40; nop; nop ];
  set_pc env 0x00;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let c0 = cycle ~op:(Wr (0, 0x5555)) env in
  let c1 = cycle ~op:(Wr (1, 0x6666)) env in
  let c2 = cycle ~op:(Wr (2, 0x7777)) env in
  chk env (c0.retire && c1.x = 0x5555 && c1.pc = 0x01) (Printf.sprintf "LDI X with host X: x=%04x (host wins), pc advances" c1.x);
  chk env (c1.retire && c2.y = 0x6666) (Printf.sprintf "LDI Y with host Y: y=%04x" c2.y);
  let c3 = cycle ~op:(Wr (0, 0x0001)) env in
  chk env (c2.retire && c3.tr = 0x7777) (Printf.sprintf "MOV TR,X with host TR: tr=%04x" c3.tr);
  (* host X while an ALU on Y retires: both writes happen *)
  let c4 = cycle env in
  chk env (c3.retire && c4.x = 1 && c4.y = 0x6667) (Printf.sprintf "host X with ADD Y,#1: x=%04x y=%04x" c4.x c4.y);
  (* DJNZ with X = 1 and a host write to X: X = host value, branch on the old X (not taken) *)
  let c5 = cycle env in
  chk env (c4.pc = 0x04 && c4.retire && c5.pc = 0x05) "DJNZ on X = 1 not taken";
  ignore (stop env : obs);
  ignore (host env 0 2 : obs);
  set_pc env 0x04;
  ignore (cycle ~op:Start env : obs);
  ignore (cycle env : obs);
  let d = cycle ~op:(Wr (0, 0x0100)) env in
  let o = cycle env in
  chk env (d.retire && o.x = 0x0100 && o.pc = 0x40) (Printf.sprintf "DJNZ X = 2 with host X 0x100: x=%04x pc=%x (taken on old X)" o.x o.pc);
  ignore (stop env : obs);
  (* PC: data[PCW-1:0] stored, the rest ignored (L1320-1322) *)
  set_pc env 0x1234;
  let o = cycle env in
  chk env (o.pc = 0x34) (Printf.sprintf "PC write 0x1234 stores 0x34: pc=%x" o.pc);
  (* other indices: no effect *)
  let before = cycle env in
  List.iter (fun k -> ignore (host env k 0xFFFF : obs)) [ 5; 6; 7 ];
  let after = cycle env in
  chk env (before.x = after.x && before.y = after.y && before.tr = after.tr && before.pc = after.pc && after.ill = before.ill)
    "write-register indices 5-7 change nothing";
  (* random host writes over a running random D1 program *)
  let words = List.init 40 (fun _ -> if Random.State.bool env.rng then ldi (Random.State.int env.rng 3) (Random.State.int env.rng 0x800) else alu (Random.State.int env.rng 4) (Random.State.int env.rng 2) (Random.State.int env.rng 0x400)) in
  load env ~at:0x80 (words @ [ mov 4 1; jmp 5 0x80 ]);
  set_pc env 0x80;
  ignore (cycle ~op:Start env : obs);
  for _i = 1 to 1500 do
    let op = if Random.State.int env.rng 3 = 0 then Wr (Random.State.int env.rng 8, Random.State.int env.rng 0x10000) else No_op in
    ignore (cycle ~op env : obs)
  done;
  ignore (stop env : obs)
;;

(* random: every D1 feature at once *)
let group_random env =
  let rng = env.rng in
  let pick l = List.nth l (Random.State.int rng (List.length l)) in
  (* step D2: the TX head (PULL) from a second generator, so that the D1 stimulus of [rng] is unchanged *)
  let rng_d2 = Random.State.make [| 0xD2; env.cyc |] in
  let rng_f1 = Random.State.make [| 0xF1; env.cyc |] in
  (* W4-F step F2: the packet engine's ISR strobes from a fourth generator (the D1, D2, F1 stimulus unchanged) *)
  let rng_f2 = Random.State.make [| 0xF2; env.cyc |] in
  let f2_lost = ref 0
  and f2_eins = ref 0 in
  let word () =
    match Random.State.int rng 20 with
    | 0 | 1 -> ldi (Random.State.int rng 4) (Random.State.int rng 0x800)
    | 2 | 3 -> alu (Random.State.int rng 4) (Random.State.int rng 2) (Random.State.int rng 0x400)
    | 4 -> djnz (Random.State.int rng 256)
    | 5 | 6 -> jmp ~inv:(Random.State.bool rng) (5 + Random.State.int rng 27) (Random.State.int rng 256)
    | 7 | 8 -> mov (Random.State.int rng 5) (Random.State.int rng 6)
    | 9 -> ext (Random.State.int rng 2) (Random.State.int rng 16)
    | 10 | 11 ->
      let m = 1 + Random.State.int rng 15 in
      setk (Random.State.int rng 3) m (Random.State.int rng 16 land m)
    | 12 -> evts (1 + Random.State.int rng 255)
    | 13 -> evtc (1 + Random.State.int rng 255)
    | 14 -> evtw (1 + Random.State.int rng 255)
    | 15 -> pick [ 0x0000; 0xFFFF; 0xC700; 0xCF28; 0x0055 ]
    | 16 -> 0x4000 lor Random.State.int rng 0x4000 (* WAIT, INBC, ASSERT space *)
    | 17 -> 0xC400 lor Random.State.int rng 0x300 (* OUTB, INB, PULLPUSH *)
    | 18 -> Random.State.int rng 0x10000
    | _ -> nop
  in
  for a = 0 to 255 do
    write_word env a (word ())
  done;
  (* W4-F step F1: CTL bank 0 and OUTB, INB, INBC with side-sets at some addresses, from [rng_f1] *)
  let ss () = if Random.State.bool rng_f1 then None else Some (Random.State.int rng_f1 4, Random.State.bool rng_f1, Random.State.bool rng_f1) in
  for a = 0 to 255 do
    if Random.State.int rng_f1 8 = 0
    then (
      let w =
        match Random.State.int rng_f1 4 with
        | 0 -> ctl 0 (1 + Random.State.int rng_f1 31)
        | 1 -> outb ?ss:(ss ()) (Random.State.int rng_f1 4)
        | 2 -> inb ?ss:(ss ()) (Random.State.int rng_f1 4)
        | _ -> inbc ~inv:(Random.State.bool rng_f1) ?ss:(ss ()) (5 + Random.State.int rng_f1 27)
      in
      write_word env a w)
  done;
  let classes = Hashtbl.create 16 in
  let f1_txh = ref 0
  and f1_apull = ref 0
  and f1_apush = ref 0
  and f1_under = ref 0 in
  let traps = ref 0
  and stalls = ref 0
  and steps_done = ref 0
  and resets = ref 0
  and wrs = ref 0
  and wraps = ref 0 in
  for _i = 1 to 20000 do
    let b = env.b in
    if Random.State.int rng 20 = 0 then b.vis <- Random.State.int rng 16;
    if Random.State.int rng 20 = 0 then b.vis_prev <- Random.State.int rng 16;
    if Random.State.int rng 400 = 0
    then (
      b.ws <- Random.State.int rng 256;
      b.we <- Random.State.int rng 256);
    if Random.State.int rng 300 = 0 then b.osr_thr <- Random.State.int rng 16;
    if Random.State.int rng 300 = 0
    then (
      b.vp_a <- Random.State.int rng 4;
      b.vp_b <- Random.State.int rng 4);
    let flip () = Random.State.int rng 10 = 0 in
    if Random.State.int rng_d2 10 = 0 then b.tx_head <- Random.State.int rng_d2 0x10000;
    if flip () then b.txne <- not b.txne;
    if flip () then b.rxnf <- not b.rxnf;
    if flip () then b.tx_empty_b <- not b.tx_empty_b;
    if flip () then b.rx_full_b <- not b.rx_full_b;
    if flip () then b.underrun <- not b.underrun;
    if flip () then b.overrun <- not b.overrun;
    if flip () then b.texp <- not b.texp;
    if flip () then b.tout <- not b.tout;
    if flip () then b.tickp <- not b.tickp;
    if flip () then b.outb_blk <- not b.outb_blk;
    if flip () then b.inb_blk <- not b.inb_blk;
    if flip () then b.crcok <- not b.crcok;
    if flip () then b.stufferr <- not b.stufferr;
    if flip () then b.pkteop <- not b.pkteop;
    if flip () then b.bareeop <- not b.bareeop;
    if Random.State.int rng 50 = 0 then b.pidreg <- Random.State.int rng 256;
    (* W4-F step F1: the new inputs from a third generator, so that the D1/D2 stimulus of [rng] is unchanged *)
    let f1 n = Random.State.int rng_f1 n = 0 in
    if f1 200 then b.isr_thr <- Random.State.int rng_f1 16;
    if f1 100 then b.osr_dir <- not b.osr_dir;
    if f1 100 then b.isr_dir <- not b.isr_dir;
    if f1 60 then b.autopull <- not b.autopull;
    if f1 60 then b.autopush <- not b.autopush;
    if f1 30 then b.tx_idle <- not b.tx_idle;
    if f1 80 then b.tx_en <- not b.tx_en;
    if f1 80 then b.rx_en <- not b.rx_en;
    if f1 5 then b.rxbit <- not b.rxbit;
    b.eng_out_we <- (if f1 6 then Random.State.int rng_f1 16 else 0);
    if f1 3 then b.eng_out_val <- Random.State.int rng_f1 16;
    b.eng_oe_we <- (if f1 10 then Random.State.int rng_f1 16 else 0);
    if f1 3 then b.eng_oe_val <- Random.State.int rng_f1 16;
    let f2 n = Random.State.int rng_f2 n = 0 in
    b.eng_ins <- f2 5;
    b.eng_ins_bit <- Random.State.bool rng_f2;
    b.eng_clr <- f2 40;
    b.eng_close <- f2 40;
    b.eng_push <- f2 25;
    b.div_halt <- Random.State.int rng 300 = 0;
    b.init_hold <- Random.State.int rng 40 = 0;
    let halted = env.st.qrun = 0 in
    let op =
      match Random.State.int rng (if halted then 8 else 200) with
      | 0 | 1 | 2 -> if halted then Start else No_op
      | 3 -> if halted then Step else Stop
      | 4 -> Reset
      | 5 | 6 -> Wr (Random.State.int rng 8, Random.State.int rng 0x10000)
      | 7 -> Stop
      | _ -> No_op
    in
    let set = if Random.State.int rng 8 = 0 then Random.State.int rng 256 else 0 in
    let clr = if Random.State.int rng 8 = 0 then Random.State.int rng 256 else 0 in
    if env.st.qrun = 2 && env.st.qpc = b.we then incr wraps;
    let o = cycle ~op ~set ~clr env in
    if o.retire
    then (
      match legal_name o.dout with
      | Some n -> Hashtbl.replace classes n (1 + Option.value (Hashtbl.find_opt classes n) ~default:0)
      | None -> ());
    if o.trap then incr traps;
    if o.txh_wr then incr f1_txh;
    if o.apull then incr f1_apull;
    if o.apush then incr f1_apush;
    if o.txh_wr && o.txh_idle then incr f1_under;
    if o.fw_lost then incr f2_lost;
    if b.eng_ins && o.retire then incr f2_eins;
    if o.stall then incr stalls;
    if o.step && o.retire then incr steps_done;
    (match op with
     | Reset -> incr resets
     | Wr _ -> incr wrs
     | _ -> ())
  done;
  List.iter
    (fun n -> Check.covered (Printf.sprintf "%s retired %s" env.tag n) (Option.value (Hashtbl.find_opt classes n) ~default:0))
    [ "LDI"; "ALU"; "DJNZ"; "JMP"; "MOV"; "EXT"; "SETV"; "SETD"; "SETX"; "EVTS"; "EVTC"; "EVTW"; "OUTB"; "INB"
    ; "INBC"; "CTL" ];
  Check.covered (env.tag ^ " OUTB to the engine (txh_wr)") !f1_txh;
  Check.covered (env.tag ^ " autopull OUTBs") !f1_apull;
  Check.covered (env.tag ^ " autopushes") !f1_apush;
  Check.covered (env.tag ^ " underrun OUTBs to the engine") !f1_under;
  Check.covered (env.tag ^ " firmware actions lost to the engine (fw_lost)") !f2_lost;
  Check.covered (env.tag ^ " engine inserts in a retire cycle") !f2_eins;
  Check.covered (env.tag ^ " traps") !traps;
  Check.covered (env.tag ^ " stall cycles") !stalls;
  Check.covered (env.tag ^ " stepped retires") !steps_done;
  Check.covered (env.tag ^ " per-core resets") !resets;
  Check.covered (env.tag ^ " host writes") !wrs;
  Check.covered (env.tag ^ " execute cycles at WRAP_END") !wraps
;;

(* shift: W4-F step F1 (hw/README.md 18.4; isa §2.4 L750-817, §4.3 INBC, §4.9 OUTB, §4.10 INB, §4.17 CTL, §5.3 item 5,
   §3.9.3): the OSR and ISR rules with literal values, autopull and its underrun, autopush, the routing to the engine,
   the side-sets of OUTB, INB, INBC and the latch priority RESET, side-set, direct write, engine write, hold *)
let group_shift env =
  let b = env.b in
  (* STEP one word at 0x10 from the halted core; every cycle's obs, newest first (bounded: 60 cycles) *)
  let step_all w =
    load env ~at:0x10 [ w ];
    set_pc env 0x10;
    let l = ref [ cycle ~op:Step env ] in
    let rec go k =
      let o = cycle env in
      l := o :: !l;
      if not (o.halted || k > 60) then go (k + 1)
    in
    go 0;
    !l
  in
  let run1 w = ignore (step_all w : obs list) in
  let st what ?out ?osr ?cnt ?isr ?icnt ?bitc () =
    let s = env.st in
    let ok =
      Option.fold ~none:true ~some:(( = ) s.qout) out
      && Option.fold ~none:true ~some:(( = ) s.qosr) osr
      && Option.fold ~none:true ~some:(( = ) s.qosr_cnt) cnt
      && Option.fold ~none:true ~some:(( = ) s.qisr) isr
      && Option.fold ~none:true ~some:(( = ) s.qisr_cnt) icnt
      && Option.fold ~none:true ~some:(( = ) s.qbitc) bitc
    in
    chk env ok
      (Printf.sprintf "%s: out %x osr %04x osr_cnt %d isr %04x isr_cnt %d bitc %b" what s.qout s.qosr s.qosr_cnt s.qisr
         s.qisr_cnt s.qbitc)
  in
  let clr_osr = ctl 0 0x08
  and clr_isr = ctl 0 0x04 in
  (* OSR (§2.4): LSB first sends OSR[0], OSR >> 1; MSB first sends OSR[THR-1], OSR << 1; OSR_CNT - 1 *)
  b.osr_thr <- 12;
  run1 (ldi 3 0x5A3);
  st "LDI OSR, #0x5A3 (OSR_THR 12)" ~osr:0x5A3 ~cnt:12 ();
  run1 (outb 1);
  st "OUTB vp1, LSB first: OSR[0] = 1" ~out:0x2 ~osr:0x2D1 ~cnt:11 ();
  b.osr_dir <- true;
  run1 (outb 1);
  st "OUTB vp1, MSB first: OSR[11] of 0x2D1 = 0" ~out:0x0 ~osr:0x5A2 ~cnt:10 ();
  b.osr_thr <- 8;
  run1 (outb 3);
  st "OUTB vp3, MSB first, OSR_THR 8: OSR[7] of 0x5A2 = 1" ~out:0x8 ~osr:0xB44 ~cnt:9 ();
  (* CTL CLR_OSR; OSR_CNT stays 0 without autopull (max(CNT - 1, 0)) *)
  b.osr_dir <- false;
  run1 clr_osr;
  st "CTL CLR_OSR" ~osr:0 ~cnt:0 ();
  run1 (outb 0);
  st "OUTB at OSR_CNT 0 without AUTOPULL" ~out:0x8 ~osr:0 ~cnt:0 ();
  (* AUTOPULL at OSR_CNT 0 with the TX FIFO not empty: OSR <- head, OSR_CNT <- THR (0 = 16), then the bit *)
  b.autopull <- true;
  b.txne <- true;
  b.tx_head <- 0x8001;
  b.osr_thr <- 0;
  let l = step_all (outb 2) in
  chk env (List.exists (fun o -> o.apull) l) "autopull OUTB: apull";
  st "autopull OUTB vp2" ~out:0xC ~osr:0x4000 ~cnt:15 ();
  (* NOSTALL underrun (TX FIFO empty, not stalled): OSR, OSR_CNT unchanged, the bit is TX_IDLE *)
  run1 clr_osr;
  b.txne <- false;
  b.tx_idle <- true;
  let l = step_all (outb 1) in
  chk env (List.exists (fun o -> o.apull) l) "underrun OUTB: apull (the FIFO sets UNDERRUN)";
  st "underrun OUTB vp1: TX_IDLE" ~out:0xE ~osr:0 ~cnt:0 ();
  (* routing: v = VP_A with TX_EN goes to the engine (txh_wr), the latch is not written; another v is direct *)
  b.autopull <- false;
  b.tx_en <- true;
  b.vp_a <- 1;
  run1 (ldi 3 0x003);
  let l = step_all (outb 1) in
  chk env (List.exists (fun o -> o.txh_wr && o.txh_bit && not o.txh_idle) l) "OUTB VP_A with TX_EN: txh_wr, bit 1";
  st "OUTB to the engine: latch unchanged" ~out:0xE ~osr:0x001 ~cnt:15 ();
  let l = step_all (outb 0) in
  chk env (not (List.exists (fun o -> o.txh_wr) l)) "OUTB vp0 with VP_A = 1: no txh_wr";
  st "OUTB vp0 direct: out[0] = 1" ~out:0xF ~osr:0 ~cnt:14 ();
  b.autopull <- true;
  b.tx_idle <- false;
  run1 clr_osr;
  let l = step_all (outb 1) in
  chk env (List.exists (fun o -> o.txh_wr && o.txh_idle && not o.txh_bit) l) "underrun to the engine: kind IDLE, TX_IDLE 0";
  b.autopull <- false;
  b.tx_en <- false;
  (* ISR (§2.4): INB v takes RXBIT on VP_B with RX_EN, else VIS[v]; INBC its condition; LSB first ISR[cnt] <- b *)
  b.rx_en <- true;
  b.vp_b <- 2;
  b.rxbit <- true;
  b.vis <- 0;
  b.isr_thr <- 4;
  run1 clr_isr;
  st "CTL CLR_ISR" ~isr:0 ~icnt:0 ~bitc:false ();
  run1 (inb 2);
  run1 (inb 3);
  st "INB vp2 (RXBIT 1), INB vp3 (VIS 0)" ~isr:0x1 ~icnt:2 ~bitc:false ();
  b.rx_en <- false;
  run1 (inb 2);
  run1 (inbc c_always);
  st "INB vp2 without RX_EN (VIS 0), INBC ALWAYS: the 4th insert sets BITC (ISR_THR 4)" ~isr:0x9 ~icnt:4 ~bitc:true ();
  b.isr_dir <- true;
  b.isr_thr <- 0;
  run1 (inb 2);
  st "INB MSB first: ISR << 1 | 0" ~isr:0x12 ~icnt:5 ~bitc:false ();
  (* AUTOPUSH: the triggering insert pushes the inserted ISR, ISR and ISR_CNT <- 0, BITC 1 *)
  b.isr_dir <- false;
  b.isr_thr <- 2;
  b.autopush <- true;
  b.rx_en <- true;
  run1 clr_isr;
  run1 (inbc c_always);
  let l = step_all (inb 2) in
  chk env (List.exists (fun o -> o.apush && o.apush_word = 0x3) l) "autopush of 0b11";
  st "after the autopush" ~isr:0 ~icnt:0 ~bitc:true ();
  (* a full ISR (ISR_CNT 16, LSB first) discards the bit; BITC 0 *)
  b.autopush <- false;
  b.isr_thr <- 0;
  b.rx_en <- false;
  run1 clr_isr;
  for _k = 1 to 16 do
    run1 (inbc c_always)
  done;
  st "16 inserts" ~isr:0xFFFF ~icnt:16 ~bitc:true ();
  run1 (inb 0);
  st "insert into a full ISR" ~isr:0xFFFF ~icnt:16 ~bitc:false ();
  (* side-sets of OUTB, INB, INBC (e = d[4], s = d[3:0]: vpin s[3:2], kind s[1], level s[0]) *)
  run1 (outb ~ss:(3, true, true) 2);
  chk env (env.st.qoe land 0x8 <> 0) "OUTB side-set: oe[3] = 1";
  run1 (inb ~ss:(1, false, false) 0);
  chk env (env.st.qout land 0x2 = 0) "INB side-set: out[1] = 0";
  run1 (inbc ~ss:(1, false, true) c_always);
  chk env (env.st.qout land 0x2 <> 0) "INBC side-set: out[1] = 1";
  (* priority per bit: the side-set beats the direct OUTB write of the same vpin *)
  run1 (ldi 3 0x001);
  run1 (outb ~ss:(0, false, false) 0);
  chk env (env.st.qout land 0x1 = 0) "OUTB vp0 bit 1 with side-set out[0] <- 0: the side-set wins";
  (* the direct write beats the engine's in the same cycle; the engine's beats hold *)
  b.eng_out_we <- 0xF;
  b.eng_out_val <- 0x0;
  (* the engine keeps writing in the halted cycles after the retire: read the latch in the first halted cycle *)
  let o = List.hd (step_all (setk 0 0x3 0x3)) in
  chk env (o.vout = 0x3) (Printf.sprintf "SETV #3,#3 against an engine write of 0: out %x (want 3)" o.vout);
  b.eng_out_we <- 0x0;
  b.eng_oe_we <- 0x5;
  b.eng_oe_val <- 0x5;
  let o = List.hd (step_all (setk 1 0x1 0x0)) in
  chk env (o.voe land 0x5 = 0x4) (Printf.sprintf "SETD vp0 <- 0 against an engine oe write: oe %x" o.voe);
  b.eng_oe_we <- 0x0;
  (* the per-core RESET OP beats the engine write *)
  b.eng_out_we <- 0xF;
  b.eng_out_val <- 0xF;
  idle env 2;
  chk env (env.st.qout = 0xF) "an engine write while halted";
  ignore (cycle ~op:Reset env : obs);
  b.eng_out_we <- 0;
  let o = cycle env in
  chk env (o.vout = 0) "RESET beats the engine write"
;;

(* W4-F step F2 (hw/README.md 18.10.7; isa §2.4 same-cycle table L776-789, RD-14): the packet engine's ISR actions
   (eng_ins with eng_ins_bit, eng_clr, eng_close, eng_push) against the firmware's in the retire cycle, with literal
   values. The engine comes first: INB, INBC and PUSH retiring with any engine action are not performed; MOV ISR and
   CTL CLR_ISR retiring with an engine clear or a close are not performed; each loss is fw_lost (OVERRUN in the FIFO).
   With an engine insert alone, MOV ISR / CLR_ISR clear first and the engine's bit goes into src / 0 at ISR_CNT 0. *)
let group_pktisr env =
  let b = env.b in
  let quiet () =
    b.eng_ins <- false;
    b.eng_ins_bit <- false;
    b.eng_clr <- false;
    b.eng_close <- false;
    b.eng_push <- false
  in
  (* STEP one word at 0x10 from the halted core; [eng] sets the engine strobes for the retire cycle only (that cycle
     found from the transcription with the strobes off: they do not change it); bounded: 60 cycles. Returns the obs of
     the retire cycle. *)
  let step_with ?(eng = quiet) w =
    load env ~at:0x10 [ w ];
    set_pc env 0x10;
    let ret = ref None in
    let one op =
      quiet ();
      let want, _ = ref_cycle env.st b op ~set:0 ~clr:0 ~mem:env.mem in
      if want.retire then eng ();
      let o = cycle ~op env in
      quiet ();
      if o.retire then ret := Some o;
      o
    in
    (* as step_all of group shift: the STEP cycle, then cycles until the first halted one (at least one) *)
    ignore (one Step : obs);
    let rec go k =
      let o = one No_op in
      if o.halted || k > 60 then o else go (k + 1)
    in
    let last = go 0 in
    match !ret with
    | Some o -> o
    | None ->
      chk env false (Printf.sprintf "word %04x: no retire within 60 cycles" w);
      last
  in
  let ins bit () =
    b.eng_ins <- true;
    b.eng_ins_bit <- bit
  in
  let st what ~lost (o : obs) ~isr ~icnt ~bitc =
    let s = env.st in
    chk
      env
      (s.qisr = isr && s.qisr_cnt = icnt && s.qbitc = bitc && o.fw_lost = lost)
      (Printf.sprintf
         "%s: isr %04x isr_cnt %d bitc %b fw_lost %b (want %04x %d %b %b)"
         what
         s.qisr
         s.qisr_cnt
         s.qbitc
         o.fw_lost
         isr
         icnt
         bitc
         lost)
  in
  let clr_isr = ctl 0 0x04 in
  (* ISR_THR 0 (16), LSB first, no AUTOPUSH, RX_EN 0; VIS[0] = 1: INB vp0 inserts 1 *)
  b.isr_thr <- 0;
  b.isr_dir <- false;
  b.autopush <- false;
  b.rx_en <- false;
  b.vis <- 0x1;
  st "CTL CLR_ISR" ~lost:false (step_with clr_isr) ~isr:0 ~icnt:0 ~bitc:false;
  st "an engine insert of 1 alone (NOP retiring)" ~lost:false (step_with ~eng:(ins true) nop) ~isr:0x1 ~icnt:1 ~bitc:false;
  st
    "INB vp0 (VIS 1) with an engine insert of 0: the engine's bit, the INB lost"
    ~lost:true
    (step_with ~eng:(ins false) (inb 0))
    ~isr:0x1
    ~icnt:2
    ~bitc:false;
  st
    "INBC ALWAYS (1) with an engine insert of 0: the engine's bit, the INBC lost"
    ~lost:true
    (step_with ~eng:(ins false) (inbc c_always))
    ~isr:0x1
    ~icnt:3
    ~bitc:false;
  st
    "PUSH ISR with an engine insert of 1: the push lost (ISR not cleared), the bit inserted"
    ~lost:true
    (step_with ~eng:(ins true) (push 0))
    ~isr:0x9
    ~icnt:4
    ~bitc:false;
  st
    "PUSH X with an engine status push: the firmware push lost, ISR unchanged"
    ~lost:true
    (step_with ~eng:(fun () -> b.eng_push <- true) (push 1))
    ~isr:0x9
    ~icnt:4
    ~bitc:false;
  st "INB vp0 with an engine clear: ISR, ISR_CNT, BITC 0, the INB lost" ~lost:true
    (step_with ~eng:(fun () -> b.eng_clr <- true) (inb 0))
    ~isr:0
    ~icnt:0
    ~bitc:false;
  ignore (step_with (ldi 0 0x7F0) : obs);
  st
    "MOV ISR, X (0x7F0) with an engine insert of 1: the clear first, the bit into src at ISR_CNT 0"
    ~lost:false
    (step_with ~eng:(ins true) (mov 2 0))
    ~isr:0x7F1
    ~icnt:1
    ~bitc:false;
  st
    "CTL CLR_ISR with an engine insert of 1: the clear first, the bit at ISR_CNT 0"
    ~lost:false
    (step_with ~eng:(ins true) clr_isr)
    ~isr:0x1
    ~icnt:1
    ~bitc:false;
  st "INB vp0 alone" ~lost:false (step_with (inb 0)) ~isr:0x3 ~icnt:2 ~bitc:false;
  st
    "CTL CLR_ISR with a close: not performed, lost"
    ~lost:true
    (step_with ~eng:(fun () -> b.eng_close <- true) clr_isr)
    ~isr:0x3
    ~icnt:2
    ~bitc:false;
  st
    "MOV ISR, X with a close: not performed, lost"
    ~lost:true
    (step_with ~eng:(fun () -> b.eng_close <- true) (mov 2 0))
    ~isr:0x3
    ~icnt:2
    ~bitc:false;
  st
    "MOV ISR, X with an engine clear: the engine's clear, the MOV lost"
    ~lost:true
    (step_with ~eng:(fun () -> b.eng_clr <- true) (mov 2 0))
    ~isr:0
    ~icnt:0
    ~bitc:false;
  st "CTL CLR_ISR alone" ~lost:false (step_with clr_isr) ~isr:0 ~icnt:0 ~bitc:false;
  st "PUSH X alone: no loss" ~lost:false (step_with (push 1)) ~isr:0 ~icnt:0 ~bitc:false;
  (* the engine's insert triggers AUTOPUSH like INB (ISR_THR 2): the pushed word 0b10, ISR and ISR_CNT 0, BITC 1;
     MSB first (ISR_DIR 1) the engine's bit shifts in at bit 0 *)
  b.isr_thr <- 2;
  b.autopush <- true;
  ignore (step_with ~eng:(ins false) nop : obs);
  let o = step_with ~eng:(ins true) nop in
  chk env (o.apush && o.apush_word = 0x2) (Printf.sprintf "engine autopush: apush %b word %04x (want 0002)" o.apush o.apush_word);
  st "after the engine autopush" ~lost:false o ~isr:0 ~icnt:0 ~bitc:true;
  b.autopush <- false;
  b.isr_thr <- 0;
  b.isr_dir <- true;
  ignore (step_with ~eng:(ins true) nop : obs);
  st "MSB first: engine bits 1, 0" ~lost:false (step_with ~eng:(ins false) nop) ~isr:0x2 ~icnt:2 ~bitc:false;
  b.isr_dir <- false
;;

let groups =
  [ "fetch", group_fetch
  ; "run", group_run
  ; "reset", group_reset
  ; "trap", group_trap
  ; "monitor", group_monitor
  ; "alu", group_alu
  ; "djnz", group_djnz
  ; "jmp", group_jmp
  ; "mov", group_mov
  ; "set", group_set
  ; "evt", group_evt
  ; "hostwr", group_hostwr
  ; "random", group_random
  ; "shift", group_shift
  ; "pktisr", group_pktisr
  ]
;;

let usage () =
  Printf.eprintf
    "usage: %s GROUP [good|VARIANT]\n  GROUP: %s\n  VARIANT: %s\n"
    Sys.argv.(0)
    (String.concat " " (List.map fst groups))
    (String.concat " " (List.map fst Core.Variant.planted));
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
  let variant =
    if vname = "good"
    then Core.Variant.Good
    else (
      match List.assoc_opt vname Core.Variant.planted with
      | Some v -> v
      | None -> usage ())
  in
  Check.start (Printf.sprintf "core/%s/%s" group vname);
  List.iter
    (fun seed ->
      let env = make_env variant ~seed ~tag:(Printf.sprintf "%s seed %d" group seed) in
      run env;
      Check.covered (Printf.sprintf "%s seed %d cycles" group seed) env.cyc)
    [ 1; 2 ];
  Check.finish ()
;;
