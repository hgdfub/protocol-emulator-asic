(* Tests of tools/ditto (W3 WP8a): Q and MISR, the decoder (tape.md 5.8-5.10), the replay (13.2-13.3), the
   driver (2.3-2.4 mask, the OP respacing, V in R and R+1), end-to-end record -> encode.py -> decode -> replay on
   the modelrun fixtures and the ditto scenarios, and the red cases (author's minimum examples: a corrupted
   checkpoint, a dropped pin record, an OP moved by one cycle).
   One PASS/FAIL line per test, SUMMARY, exit 1 on any failure. Runs in _build/default/tools/ditto/test. *)
open Modelrun_model
module M = Model
module R = Modelrun
open Ditto

let sp = Printf.sprintf
let results : (string * string option) list ref = ref []

exception Check of string

let check what cond = if not cond then raise (Check what)
let eqi what got want = if got <> want then raise (Check (sp "%s: got %d (0x%X), want %d (0x%X)" what got got want want))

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

let fixtures = "../../modelrun/test/fixtures/"
let scen = "../scenarios/"
let tid = 0x5EED0001
let registry = [ tid ]

(* the worked example of tape.md 5.10, with the MISR words given *)
let wex ?(listen = false) cp1 cp2 =
  let pins = if listen then [ 0x2002; 0x192A ] else [ 0x192C ] in
  Array.of_list
    ([ 0xE001; 0x1234; 0xABCD; 0x8000; 0x0000 ] @ pins
     @ [ 0xA705; 0x0000; 0x03E8; 0xC901; cp1 lsr 16; cp1 land 0xFFFF; 0xD000; cp2 lsr 16; cp2 land 0xFFFF; 0xF000; 0x0388 ])

let decode1 what w =
  match Tape.decode w with
  | [ t ] -> t
  | l -> raise (Check (sp "%s: %d tapes decoded, want 1" what (List.length l)))

let rejects name w idx rule =
  test ("tape.reject." ^ name) (fun () ->
      match Tape.decode w with
      | exception Tape.Bad (i, m) ->
        check (sp "rejected at word %d (%s), want word %d" i m idx) (i = idx);
        check (sp "reason %S does not start with %s" m rule) (String.length m >= String.length rule && String.sub m 0 (String.length rule) = rule)
      | _ -> raise (Check (sp "accepted; want Bad at word %d (%s)" idx rule)))

let accepts name w f = test ("tape.accept." ^ name) (fun () -> f (decode1 name w))

let splice w at del ins =
  Array.concat [ Array.sub w 0 at; Array.of_list ins; Array.sub w (at + del) (Array.length w - at - del) ]

let fake_out ?(uo = 0) ?(uio = 0) ?(oe = 0) ?(pcs = [| 0; 0; 0 |]) () =
  { M.uo_out = uo; uio_out = uio; uio_oe = oe; pcs; valid = true; warn = []; ports = Array.make 3 M.port_off;
    mons = Array.make 3 M.mon_halted; events = []; accepts = [] }

(* ------------------------------------------------------------------ end-to-end helpers *)

let encode_trace ?(args = "") name (tr : Trace.t) =
  let tp = name ^ ".trace" and wp = name ^ ".words" in
  Trace.write tp tr;
  if Sys.file_exists wp then Sys.remove wp;
  let rc =
    Sys.command (sp "python3 ../encode.py %s %s --design-id 0x%08X %s > %s.log 2>&1" tp wp tid args name)
  in
  (rc, if Sys.file_exists wp then Trace.read_words wp else [||])

let record ?(gap = 72) path = Drive.record ~gap (R.parse_file path)

let n_sched n = (n - 1) / 4096

(* record, encode, decode, round trip, replay with the run as reference: returns (trace, words, tape, report) *)
let e2e_run ?(args = "") name path =
  let tr = record path in
  let n = Array.length tr.Trace.rows in
  check "the driver recorded cycles" (n > 0);
  let rc, w = encode_trace ~args name tr in
  eqi "encode.py exit code" rc 0;
  check "encode.py wrote words" (Array.length w > 0);
  let t = decode1 name w in
  (tr, w, t, n)

let roundtrip (tr : Trace.t) (t : Tape.tape) n =
  let ms = Tape.m_per_cycle t n and ops = Tape.op_per_cycle t n in
  eqi "decoded M cycles" (Array.length ms) n;
  eqi "decoded OP cycles" (Array.length ops) n;
  Array.iteri
    (fun c (r : Trace.row) ->
       if ms.(c) <> r.Trace.m then raise (Check (sp "cycle %d: decoded M 0x%04X, recorded 0x%04X" c ms.(c) r.Trace.m));
       if ops.(c) <> r.Trace.op then
         raise (Check (sp "cycle %d: decoded OP %s, recorded %s" c (Trace.op_to_string ops.(c)) (Trace.op_to_string r.Trace.op))))
    tr.Trace.rows

