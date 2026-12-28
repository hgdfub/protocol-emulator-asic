(* lockstep.exe (W4-C): the command line of the V2 lockstep harness. Contract: tools/lockstep/README.md sections
   H.3 (convert), H.6 (run, selfcheck), H.7 (output and exit status), H.10 (--scope D and the subcommand scope; W4-C
   scope step, 2026-11-19). *)
module L = Lockstep

(* README H.10: every RESULT line of an invocation with "--scope D" begins "RESULT scope=D ", refusals included *)
let result_prefix =
  let rec find = function
    | "--scope" :: v :: _ when List.exists (fun (s : L.Scope.t) -> s.L.Scope.name = v) L.Scope.all -> "RESULT scope=" ^ v ^ " "
    | _ :: r -> find r
    | [] -> "RESULT "
  in
  find (List.tl (Array.to_list Sys.argv))

let usage () =
  prerr_endline
    "usage: lockstep.exe run STIM --rtl model|cyclesim|cyclesim-g1|verilator [--verilator DIR] [--vl-x-seed N] [--mapping FILE] [--fault SPEC]... [--seed S] [--standin V] [--core-variant V] [--stop-at-first] [--context N] [--scope D]\n\
    \                  [--coverage FILE --cov-model COMMIT [--cov-run ID] [--cov-test NAME] [--cov-seed S] [--cov-design ID] [--cov-stimulus ID]]\n\
    \       lockstep.exe selfcheck --rtl model|cyclesim|cyclesim-g1|verilator [--verilator DIR] [--vl-x-seed N] [--mapping FILE] [--fault SPEC]... [--build K=V,...] [--standin V] [--core-variant V] [--scope D]\n\
    \       lockstep.exe convert modelrun|ditto IN OUT [--build K=V,...] [--low N] [--no-check-q]\n\
    \       lockstep.exe names | mapping [--rtl verilator] | scope D";
  print_endline (result_prefix ^ "ERROR: usage");
  exit 2

type opts = {
  mutable rtl : string;
  mutable mapping : string option;
  mutable faults : string list;
  mutable seed : int;
  mutable standin : string;
  mutable core_variant : string;  (* --core-variant (README H.6, W4-REG1) *)
  mutable stop : bool;
  mutable context : int;
  mutable build : string option;
  mutable low : int;
  mutable check_q : bool;
  mutable scope : string option;
  mutable cov : (string * string) list;  (* --coverage and --cov-* in the order given, keys without "--" (README H.8.6) *)
  mutable verilator : string option;  (* --verilator DIR (README H.11, W4-J) *)
  mutable vl_x_seed : int option;  (* --vl-x-seed N (README H.11) *)
  mutable boundary_variant : string;  (* --boundary-variant V (README H.11, cyclesim only) *)
  mutable pos : string list;
}

let parse args =
  let o = { rtl = ""; mapping = None; faults = []; seed = 1; standin = "good"; core_variant = "good"; stop = false; context = 16; build = None; low = 1; check_q = true; scope = None; cov = []; verilator = None; vl_x_seed = None; boundary_variant = "good"; pos = [] } in
  let int s = match int_of_string_opt s with Some x -> x | None -> usage () in
  let rec go = function
    | [] -> ()
    | "--rtl" :: x :: r -> o.rtl <- x; go r
    | "--mapping" :: x :: r -> o.mapping <- Some x; go r
    | "--fault" :: x :: r -> o.faults <- o.faults @ [ x ]; go r
    | "--seed" :: x :: r -> o.seed <- int x; go r
    | "--standin" :: x :: r -> o.standin <- x; go r
    | "--core-variant" :: x :: r -> o.core_variant <- x; go r
    | "--stop-at-first" :: r -> o.stop <- true; go r
    | "--context" :: x :: r -> o.context <- int x; go r
    | "--build" :: x :: r -> o.build <- Some x; go r
    | "--low" :: x :: r -> o.low <- int x; go r
    | "--no-check-q" :: r -> o.check_q <- false; go r
    | "--scope" :: x :: r -> o.scope <- Some x; go r
    | "--verilator" :: x :: r -> o.verilator <- Some x; go r
    | "--vl-x-seed" :: x :: r -> o.vl_x_seed <- Some (int x); go r
    | "--boundary-variant" :: x :: r -> o.boundary_variant <- x; go r
    | ("--coverage" | "--cov-model" | "--cov-run" | "--cov-test" | "--cov-seed" | "--cov-design" | "--cov-stimulus") as k :: x :: r ->
      o.cov <- o.cov @ [ (String.sub k 2 (String.length k - 2), x) ]; go r
    | x :: _ when String.length x > 1 && x.[0] = '-' -> usage ()
    | x :: r -> o.pos <- o.pos @ [ x ]; go r
  in
  go args;
  o

