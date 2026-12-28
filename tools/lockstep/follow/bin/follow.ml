(* tools/lockstep/follow/bin/follow.ml = follow.exe: the command line of the top-level observe-and-follow lockstep (docs/plans/w4-h-v2/README.md section 6;
   role 乙, 2026-11-21).
     follow.exe run STIM --mapping FILE [--seed S] [--host-variant V] [--obs-fault F] [--no-guard] [--stim-out F]
                         [--op-trace F] [--context N] [--stop-at-first]
     follow.exe verilog product|copy FILE [--host-variant V] [--observe]
     follow.exe faithful
     follow.exe selfcheck --mapping FILE [--host-variant V]
     follow.exe registers [--host-variant V]
     follow.exe opdiff A B
   Exit status: run as README 6; verilog 0 written; faithful 0 same, 1 differ; selfcheck 0 PASS, 1 FAIL; opdiff 0 same,
   1 differ; 2 usage or error. *)
module L = Lockstep
module F = Lockstep_follow

let sp = Printf.sprintf
let error fmt = Printf.ksprintf (fun m -> print_endline ("FOLLOW RESULT ERROR: " ^ m); exit 2) fmt

type o = {
  mutable mapping : string option;
  mutable seed : int;
  mutable variant : string;
  mutable fault : string option;
  mutable guard : bool;
  mutable stim_out : string option;
  mutable op_trace : string option;
  mutable context : int;
  mutable stop : bool;
  mutable observe : bool;
  mutable pos : string list;
}

let parse args =
  let o =
    { mapping = None; seed = 1; variant = "good"; fault = None; guard = true; stim_out = None; op_trace = None; context = 16; stop = false;
      observe = false; pos = [] }
  in
  let int x = match int_of_string_opt x with Some n -> n | None -> error "not a number: %S" x in
  let rec go = function
    | [] -> ()
    | "--mapping" :: x :: r -> o.mapping <- Some x; go r
    | "--seed" :: x :: r -> o.seed <- int x; go r
    | "--host-variant" :: x :: r -> o.variant <- x; go r
    | "--obs-fault" :: x :: r -> o.fault <- Some x; go r
    | "--no-guard" :: r -> o.guard <- false; go r
    | "--stim-out" :: x :: r -> o.stim_out <- Some x; go r
    | "--op-trace" :: x :: r -> o.op_trace <- Some x; go r
    | "--context" :: x :: r -> o.context <- int x; go r
    | "--stop-at-first" :: r -> o.stop <- true; go r
    | "--observe" :: r -> o.observe <- true; go r
    | x :: _ when String.length x > 2 && String.sub x 0 2 = "--" -> error "unknown option %s" x
    | x :: r -> o.pos <- o.pos @ [ x ]; go r
  in
  go args;
  if not (List.mem o.variant F.Follow.variants) then error "unknown --host-variant %s (%s)" o.variant (String.concat ", " F.Follow.variants);
  o

let mapping o =
  match o.mapping with
  | None -> error "--mapping FILE is required"
  | Some f -> (try L.Mapping.read f with Failure m | Sys_error m -> error "--mapping %s: %s" f m)

let cmd_run o =
  let path = match o.pos with [ p ] -> p | _ -> error "usage: follow.exe run STIM --mapping FILE ..." in
  let pads = try F.Pads.read path with F.Pads.Bad m -> error "stimulus %s: %s" path m | Sys_error m -> error "%s" m in
  let obs_fault = match o.fault with None -> None | Some f -> (try Some (F.Follow.obs_fault_of_string f) with Failure m -> error "%s" m) in
  let opts =
    { (F.Follow.default_opts ~mapping:(mapping o)) with
      F.Follow.seed = o.seed; host_variant = o.variant; obs_fault; guard = o.guard; stim_out = o.stim_out; op_trace = o.op_trace;
      context = o.context; stop_at_first = o.stop }
  in
  let r = F.Follow.run opts ~path pads in
  exit r.F.Follow.code

let cmd_verilog o =
  match o.pos with
  | [ "product"; file ] ->
    if o.variant <> "good" || o.observe then error "verilog product takes no --host-variant or --observe";
    F.Obs_chip.write_verilog file (F.Obs_chip.product ());
    print_endline (sp "FOLLOW VERILOG product %s" file);
    exit 0
  | [ "copy"; file ] ->
    F.Obs_chip.write_verilog file (F.Obs_chip.circuit ~host_variant:o.variant ~observe:o.observe ());
    print_endline (sp "FOLLOW VERILOG copy host_variant=%s observe=%b %s" o.variant o.observe file);
    exit 0
  | _ -> error "usage: follow.exe verilog product|copy FILE [--host-variant V] [--observe]"

