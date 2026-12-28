(* hifdiff.exe: command line of the host_if differential bench (W4-I part 2, role 乙, 2026-11-21; contract
   docs/plans/w4-i/diff/README.md section 5).

     hifdiff.exe run STIM [--seed S] [--variant V] [--design-id N] [--plant F@AT] [--rtl rtl|ref] [--all-diffs]
     hifdiff.exe set SET [--variant V] [--rtl rtl|ref] [--stop-first]
     hifdiff.exe variants SET
     hifdiff.exe list

   Exit: run 0 SAME, 1 DIFF, 3 INVALID, 2 ERROR or usage; set 0 PASS, 1 FAIL, 2 usage; variants 0 iff every variant is
   killed, else 1 (since W7-HDX, README section 9: every variant but those of Variant_policy.excluded, which must be
   SAME instead). Every run is bounded by its finite stream. *)
open Lockstep_hifdiff
module H = Hifdiff

let pr s = print_string s; print_char '\n'; flush stdout
let die fmt = Printf.ksprintf (fun m -> prerr_endline ("hifdiff: " ^ m); exit 2) fmt
let sp = Printf.sprintf

type opts = {
  mutable seed : int option;
  mutable variant : string;
  mutable design_id : int option;
  mutable plant : H.plant option;
  mutable rtl_ref : bool;
  mutable all_diffs : bool;
  mutable stop_first : bool;
}

let parse_opts args =
  let o = { seed = None; variant = "good"; design_id = None; plant = None; rtl_ref = false; all_diffs = false; stop_first = false } in
  let rec go = function
    | [] -> ()
    | "--seed" :: v :: t -> (match int_of_string_opt v with Some n -> o.seed <- Some n | None -> die "bad --seed %s" v); go t
    | "--variant" :: v :: t ->
      if v <> "good" && not (List.mem v H.variants) then die "unknown variant %s (good, %s)" v (String.concat ", " H.variants);
      o.variant <- v; go t
    | "--design-id" :: v :: t ->
      (match int_of_string_opt v with Some n when n >= 0 && n <= 0xFFFFFFFF -> o.design_id <- Some n | _ -> die "bad --design-id %s" v);
      go t
    | "--plant" :: v :: t -> (match H.parse_plant v with Ok p -> o.plant <- Some p | Error e -> die "%s" e); go t
    | "--rtl" :: v :: t ->
      (match v with "rtl" -> o.rtl_ref <- false | "ref" -> o.rtl_ref <- true | _ -> die "--rtl rtl|ref, not %s" v); go t
    | "--all-diffs" :: t -> o.all_diffs <- true; go t
    | "--stop-first" :: t -> o.stop_first <- true; go t
    | a :: _ -> die "unknown argument %s" a
  in
  go args;
  o

let side_of o = if o.rtl_ref then H.Ref_side else H.Rtl o.variant

let stream name seed = try Stims.get name seed with Not_found -> die "unknown stimulus %s (list: hifdiff.exe list)" name

let exit_of = function H.Same -> 0 | H.Diff -> 1 | H.Invalid _ -> 3 | H.Error _ -> 2

let cmd_run stim args =
  let o = parse_opts args in
  let s = stream stim (match o.seed with Some n -> n | None -> 1) in
  let r =
    H.run ~side:(side_of o) ?plant:o.plant ?design_id:o.design_id ~all_diffs:o.all_diffs ~print:pr s
  in
  exit (exit_of r.H.outcome)

let members set = match List.assoc_opt set Stims.sets with Some m -> m | None -> die "unknown set %s" set

(* README section 4: the union of a set covers all 256 command bytes, HIF_ERR bits 0-4, OP types 0-6, the 5 local
   actions and a record-SRAM read *)
