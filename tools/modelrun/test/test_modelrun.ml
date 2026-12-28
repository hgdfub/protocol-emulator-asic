(* Tests of tools/modelrun (W3-U step U1, docs/plans/2026-11-14-w3u-subplan.md).

   One PASS/FAIL line per check; exit 1 on any failure. Expected times are derived from isa.md, not from the
   runner:
   - 1.8: cycle c is the interval from edge c to edge c+1. modelrun puts edge c at c * period ns, edge 0 being
     the start of cycle 0 (cycle counter 0, the first cycle after the reset cycle).
   - 1.5 P3: pad to V is always 2 cycles; a pad level captured by the first stage at edge c-1 is V in cycle c.
     1.6: a pad change during cycle t is sampled at edge t+1 and is in VIS in cycle t+2. So an edge-aligned
     change at t * period is V at (t+2) * period: exactly 2 cycles after the change, 1 after the capture edge.
   - 1.6: a direct vpin output written by an instruction in cycle c is on the pad in cycle c+1; fastest pin-in
     to pin-out: a change in cycle t, WAIT retires t+2, SETX t+3, the pad changes at edge t+4.
   - 3.14.2 (and the mon tests of model/test/t_more.ml): START in cycle h, refetch h+1, first issue h+2.
     1.5 OP table: a WPROG writes in its own cycle (port MEN WEN, the port test of model/test/t_more.ml); a
     configuration OP in cycle t is effective from cycle t+1.
   The VCD is read back by the small reader below, written independently of the writer. The CLI's VCD is
   also read by test/judges/vcd1.py parse_file (python3). Fixture scripts and hex files: fixtures/. *)
open Modelrun_model
module M = Model
module R = Modelrun

exception Check of string

let sp = Printf.sprintf
let fail fmt = Printf.ksprintf (fun m -> raise (Check m)) fmt
let ok what c = if not c then raise (Check what)

let results : (string * string option) list ref = ref []

let test name f =
  let r =
    try f (); None with
    | Check m -> Some m
    | e -> Some ("exception " ^ Printexc.to_string e)
  in
  results := (name, r) :: !results

let report () =
  let l = List.rev !results in
  List.iter (function n, None -> Printf.printf "PASS %s\n" n | n, Some m -> Printf.printf "FAIL %s: %s\n" n m) l;
  let f = List.length (List.filter (fun (_, r) -> r <> None) l) in
  Printf.printf "SUMMARY: %d tests, %d passed, %d failed\n" (List.length l) (List.length l - f) f;
  if f > 0 then exit 1

let contains s sub =
  let n = String.length s and m = String.length sub in
  let rec go i = i + m <= n && (String.sub s i m = sub || go (i + 1)) in
  go 0

let read_file f = In_channel.with_open_bin f In_channel.input_all
let write_file f s = Out_channel.with_open_bin f (fun oc -> Out_channel.output_string oc s)
let rm f = if Sys.file_exists f then Sys.remove f
let need f = if not (Sys.file_exists f) then fail "the CLI wrote no %s" f

(* ---------------------------------------------------------------- an independent VCD reader *)

type wave = {
  scopes : int;
  vars : (string * string * string * string) list;  (* type, width, id, name; declaration order *)
  ch : (string, (int * int) list) Hashtbl.t;        (* name -> [(time ns, value)], changes only, time order *)
  end_ns : int;
}

let words s =
  String.map (fun c -> if c = '\n' || c = '\t' || c = '\r' then ' ' else c) s
  |> String.split_on_char ' ' |> List.filter (fun w -> w <> "")

let ps_of_timescale ts =
  let i = ref 0 and n = ref 0 in
  while !i < String.length ts && ts.[!i] >= '0' && ts.[!i] <= '9' do
    n := (!n * 10) + Char.code ts.[!i] - 48; incr i
  done;
  let k =
    match String.sub ts !i (String.length ts - !i) with
    | "s" -> 1_000_000_000_000 | "ms" -> 1_000_000_000 | "us" -> 1_000_000 | "ns" -> 1000 | "ps" -> 1
    | u -> fail "VCD: unknown timescale unit %S" u
  in
  if !n = 0 then fail "VCD: bad timescale %S" ts;
  !n * k

