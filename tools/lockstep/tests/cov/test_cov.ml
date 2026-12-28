(* Tests of the W4-N coverage hook writer (role 乙, 2026-11-21): Lockstep.Pred, Lockstep.Covfile, Lockstep.Predcheck
   and the row fields of tools/lockstep/README.md H.8.1. Written before the implementation, from README H.8.1-H.8.6
   and tools/coverage/pred/README.md, on the stubs of the red run R1. The expected hits are computed here, by a model
   this file steps itself and by the stimulus rows, never by Covfile.

   usage (from the root of a tree holding tools/lockstep, tools/modelrun/test/fixtures and model/bins.tsv):
     test_cov.exe unit SCRATCH        unit tests: one "OK <name>" or "WRONG <name>: <detail>" line each, then
                                      "COV-UNIT SUMMARY ok=N wrong=M"; exit 0 iff M = 0, else 1
                                      (COV_UNIT_ONLY=name,name,...: only these tests; the mutants of
                                      docs/plans/w4-n-hook/mutants.sh)
     test_cov.exe expect STIM         per fake bin, what the closure report of a passing --rtl model lockstep run of
                                      STIM must show: "EXPECT-BIN <id> <status> <hit>/<declared> <counted> <first|->"
     test_cov.exe write KIND STIM OUT a coverage file through Lockstep.Covfile, KIND = fail (a read fault, the run must
                                      be MISMATCH), herr (STIM ignored: hosterr.txt with a chip reset appended, the run
                                      must be MODEL-ONLY), mo (a model-only run), meta (META-001 planted to hit, the run
                                      must be green); prints "WRITE <kind> <RESULT line>", exit 0 iff the run ended as
                                      required and OUT exists *)
open Modelrun_model
module M = Model
module L = Lockstep
module St = L.Stim
module B = L.Conv.Builder
module P = L.Pred
module C = L.Covfile

let ok_n = ref 0
let wrong_n = ref 0
let sp = Printf.sprintf
let only = match Sys.getenv_opt "COV_UNIT_ONLY" with Some s when s <> "" -> Some (String.split_on_char ',' s) | _ -> None

let test name f =
  if (match only with Some l -> not (List.mem name l) | None -> false) then ()
  else
    match f () with
    | Ok () -> incr ok_n; print_endline ("OK " ^ name)
    | Error d -> incr wrong_n; print_endline (sp "WRONG %s: %s" name d)
    | exception e -> incr wrong_n; print_endline (sp "WRONG %s: exception %s" name (Printexc.to_string e))

let ( &&& ) a b = match a with Ok () -> b () | e -> e
let req c fmt = Printf.ksprintf (fun m -> if c then Ok () else Error m) fmt
let all l = List.fold_left (fun acc x -> acc &&& fun () -> x) (Ok ()) l
let contains s sub =
  let n = String.length s and k = String.length sub in
  let rec go i = i + k <= n && (String.sub s i k = sub || go (i + 1)) in
  go 0
let starts p s = String.length s >= String.length p && String.sub s 0 (String.length p) = p
let ends p s = String.length s >= String.length p && String.sub s (String.length s - String.length p) (String.length p) = p
let read_file p = In_channel.with_open_bin p In_channel.input_all
let write_file p s = Out_channel.with_open_bin p (fun oc -> Out_channel.output_string oc s)
let ints l = String.concat "," (List.map string_of_int l)

(* ------------------------------------------------------------------ stimuli *)

let fixtures = "tools/modelrun/test/fixtures"

(* two reset blocks (the scenario of test_lockstep.ml): rows 0 L, 1-2 sync, scrub to c = 256, OPs, a program on
   core1, a mid-run chip reset, 300 idle rows *)
let scenario () =
  let b = B.create () in
  B.reset b;
  B.goto b 256;
  List.iteri (fun i w -> B.cycle ~op:(B.wprog 1 i w) b) [ 0x2500; 0x0500 ];
  B.cycle ~op:(B.wcfg 1 0x02 0x0180) b;
  B.cycle ~op:(B.push 0 0x1111) b;
  B.cycle ~op:(B.push 0 0x2222) b;
  B.cycle ~op:(B.ctrl 1 1) b;
  B.idle b 50;
  B.reset b;
  B.idle b 300;
  B.to_stim b

let sc = lazy (scenario ())
let small = lazy (Fake_batch.s1 ())

