(* test/lockstep/core/test_bench.ml: unit tests of the W4-D V2 core bench (role 乙, 2026-11-20). Written from the
   contract docs/plans/w4-d-v2/README.md section 8 before the implementation (red run R1 on the stub core_bench.ml).
   One "OK <name>" or "WRONG <name>: <why>" line per test, last line "BENCH-UNIT SUMMARY ok=N wrong=M", exit 0 iff
   M = 0. Spec citations: docs/specs/isa.md at tag s13-w4a. *)
open Modelrun_model
module L = Lockstep
module B = Lockstep.Conv.Builder
module St = Lockstep.Stim
module CB = Core_bench
module CU = Protoemu_rtl.Core_units

let sp = Printf.sprintf
let ok_n = ref 0
let wrong_n = ref 0

let test name f =
  match f () with
  | Ok () -> incr ok_n; Printf.printf "OK %s\n%!" name
  | Error m -> incr wrong_n; Printf.printf "WRONG %s: %s\n%!" name m
  | exception e -> incr wrong_n; Printf.printf "WRONG %s: exception %s\n%!" name (Printexc.to_string e)

let req c fmt = Printf.ksprintf (fun m -> if c then Ok () else Error m) fmt
let all l = match List.filter_map (function Ok () -> None | Error m -> Some m) l with [] -> Ok () | ms -> Error (String.concat "; " ms)
let starts ~prefix s = String.length s >= String.length prefix && String.sub s 0 (String.length prefix) = prefix
let raises f = match f () with _ -> false | exception _ -> true
let raises_oos f = match f () with _ -> false | exception CB.Out_of_scope _ -> true | exception _ -> false
let w4w5 = St.w4w5_build