let read_vcd text =
  let toks = Array.of_list (words text) in
  let n = Array.length toks in
  let i = ref 0 and fin = ref false in
  let timescale = ref None and scopes = ref 0 and vars = ref [] in
  while not !fin do
    if !i >= n then fail "VCD: no $enddefinitions";
    let tok = toks.(!i) in
    if tok.[0] <> '$' then fail "VCD: unexpected %S in the header" tok;
    let j = ref (!i + 1) in
    while !j < n && toks.(!j) <> "$end" do incr j done;
    if !j >= n then fail "VCD: %s without $end" tok;
    let body = Array.to_list (Array.sub toks (!i + 1) (!j - !i - 1)) in
    (match tok, body with
     | "$timescale", _ -> timescale := Some (String.concat "" body)
     | "$scope", _ -> incr scopes
     | "$var", [ ty; w; id; name ] -> vars := (ty, w, id, name) :: !vars
     | "$var", _ -> fail "VCD: bad $var %s" (String.concat " " body)
     | "$enddefinitions", _ -> fin := true
     | _ -> ());
    i := !j + 1
  done;
  let vars = List.rev !vars in
  let scale = match !timescale with Some t -> ps_of_timescale t | None -> fail "VCD: no $timescale" in
  let names = Hashtbl.create 64 and ch = Hashtbl.create 64 in
  List.iter
    (fun (_, w, id, name) ->
       if w <> "1" then fail "VCD: %s has width %s" name w;
       if Hashtbl.mem names id then fail "VCD: id %s declared twice" id;
       Hashtbl.replace names id name;
       Hashtbl.replace ch name [])
    vars;
  let t = ref (-1) in
  for k = !i to n - 1 do
    let tok = toks.(k) in
    if tok = "$dumpvars" || tok = "$end" then ()
    else if tok.[0] = '#' then begin
      let ps = int_of_string (String.sub tok 1 (String.length tok - 1)) * scale in
      if ps mod 1000 <> 0 then fail "VCD: time %s is not a whole ns" tok;
      if ps / 1000 < !t then fail "VCD: time goes back at %s" tok;
      t := ps / 1000
    end
    else begin
      if !t < 0 then fail "VCD: value change %s before the first time" tok;
      let v = match tok.[0] with '0' -> 0 | '1' -> 1 | _ -> fail "VCD: value %S is not 0 or 1" tok in
      let id = String.sub tok 1 (String.length tok - 1) in
      let name = match Hashtbl.find_opt names id with Some x -> x | None -> fail "VCD: undeclared id %S" id in
      match Hashtbl.find ch name with
      | (t0, v0) :: _ when t0 = !t && v0 <> v -> fail "VCD: %s takes two values at %d ns" name !t
      | (_, v0) :: _ when v0 = v -> ()
      | l -> Hashtbl.replace ch name ((!t, v) :: l)
    end
  done;
  Hashtbl.filter_map_inplace (fun _ l -> Some (List.rev l)) ch;
  List.iter
    (fun (_, _, _, name) -> match Hashtbl.find ch name with (0, _) :: _ -> () | _ -> fail "VCD: %s has no value at 0" name)
    vars;
  { scopes = !scopes; vars; ch; end_ns = !t }

(* ---------------------------------------------------------------- helpers *)

let show l = "[" ^ String.concat "; " (List.map (fun (t, v) -> sp "%d:%d" t v) l) ^ "]"
let pads = List.init 5 (sp "ui_in_%d") @ List.init 8 (sp "uio_in_%d")
let outs = List.init 7 (sp "uo_out_%d") @ List.init 8 (sp "uio_out_%d") @ List.init 8 (sp "uio_oe_%d")
let vees = List.map (fun p -> "v_" ^ p) pads
let all_names = pads @ outs @ vees

let chg w name = match Hashtbl.find_opt w.ch name with Some l -> l | None -> fail "the VCD has no wire %s" name

let expect w name want =
  let got = chg w name in
  if got <> want then fail "%s: got %s, want %s" name (show got) (show want)

let quiet w except = List.iter (fun n -> if not (List.mem n except) then expect w n [ (0, 0) ]) all_names

let first_rise w name =
  match List.find_opt (fun (t, v) -> t > 0 && v = 1) (chg w name) with
  | Some (t, _) -> t
  | None -> fail "%s never rises" name

