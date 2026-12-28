(* modelrun_cli SCRIPT OUT.vcd [--export STATE.txt] [--pop-log POPS.txt]

   Runs SCRIPT (format: the comment at the top of modelrun.ml) on the reference model, writes the pad-level VCD to
   OUT.vcd, with --export Model.export of the final state to STATE.txt, and with --pop-log (W3 WP8b step B3)
   the accepted POPs to POPS.txt, one "CYCLE CORE 0xWORD" line each (Modelrun.pop_log_text; an empty file when
   there is none). The options come after OUT.vcd, in any order, each at most once. Notes (OPs the boundary
   rejected, model warnings, push-pull drive on an open-drain pad) go to stderr, one summary line to stdout.
   Exit 0: written. Exit 1: a script error or a run error (invalid model outputs after a host error,
   Not_modelled); nothing is written, and an existing OUT.vcd, STATE.txt or POPS.txt is removed so that a stale
   file cannot pass for this run's output. Exit 2: usage. *)

let usage () =
  prerr_endline "usage: modelrun_cli SCRIPT OUT.vcd [--export STATE.txt] [--pop-log POPS.txt]";
  exit 2

let write path text = Out_channel.with_open_bin path (fun oc -> Out_channel.output_string oc text)
let remove path = if Sys.file_exists path then Sys.remove path

let () =
  let rec opts state pops = function
    | [] -> (state, pops)
    | "--export" :: f :: rest when state = None -> opts (Some f) pops rest
    | "--pop-log" :: f :: rest when pops = None -> opts state (Some f) rest
    | _ -> usage ()
  in
  let script, vcd, state, pop_log =
    match List.tl (Array.to_list Sys.argv) with
    | s :: v :: rest ->
      let state, pops = opts None None rest in
      (s, v, state, pops)
    | _ -> usage ()
  in
  let failed kind m =
    remove vcd;
    Option.iter remove state;
    Option.iter remove pop_log;
    prerr_endline (Printf.sprintf "modelrun: %s: %s" kind m);
    exit 1
  in
  match
    let sc = Modelrun.parse_file script in
    (sc, Modelrun.run sc)
  with
  | exception Modelrun.Script_error m -> failed "script error" m
  | exception Modelrun.Run_error m -> failed "run error" m
  | sc, r ->
    List.iter (fun m -> prerr_endline ("modelrun: note: " ^ m)) r.Modelrun.notes;
    write vcd r.Modelrun.vcd;
    Option.iter (fun e -> write e (Modelrun.export_text r.Modelrun.final)) state;
    Option.iter (fun p -> write p (Modelrun.pop_log_text r.Modelrun.pops)) pop_log;
    Printf.printf "modelrun: %d cycles at %d ns, %d OPs, %d pad events -> %s\n" sc.Modelrun.cycles
      sc.Modelrun.period_ns (List.length sc.Modelrun.ops) (List.length sc.Modelrun.pads) vcd;
    Option.iter (fun p -> Printf.printf "modelrun: %d accepted POPs -> %s\n" (List.length r.Modelrun.pops) p) pop_log