let error fmt = Printf.ksprintf (fun m -> print_endline (result_prefix ^ "ERROR: " ^ m); exit 2) fmt

(* --scope V: V must name a scope (README H.10); without --scope None *)
let scope_of o = match o.scope with None -> None | Some v -> (try Some (L.Scope.of_string v) with Failure m -> error "%s" m)

(* --core-variant V (README H.6, W4-REG1 2026-11-22): checked before the run, in this order: another side than
   cyclesim, an unknown V, --coverage; None for "good" (the product boundary, byte-identical output) *)
let core_variants_of o =
  if o.core_variant = "good" then None
  else begin
    if o.rtl <> "cyclesim" then error "--core-variant is for --rtl cyclesim only";
    match Lockstep_cyclesim.Cs_side.core_variants_of_string o.core_variant with
    | Error m -> error "%s" m
    | Ok v ->
      if o.cov <> [] then error "--coverage with --core-variant: a run with a planted RTL defect is not a V2 run (README H.6)";
      Some v
  end

(* --boundary-variant V (README H.11, W4-J): as --core-variant, cyclesim only, never with --coverage; None for "good" *)
let boundary_variant_of o =
  if o.boundary_variant = "good" then None
  else begin
    if o.rtl <> "cyclesim" then error "--boundary-variant is for --rtl cyclesim only";
    match Lockstep_cyclesim.Cs_side.boundary_variant_of_string o.boundary_variant with
    | Error m -> error "%s" m
    | Ok v ->
      if o.cov <> [] then error "--coverage with --boundary-variant: a run with a planted RTL defect is not a V2 run (README H.11)";
      Some v
  end

(* README H.11 (W4-J): --verilator DIR and --vl-x-seed only with --rtl verilator; no stand-in on that side *)
let vl_checks o =
  if o.rtl <> "verilator" && (o.verilator <> None || o.vl_x_seed <> None) then
    error "--verilator and --vl-x-seed are for --rtl verilator only";
  if o.rtl = "verilator" && o.standin <> "good" then error "--standin is for --rtl cyclesim only"

let verilator_dir o =
  match o.verilator with
  | None -> error "--rtl verilator needs --verilator DIR (README H.11)"
  | Some d ->
    let sim = Filename.concat d "sim" in
    if not (Sys.file_exists sim) then error "--verilator %s: no bench %s (tools/lockstep/verilator/build.sh)" d sim;
    d

