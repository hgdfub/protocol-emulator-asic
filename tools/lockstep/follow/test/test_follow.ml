(* tools/lockstep/follow/test_follow.ml: unit tests of the observe-and-follow lockstep (docs/plans/w4-h-v2/README.md
   section 7.1; role 乙, 2026-11-21). Written before the implementation and run first on the stated stub implementation
   docs/plans/w4-h-v2/stub/follow.ml (observes nothing, no guard, always PASS), where they must fail.
   usage: test_follow.exe MAPPING   (docs/plans/w4-h-v2/map-follow.txt)
   Every stimulus is a finite pad file (at most a few hundred rows): no test waits on the RTL without a bound.
   Output: "TEST <name> PASS|FAIL <detail>" per test, last line "FOLLOW-TESTS SUMMARY pass=<p> fail=<f>"; exit 0 only
   if every test passes. *)
module L = Lockstep
module F = Lockstep_follow
module P = F.Pads
module Fo = F.Follow

let sp = Printf.sprintf
let npass = ref 0
let nfail = ref 0

let check name ok detail =
  if ok then (incr npass; print_endline (sp "TEST %s PASS %s" name detail))
  else (incr nfail; print_endline (sp "TEST %s FAIL %s" name detail))

let protect name f = try f () with e -> check name false ("exception " ^ Printexc.to_string e)

let mapping_path = if Array.length Sys.argv >= 2 then Sys.argv.(1) else "docs/plans/w4-h-v2/map-follow.txt"

(* --- stimuli *)

(* reset 2 rows, idle [n] *)
let pads_idle n =
  let b = P.B.create ~sources:[ "test reset+idle" ] () in
  P.B.reset b ~low:2;
  P.B.idle b n;
  P.B.to_pads b

(* reset 2, idle 10 with V pads 0, then V pads 0x1ABC for 10 rows (rows 12-21) *)
let pads_v () =
  let b = P.B.create ~sources:[ "test V pads" ] () in
  P.B.reset b ~low:2;
  P.B.idle b 10;
  P.B.set_vpins b 0x1ABC;
  P.B.idle b 10;
  P.B.to_pads b

(* reset 2, idle 300 (the scrub ends at R + 256 = 260), CTRL core0 START (0x30 0x01), idle 40; the rising SCK rows *)
let pads_ctrl () =
  let b = P.B.create ~sources:[ "test CTRL START" ] () in
  P.B.reset b ~low:2;
  P.B.idle b 300;
  let edges = P.B.frame b [ 0x30; 0x01 ] in
  P.B.idle b 40;
  (P.B.to_pads b, edges)

let temp_pads p =
  let f = Filename.temp_file "follow" ".pads" in
  P.write f p;
  f

let run_capture ?obs_fault ?(guard = true) p =
  let lines = ref [] in
  let m = L.Mapping.read mapping_path in
  let opts = { (Fo.default_opts ~mapping:m) with Fo.obs_fault; guard; out = (fun l -> lines := l :: !lines) } in
  let r = Fo.run opts ~path:(temp_pads p) p in
  (r, List.rev !lines)

let has_prefix pre l = String.length l >= String.length pre && String.sub l 0 (String.length pre) = pre

(* --- tests *)

let t_parse_ok () =
  protect "parse-ok" (fun () ->
      let text = "follow stimulus 1\nsource t\nperiod 20\nexpect retire=1,0,0 ops=2 types=2,3\npads 5\n2 0 40 00\n3 1 4a 81\n" in
      let p = P.of_string text in
      let e_ok = match p.P.expect with Some e -> e.P.ops = 2 && e.P.types = [ 2; 3 ] && e.P.retire = [| 1; 0; 0 |] | None -> false in
      check "parse-ok"
        (P.length p = 5 && p.P.rst_n = [| 0; 0; 1; 1; 1 |] && p.P.ui.(2) = 0x4a && p.P.uio.(4) = 0x81 && p.P.sources = [ "t" ] && e_ok
         && P.of_string (P.to_string p) = p)
        "fields and the round trip")

let t_parse_bad () =
  let cases =
    [ ("row0-rst1", "follow stimulus 1\nperiod 20\npads 2\n2 1 40 00\n");
      ("count", "follow stimulus 1\nperiod 20\npads 3\n2 0 40 00\n");
      ("hex", "follow stimulus 1\nperiod 20\npads 1\n1 0 4g 00\n");
      ("header", "lockstep stimulus 1\nperiod 20\npads 1\n1 0 40 00\n");
      ("period", "follow stimulus 1\nperiod 30\npads 1\n1 0 40 00\n");
      ("expect", "follow stimulus 1\nperiod 20\nexpect ops=1\npads 1\n1 0 40 00\n") ]
  in
  List.iter
    (fun (n, t) ->
       let name = "parse-bad-" ^ n in
       match P.of_string t with
       | _ -> check name false "accepted"
       | exception P.Bad m -> check name true m
       | exception e -> check name false ("exception " ^ Printexc.to_string e))
    cases

