(* test/lockstep/pred/predset.ml: part pred of the official V2 run set (role 乙, 2026-11-22; main-session ruling 69,
   docs/plans/w4-runset/README.md 8.3, written before this file). It writes role 己's batch-check stimuli (the stims of
   every batch of Covpred.batches, unchanged) as lockstep stimulus files with a manifest. Which of them form the part
   is docs/plans/w4-runset/pred-select.txt (the model-first selection of README 8.3), not this program's choice.

   usage (from the root of the tree; OCaml runs only on the build machine):
     predset.exe gen OUTDIR  OUTDIR/<batch>-<name>.stim for every stimulus of every batch, in batch order, and
                             OUTDIR/sets.txt with one line per accepted stimulus:
                               set name cores kind seed rows md5 [dup-of=<set>-<name>]
                             (set = the batch name, kind pred, seed -, cores 3 if an OP of type 0, 1, 2, 3, 4 or 6
                             addresses unit 1 or 2 (addr lsr 8), else 1; md5 of the written file; dup-of names the first
                             earlier stimulus with the same file bytes). Each file is read back with Lockstep.Stim.read
                             and must give the same rows, period, build and dout_preset; a stimulus that cannot be
                             forced, written or read back is "PSET STIM <set> <name> REJECTED <why>" (its file removed,
                             no sets line). Per accepted stimulus "PSET STIM <set> <name> cores=<c> rows=<r> md5=<m>
                             [dup-of=..]"; last line "PGEN OK <n> stimuli <a> accepted <r> rejected <d> duplicates"
                             (exit 0) or "PGEN ERROR: <why>" (exit 2)
     predset.exe bad         the read-back check's red test on the first stimulus of the first batch: a file with one
                             row line more than its rows line, a row with V = 0x2000 (above 1FFF), and a read-back
                             compared with a value whose row 0 V differs must each be caught; "PBAD <case> CAUGHT: <why>"
                             or "PBAD <case> WRONG: ..."; last line "PBAD OK 3 planted cases fail" (exit 0) or
                             "PBAD WRONG <k> of 3" (exit 1) *)
open Modelrun_model
module S = Lockstep.Stim
module P = Lockstep.Pred

let sp = Printf.sprintf

(* README 8.3: the cores column *)
let cores (t : S.t) =
  let far (r : S.row) =
    match r.S.op with
    | Some (o : Model.op) -> List.mem o.Model.typ [ 0; 1; 2; 3; 4; 6 ] && (let u = o.Model.addr lsr 8 in u = 1 || u = 2)
    | None -> false
  in
  if Array.exists far t.S.rows then 3 else 1

(* the read-back: the file at [f] parsed by the harness gives [t]'s rows, period, build and dout_preset *)
let check_file f (t : S.t) =
  match S.read f with
  | exception S.Bad m -> Error ("read back refused: " ^ m)
  | exception e -> Error ("read back: " ^ Printexc.to_string e)
  | b ->
    if b.S.rows = t.S.rows && b.S.period = t.S.period && b.S.build = t.S.build && b.S.dout_preset = t.S.dout_preset then Ok ()
    else Error "read back: rows, period, build or dout_preset differ from the stimulus"

let all () = List.concat_map (fun (b : P.batch) -> List.map (fun (n, st) -> (b.P.batch, n, st)) b.P.stims) Covpred.batches

let cmd_gen dir =
  (try Sys.mkdir dir 0o755 with Sys_error _ -> ());
  let xs = all () in
  let seen = Hashtbl.create 64 in
  let lines = ref [] and nacc = ref 0 and nrej = ref 0 and ndup = ref 0 in
  List.iter
    (fun (bn, n, st) ->
       let f = Filename.concat dir (sp "%s-%s.stim" bn n) in
       let r =
         match Lazy.force st with
         | exception e -> Error ("stimulus: " ^ Printexc.to_string e)
         | t -> (
             match S.write f t with
             | exception e -> Error ("write: " ^ Printexc.to_string e)
             | () -> (match check_file f t with Ok () -> Ok t | Error m -> Error m))
       in
       match r with
       | Error m ->
         incr nrej;
         (try Sys.remove f with Sys_error _ -> ());
         print_endline (sp "PSET STIM %s %s REJECTED %s" bn n m)
       | Ok t ->
         incr nacc;
         let md5 = Digest.to_hex (Digest.file f) in
         let dup =
           match Hashtbl.find_opt seen md5 with
           | Some x -> incr ndup; sp " dup-of=%s" x
           | None -> Hashtbl.add seen md5 (bn ^ "-" ^ n); ""
         in
         let c = cores t and rows = Array.length t.S.rows in
         print_endline (sp "PSET STIM %s %s cores=%d rows=%d md5=%s%s" bn n c rows md5 dup);
         lines := sp "%s %s %d pred - %d %s%s" bn n c rows md5 dup :: !lines)
    xs;
  Out_channel.with_open_bin (Filename.concat dir "sets.txt") (fun oc ->
      output_string oc "# predset.exe gen: set name cores kind seed rows md5 [dup-of] (docs/plans/w4-runset/README.md 8.3)\n";
      List.iter (fun l -> output_string oc (l ^ "\n")) (List.rev !lines));
  print_endline (sp "PGEN OK %d stimuli %d accepted %d rejected %d duplicates" (List.length xs) !nacc !nrej !ndup);
  exit 0

let cmd_bad () =
  let t =
    match all () with
    | (_, _, st) :: _ -> Lazy.force st
    | [] -> failwith "no batch stimulus"
  in
  let f = Filename.temp_file "predset-bad" ".stim" in
  let set_v0 v (x : S.t) = { x with S.rows = Array.mapi (fun k (r : S.row) -> if k = 0 then { r with S.v = v } else r) x.S.rows } in
  let cases =
    [ ("row-too-many",
       (fun () ->
          Out_channel.with_open_bin f (fun oc ->
              output_string oc (S.to_string t);
              output_string oc (sp "%d 0 0000 -\n" (Array.length t.S.rows)));
          check_file f t));
      ("v-above-1fff",
       (fun () ->
          let t' = set_v0 0x2000 t in
          S.write f t';
          check_file f t'));
      ("readback-differs",
       (fun () ->
          S.write f t;
          check_file f (set_v0 (t.S.rows.(0).S.v lxor 1) t))) ]
  in
  let wrong = ref 0 in
  List.iter
    (fun (name, run) ->
       match run () with
       | Error m -> print_endline (sp "PBAD %s CAUGHT: %s" name m)
       | Ok () -> incr wrong; print_endline (sp "PBAD %s WRONG: the read-back check passed" name)
       | exception e -> incr wrong; print_endline (sp "PBAD %s WRONG: %s" name (Printexc.to_string e)))
    cases;
  (try Sys.remove f with Sys_error _ -> ());
  if !wrong = 0 then (print_endline (sp "PBAD OK %d planted cases fail" (List.length cases)); exit 0)
  else (print_endline (sp "PBAD WRONG %d of %d" !wrong (List.length cases)); exit 1)

let () =
  match List.tl (Array.to_list Sys.argv) with
  | [ "gen"; dir ] -> (try cmd_gen dir with Stdlib.Exit -> exit 0 | e -> print_endline ("PGEN ERROR: " ^ Printexc.to_string e); exit 2)
  | [ "bad" ] -> (try cmd_bad () with Stdlib.Exit -> exit 0 | e -> print_endline ("PBAD ERROR: " ^ Printexc.to_string e); exit 2)
  | _ -> print_endline "usage: predset.exe gen OUTDIR | bad"; exit 2