(* ------------------------------------------------------------------ instruction words (isa 4.1.4; as dv2.ml) *)
let park = 0x6500 (* WAIT !ALWAYS, m = 00 *)
let ldi r n = 0x8000 lor (r lsl 11) lor (n land 0x7FF)
let ldi_x n = ldi 0 n
let ldi_y n = ldi 1 n
let alu p g n = 0xA000 lor (p lsl 11) lor (g lsl 10) lor (n land 0x3FF)
let mov d s = 0xCF00 lor (d lsl 3) lor s
let assert_fail1 = 0x65C1 (* ASSERT !ALWAYS #1: fails every time (d1-lat-halt-on-div) *)

(* reset, scrub, slow NCO (scope rule D4), the program, extra OPs, START core n, [tail] idle rows *)
let prog_stim ?(core = 0) ?(extra = []) ?(tail = 30) words =
  let b = B.create ~sources:[ "test_bench" ] () in
  B.reset b;
  B.goto b 256;
  List.iter (fun op -> B.cycle ~op b) [ B.wcfg core 0x03 0x00FF; B.wcfg core 0x02 0xFFFF ];
  List.iteri (fun i w -> B.cycle ~op:(B.wprog core i w) b) words;
  List.iter (fun op -> B.cycle ~op b) extra;
  B.cycle ~op:(B.ctrl core 1) b;
  B.idle b tail;
  B.to_stim b

let small = prog_stim [ ldi_x 5; ldi_y 7; alu 0 0 3; mov 3 0; park ]

let run ?scope ?(variant = "good") ?env_fault ?(faults = []) t =
  let lines = ref [] in
  let variants = CB.variant_of_string variant in
  let rtl = CB.side ~variants ?env_fault ~build:t.St.build ~mapping:CB.mapping () in
  let rtl = L.Fault.wrap faults ~mapping:CB.mapping rtl in
  let s =
    L.Run.run ?scope
      { L.Run.rtl; mapping = CB.mapping; faults; stop_at_first = false; context = 4; hooks = []; label = "test_bench";
        out = (fun l -> lines := l :: !lines) }
      t
  in
  (s, List.rev !lines)

let first_items (s : L.Run.summary) = match s.L.Run.first_mismatch with Some (k, items) -> sp "row %d: %s" k (String.concat "," items) | None -> "none"
let head_lines ls = String.concat " | " (List.filteri (fun i _ -> i < 6) (List.filter (fun l -> starts ~prefix:"SELFCHECK" l || starts ~prefix:"FIRST" l || starts ~prefix:"  MISMATCH" l || starts ~prefix:"STOP" l) ls))

(* ------------------------------------------------------------------ mapping (README 8.4) *)
let mapping_tests () =
  test "mapping.ports_only" (fun () ->
      let d = L.Mapping.default and m = CB.mapping in
      let items l = List.map fst l in
      let diff = ref [] and bad = ref [] in
      if items d.L.Mapping.rows <> items m.L.Mapping.rows then bad := "item order or set differs" :: !bad
      else
        List.iter2
          (fun (item, ds) (_, ms) ->
             match String.split_on_char '.' item with
             | [ "port"; n; f ] ->
               let want = L.Mapping.Node (sp "prog%s_%s" n (String.lowercase_ascii f)) in
               if ms <> want then bad := sp "%s is %s" item (L.Mapping.src_to_string ms) :: !bad;
               if CB.port_node (int_of_string n) f <> sp "prog%s_%s" n (String.lowercase_ascii f) then bad := sp "port_node %s %s" n f :: !bad;
               diff := item :: !diff
             | _ -> if ms <> ds then bad := sp "%s changed to %s" item (L.Mapping.src_to_string ms) :: !bad)
          d.L.Mapping.rows m.L.Mapping.rows;
      all
        [ req (!bad = []) "%s" (String.concat "; " !bad);
          req (List.length !diff = 15) "%d port rows" (List.length !diff);
          req (m.L.Mapping.inputs = d.L.Mapping.inputs) "input bindings changed";
          req (m.L.Mapping.internal = d.L.Mapping.internal) "internal rows changed" ]);
  (* round 2 (2026-11-21, README 8.13; written before the change): the ACC form of W4-E E1 (hw/README.md 15.11.1) *)
  test "mapping.acc_rows_signed" (fun () ->
      all
        (List.map
           (fun n ->
              match L.Mapping.find CB.mapping (sp "core%d.ACC" n) with
              | Some (L.Mapping.Signed x) when x = sp "core%d_acc" n -> Ok ()
              | Some s -> Error (sp "core%d.ACC is %s, want signed core%d_acc" n (L.Mapping.src_to_string s) n)
              | None -> Error (sp "core%d.ACC has no row" n))
           [ 0; 1; 2 ]))

(* ------------------------------------------------------------------ variants and environment faults (8.6, 8.7) *)
let core_names =
  [ "wrap_ignored"; "step_no_halt"; "reset_keeps_evt"; "trap_gates_ren"; "stalling_on_trap"; "alu_sub_swapped"; "djnz_x_ne_0";
    "jk_swapped"; "ext_off_by_one"; "setx_no_oe"; "evt_clear_wins"; "fw_beats_host"; "mov_osr_keeps_cnt"; "pull_ignores_txne" ]

let variant_tests () =
  test "variants.names" (fun () ->
      let good = CU.Variants.good in
      let each = List.map (fun n -> (n, try Some (CB.variant_of_string ("core=" ^ n)) with _ -> None)) core_names in
      let wiring = List.map fst CU.Wiring.planted in
      all
        [ req (CB.core_variant_names = core_names) "core names [%s]" (String.concat " " CB.core_variant_names);
          req (CB.wiring_variant_names = wiring) "wiring names [%s]" (String.concat " " CB.wiring_variant_names);
          req ((try CB.variant_of_string "good" = good with _ -> false)) "good";
          req (List.for_all (fun (_, v) -> match v with Some v -> v <> good | None -> false) each) "a core name is refused or good: %s"
            (String.concat " " (List.filter_map (fun (n, v) -> match v with Some v when v <> good -> None | _ -> Some n) each));
          req (List.for_all (fun w -> try CB.variant_of_string ("wiring=" ^ w) <> good with _ -> false) wiring) "wiring names";
          req (raises (fun () -> CB.variant_of_string "core=nope") && raises (fun () -> CB.variant_of_string "nope")
               && raises (fun () -> CB.variant_of_string "fifo=push_full_with_pop")) "unknown names must raise" ]);
  test "env_fault.names" (fun () ->
      all
        [ req (CB.env_fault_names = [ "wprog_dropped"; "op_core_swap"; "latch_never" ]) "names [%s]" (String.concat " " CB.env_fault_names);
          req ((try CB.env_fault_of_string "wprog_dropped" = CB.Wprog_dropped && CB.env_fault_of_string "op_core_swap" = CB.Op_core_swap
                    && CB.env_fault_of_string "latch_never" = CB.Latch_never with _ -> false)) "of_string";
          req (raises (fun () -> CB.env_fault_of_string "x")) "unknown must raise" ])

(* ------------------------------------------------------------------ the environment (README 8.3) *)
let sorted l = List.sort compare l
let idle_env (e : CB.env) = Array.for_all (( = ) []) e.CB.core && e.CB.host_set = 0 && e.CB.host_clr = 0 && Array.for_all (( = ) None) e.CB.wr
let env_text (e : CB.env) =
  sp "core=[%s] host=%x/%x wr=[%s] latch_full=%b"
    (String.concat " | " (Array.to_list (Array.map (fun l -> String.concat "," (List.map (fun (f, v) -> sp "%s=%x" f v) l)) e.CB.core)))
    e.CB.host_set e.CB.host_clr
    (String.concat " " (Array.to_list (Array.map (function Some (a, d) -> sp "%x:%x" a d | None -> "-") e.CB.wr)))
    e.CB.latch_full

(* a model after the reset step and [n] run rows *)
let model_at n =
  let s = Model.create ~build:w4w5 () in
  ignore (Model.step s ~rst:true ());
  for _ = 1 to n do ignore (Model.step s ()) done;
  s

let env_tests () =
  let e ?env_fault ?(m = 0) s op = CB.environment ?env_fault s ~rst:false ~m ~op in
  let only n l (x : CB.env) = sorted x.CB.core.(n) = sorted l && List.for_all (fun k -> k = n || x.CB.core.(k) = []) [ 0; 1; 2 ] && Array.for_all (( = ) None) x.CB.wr in
  test "env.reset_and_scrub" (fun () ->
      let s = Model.create ~build:w4w5 () in
      let r = CB.environment s ~rst:true ~m:0 ~op:None in
      ignore (Model.step s ~rst:true ());
      let s0 = e s (Some (B.ctrl 0 1)) in
      for _ = 1 to 100 do ignore (Model.step s ()) done;
      let s100 = e s None in
      all
        [ req (idle_env r && not r.CB.latch_full) "reset row: %s" (env_text r);
          req (Array.for_all (( = ) []) s0.CB.core && Array.for_all (( = ) (Some (0, 0))) s0.CB.wr) "scrub cycle 0 (OP ignored): %s" (env_text s0);
          req (Array.for_all (( = ) []) s100.CB.core && Array.for_all (( = ) (Some (100, 0))) s100.CB.wr) "scrub cycle 100: %s" (env_text s100) ]);
  test "env.ops_accepted" (fun () ->
      let s = model_at 256 in
      let cases =
        [ ("none", None, fun (x : CB.env) -> idle_env x);
          ("wprog core1", Some (B.wprog 1 5 0x8005), fun x -> Array.for_all (( = ) []) x.CB.core && x.CB.wr = [| None; Some (5, 0x8005); None |]);
          ("start core1", Some (B.ctrl 1 1), only 1 [ ("op_start", 1) ]);
          ("step core2", Some (B.ctrl 2 3), only 2 [ ("op_step", 1) ]);
          ("stop core0", Some (B.ctrl 0 2), only 0 [ ("op_stop", 1) ]);
          ("reset core2", Some (B.ctrl 2 4), only 2 [ ("op_reset", 1) ]);
          ("wreg core0 X", Some (B.wreg 0 0 0x55), only 0 [ ("op_wr", 1); ("op_wr_data", 0x55) ]);
          ("wreg core1 FLAG_CLR", Some (B.wreg 1 4 3), only 1 [ ("op_wr", 1); ("op_wr_idx", 4); ("op_wr_data", 3) ]);
          ("wreg core2 PC", Some (B.wreg 2 3 0x1203), only 2 [ ("op_wr", 1); ("op_wr_idx", 3); ("op_wr_data", 0x1203) ]);
          ("wcfg core0 0x09", Some (B.wcfg 0 0x09 0xBEEF), only 0 [ ("wcfg", 1); ("wcfg_addr", 9); ("wcfg_data", 0xBEEF) ]);
          ("wcfg core1 0x00 raw data", Some (B.wcfg 1 0x00 0xC123), only 1 [ ("wcfg", 1); ("wcfg_data", 0xC123) ]);
          ("push core2", Some (B.push 2 0x1234), only 2 [ ("push_tx", 1); ("push_data", 0x1234) ]);
          ("wevt", Some (B.wevt ~set:0x05 ~clr:0x80), fun x -> Array.for_all (( = ) []) x.CB.core && x.CB.host_set = 5 && x.CB.host_clr = 0x80 && Array.for_all (( = ) None) x.CB.wr) ]
      in
      all (List.map (fun (name, op, ok) -> let x = e s op in req (ok x && not x.CB.latch_full) "%s: %s" name (env_text x)) cases));
  test "env.ops_rejected" (fun () ->
      let s = model_at 256 in
      (* PARK at address 0 first (2026-11-21, run G3): on the scrubbed memory the START of the first version fetched
         the word 0x0000, which traps (isa 3.14.5), so core 0 was halted again and the "running" OPs were accepted *)
      ignore (Model.step s ~op:(B.wprog 0 0 park) ());
      ignore (Model.step s ~op:(B.ctrl 0 1) ());
      ignore (Model.step s ());
      ignore (Model.step s ());
      if Model.halted s.Model.cores.(0) then failwith "premise: core 0 must be running (PARK) when the OPs are tried";
      let cases =
        [ ("start running core0", Some (B.ctrl 0 1)); ("step running core0", Some (B.ctrl 0 3)); ("wprog running core0", Some (B.wprog 0 3 0x8001));
          ("wreg PC running core0", Some (B.wreg 0 3 1)); ("pop empty core1", Some (B.pop 1)); ("wcfg INSEL 13", Some (B.wcfg 1 0x11 0x000D));
          ("wcfg unused 0x07", Some (B.wcfg 1 0x07 0)); ("wreg index 5", Some (B.wreg 2 5 0)); ("ctrl sub 0", Some (B.ctrl 2 0));
          ("wevt 0", Some (B.wevt ~set:0 ~clr:0)) ]
      in
      all (List.map (fun (name, op) -> let x = e s op in req (idle_env x) "%s: %s" name (env_text x)) cases));
  test "env.pop_accepted_and_latch_flag" (fun () ->
      let s = model_at 256 in
      (* RX holds a word only through a PUSH from firmware; the model's own FIFO list stands in for it here *)
      s.Model.cores.(1).Model.rxf <- [ 0x77 ];
      let pop = e s (Some (B.pop 1)) in
      let empty = e s None in
      s.Model.latch <- { Model.latch_empty with Model.kind = 3 };
      let full = e s None in
      all
        [ req (only 1 [ ("pop_rx", 1) ] pop) "pop core1: %s" (env_text pop);
          req (not empty.CB.latch_full) "latch empty: %s" (env_text empty);
          req full.CB.latch_full "latch full: %s" (env_text full) ]);
  test "env.out_of_scope" (fun () ->
      let s = model_at 256 in
      let s2 = model_at 256 in
      s2.Model.cores.(1).Model.pidreg <- 5;
      let s3 = model_at 256 in
      s3.Model.rbe2 <- 1;
      all
        [ req (raises_oos (fun () -> e ~m:1 s None)) "M != 0 must be out of scope (D1)";
          req (raises_oos (fun () -> e s (Some (B.ctrl 0 6)))) "MODE OP (D2)";
          req (raises_oos (fun () -> e s (Some (B.wcfg 3 0x05 1)))) "chip configuration OP (D2)";
          req (raises_oos (fun () -> e s (Some B.clear_latch))) "latch clear OP (D2)";
          req (raises_oos (fun () -> e s (Some { Model.typ = 6; addr = 0x300; data = 1 }))) "ERR_CLR OP (D2)";
          req (raises_oos (fun () -> e s2 None)) "PIDREG != 0 in the model (D3)";
          req (raises_oos (fun () -> e s3 None)) "RBE2 != 0 in the model (D3)";
          req (not (raises (fun () -> CB.environment s ~rst:true ~m:0 ~op:None))) "a reset row is never out of scope" ]);
  (* engine V2 (2026-11-21, docs/plans/w4-f-v2/README.md 1.3, docs/plans/w4-d-v2/README.md 8.16; written before the
     change): the bench ties the engine's Env fields to 0, so a model whose engine could drive them (RXBIT set, TX_EN or
     RX_EN in BE_CTL, PKT_MODE in BE_PINS) is out of scope (rule D3 of the bench) *)
  test "env.out_of_scope_engine" (fun () ->
      let with_ f = let s = model_at 256 in f s; s in
      let rx = with_ (fun s -> s.Model.cores.(2).Model.rxbit <- 1) in
      let tx = with_ (fun s -> s.Model.cores.(0).Model.cfg.(0x08) <- 0x0001) in
      let rxe = with_ (fun s -> s.Model.cores.(1).Model.cfg.(0x08) <- 0x0002) in
      let pkt = with_ (fun s -> s.Model.cores.(0).Model.cfg.(0x13) <- 0x0020) in
      let other = with_ (fun s -> s.Model.cores.(0).Model.cfg.(0x08) <- 0x001C; s.Model.cores.(1).Model.cfg.(0x13) <- 0x0013) in
      all
        [ req (raises_oos (fun () -> e rx None)) "RXBIT = 1 in the model (core 2) must be out of scope";
          req (raises_oos (fun () -> e tx None)) "BE_CTL TX_EN (core 0) must be out of scope";
          req (raises_oos (fun () -> e rxe None)) "BE_CTL RX_EN (core 1) must be out of scope";
          req (raises_oos (fun () -> e pkt None)) "BE_PINS PKT_MODE (core 0) must be out of scope";
          req (not (raises (fun () -> e other None))) "BE_CTL 0x001C and BE_PINS 0x0013 (no direction, no packet mode) must be in scope";
          req (not (raises (fun () -> CB.environment rx ~rst:true ~m:0 ~op:None))) "a reset row is never out of scope" ]);
  test "env.faults" (fun () ->
      let s = model_at 256 in
      let wd = e ~env_fault:CB.Wprog_dropped s (Some (B.wprog 0 1 0x8001)) in
      let sw = e ~env_fault:CB.Op_core_swap s (Some (B.ctrl 0 1)) in
      let swp = e ~env_fault:CB.Op_core_swap s (Some (B.wprog 0 1 0x8001)) in
      let ln = e ~env_fault:CB.Latch_never s None in
      let sc = e ~env_fault:CB.Wprog_dropped (model_at 10) None in
      all
        [ req (idle_env wd) "wprog_dropped: %s" (env_text wd);
          req (only 1 [ ("op_start", 1) ] sw) "op_core_swap START core0: %s" (env_text sw);
          req (swp.CB.wr = [| Some (1, 0x8001); None; None |]) "op_core_swap keeps port writes: %s" (env_text swp);
          req ln.CB.latch_full "latch_never: %s" (env_text ln);
          req (Array.for_all (( = ) (Some (10, 0))) sc.CB.wr) "wprog_dropped keeps the scrub: %s" (env_text sc) ])

(* ------------------------------------------------------------------ circuit and side (README 8.2, 8.5) *)
let side_tests () =
  (* round 2 (2026-11-21, README 8.13; hw/README.md 15.10 port changes of E1 and E2, 15.12.5; written before the
     change): the bench drives exactly the Env fields of the pin, op_mode = op_mode_val = 0 (MODE OPs are out of
     scope, README 8.3), and no field the RTL removed (tickp, tick_d in E1; init_hold in E2) *)
  test "circuit.env_fields_at_pin" (fun () ->
      let fields = List.filter (fun f -> f <> "dout" && f <> "latched") (CU.Env.to_list CU.Env.port_names) in
      let driven = CB.op_fields @ CB.zero_fields in
      let stale = List.filter (fun f -> not (List.mem f fields)) driven in
      let undriven = List.filter (fun f -> not (List.mem f driven)) fields in
      let dup = List.filter (fun f -> List.mem f CB.zero_fields) CB.op_fields in
      all
        [ req (stale = []) "driven fields that Core_units.Env lacks: %s" (String.concat " " stale);
          req (undriven = []) "Env fields without a source: %s" (String.concat " " undriven);
          req (dup = []) "fields both from the OP and tied to 0: %s" (String.concat " " dup);
          req (List.mem "op_mode" CB.zero_fields && List.mem "op_mode_val" CB.zero_fields) "op_mode, op_mode_val not tied to 0";
          req (not (List.exists (fun f -> List.mem f CB.zero_fields) [ "tickp"; "tick_d"; "init_hold" ])) "a removed field is still driven" ]);
  (* engine V2 (2026-11-21, docs/plans/w4-f-v2/README.md 1.3; written before the change): the 11 Env fields of W4-F
     (hw/README.md 18.3, 18.10.1) are tied to 0 and are input ports env<n>_<field> of the bench circuit *)
  test "circuit.engine_env_ports" (fun () ->
      let eng = [ "rxbit"; "eng_out_we"; "eng_out_val"; "eng_oe_we"; "eng_oe_val"; "eng_ins"; "eng_ins_bit"; "eng_clr"; "eng_close"; "eng_push"; "eng_push_word" ] in
      let fields = CU.Env.to_list CU.Env.port_names in
      let c = CB.circuit () in
      let sim = Hardcaml.Cyclesim.create c in
      let ins = List.map fst (Hardcaml.Cyclesim.in_ports sim) in
      all
        [ req (List.for_all (fun f -> List.mem f fields) eng) "Env lacks: %s" (String.concat " " (List.filter (fun f -> not (List.mem f fields)) eng));
          req (List.for_all (fun f -> List.mem f CB.zero_fields) eng) "not tied to 0: %s" (String.concat " " (List.filter (fun f -> not (List.mem f CB.zero_fields)) eng));
          req (not (List.exists (fun f -> List.mem f CB.op_fields) eng)) "an engine field is driven from the OP";
          req (List.for_all (fun n -> List.for_all (fun f -> List.mem (CB.env_port n f) ins) eng) [ 0; 1; 2 ]) "missing ports: %s"
            (String.concat " " (List.concat_map (fun n -> List.filter_map (fun f -> let p = CB.env_port n f in if List.mem p ins then None else Some p) eng) [ 0; 1; 2 ])) ]);
  (* the side builds at the pin and has the input ports env<n>_op_mode, env<n>_op_mode_val (Mode_init reads them on
     every core, hw/README.md 15.12.1) *)
  test "circuit.op_mode_ports" (fun () ->
      let rtl = CB.side ~build:w4w5 ~mapping:CB.mapping () in
      let ins = rtl.L.Rtl.input_ports in
      all
        (List.concat_map
           (fun n -> [ req (List.mem (CB.env_port n "op_mode") ins) "no port %s" (CB.env_port n "op_mode");
                       req (List.mem (CB.env_port n "op_mode_val") ins) "no port %s" (CB.env_port n "op_mode_val") ])
           [ 0; 1; 2 ]));
  test "circuit.env_ports" (fun () ->
      let c = CB.circuit () in
      let sim = Hardcaml.Cyclesim.create c in
      let ins = List.map fst (Hardcaml.Cyclesim.in_ports sim) in
      let fields = CU.Env.to_list CU.Env.port_names in
      let want =
        List.concat_map (fun n -> List.filter_map (fun f -> if f = "dout" || f = "latched" then None else Some (CB.env_port n f)) fields) [ 0; 1; 2 ]
        @ [ "rst_sync_n"; "ext"; "op_valid"; "op_type"; "op_addr"; "op_data"; "trace"; "frame"; "bench_latch_full"; "host_evt_set"; "host_evt_clr" ]
        @ List.concat_map (fun n -> [ sp "bench%d_wr" n; sp "bench%d_waddr" n; sp "bench%d_wdata" n ]) [ 0; 1; 2 ]
      in
      let missing = List.filter (fun p -> not (List.mem p ins)) want in
      all
        [ req (missing = []) "input ports missing: %s" (String.concat " " missing);
          req (List.for_all (fun n -> CB.env_port n "op_start" = sp "env%d_op_start" n) [ 0; 1; 2 ]) "env_port names" ]);
  test "side.selfcheck_scope_pass" (fun () ->
      let rtl = CB.side ~build:w4w5 ~mapping:CB.mapping () in
      let p = L.Run.selfcheck_scope (Some L.Scope.d) ~rtl ~mapping:CB.mapping ~build:w4w5 in
      all
        [ req (p = []) "%d problems: %s" (List.length p) (String.concat " | " (List.filteri (fun i _ -> i < 8) p));
          req (rtl.L.Rtl.side = "bench") "side %s" rtl.L.Rtl.side;
          (* 2026-11-21 (run G3): the first version required more than 300 registers, a number guessed before the
             code (no contract line); the bench has 192, the same set as Cs_side of its circuit
             (side.static_equals_cs_side). Replaced by what the count stood for, derived from the mapping: every RTL
             name of every compared post row (S_D, register-array FIFO storage expanded to 8, read pointers) and
             every internal row is a register or memory of the side; the same predicate must reject the list
             without core0_x (its own red case). *)
          (let need =
             List.sort_uniq compare
               (List.concat_map
                  (fun (i, src) -> if List.mem i L.Mapping.pre_items || not (L.Scope.compared L.Scope.d i) then [] else L.Mapping.nodes_d ~depth:8 src)
                  CB.mapping.L.Mapping.rows
                @ List.map fst CB.mapping.L.Mapping.internal)
           in
           let missing regs = List.filter (fun n -> not (List.mem n regs)) need in
           let m = missing rtl.L.Rtl.registers and m_bad = missing (List.filter (( <> ) "core0_x") rtl.L.Rtl.registers) in
           all
             [ req (m = []) "%d of %d mapped names are not registers of the side: %s" (List.length m) (List.length need)
                 (String.concat " " (List.filteri (fun i _ -> i < 12) m));
               req (List.length need > 150) "only %d mapped register names" (List.length need);
               req (m_bad = [ "core0_x" ]) "the check does not see core0_x dropped: %s" (String.concat " " m_bad) ]) ]);
  test "side.selfcheck_full_left_out_only" (fun () ->
      let rtl = CB.side ~build:w4w5 ~mapping:CB.mapping () in
      let p = L.Run.selfcheck ~rtl ~mapping:CB.mapping ~build:w4w5 in
      let other =
        List.filter
          (fun l -> match String.split_on_char ' ' l with "node-unresolved" :: item :: _ -> not (List.mem (String.sub item 0 (String.length item - 1)) L.Scope.d.L.Scope.left_out) | _ -> true)
          p
      in
      all [ req (p <> []) "no problem: the bench must lack the left-out state"; req (other = []) "problems other than node-unresolved of L_D: %s" (String.concat " | " other) ]);
  test "side.static_equals_cs_side" (fun () ->
      let c = CB.circuit () in
      let cs = Lockstep_cyclesim.Cs_side.of_circuit ~mapping:CB.mapping c in
      let rtl = CB.side ~build:w4w5 ~mapping:CB.mapping () in
      let names =
        List.concat_map (fun (_, src) -> L.Mapping.nodes_d ~depth:8 src) CB.mapping.L.Mapping.rows @ List.map fst CB.mapping.L.Mapping.internal
        @ [ "no_such_signal"; "u0_ren"; "env1_op_start"; "evt_q"; "bench_sink" ]
      in
      let rdiff = List.filter (fun n -> cs.L.Rtl.resolves n <> rtl.L.Rtl.resolves n) names in
      all
        [ req (sorted cs.L.Rtl.registers = sorted rtl.L.Rtl.registers) "registers differ (%d vs %d)" (List.length cs.L.Rtl.registers) (List.length rtl.L.Rtl.registers);
          req (sorted cs.L.Rtl.input_ports = sorted rtl.L.Rtl.input_ports) "input ports differ";
          req (rdiff = []) "resolves differs for %s" (String.concat " " rdiff) ]);
  test "side.reads" (fun () ->
      let rtl = CB.side ~build:w4w5 ~mapping:CB.mapping () in
      let sd = List.filter (fun (i, _) -> L.Scope.compared L.Scope.d i) CB.mapping.L.Mapping.rows in
      let pre = List.filter (fun (i, _) -> List.mem i L.Mapping.pre_items) sd and post = List.filter (fun (i, _) -> not (List.mem i L.Mapping.pre_items)) sd in
      rtl.L.Rtl.apply ~row:0 ~rst:St.Low ~first:true ~m:0 ~op:None;
      let nodes l = List.concat_map (fun (_, src) -> match src with L.Mapping.Fifo (_, rd) -> [ rd ] | src -> L.Mapping.nodes src) l in
      let pre_missing = List.filter (fun n -> rtl.L.Rtl.read_pre n = None) (nodes pre) in
      rtl.L.Rtl.edge ();
      let post_missing = List.filter (fun n -> rtl.L.Rtl.read_post n = None) (nodes post) in
      let fifo_missing =
        List.concat_map
          (fun (i, src) -> match src with L.Mapping.Fifo (mem, _) -> List.filter_map (fun k -> if rtl.L.Rtl.read_mem mem k = None then Some (sp "%s[%d]" i k) else None) [ 0; 7 ] | _ -> [])
          post
      in
      all
        [ req (pre_missing = []) "pre reads missing: %s" (String.concat " " pre_missing);
          req (post_missing = []) "post reads missing: %s" (String.concat " " post_missing);
          req (fifo_missing = []) "FIFO words missing: %s" (String.concat " " fifo_missing);
          req (rtl.L.Rtl.mem_size "core0_txf_mem_<k>" = Some 8) "FIFO size" ])

(* ------------------------------------------------------------------ runs (README 8.6, 8.7, 8.10) *)
let run_tests () =
  let sd = Some L.Scope.d in
  test "run.small_green_scope" (fun () ->
      let s, ls = run ?scope:sd small in
      req (s.L.Run.exit_code = 5 && starts ~prefix:"RESULT scope=D 0 mismatches in the compared subset (" s.L.Run.result)
        "exit %d: %s; %s" s.L.Run.exit_code s.L.Run.result (head_lines ls));
  test "run.full_is_error" (fun () ->
      let s, _ = run small in
      req (s.L.Run.exit_code = 2 && starts ~prefix:"RESULT ERROR: self-check failed (" s.L.Run.result) "exit %d: %s" s.L.Run.exit_code s.L.Run.result);
  test "run.env_fault_wprog_dropped_red" (fun () ->
      let s, ls = run ?scope:sd ~env_fault:CB.Wprog_dropped small in
      req (s.L.Run.exit_code = 1 && (match s.L.Run.first_mismatch with Some (_, items) -> List.mem "port.0.WEN" items | None -> false)) "exit %d, first %s: %s; %s" s.L.Run.exit_code (first_items s) s.L.Run.result (head_lines ls));
  test "run.env_fault_op_core_swap_red" (fun () ->
      let s, _ = run ?scope:sd ~env_fault:CB.Op_core_swap small in
      req (s.L.Run.exit_code = 1) "exit %d, first %s: %s" s.L.Run.exit_code (first_items s) s.L.Run.result);
  test "run.variant_mov_osr_keeps_cnt_red" (fun () ->
      let s, _ = run ?scope:sd ~variant:"core=mov_osr_keeps_cnt" small in
      req (s.L.Run.exit_code = 1 && (match s.L.Run.first_mismatch with Some (_, items) -> List.mem "core0.OSR_CNT" items | None -> false)) "exit %d, first %s: %s" s.L.Run.exit_code (first_items s) s.L.Run.result);
  test "run.harness_fault_red_at_its_row" (fun () ->
      let s, _ = run ?scope:sd ~faults:[ L.Fault.of_string "flip:core0_x:0@290" ] small in
      req (s.L.Run.exit_code = 1 && (match s.L.Run.first_mismatch with Some (290, items) -> List.mem "core0.X" items | _ -> false)) "exit %d, first %s: %s" s.L.Run.exit_code (first_items s) s.L.Run.result);
  (* HALT_ON_DIV (isa 3.14.5 L2365, 8.9.6): the latch take of the bench (README 8.2) *)
  let hod = prog_stim ~extra:[ B.wcfg 0 0x15 1 ] [ assert_fail1; ldi_x 1; park ] in
  test "run.halt_on_div_green" (fun () ->
      let s, ls = run ?scope:sd hod in
      req (s.L.Run.exit_code = 5) "exit %d: %s; %s" s.L.Run.exit_code s.L.Run.result (head_lines ls));
  test "run.halt_on_div_latch_never_red" (fun () ->
      let s, _ = run ?scope:sd ~env_fault:CB.Latch_never hod in
      req (s.L.Run.exit_code = 1) "exit %d, first %s: %s" s.L.Run.exit_code (first_items s) s.L.Run.result)

let () =
  mapping_tests ();
  variant_tests ();
  env_tests ();
  side_tests ();
  run_tests ();
  Printf.printf "BENCH-UNIT SUMMARY ok=%d wrong=%d\n" !ok_n !wrong_n;
  exit (if !wrong_n = 0 then 0 else 1)
