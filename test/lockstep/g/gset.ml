(* test/lockstep/g/gset.ml: the W4-G directed V2 run set "G" for the full chip (W4 chip V2 round 1, role 乙, 2026-11-21;
   main-session ruling 12). Written from the spec, not from the RTL: docs/specs/isa.md (tag s13-w4a) A.6.5-A.6.7, A.7,
   A.8 (Totality rows 1-10), 2.13.2, 2.15.3-2.15.5, 3.13.3 (scrub and OP gate), 3.14.5 and 3.14.7 (traps, per-core
   RESET), 8.9 (latch, counter, ATTN, TRIG_OUT, HALT_ON_DIV, clear), 9.6-9.7 (pads, open-drain) and
   docs/plans/2026-11-19-w4-understand/02-ch3-timing.md OP-21; the case list "For the harness: chip V2" of
   docs/plans/w4-g/STATUS.txt (items 1-7; item 8, the read map, has no lockstep item). Contract:
   docs/plans/w4-chip-v2/README.md section 3.

   Every stimulus states its expected behaviour as expectations on the model's run (the export before and after a row
   with a given cycle counter, and the pads of that row); `gset.exe gen` checks every expectation on the reference
   model and reports each one that fails (a disagreement between this reading of the spec and the model) without
   dropping the stimulus.

   usage (from the root of the tree; OCaml runs only on the build machine):
     gset.exe gen OUTDIR
         writes OUTDIR/<name>.stim for every stimulus and OUTDIR/sets.txt (columns: set name cores kind seed rows md5
         min_retire checks source); one line "GSET CHECK <name> OK <n> expectations" or "GSET CHECK <name> FAIL <k> of
         <n>: <what> at cycle <c> ..." per stimulus; last line "GGEN OK <n> stimuli" (exit 0) or "GGEN CHECK-FAIL <k> of
         <n> stimuli" (exit 1, every stimulus still written) or "GGEN ERROR: <why>" (exit 2)
     gset.exe bad
         the expectation checker's own red test: per stimulus one planted wrong expectation (the first one negated) and
         one expectation at a cycle the stimulus never reaches must each fail; "GBAD <stim> FAILS-AS-WANTED" or "GBAD
         <stim> WRONG ..."; last line "GBAD OK <n> planted cases fail" (exit 0) or "GBAD WRONG <k> of <n>" (exit 1) *)
open Modelrun_model
module B = Lockstep.Conv.Builder
module S = Lockstep.Stim

let sp = Printf.sprintf