let cover_missing (c : H.cover) =
  let miss = ref [] in
  let add m = miss := m :: !miss in
  let cmds = List.filter (fun i -> c.H.cmd_bytes.(i) = 0) (List.init 256 (fun i -> i)) in
  if cmds <> [] then
    add (sp "cmd_bytes(%d:%s)" (List.length cmds) (String.concat "," (List.map (sp "%02x") (List.filteri (fun i _ -> i < 12) cmds))));
  for b = 0 to 4 do if c.H.err_set.(b) = 0 then add (sp "err_bit%d" b) done;
  for t = 0 to 6 do if c.H.op_types.(t) = 0 then add (sp "op_type%d" t) done;
  Array.iteri (fun i k -> if k = 0 then add ("local_" ^ [| "arm"; "recclose"; "mark"; "reccfg"; "hifclr" |].(i))) c.H.local_kinds;
  if c.H.mem_reads = 0 then add "mem_read";
  List.rev !miss

type tally = { mutable same : int; mutable diff : int; mutable invalid : int; mutable error : int }

(* run the members of a set; [print] for the per-run lines; stops at the first non-SAME if [stop_first] *)
let run_set ~side ~stop_first ~print set =
  let t = { same = 0; diff = 0; invalid = 0; error = 0 } in
  let cover = ref (H.empty_cover ()) in
  let first_bad = ref None in
  let n = ref 0 in
  let rec go = function
    | [] -> ()
    | (name, id) :: rest ->
      incr n;
      let s = stream name 1 in
      let r = H.run ~side ~design_id:id ~print s in
      cover := H.add_cover !cover r.H.cover;
      (match r.H.outcome with
       | H.Same -> t.same <- t.same + 1
       | H.Diff -> t.diff <- t.diff + 1
       | H.Invalid _ -> t.invalid <- t.invalid + 1
       | H.Error _ -> t.error <- t.error + 1);
      let res =
        match r.H.outcome with H.Same -> "SAME" | H.Diff -> "DIFF" | H.Invalid _ -> "INVALID" | H.Error _ -> "ERROR"
      in
      pr
        (sp "HIFDIFF-SET STIM %s %s design_id=0x%08X cycles=%d compared=%d first=%s fields=%s detail=%s" name res id
           r.H.cycles r.H.compared
           (match r.H.first with Some c -> string_of_int c | None -> "-")
           (match r.H.first_fields with [] -> "-" | l -> String.concat "," l)
           (match r.H.outcome with H.Invalid m | H.Error m -> String.map (fun ch -> if ch = '\n' then ' ' else ch) m | _ -> "-"));
      if r.H.outcome <> H.Same && !first_bad = None then
        first_bad := Some (name, res, r.H.first, r.H.first_fields);
      if not (stop_first && r.H.outcome <> H.Same) then go rest
  in
  go (members set);
  (t, !cover, !n, !first_bad)

let cmd_set set args =
  let o = parse_opts args in
  let side = side_of o in
  let t, cover, n, _ = run_set ~side ~stop_first:o.stop_first ~print:pr set in
  let total = List.length (members set) in
  let miss = cover_missing cover in
  pr (sp "HIFDIFF-SET COVER frames=%d illegal=%d cmds=%d ops=%s locals=%s err_set=%s o7_ones=%d mem_reads=%d rdb_reads=%d resets=%d"
        cover.H.frames cover.H.illegal (Array.fold_left (fun a v -> a + (if v > 0 then 1 else 0)) 0 cover.H.cmd_bytes)
        (String.concat "," (Array.to_list (Array.map string_of_int cover.H.op_types)))
        (String.concat "," (Array.to_list (Array.map string_of_int cover.H.local_kinds)))
        (String.concat "," (Array.to_list (Array.map string_of_int cover.H.err_set)))
        cover.H.o7_ones cover.H.mem_reads cover.H.rdb_reads cover.H.resets);
  let cover_s = match miss with [] -> "ok" | l -> "missing " ^ String.concat " " l in
  pr
    (sp "HIFDIFF-SET SUMMARY set=%s variant=%s stims=%d run=%d same=%d diff=%d invalid=%d error=%d cover=%s" set
       (if o.rtl_ref then "ref" else o.variant) total n t.same t.diff t.invalid t.error cover_s);
  let pass = t.same = total && n = total && miss = [] in
  pr (sp "HIFDIFF-SET RESULT %s" (if pass then "PASS" else "FAIL"));
  exit (if pass then 0 else 1)