(* hosterr.txt (isa 6.2.3: the model stops), with or without a chip reset block and 20 rows appended *)
let hosterr ~reset =
  let t = L.Conv.of_modelrun (Filename.concat fixtures "hosterr.txt") in
  if not reset then (t, None)
  else
    let r rst = { St.rst; v = 0; op = None } in
    let extra = [ r St.Low; r St.Sync; r St.Sync ] @ List.init 20 (fun _ -> r St.Run) in
    let t' = { t with St.rows = Array.append t.St.rows (Array.of_list extra) } in
    St.check t';
    (t', Some (Array.length t.St.rows))

let first_block_after (t : St.t) k0 =
  let n = Array.length t.St.rows in
  let rec go k = if k >= n then None else if St.first_of_block t k then Some k else go (k + 1) in
  go (k0 + 1)

let rows_where (t : St.t) f = List.filter (fun k -> f t.St.rows.(k)) (List.init (Array.length t.St.rows) Fun.id)
let op_rows t = rows_where t (fun r -> r.St.op <> None)
let reset_rows t = rows_where t (fun r -> r.St.rst <> St.Run)

(* ------------------------------------------------------------------ the model as the test steps it (README H.4) *)

type mrow = {
  k : int; mcycle : int option; mrst : bool; mv : int; mm : int; mop : M.op option;
  mbefore : (string * M.field) list; mafter : (string * M.field) list; mout : M.outputs; mstopped : bool;
}

let model_rows (t : St.t) =
  let s = M.create ~build:t.St.build () in
  let acc = ref [] in
  for k = 0 to Array.length t.St.rows - 1 do
    let r = t.St.rows.(k) in
    let rst = r.St.rst <> St.Run in
    let mcycle = if rst then None else Some s.M.counter in
    let mbefore = M.export s in
    let mm = r.St.v land lnot (s.M.rbe2 lsl 5) land 0x1FFF in
    let mout = M.step s ~rst ~v:r.St.v ?op:r.St.op () in
    let mafter = M.export s in
    acc := { k; mcycle; mrst = rst; mv = r.St.v; mm; mop = r.St.op; mbefore; mafter; mout; mstopped = s.M.stopped <> None } :: !acc
  done;
  List.rev !acc

let view_of (r : mrow) : P.view =
  { P.row = r.k; cycle = r.mcycle; rst = r.mrst; v = r.mv; m = r.mm; op = r.mop; before = Lazy.from_val r.mbefore;
    after = Lazy.from_val r.mafter; outputs = r.mout; get_before = (fun n -> List.assoc_opt n r.mbefore);
    get_after = (fun n -> List.assoc_opt n r.mafter);
    dout_preset = None (* the stimuli of these tests have no dout_preset line *) }

(* the position of a label in a declared list, computed here (not by Pred.index) *)
let case_pos (c : P.cases) l =
  match c with
  | P.Single -> 0
  | P.Labels ls -> (
      let rec go i = function [] -> max_int | x :: r -> if x = l then i else go (i + 1) r in
      go 0 ls)
  | P.Dec (lo, _) | P.Hex (lo, _, _) -> int_of_string l - lo

let declared (c : P.cases) = match c with P.Single -> 1 | P.Labels l -> List.length l | P.Dec (a, b) | P.Hex (a, b, _) -> b - a + 1
let seg_rank = function "cmp" -> 0 | "unc" -> 1 | _ -> 2

(* the expected hit lines (id, label, seg, count, first), in the order of README H.8.3, from [preds] evaluated on the
   test's own model rows; [seg k] = the segment of row k, None = the row is not run *)
let ref_hits (preds : P.pred list) rows seg =
  List.concat_map
    (fun (p : P.pred) ->
       let ev = p.P.make () in
       let tbl = Hashtbl.create 16 in
       List.iter
         (fun r ->
            match seg r.k with
            | None -> ()
            | Some sg ->
              List.iter
                (fun l ->
                   match Hashtbl.find_opt tbl (l, sg) with
                   | Some (c, f) -> Hashtbl.replace tbl (l, sg) (c + 1, f)
                   | None -> Hashtbl.replace tbl (l, sg) (1, r.k))
                (List.sort_uniq compare (ev (view_of r))))
         rows;
       let keys = Hashtbl.fold (fun k _ acc -> k :: acc) tbl [] in
       let key (l, sg) = (case_pos p.P.cases l, seg_rank sg) in
       List.map (fun (l, sg) -> let c, f = Hashtbl.find tbl (l, sg) in (p.P.id, l, sg, c, f)) (List.sort (fun a b -> compare (key a) (key b)) keys))
    preds

let hits_text l = String.concat ";" (List.map (fun (i, l, s, c, f) -> sp "%s/%s %s %d %d" i l s c f) l)

let first_diff a b =
  let rec go i = function
    | x :: r, y :: r' -> if x = y then go (i + 1) (r, r') else sp "at %d: got %s, want %s" i (hits_text [ x ]) (hits_text [ y ])
    | [], [] -> "none"
    | x :: _, [] -> sp "at %d: got %s, want nothing" i (hits_text [ x ])
    | [], y :: _ -> sp "at %d: got nothing, want %s" i (hits_text [ y ])
  in
  go 0 (a, b)

(* ------------------------------------------------------------------ the coverage file as this test reads it *)

type cov = {
  lines : string list;
  keys : string list;  (** header keys in order (comments skipped) *)
  hv : (string * string list) list;  (** header key -> values, in order *)
  declares : (string * string) list;
  hits : (string * string * string * int * int) list;
  endl : (int * int) option;
  after_end : int;  (** lines after the end line *)
}

let parse_cov path =
  let text = read_file path in
  let ls = String.split_on_char '\n' text in
  let ls = match List.rev ls with "" :: r -> List.rev r | _ -> ls in
  let keys = ref [] and hv = ref [] and decl = ref [] and hits = ref [] and endl = ref None and after = ref 0 in
  List.iteri
    (fun i line ->
       if i = 0 || (String.length line > 0 && line.[0] = '#') then ()
       else if !endl <> None then incr after
       else
         match String.split_on_char '\t' line with
         | [ "declare"; id; cs ] -> decl := (id, cs) :: !decl
         | [ "hit"; id; l; s; c; f ] -> hits := (id, l, s, int_of_string c, int_of_string f) :: !hits
         | [ "end"; a; b ] -> endl := Some (int_of_string a, int_of_string b)
         | k :: vs -> keys := k :: !keys; hv := (k, vs) :: !hv
         | [] -> ())
    ls;
  { lines = ls; keys = List.rev !keys; hv = List.rev !hv; declares = List.rev !decl; hits = List.rev !hits; endl = !endl; after_end = !after }

let hval c k = match List.assoc_opt k c.hv with Some [ v ] -> v | Some vs -> String.concat " " vs | None -> "<none>"
let herrs c = List.filter_map (fun (k, vs) -> if k = "herr" then Some (String.concat " " vs) else None) c.hv

let bi b = if b then 1 else 0
let build_lines (b : M.build) =
  [ ("FIFO_DEPTH", b.M.fifo_depth); ("PKT_HW", b.M.pkt_hw); ("LATCH_PRESENT", bi b.M.latch_present); ("SHD_PRESENT", b.M.shd_present);
    ("INIT_RTL", bi b.M.init_rtl); ("FOLLOW_RTL", bi b.M.follow_rtl); ("REC_DEPTH_LOG2", b.M.rec_depth_log2) ]

(* the C.3 CASES of the fake set, written here *)
let fake_cases =
  [ ("META-001", "none"); ("RUN-001", "none"); ("DEC-002", "list:T0,T1,T2,T3,T4,T5,T6,T7"); ("WRAP-001", "range:0..511");
    ("PIN-001", "range:0x0000..0x1FFF"); ("CLS-001", "none"); ("CLS-002", "none"); ("STALL-001", "list:c0,c1,c2"); ("BEG-062", "none");
    ("DIAG-001", "none"); ("FIFO-014", "none"); ("SHIFT-001", "list:2nd") ]

let lockstep_keys =
  [ "run"; "test"; "seed"; "source" ] @ List.init 7 (fun _ -> "build") @ [ "model"; "design"; "stimulus"; "cycles"; "compared"; "mismatches"; "verdict" ]

(* ------------------------------------------------------------------ running *)

let quiet = ref []

let run_side ?(faults = []) ?(hooks = []) ?scope (t : St.t) =
  let spec = List.map L.Fault.of_string faults in
  let mapping = L.Fault.apply_mapping spec L.Mapping.default in
  let rtl = L.Model_rtl.create ~seed:1 ~build:(L.Fault.rtl_build spec t.St.build) ~mapping:L.Mapping.default () in
  let rtl = L.Fault.wrap spec ~mapping rtl in
  quiet := [];
  L.Run.run ?scope
    { L.Run.rtl; mapping; faults = spec; stop_at_first = false; context = 2; hooks; label = "cov-unit"; out = (fun l -> quiet := l :: !quiet) }
    t

let scratch = ref (Filename.get_temp_dir_name ())
let ctr = ref 0
let fresh name = incr ctr; Filename.concat !scratch (sp "%s-%d.cov" name !ctr)
let hdr ?(run = "unit-run") () =
  { C.run; test = "unit-test"; seed = "-"; model = "abc1234"; design = "model-adapter"; stimulus = Some "unit.stim@md5:00" }

(* a lockstep run of [t] with the writer of [preds] (the writer last); the file and the summary *)
let write_run ?(preds = Fake_batch.preds) ?faults ?scope ?(header = hdr ()) ?(path = fresh "run") (t : St.t) =
  let h = C.hook ~side:"model" ~preds ~header ~stim:t ~path () in
  let s = run_side ?faults ?scope ~hooks:[ h ] t in
  (s, path)

let check_hits ~what (c : cov) want = req (c.hits = want) "%s hits differ (%d lines, want %d): first difference %s" what (List.length c.hits) (List.length want) (first_diff c.hits want)

let fields_recorder () =
  let acc = ref [] in
  ( { L.Cover.name = "fields"; on_row = (fun (r : L.Cover.row_info) -> acc := (r.L.Cover.row, r.L.Cover.mismatched, r.L.Cover.stopped) :: !acc); on_end = (fun _ -> ()) },
    fun () -> List.rev !acc )

let pred_with id f = List.map (fun (p : P.pred) -> if p.P.id = id then { p with P.make = f } else p) Fake_batch.preds

(* ------------------------------------------------------------------ Lockstep.Pred *)

let pred_tests () =
  test "pred.cases_to_string" (fun () ->
      let got = List.map P.cases_to_string [ P.Single; P.Labels [ "A"; "B" ]; P.Dec (0, 511); P.Hex (0, 0x1FFF, 4); P.Hex (0xA, 0xF, 1) ] in
      let want = [ "none"; "list:A,B"; "range:0..511"; "range:0x0000..0x1FFF"; "range:0xA..0xF" ] in
      req (got = want) "got %s" (String.concat " | " got));
  test "pred.labels_and_count" (fun () ->
      all
        [ req (P.labels P.Single = [ "-" ] && P.count P.Single = 1) "Single";
          req (P.labels (P.Labels [ "x"; "a" ]) = [ "x"; "a" ] && P.count (P.Labels [ "x"; "a" ]) = 2) "Labels keep the declared order";
          req (P.labels (P.Dec (3, 5)) = [ "3"; "4"; "5" ] && P.count (P.Dec (3, 5)) = 3) "Dec: %s" (String.concat "," (P.labels (P.Dec (3, 5))));
          req (P.labels (P.Hex (0xFE, 0x101, 3)) = [ "0x0FE"; "0x0FF"; "0x100"; "0x101" ]) "Hex: %s" (String.concat "," (P.labels (P.Hex (0xFE, 0x101, 3))));
          req (P.count (P.Hex (0, 0xFFFF, 4)) = 65536) "Hex count" ]);
  test "pred.dec_hex" (fun () ->
      req (P.dec 0 = "0" && P.dec 163 = "163" && P.hex ~width:4 163 = "0x00A3" && P.hex ~width:1 15 = "0xF" && P.hex ~width:2 0 = "0x00") "dec %S hex %S"
        (P.dec 163) (P.hex ~width:4 163));
  test "pred.mem_canonical" (fun () ->
      let h = P.Hex (0, 0xFFFF, 4) and d = P.Dec (0, 10) in
      all
        [ req (P.mem h "0x00A3" && P.mem h "0xFFFF" && P.mem h "0x0000") "hex labels";
          req (not (List.exists (P.mem h) [ "0xa3"; "0x0A3"; "163"; "0x000A3"; "0x00a3"; "00A3"; "0X00A3" ])) "non-canonical hex accepted";
          req (P.mem d "7" && P.mem d "0" && P.mem d "10") "dec labels";
          req (not (List.exists (P.mem d) [ "07"; "11"; "-1"; "+7"; "0x7"; " 7"; "" ])) "non-canonical or out-of-range dec accepted";
          req (P.mem (P.Labels [ "SYNC"; "EOP" ]) "EOP" && not (P.mem (P.Labels [ "SYNC"; "EOP" ]) "eop")) "labels exact";
          req (P.mem P.Single "-" && not (P.mem P.Single "x") && not (P.mem P.Single "")) "Single";
          req (P.mem (P.Hex (0x10, 0x20, 2)) "0x15" && not (P.mem (P.Hex (0x10, 0x20, 2)) "0x0F")) "hex range bounds" ]);
  test "pred.index" (fun () ->
      req
        (P.index (P.Labels [ "a"; "b"; "c" ]) "c" = Some 2 && P.index (P.Dec (5, 9)) "7" = Some 2 && P.index (P.Hex (0x10, 0x1F, 2)) "0x1F" = Some 15
         && P.index P.Single "-" = Some 0 && P.index (P.Dec (5, 9)) "4" = None && P.index (P.Labels [ "a" ]) "b" = None)
        "index");
  test "pred.check_cases_bad" (fun () ->
      let bad =
        [ P.Labels []; P.Labels [ "A"; "A" ]; P.Labels [ "A,B" ]; P.Labels [ "A B" ]; P.Labels [ "" ]; P.Labels [ "A\tB" ]; P.Dec (5, 4); P.Dec (-1, 3);
          P.Hex (0, 0x10, 1); P.Hex (0, 1, 0); P.Hex (0, 1, 9); P.Hex (3, 2, 2); P.Hex (-1, 2, 2) ]
      in
      let passed = List.filter (fun c -> P.check_cases c = None) bad in
      req (passed = []) "%d bad case lists accepted, e.g. %s" (List.length passed) (match passed with c :: _ -> P.cases_to_string c | [] -> ""));
  test "pred.check_cases_good" (fun () ->
      let good = [ P.Single; P.Labels [ "A" ]; P.Labels [ "-"; "x.y" ]; P.Dec (0, 0); P.Dec (0, 65535); P.Hex (0, 0xF, 1); P.Hex (0, 0xFFFFFFFF, 8) ] in
      let failed = List.filter (fun c -> P.check_cases c <> None) good in
      req (failed = []) "%d good case lists refused" (List.length failed));
  test "pred.value_helpers" (fun () ->
      let r = List.nth (model_rows (Lazy.force small)) 12 in
      let v = view_of r in
      let vx = { v with P.get_before = (fun _ -> Some M.X); get_after = (fun _ -> Some M.NM) } in
      req
        (P.value_after v "CYCLE" = Some 10 && P.value_before v "CYCLE" = Some 9 && P.value_after v "NO.SUCH" = None
         && P.value_before vx "CYCLE" = None && P.value_after vx "CYCLE" = None)
        "after %s before %s"
        (match P.value_after v "CYCLE" with Some n -> string_of_int n | None -> "None")
        (match P.value_before v "CYCLE" with Some n -> string_of_int n | None -> "None"))

(* ------------------------------------------------------------------ H.8.5 and the header words *)

let check_tests () =
  let meta = List.hd Fake_batch.preds in
  test "check.good" (fun () -> let p = C.check_preds Fake_batch.preds in req (p = []) "problems: %s" (String.concat "; " p));
  test "check.dup_id" (fun () ->
      let p = C.check_preds (Fake_batch.preds @ [ List.nth Fake_batch.preds 3 ]) in
      req (p <> [] && List.exists (fun s -> contains s "WRAP-001") p) "problems: %s" (String.concat "; " p));
  test "check.bad_id" (fun () ->
      let bad = [ "run-001"; "RUN-1"; "RUN-0001"; "RUN001"; "-001"; "RUN-00A" ] in
      let passed = List.filter (fun i -> C.check_preds [ meta; { meta with P.id = i } ] = []) bad in
      req (passed = []) "accepted ids: %s" (String.concat "," passed));
  (* added after run G1: check.bad_id cannot see an id rule that also refuses META-001 itself (mutant m22) *)
  test "check.bad_id_alone" (fun () ->
      let bad = [ "run-001"; "RUN-1"; "RUN-0001"; "RUN001"; "-001"; "RUN-00A" ] in
      let passed = List.filter (fun i -> C.check_preds ~meta:false [ { meta with P.id = i } ] = []) bad in
      let good_refused = C.check_preds ~meta:false [ { meta with P.id = "RUN-001" } ] <> [] in
      req (passed = [] && not good_refused) "accepted ids: %s; RUN-001 refused %b" (String.concat "," passed) good_refused);
  test "check.no_meta" (fun () ->
      let l = List.tl Fake_batch.preds in
      let p = C.check_preds l in
      req (p <> [] && List.exists (fun s -> contains s "META-001") p && C.check_preds ~meta:false l = []) "problems: %s" (String.concat "; " p));
  test "check.bad_cases" (fun () ->
      let p = C.check_preds (Fake_batch.preds @ [ { meta with P.id = "RUN-002"; cases = P.Labels [] } ]) in
      req (p <> [] && List.exists (fun s -> contains s "RUN-002") p) "problems: %s" (String.concat "; " p));
  test "check.header" (fun () ->
      let h = hdr () in
      all
        [ req (C.check_header ~lockstep:true h = None) "good header refused";
          req (C.check_header ~lockstep:true { h with C.test = "a b" } = Some "test a b is not a C.3 word") "test";
          req (C.check_header ~lockstep:true { h with C.seed = "" } = Some "seed  is not a C.3 word") "seed";
          req (C.check_header ~lockstep:true { h with C.model = "a\tb" } = Some "model a\tb is not a C.3 word") "model";
          req (C.check_header ~lockstep:true { h with C.stimulus = Some "p q" } = Some "stimulus p q is not a C.3 word") "stimulus";
          req (C.check_header ~lockstep:true { h with C.run = "x/y" } = Some "run x/y is not a C.3 run id") "run";
          req (C.check_header ~lockstep:true { h with C.design = "d d" } = Some "design d d is not a C.3 word") "design";
          req (C.check_header ~lockstep:false { h with C.design = "d d" } = None) "design checked in a model-only header";
          req (C.check_header ~lockstep:true { h with C.test = "caf\xc3\xa9" } <> None) "non-ASCII test accepted" ]);
  test "check.hook_refuses" (fun () ->
      let t = Lazy.force small in
      let r1 = try ignore (C.hook ~preds:(List.tl Fake_batch.preds) ~header:(hdr ()) ~stim:t ~path:(fresh "x") ()); false with Invalid_argument _ -> true in
      let r2 = try ignore (C.hook ~preds:Fake_batch.preds ~header:{ (hdr ()) with C.run = "a b" } ~stim:t ~path:(fresh "x") ()); false with Invalid_argument _ -> true in
      req (r1 && r2) "no META-001 refused %b, bad run id refused %b" r1 r2)

(* ------------------------------------------------------------------ the file of a passing run (H.8.3) *)

let file_tests () =
  test "file.layout_pass" (fun () ->
      let t = Lazy.force sc in
      let s, path = write_run t in
      let n = Array.length t.St.rows in
      let c = parse_cov path in
      let want = ref_hits Fake_batch.preds (model_rows t) (fun _ -> Some "cmp") in
      let builds = List.filter_map (fun (k, vs) -> if k = "build" then Some (String.concat " " vs) else None) c.hv in
      all
        [ req (s.L.Run.exit_code = 0) "%s" s.L.Run.result;
          req (c.lines <> [] && List.hd c.lines = "protoemu-coverage 1") "line 1 %S" (match c.lines with l :: _ -> l | [] -> "");
          req (c.keys = lockstep_keys) "header keys %s" (String.concat "," c.keys);
          req (hval c "run" = "unit-run" && hval c "test" = "unit-test" && hval c "seed" = "-" && hval c "source" = "lockstep") "run/test/seed/source";
          req (builds = List.map (fun (k, v) -> sp "%s %d" k v) (build_lines t.St.build)) "build lines %s" (String.concat ";" builds);
          req (hval c "model" = "abc1234" && hval c "design" = "model-adapter" && hval c "stimulus" = "unit.stim@md5:00") "model/design/stimulus";
          req (hval c "cycles" = string_of_int n) "cycles %s, want %d" (hval c "cycles") n;
          req (hval c "compared" = string_of_int s.L.Run.compared && s.L.Run.compared = n) "compared %s (run %d)" (hval c "compared") s.L.Run.compared;
          req (hval c "mismatches" = "0" && hval c "verdict" = "PASS") "mismatches %s verdict %s" (hval c "mismatches") (hval c "verdict");
          req (herrs c = []) "herr lines";
          req (c.declares = fake_cases) "declares %s" (String.concat ";" (List.map (fun (a, b) -> a ^ " " ^ b) c.declares));
          check_hits ~what:"passing run" c want;
          req (c.endl = Some (List.length c.declares, List.length c.hits) && c.after_end = 0) "end line";
          req (List.length c.lines >= 2 && starts "#" (List.nth c.lines 1)) "line 2 is not a comment" ]);
  test "file.bytes" (fun () ->
      let _, path = write_run (Lazy.force small) in
      let s = read_file path in
      let bad = ref (-1) in
      String.iteri (fun i ch -> if !bad < 0 && not (ch = '\t' || ch = '\n' || (ch >= ' ' && ch <= '~')) then bad := i) s;
      req (!bad < 0 && ends "\n" s) "byte %d" !bad);
  test "file.dedupe_label_twice" (fun () ->
      let t = Lazy.force small in
      let _, path = write_run t in
      let c = parse_cov path in
      let d = List.filter (fun (i, _, _, _, _) -> i = "DIAG-001") c.hits in
      req (d = [ ("DIAG-001", "-", "cmp", Array.length t.St.rows, 0) ]) "DIAG-001 hits %s" (hits_text d));
  test "file.state_per_run" (fun () ->
      let t = Lazy.force sc in
      let _, p1 = write_run t in
      let _, p2 = write_run t in
      let second = List.nth (op_rows t) 1 in
      let sh p = List.filter (fun (i, _, _, _, _) -> i = "SHIFT-001") (parse_cov p).hits in
      req (sh p1 = [ ("SHIFT-001", "2nd", "cmp", 1, second) ] && sh p2 = sh p1) "SHIFT-001 %s / %s (second OP row %d)" (hits_text (sh p1)) (hits_text (sh p2)) second);
  test "file.before_after" (fun () ->
      let t = Lazy.force small in
      let r0 = List.find (fun k -> t.St.rows.(k).St.rst = St.Run) (List.init (Array.length t.St.rows) Fun.id) in
      let c = parse_cov (snd (write_run t)) in
      let h i = List.filter (fun (x, _, _, _, _) -> x = i) c.hits in
      req (h "CLS-001" = [ ("CLS-001", "-", "cmp", 1, r0 + 9) ] && h "CLS-002" = [ ("CLS-002", "-", "cmp", 1, r0 + 10) ]) "CLS-001 %s CLS-002 %s (R0 %d)"
        (hits_text (h "CLS-001")) (hits_text (h "CLS-002")) r0);
  test "file.inputs_from_stimulus" (fun () ->
      let t = Lazy.force sc in
      let c = parse_cov (snd (write_run t)) in
      let rr = reset_rows t and ops = op_rows t in
      let h i = List.filter (fun (x, _, _, _, _) -> x = i) c.hits in
      let t0 = List.filter (fun k -> match t.St.rows.(k).St.op with Some o -> o.M.typ = 0 | None -> false) ops in
      all
        [ req (h "RUN-001" = [ ("RUN-001", "-", "cmp", List.length rr, List.hd rr) ]) "RUN-001 %s" (hits_text (h "RUN-001"));
          req (List.exists (fun x -> x = ("DEC-002", "T0", "cmp", List.length t0, List.hd t0)) c.hits) "DEC-002/T0 %s" (hits_text (h "DEC-002"));
          req (h "FIFO-014" = [ ("FIFO-014", "-", "cmp", 1, 3) ]) "FIFO-014 %s" (hits_text (h "FIFO-014")) ]);
  test "file.no_tmp_left" (fun () ->
      let _, path = write_run (Lazy.force small) in
      req (Sys.file_exists path && not (Sys.file_exists (path ^ ".tmp"))) "file %b tmp %b" (Sys.file_exists path) (Sys.file_exists (path ^ ".tmp")))

(* ------------------------------------------------------------------ verdicts, counts and segments *)

let verdict_tests () =
  test "verdict.mismatch_fail" (fun () ->
      let t = Lazy.force sc in
      let s, path = write_run ~faults:[ "flip:core0_y:0@300-302" ] t in
      let c = parse_cov path in
      let want = ref_hits Fake_batch.preds (model_rows t) (fun _ -> Some "cmp") in
      all
        [ req (s.L.Run.verdict = L.Cover.Mismatch && s.L.Run.mismatch_cycles = 3) "%s" s.L.Run.result;
          req (hval c "verdict" = "FAIL") "verdict %s" (hval c "verdict");
          req (hval c "mismatches" = "3") "mismatches %s, want 3" (hval c "mismatches");
          req (hval c "compared" = string_of_int s.L.Run.compared) "compared %s, run %d" (hval c "compared") s.L.Run.compared;
          check_hits ~what:"mismatch run" c want ]);
  test "fields.mismatched_rows" (fun () ->
      let t = Lazy.force sc in
      let h, get = fields_recorder () in
      let s = run_side ~faults:[ "flip:core0_y:0@300-302" ] ~hooks:[ h ] t in
      let mm = List.filter_map (fun (k, m, _) -> if m then Some k else None) (get ()) in
      req (mm = [ 300; 301; 302 ] && s.L.Run.mismatch_cycles = 3) "mismatched rows %s (%s)" (ints mm) s.L.Run.result);
  test "fields.mismatched_never_on_pass" (fun () ->
      let h, get = fields_recorder () in
      let _ = run_side ~hooks:[ h ] (Lazy.force sc) in
      let mm = List.filter (fun (_, m, s) -> m || s) (get ()) in
      req (mm = [] && get () <> []) "%d rows flagged" (List.length mm));
  test "verdict.invalid_stop_row" (fun () ->
      let t = Lazy.force sc in
      (* the INVALID row: core1.LEARN.VALID since W6-C4 (core0.LEARN.VALID is compared; J0 NEW-C) *)
      let s, path = write_run ~faults:[ "model-set:core1.LEARN.VALID:1@300" ] t in
      let c = parse_cov path in
      let want = ref_hits Fake_batch.preds (model_rows t) (fun k -> if k < 300 then Some "cmp" else if k = 300 then Some "unc" else None) in
      all
        [ req (s.L.Run.exit_code = 3) "%s" s.L.Run.result;
          req (hval c "verdict" = "INVALID" && hval c "cycles" = string_of_int (Array.length t.St.rows)) "verdict %s cycles %s" (hval c "verdict") (hval c "cycles");
          req (hval c "compared" = string_of_int s.L.Run.compared && s.L.Run.compared = 300) "compared %s run %d" (hval c "compared") s.L.Run.compared;
          check_hits ~what:"INVALID run" c want ]);
  test "verdict.error_selfcheck" (fun () ->
      let t = Lazy.force small in
      let s, path = write_run ~faults:[ "extra-reg:zz_cov_extra" ] t in
      let c = parse_cov path in
      let want = ref_hits Fake_batch.preds (model_rows t) (fun _ -> Some "cmp") in
      all
        [ req (s.L.Run.exit_code = 2 && s.L.Run.selfcheck <> []) "%s" s.L.Run.result;
          req (hval c "verdict" = "ERROR" && hval c "compared" = string_of_int s.L.Run.compared) "verdict %s compared %s" (hval c "verdict") (hval c "compared");
          check_hits ~what:"self-check ERROR run" c want ]);
  test "verdict.error_never_fired" (fun () ->
      let t = Lazy.force small in
      let s, path = write_run ~faults:[ "model-x:NO.SUCH.ITEM@5" ] t in
      let c = parse_cov path in
      let want = ref_hits Fake_batch.preds (model_rows t) (fun k -> if k < 5 then Some "cmp" else if k = 5 then Some "unc" else None) in
      all
        [ req (s.L.Run.exit_code = 2 && contains s.L.Run.result "never fired") "%s" s.L.Run.result;
          req (hval c "verdict" = "ERROR" && hval c "cycles" = string_of_int (Array.length t.St.rows) && hval c "compared" = "5") "verdict %s cycles %s compared %s"
            (hval c "verdict") (hval c "cycles") (hval c "compared");
          check_hits ~what:"never-fired ERROR run" c want ]);
  let hosterr_case name ~reset =
    test name (fun () ->
        let t, kr = hosterr ~reset in
        let rows = model_rows t in
        let k0 = (List.find (fun r -> r.mstopped) rows).k in
        let s, path = write_run t in
        let c = parse_cov path in
        let inside k = k >= k0 && match kr with Some b -> k < b | None -> true in
        let want = ref_hits Fake_batch.preds rows (fun k -> Some (if inside k then "herr" else "cmp")) in
        all
          [ req (s.L.Run.verdict = L.Cover.Model_only) "%s" s.L.Run.result;
            req (hval c "verdict" = "PASS" && hval c "mismatches" = "0") "verdict %s mismatches %s" (hval c "verdict") (hval c "mismatches");
            req (herrs c = [ sp "%d %s" k0 (match kr with Some b -> string_of_int b | None -> "end") ]) "herr lines %s (k0 %d)" (String.concat ";" (herrs c)) k0;
            req (hval c "compared" = string_of_int s.L.Run.compared) "compared %s run %d" (hval c "compared") s.L.Run.compared;
            check_hits ~what:"host-error run" c want;
            req (List.exists (fun (i, _, sg, _, f) -> i = "BEG-062" && sg = "herr" && f = k0) c.hits) "BEG-062 not hit in herr at the write row" ])
  in
  hosterr_case "herr.window_to_reset" ~reset:true;
  hosterr_case "herr.window_to_end" ~reset:false;
  test "fields.stopped_rows" (fun () ->
      let t, _ = hosterr ~reset:true in
      let want = List.filter_map (fun r -> if r.mstopped then Some r.k else None) (model_rows t) in
      let h, get = fields_recorder () in
      let _ = run_side ~hooks:[ h ] t in
      let got = List.filter_map (fun (k, _, st) -> if st then Some k else None) (get ()) in
      req (got = want && want <> []) "stopped rows %d..%d (%d), want %d..%d (%d)"
        (match got with x :: _ -> x | [] -> -1) (List.fold_left max (-1) got) (List.length got)
        (match want with x :: _ -> x | [] -> -1) (List.fold_left max (-1) want) (List.length want));
  test "herr.model_invalid_window" (fun () ->
      let t = Lazy.force sc in
      let b = match first_block_after t 300 with Some b -> b | None -> -1 in
      let s, path = write_run ~faults:[ "model-invalid@300" ] t in
      let c = parse_cov path in
      let want = ref_hits Fake_batch.preds (model_rows t) (fun k -> Some (if k >= 300 && k < b then "herr" else "cmp")) in
      all
        [ req (s.L.Run.verdict = L.Cover.Model_only) "%s" s.L.Run.result;
          req (herrs c = [ sp "300 %d" b ] && hval c "verdict" = "PASS") "herr %s verdict %s (block %d)" (String.concat ";" (herrs c)) (hval c "verdict") b;
          check_hits ~what:"model-invalid run" c want ])

(* ------------------------------------------------------------------ errors and the runs that write no file *)

let error_tests () =
  test "error.undeclared_label" (fun () ->
      let t = Lazy.force small in
      let k = List.hd (op_rows t) in
      let preds = List.map (fun (p : P.pred) -> if p.P.id = "DEC-002" then { p with P.cases = P.Labels [ "T1" ] } else p) Fake_batch.preds in
      let s, path = write_run ~preds t in
      all
        [ req (s.L.Run.exit_code = 2 && contains s.L.Run.result "DEC-002" && contains s.L.Run.result "T0" && contains s.L.Run.result (sp "row %d" k)) "%s (first OP row %d)" s.L.Run.result k;
          req (Sys.file_exists path && hval (parse_cov path) "verdict" = "ERROR") "file %b" (Sys.file_exists path) ]);
  test "error.raising_predicate" (fun () ->
      let t = Lazy.force small in
      let preds = pred_with "CLS-002" (fun () v -> if v.P.row = 10 then failwith "boom-cov-unit" else []) in
      let s, path = write_run ~preds t in
      all
        [ req (s.L.Run.exit_code = 2 && contains s.L.Run.result "boom-cov-unit" && contains s.L.Run.result "row 10") "%s" s.L.Run.result;
          req (Sys.file_exists path && hval (parse_cov path) "verdict" = "ERROR") "file %b" (Sys.file_exists path) ]);
  test "nofile.scope_run" (fun () ->
      let t = Lazy.force small in
      let s, path = write_run ~scope:L.Scope.d t in
      let _, path2 = write_run t in
      all
        [ req (s.L.Run.result = "RESULT scope=D ERROR: coverage hooks are not run in a scope run (H.10)" && s.L.Run.exit_code = 2) "%s" s.L.Run.result;
          req (not (Sys.file_exists path)) "a scope run wrote %s" path;
          req (Sys.file_exists path2) "the same run without --scope wrote no file" ]);
  test "nofile.refused_run" (fun () ->
      let t = Lazy.force small in
      let s, path = write_run ~faults:[ "flip:zz_no_such_node:0" ] t in
      let _, path2 = write_run t in
      all
        [ req (s.L.Run.exit_code = 2 && contains s.L.Run.result "would never act") "%s" s.L.Run.result;
          req (not (Sys.file_exists path)) "a refused run wrote %s" path;
          req (Sys.file_exists path2) "the same run without the fault wrote no file" ]);
  test "nofile.write_fails" (fun () ->
      let blocker = fresh "blocker" in
      write_file blocker "a regular file\n";
      let path = Filename.concat blocker "x.cov" in
      let s, _ = write_run ~path (Lazy.force small) in
      req (s.L.Run.exit_code = 2 && contains s.L.Run.result "hook coverage raised" && not (Sys.file_exists path)) "%s" s.L.Run.result)

(* ------------------------------------------------------------------ the command line set-up (H.8.6) *)

let cli_tests () =
  let cli ?(preds = Some Fake_batch.preds) ?(rtl = "model") ?(faults = false) ?(stim_path = "x/abc-1.stim") opts =
    C.cli_hook ~preds ~pred_shas:[] ~opts ~rtl ~stim_path ~md5:"0123abcd" ~stim:(Lazy.force small) ~faults
  in
  let err r = match r with Error m -> m | Ok None -> "Ok None" | Ok (Some _) -> "Ok Some" in
  (* corrected 2026-12-02 (W6-C3 round 2, docs/plans/w6-c3/README.md section 7 row 4a): README H.8.6 refusal 3b refuses
     --coverage under --rtl model before checks 4-8, so those checks and the defaults are tested under --rtl cyclesim
     with a stated --cov-design; checks 1, 2 and 3 come first and stay under --rtl model *)
  let v2 ?preds ?faults ?stim_path opts = cli ?preds ~rtl:"cyclesim" ?faults ?stim_path (opts @ [ ("cov-design", "hw@unit") ]) in
  test "cli.no_option" (fun () -> req (match cli [] with Ok None -> true | _ -> false) "%s" (err (cli [])));
  test "cli.1_cov_without_coverage" (fun () ->
      let r = cli [ ("cov-model", "abc") ] and r2 = cli [ ("cov-seed", "7"); ("cov-model", "abc") ] in
      req (err r = "--cov-model needs --coverage" && err r2 = "--cov-seed needs --coverage") "%s | %s" (err r) (err r2));
  test "cli.2_built_without_preds" (fun () ->
      let want = "--coverage: this lockstep.exe was built without tools/coverage/pred (README H.8.6)" in
      let r = cli ~preds:None [ ("coverage", fresh "c"); ("cov-model", "abc") ] and r2 = cli ~preds:None ~faults:true [ ("coverage", fresh "c") ] in
      req (err r = want && err r2 = want) "%s | %s" (err r) (err r2));
  test "cli.3_faults" (fun () ->
      let r = cli ~faults:true [ ("coverage", fresh "c"); ("cov-model", "abc") ] in
      req (err r = "--coverage with --fault: a run with planted faults is not a V2 run (README H.8.6)") "%s" (err r));
  (* W6-C3 round 2 (README H.8.6 refusal 3b, review section 3 1), written before the refusal: after 2 and 3, before 4 *)
  test "cli.3b_rtl_model" (fun () ->
      let want = "--coverage under --rtl model: the model adapter is not an RTL; not a V2 run (README H.8.6)" in
      let r1 = cli [ ("coverage", fresh "c"); ("cov-model", "abc") ] in
      let r2 = cli [ ("coverage", fresh "c"); ("cov-model", "abc"); ("cov-design", "hw@unit") ] in
      let r3 = cli [ ("coverage", fresh "c") ] in
      let r4 = cli ~faults:true [ ("coverage", fresh "c"); ("cov-model", "abc") ] in
      let r5 = cli ~preds:None [ ("coverage", fresh "c"); ("cov-model", "abc") ] in
      req
        (err r1 = want && err r2 = want && err r3 = want && starts "--coverage with --fault" (err r4)
         && starts "--coverage: this lockstep.exe was built without" (err r5))
        "%s | %s | %s | %s | %s" (err r1) (err r2) (err r3) (err r4) (err r5));
  (* W6-C3 round 2 (tools/coverage/README.md C.3 pred, H.8.3), written before the writer change: the pred lines given
     to cli_hook follow the stimulus line, one per file, in the given order *)
  test "cli.pred_lines" (fun () ->
      let f = fresh "predl" in
      let ps = [ ("pred/a.ml", String.make 64 'a'); ("pred/b.mli", String.make 64 'b') ] in
      match
        C.cli_hook ~preds:(Some Fake_batch.preds) ~pred_shas:ps
          ~opts:[ ("coverage", f); ("cov-model", "m1"); ("cov-design", "hw@unit") ]
          ~rtl:"cyclesim" ~stim_path:"x/abc-1.stim" ~md5:"0123abcd" ~stim:(Lazy.force small) ~faults:false
      with
      | Ok (Some h) ->
        let _ = run_side ~hooks:[ h ] (Lazy.force small) in
        let c = parse_cov f in
        let got = List.filter_map (fun (k, vs) -> if k = "pred" then Some (String.concat " " vs) else None) c.hv in
        let rec ins = function [] -> [] | "stimulus" :: r -> "stimulus" :: "pred" :: "pred" :: r | k :: r -> k :: ins r in
        all
          [ req (got = [ "pred/a.ml=" ^ String.make 64 'a'; "pred/b.mli=" ^ String.make 64 'b' ]) "pred lines %s" (String.concat ";" got);
            req (c.keys = ins lockstep_keys) "header keys %s" (String.concat "," c.keys) ]
      | r -> Error (err r));
  test "cli.4_no_model" (fun () -> let r = v2 [ ("coverage", fresh "c") ] in req (err r = "--coverage needs --cov-model COMMIT") "%s" (err r));
  test "cli.5_cyclesim_design" (fun () ->
      let r = cli ~rtl:"cyclesim" [ ("coverage", fresh "c"); ("cov-model", "abc") ] in
      let r2 = cli ~rtl:"cyclesim" [ ("coverage", fresh "c"); ("cov-model", "abc"); ("cov-design", "hw@b4c21f5") ] in
      req (err r = "--coverage under --rtl cyclesim needs --cov-design ID" && (match r2 with Ok (Some _) -> true | _ -> false)) "%s | %s" (err r) (err r2));
  test "cli.6_words" (fun () ->
      let r1 = v2 [ ("coverage", fresh "c"); ("cov-model", "abc"); ("cov-test", "a b") ] in
      let r2 = v2 [ ("coverage", fresh "c"); ("cov-model", "abc"); ("cov-run", "x/y") ] in
      let r3 = v2 ~stim_path:"dir/a b.stim" [ ("coverage", fresh "c"); ("cov-model", "abc") ] in
      let r4 = v2 [ ("coverage", fresh "c"); ("cov-model", "a\tb") ] in
      all
        [ req (err r1 = "--coverage: test a b is not a C.3 word") "%s" (err r1);
          req (err r2 = "--coverage: run x/y is not a C.3 run id") "%s" (err r2);
          req (err r3 = "--coverage: run a b is not a C.3 run id") "%s" (err r3);
          req (err r4 = "--coverage: model a\tb is not a C.3 word") "%s" (err r4) ]);
  test "cli.7_exists_or_no_dir" (fun () ->
      let f = fresh "exists" in
      write_file f "x\n";
      let g = Filename.concat (Filename.concat !scratch "no-such-dir") "x.cov" in
      let r = v2 [ ("coverage", f); ("cov-model", "abc") ] and r2 = v2 [ ("coverage", g); ("cov-model", "abc") ] in
      req
        (err r = sp "--coverage %s exists; a coverage file is never overwritten" f
         && err r2 = sp "--coverage %s: directory %s does not exist" g (Filename.dirname g)
         && read_file f = "x\n")
        "%s | %s" (err r) (err r2));
  test "cli.8_predicates" (fun () ->
      let r = v2 ~preds:(Some (List.tl Fake_batch.preds)) [ ("coverage", fresh "c"); ("cov-model", "abc") ] in
      req (starts "--coverage: predicates: " (err r) && contains (err r) "META-001") "%s" (err r));
  test "cli.order" (fun () ->
      (* 3 before 4, 4 before 6, 6 before 7, 7 before 8 *)
      let f = fresh "ord" in
      write_file f "x\n";
      let r1 = cli ~faults:true [ ("coverage", fresh "c") ] in
      let r2 = v2 [ ("coverage", f); ("cov-test", "a b") ] in
      let r3 = v2 [ ("coverage", f); ("cov-model", "abc"); ("cov-test", "a b") ] in
      let r4 = v2 ~preds:(Some (List.tl Fake_batch.preds)) [ ("coverage", f); ("cov-model", "abc") ] in
      req
        (starts "--coverage with --fault" (err r1) && err r2 = "--coverage needs --cov-model COMMIT" && err r3 = "--coverage: test a b is not a C.3 word"
         && contains (err r4) "exists")
        "%s | %s | %s | %s" (err r1) (err r2) (err r3) (err r4));
  test "cli.defaults" (fun () ->
      let f = fresh "defaults" in
      match v2 [ ("coverage", f); ("cov-model", "m1") ] with
      | Ok (Some h) ->
        let _ = run_side ~hooks:[ h ] (Lazy.force small) in
        let c = parse_cov f in
        req
          (hval c "run" = "abc-1" && hval c "test" = "abc-1" && hval c "seed" = "-" && hval c "model" = "m1" && hval c "design" = "hw@unit"
           && hval c "stimulus" = "x/abc-1.stim@md5:0123abcd")
          "run %s test %s seed %s model %s design %s stimulus %s" (hval c "run") (hval c "test") (hval c "seed") (hval c "model") (hval c "design")
          (hval c "stimulus")
      | r -> Error (err r));
  test "cli.overrides" (fun () ->
      let f = fresh "over" in
      match
        cli ~rtl:"cyclesim"
          [ ("coverage", f); ("cov-model", "m2"); ("cov-run", "r.1:x+y"); ("cov-test", "t2"); ("cov-seed", "42"); ("cov-design", "dz");
            ("cov-stimulus", "s@sha256:ff") ]
      with
      | Ok (Some h) ->
        let _ = run_side ~hooks:[ h ] (Lazy.force small) in
        let c = parse_cov f in
        req
          (hval c "run" = "r.1:x+y" && hval c "test" = "t2" && hval c "seed" = "42" && hval c "model" = "m2" && hval c "design" = "dz"
           && hval c "stimulus" = "s@sha256:ff")
          "run %s test %s seed %s design %s stimulus %s" (hval c "run") (hval c "test") (hval c "seed") (hval c "design") (hval c "stimulus")
      | r -> Error (err r))

(* ------------------------------------------------------------------ model-only runs (H.8.4) *)

let mo_tests () =
  (* W6-C3 round 2 (C.3 pred, H.8.4), written before the writer change *)
  test "mo.pred_lines" (fun () ->
      let t = Lazy.force small in
      let f = fresh "mop" in
      let ps = [ ("pred/a.ml", String.make 64 'c'); ("pred/z_9.ml", String.make 64 'd') ] in
      let _ = C.model_only ~preds:Fake_batch.preds ~pred_shas:ps ~out:(f, hdr ~run:"mo-p" ()) t in
      let c = parse_cov f in
      let got = List.filter_map (fun (k, vs) -> if k = "pred" then Some (String.concat " " vs) else None) c.hv in
      let keys = [ "run"; "test"; "seed"; "source" ] @ List.init 7 (fun _ -> "build") @ [ "model"; "stimulus"; "pred"; "pred"; "cycles"; "verdict" ] in
      all
        [ req (got = [ "pred/a.ml=" ^ String.make 64 'c'; "pred/z_9.ml=" ^ String.make 64 'd' ]) "pred lines %s" (String.concat ";" got);
          req (c.keys = keys) "keys %s" (String.concat "," c.keys) ]);
  test "mo.equals_lockstep_cmp" (fun () ->
      let t = Lazy.force sc in
      let _, path = write_run t in
      let mo = C.model_only ~preds:Fake_batch.preds t in
      let fh = (parse_cov path).hits in
      let mh = List.map (fun (i, l, sg, c, f) -> (i, l, C.seg_to_string sg, c, f)) mo.C.hits in
      all
        [ req (mo.C.error = None && mo.C.rows_run = Array.length t.St.rows && mo.C.windows = []) "rows_run %d" mo.C.rows_run;
          req (mh = fh && fh <> []) "model-only hits differ from the lockstep file's: %s" (first_diff mh fh) ]);
  test "mo.file" (fun () ->
      let t = Lazy.force small in
      let f = fresh "mo" in
      let _ = C.model_only ~preds:Fake_batch.preds ~out:(f, hdr ~run:"mo-1" ()) t in
      let c = parse_cov f in
      let want = ref_hits Fake_batch.preds (model_rows t) (fun _ -> Some "cmp") in
      let keys = [ "run"; "test"; "seed"; "source" ] @ List.init 7 (fun _ -> "build") @ [ "model"; "stimulus"; "cycles"; "verdict" ] in
      all
        [ req (c.keys = keys) "keys %s" (String.concat "," c.keys);
          req (hval c "source" = "model-only" && hval c "verdict" = "PASS" && hval c "cycles" = string_of_int (Array.length t.St.rows) && hval c "run" = "mo-1")
            "source %s verdict %s cycles %s" (hval c "source") (hval c "verdict") (hval c "cycles");
          req (c.declares = fake_cases) "declares";
          check_hits ~what:"model-only file" c want;
          req (c.endl = Some (List.length c.declares, List.length c.hits)) "end" ]);
  test "mo.herr" (fun () ->
      let t, kr = hosterr ~reset:true in
      let t2, _ = hosterr ~reset:false in
      let k0 = (List.find (fun r -> r.mstopped) (model_rows t)).k in
      let f = fresh "moherr" in
      let mo = C.model_only ~preds:Fake_batch.preds ~out:(f, hdr ()) t in
      let mo2 = C.model_only ~preds:Fake_batch.preds t2 in
      let c = parse_cov f in
      let want = ref_hits Fake_batch.preds (model_rows t) (fun k -> Some (if k >= k0 && Some k < kr then "herr" else "cmp")) in
      all
        [ req (mo.C.windows = [ (k0, kr) ] && mo2.C.windows = [ (k0, None) ]) "windows (k0 %d)" k0;
          req (herrs c = [ sp "%d %d" k0 (Option.get kr) ] && hval c "verdict" = "PASS") "herr %s" (String.concat ";" (herrs c));
          check_hits ~what:"model-only host-error file" c want ]);
  test "mo.error_stops" (fun () ->
      let t = Lazy.force small in
      let f = fresh "moerr" in
      let preds = pred_with "CLS-002" (fun () v -> if v.P.row = 10 then failwith "boom-mo" else []) in
      let mo = C.model_only ~preds ~out:(f, hdr ()) t in
      req
        (mo.C.rows_run = 11 && (match mo.C.error with Some e -> contains e "boom-mo" | None -> false) && hval (parse_cov f) "verdict" = "ERROR")
        "rows_run %d error %s" mo.C.rows_run (Option.value ~default:"None" mo.C.error));
  test "mo.hit_rows" (fun () ->
      let t = Lazy.force sc in
      let mo = C.model_only ~preds:Fake_batch.preds t in
      let rr = List.assoc_opt ("RUN-001", "-") mo.C.hit_rows and t0 = List.assoc_opt ("DEC-002", "T0") mo.C.hit_rows in
      let want_t0 = List.filter (fun k -> match t.St.rows.(k).St.op with Some o -> o.M.typ = 0 | None -> false) (op_rows t) in
      req (rr = Some (reset_rows t) && t0 = Some want_t0) "RUN-001 rows %s" (match rr with Some l -> ints l | None -> "none"));
  test "mo.meta_required" (fun () ->
      let t = Lazy.force small in
      let refused = try ignore (C.model_only ~preds:(List.tl Fake_batch.preds) t); false with Invalid_argument _ -> true in
      let mo = C.model_only ~meta:false ~preds:(List.tl Fake_batch.preds) t in
      req (refused && mo.C.rows_run = Array.length t.St.rows) "refused %b rows_run %d" refused mo.C.rows_run)

(* ------------------------------------------------------------------ the batch check (pred README P.6) *)

let predcheck_tests () =
  let pc ?(bins = "model/bins.tsv") ?out batches =
    let acc = ref [] in
    let r = L.Predcheck.run ~bins ?out ~model:"m1" ~line:(fun l -> acc := l :: !acc) batches in
    (r, List.rev !acc)
  in
  let last l = match List.rev l with x :: _ -> x | [] -> "<no line>" in
  let has p l = List.exists (starts p) l in
  let fails ?bins ?out name batches pred_line =
    test name (fun () ->
        let r, ls = pc ?bins ?out batches in
        req (r = false && last ls = "PRED-CHECK RESULT FAIL" && List.exists pred_line ls) "returned %b, last %S, %d lines" r (last ls) (List.length ls))
  in
  let fb = Fake_batch.batch in
  let meta = List.hd fb.P.preds in
  let with_pred id = { fb with P.preds = fb.P.preds @ [ { meta with P.id = id } ]; expects = fb.P.expects @ [ { P.stim = "s1"; bin = id; label = "-"; want = P.Never } ] } in
  test "pc.good" (fun () ->
      let r, ls = pc [ fb ] in
      let ex = List.filter (starts "PRED-CHECK EXPECT ") ls and pl = List.filter (starts "PRED-CHECK PLANT ") ls in
      all
        [ req r "returned false; last %S" (last ls);
          req (last ls = "PRED-CHECK RESULT PASS") "last %S" (last ls);
          req (List.length ex = List.length fb.P.expects && List.for_all (ends " OK") ex) "%d EXPECT lines, %d OK" (List.length ex) (List.length (List.filter (ends " OK") ex));
          req (List.length pl = 3 && List.for_all (fun l -> contains l " KILLED") pl) "PLANT lines %s" (String.concat " | " pl);
          req (List.mem "PRED-CHECK SUMMARY batches=1 preds=12 expects=14 expect_ok=14 expect_wrong=0 plants=3 killed=3 survived=0 errors=0 problems=0" ls)
            "summary %s" (String.concat " | " (List.filter (starts "PRED-CHECK SUMMARY") ls)) ]);
  fails "pc.wrong_expectation"
    [ { fb with P.expects = List.map (fun (e : P.expect) -> if e.P.bin = "CLS-001" then { e with P.want = P.First 13 } else e) fb.P.expects } ]
    (fun l -> starts "PRED-CHECK EXPECT fake s1 CLS-001/- " l && ends " WRONG" l);
  (* added after the implementation, for the mutant pc-never-always-met of docs/plans/w4-n-hook/mutants.sh *)
  fails "pc.never_violated"
    [ { fb with P.expects = fb.P.expects @ [ { P.stim = "s1"; bin = "DIAG-001"; label = "-"; want = P.Never } ] } ]
    (fun l -> starts "PRED-CHECK EXPECT fake s1 DIAG-001/- want=never " l && ends " WRONG" l);
  fails "pc.surviving_plant" [ Fake_batch.batch_bad ] (starts "PRED-CHECK PLANT fakebad dec002-same-as-real target=DEC-002 SURVIVED");
  fails "pc.raising_plant"
    [ { fb with P.plants = fb.P.plants @ [ { P.plant = "raises"; target = "WRAP-001"; wrong = (fun () _ -> failwith "plant-boom") } ] } ]
    (starts "PRED-CHECK PLANT fake raises target=WRAP-001 ERROR");
  fails "pc.no_plant" [ { fb with P.plants = [] } ] (fun l -> starts "PRED-CHECK PROBLEM fake " l && contains l "plant");
  fails "pc.plant_target_not_in_batch"
    [ { fb with P.plants = fb.P.plants @ [ { P.plant = "elsewhere"; target = "RUN-002"; wrong = (fun () _ -> []) } ] } ]
    (fun l -> starts "PRED-CHECK PROBLEM fake " l && contains l "RUN-002");
  fails "pc.pred_without_expectation"
    [ { fb with P.expects = List.filter (fun (e : P.expect) -> e.P.bin <> "SHIFT-001") fb.P.expects } ]
    (fun l -> starts "PRED-CHECK PROBLEM fake " l && contains l "SHIFT-001");
  fails "pc.id_not_in_bins" [ with_pred "ZZZ-999" ] (fun l -> starts "PRED-CHECK PROBLEM " l && contains l "ZZZ-999");
  fails "pc.kind_sim_out" [ with_pred "HIF-001" ] (fun l -> starts "PRED-CHECK PROBLEM " l && contains l "HIF-001" && contains l "SIM-OUT");
  fails "pc.kind_formal" [ with_pred "RUN-036" ] (fun l -> starts "PRED-CHECK PROBLEM " l && contains l "RUN-036" && contains l "FORMAL");
  fails "pc.kind_excl" [ with_pred "DEC-038" ] (fun l -> starts "PRED-CHECK PROBLEM " l && contains l "DEC-038" && contains l "EXCL");
  fails "pc.id_in_two_batches"
    [ fb; { fb with P.batch = "fake2"; preds = [ List.nth fb.P.preds 3 ]; expects = [ { P.stim = "s1"; bin = "WRAP-001"; label = "0"; want = P.First 3 } ] } ]
    (fun l -> starts "PRED-CHECK PROBLEM " l && contains l "WRAP-001");
  fails "pc.no_meta"
    [ { fb with P.preds = List.tl fb.P.preds; expects = List.filter (fun (e : P.expect) -> e.P.bin <> "META-001") fb.P.expects } ]
    (fun l -> starts "PRED-CHECK PROBLEM " l && contains l "META-001");
  test "pc.no_batch" (fun () ->
      let r, ls = pc [] in
      req (r = false && last ls = "PRED-CHECK RESULT FAIL" && has "PRED-CHECK SUMMARY batches=0 " ls) "returned %b, last %S" r (last ls));
  fails "pc.expectation_unknown_stim"
    [ { fb with P.expects = fb.P.expects @ [ { P.stim = "s9"; bin = "RUN-001"; label = "-"; want = P.Never } ] } ]
    (fun l -> starts "PRED-CHECK PROBLEM fake " l && contains l "s9");
  fails "pc.expectation_undeclared_label"
    [ { fb with P.expects = fb.P.expects @ [ { P.stim = "s1"; bin = "DEC-002"; label = "T9"; want = P.Never } ] } ]
    (fun l -> starts "PRED-CHECK PROBLEM fake " l && contains l "T9");
  fails "pc.bad_stim_name"
    [ { fb with P.stims = [ ("s 1", lazy (Fake_batch.s1 ())) ]; expects = List.map (fun (e : P.expect) -> { e with P.stim = "s 1" }) fb.P.expects } ]
    (fun l -> starts "PRED-CHECK PROBLEM fake " l && contains l "s 1");
  fails "pc.raising_predicate"
    [ { fb with P.preds = List.map (fun (p : P.pred) -> if p.P.id = "PIN-001" then { p with P.make = (fun () _ -> failwith "pred-boom") } else p) fb.P.preds } ]
    (fun l -> starts "PRED-CHECK PROBLEM fake " l && contains l "pred-boom");
  fails ~bins:"no/such/bins.tsv" "pc.bins_unreadable" [ fb ] (fun l -> starts "PRED-CHECK PROBLEM " l && contains l "no/such/bins.tsv");
  test "pc.out_files" (fun () ->
      let d = Filename.concat !scratch "pc-out" in
      (try Sys.mkdir d 0o755 with Sys_error _ -> ());
      let r, ls = pc ~out:d [ fb ] in
      let f = Filename.concat d "fake-s1.cov" in
      if not (Sys.file_exists f) then Error (sp "no %s (returned %b, last %S)" f r (last ls))
      else
        let c = parse_cov f in
        req (r && hval c "source" = "model-only" && hval c "run" = "predcheck-fake-s1" && hval c "model" = "m1" && hval c "test" = "s1" && c.declares = fake_cases)
          "returned %b source %s run %s model %s" r (hval c "source") (hval c "run") (hval c "model"))
(* ------------------------------------------------------------------ W4 checker fixes 2 (2026-11-21, role 乙)
   Written before the fix, from tools/lockstep/README.md H.8.2, H.8.3 and tools/coverage/pred/README.md P.6 items 2
   and 4 as changed by docs/plans/w4-checker-fixes-2 (main-session rulings 37 and 38; role 丁's D1, D5, O1). *)

(* a second fake batch: bin CLS-003 hits in the rows with an OP; its stimulus s2 writes core 1's program at row 5 *)
let s2 () =
  let b = B.create ~sources:[ "fake batch stimulus s2 (tools/lockstep/tests/cov/test_cov.ml, W4 checker fixes 2)" ] () in
  B.reset b;
  B.idle b 2;
  B.cycle ~op:(B.wprog 1 0 0x0500) b;
  B.idle b 3;
  B.to_stim b

let batch2 : P.batch =
  { P.batch = "fake2";
    preds = [ { P.id = "CLS-003"; cases = P.Single; make = (fun () v -> if v.P.op <> None then P.one else []) } ];
    stims = [ ("s2", lazy (s2 ())) ];
    expects = [ { P.stim = "s2"; bin = "CLS-003"; label = "-"; want = P.Rows [ 5 ] } ];
    plants = [ { P.plant = "cls003-every-row"; target = "CLS-003"; wrong = (fun () _ -> P.one) } ] }

(* META-001 of the fake batch replaced by [f] *)
let fb_meta f = { Fake_batch.batch with P.preds = List.map (fun (p : P.pred) -> if p.P.id = "META-001" then { p with P.make = f } else p) Fake_batch.batch.P.preds }
let meta_want w (b : P.batch) = { b with P.expects = List.map (fun (e : P.expect) -> if e.P.bin = "META-001" then { e with P.want = w } else e) b.P.expects }

let chk2_tests () =
  let pc batches =
    let acc = ref [] in
    let r = L.Predcheck.run ~bins:"model/bins.tsv" ~model:"m1" ~line:(fun l -> acc := l :: !acc) batches in
    (r, List.rev !acc)
  in
  let last l = match List.rev l with x :: _ -> x | [] -> "<no line>" in
  let fails name batches pred_line =
    test name (fun () ->
        let r, ls = pc batches in
        req (r = false && last ls = "PRED-CHECK RESULT FAIL" && List.exists pred_line ls) "returned %b, last %S; %s" r (last ls)
          (String.concat " | " (List.filter (fun l -> starts "PRED-CHECK PROBLEM" l || starts "PRED-CHECK PLANT" l) ls)))
  in
  let fb = Fake_batch.batch in
  (* D1: the RESULT ERROR of a raising predicate names the bin (H.8.3, spelled exactly) *)
  let raising = pred_with "CLS-002" (fun () v -> if v.P.row = 10 then failwith "boom-chk2" else []) in
  test "chk2.raise_names_bin" (fun () ->
      let s, path = write_run ~preds:raising (Lazy.force small) in
      let want = "RESULT ERROR: row 10: hook coverage raised Failure(\"CLS-002: predicate raised Failure(\\\"boom-chk2\\\")\")" in
      all
        [ req (s.L.Run.result = want && s.L.Run.exit_code = 2) "%s, want %s" s.L.Run.result want;
          req (Sys.file_exists path && hval (parse_cov path) "verdict" = "ERROR") "file %b" (Sys.file_exists path) ]);
  test "chk2.raise_names_bin_model_only" (fun () ->
      let mo = C.model_only ~preds:raising (Lazy.force small) in
      let want = "row 10: CLS-002: predicate raised Failure(\"boom-chk2\")" in
      req (mo.C.error = Some want && mo.C.rows_run = 11) "%s, want %s" (Option.value ~default:"None" mo.C.error) want);
  fails "chk2.raise_names_bin_predcheck"
    [ { fb with P.preds = List.map (fun (p : P.pred) -> if p.P.id = "PIN-001" then { p with P.make = (fun () _ -> failwith "pred-boom-chk2") } else p) fb.P.preds } ]
    (fun l -> starts "PRED-CHECK PROBLEM fake " l && contains l "PIN-001: predicate raised Failure(\"pred-boom-chk2\")");
  test "chk2.label_message_unchanged" (fun () ->
      let t = Lazy.force small in
      let k = List.hd (op_rows t) in
      let preds = List.map (fun (p : P.pred) -> if p.P.id = "DEC-002" then { p with P.cases = P.Labels [ "T1" ] } else p) Fake_batch.preds in
      let s, _ = write_run ~preds t in
      let want = sp "RESULT ERROR: row %d: hook coverage raised Failure(\"DEC-002: label T0 is not a declared case (list:T1)\")" k in
      req (s.L.Run.result = want) "%s, want %s" s.L.Run.result want);
  (* D5: every expectation of META-001 is Never; a META-001 hit in a batch stimulus fails the batch (P.6 item 2) *)
  fails "chk2.pc_meta_expect_not_never" [ meta_want (P.Rows []) fb ] (fun l -> starts "PRED-CHECK PROBLEM fake " l && contains l "META-001");
  let meta_row9 () (v : P.view) = if v.P.row = 9 then P.one else [] in
  fails "chk2.pc_meta_hit_first" [ meta_want (P.First 9) (fb_meta meta_row9) ] (starts "PRED-CHECK PROBLEM fake META-001 hit in stimulus s1 at rows 9 ");
  fails "chk2.pc_meta_hit_never" [ fb_meta meta_row9 ] (starts "PRED-CHECK PROBLEM fake META-001 hit in stimulus s1 at rows 9 ");
  let meta_core1 () (v : P.view) = match v.P.op with Some o when o.M.typ = 0 && o.M.addr lsr 8 = 1 -> P.one | _ -> [] in
  test "chk2.pc_meta_hit_other_batch_control" (fun () ->
      let r, ls = pc [ fb; batch2 ] in
      req (r && last ls = "PRED-CHECK RESULT PASS") "the two batches without the META-001 hit: returned %b, last %S" r (last ls));
  fails "chk2.pc_meta_hit_other_batch" [ fb_meta meta_core1; batch2 ] (starts "PRED-CHECK PROBLEM fake2 META-001 hit in stimulus s2 at rows 5 ");
  (* O1: KILLED only through an expectation that was OK in the green run (P.6 item 4) *)
  let o1 =
    { fb with
      P.expects = List.map (fun (e : P.expect) -> if e.P.bin = "DEC-002" && e.P.label = "T3" then { e with P.want = P.First 5 } else e) fb.P.expects;
      plants =
        fb.P.plants
        @ [ { P.plant = "cls002-identical"; target = "CLS-002"; wrong = (fun () v -> if P.value_before v "CYCLE" = Some 10 then P.one else []) } ] }
  in
  test "chk2.pc_o1_identical_plant_survives" (fun () ->
      let r, ls = pc [ o1 ] in
      let pl = List.filter (starts "PRED-CHECK PLANT fake cls002-identical ") ls in
      all
        [ req (List.exists (fun l -> starts "PRED-CHECK EXPECT fake s1 DEC-002/T3 want=first=5 " l && ends " WRONG" l) ls) "DEC-002/T3 is not WRONG in the green run";
          req (List.exists (starts "PRED-CHECK PLANT fake cls002-identical target=CLS-002 SURVIVED") pl) "%s" (String.concat " | " pl);
          req (r = false && last ls = "PRED-CHECK RESULT FAIL") "returned %b, last %S" r (last ls) ]);
  test "chk2.pc_o1_green_ok_still_kills" (fun () ->
      let _, ls = pc [ o1 ] in
      let pl = List.filter (starts "PRED-CHECK PLANT fake cls001-before-for-after ") ls in
      req (pl = [ "PRED-CHECK PLANT fake cls001-before-for-after target=CLS-001 KILLED (s1 CLS-001/- want=first=12 got=first=13)" ]) "%s"
        (String.concat " | " pl));
  (* ruling 38: the view's dout_preset (H.8.2) *)
  let seen = ref [] in
  let recording = pred_with "CLS-001" (fun () v -> seen := v.P.dout_preset :: !seen; []) in
  let all_are d n = List.length !seen = n && List.for_all (( = ) d) !seen in
  test "chk2.view_preset_lockstep" (fun () ->
      let t = Lazy.force small in
      let n = Array.length t.St.rows in
      seen := [];
      let r1, _ = write_run ~preds:recording { t with St.dout_preset = Some 0x0500 } in
      let a = all_are (Some 0x0500) n in
      seen := [];
      let r2, _ = write_run ~preds:recording t in
      let b = all_are None n in
      req (r1.L.Run.exit_code = 0 && r2.L.Run.exit_code = 0 && a && b) "preset run %s (%b), plain run %s (%b)" r1.L.Run.result a r2.L.Run.result b);
  test "chk2.view_preset_model_only" (fun () ->
      let t = Lazy.force small in
      let n = Array.length t.St.rows in
      seen := [];
      let m1 = C.model_only ~preds:recording { t with St.dout_preset = Some 0xC701 } in
      let a = all_are (Some 0xC701) n in
      seen := [];
      let m2 = C.model_only ~preds:recording t in
      let b = all_are None n in
      req (m1.C.error = None && m2.C.error = None && a && b) "preset %b, plain %b" a b)


(* ------------------------------------------------------------------ subcommands for run-cov-tests.sh *)

let kind_of_id = function
  | "META-001" -> "UNREACH" | "BEG-062" | "DIAG-001" -> "DIAG" | "FIFO-014" -> "VARIANT" | _ -> "SIM"

(* what the closure report must show for a passing --rtl model lockstep run of [t] whose rows are all compared:
   every hit is cmp, and a cmp hit of a lockstep run counts for SIM, VARIANT and DIAG; META-001 never hits *)
let cmd_expect path =
  let t = St.read path in
  let rows = model_rows t in
  let hs = ref_hits Fake_batch.preds rows (fun _ -> Some "cmp") in
  List.iter
    (fun (p : P.pred) ->
       let mine = List.filter (fun (i, _, _, _, _) -> i = p.P.id) hs in
       let labels = List.sort_uniq compare (List.map (fun (_, l, _, _, _) -> l) mine) in
       let counted = List.fold_left (fun a (_, _, _, c, _) -> a + c) 0 mine in
       let first = List.fold_left (fun a (_, _, _, _, f) -> min a f) max_int mine in
       let d = declared p.P.cases in
       let status = if List.length labels = d && p.P.id <> "META-001" then "CLOSED" else "OPEN" in
       Printf.printf "EXPECT-BIN %s %s %s %d/%d %d %s\n" p.P.id (kind_of_id p.P.id) status (List.length labels) d counted
         (if mine = [] then "-" else string_of_int first))
    Fake_batch.preds

(* W6-47 (b), W6-C3 round 2 (2026-12-02): the lockstep files of "write fail" and "write herr" state an RTL design.
   tools/coverage/README.md C.16 (round 1, review section 3 1): a lockstep file of design model-adapter is never a
   passing V2 run, so closure-herr (wants the fake-herr run passing) and closure-failing-run-not-counted (wants the
   reasons exactly verdict=FAIL,mismatches=1) followed the old contract. Measured: docs/plans/w6-c3/raw/local/
   cov-fixture-design-20261202T123517Z.txt (the same header with design model-adapter: UNCOUNTED failing:verdict=FAIL,
   mismatches=1,design=model-adapter; with design hw@cov-tests: failing:verdict=FAIL,mismatches=1). The hook output
   does not depend on the side, so the in-process model run stands in for the RTL side; the wants are unchanged. *)
let v2_design = "hw@cov-tests"

let cmd_write kind stim_path out =
  let fin ok what = Printf.printf "WRITE %s %s\n" kind what; exit (if ok && Sys.file_exists out then 0 else 1) in
  match kind with
  | "fail" ->
    let t = St.read stim_path in
    let k = Array.length t.St.rows / 2 in
    let s, _ = write_run ~faults:[ sp "flip:core0_y:0@%d" k ] ~header:{ (hdr ~run:"fake-fail" ()) with C.test = "fake-fail"; design = v2_design } ~path:out t in
    fin (s.L.Run.verdict = L.Cover.Mismatch) s.L.Run.result
  | "herr" ->
    let t, _ = hosterr ~reset:true in
    let s, _ = write_run ~header:{ (hdr ~run:"fake-herr" ()) with C.test = "fake-herr"; design = v2_design } ~path:out t in
    fin (s.L.Run.verdict = L.Cover.Model_only) s.L.Run.result
  | "mo" ->
    let t = St.read stim_path in
    let mo = C.model_only ~preds:Fake_batch.preds ~out:(out, { (hdr ~run:"fake-mo" ()) with C.test = "fake-mo" }) t in
    fin (mo.C.error = None) (sp "model-only rows_run=%d" mo.C.rows_run)
  | "meta" ->
    let t = St.read stim_path in
    let preds = pred_with "META-001" (fun () v -> if v.P.row = 0 then P.one else []) in
    let s, _ = write_run ~preds ~header:{ (hdr ~run:"fake-meta" ()) with C.test = "fake-meta" } ~path:out t in
    fin (s.L.Run.verdict = L.Cover.Pass) s.L.Run.result
  | _ -> print_endline "WRITE ERROR: kind must be fail, herr, mo or meta"; exit 2

let () =
  match List.tl (Array.to_list Sys.argv) with
  | [ "unit"; dir ] ->
    scratch := dir;
    pred_tests ();
    check_tests ();
    file_tests ();
    verdict_tests ();
    error_tests ();
    cli_tests ();
    mo_tests ();
    predcheck_tests ();
    chk2_tests ();
    Printf.printf "COV-UNIT SUMMARY ok=%d wrong=%d\n" !ok_n !wrong_n;
    exit (if !wrong_n = 0 && !ok_n > 0 then 0 else 1)
  | [ "expect"; stim ] -> cmd_expect stim
  | [ "write"; kind; stim; out ] -> scratch := Filename.dirname out; cmd_write kind stim out
  | _ ->
    prerr_endline "usage: test_cov.exe unit SCRATCH | expect STIM | write fail|herr|mo|meta STIM OUT";
    exit 2