let t_reset_shape () =
  protect "reset-shape" (fun () ->
      let p = pads_idle 30 in
      let o = Fo.observe p in
      let st = Fo.derive p o in
      let r = st.L.Stim.rows in
      let shape = Array.to_list (Array.map (fun (x : L.Stim.row) -> L.Stim.rst_to_string x.L.Stim.rst) (Array.sub r 0 6)) in
      let quiet = Array.for_all (fun (x : L.Stim.row) -> x.L.Stim.v = 0 && x.L.Stim.op = None) r in
      check "reset-shape" (shape = [ "L"; "L"; "1"; "1"; "0"; "0" ] && quiet) (String.concat " " shape))

let t_pad_v () =
  protect "pad-v" (fun () ->
      let p = pads_v () in
      let o = Fo.observe p in
      let lat = Fo.latency p o in
      check "pad-v"
        (o.(14).Fo.v = 0x1ABC && o.(13).Fo.v = 0 && o.(21).Fo.v = 0x1ABC && lat.Fo.pad_v_holds = [ 2 ] && lat.Fo.v_changes = 1)
        (sp "V(13)=0x%X V(14)=0x%X holds=%s" o.(13).Fo.v o.(14).Fo.v (String.concat "," (List.map string_of_int lat.Fo.pad_v_holds))))

let t_ctrl_op () =
  protect "ctrl-op" (fun () ->
      let p, edges = pads_ctrl () in
      let o = Fo.observe p in
      let ops = List.filter_map (fun k -> match o.(k).Fo.op with Some op -> Some (k, op) | None -> None) (List.init (Array.length o) Fun.id) in
      let last = edges.(Array.length edges - 1) in
      let want = { Modelrun_model.Model.typ = 2; addr = 0x001; data = 0 } in
      check "ctrl-op"
        (Array.length edges = 16 && ops = [ (last + 2, want) ])
        (sp "last SCK rise row %d; OPs %s" last
           (String.concat " " (List.map (fun (k, op) -> sp "%d:%s" k (L.Stim.op_to_string (Some op))) ops))))

let t_follow_pass () =
  protect "follow-pass" (fun () ->
      let p, _ = pads_ctrl () in
      let r, lines = run_capture p in
      (* PASS from Run.run itself (its RESULT 0 mismatches), after an observe pass that saw the one OP *)
      check "follow-pass"
        (r.Fo.code = 0 && r.Fo.ops = 1 && List.exists (has_prefix "FOLLOW RESULT PASS | RESULT 0 mismatches") lines
         && List.exists (has_prefix "FOLLOW OBSERVE rows=") lines)
        r.Fo.result)

let t_fault name ?(guard = true) f want_code want_line p =
  protect name (fun () ->
      let r, lines = run_capture ~obs_fault:f ~guard p in
      check name (r.Fo.code = want_code && List.exists (has_prefix want_line) lines && r.Fo.first_altered <> None) r.Fo.result)

let t_opdiff () =
  protect "opdiff" (fun () ->
      let a = [ "1 2.001.0000"; "9 3.000.1234" ] in
      check "opdiff"
        (Fo.opdiff a a = None
         && Fo.opdiff a [ "1 2.001.0000"; "10 3.000.1234" ] = Some (1, "9 3.000.1234", "10 3.000.1234")
         && Fo.opdiff a [ "1 2.001.0000" ] = Some (1, "9 3.000.1234", "-"))
        "same, differ, shorter")

let t_fault_parse () =
  protect "obs-fault-parse" (fun () ->
      let ok = Fo.obs_fault_of_string "op-drop:3" = Fo.Op_drop 3 && Fo.obs_fault_of_string "v-sync1" = Fo.V_sync1 in
      let bad = match Fo.obs_fault_of_string "op-early" with _ -> false | exception Failure _ -> true in
      check "obs-fault-parse" (ok && bad) "")

