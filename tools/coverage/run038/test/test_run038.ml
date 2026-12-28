(* test_run038.exe: tests of the RUN-038 two-run check (role 乙, 2026-11-21; contract tools/coverage/pred/README.md
   P.7.4), written before the implementation against pair.mli. One "PASS <name>" / "FAIL <name> <why>" line per test,
   then "RUN038-TESTS SUMMARY pass=<p> fail=<f>"; exit 1 on any failure. Every loop is bounded by a finite stimulus. *)
open Lockstep_run038
open Modelrun_model
module S = Lockstep.Stim

let sp = Printf.sprintf
let npass = ref 0
let nfail = ref 0

let test name f =
  let r = try f () with e -> Error ("exception " ^ Printexc.to_string e) in
  match r with
  | Ok () -> incr npass; Printf.printf "PASS %s\n%!" name
  | Error why -> incr nfail; Printf.printf "FAIL %s %s\n%!" name why

let ( let* ) r f = match r with Ok x -> f x | Error e -> Error e
let req c msg = if c then Ok () else Error msg

(* a fresh directory for the test's files (the container is thrown away after the run) *)
let dir =
  let d = Filename.concat (Filename.get_temp_dir_name ()) "run038-test" in
  if not (Sys.file_exists d) then Sys.mkdir d 0o755;
  d

let model = "419519a"
let n_rows = 1200

(* a passing lockstep coverage file for [stim_path] (C.3 header), with the given deviations *)
let write_cov ?(mismatches = 0) ?compared ?(m = model) ?(md5_ok = true) ?(verdict = "PASS") ~run stim_path =
  let st = S.read stim_path in
  let n = Array.length st.S.rows in
  let md5 = if md5_ok then Digest.to_hex (Digest.file stim_path) else String.make 32 '0' in
  let path = Filename.concat dir (run ^ ".cov") in
  let oc = open_out_bin path in
  List.iter
    (fun l -> output_string oc (String.concat "\t" l ^ "\n"))
    [ [ "protoemu-coverage 1" ]; [ "run"; run ]; [ "test"; run ]; [ "seed"; "-" ]; [ "source"; "lockstep" ];
      [ "model"; m ]; [ "design"; "hw@test" ]; [ "stimulus"; sp "%s@md5:%s" stim_path md5 ];
      [ "cycles"; string_of_int n ]; [ "compared"; string_of_int (match compared with Some c -> c | None -> n) ];
      [ "mismatches"; string_of_int mismatches ]; [ "verdict"; verdict ]; [ "declare"; "META-001"; "none" ];
      [ "end"; "1"; "0" ] ];
  close_out oc;
  path

let write_stim name st =
  let p = Filename.concat dir (name ^ ".stim") in
  S.write p st;
  p

let run_of ?mismatches ?compared ?m ?md5_ok ~run st =
  let sp_ = write_stim run st in
  let cp = write_cov ?mismatches ?compared ?m ?md5_ok ~run sp_ in
  Pair.load ~stim:sp_ ~cov:cp

let stim_a = lazy (Pair.gen ~ops_seed:1 ~v_seed:1 ~rows:n_rows)
let stim_b = lazy (Pair.gen ~ops_seed:1 ~v_seed:2 ~rows:n_rows)

let premise_no (r : Pair.report) name =
  List.exists (fun (n, ok, _) -> n = name && not ok) r.Pair.premises

let show (r : Pair.report) =
  sp "%s; premises %s" (Pair.outcome_to_string r.Pair.outcome)
    (String.concat "," (List.map (fun (n, ok, _) -> sp "%s=%s" n (if ok then "OK" else "NO")) r.Pair.premises))

let is_hit (r : Pair.report) = r.Pair.outcome = Pair.Hit
let is_miss (r : Pair.report) = match r.Pair.outcome with Pair.Miss _ -> true | _ -> false
let is_err (r : Pair.report) = match r.Pair.outcome with Pair.Err _ -> true | _ -> false

let pair ?plant ?(ra = "a") ?(rb = "b") ?(sa = stim_a) ?(sb = stim_b) ?(ka = fun ~run st -> run_of ~run st)
    ?(kb = fun ~run st -> run_of ~run st) () =
  let* a = ka ~run:ra (Lazy.force sa) in
  let* b = kb ~run:rb (Lazy.force sb) in
  Ok (Pair.decide ?plant ~model a b)

(* the counter-c row of a generated stimulus: row c + 3 (one L row, two 1 rows) *)
let with_row (st : S.t) k f = { st with S.rows = Array.mapi (fun i r -> if i = k then f r else r) st.S.rows }

let first_op_row (st : S.t) =
  let rec go i = if i >= Array.length st.S.rows then None else if st.S.rows.(i).S.op <> None then Some i else go (i + 1) in
  go 0

let () =
  test "gen-deterministic" (fun () ->
      let a = Lazy.force stim_a and b = Lazy.force stim_b in
      let a' = Pair.gen ~ops_seed:1 ~v_seed:1 ~rows:n_rows in
      let* () = req (S.to_string a = S.to_string a') "gen not deterministic" in
      let* () = req (Array.length a.S.rows = n_rows + 3 && Array.length b.S.rows = n_rows + 3) "row count" in
      let ops x = Array.map (fun r -> (r.S.rst, r.S.op)) x.S.rows in
      let* () = req (ops a = ops b) "the OP and R columns depend on the V seed" in
      let nops = Array.fold_left (fun k r -> if r.S.op <> None then k + 1 else k) 0 a.S.rows in
      let* () = req (nops >= 20) (sp "%d OPs" nops) in
      req (Array.exists2 (fun x y -> x.S.v <> y.S.v) a.S.rows b.S.rows) "the V streams of seeds 1 and 2 are equal");

  test "good-pair-hit" (fun () ->
      let* r = pair () in
      let* () = req (is_hit r) (show r) in
      let* () = req (List.length r.Pair.premises = 5 && List.for_all (fun (_, ok, _) -> ok) r.Pair.premises) (show r) in
      let* () = req (r.Pair.v_rows_differ > 0 && r.Pair.items_compared > 0) (sp "v_rows_differ %d items %d" r.Pair.v_rows_differ r.Pair.items_compared) in
      req (r.Pair.exempt_differ > 0) "exempt_differ 0: the V streams never reach the exempt registers (vacuous pair)");

  test "pair-file" (fun () ->
      let* a = run_of ~run:"a" (Lazy.force stim_a) in
      let* b = run_of ~run:"b" (Lazy.force stim_b) in
      let t = Pair.pair_file a b in
      let lines = String.split_on_char '\n' t in
      let n = n_rows + 3 in
      let has l = List.mem (String.concat "\t" l) lines in
      let want =
        [ [ "protoemu-coverage 1" ]; [ "run"; "run038.a.b" ]; [ "test"; "run038-pair" ]; [ "seed"; "-" ];
          [ "source"; "lockstep" ]; [ "model"; model ]; [ "design"; "hw@test" ]; [ "cycles"; string_of_int n ];
          [ "compared"; string_of_int n ]; [ "mismatches"; "0" ]; [ "verdict"; "PASS" ];
          [ "declare"; "META-001"; "none" ]; [ "declare"; "RUN-038"; "none" ];
          [ "hit"; "RUN-038"; "-"; "cmp"; "1"; string_of_int (n - 1) ]; [ "end"; "2"; "1" ];
          [ "build"; "FIFO_DEPTH"; "8" ]; [ "build"; "REC_DEPTH_LOG2"; "9" ];
          [ "stimulus"; a.Pair.cov.Pair.stimulus ^ "+" ^ b.Pair.cov.Pair.stimulus ] ]
      in
      let miss = List.filter (fun l -> not (has l)) want in
      let* () = req (miss = []) (sp "missing lines: %s" (String.concat " | " (List.map (String.concat " ") miss))) in
      let nb = List.length (List.filter (fun l -> String.length l > 6 && String.sub l 0 6 = "build\t") lines) in
      let* () = req (nb = 7) (sp "%d build lines" nb) in
      req (String.length t > 0 && t.[String.length t - 1] = '\n' && List.nth lines (List.length lines - 2) = "end\t2\t1")
        "end is not the last line, or no final LF");

  test "plant-nonexempt-fail" (fun () ->
      let* r = pair ~plant:{ Pair.item = "core1.X"; row = 500 } () in
      let* () = req (match r.Pair.outcome with Pair.Fail _ -> true | _ -> false) (show r) in
      match r.Pair.diffs with
      | (500, "core1.X", _, _) :: _ -> Ok ()
      | (k, i, _, _) :: _ -> Error (sp "first difference row %d item %s" k i)
      | [] -> Error "no difference listed");

  test "plant-exempt-hit" (fun () ->
      let* r = pair ~plant:{ Pair.item = "VIS_PREV"; row = 500 } () in
      req (is_hit r) (show r));

  test "bad-same-v" (fun () ->
      let* r = pair ~sb:stim_a () in
      req (is_miss r && premise_no r "v-differ") (show r));

  test "bad-ops-differ" (fun () ->
      let sb =
        lazy
          (let st = Lazy.force stim_b in
           match first_op_row st with
           | Some k -> with_row st k (fun r -> { r with S.op = Option.map (fun (o : Model.op) -> { o with Model.data = o.Model.data lxor 1 }) r.S.op })
           | None -> failwith "no OP")
      in
      let* r = pair ~sb () in
      req (is_miss r && premise_no r "same-ops") (show r));

  test "bad-start" (fun () ->
      (* a START of core 1 (CTRL 0x101) in the same row of both, after the scrub *)
      let start st = with_row st 800 (fun r -> { r with S.op = Some { Model.typ = 2; addr = 0x101; data = 0 } }) in
      let sa = lazy (start (Lazy.force stim_a)) and sb = lazy (start (Lazy.force stim_b)) in
      let* r = pair ~sa ~sb () in
      req (is_miss r && premise_no r "halted") (show r));

  test "bad-mismatch" (fun () ->
      let* r = pair ~kb:(fun ~run st -> run_of ~mismatches:1 ~run st) () in
      req (is_miss r && premise_no r "passing") (show r));

  test "bad-compared" (fun () ->
      let* r = pair ~kb:(fun ~run st -> run_of ~compared:(n_rows + 2) ~run st) () in
      req (is_miss r && premise_no r "passing") (show r));

  test "bad-md5" (fun () ->
      (* the same stimulus loads with the right MD5 and is refused with a wrong one *)
      let* _ = run_of ~run:"b" (Lazy.force stim_b) in
      match run_of ~md5_ok:false ~run:"b" (Lazy.force stim_b) with
      | Error _ -> Ok ()
      | Ok _ -> Error "a coverage file with the wrong MD5 loaded");

  test "bad-model" (fun () ->
      let* r = pair ~kb:(fun ~run st -> run_of ~m:"0000000" ~run st) () in
      req (is_err r) (show r));

  test "bad-shorter" (fun () ->
      let sb = lazy (let st = Lazy.force stim_b in { st with S.rows = Array.sub st.S.rows 0 (Array.length st.S.rows - 1) }) in
      let* r = pair ~sb () in
      req (is_miss r && premise_no r "same-ops") (show r));

  test "bad-same-run-id" (fun () ->
      let* a = run_of ~run:"a" (Lazy.force stim_a) in
      let* b = run_of ~run:"a2" (Lazy.force stim_b) in
      let b = { b with Pair.cov = { b.Pair.cov with Pair.run = "a" } } in
      let r = Pair.decide ~model a b in
      req (is_err r) (show r));

  (* R78 (W4-J fix round, 2026-11-22, written before the fix; P.7.2 amended): a FIFO entry core<n>.TXF.<k> is an export
     name (MAPPING.md section 2). The first row of stimulus b after whose step some core's TX FIFO holds an entry
     (the generator's PUSH OPs; the cores are halted, so it stays); the search is bounded by the stimulus. *)
  let first_entry_row (st : S.t) =
    let s = Model.create ~build:st.S.build () in
    let res = ref None and k = ref 0 in
    while !res = None && !k < Array.length st.S.rows do
      let r = st.S.rows.(!k) in
      ignore (Model.step s ~rst:(r.S.rst <> S.Run) ~v:r.S.v ?op:r.S.op ());
      let ex = Model.export s in
      List.iter (fun n -> let i = sp "core%d.TXF.0" n in if !res = None && List.mem_assoc i ex then res := Some (!k, i)) [ 0; 1; 2 ];
      incr k
    done;
    !res
  in
  let contains s sub =
    let n = String.length s and m = String.length sub in
    let rec go i = i + m <= n && (String.sub s i m = sub || go (i + 1)) in
    go 0
  in
  test "plant-fifo-entry-fail" (fun () ->
      match first_entry_row (Lazy.force stim_b) with
      | None -> Error "no row of stimulus b holds a TX FIFO entry (the test needs one)"
      | Some (k, item) -> (
          let* r = pair ~plant:{ Pair.item; row = k } () in
          let* () = req (match r.Pair.outcome with Pair.Fail _ -> true | _ -> false) (sp "plant %s@%d: %s" item k (show r)) in
          match r.Pair.diffs with
          | (k', i, _, _) :: _ when k' = k && i = item -> Ok ()
          | (k', i, _, _) :: _ -> Error (sp "first difference row %d item %s, want row %d item %s" k' i k item)
          | [] -> Error "no difference listed"));

  test "plant-fifo-entry-absent-error" (fun () ->
      (* row 0 is the L row: no FIFO holds an entry, so the plant cannot act *)
      let* r = pair ~plant:{ Pair.item = "core0.TXF.0"; row = 0 } () in
      match r.Pair.outcome with
      | Pair.Err m when contains m "core0.TXF.0" && contains m "is not in B's export at row 0" -> Ok ()
      | _ -> Error (show r));

  Printf.printf "RUN038-TESTS SUMMARY pass=%d fail=%d\n%!" !npass !nfail;
  exit (if !nfail = 0 then 0 else 1)