(* the observe build has the registers and memories of the product build (names and widths) *)
let cmd_faithful o =
  let regs c = F.Fside.all_registers (F.Fside.create ~seed:o.seed c) in
  let a = regs (F.Obs_chip.product ()) and b = regs (F.Obs_chip.circuit ~host_variant:o.variant ~observe:true ()) in
  let only x y = List.filter (fun r -> not (List.mem r y)) x in
  let txt l = String.concat " " (List.map (fun (n, w) -> sp "%s[%d]" n w) l) in
  match only a b, only b a with
  | [], [] ->
    print_endline (sp "FOLLOW FAITHFUL REGS SAME n=%d host_variant=%s" (List.length a) o.variant);
    exit 0
  | x, y ->
    print_endline (sp "FOLLOW FAITHFUL REGS DIFFER host_variant=%s only_product=%d only_observe=%d" o.variant (List.length x) (List.length y));
    print_endline ("FOLLOW FAITHFUL only_product: " ^ txt x);
    print_endline ("FOLLOW FAITHFUL only_observe: " ^ txt y);
    exit 1

let cmd_selfcheck o =
  let m = mapping o in
  (* a one-row stimulus only gives the side its pads; the self-check reads no value *)
  let pads = F.Pads.of_string "follow stimulus 1\nperiod 20\npads 1\n1 0 40 00\n" in
  let stim =
    { L.Stim.sources = []; period = 20; build = L.Stim.w4w5_build; rows = [| { L.Stim.rst = L.Stim.Low; v = 0; op = None } |]; dout_preset = None }
  in
  let rtl = F.Follow.side ~seed:o.seed ~host_variant:o.variant ~guard:true ~mapping:m ~pads ~stim () in
  let m =
    if o.variant = "good" then m
    else
      { m with
        L.Mapping.internal =
          m.L.Mapping.internal
          @ List.map (fun r -> (r, "planted host_if variant register")) (List.filter (fun r -> F.Fside.contains ~sub:"hif_v_" r) rtl.L.Rtl.registers) }
  in
  let p = L.Run.selfcheck ~rtl ~mapping:m ~build:L.Stim.w4w5_build in
  List.iter (fun l -> print_endline ("SELFCHECK problem " ^ l)) p;
  print_endline (L.Run.selfcheck_line ~rtl ~mapping:m p);
  exit (if p = [] then 0 else 1)

let cmd_registers o =
  let s = F.Fside.create ~seed:o.seed (F.Obs_chip.circuit ~host_variant:o.variant ~observe:true ()) in
  List.iter (fun (n, w) -> print_endline (sp "REGISTER %s %d" n w)) (F.Fside.all_registers s);
  exit 0

let read_lines f =
  let ic = open_in f in
  let rec go acc = match input_line ic with l -> go (l :: acc) | exception End_of_file -> close_in ic; List.rev acc in
  go []

let cmd_opdiff o =
  match o.pos with
  | [ a; b ] -> (
      let la = (try read_lines a with Sys_error m -> error "%s" m) in
      let lb = (try read_lines b with Sys_error m -> error "%s" m) in
      match F.Follow.opdiff la lb with
      | None ->
        print_endline (sp "OPDIFF SAME %d" (List.length la));
        exit 0
      | Some (i, x, y) ->
        print_endline (sp "OPDIFF DIFFER first at entry %d: %s vs %s (%d and %d OPs)" i x y (List.length la) (List.length lb));
        exit 1)
  | _ -> error "usage: follow.exe opdiff A B"

let () =
  match Array.to_list Sys.argv with
  | _ :: cmd :: rest -> (
      let o = parse rest in
      try
        match cmd with
        | "run" -> cmd_run o
        | "verilog" -> cmd_verilog o
        | "faithful" -> cmd_faithful o
        | "selfcheck" -> cmd_selfcheck o
        | "registers" -> cmd_registers o
        | "opdiff" -> cmd_opdiff o
        | _ -> error "unknown subcommand %s" cmd
      with
      | Stdlib.Exit -> exit 0
      | e -> error "exception %s" (Printexc.to_string e))
  | _ -> error "usage: follow.exe run|verilog|faithful|selfcheck|registers|opdiff ..."