(* README section 10 amendment 5 (2026-11-22, written before the fix; role 丁's FR00 and FE06) *)
let contains s sub =
  let n = String.length s and m = String.length sub in
  let rec go i = i + m <= n && (String.sub s i m = sub || go (i + 1)) in
  go 0

(* (b): a listed type that is never observed, type 7 included, is INVALID (exit 3), not a pad-file error *)
let t_expect_type7 () =
  protect "expect-type7" (fun () ->
      let text = "follow stimulus 1\nperiod 20\nexpect retire=0,0,0 ops=1 types=2,7\npads 2\n2 0 40 00\n" in
      let parsed =
        match P.of_string text with
        | p -> (match p.P.expect with Some e -> if e.P.types = [ 2; 7 ] then "ok" else "wrong types" | None -> "no expect")
        | exception P.Bad m -> "refused: " ^ m
      in
      let p, _ = pads_ctrl () in
      let p = { p with P.expect = Some { P.retire = [| 0; 0; 0 |]; ops = 1; types = [ 2; 7 ] } } in
      let r, lines = run_capture p in
      let ef = List.exists (fun l -> has_prefix "FOLLOW EXPECT FAIL" l && contains l "OP type 7 never observed") lines in
      check "expect-type7"
        (parsed = "ok" && r.Fo.code = 3 && ef && List.exists (has_prefix "FOLLOW RESULT INVALID") lines)
        (sp "parse: %s; run: code %d, EXPECT FAIL naming type 7: %b; %s" parsed r.Fo.code ef r.Fo.result))

(* (a): every FOLLOW LATENCY line is "FOLLOW LATENCY <what> <latency>:<count> ..." (or "none"), README section 6 *)
let is_num s = s <> "" && String.for_all (fun c -> c >= '0' && c <= '9') s
let is_lat s = is_num s || (String.length s > 1 && s.[0] = '-' && is_num (String.sub s 1 (String.length s - 1)))
let pair_ok t = match String.split_on_char ':' t with [ a; b ] -> is_lat a && is_num b | _ -> false

let latency_form l =
  match String.split_on_char ' ' l with
  | "FOLLOW" :: "LATENCY" :: rest -> (
      let vals =
        match rest with
        | "sck->op" :: ty :: v when has_prefix "type=" ty && is_num (String.sub ty 5 (String.length ty - 5)) -> Some v
        | ("pad->V" | "csn_fall->miso_s7" | "csn_rise->miso_0") :: v -> Some v
        | _ -> None
      in
      match vals with Some [ "none" ] -> true | Some (_ :: _ as v) -> List.for_all pair_ok v | _ -> false)
  | _ -> false

let t_latency_form () =
  protect "latency-line-form" (fun () ->
      let pv = pads_v () in
      let lv = Fo.latency pv (Fo.observe pv) in
      let pc, _ = pads_ctrl () in
      let lc = Fo.latency pc (Fo.observe pc) in
      let _, run_lines = run_capture pc in
      let lines = Fo.latency_lines lv @ Fo.latency_lines lc @ List.filter (has_prefix "FOLLOW LATENCY ") run_lines in
      let bad = List.filter (fun l -> not (latency_form l)) lines in
      let want = sp "FOLLOW LATENCY pad->V 2:%d" lv.Fo.pad_v_rows in
      let padv = Option.value ~default:"<none>" (List.find_opt (has_prefix "FOLLOW LATENCY pad->V") (Fo.latency_lines lv)) in
      check "latency-line-form"
        (bad = [] && padv = want && lv.Fo.pad_v_holds = [ 2 ] && lv.Fo.pad_v_rows > 0
         && List.exists (has_prefix "FOLLOW LATENCY sck->op type=2 ") lines && List.length run_lines > 0)
        (sp "pad->V line %S (want %S); %d lines, not in the form: %s" padv want (List.length lines)
           (match bad with [] -> "none" | l -> String.concat " | " l)))

let () =
  t_parse_ok ();
  t_parse_bad ();
  t_reset_shape ();
  t_pad_v ();
  t_ctrl_op ();
  t_follow_pass ();
  let ctrl, _ = pads_ctrl () in
  t_fault "guard-op-late" Fo.Op_late 2 "FOLLOW GUARD FAIL" ctrl;
  t_fault "noguard-op-late" ~guard:false Fo.Op_late 1 "FOLLOW RESULT MISMATCH" ctrl;
  t_fault "guard-op-drop" (Fo.Op_drop 0) 2 "FOLLOW GUARD FAIL" ctrl;
  t_fault "guard-v-sync1" Fo.V_sync1 2 "FOLLOW GUARD FAIL" (pads_v ());
  t_opdiff ();
  t_fault_parse ();
  t_expect_type7 ();
  t_latency_form ();
  print_endline (sp "FOLLOW-TESTS SUMMARY pass=%d fail=%d" !npass !nfail);
  exit (if !nfail = 0 then 0 else 1)
