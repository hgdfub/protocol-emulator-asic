(* run038.exe: command line of the RUN-038 two-run check (role 乙, 2026-11-21; contract tools/coverage/pred/README.md
   P.7.1, P.7.3).

     run038.exe pair STIM_A COV_A STIM_B COV_B --model COMMIT --out FILE [--plant ITEM@ROW]
     run038.exe gen --ops-seed S --v-seed T [--rows N] OUT

   pair: exit 0 HIT (FILE written unless --plant), 1 MISS, 3 FAIL, 2 ERROR or usage. gen: exit 0, 2 on errors. *)
open Lockstep_run038

let pr s = print_string s; print_char '\n'; flush stdout
let sp = Printf.sprintf

let result_exit kind reason code =
  pr (sp "RUN038 RESULT %s %s" kind reason);
  exit code

let usage () =
  prerr_endline
    "usage: run038.exe pair STIM_A COV_A STIM_B COV_B --model COMMIT --out FILE [--plant ITEM@ROW]\n\
    \       run038.exe gen --ops-seed S --v-seed T [--rows N] OUT";
  exit 2

let cmd_pair sa ca sb cb rest =
  let model = ref None and out = ref None and plant = ref None in
  let rec go = function
    | [] -> ()
    | "--model" :: m :: t -> model := Some m; go t
    | "--out" :: f :: t -> out := Some f; go t
    | "--plant" :: p :: t -> (
        match Pair.parse_plant p with Ok x -> plant := Some x; go t | Error e -> result_exit "ERROR" e 2)
    | a :: _ -> result_exit "ERROR" (sp "unknown argument %s" a) 2
  in
  go rest;
  let model = match !model with Some m -> m | None -> result_exit "ERROR" "--model COMMIT is required" 2 in
  let out = match !out with Some f -> f | None -> result_exit "ERROR" "--out FILE is required" 2 in
  if Sys.file_exists out then result_exit "ERROR" (sp "--out %s exists; a coverage file is never overwritten" out) 2;
  let d = Filename.dirname out in
  if not (Sys.file_exists d && Sys.is_directory d) then result_exit "ERROR" (sp "--out %s: directory %s does not exist" out d) 2;
  let load tag stim cov =
    match Pair.load ~stim ~cov with
    | Ok r ->
      let c = r.Pair.cov in
      pr
        (sp "RUN038 INPUT %s run=%s stim=%s md5=%s rows=%d verdict=%s mismatches=%d compared=%d" tag c.Pair.run stim
           r.Pair.md5 (Array.length r.Pair.stim.Lockstep.Stim.rows) c.Pair.verdict c.Pair.mismatches c.Pair.compared);
      r
    | Error e -> result_exit "ERROR" e 2
  in
  let a = load "A" sa ca in
  let b = load "B" sb cb in
  let r = Pair.decide ?plant:!plant ~model a b in
  List.iter (fun (n, ok, d) -> pr (sp "RUN038 PREMISE %s %s %s" n (if ok then "OK" else "NO") d)) r.Pair.premises;
  List.iter (fun (k, i, x, y) -> pr (sp "RUN038 DIFF row=%d item=%s a=%s b=%s" k i x y)) r.Pair.diffs;
  pr
    (sp "RUN038 COUNTS rows=%d v_rows_differ=%d items_compared=%d exempt_differ=%d" r.Pair.rows r.Pair.v_rows_differ
       r.Pair.items_compared r.Pair.exempt_differ);
  match r.Pair.outcome with
  | Pair.Hit ->
    if !plant = None then begin
      let tmp = out ^ ".tmp" in
      let oc = open_out_bin tmp in
      output_string oc (Pair.pair_file a b);
      close_out oc;
      Sys.rename tmp out;
      result_exit "HIT" (sp "pair file %s" out) 0
    end
    else result_exit "HIT" "(plant: no pair file)" 0
  | Pair.Miss m -> result_exit "MISS" m 1
  | Pair.Fail m -> result_exit "FAIL" m 3
  | Pair.Err m -> result_exit "ERROR" m 2

let cmd_gen rest =
  let ops = ref None and vs = ref None and rows = ref 3000 and out = ref None in
  let num s = match int_of_string_opt s with Some n when n >= 0 -> n | _ -> usage () in
  let rec go = function
    | [] -> ()
    | "--ops-seed" :: s :: t -> ops := Some (num s); go t
    | "--v-seed" :: s :: t -> vs := Some (num s); go t
    | "--rows" :: s :: t -> rows := num s; go t
    | f :: t when !out = None && (String.length f = 0 || f.[0] <> '-') -> out := Some f; go t
    | _ -> usage ()
  in
  go rest;
  match !ops, !vs, !out with
  | Some o, Some v, Some f ->
    (match Pair.gen ~ops_seed:o ~v_seed:v ~rows:!rows with
     | st ->
       Lockstep.Stim.write f st;
       let nops = Array.fold_left (fun k r -> if r.Lockstep.Stim.op <> None then k + 1 else k) 0 st.Lockstep.Stim.rows in
       pr (sp "RUN038 GEN OK %s rows=%d ops=%d md5=%s" f (Array.length st.Lockstep.Stim.rows) nops (Digest.to_hex (Digest.file f)));
       exit 0
     | exception e -> pr (sp "RUN038 GEN ERROR %s" (Printexc.to_string e)); exit 2)
  | _ -> usage ()

let () =
  match Array.to_list Sys.argv with
  | _ :: "pair" :: sa :: ca :: sb :: cb :: rest -> cmd_pair sa ca sb cb rest
  | _ :: "gen" :: rest -> cmd_gen rest
  | _ -> usage ()