let cmd_variants set args =
  if args <> [] then die "variants takes only SET";
  let killed = ref 0 and survived = ref 0 and other = ref 0 and ex_same = ref 0 in
  let quiet l =
    if String.length l >= 15 && String.sub l 0 15 = "HIFDIFF CONTEXT" then ()
    else if String.length l >= 12 && (String.sub l 0 12 = "HIFDIFF DIFF" || String.sub l 0 12 = "HIFDIFF RESU") then pr l
  in
  (* README section 9 (W7-HDX): a member of Variant_policy.excluded is not a defect; it is run on the same set and
     must be SAME on every member (it is not counted in total/killed/survived) *)
  List.iter
    (fun v ->
       let t, _, n, first_bad = run_set ~side:(H.Rtl v) ~stop_first:true ~print:quiet set in
       if Variant_policy.is_excluded v then (
         let reason = match List.assoc_opt v Variant_policy.excluded with Some r -> r | None -> "-" in
         match first_bad with
         | None when t.same = List.length (members set) && n = t.same ->
           incr ex_same;
           pr (sp "HIFDIFF-VARIANT %s EXCLUDED SAME same=%d of %d (%s)" v t.same n reason)
         | Some (stim, res, c, fields) ->
           pr
             (sp "HIFDIFF-VARIANT %s EXCLUDED-NOT-SAME %s stim=%s cycle=%s field=%s" v res stim
                (match c with Some c -> string_of_int c | None -> "-")
                (String.concat "," fields))
         | None -> pr (sp "HIFDIFF-VARIANT %s EXCLUDED-NOT-SAME same=%d of %d" v t.same n))
       else
         match first_bad with
         | Some (stim, "DIFF", Some c, fields) ->
           incr killed;
           pr (sp "HIFDIFF-VARIANT %s KILLED stim=%s cycle=%d field=%s" v stim c (String.concat "," fields))
         | Some (stim, res, _, _) -> incr other; pr (sp "HIFDIFF-VARIANT %s %s stim=%s" v res stim)
         | None -> incr survived; pr (sp "HIFDIFF-VARIANT %s SURVIVED" v))
    H.variants;
  let total = List.length (Variant_policy.defects H.variants) in
  let nex = List.length H.variants - total in
  pr
    (sp "HIFDIFF-VARIANTS SUMMARY set=%s total=%d killed=%d survived=%d other=%d excluded=%d excluded_same=%d" set total
       !killed !survived !other nex !ex_same);
  exit (if !killed = total && !ex_same = nex then 0 else 1)

let cmd_list () =
  List.iter (fun (n, _) -> pr ("STIM " ^ n ^ (if n = "r" then " (as r-<seed>)" else ""))) Stims.stims;
  List.iter
    (fun (s, m) -> pr (sp "SET %s %s" s (String.concat " " (List.map (fun (n, id) -> sp "%s@0x%08X" n id) m))))
    Stims.sets;
  List.iter (fun v -> pr ("VARIANT " ^ v)) H.variants;
  exit 0

let () =
  match Array.to_list Sys.argv with
  | _ :: "run" :: stim :: rest -> cmd_run stim rest
  | _ :: "set" :: set :: rest -> cmd_set set rest
  | _ :: "variants" :: set :: rest -> cmd_variants set rest
  | [ _; "list" ] -> cmd_list ()
  | _ ->
    prerr_endline
      "usage: hifdiff.exe run STIM [--seed S] [--variant V] [--design-id N] [--plant F@AT] [--rtl rtl|ref] [--all-diffs]\n\
      \       hifdiff.exe set SET [--variant V] [--rtl rtl|ref] [--stop-first]\n\
      \       hifdiff.exe variants SET\n\
      \       hifdiff.exe list";
    exit 2