(* ------------------------------------------------------------------ words (isa 4.1.4) and OPs (isa A.8) *)
let nop = 0x2500 (* JMP !ALWAYS: never taken *)
let park = 0x6500 (* WAIT !ALWAYS, m = 00 *)
let ldi r n = 0x8000 lor (r lsl 11) lor (n land 0x7FF)
let ldi_x n = ldi 0 n
let fail_ k = 0x65C0 lor (k land 0x3F) (* FAIL #k = ASSERT !ALWAYS, #k (isa 4.5) *)
let pass_ k = 0x45C0 lor (k land 0x3F) (* ASSERT ALWAYS, #k: passes *)
let evts m = 0xCC00 lor m
let evtc m = 0xCD00 lor m
let setx m v = 0xCA00 lor (m lsl 4) lor v (* SETX: kind 10 (isa 4.13) *)
let illegal = 0xFFFF

let start n = B.ctrl n 1
let stop n = B.ctrl n 2
let stepop n = B.ctrl n 3
let creset n = B.ctrl n 4
let to_drive n = B.ctrl n 5
let to_shadow n = B.ctrl n 6
let raw typ addr data = { Model.typ; addr; data }
let err_clr = B.wreg 3 0 1 (* chip WREG idx 0 ERR_CLR, data[0] = 1 (isa 2.15.5) *)

(* slow NCO (NCO_PER = 0xFFFFFF) on a core that runs, so that no tick reaches the bit engine (W4-F, a stub) *)
let slow_nco n = [ B.wcfg n 0x03 0x00FF; B.wcfg n 0x02 0xFFFF ]

(* pads: uo_out[0] = TRIG_OUT (code 14), uo_out[1] = ATTN (13); uio[0] = ATTN (isa 9.5, 2.15.4) *)
let pads_attn = [ B.wcfg 3 0x00 (14 lor (13 lsl 5)); B.wcfg 3 0x03 13 ]

(* ------------------------------------------------------------------ expectations *)
type get = string -> int option
type exp = { what : string; f : get -> get -> Model.outputs -> bool }

let after n v = { what = sp "%s = 0x%X after" n v; f = (fun _ g1 _ -> g1 n = Some v) }
let before n v = { what = sp "%s = 0x%X before" n v; f = (fun g0 _ _ -> g0 n = Some v) }
let kept n = { what = sp "%s unchanged" n; f = (fun g0 g1 _ -> g0 n = g1 n && g0 n <> None) }
let not_after n v = { what = sp "%s <> 0x%X after" n v; f = (fun _ g1 _ -> match g1 n with Some x -> x <> v | None -> false) }
let rej = { what = "rejected: OP_REJ 0 -> 1"; f = (fun g0 g1 _ -> g0 "OP_REJ" = Some 0 && g1 "OP_REJ" = Some 1) }
let acc = { what = "accepted: OP_REJ stays 0"; f = (fun g0 g1 _ -> g0 "OP_REJ" = Some 0 && g1 "OP_REJ" = Some 0) }
let sticky = { what = "OP_REJ stays 1"; f = (fun g0 g1 _ -> g0 "OP_REJ" = Some 1 && g1 "OP_REJ" = Some 1) }
let cleared = { what = "OP_REJ 1 -> 0"; f = (fun g0 g1 _ -> g0 "OP_REJ" = Some 1 && g1 "OP_REJ" = Some 0) }

(* A.8 Totality: "OP_REJ <- 1 at edge h+1, nothing else changes" (every core halted, so no other state moves) *)
let nothing_else =
  { what = "nothing but OP_REJ changes";
    f = (fun g0 g1 _ -> List.for_all (fun n -> n = "OP_REJ" || n = "CYCLE" || g0 n = g1 n) Lockstep.Names.fixed) }

(* the OP gate of isa 3.13.3: an OP in a scrub cycle changes nothing but the scrub's own progress *)
let no_effect =
  { what = "no effect (scrub OP gate)";
    f =
      (fun g0 g1 _ ->
         List.for_all (fun n -> n = "CYCLE" || n = "SCRUB.ADDR" || n = "SCRUB.ACTIVE" || g0 n = g1 n) Lockstep.Names.fixed) }

let pad what sel bit v = { what = sp "%s bit %d = %d in this row" what bit v; f = (fun _ _ o -> (sel o lsr bit) land 1 = v) }
let uo bit v = pad "uo_out" (fun o -> o.Model.uo_out) bit v
let uio_oe bit v = pad "uio_oe" (fun o -> o.Model.uio_oe) bit v
let uio_out bit v = pad "uio_out" (fun o -> o.Model.uio_out) bit v

(* ------------------------------------------------------------------ the stimulus builder with expectations *)
type g = { b : B.b; mutable epoch : int; mutable exps : ((int * int) * exp) list }

let mk sources = { b = B.create ~sources (); epoch = 0; exps = [] }
let reset ?(low = 1) g = B.reset ~low g.b; g.epoch <- g.epoch + 1
let cnt g = match B.counter g.b with Some c -> c | None -> invalid_arg "counter before the first reset"
let at g k es = List.iter (fun e -> g.exps <- ((g.epoch, k), e) :: g.exps) es
let op ?(e = []) g o = at g (cnt g) e; B.cycle ~op:o g.b
let ops g l = List.iter (fun o -> op g o) l
let goto g k = B.goto g.b k
let idle g n = B.idle g.b n
let load g n ws = List.iteri (fun i w -> op g (B.wprog n i w)) ws

(* reset, scrub to cycle 256, then [setup] OPs one per cycle *)
let begin_ sources setup =
  let g = mk sources in
  reset g;
  goto g 256;
  ops g setup;
  g

(* the expectations on the model's run: (failures, number of expectations) *)
let check (t : S.t) exps =
  let s = Model.create ~build:t.S.build () in
  let get ex n = match List.assoc_opt n ex with Some (Model.V x) -> Some x | _ -> None in
  let seen = Hashtbl.create 64 in
  let fails = ref [] in
  let epoch = ref 0 and in_reset = ref false in
  let before = ref (Model.export s) in
  Array.iter
    (fun (r : S.row) ->
       let is_reset = r.S.rst <> S.Run in
       if is_reset && not !in_reset then incr epoch;
       in_reset := is_reset;
       let k = s.Model.counter in
       let ex0 = !before in
       let o = Model.step s ~rst:is_reset ~v:r.S.v ?op:r.S.op () in
       let ex1 = Model.export s in
       if not is_reset then
         List.iteri
           (fun i ((ep, kk), e) ->
              if ep = !epoch && kk = k then begin
                Hashtbl.replace seen i ();
                if not (e.f (get ex0) (get ex1) o) then begin
                  (* for the "nothing else changes" forms, name what changed *)
                  let changed =
                    if e.what = nothing_else.what || e.what = no_effect.what then
                      sp " (changed: %s)"
                        (String.concat ","
                           (List.filter (fun n -> n <> "CYCLE" && n <> "OP_REJ" && get ex0 n <> get ex1 n) Lockstep.Names.fixed))
                    else ""
                  in
                  fails := sp "%s at cycle %d%s" e.what kk changed :: !fails
                end
              end)
           exps;
       before := ex1)
    t.S.rows;
  List.iteri
    (fun i ((ep, kk), e) -> if not (Hashtbl.mem seen i) then fails := sp "%s at cycle %d (epoch %d): never evaluated" e.what kk ep :: !fails)
    exps;
  (List.rev !fails, List.length exps)

(* ------------------------------------------------------------------ the stimuli *)
type st = { name : string; cores : int; src : string; build : unit -> g }

let src what isa = [ sp "gset (W4 chip V2 round 1): %s" what; sp "isa (s13-w4a): %s" isa ]

(* OP-21 (u02 L1298-1300; isa 3.14.7 L2393-2400): a per-core RESET OP of core n in cycle h discards core n's
   same-cycle EVTS/EVTC, failing ASSERT and trap with their latch, counter and TRIG_OUT writes; other cores' events of h
   are kept. Instruction i of a straight program issues and retires in cycle T+2+i after a START in T (isa 3.14.2). *)
let op21_alone name what word extra_after control =
  { name; cores = 1; src = "OP-21:" ^ what;
    build =
      (fun () ->
         let g = begin_ (src (sp "OP-21: RESET of core 0 in the cycle of its %s, alone; then the same %s without the RESET (control)" what what)
                           "3.14.7 L2393-2400; 3.14.5 L2354-2367; 8.9.3-8.9.5; u02 OP-21")
             ((if word = evtc 0x02 then [ B.wevt ~set:2 ~clr:0 ] else []) @ slow_nco 0 @ pads_attn) in
         load g 0 [ nop; word; park ];
         let t = cnt g in
         op g (start 0);
         goto g (t + 3);
         op g (creset 0) ~e:([ after "core0.RUN" 0; after "core0.PC" 0; after "core0.RAN" 1; acc ] @ extra_after);
         at g (t + 4) [ after "TP1" 0; after "LATCH.KIND" 0 ];
         goto g (t + 6);
         op g (start 0);
         at g (t + 9) control;
         idle g 10;
         g) }

let op21 =
  let latch_none = [ after "LATCH.KIND" 0; after "DIVCNT" 0; after "TP0" 0 ] in
  [ op21_alone "g-op21-evts-alone" "EVTS" (evts 0x01) [ after "EVT" 0 ] [ after "EVT" 1 ];
    op21_alone "g-op21-evtc-alone" "EVTC" (evtc 0x02) [ after "EVT" 2 ] [ after "EVT" 0 ];
    op21_alone "g-op21-assert-alone" "failing ASSERT" (fail_ 5) latch_none
      [ after "LATCH.KIND" 3; after "LATCH.CODE" 5; after "LATCH.CORE" 0; after "LATCH.PC" 1; after "DIVCNT" 1; after "TP0" 1 ];
    op21_alone "g-op21-trap-alone" "trap" illegal (latch_none @ [ after "core0.ILL" 0 ])
      [ after "LATCH.KIND" 3; after "LATCH.CODE" 0x40; after "LATCH.PC" 1; after "core0.ILL" 1; after "core0.RUN" 0; after "DIVCNT" 1 ] ]

(* two cores: core [r] gets the RESET in cycle T+4, core [k] has an event in T+4 that is kept *)
let op21_other name what ~r ~wr ~k ~wk exps =
  { name; cores = 3; src = "OP-21:" ^ what;
    build =
      (fun () ->
         let g = begin_ (src (sp "OP-21: %s" what) "3.14.7 L2393-2400; 8.9.3; u02 OP-21") (slow_nco 0 @ slow_nco 1 @ pads_attn) in
         (* core a starts in T with two NOPs before its word, core b in T+1 with one: both words in T+4 *)
         let a, b = (min r k, max r k) in
         let word n = if n = r then wr else wk in
         load g a [ nop; nop; word a; park ];
         load g b [ nop; word b; park ];
         let t = cnt g in
         op g (start a);
         op g (start b);
         goto g (t + 4);
         op g (creset r) ~e:(after (sp "core%d.RUN" r) 0 :: exps);
         idle g 10;
         g) }

let op21_others =
  [ op21_other "g-op21-assert-other-kept" "RESET of core 0 in the cycle of its failing ASSERT and core 1's failing ASSERT: core 1's entry is latched"
      ~r:0 ~wr:(fail_ 5) ~k:1 ~wk:(fail_ 6)
      [ after "LATCH.KIND" 3; after "LATCH.CORE" 1; after "LATCH.CODE" 6; after "LATCH.PC" 1; after "DIVCNT" 1; after "TP0" 1; after "core1.RUN" 2 ];
    op21_other "g-op21-trap-other-kept" "RESET of core 0 in its trap cycle and core 1's failing ASSERT: only core 1's entry counts"
      ~r:0 ~wr:illegal ~k:1 ~wk:(fail_ 7)
      [ after "LATCH.KIND" 3; after "LATCH.CORE" 1; after "LATCH.CODE" 7; after "DIVCNT" 1; after "core0.ILL" 0 ];
    op21_other "g-op21-evts-other-kept" "RESET of core 0 in the cycle of its EVTS #1 and core 1's EVTS #2: EVT = 2"
      ~r:0 ~wr:(evts 0x01) ~k:1 ~wk:(evts 0x02) [ after "EVT" 2 ];
    op21_other "g-op21-reset-core1-trap" "RESET of core 1 in its trap cycle and core 0's failing ASSERT: core 0's entry is latched, core 1's dropped"
      ~r:1 ~wr:illegal ~k:0 ~wk:(fail_ 8)
      [ after "LATCH.KIND" 3; after "LATCH.CORE" 0; after "LATCH.CODE" 8; after "DIVCNT" 1; after "core1.ILL" 0 ] ]

(* the divergence latch (isa 8.9) *)
let latch =
  [ { name = "g-lat-three-same-cycle"; cores = 3; src = "8.9.3:three-cores";
      build =
        (fun () ->
           let g = begin_ (src "three cores' failing ASSERTs in one cycle: core 0's entry is latched, the counter adds 3; TRIG_OUT c+1, c+2"
                             "8.9.3 L7477-7488; 8.9.4 L7489; 8.9.5 L7494-7518")
               (slow_nco 0 @ slow_nco 1 @ slow_nco 2 @ pads_attn) in
           load g 0 [ nop; nop; nop; fail_ 1; park ];
           load g 1 [ nop; nop; fail_ 2; park ];
           load g 2 [ nop; fail_ 3; park ];
           let t = cnt g in
           ops g [ start 0; start 1; start 2 ];
           at g (t + 5)
             [ after "LATCH.KIND" 3; after "LATCH.CORE" 0; after "LATCH.CODE" 1; after "LATCH.PC" 3; after "LATCH.CYCLE" (t + 5); after "DIVCNT" 3; after "TP0" 1 ];
           at g (t + 6) [ after "TP1" 1; after "TP0" 0; uo 0 1; uo 1 1; uio_out 0 1; uio_oe 0 1 ];
           at g (t + 7) [ after "TP1" 0; uo 0 1 ];
           at g (t + 8) [ uo 0 0; uo 1 1 ];
           idle g 12;
           g) };
    { name = "g-lat-clear-same-cycle"; cores = 1; src = "8.9.7:clear-in-event-cycle";
      build =
        (fun () ->
           let g = begin_ (src "a clear-latch OP in the cycle of a failing ASSERT: the latch takes that event, the counter = 1" "8.9.7 L7533-7541; 8.9.3")
               (slow_nco 0 @ pads_attn) in
           load g 0 [ nop; fail_ 1; nop; nop; fail_ 2; park ];
           let t = cnt g in
           op g (start 0);
           at g (t + 3) [ after "LATCH.CODE" 1; after "DIVCNT" 1 ];
           goto g (t + 6);
           op g B.clear_latch ~e:[ after "LATCH.KIND" 3; after "LATCH.CODE" 2; after "LATCH.PC" 4; after "DIVCNT" 1; after "TP0" 1; acc ];
           idle g 10;
           g) };
    { name = "g-lat-merged-trig"; cores = 1; src = "8.9.5:merged";
      build =
        (fun () ->
           let g = begin_ (src "latch writes in c and c+1 (the second through a clear-latch OP in c+1): TRIG_OUT high c+1 .. c+3" "8.9.5 L7505-7511")
               (slow_nco 0 @ pads_attn) in
           load g 0 [ nop; fail_ 1; fail_ 2; park ];
           let t = cnt g in
           op g (start 0);
           at g (t + 3) [ after "TP0" 1; after "LATCH.CODE" 1 ];
           goto g (t + 4);
           op g B.clear_latch ~e:[ after "TP0" 1; after "TP1" 1; after "LATCH.CODE" 2; after "DIVCNT" 1; uo 0 1 ];
           at g (t + 5) [ after "TP0" 0; after "TP1" 1; uo 0 1 ];
           at g (t + 6) [ after "TP1" 0; uo 0 1 ];
           at g (t + 7) [ uo 0 0 ];
           idle g 10;
           g) };
    { name = "g-lat-attn-gap"; cores = 1; src = "8.9.5:attn-one-cycle-low";
      build =
        (fun () ->
           let g = begin_ (src "clear-latch OP in h with no event in h, event in h+1: ATTN low in h+1 only" "8.9.5 L7496-7502; 8.9.7")
               (slow_nco 0 @ pads_attn) in
           load g 0 [ nop; fail_ 1; nop; nop; nop; nop; fail_ 2; park ];
           let t = cnt g in
           op g (start 0);
           goto g (t + 7);
           op g B.clear_latch ~e:[ after "LATCH.KIND" 0; after "DIVCNT" 0; uo 1 1 ];
           at g (t + 8) [ after "LATCH.KIND" 3; after "LATCH.CODE" 2; after "DIVCNT" 1; uo 1 0; uio_out 0 0 ];
           at g (t + 9) [ uo 1 1; uio_out 0 1 ];
           idle g 10;
           g) };
    { name = "g-lat-divcnt-sat"; cores = 1; src = "8.9.4:saturation";
      build =
        (fun () ->
           let g = begin_ (src "a FAIL at PC 0 with WRAP_START = WRAP_END = 0 fails in every running cycle: the counter saturates at 255"
                             "8.9.4 L7489-7492; 2.15.3 WRAP")
               (slow_nco 0 @ [ B.wcfg 0 0x10 0x0000 ]) in
           load g 0 [ fail_ 1 ];
           let t = cnt g in
           op g (start 0);
           at g (t + 600) [ before "DIVCNT" 255; after "DIVCNT" 255; after "LATCH.CODE" 1; after "LATCH.PC" 0 ];
           goto g (t + 601);
           op g (stop 0) ~e:[ after "DIVCNT" 255 ];
           idle g 6;
           g) };
    { name = "g-lat-halt-head-only"; cores = 3; src = "8.9.6:halt-only-latched";
      build =
        (fun () ->
           let g = begin_ (src "HALT_ON_DIV on cores 0 and 1, both fail in one cycle: only core 0 (the latched entry) halts, PC = n1" "8.9.6 L7519-7531; 3.14.5")
               (slow_nco 0 @ slow_nco 1 @ [ B.wcfg 0 0x15 1; B.wcfg 1 0x15 1 ]) in
           load g 0 [ nop; nop; fail_ 1; ldi_x 1; park ];
           load g 1 [ nop; fail_ 2; ldi_x 2; park ];
           let t = cnt g in
           ops g [ start 0; start 1 ];
           at g (t + 4) [ after "LATCH.CORE" 0; after "LATCH.CODE" 1; after "core0.RUN" 0; after "core0.PC" 3; after "core1.RUN" 2; after "DIVCNT" 2 ];
           at g (t + 10) [ after "core1.X" 2; after "core0.X" 0 ];
           idle g 12;
           g) };
    { name = "g-lat-trap-core1"; cores = 3; src = "8.9.2:trap";
      build =
        (fun () ->
           let g = begin_ (src "a trap on core 1: FW 0x40 entry, core 1, PC of the illegal word, ILL, halted; ATTN and TRIG_OUT on the pads"
                             "3.14.5 L2356-2366; 8.9.2 L7447-7462; 4.21")
               (slow_nco 1 @ pads_attn) in
           load g 1 [ nop; illegal; park ];
           let t = cnt g in
           op g (start 1);
           at g (t + 3)
             [ after "LATCH.KIND" 3; after "LATCH.CODE" 0x40; after "LATCH.CORE" 1; after "LATCH.PC" 1; after "core1.ILL" 1; after "core1.RUN" 0;
               after "core1.PC" 1; after "DIVCNT" 1 ];
           at g (t + 4) [ uo 0 1; uo 1 1 ];
           idle g 10;
           g) };
    { name = "g-lat-assert-pass"; cores = 1; src = "4.5:pass";
      build =
        (fun () ->
           let g = begin_ (src "a passing ASSERT has no effect (control)" "4.5") (slow_nco 0 @ pads_attn) in
           load g 0 [ nop; pass_ 5; park ];
           let t = cnt g in
           op g (start 0);
           at g (t + 3) [ after "LATCH.KIND" 0; after "DIVCNT" 0; after "TP0" 0 ];
           at g (t + 4) [ uo 1 0; uo 0 0 ];
           idle g 8;
           g) } ]

(* switch-MODE (isa A.6.5, 2.14, 9.6 F-PASSIVE (b)) and the rejections of a running core (A.7, 2.15.5, A.8 row 8),
   OP_REJ sticky until ERR_CLR with data[0] = 1 (2.13.2, 2.15.5) *)
let mode =
  [ { name = "g-mode-switch"; cores = 1; src = "A.6.5:mode-halted";
      build =
        (fun () ->
           let g = begin_ (src "MODE <- SHADOW while HALTED gates the core's pads from h+1 (F-PASSIVE (b)); MODE <- DRIVE restores them; STOP of a HALTED core is accepted"
                             "A.6.5; 9.6 L8513-8568; 8.2; 3.14.4")
               (slow_nco 0 @ [ B.wcfg 3 0x00 1; B.wcfg 3 0x03 1 ]) in
           load g 0 [ setx 1 1; park ];
           let t = cnt g in
           op g (start 0);
           goto g (t + 6);
           op g (stop 0) ~e:[ after "core0.RUN" 0; acc ];
           at g (t + 7) [ uo 0 1; uio_oe 0 1; uio_out 0 1 ];
           goto g (t + 8);
           op g (to_shadow 0) ~e:[ after "core0.MODE" 1; acc; uo 0 1 ];
           at g (t + 9) [ uo 0 0; uio_oe 0 0 ];
           goto g (t + 12);
           op g (to_drive 0) ~e:[ after "core0.MODE" 0; acc ];
           at g (t + 13) [ uo 0 1; uio_oe 0 1 ];
           goto g (t + 14);
           (* the NCO of core 0 runs (slow_nco), so its phase moves in every cycle: no "nothing else changes" here
              (a2: GSET CHECK FAIL on it); the core's own state is kept *)
           op g (stop 0) ~e:[ acc; kept "core0.RUN"; kept "core0.MODE"; kept "core0.PC"; kept "core0.X"; kept "EVT"; kept "LATCH.KIND" ];
           idle g 8;
           g) };
    { name = "g-mode-running-rejects"; cores = 1; src = "A.7:running";
      build =
        (fun () ->
           let g = begin_ (src "START, STEP, MODE switch, PC write and WPROG of a running core are rejected; X, Y, TR, FLAG_CLR any time; STOP; then accepted while HALTED; OP_REJ sticky until ERR_CLR data[0] = 1"
                             "A.6.5; A.6.7; A.7; A.8 row 8; 2.13.2; 2.15.5")
               (slow_nco 0) in
           load g 0 [ park ];
           let t = cnt g in
           op g (start 0);
           let seq =
             [ (to_shadow 0, [ rej; kept "core0.MODE" ]); (err_clr, [ cleared ]); (to_drive 0, [ rej ]); (err_clr, [ cleared ]);
               (start 0, [ rej; kept "core0.RUN" ]); (err_clr, [ cleared ]); (stepop 0, [ rej; kept "core0.STEP" ]); (err_clr, [ cleared ]);
               (B.wreg 0 3 5, [ rej; kept "core0.PC" ]); (err_clr, [ cleared ]); (B.wprog 0 5 nop, [ rej ]); (err_clr, [ cleared ]);
               (B.wreg 0 0 0x1234, [ acc; after "core0.X" 0x1234 ]); (B.wreg 0 1 0x0BCD, [ acc; after "core0.Y" 0x0BCD ]);
               (B.wreg 0 2 0x0077, [ acc; after "core0.TR" 0x0077 ]); (B.wreg 0 4 7, [ acc ]);
               (stop 0, [ acc; after "core0.RUN" 0 ]); (stop 0, [ acc; after "core0.RUN" 0 ]);
               (to_shadow 0, [ acc; after "core0.MODE" 1 ]); (to_drive 0, [ acc; after "core0.MODE" 0 ]);
               (B.wreg 0 3 2, [ acc; after "core0.PC" 2 ]); (B.wprog 0 5 nop, [ acc ]);
               (raw 7 0 0, [ rej ]); (B.wreg 0 0 1, [ sticky; after "core0.X" 1 ]); (B.wreg 3 0 0, [ sticky ]); (B.wreg 3 0 0xFFFE, [ sticky ]);
               (B.wreg 3 0 0x0003, [ cleared ]) ]
           in
           List.iteri (fun i (o, e) -> goto g (t + 4 + (2 * i)); op g o ~e) seq;
           idle g 8;
           g) } ]

(* every A.8 Totality row and A.7 rejection with an accepted neighbour, all cores HALTED (A.8: "nothing else
   changes"); ERR_CLR after each rejection. Row 4 is not reachable at PCW = 8 (see below); row 8 is in g-mode-running-rejects *)
let rejections =
  let r o = (o, [ rej; nothing_else ]) and a o e = (o, acc :: e) in
  let seq =
    [ r (raw 7 0 0); a (B.wreg 0 0 0x1234) [ after "core0.X" 0x1234 ];
      r (raw 2 0x001 1); a (stop 0) [ after "core0.RUN" 0 ];
      r (raw 2 0x012 0); r (raw 2 0x007 0); r (raw 2 0x000 0); r (raw 2 0x302 0); r (raw 2 0x300 0); r (raw 2 0x30F 0);
      a B.clear_latch [ after "LATCH.KIND" 0 ];
      r (raw 0 0x300 nop); a (B.wprog 0 0 nop) [];
      r (raw 3 0x300 0x1111); a (B.push 0 0x1111) [ after "core0.TXF.COUNT" 1 ];
      r (raw 4 0x300 0);
      r (B.wreg 3 1 1); r (B.wreg 3 5 1);
      (* A.8 row 4 (pc[7] = 1) applies only at PCW = 7; the approved storage has PROG_DEPTH 256, PCW 8 (isa 8.9.2,
         3.13.3: 256 scrub cycles), so every 8-bit pc is a legal address: accepted *)
      a (raw 0 0x080 nop) []; a (raw 0 0x0FF nop) [];
      r (raw 1 0x040 1); r (raw 1 0x080 1); r (raw 1 0x0C0 1); a (B.wcfg 0 0x00 1) [ after "core0.CFG.0x00" 1 ];
      r (raw 3 0x001 0x2222); r (raw 4 0x001 0); r (raw 4 0x000 1); r (B.pop 0);
      r (raw 5 0x001 0x0001); r (raw 5 0x000 0x0000); a (B.wevt ~set:1 ~clr:0) [ after "EVT" 1 ];
      a (B.wevt ~set:4 ~clr:4) [ after "EVT" 5 ]; a (B.wevt ~set:0 ~clr:5) [ after "EVT" 0 ];
      r (B.wreg 0 5 1); r (B.wreg 0 0xFF 1); r (B.wreg 1 7 1); a (B.wreg 0 4 7) [];
      a (B.wreg 0 3 0x1FF) [ after "core0.PC" 0xFF ]; a (B.wreg 1 1 0xBEEF) [ after "core1.Y" 0xBEEF ]; a (B.wreg 2 2 0x00FF) [ after "core2.TR" 0x00FF ] ]
    @ List.init 7 (fun i -> a (B.push 0 (0x3000 + i)) [ after "core0.TXF.COUNT" (i + 2) ])
    @ [ r (B.push 0 0x3FFF); a (B.push 1 0x4444) [ after "core1.TXF.COUNT" 1 ];
        r (B.wcfg 0 0x07 1); r (B.wcfg 0 0x0F 1); r (B.wcfg 0 0x16 1); r (B.wcfg 0 0x17 1); r (B.wcfg 0 0x1A 1); r (B.wcfg 0 0x3F 1);
        a (B.wcfg 0 0x15 0) [ after "core0.CFG.0x15" 0 ];
        r (B.wcfg 0 0x11 0x000D); r (B.wcfg 0 0x11 0x00F0); r (B.wcfg 0 0x11 0xE000); a (B.wcfg 0 0x11 0x000C) [ after "core0.CFG.0x11" 0x000C ];
        r (B.wcfg 1 0x18 0x0001); r (B.wcfg 2 0x19 0x0102); a (B.wcfg 0 0x19 0x0102) [ after "core0.CFG.0x19" 0x0102 ];
        a (B.wcfg 0 0x13 0x0020) [ after "core0.CFG.0x13" 0x0020 ]; a (B.wcfg 0 0x13 0) [ after "core0.CFG.0x13" 0 ];
        a (B.wcfg 0 0x01 0xFFE0) [ after "core0.CFG.0x01" 0 ]; a (B.wcfg 0 0x14 0xFFC1) [ after "core0.CFG.0x14" 0x01 ];
        r (B.wcfg 3 0x02 20); r (B.wcfg 3 0x02 31); r (B.wcfg 3 0x03 15); r (B.wcfg 3 0x04 0xF000); r (B.wcfg 3 0x06 0); r (B.wcfg 3 0x3F 0);
        a (B.wcfg 3 0x02 19) [ after "OSEL_UO.6" 19 ]; a (B.wcfg 3 0x02 0) [ after "OSEL_UO.6" 0 ];
        a (B.wcfg 3 0x05 0) [ after "LISTEN_EN" 0 ]; a (B.wcfg 3 0x05 1) [ after "LISTEN_EN" 1 ];
        a (B.wcfg 3 0x00 1) [ after "OSEL_UO.0" 1 ]; r (B.wcfg 0 0x12 1); a (B.wcfg 0 0x12 2) [ after "core0.CFG.0x12" 2 ];
        r (B.wcfg 3 0x00 2); r (B.wcfg 3 0x01 (2 lsl 5)); a (B.wcfg 3 0x03 2) [ after "OSEL_UIO.0" 2 ];
        a (B.wcfg 3 0x00 0) [ after "OSEL_UO.0" 0 ]; a (B.wcfg 0 0x12 0) [ after "core0.CFG.0x12" 0 ] ]
  in
  [ { name = "g-rej-halted"; cores = 3; src = "A.8:totality";
      build =
        (fun () ->
           let g = begin_ (src "every A.8 Totality row 1-7, 9, 10 and the A.7 / 2.15 / 9.7 rejections with an accepted neighbour, every core HALTED; ERR_CLR after each rejection; WEVT set beats clear"
                             "A.7 L10504; A.8 L10530-10600; 2.13.2 L1118; 2.15.1-2.15.5 L1192-1324; 9.5 rule 4; 9.7 L8570-8607; A.6.6")
               [] in
           List.iter
             (fun (o, e) ->
                op g o ~e;
                if List.memq rej e then op g err_clr ~e:[ cleared ];
                idle g 1)
             seq;
           idle g 6;
           g) } ]

(* the scrub (isa 3.13.3): BUSY (SCRUB.ACTIVE) in R .. R+255, every OP ignored without OP_REJ; the first OP accepted in
   R+256; a chip reset in the middle of the scrub restarts it at address 0 *)
let scrub =
  [ { name = "g-scrub-gate"; cores = 1; src = "3.13.3:op-gate";
      build =
        (fun () ->
           let g = mk (src "OPs of every type in scrub cycles have no effect (OP_REJ included); BUSY; first OP accepted at R+256" "3.13.3 L2290-2297; 3.13.2 L2265-2289; A.8 BUSY") in
           reset g;
           at g 0 [ after "SCRUB.ACTIVE" 1; after "SCRUB.ADDR" 1 ];
           let in_scrub =
             [ (1, B.wreg 0 0 0x1234); (10, raw 7 0 0); (20, B.wcfg 0 0x00 1); (30, B.wprog 0 0 nop); (40, start 0); (50, B.wevt ~set:1 ~clr:0);
               (60, B.wcfg 3 0x05 0); (70, B.push 0 0x1111); (80, to_shadow 0); (100, B.clear_latch); (128, B.pop 0); (200, raw 0 0x080 nop);
               (254, B.wreg 0 4 7) ]
           in
           List.iter (fun (k, o) -> goto g k; op g o ~e:[ no_effect; after "OP_REJ" 0; before "SCRUB.ACTIVE" 1 ]) in_scrub;
           goto g 255;
           op g (B.wevt ~set:2 ~clr:0) ~e:[ no_effect; before "SCRUB.ACTIVE" 1; after "SCRUB.ACTIVE" 0; after "EVT" 0 ];
           op g (B.wevt ~set:4 ~clr:0) ~e:[ before "SCRUB.ACTIVE" 0; after "EVT" 4 ];
           op g (raw 7 0 0) ~e:[ rej ];
           idle g 6;
           g) };
    { name = "g-scrub-reset-mid"; cores = 1; src = "3.13.3:restart";
      build =
        (fun () ->
           let g = mk (src "a chip reset at cycle 100 of the scrub restarts it at address 0; OPs ignored until R+256 of the new release" "3.13.1-3.13.3; 2.17") in
           reset g;
           goto g 50;
           op g (B.wreg 0 0 3) ~e:[ no_effect ];
           goto g 100;
           at g 99 [ after "SCRUB.ACTIVE" 1; after "SCRUB.ADDR" 100 ];
           reset ~low:2 g;
           at g 0 [ before "SCRUB.ADDR" 0; after "SCRUB.ADDR" 1; after "SCRUB.ACTIVE" 1 ];
           goto g 200;
           op g (B.wreg 0 0 5) ~e:[ no_effect; after "core0.X" 0 ];
           goto g 255;
           op g (B.wreg 0 0 6) ~e:[ no_effect; after "core0.X" 0; after "SCRUB.ACTIVE" 0 ];
           op g (B.wreg 0 0 7) ~e:[ acc; after "core0.X" 7 ];
           idle g 6;
           g) } ]

let all () = op21 @ op21_others @ latch @ mode @ rejections @ scrub

(* ------------------------------------------------------------------ commands *)
let built (x : st) =
  let g = x.build () in
  (B.to_stim g.b, List.rev g.exps)

let cmd_gen dir =
  (try Sys.mkdir dir 0o755 with Sys_error _ -> ());
  let buf = Buffer.create 4096 in
  Buffer.add_string buf
    "# W4-G directed V2 run set G, written by test/lockstep/g/gset.exe gen (docs/plans/w4-chip-v2/README.md section 3).\n\
     # Columns: set name cores kind seed rows md5 min_retire checks source. md5 = OCaml Digest of the .stim file;\n\
     # checks = OK:<n> or FAIL:<k>/<n> (expectations on the model's run, gset.ml).\n";
  let xs = all () in
  let nfail = ref 0 in
  List.iter
    (fun (x : st) ->
       let t, exps = built x in
       let fails, n = check t exps in
       let f = Filename.concat dir (x.name ^ ".stim") in
       S.write f t;
       let md5 = Digest.to_hex (Digest.file f) in
       let rows = Array.length t.S.rows in
       (match fails with
        | [] -> print_endline (sp "GSET CHECK %s OK %d expectations" x.name n)
        | _ ->
          incr nfail;
          print_endline (sp "GSET CHECK %s FAIL %d of %d: %s" x.name (List.length fails) n (String.concat "; " fails)));
       let ck = if fails = [] then sp "OK:%d" n else sp "FAIL:%d/%d" (List.length fails) n in
       Buffer.add_string buf (sp "gdir %s %d dir - %d %s 0 %s %s\n" x.name x.cores rows md5 ck x.src))
    xs;
  Out_channel.with_open_bin (Filename.concat dir "sets.txt") (fun oc -> Out_channel.output_string oc (Buffer.contents buf));
  if !nfail = 0 then (print_endline (sp "GGEN OK %d stimuli" (List.length xs)); exit 0)
  else (print_endline (sp "GGEN CHECK-FAIL %d of %d stimuli" !nfail (List.length xs)); exit 1)

let cmd_bad () =
  let xs = all () in
  let wrong = ref 0 and n = ref 0 in
  List.iter
    (fun (x : st) ->
       let t, exps = built x in
       let planted =
         [ ("negated-first",
            match exps with
            | (k, e) :: rest -> (k, { what = "NOT " ^ e.what; f = (fun a b o -> not (e.f a b o)) }) :: rest
            | [] -> []);
           ("never-reached", ((1, 1_000_000), after "EVT" 0) :: exps) ]
       in
       List.iter
         (fun (pn, ex) ->
            incr n;
            let fails, _ = check t ex in
            if fails <> [] && ex <> [] then print_endline (sp "GBAD %s/%s FAILS-AS-WANTED: %s" x.name pn (List.hd fails))
            else begin incr wrong; print_endline (sp "GBAD %s/%s WRONG: the planted expectation passes" x.name pn) end)
         planted)
    xs;
  if !wrong = 0 then (print_endline (sp "GBAD OK %d planted cases fail" !n); exit 0)
  else (print_endline (sp "GBAD WRONG %d of %d" !wrong !n); exit 1)

let () =
  match List.tl (Array.to_list Sys.argv) with
  | [ "gen"; dir ] -> (try cmd_gen dir with Stdlib.Exit -> exit 0 | e -> print_endline ("GGEN ERROR: " ^ Printexc.to_string e); exit 2)
  | [ "bad" ] -> (try cmd_bad () with e -> print_endline ("GBAD ERROR: " ^ Printexc.to_string e); exit 2)
  | _ -> print_endline "usage: gset.exe gen OUTDIR | bad"; exit 2
