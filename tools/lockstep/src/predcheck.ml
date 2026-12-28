(* The batch check of the bin predicates (W4-N hook writer, role 乙, 2026-11-21; contract tools/coverage/pred/README.md
   P.6, plan 定19: a predicate batch is shown red on a model-only run with planted wrong predicates). *)
let sp = Printf.sprintf

let kinds_ok = [ "SIM"; "VARIANT"; "DIAG"; "UNREACH" ]

(* id -> kind of bins.tsv (columns id, area, description, how reached, kind) *)
let read_bins path =
  let text = In_channel.with_open_bin path In_channel.input_all in
  let h = Hashtbl.create 1024 in
  List.iteri
    (fun i line ->
       if i > 0 && line <> "" then
         match String.split_on_char '\t' line with
         | id :: _ :: _ :: _ :: kind :: _ -> Hashtbl.replace h id (String.trim kind)
         | _ -> failwith (sp "line %d has fewer than 5 columns" (i + 1)))
    (String.split_on_char '\n' text);
  h

let stim_name_ok s =
  s <> "" && String.for_all (fun c -> (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || String.contains "._-" c) s

let want_text = function
  | Pred.First k -> sp "first=%d" k
  | Pred.Rows l -> "rows=" ^ String.concat "," (List.map string_of_int l)
  | Pred.Never -> "never"

let rows_text l =
  let n = List.length l in
  let shown = List.filteri (fun i _ -> i < 20) l in
  String.concat "," (List.map string_of_int shown) ^ if n > 20 then sp ",...(%d rows)" n else ""

let got_text want got =
  match want, got with
  | _, [] -> "never"
  | Pred.First _, k :: _ -> sp "first=%d" k
  | Pred.Rows _, l -> "rows=" ^ rows_text l
  | Pred.Never, (k :: _ as l) -> sp "first=%d,rows=%d" k (List.length l)

let meets want got =
  match want, got with
  | Pred.First k, k' :: _ -> k = k'
  | Pred.First _, [] -> false
  | Pred.Rows l, g -> l = g
  | Pred.Never, g -> g = []

let run ?(bins = "model/bins.tsv") ?out ?(model = "-") ~line (batches : Pred.batch list) =
  let problems = ref 0 in
  let problem b m = incr problems; line (sp "PRED-CHECK PROBLEM %s %s" b m) in
  (* 1. bins.tsv *)
  let kinds = try Some (read_bins bins) with Sys_error m | Failure m -> problem "-" (sp "cannot read --bins %s: %s" bins m); None in
  (* 2. the registry *)
  if batches = [] then problem "-" "no batch is registered (Covpred.batches is empty)";
  let owner = Hashtbl.create 64 in
  List.iter
    (fun (b : Pred.batch) ->
       let bn = b.Pred.batch in
       List.iter (fun m -> problem bn m) (Covfile.check_preds ~meta:false b.Pred.preds);
       List.iter
         (fun (p : Pred.pred) ->
            let id = p.Pred.id in
            (match Hashtbl.find_opt owner id with
             | Some b0 when b0 <> bn -> problem "-" (sp "%s is in batches %s and %s (one predicate per bin id)" id b0 bn)
             | Some _ -> ()
             | None -> Hashtbl.add owner id bn);
            match kinds with
            | None -> ()
            | Some k -> (
                match Hashtbl.find_opt k id with
                | None -> problem bn (sp "%s is not in %s" id bins)
                | Some kd when not (List.mem kd kinds_ok) ->
                  problem bn (sp "%s is of kind %s; only SIM, VARIANT, DIAG and UNREACH bins have model-side predicates (P.3 rule 5)" id kd)
                | Some _ -> ()))
         b.Pred.preds;
       let ids = List.map (fun (p : Pred.pred) -> p.Pred.id) b.Pred.preds in
       let names = List.map fst b.Pred.stims in
       List.iteri
         (fun i n ->
            if not (stim_name_ok n) then problem bn (sp "stimulus name '%s' is not [A-Za-z0-9._-]+" n);
            if List.exists (fun (j, m) -> j < i && m = n) (List.mapi (fun j m -> (j, m)) names) then problem bn (sp "stimulus name %s twice" n))
         names;
       if b.Pred.plants = [] then problem bn "no plant (at least one planted wrong predicate per batch, P.5)";
       List.iter
         (fun (pl : Pred.plant) -> if not (List.mem pl.Pred.target ids) then problem bn (sp "plant %s targets %s, not a bin of this batch" pl.Pred.plant pl.Pred.target))
         b.Pred.plants;
       List.iter
         (fun id -> if not (List.exists (fun (e : Pred.expect) -> e.Pred.bin = id) b.Pred.expects) then problem bn (sp "%s has no expectation" id))
         ids;
       List.iter
         (fun (e : Pred.expect) ->
            let what = sp "expectation %s %s/%s" e.Pred.stim e.Pred.bin e.Pred.label in
            if not (List.mem e.Pred.stim names) then problem bn (sp "%s: no stimulus %s in this batch" what e.Pred.stim);
            match List.find_opt (fun (p : Pred.pred) -> p.Pred.id = e.Pred.bin) b.Pred.preds with
            | None -> problem bn (sp "%s: %s is not a bin of this batch" what e.Pred.bin)
            | Some p -> if not (Pred.mem p.Pred.cases e.Pred.label) then problem bn (sp "%s: label %s is not a case of %s" what e.Pred.label e.Pred.bin))
         b.Pred.expects)
    batches;
  (* P.6 item 2 (W4 checker fixes 2, ruling 37, role 丁's D5; P.3 rule 8, P.5): every expectation of META-001 is Never *)
  List.iter
    (fun (b : Pred.batch) ->
       List.iter
         (fun (e : Pred.expect) ->
            if e.Pred.bin = "META-001" && e.Pred.want <> Pred.Never then
              problem b.Pred.batch
                (sp "expectation %s META-001/%s want=%s: every expectation of META-001 must be never (P.3 rule 8, P.6 item 2)" e.Pred.stim
                   e.Pred.label (want_text e.Pred.want)))
         b.Pred.expects)
    batches;
  let all = List.concat_map (fun (b : Pred.batch) -> b.Pred.preds) batches in
  if batches <> [] && not (List.exists (fun (p : Pred.pred) -> p.Pred.id = "META-001") all) then
    problem "-" "no batch registers META-001 (H.8.5; it belongs to the first batch, P.3 rule 8)";
  (* 3. green: the batch's own model-only runs; 4. red: the plants *)
  let n_exp = ref 0 and n_ok = ref 0 and n_wrong = ref 0 and n_plants = ref 0 and killed = ref 0 and survived = ref 0 and errors = ref 0 in
  let runs (b : Pred.batch) preds =
    (* per stimulus: Ok hit_rows, or Error message *)
    List.map
      (fun (name, st) ->
         let r =
           match Lazy.force st with
           | exception e -> Error (sp "stimulus %s: %s" name (Printexc.to_string e))
           | t -> (
               match Covfile.model_only ~meta:false ~preds t with
               | mo -> (match mo.Covfile.error with Some e -> Error (sp "stimulus %s: %s" name e) | None -> Ok mo.Covfile.hit_rows)
               | exception Invalid_argument m -> Error (sp "stimulus %s: %s" name m))
         in
         (name, r))
      b.Pred.stims
  in
  let got rs (e : Pred.expect) = match List.assoc_opt (e.Pred.bin, e.Pred.label) rs with Some l -> l | None -> [] in
  List.iter
    (fun (b : Pred.batch) ->
       let bn = b.Pred.batch in
       let green = runs b b.Pred.preds in
       List.iter (fun (_, r) -> match r with Error m -> problem bn m | Ok _ -> ()) green;
       (* P.6 item 2 (ruling 37, D5): a batch check stimulus that hits META-001 fails the batch. META-001's predicate is
          evaluated on every stimulus of every batch: from the green run if the batch owns it, else alone *)
       let meta_hits =
         if List.exists (fun (p : Pred.pred) -> p.Pred.id = "META-001") b.Pred.preds then
           List.map (fun (name, r) -> (name, Result.map (fun rs -> List.filter (fun ((id, _), _) -> id = "META-001") rs) r)) green
         else
           match List.find_opt (fun (p : Pred.pred) -> p.Pred.id = "META-001") all with
           | None -> []
           | Some meta -> runs b [ meta ]
       in
       List.iter
         (fun (name, r) ->
            match r with
            | Ok rs ->
              List.iter
                (fun ((id, _), rows) ->
                   if id = "META-001" && rows <> [] then
                     problem bn
                       (sp "META-001 hit in stimulus %s at rows %s (a batch check stimulus cannot hit META-001, P.3 rule 8)" name
                          (rows_text rows)))
                rs
            | Error m -> if not (List.exists (fun (p : Pred.pred) -> p.Pred.id = "META-001") b.Pred.preds) then problem bn ("META-001 alone: " ^ m))
         meta_hits;
       (* P.6 item 4 (ruling 37, role 丁's O1): only an expectation that was OK in the green run can kill a plant *)
       let green_ok =
         List.filter
           (fun (e : Pred.expect) -> match List.assoc_opt e.Pred.stim green with Some (Ok rs) -> meets e.Pred.want (got rs e) | _ -> false)
           b.Pred.expects
       in
       List.iter
         (fun (e : Pred.expect) ->
            incr n_exp;
            match List.assoc_opt e.Pred.stim green with
            | Some (Ok rs) ->
              let g = got rs e in
              let ok = meets e.Pred.want g in
              if ok then incr n_ok else incr n_wrong;
              line
                (sp "PRED-CHECK EXPECT %s %s %s/%s want=%s got=%s %s" bn e.Pred.stim e.Pred.bin e.Pred.label (want_text e.Pred.want)
                   (got_text e.Pred.want g) (if ok then "OK" else "WRONG"))
            | Some (Error _) | None ->
              incr n_wrong;
              line (sp "PRED-CHECK EXPECT %s %s %s/%s want=%s got=no-run WRONG" bn e.Pred.stim e.Pred.bin e.Pred.label (want_text e.Pred.want)))
         b.Pred.expects;
       List.iter
         (fun (pl : Pred.plant) ->
            incr n_plants;
            let head = sp "PRED-CHECK PLANT %s %s target=%s" bn pl.Pred.plant pl.Pred.target in
            if not (List.exists (fun (p : Pred.pred) -> p.Pred.id = pl.Pred.target) b.Pred.preds) then begin
              incr errors;
              line (head ^ " ERROR (the target is not a bin of this batch)")
            end
            else
              let preds = List.map (fun (p : Pred.pred) -> if p.Pred.id = pl.Pred.target then { p with Pred.make = pl.Pred.wrong } else p) b.Pred.preds in
              let red = runs b preds in
              match List.find_map (fun (_, r) -> match r with Error m -> Some m | Ok _ -> None) red with
              | Some m -> incr errors; line (sp "%s ERROR (%s)" head m)
              | None -> (
                  let wrong =
                    List.find_map
                      (fun (e : Pred.expect) ->
                         match List.assoc_opt e.Pred.stim red with
                         | Some (Ok rs) ->
                           let g = got rs e in
                           if meets e.Pred.want g then None
                           else Some (sp "%s %s/%s want=%s got=%s" e.Pred.stim e.Pred.bin e.Pred.label (want_text e.Pred.want) (got_text e.Pred.want g))
                         | _ -> None)
                      green_ok
                  in
                  match wrong with
                  | Some w -> incr killed; line (sp "%s KILLED (%s)" head w)
                  | None -> incr survived; line (sp "%s SURVIVED (every expectation of the batch that was OK in the green run still holds)" head)))
         b.Pred.plants)
    batches;
  (* 6. --out DIR: model-only files with every registered predicate *)
  (match out with
   | None -> ()
   | Some dir ->
     List.iter
       (fun (b : Pred.batch) ->
          List.iter
            (fun (name, st) ->
               let path = Filename.concat dir (sp "%s-%s.cov" b.Pred.batch name) in
               if Sys.file_exists path then problem b.Pred.batch (sp "--out: %s exists; a coverage file is never overwritten" path)
               else
                 let header =
                   { Covfile.run = sp "predcheck-%s-%s" b.Pred.batch name; test = name; seed = "-"; model; design = "-"; stimulus = None }
                 in
                 match Covfile.model_only ~preds:all ~out:(path, header) (Lazy.force st) with
                 | mo -> (match mo.Covfile.error with Some e -> problem b.Pred.batch (sp "--out %s: %s" path e) | None -> ())
                 | exception e -> problem b.Pred.batch (sp "--out %s: %s" path (Printexc.to_string e)))
            b.Pred.stims)
       batches);
  let nb = List.length batches in
  line
    (sp "PRED-CHECK SUMMARY batches=%d preds=%d expects=%d expect_ok=%d expect_wrong=%d plants=%d killed=%d survived=%d errors=%d problems=%d" nb
       (List.length all) !n_exp !n_ok !n_wrong !n_plants !killed !survived !errors !problems);
  let pass = nb >= 1 && !problems = 0 && !n_wrong = 0 && !survived = 0 && !errors = 0 && !n_plants >= nb in
  line (if pass then "PRED-CHECK RESULT PASS" else "PRED-CHECK RESULT FAIL");
  pass
