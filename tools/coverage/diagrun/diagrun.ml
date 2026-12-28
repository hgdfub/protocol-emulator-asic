(* tools/coverage/diagrun/diagrun.ml (W6-C3 round 2, role 乙, 2026-12-02): diagrun.exe, the K2 model-only DIAG runner.
   Contract: docs/plans/w6-c3/README.md section 3 and the CLI in tools/coverage/diagrun/run-diagrun-tests.sh (written
   first). For every stimulus of the list: Lockstep.Covfile.model_only (tools/lockstep/README.md H.8.4) with every
   registered predicate and the predicate sha256 of the build (tools/coverage/README.md C.3 pred), the coverage file
   OUTDIR/<run>.cov, and the raw output OUTDIR/<run>.out that an official report binds (C.16 model-only row). Every
   refusal comes before the first run and writes nothing. *)

module L = Lockstep
module C = Lockstep.Covfile

let sp = Printf.sprintf
let refuse m = print_endline ("DIAGRUN ERROR: " ^ m); exit 2
let usage () = refuse "usage: diagrun.exe STIMLIST OUTDIR --cov-model COMMIT"
let printable s = String.map (fun ch -> if ch >= ' ' && ch <= '~' then ch else '?') s

let words l =
  List.filter (fun w -> w <> "") (String.split_on_char ' ' (String.map (fun ch -> if ch = '\t' || ch = '\r' then ' ' else ch) l))

let () =
  let list, outdir, model =
    match Array.to_list Sys.argv with
    | [ _; l; o; "--cov-model"; m ] | [ _; "--cov-model"; m; l; o ] | [ _; l; "--cov-model"; m; o ] -> (l, o, m)
    | _ -> usage ()
  in
  let preds = match Lockstep_covsel.preds with Some p -> p | None -> refuse "this diagrun.exe was built without tools/coverage/pred" in
  if not (Sys.file_exists outdir && Sys.is_directory outdir) then refuse (sp "OUTDIR %s is not a directory" outdir);
  let text = try In_channel.with_open_bin list In_channel.input_all with Sys_error m -> refuse (sp "STIMLIST %s: %s" list m) in
  let seen = Hashtbl.create 16 in
  let entries =
    List.concat
      (List.mapi
         (fun i l ->
            let n = i + 1 in
            let t = String.trim l in
            if t = "" || t.[0] = '#' then []
            else
              match words t with
              | [ run; path ] ->
                let stim =
                  try L.Stim.read path with
                  | Sys_error _ -> refuse (sp "%s:%d: stimulus %s cannot be read" list n path)
                  | L.Stim.Bad m -> refuse (sp "%s:%d: stimulus %s: %s" list n path m)
                in
                let md5 = Digest.to_hex (Digest.file path) in
                let header = { C.run; test = run; seed = "-"; model; design = "-"; stimulus = Some (sp "%s@md5:%s" path md5) } in
                (match C.check_header ~lockstep:false header with Some m -> refuse (sp "%s:%d: %s" list n m) | None -> ());
                if Hashtbl.mem seen run then refuse (sp "%s:%d: run id %s given twice" list n run);
                Hashtbl.add seen run ();
                [ (run, path, md5, stim, header) ]
              | _ -> refuse (sp "%s:%d: want <run id> <stimulus path>" list n))
         (String.split_on_char '\n' text))
  in
  List.iter
    (fun (run, _, _, _, _) ->
       let c = Filename.concat outdir (run ^ ".cov") and o = Filename.concat outdir (run ^ ".out") in
       if Sys.file_exists c then refuse (sp "%s exists; a coverage file is never overwritten" c);
       if Sys.file_exists o then refuse (sp "%s exists; a raw output is never overwritten" o))
    entries;
  (match C.check_preds preds with [] -> () | p :: _ -> refuse ("predicates: " ^ p));
  if entries = [] then refuse (sp "%s has no stimulus" list);
  let npass = ref 0 and nerr = ref 0 in
  List.iter
    (fun (run, path, md5, (stim : L.Stim.t), header) ->
       let cov = Filename.concat outdir (run ^ ".cov") and out = Filename.concat outdir (run ^ ".out") in
       let rows = Array.length stim.L.Stim.rows in
       let mo = C.model_only ~pred_shas:Lockstep_covsel.pred_shas ~preds ~out:(cov, header) stim in
       let res =
         match mo.C.error with
         | None -> incr npass; sp "RESULT PASS (%d rows)" mo.C.rows_run
         | Some why -> incr nerr; "RESULT ERROR: " ^ printable why
       in
       let head = sp "MODEL-ONLY-RUN run=%s stim=%s md5=%s build=%s rows=%d" run path md5 (String.map (fun ch -> if ch = ' ' then ',' else ch) (L.Stim.build_to_string stim.L.Stim.build)) rows in
       let tmp = out ^ ".tmp" in
       Out_channel.with_open_bin tmp (fun oc -> Out_channel.output_string oc (head ^ "\n" ^ res ^ "\n"));
       Sys.rename tmp out;
       print_endline (sp "DIAGRUN RUN %s | %s" run res))
    entries;
  print_endline (sp "DIAGRUN SUMMARY runs=%d pass=%d error=%d" (List.length entries) !npass !nerr);
  exit (if !nerr = 0 then 0 else 1)