let e2e name path =
  test ("e2e." ^ name) (fun () ->
      let tr, _, t, n = e2e_run name path in
      check "ending Closed n (RECCLOSE in the cycle after the run)" (t.Tape.ending = Tape.Closed n);
      roundtrip tr t n;
      let want_cp = n_sched n + 1 in
      eqi "checkpoint records in the tape" (List.length t.Tape.cps) want_cp;
      let r = Replay.replay ~reference:tr ~registry t in
      eqi "cycles replayed" r.Replay.covered n;
      eqi "checkpoints compared" r.Replay.n_cp want_cp;
      eqi "checkpoints matching" r.Replay.n_cp_ok want_cp;
      check "no checkpoint mismatch" (r.Replay.cp_bad = None);
      eqi "cycles compared with the reference" r.Replay.ref_checked n;
      eqi "per-cycle mismatches" r.Replay.ref_bad 0)

let some_mismatch (r : Replay.report) = r.Replay.cp_bad <> None || r.Replay.ref_bad > 0

let () =
  (* ---------------------------------------------------------------- Q and the MISR (tape.md 6.2, 6.3) *)
  test "q.misr_known_answer_1_then_32_zeros" (fun () ->
      let m = Q.misr_step 0 1 in
      eqi "m after u = 1" m 1;
      let m = ref m in
      for _ = 1 to 31 do m := Q.misr_step !m 0 done;
      eqi "after 31 zero steps" !m 0x8000_0000;
      eqi "after 32 zero steps: the polynomial" (Q.misr_step !m 0) 0x04C11DB7);
  test "q.misr_all_ones_shift" (fun () -> eqi "step(0xFFFFFFFF, 0)" (Q.misr_step 0xFFFF_FFFF 0) 0xFB3EE249);
  test "q.fold_bit_32_onto_bit_0" (fun () ->
      eqi "fold 2^32" (Q.fold (1 lsl 32)) 1;
      eqi "fold 2^46 | 1" (Q.fold ((1 lsl 46) lor 1)) ((1 lsl 14) lxor 1);
      eqi "fold 0xFFFFFFFF" (Q.fold 0xFFFF_FFFF) 0xFFFF_FFFF;
      eqi "misr_step folds Q[46:32]" (Q.misr_step 0 (1 lsl 40)) (1 lsl 8));
  test "q.form_bit_positions" (fun () ->
      let sel = Array.make 7 0 in
      eqi "uo_out[6:0]" (Q.form ~osel_uo:sel (fake_out ~uo:0x7F ())) 0x7F;
      eqi "uio_out[7] -> Q[14]" (Q.form ~osel_uo:sel (fake_out ~uio:0x80 ())) (1 lsl 14);
      eqi "uio_oe[0] -> Q[15]" (Q.form ~osel_uo:sel (fake_out ~oe:1 ())) (1 lsl 15);
      eqi "uio_oe[7] -> Q[22]" (Q.form ~osel_uo:sel (fake_out ~oe:0x80 ())) (1 lsl 22);
      eqi "PCs -> Q[30:23], Q[38:31], Q[46:39]" (Q.form ~osel_uo:sel (fake_out ~pcs:[| 0x12; 0x34; 0xFF |] ()))
        ((0x12 lsl 23) lor (0x34 lsl 31) lor (0xFF lsl 39));
      let sel = Array.make 7 0 in
      sel.(2) <- 16; sel.(5) <- 15; sel.(6) <- 14;
      eqi "TRACE/FRAME selects 15-19 force the bit to 0, select 14 does not" (Q.form ~osel_uo:sel (fake_out ~uo:0x7F ())) 0x5B);

  (* ---------------------------------------------------------------- decoder: worked example (5.10) *)
  accepts "worked_example_5_10" (wex 0x5A5A0F0F 0x13572468) (fun t ->
      eqi "design ID" t.Tape.design_id 0x1234ABCD;
      eqi "format" t.Tape.format 1;
      check "pins (0, 0), (300, 8)" (t.Tape.pins = [ (0, 0); (300, 8) ]);
      check "one OP: cycle 1300, write config 0x305 = 0" (t.Tape.ops = [ (1300, { M.typ = 1; addr = 0x305; data = 0 }) ]);
      check "checkpoints 4096 (scheduled) and 5000 (forced)"
        (List.map (fun (c : Tape.cp) -> (c.Tape.cyc, c.Tape.misr, c.Tape.forced)) t.Tape.cps
         = [ (4096, 0x5A5A0F0F, false); (5000, 0x13572468, true) ]);
      check "ending Closed 5000" (t.Tape.ending = Tape.Closed 5000);
      eqi "words" t.Tape.n_words 17);
  accepts "worked_example_listen_variant" (wex ~listen:true 0 0) (fun t ->
      check "pins (0,0), (2,0x10), (300,0x18)" (t.Tape.pins = [ (0, 0); (2, 0x10); (300, 0x18) ]);
      check "OP still in 1300" (List.map fst t.Tape.ops = [ 1300 ]));
  let w = wex 0 0 in
  rejects "c1_not_reset_first" (Array.sub w 3 (Array.length w - 3)) 0 "C1";
  rejects "c1_format_2" (splice w 0 1 [ 0xE002 ]) 0 "C1";
  rejects "c1_m_r_nonzero" (splice w 3 1 [ 0x8001 ]) 3 "C1";
  rejects "c4_reset_long_pin_interval" (splice w 4 1 [ 0x0001 ]) 4 "C4";
  rejects "c2_short_code_14" (splice w 5 1 [ 0x712C ]) 5 "C2";
  rejects "c2_short_code_13_without_pair" (splice w 5 1 [ 0x692C ]) 5 "C2";
  rejects "c2_short_interval_0" (splice w 5 1 [ 0x1800 ]) 5 "C2";
  rejects "c2_word_0000" (splice w 5 1 [ 0x0000 ]) 5 "C2";
  rejects "c2_word_ffff" (splice w 5 1 [ 0xFFFF ]) 5 "C2";
  rejects "c2_reserved_control_110" (splice w 5 1 [ 0xF800 ]) 5 "C2";
  rejects "c2_forced_cp_payload" (splice w 12 1 [ 0xD001 ]) 12 "C2";
  rejects "c2_tape_end_bit2" (splice w 15 1 [ 0xF004 ]) 15 "C2";
  rejects "c2_tape_end_reason_2" (splice w 15 1 [ 0xF002 ]) 15 "C2";
  rejects "c3_long_pin_without_change" (splice w 5 1 [ 0x8000; 0x012C ]) 5 "C3";
  rejects "c3_long_pin_for_one_bit" (splice w 5 1 [ 0x8008; 0x012C ]) 5 "C3";
  accepts "c3_long_pin_one_bit_after_2048" (Array.of_list [ 0xE001; 0x1234; 0xABCD; 0x8000; 0; 0x8008; 0x0800; 0xC901; 0; 0; 0xD000; 0; 0; 0xF000; 0x0388 ])
    (fun t -> check "pins (0,0), (2048,8)" (t.Tape.pins = [ (0, 0); (2048, 8) ]));
  rejects "c4_host_interval_0_after_checkpoint" (splice w 12 0 [ 0xA705; 0x0001; 0x0000 ]) 12 "C4";
  rejects "c4_host_records_3_apart" (splice w 9 0 [ 0xA705; 0x0002; 0x0003 ]) 9 "C4";
  accepts "c4_host_records_4_apart" (splice w 9 0 [ 0xA705; 0x0002; 0x0004 ]) (fun t ->
      check "OPs in 1300 and 1304" (List.map fst t.Tape.ops = [ 1300; 1304 ]));
  accepts "c4_host_interval_0_after_pin" (splice w 6 3 [ 0xA705; 0x0000; 0x0000 ]) (fun t ->
      check "OP in the pin record's cycle 300" (List.map fst t.Tape.ops = [ 300 ]));
  rejects "c4_long_pin_interval_0_outside_origin" (splice w 5 1 [ 0x8008; 0x0000 ]) 5 "C4";
  rejects "c5_checkpoint_sequence" (splice w 9 1 [ 0xC902 ]) 9 "C5";
  rejects "c5_checkpoint_p_this" (splice w 9 1 [ 0xCB01 ]) 9 "C5";
  rejects "c5_record_beyond_the_scheduled_checkpoint" (splice w 8 1 [ 0x0ED8 ]) 6 "C5";
  accepts "c5_p_change_schedules_the_next" (Array.of_list
      [ 0xE001; 0x1234; 0xABCD; 0x8000; 0; 0xC801; 0; 0; 0xC011; 0; 0; 0xC012; 0; 0; 0xD000; 0; 0; 0xF000; 0x0100 ])
    (fun t ->
       check "checkpoints 4096, 4352, 4608, forced 4864"
         (List.map (fun (c : Tape.cp) -> c.Tape.cyc) t.Tape.cps = [ 4096; 4352; 4608; 4864 ]));
  (* added after mutant d6 survived: P 12 -> 8 -> 12, the next checkpoint is the next multiple of 2^12 after 4352 *)
  accepts "c5_p_back_to_12_next_multiple" (Array.of_list
      [ 0xE001; 0x1234; 0xABCD; 0x8000; 0; 0xC801; 0; 0; 0xC111; 0; 0; 0xC902; 0; 0; 0xD000; 0; 0; 0xF000; 0x0100 ])
    (fun t ->
       check "checkpoints 4096, 4352, 8192, forced 8448"
         (List.map (fun (c : Tape.cp) -> c.Tape.cyc) t.Tape.cps = [ 4096; 4352; 8192; 8448 ]));
  (* added after mutant d1 survived: SHORT_PIN intervals above 1023 *)
  accepts "short_pin_interval_2047_and_1024" (Array.of_list
      [ 0xE001; 0x1234; 0xABCD; 0x8000; 0; 0x07FF; 0x0C00; 0xC901; 0; 0; 0xD000; 0; 0; 0xF000; 0x0388 ])
    (fun t -> check "pins (2047, 1), (3071, 3)" (t.Tape.pins = [ (0, 0); (2047, 1); (3071, 3) ]));
  rejects "c5_checkpoint_not_at_scheduled_cycle" (Array.of_list
      [ 0xE001; 0x1234; 0xABCD; 0x8000; 0; 0xC801; 0; 0; 0xC812; 0; 0 ]) 8 "C5";
  rejects "c6_forced_cp_not_followed_by_tape_end" (splice w 15 2 [ 0x192C ]) 15 "C6";
  rejects "c6_tape_end_without_forced_cp" (splice w 12 3 []) 12 "C6";
  let ovf = Array.of_list [ 0xE001; 0x1234; 0xABCD; 0x8000; 0; 0x192C; 0xEC00; 0x000A; 0xD000; 0; 0; 0xF001; 0 ] in
  accepts "c6_overflow_sequence" ovf (fun t ->
      check "ending Overflow 310" (t.Tape.ending = Tape.Overflow 310);
      check "forced checkpoint in 310" (List.map (fun (c : Tape.cp) -> (c.Tape.cyc, c.Tape.forced)) t.Tape.cps = [ (310, true) ]));
  rejects "c6_overflow_then_reason_00" (splice ovf 11 1 [ 0xF000 ]) 11 "C6";
  rejects "c6_overflow_then_interval_1" (splice ovf 12 1 [ 0x0001 ]) 11 "C6";
  rejects "c6_overflow_without_forced_cp" (splice ovf 8 3 []) 8 "C6";
  rejects "c6_reason_01_without_overflow" (splice w 15 1 [ 0xF001 ]) 15 "C6";
  rejects "c7_word_after_tape_end" (Array.append w [| 0x192C |]) 17 "C7";
  test "tape.accept.c7_new_tape_after_tape_end" (fun () ->
      let l = Tape.decode (Array.append w w) in
      eqi "tapes" (List.length l) 2;
      check "second tape from word 17" ((List.nth l 1).Tape.first_word = 17));
  rejects "c8_two_host_records_one_cycle" (splice w 9 0 [ 0xA705; 0x0002; 0x0000 ]) 9 "C4";
  rejects "c9_pair_record_without_change" (splice w 9 0 [ 0xF400; 0x0064 ]) 9 "C9";
  rejects "c2_pair_payload_a_equals_b" (splice w 9 0 [ 0xF655; 0x0064 ]) 9 "C2";
  rejects "c2_pair_payload_pen0_a_nonzero" (splice w 9 0 [ 0xF450; 0x0064 ]) 9 "C2";
  accepts "pair_code_13" (splice w 9 0 [ 0xF656; 0x0064; 0x680A ]) (fun t ->
      check "pair (5,6) from cycle 1400" (t.Tape.pairs = [ (1400, Some (5, 6)) ]);
      check "code 13 in 1410 flips bits 5 and 6" (List.nth t.Tape.pins 2 = (1410, 0x68)));
  accepts "mark" (splice w 9 0 [ 0xE800; 0xBEEF; 0x0064 ]) (fun t -> check "mark (1400, 0xBEEF)" (t.Tape.marks = [ (1400, 0xBEEF) ]));
  rejects "c2_mark_payload" (splice w 9 0 [ 0xE801; 0xBEEF; 0x0064 ]) 9 "C2";
  accepts "truncated_after_checkpoint" (Array.sub w 0 12) (fun t -> check "Truncated 4096" (t.Tape.ending = Tape.Truncated 4096));
  accepts "truncated_inside_a_record" (Array.sub w 0 8) (fun t ->
      check "Truncated 300" (t.Tape.ending = Tape.Truncated 300);
      eqi "partial words" t.Tape.partial 2);
  test "tape.accept.reset_ends_a_truncated_tape" (fun () ->
      let l = Tape.decode (Array.append (Array.sub w 0 6) w) in
      eqi "tapes" (List.length l) 2;
      check "first tape Truncated 300" ((List.hd l).Tape.ending = Tape.Truncated 300));
  rejects "arm_needs_a_container" (splice w 0 1 [ 0xE400 ]) 0 "ARM";
  test "tape.records_index" (fun () ->
      let t = decode1 "wex" w in
      check "record kinds and word indices"
        (List.map (fun (r : Tape.recinfo) -> (r.Tape.r_widx, r.Tape.r_len, r.Tape.r_kind, r.Tape.r_cycle)) t.Tape.recs
         = [ (0, 5, "RESET", 0); (5, 1, "SHORT_PIN", 300); (6, 3, "HOST_OP", 1300); (9, 3, "CHECKPOINT", 4096);
             (12, 3, "FORCED_CP", 5000); (15, 2, "TAPE_END", 5000) ]));

  (* ---------------------------------------------------------------- replay on decoded tapes (13.2, 13.3) *)
  test "replay.worked_example_idle_model" (fun () ->
      (* an idle chip: Q = 0 in every cycle, so the MISR stays 0 *)
      let r = Replay.replay ~registry:[ 0x1234ABCD ] (decode1 "wex0" (wex 0 0)) in
      eqi "covered" r.Replay.covered 5000; eqi "checkpoints" r.Replay.n_cp 2; eqi "matching" r.Replay.n_cp_ok 2;
      check "no mismatch" (r.Replay.cp_bad = None));
  test "replay.worked_example_illustrative_misr_is_a_mismatch" (fun () ->
      let r = Replay.replay ~registry:[ 0x1234ABCD ] (decode1 "wex" (wex 0x5A5A0F0F 0x13572468)) in
      match r.Replay.cp_bad with
      | Some b ->
        eqi "at" b.Replay.at 4096; check "window from the origin" (b.Replay.last_ok = None);
        eqi "want" b.Replay.want 0x5A5A0F0F; eqi "got" b.Replay.got 0; check "scheduled" (not b.Replay.forced);
        eqi "replay stops at the mismatch" r.Replay.covered 4097
      | None -> raise (Check "no checkpoint mismatch reported"));
  test "replay.unknown_design_id_refused" (fun () ->
      match Replay.replay ~registry:[ 0x11111111 ] (decode1 "wex" (wex 0 0)) with
      | exception Replay.Refused _ -> ()
      | _ -> raise (Check "replayed a tape whose design ID is not in the registry"));
  test "replay.registry_with_duplicate_id_refused" (fun () ->
      Out_channel.with_open_bin "dup.registry" (fun oc -> output_string oc "0x1234ABCD 1 a\n0x1234ABCD 1 b\n");
      match Replay.read_registry "dup.registry" with
      | exception Replay.Refused _ -> ()
      | _ -> raise (Check "accepted a registry with a duplicate ID"));
  test "replay.overflow_report" (fun () ->
      let r = Replay.replay ~registry:[ 0x1234ABCD ] (decode1 "ovf" ovf) in
      eqi "covered [0, 310)" r.Replay.covered 310; eqi "matching" r.Replay.n_cp_ok 1;
      check (sp "ending text %S" r.Replay.ending_text)
        (r.Replay.ending_text = "replay covers cycles [origin, 310); stopped at overflow cycle 310"));
  test "replay.truncated_report" (fun () ->
      let r = Replay.replay ~registry:[ 0x1234ABCD ] (decode1 "tr" (Array.sub w 0 12)) in
      eqi "covered through the last record" r.Replay.covered 4097; eqi "checkpoints" r.Replay.n_cp 1;
      check (sp "ending text %S" r.Replay.ending_text) (r.Replay.ending_text = "truncated after cycle 4096"));

  (* ---------------------------------------------------------------- driver *)
  test "drive.respace_opcycles" (fun () ->
      let sc, shift = Drive.respace ~gap:72 (R.parse_file (fixtures ^ "opcycles.txt")) in
      check "OP cycles" (List.map (fun (o : R.timed_op) -> o.R.cycle) sc.R.ops = [ 256; 328; 400; 472; 544; 616; 688; 760; 832 ]);
      eqi "shift" shift 522; eqi "cycles" sc.R.cycles 842);
  test "drive.respace_turnaround_pad_moves_with_the_ops_before_it" (fun () ->
      let sc, shift = Drive.respace ~gap:72 (R.parse_file (fixtures ^ "turnaround.txt")) in
      eqi "shift" shift 355;
      check "pad event 6000 ns -> 13100 ns" (List.map (fun (e : R.pad_event) -> e.R.t_ns) sc.R.pads = [ 13100 ]);
      eqi "cycles" sc.R.cycles 675);
  test "drive.respace_gap_1_is_the_identity_gap_72_is_not" (fun () ->
      let sc0 = R.parse_file (fixtures ^ "opcycles.txt") in
      let sc72, shift72 = Drive.respace ~gap:72 sc0 in
      check "gap 72 moves the OPs" (shift72 > 0 && sc72 <> sc0);
      let sc, shift = Drive.respace ~gap:1 sc0 in
      eqi "shift" shift 0; check "same script" (sc = sc0));
  test "drive.v_in_r_and_r1_is_0" (fun () ->
      let tr = record (fixtures ^ "pulse20.txt") in
      check "cycles" (Array.length tr.Trace.rows = 320);
      eqi "V(0)" tr.Trace.rows.(0).Trace.v 0; eqi "V(1)" tr.Trace.rows.(1).Trace.v 0;
      eqi "M(0)" tr.Trace.rows.(0).Trace.m 0;
      eqi "V(2): ui_in_3 held from before the run" (tr.Trace.rows.(2).Trace.v land 8) 8);
  test "drive.v_follows_modelrun_from_r2" (fun () ->
      let tr = record (fixtures ^ "pulse20.txt") in
      check "cycles" (Array.length tr.Trace.rows = 320);
      let b c = (tr.Trace.rows.(c).Trace.v lsr 5) land 1 in
      eqi "uio_in_0 V(301)" (b 301) 0; eqi "V(302)" (b 302) 1; eqi "V(306)" (b 306) 1; eqi "V(307)" (b 307) 0;
      eqi "M = V (nothing driven)" tr.Trace.rows.(302).Trace.m tr.Trace.rows.(302).Trace.v);
  let oe_bit (r : Trace.row) = (r.Trace.q lsr 15) land 1 in
  let m5 (r : Trace.row) = (r.Trace.m lsr 5) land 1 in
  let first_from rows c0 f = let n = Array.length rows in let rec go c = if c >= n then None else if f rows.(c) then Some c else go (c + 1) in go c0 in
  test "drive.mask_oe_0_to_1 (tape 2.4)" (fun () ->
      let tr = record (scen ^ "pin_setx.txt") in
      let rows = tr.Trace.rows in
      check "cycles" (Array.length rows > 300);
      match first_from rows 0 (fun r -> oe_bit r = 1) with
      | None -> raise (Check "uio_oe[0] never 1")
      | Some c1 ->
        (* c1 = c + 1 of the table (the instruction retires in c): M = V in c+2 = c1+1, M = 0 from c+3 = c1+2 *)
        for c = 2 to Array.length rows - 1 do
          eqi (sp "V[5] in %d" c) ((rows.(c).Trace.v lsr 5) land 1) 1;
          eqi (sp "M[5] in %d (pad OE 1 from %d)" c c1) (m5 rows.(c)) (if c <= c1 + 1 then 1 else 0)
        done);
  test "drive.mask_oe_1_to_0 (tape 2.4)" (fun () ->
      let tr = record (scen ^ "oe_fall.txt") in
      let rows = tr.Trace.rows in
      check "cycles" (Array.length rows > 300);
      match first_from rows 0 (fun r -> oe_bit r = 1) with
      | None -> raise (Check "uio_oe[0] never 1")
      | Some c1 ->
        (match first_from rows c1 (fun r -> oe_bit r = 0) with
         | None -> raise (Check "uio_oe[0] never falls")
         | Some f ->
           (* OE 1 in [c1, f-1], 0 from f = c + 1 of the table: M = 0 in c+1, c+2, M = V from c+3 = f+2 *)
           for c = 2 to Array.length rows - 1 do
             eqi (sp "M[5] in %d (OE from %d to %d)" c c1 (f - 1)) (m5 rows.(c)) (if c <= c1 + 1 || c >= f + 2 then 1 else 0)
           done));
  test "drive.mask_listen (tape 2.4)" (fun () ->
      let tr = record (scen ^ "pin_listen.txt") in
      let rows = tr.Trace.rows in
      check "cycles" (Array.length rows > 300);
      match first_from rows 0 (fun r -> oe_bit r = 1) with
      | None -> raise (Check "uio_oe[0] never 1")
      | Some c1 ->
        (match first_from rows c1 (fun r -> (r.Trace.v lsr 4) land 1 = 1) with
         | None -> raise (Check "ui_in_4 never 1 after the drive")
         | Some t ->
           eqi "OE in t-1" (oe_bit rows.(t - 1)) 1; eqi "OE in t (combinational gate)" (oe_bit rows.(t)) 0;
           eqi "M[5] in t" (m5 rows.(t)) 0; eqi "M[5] in t+1" (m5 rows.(t + 1)) 0; eqi "M[5] in t+2" (m5 rows.(t + 2)) 1));
  test "drive.q_of_drive20" (fun () ->
      let tr = record (fixtures ^ "drive20.txt") in
      let rows = tr.Trace.rows in
      check "cycles" (Array.length rows > 300);
      match first_from rows 0 (fun r -> oe_bit r = 1) with
      | None -> raise (Check "uio_oe[0] never 1")
      | Some c1 ->
        eqi "uo_out[0], uio_out[0], uio_oe[0] rise together" (rows.(c1).Trace.q land 0x8081) 0x8081;
        eqi "none of them in the cycle before" (rows.(c1 - 1).Trace.q land 0x8081) 0;
        check "PC0 field moves" (Array.exists (fun (r : Trace.row) -> (r.Trace.q lsr 23) land 0xFF <> 0) rows));

  (* ---------------------------------------------------------------- end to end: 0 mismatches *)
  List.iter (fun f -> e2e ("fixture." ^ f) (fixtures ^ f ^ ".txt"))
    [ "drive20"; "drive25"; "opcycles"; "pulse20"; "pulse25"; "turnaround"; "turnaround_mid"; "export"; "reject" ];
  List.iter (fun f -> e2e ("scenario." ^ f) (scen ^ f ^ ".txt"))
    [ "pin_setx"; "pin_listen"; "pin_readback"; "pin_open_drain"; "pin_uo_attn"; "pin_shadow_mute"; "oe_fall"; "stress" ];
  test "e2e.stress_has_scheduled_checkpoints_masks_and_rejected_ops" (fun () ->
      let tr, _, t, n = e2e_run "stress2" (scen ^ "stress.txt") in
      check (sp "at least 4 scheduled checkpoints (n = %d)" n) (n_sched n >= 4);
      let masked = Array.exists (fun (r : Trace.row) -> r.Trace.m <> r.Trace.v) tr.Trace.rows in
      check "some cycle has M <> V (a masked bit with external level 1)" masked;
      check "the OP of reserved type 7 is in the tape" (List.exists (fun (_, (o : M.op)) -> o.M.typ = 7) t.Tape.ops));
  test "e2e.stress_with_pair_mark_and_p_change" (fun () ->
      let tr, _, t, n = e2e_run ~args:"--pair 2000:5,6 --mark 2500:0xBEEF --pstream 2100:8 --pair 9000:off" "stress3" (scen ^ "stress.txt") in
      roundtrip tr t n;
      check "pairs decoded" (t.Tape.pairs = [ (2000, Some (5, 6)); (9000, None) ]);
      check "mark decoded" (t.Tape.marks = [ (2500, 0xBEEF) ]);
      check "P 8 after the first checkpoint: more than 40 checkpoints" (List.length t.Tape.cps > 40);
      let r = Replay.replay ~reference:tr ~registry t in
      eqi "covered" r.Replay.covered n; eqi "matching" r.Replay.n_cp_ok (List.length t.Tape.cps);
      eqi "per-cycle mismatches" r.Replay.ref_bad 0);
  test "e2e.stress_overflow_at_w1_k3" (fun () ->
      let tr, _, t, n = e2e_run ~args:"--chain 1,3" "stress_ovf" (scen ^ "stress.txt") in
      match t.Tape.ending with
      | Tape.Overflow co ->
        check "c_o inside the run" (co > 0 && co < n);
        let r = Replay.replay ~reference:tr ~registry t in
        eqi "covered [0, c_o)" r.Replay.covered co; check "no mismatch" (r.Replay.cp_bad = None && r.Replay.ref_bad = 0);
        check "overflow text" (r.Replay.ending_text = sp "replay covers cycles [origin, %d); stopped at overflow cycle %d" co co)
      | _ -> raise (Check "no OVERFLOW at W = 1, k_trace = 3"));

  (* ---------------------------------------------------------------- red cases (author's minimum examples) *)
  test "red.corrupted_forced_checkpoint_bit0 (turnaround)" (fun () ->
      let tr, w, t, _ = e2e_run "red_cp" (fixtures ^ "turnaround.txt") in
      let k = List.length t.Tape.cps - 1 in
      let w' = Corrupt.flip_cp_bit w t ~k ~bit:0 in
      eqi "words" (Array.length w') (Array.length w);
      let d = List.filter (fun i -> w.(i) <> w'.(i)) (List.init (Array.length w) Fun.id) in
      check "exactly one word differs, by bit 0" (match d with [ i ] -> w.(i) lxor w'.(i) = 1 | _ -> false);
      let r = Replay.replay ~reference:tr ~registry ~vcd:"red_cp.vcd" (decode1 "red_cp'" w') in
      (match r.Replay.cp_bad with
       | Some b -> check "the forced checkpoint" b.Replay.forced; eqi "got lxor want" (b.Replay.got lxor b.Replay.want) 1
       | None -> raise (Check "corrupted checkpoint not reported"));
      eqi "per-cycle compare still clean" r.Replay.ref_bad 0;
      check "window VCD written" (Sys.file_exists "red_cp.vcd"));
  test "red.corrupted_scheduled_checkpoint_bit17 (stress)" (fun () ->
      let tr, w, t, _ = e2e_run "red_cp2" (scen ^ "stress.txt") in
      let w' = Corrupt.flip_cp_bit w t ~k:0 ~bit:17 in
      let r = Replay.replay ~reference:tr ~registry (decode1 "red_cp2'" w') in
      match r.Replay.cp_bad with
      | Some b ->
        eqi "at 4096" b.Replay.at 4096; check "window from the origin" (b.Replay.last_ok = None);
        eqi "MISR[17]" (b.Replay.got lxor b.Replay.want) (1 lsl 17); eqi "replay stops at the mismatch" r.Replay.covered 4097
      | None -> raise (Check "corrupted checkpoint not reported"));
  test "red.corrupted_second_checkpoint_window (stress)" (fun () ->
      let tr, w, t, _ = e2e_run "red_cp3" (scen ^ "stress.txt") in
      let r = Replay.replay ~reference:tr ~registry (decode1 "red_cp3'" (Corrupt.flip_cp_bit w t ~k:1 ~bit:31)) in
      match r.Replay.cp_bad with
      | Some b -> eqi "at 8192" b.Replay.at 8192; check "window (4096, 8192]" (b.Replay.last_ok = Some 4096)
      | None -> raise (Check "corrupted checkpoint not reported"));
  let dropped name path =
    test ("red.dropped_pin_record (" ^ name ^ ")") (fun () ->
        let tr, w, t, _ = e2e_run ("red_drop_" ^ name) path in
        match List.find_opt (fun (r : Tape.recinfo) -> r.Tape.r_kind = "SHORT_PIN" || r.Tape.r_kind = "LONG_PIN") t.Tape.recs with
        | None -> raise (Check "no pin record in the tape")
        | Some p ->
          let w' = Corrupt.drop_record w t ~widx:p.Tape.r_widx in
          eqi "words removed" (Array.length w - Array.length w') p.Tape.r_len;
          (match Tape.decode w' with
           | exception Tape.Bad (_, _) -> ()
           | [ t' ] -> check "replay reports a mismatch" (some_mismatch (Replay.replay ~reference:tr ~registry t'))
           | _ -> raise (Check "decoded into several tapes")))
  in
  dropped "turnaround" (fixtures ^ "turnaround.txt");
  dropped "stress" (scen ^ "stress.txt");
  let moved name path by =
    test (sp "red.op_moved_by_%+d (%s, START)" by name) (fun () ->
        let tr, w, t, _ = e2e_run ("red_move_" ^ name) path in
        let rec find k = function
          | [] -> None
          | (_, (o : M.op)) :: rest -> if o.M.typ = 2 && o.M.addr land 0xF = 1 then Some k else find (k + 1) rest
        in
        match find 0 t.Tape.ops with
        | None -> raise (Check "no START in the tape")
        | Some k ->
          let c0 = fst (List.nth t.Tape.ops k) in
          let t' = decode1 "moved" (Corrupt.move_op w t ~k ~by) in
          eqi "the START moved" (fst (List.nth t'.Tape.ops k)) (c0 + by);
          check "the other OPs stay" (List.length t'.Tape.ops = List.length t.Tape.ops
                                      && List.for_all2 (fun (a, _) (b, _) -> a = b || a + by = b) t.Tape.ops t'.Tape.ops);
          let r = Replay.replay ~reference:tr ~registry t' in
          check "per-cycle mismatch reported" (r.Replay.ref_bad > 0);
          check "checkpoint mismatch reported" (r.Replay.cp_bad <> None))
  in
  moved "drive20" (fixtures ^ "drive20.txt") 1;
  (* The two cases moved "turnaround" +1 / -1, written test first in 6c637d7, were deleted on 2026-11-15 with the
     owner's approval of that occasion (docs/plans/w3-wp8a-tdd/questions.txt Q14): in turnaround a START
     moved by one cycle changes no Q bit in any cycle (the core waits in WAIT P0 at pc 0 for the pin either way),
     which tape.md 6.4 puts outside MISR coverage, so their expectation was wrong, not the replay. The case is
     pinned down by red.op_moved_turnaround_is_unobservable below; the observable cases are drive20 +1 / -1 and
     stress +1. *)
  moved "drive20" (fixtures ^ "drive20.txt") (-1);
  moved "stress" (scen ^ "stress.txt") 1;
  test "red.op_moved_turnaround_is_unobservable (Q equal in every cycle; tape.md 6.4)" (fun () ->
      let tr, w, t, _ = e2e_run "red_move_inv" (fixtures ^ "turnaround.txt") in
      let k = ref (-1) in
      List.iteri (fun j (_, (o : M.op)) -> if !k < 0 && o.M.typ = 2 && o.M.addr land 0xF = 1 then k := j) t.Tape.ops;
      check "a START in the tape" (!k >= 0);
      List.iter
        (fun by ->
           let t' = decode1 "inv" (Corrupt.move_op w t ~k:!k ~by) in
           eqi (sp "START moved by %+d" by) (fst (List.nth t'.Tape.ops !k)) (fst (List.nth t.Tape.ops !k) + by);
           let r = Replay.replay ~reference:tr ~registry t' in
           eqi (sp "per-cycle mismatches, moved by %+d" by) r.Replay.ref_bad 0;
           check (sp "no checkpoint mismatch, moved by %+d" by) (r.Replay.cp_bad = None))
        [ 1; -1 ]);
  test "red.reference_of_another_run" (fun () ->
      let _, _, t, _ = e2e_run "red_ref" (fixtures ^ "turnaround.txt") in
      let other = record (fixtures ^ "drive20.txt") in
      let r = Replay.replay ~reference:other ~registry t in
      check "per-cycle mismatch reported" (r.Replay.ref_bad > 0);
      check "first differing cycle reported" (r.Replay.first_ref_bad <> None));
  report ()