(* the side's note in the LOCKSTEP line (README H.7, H.11) *)
let side_note o =
  match o.rtl with
  | "model" -> ""
  | "verilator" -> (
      match o.verilator with
      | Some d ->
        Printf.sprintf "(design %s, x-initial %s)" (Lockstep_verilator.Vl_side.label ~dir:d)
          (match o.vl_x_seed with None -> "zero" | Some n -> Printf.sprintf "seed %d" n)
      | None -> "")
  | _ ->
    "(standin " ^ o.standin ^ (if o.core_variant <> "good" then ", core-variant " ^ o.core_variant else "")
    ^ (if o.boundary_variant <> "good" then ", boundary-variant " ^ o.boundary_variant else "") ^ ")"

(* [dout_preset]: the stimulus's (README H.2, H.6; W4 checker fixes 2, ruling 38), for the Cyclesim sides; the model side
   ignores it *)
let side_of ?dout_preset o ~build ~base faults =
  match o.rtl with
  | "model" -> L.Model_rtl.create ~seed:o.seed ~build:(L.Fault.rtl_build faults build) ~mapping:base ()
  | "cyclesim" ->
    if not (List.mem o.standin Lockstep_cyclesim.Cs_side.standins) then error "unknown --standin %s" o.standin;
    let core_variants = core_variants_of o in
    let boundary_variant = boundary_variant_of o in
    Lockstep_cyclesim.Cs_side.boundary ~seed:o.seed ~standin:o.standin ?core_variants ?boundary_variant ?dout_preset ~mapping:base ()
  | "cyclesim-g1" ->
    (* the deprecated G1 wrapper Stubs.Boundary (README H.6, 2026-11-21); its side name is "cyclesim" *)
    if not (List.mem o.standin Lockstep_cyclesim.Cs_side.standins) then error "unknown --standin %s" o.standin;
    Lockstep_cyclesim.Cs_side.boundary_g1 ~seed:o.seed ~standin:o.standin ?dout_preset ~mapping:base ()
  | "verilator" ->
    (* README H.11 (W4-J): the bench of DIR; the variant is built into DIR, there is no stand-in *)
    let dir = verilator_dir o in
    (* every failure of the bench, a bench that does not start included, raises Failure "the Verilator bench ..."
       and reads RESULT ERROR: exception ... (README H.11 "Reply bound and the end of the bench", W4-J fix round) *)
    Lockstep_verilator.Vl_side.create ~seed:o.seed ?x_seed:o.vl_x_seed ?dout_preset ~dir ~mapping:base ()
  | x -> error "--rtl must be model, cyclesim, cyclesim-g1 or verilator (got %S)" x

let faults_of o = try List.map L.Fault.of_string o.faults with Failure m -> error "bad --fault: %s" m

let base_mapping o =
  match o.mapping with
  | None when o.rtl = "verilator" -> Lockstep_verilator.Vl_side.default_mapping
  | None -> L.Mapping.default
  | Some f -> (try L.Mapping.read f with Failure m | Sys_error m -> error "--mapping %s: %s" f m)

let cmd_run o =
  ignore (core_variants_of o);
  ignore (boundary_variant_of o);
  vl_checks o;
  let scope = scope_of o in
  let stim_path = match o.pos with [ p ] -> p | _ -> usage () in
  let stim = try L.Stim.read stim_path with L.Stim.Bad m -> error "stimulus %s: %s" stim_path m | Sys_error m -> error "%s" m in
  let faults = faults_of o in
  let base = base_mapping o in
  let mapping = L.Fault.apply_mapping faults base in
  let rtl = side_of ?dout_preset:stim.L.Stim.dout_preset o ~build:stim.L.Stim.build ~base faults in
  let rtl = L.Fault.wrap faults ~mapping rtl in
  let md5 = Digest.to_hex (Digest.file stim_path) in
  let label =
    Printf.sprintf "run=%s stim=%s md5=%s rtl=%s%s seed=%d" (Filename.remove_extension (Filename.basename stim_path)) stim_path
      md5 o.rtl (side_note o) o.seed
  in
  (* README H.11: a Verilator design with a planted defect gives no V2 coverage *)
  (if o.rtl = "verilator" && o.cov <> [] then
     match o.verilator with
     | Some d when Lockstep_verilator.Vl_side.variant ~dir:d <> "good" ->
       error "--coverage with a planted RTL defect: %s's design is %s, not a V2 run (README H.11)" d
         (Lockstep_verilator.Vl_side.variant ~dir:d)
     | _ -> ());
  (* README H.8.6 (W4-N hook writer): --coverage FILE gives the writer hook; its refusals come before the run *)
  let hooks =
    match L.Covfile.cli_hook ~preds:Lockstep_covsel.preds ~pred_shas:Lockstep_covsel.pred_shas ~opts:o.cov ~rtl:o.rtl ~stim_path ~md5 ~stim ~faults:(o.faults <> []) with
    | Error m -> error "%s" m
    | Ok None -> []
    | Ok (Some h) -> [ h ]
  in
  let s =
    L.Run.run ?scope
      { L.Run.rtl; mapping; faults; stop_at_first = o.stop; context = o.context; hooks; label; out = print_endline }
      stim
  in
  exit s.L.Run.exit_code

let cmd_selfcheck o =
  (* README H.8.6 (W4-N hook writer) *)
  if o.cov <> [] then error "--coverage is for lockstep.exe run only";
  ignore (core_variants_of o);
  ignore (boundary_variant_of o);
  vl_checks o;
  let scope = scope_of o in
  let build = match o.build with None -> L.Stim.w4w5_build | Some b -> (try L.Stim.edit_build L.Stim.w4w5_build b with L.Stim.Bad m -> error "--build: %s" m) in
  let faults = faults_of o in
  let base = base_mapping o in
  let mapping = L.Fault.apply_mapping faults base in
  let rtl = L.Fault.wrap faults ~mapping (side_of o ~build ~base faults) in
  (* README H.6 "Refused faults" (W4 checker fixes, rulings 18 and 19): before the self-check *)
  (match L.Run.refusal ~rtl ~mapping faults with Some why -> error "%s" why | None -> ());
  let p = L.Run.selfcheck_scope ~faults scope ~rtl ~mapping ~build in
  List.iter (fun l -> print_endline ("SELFCHECK problem " ^ l)) p;
  print_endline (L.Run.selfcheck_line ~rtl ~mapping p);
  if p = [] then exit 0
  else exit 1

(* README H.10: one line per item, in item order, then the counts *)
let cmd_scope v =
  let sc = try L.Scope.of_string v with Failure m -> error "%s" m in
  let items = L.Mapping.pre_items @ L.Mapping.post_items in
  List.iter (fun i -> print_endline ((if L.Scope.compared sc i then "compared " else "left-out ") ^ i)) items;
  Printf.printf "SCOPE %s compared=%d left_out=%d\n" sc.L.Scope.name
    (List.length (List.filter (L.Scope.compared sc) items)) (List.length sc.L.Scope.left_out);
  exit 0

let cmd_convert o =
  let cerr fmt = Printf.ksprintf (fun m -> print_endline ("CONVERT ERROR: " ^ m); exit 2) fmt in
  if o.cov <> [] then cerr "--coverage is for lockstep.exe run only";
  match o.pos with
  | [ kind; inp; out ] ->
    let build = match o.build with None -> L.Stim.w4w5_build | Some b -> (try L.Stim.edit_build L.Stim.w4w5_build b with L.Stim.Bad m -> cerr "--build: %s" m) in
    let t =
      try
        match kind with
        | "modelrun" -> L.Conv.of_modelrun ~build ~low:o.low inp
        | "ditto" -> L.Conv.of_ditto ~build ~low:o.low ~check_q:o.check_q inp
        | _ -> cerr "convert modelrun|ditto"
      with
      | L.Stim.Bad m -> cerr "%s" m
      | Modelrun.Script_error m -> cerr "%s: %s" inp m
      | Failure m | Sys_error m -> cerr "%s" m
      | e -> cerr "%s" (Printexc.to_string e)
    in
    L.Stim.write out t;
    Printf.printf "CONVERT OK %d rows -> %s\n" (Array.length t.L.Stim.rows) out;
    exit 0
  | _ -> print_endline "CONVERT ERROR: usage"; exit 2

let () =
  let args = List.tl (Array.to_list Sys.argv) in
  match args with
  | "run" :: r -> (try cmd_run (parse r) with Exit -> () | e -> error "exception %s" (Printexc.to_string e))
  | "selfcheck" :: r -> (try cmd_selfcheck (parse r) with e -> error "exception %s" (Printexc.to_string e))
  | "convert" :: r -> (try cmd_convert (parse r) with e -> (print_endline ("CONVERT ERROR: exception " ^ Printexc.to_string e); exit 2))
  | [ "names" ] -> List.iter print_endline L.Names.fixed
  | [ "mapping" ] -> print_string (L.Mapping.to_string L.Mapping.default)
  | [ "mapping"; "--rtl"; "verilator" ] -> print_string (L.Mapping.to_string Lockstep_verilator.Vl_side.default_mapping)
  | [ "scope"; v ] -> cmd_scope v
  | _ -> usage ()
