(* bench.exe (W4-D V2 core bench, role 乙, 2026-11-20): the command line of the core bench. Contract:
   docs/plans/w4-d-v2/README.md 8.6. "run" is lockstep.exe run (tools/lockstep/README.md H.6, H.7, H.10) with the bench
   as the RTL side: the lines are Lockstep.Run.run's, the exit status is its exit code; with "--scope D" every RESULT
   line begins "RESULT scope=D ", refusals and bench errors included. *)
module L = Lockstep
module CB = Core_bench

let result_prefix =
  let rec find = function
    | "--scope" :: v :: _ when List.exists (fun (s : L.Scope.t) -> s.L.Scope.name = v) L.Scope.all -> "RESULT scope=" ^ v ^ " "
    | _ :: r -> find r
    | [] -> "RESULT "
  in
  find (List.tl (Array.to_list Sys.argv))

let usage () =
  prerr_endline
    "usage: bench.exe run STIM [--scope D] [--variant V] [--env-fault F] [--fault SPEC]... [--seed S] [--mapping FILE] [--stop-at-first] [--context N]\n\
    \       bench.exe selfcheck [--scope D] [--variant V] [--fault SPEC]... [--mapping FILE]\n\
    \       bench.exe mapping | variants";
  print_endline (result_prefix ^ "ERROR: usage");
  exit 2

let error fmt = Printf.ksprintf (fun m -> print_endline (result_prefix ^ "ERROR: " ^ m); exit 2) fmt

type opts = {
  mutable scope : string option;
  mutable variant : string;
  mutable env_fault : string option;
  mutable faults : string list;
  mutable seed : int;
  mutable mapping : string option;
  mutable stop : bool;
  mutable context : int;
  mutable pos : string list;
}

let parse args =
  let o = { scope = None; variant = "good"; env_fault = None; faults = []; seed = 1; mapping = None; stop = false; context = 16; pos = [] } in
  let int s = match int_of_string_opt s with Some x -> x | None -> usage () in
  let rec go = function
    | [] -> ()
    | "--scope" :: x :: r -> o.scope <- Some x; go r
    | "--variant" :: x :: r -> o.variant <- x; go r
    | "--env-fault" :: x :: r -> o.env_fault <- Some x; go r
    | "--fault" :: x :: r -> o.faults <- o.faults @ [ x ]; go r
    | "--seed" :: x :: r -> o.seed <- int x; go r
    | "--mapping" :: x :: r -> o.mapping <- Some x; go r
    | "--stop-at-first" :: r -> o.stop <- true; go r
    | "--context" :: x :: r -> o.context <- int x; go r
    | x :: _ when String.length x > 1 && x.[0] = '-' -> usage ()
    | x :: r -> o.pos <- o.pos @ [ x ]; go r
  in
  go args;
  o

let scope_of o = match o.scope with None -> None | Some v -> (try Some (L.Scope.of_string v) with Failure m -> error "%s" m)

let faults_of o =
  let fs = try List.map L.Fault.of_string o.faults with Failure m -> error "bad --fault: %s" m in
  List.iter (function L.Fault.Rtl_build kv -> error "--fault rtl-build:%s: rtl-build faults are for --rtl model only (README H.6)" kv | _ -> ()) fs;
  fs

let variants_of o = try CB.variant_of_string o.variant with Failure m -> error "--variant %s: %s" o.variant m
let env_fault_of o = match o.env_fault with None -> None | Some f -> (try Some (CB.env_fault_of_string f) with Failure m -> error "--env-fault %s: %s" f m)

let base_mapping o =
  match o.mapping with
  | None -> CB.mapping
  | Some f -> (try L.Mapping.read f with Failure m | Sys_error m -> error "--mapping %s: %s" f m)

let side_label o = Printf.sprintf "bench(variant %s, env %s)" o.variant (Option.value ~default:"none" o.env_fault)

let cmd_run o =
  let scope = scope_of o in
  let stim_path = match o.pos with [ p ] -> p | _ -> usage () in
  let stim = try L.Stim.read stim_path with L.Stim.Bad m -> error "stimulus %s: %s" stim_path m | Sys_error m -> error "%s" m in
  let faults = faults_of o in
  let variants = variants_of o and env_fault = env_fault_of o in
  let base = base_mapping o in
  let mapping = L.Fault.apply_mapping faults base in
  let rtl = CB.side ~seed:o.seed ~variants ?env_fault ~build:stim.L.Stim.build ~mapping:base () in
  let rtl = L.Fault.wrap faults ~mapping rtl in
  let label =
    Printf.sprintf "run=%s stim=%s md5=%s rtl=%s seed=%d" (Filename.remove_extension (Filename.basename stim_path)) stim_path
      (Digest.to_hex (Digest.file stim_path)) (side_label o) o.seed
  in
  let s =
    L.Run.run ?scope
      { L.Run.rtl; mapping; faults; stop_at_first = o.stop; context = o.context; hooks = []; label; out = print_endline }
      stim
  in
  exit s.L.Run.exit_code

let cmd_selfcheck o =
  let scope = scope_of o in
  let build = L.Stim.w4w5_build in
  let faults = faults_of o in
  let variants = variants_of o in
  let base = base_mapping o in
  let mapping = L.Fault.apply_mapping faults base in
  let rtl = L.Fault.wrap faults ~mapping (CB.side ~variants ~build ~mapping:base ()) in
  let p = L.Run.selfcheck_scope ~faults scope ~rtl ~mapping ~build in
  List.iter (fun l -> print_endline ("SELFCHECK problem " ^ l)) p;
  print_endline (L.Run.selfcheck_line ~rtl ~mapping p);
  exit (if p = [] then 0 else 1)

let cmd_variants () =
  print_endline "variant good";
  List.iter (fun n -> print_endline ("variant core=" ^ n)) CB.core_variant_names;
  List.iter (fun n -> print_endline ("variant wiring=" ^ n)) CB.wiring_variant_names;
  List.iter (fun n -> print_endline ("env-fault " ^ n)) CB.env_fault_names

let guard f = try f () with Stdlib.Exit -> () | CB.Out_of_scope m -> error "bench environment: %s" m | e -> error "exception %s" (Printexc.to_string e)

let () =
  match List.tl (Array.to_list Sys.argv) with
  | "run" :: r -> guard (fun () -> cmd_run (parse r))
  | "selfcheck" :: r -> guard (fun () -> cmd_selfcheck (parse r))
  | [ "mapping" ] -> print_string (L.Mapping.to_string CB.mapping)
  | [ "variants" ] -> guard cmd_variants
  | _ -> usage ()