let fx = "fixtures"
let run_file ?on_cycle f = R.run ?on_cycle (R.parse_file (Filename.concat fx f))
let wave_file f = read_vcd (run_file f).R.vcd
let cli = "../modelrun_cli.exe"

(* vcd1.parse_file (and [extra] python statements on the parsed wave [w]); returns the exit code and output *)
let py file extra =
  let cmd =
    sp "python3 -I -c 'import sys; sys.path.insert(0, \"../../../test/judges\"); import vcd1; w = vcd1.parse_file(sys.argv[1]); %s print(len(w.names()), w.end_time)' %s > py.out 2>&1"
      extra file
  in
  let rc = Sys.command cmd in
  (rc, String.trim (read_file "py.out"))

(* ---------------------------------------------------------------- tests *)

let () =
  (* ---- (1) V-13: the pad wires keep the stimulus time, V is 2 cycles later (isa 1.5 P3, 1.6) ---- *)
  test "v13.pad_wire_keeps_the_stimulus_time (uio_in_0 at 6000, 6100 ns)" (fun () ->
      let w = wave_file "pulse20.txt" in
      expect w "uio_in_0" [ (0, 0); (6000, 1); (6100, 0) ]);
  test "v13.v_is_2_cycles_after_an_edge_aligned_change (captured at edge 301, V in cycle 302)" (fun () ->
      let w = wave_file "pulse20.txt" in
      expect w "v_uio_in_0" [ (0, 0); (6040, 1); (6140, 0) ];
      List.iter2
        (fun (tp, _) (tv, _) -> if tv - tp <> 2 * 20 then fail "pad change %d -> V %d: %d ns, want 40" tp tv (tv - tp))
        (List.tl (chg w "uio_in_0")) (List.tl (chg w "v_uio_in_0")));
  test "v13.mid_cycle_change_is_sampled_at_the_next_edge (6010 -> edge 301 -> V 6040)" (fun () ->
      let w = wave_file "pulse20.txt" in
      expect w "uio_in_1" [ (0, 0); (6010, 1); (6110, 0) ];
      expect w "v_uio_in_1" [ (0, 0); (6040, 1); (6140, 0) ]);
  test "v13.pulse_between_two_edges_never_reaches_V" (fun () ->
      let w = wave_file "pulse20.txt" in
      expect w "uio_in_2" [ (0, 0); (6005, 1); (6015, 0) ];
      expect w "v_uio_in_2" [ (0, 0) ]);
  test "v13.time0_level_is_held_from_before_the_run" (fun () ->
      let w = wave_file "pulse20.txt" in
      expect w "ui_in_3" [ (0, 1) ];
      expect w "v_ui_in_3" [ (0, 1) ]);
  test "v13.no_other_wire_moves" (fun () ->
      let w = wave_file "pulse20.txt" in
      quiet w [ "uio_in_0"; "uio_in_1"; "uio_in_2"; "ui_in_3"; "v_uio_in_0"; "v_uio_in_1"; "v_uio_in_2"; "v_ui_in_3" ]);
  test "v13.period_25ns (7500 -> V 7550; 7510 -> V 7550)" (fun () ->
      let w = wave_file "pulse25.txt" in
      expect w "uio_in_0" [ (0, 0); (7500, 1); (7625, 0) ];
      expect w "v_uio_in_0" [ (0, 0); (7550, 1); (7675, 0) ];
      expect w "ui_in_1" [ (0, 0); (7510, 1) ];
      expect w "v_ui_in_1" [ (0, 0); (7550, 1) ];
      ok "VCD ends at 320 * 25 ns" (w.end_ns = 8000));

  (* ---- (2) a hand-written program drives a pad through the crossbar ---- *)
  let drive p f =
    test (sp "pin.program_drives_uio0_and_uo0 at %d ns (SETX in 264, 265 -> pad edges 265, 266)" p) (fun () ->
        let w = wave_file f in
        expect w "uio_oe_0" [ (0, 0); (265 * p, 1) ];
        expect w "uio_out_0" [ (0, 0); (265 * p, 1); (266 * p, 0) ];
        expect w "uo_out_0" [ (0, 0); (265 * p, 1); (266 * p, 0) ];
        quiet w [ "uio_oe_0"; "uio_out_0"; "uo_out_0" ];
        ok "VCD ends at 280 cycles" (w.end_ns = 280 * p))
  in
  drive 20 "drive20.txt";
  drive 25 "drive25.txt";
  (* V-13 red case: a turnaround measured on the pad-side wires includes the synchronizer's 2 cycles *)
  test "turnaround.pad_side_is_4_cycles (ui_in_0 at 6000 -> uio_out_0 at 6080; isa 1.6)" (fun () ->
      let w = wave_file "turnaround.txt" in
      expect w "ui_in_0" [ (0, 0); (6000, 1) ];
      expect w "v_ui_in_0" [ (0, 0); (6040, 1) ];
      expect w "uio_out_0" [ (0, 0); (6080, 1) ];
      expect w "uio_oe_0" [ (0, 0); (6080, 1) ];
      let pad_side = first_rise w "uio_out_0" - first_rise w "ui_in_0"
      and v_side = first_rise w "uio_out_0" - first_rise w "v_ui_in_0" in
      if pad_side <> 4 * 20 then fail "pad-side turnaround %d ns, want 80 (synchronizer included)" pad_side;
      if pad_side - v_side <> 2 * 20 then fail "pad side - V side = %d ns, want the synchronizer's 40" (pad_side - v_side));
  test "turnaround.mid_cycle_stimulus (ui_in_0 at 6013 -> uio_out_0 at 6080, 67 ns)" (fun () ->
      let w = wave_file "turnaround_mid.txt" in
      expect w "ui_in_0" [ (0, 0); (6013, 1) ];
      expect w "v_ui_in_0" [ (0, 0); (6040, 1) ];
      expect w "uio_out_0" [ (0, 0); (6080, 1) ]);

  (* ---- (3) OPs land in the cycles the script names ---- *)
  let tbl = Hashtbl.create 400 in
  let opr = lazy (run_file ~on_cycle:(fun c _ o -> Hashtbl.replace tbl c o) "opcycles.txt") in
  let at c =
    ignore (Lazy.force opr);
    match Hashtbl.find_opt tbl c with Some o -> o | None -> fail "no outputs reported for cycle %d" c
  in
  test "op.wprog_lands_in_the_named_cycles (load 256 core0; load 300 core1 pc 5-7; op 310 wprog 2)" (fun () ->
      let port c i = (at c).M.ports.(i) in
      let is_wprog c i pc w =
        let p = port c i in
        p.M.men && p.M.wen && (not p.M.ren) && p.M.paddr = Some pc && p.M.din = w
      in
      List.iteri (fun k w -> if not (is_wprog (300 + k) 1 (5 + k) w) then fail "cycle %d: no WPROG core1 pc %d" (300 + k) (5 + k))
        [ 0x1111; 0x2222; 0x3333 ];
      List.iter (fun c -> if (port c 1).M.wen then fail "cycle %d: core1 WEN" c) [ 299; 303 ];
      ok "cycle 310: WPROG core2 pc 9 0xABCD" (is_wprog 310 2 9 0xABCD);
      List.iter (fun c -> if (port c 2).M.wen then fail "cycle %d: core2 WEN" c) [ 309; 311 ];
      ok "cycles 256, 257: WPROG core0 pc 0, 1" (is_wprog 256 0 0 0xCA11 && is_wprog 257 0 1 0x6500);
      ok "cycle 258: core0 WEN 0" (not (port 258 0).M.wen));
  test "op.start_lands_in_the_named_cycle (start 270: halted in 270, refetch 271, issue 272)" (fun () ->
      let m c = (at c).M.mons.(0) in
      ok "cycle 270: halted, no refetch" ((m 270).M.halted_c && not (m 270).M.refetch);
      ok "cycle 271: refetch" (m 271).M.refetch;
      ok "cycle 272: first issue" (m 272).M.issue);
  test "op.wcfg_effective_from_the_next_cycle (op 290 OSEL uio[0] -> pad at edge 291)" (fun () ->
      let w = read_vcd (Lazy.force opr).R.vcd in
      expect w "uio_oe_0" [ (0, 0); (291 * 20, 1) ];
      expect w "uio_out_0" [ (0, 0); (291 * 20, 1) ]);
  test "op.on_cycle_sees_every_cycle_once (0..319)" (fun () ->
      ignore (Lazy.force opr);
      ok "320 cycles" (Hashtbl.length tbl = 320 && Hashtbl.mem tbl 0 && Hashtbl.mem tbl 319));
  test "export.final_state_after_wreg_push_wevt" (fun () ->
      let t = R.export_text (run_file "export.txt").R.final in
      let lines = String.split_on_char '\n' t in
      List.iter (fun l -> if not (List.mem l lines) then fail "export lacks the line %S" l)
        [ "CYCLE 0x136"; "core0.X 0x1234"; "core1.TXF.COUNT 0x1"; "core1.TXF.0 0xAB"; "EVT 0x5";
          (* U1 repair (docs/plans/w3-modelrun-tdd/u1-repair.txt): the "core0.LEARN_REGS NM" placeholder of the
             delivery-0 model became the LEARN interface fields in WP7 delivery 1 (0c67739, model.ml export) *)
          "core0.LEARN.LVL 0x0"; "core0.LEARN.VALID 0x0"; "core0.LEARN.REQ 0x0" ]);
  test "note.rejected_op_is_reported (second START while running)" (fun () ->
      let r = run_file "reject.txt" in
      let has c = List.exists (fun n -> contains n (sp "cycle %d:" c) && contains n "rejected") r.R.notes in
      ok "a note for cycle 301" (has 301);
      ok "no note for cycle 300" (not (has 300)));

  (* ---- (4) determinism ---- *)
  test "det.same_script_twice_in_process_identical_bytes" (fun () ->
      let a = (run_file "drive20.txt").R.vcd and b = (run_file "drive20.txt").R.vcd in
      ok "a VCD was produced" (contains a "$enddefinitions");
      ok "identical bytes" (a = b));
  test "det.cli_twice_1s_apart_identical_bytes_and_equal_to_the_library" (fun () ->
      rm "det1.vcd"; rm "det2.vcd";
      let rc1 = Sys.command (sp "%s fixtures/drive20.txt det1.vcd > det1.log 2>&1" cli) in
      ignore (Sys.command "sleep 1.1");
      let rc2 = Sys.command (sp "%s fixtures/drive20.txt det2.vcd > det2.log 2>&1" cli) in
      if rc1 <> 0 || rc2 <> 0 then fail "CLI exit codes %d, %d" rc1 rc2;
      need "det1.vcd"; need "det2.vcd";
      let a = read_file "det1.vcd" and b = read_file "det2.vcd" in
      ok "a VCD was produced" (contains a "$enddefinitions");
      ok "identical bytes" (a = b);
      ok "equal to the in-process VCD" (a = (run_file "drive20.txt").R.vcd));

  (* ---- (5) test/judges/vcd1.py accepts the CLI's VCDs ---- *)
  test "vcd1.parse_file_accepts_the_cli_outputs (49 wires; end 5600 and 6400 ns)" (fun () ->
      List.iter
        (fun (script, out, want) ->
           rm out;
           let rc = Sys.command (sp "%s fixtures/%s %s > cli.log 2>&1" cli script out) in
           if rc <> 0 then fail "CLI on %s: exit %d" script rc;
           need out;
           let rc, o = py out "" in
           if rc <> 0 then fail "vcd1.parse_file(%s): exit %d: %s" out rc o;
           if o <> want then fail "vcd1 on %s: %S, want %S" out o want)
        [ ("drive20.txt", "drive20.vcd", "49 5600"); ("pulse20.txt", "pulse20.vcd", "49 6400") ]);
  test "vcd1.validate_view_pad_accepts_an_on_grid_run (clk 20 ns)" (fun () ->
      rm "grid.vcd";
      let rc = Sys.command (sp "%s fixtures/drive20.txt grid.vcd > cli.log 2>&1" cli) in
      if rc <> 0 then fail "CLI exit %d" rc;
      need "grid.vcd";
      let rc, o = py "grid.vcd" "vcd1.validate_view(w, {\"view\": \"pad\", \"clk_ns\": 20});" in
      if rc <> 0 then fail "validate_view: exit %d: %s" rc o);
  test "vcd.header_1ns_one_scope_49_scalar_wires_in_order" (fun () ->
      let r = run_file "drive20.txt" in
      ok "$timescale 1ns $end" (contains r.R.vcd "$timescale 1ns $end");
      let w = read_vcd r.R.vcd in
      ok "one $scope" (w.scopes = 1);
      let names = List.map (fun (_, _, _, n) -> n) w.vars in
      if names <> all_names then fail "wires %s" (String.concat "," names);
      List.iter (fun (ty, wd, _, n) -> if ty <> "wire" || wd <> "1" then fail "%s is %s %s" n ty wd) w.vars);

  (* ---- invalid outputs and model limits stop the run ---- *)
  test "invalid.host_error_stops_the_run (isa 6.2.3; outputs invalid from cycle 263)" (fun () ->
      match run_file "hosterr.txt" with
      | _ -> fail "the run finished; want Run_error at cycle 263"
      | exception R.Run_error m ->
        ok (sp "message %S names cycle 263 and the host error" m) (contains m "cycle 263" && contains m "host error"));
  test "invalid.cli_exits_1_and_leaves_no_vcd (a stale one is removed)" (fun () ->
      write_file "err.vcd" "stale\n";
      let rc = Sys.command (sp "%s fixtures/hosterr.txt err.vcd > err.log 2>&1" cli) in
      if rc <> 1 then fail "exit %d, want 1" rc;
      ok "no VCD" (not (Sys.file_exists "err.vcd"));
      ok "stderr names cycle 263" (contains (read_file "err.log") "cycle 263"));
  test "invalid.q63_two_learn_samples_as_ruled" (fun () ->
      (* A2 repair (docs/plans/w3-a2-rs1/modelrun-q63.txt): two direct learn samples in one cycle were the last
         Not_modelled site a run could reach (questions.txt Q63); the owner ruled Q63 at A2 (2026-11-15) and WP7
         delivery 6 (d8e3171) models it: the lowest vpin's bit is inserted, the other is dropped, OVERRUN <- 1, and
         the run completes. The model's only remaining Not_modelled raise is the lockstep compare of a not-modelled
         field, which a run does not call, so modelrun's Not_modelled -> Run_error conversion has no scripted
         trigger any more (kept as a defensive path, untested) *)
      let t = R.export_text (run_file "q63.txt").R.final in
      let lines = String.split_on_char '\n' t in
      List.iter (fun l -> if not (List.mem l lines) then fail "export lacks the line %S" l)
        [ "core0.OVERRUN 0x1"; "core0.ISR_CNT 0x1" ]);

  (* ---- script errors: refused with the line and the reason, nothing run ---- *)
  let bad name text wants =
    test ("script." ^ name) (fun () ->
        match R.parse ~dir:fx text with
        | _ -> fail "accepted; want a script error"
        | exception R.Script_error m ->
          List.iter (fun s -> if not (contains m s) then fail "message %S lacks %S" m s) wants)
  in
  bad "op_during_the_scrub" "op 255 wcfg 3 0x05 0\nrun 300\n" [ "line 1"; "scrub" ];
  bad "two_ops_in_one_cycle" "op 300 start 0\nop 300 stop 0\nrun 400\n" [ "line 2"; "two OPs" ];
  bad "load_overlaps_an_op" "load 256 0 setx_pulse.hex\nop 257 start 0\nrun 300\n" [ "line 2"; "two OPs" ];
  bad "op_at_the_end" "op 300 start 0\nrun 300\n" [ "line 1"; "run ends" ];
  bad "pad_event_at_the_end" "pad 6000 uio_in_0 1\nrun 300\n" [ "line 1"; "run ends" ];
  bad "two_events_one_pad_one_time" "pad 100 uio_in_0 1\npad 100 uio_in_0 0\nrun 300\n" [ "line 2"; "two events" ];
  bad "host_spi_pad_is_not_an_input" "pad 100 ui_in_5 1\nrun 300\n" [ "line 1"; "ui_in_5" ];
  bad "level_2" "pad 100 uio_in_0 2\nrun 300\n" [ "line 1"; "level" ];
  bad "period_30" "period 30\nrun 300\n" [ "line 1"; "period" ];
  bad "no_run_line" "period 20\n" [ "run N" ];
  bad "word_over_16_bits" "load 256 0 bad_word.hex\nrun 300\n" [ "line 1"; "16-bit" ];
  bad "unknown_op" "op 300 jump 0\nrun 400\n" [ "line 1"; "jump" ];
  report ()
