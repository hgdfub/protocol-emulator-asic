(* ditto_dx_cli: the what-if replay of a recorded tape on the chip's Hardcaml source (tools/ditto/dx/whatif.ml).
     ditto_dx_cli.exe whatif TAPE --registry REG [--set-op CYCLE:DATA]... [--ops-from TAPE2 | --ops-script FILE]
                             [--hold-m BIT:LEVEL]... [--pops recorded|fast] [--trace OUT.trace]
                             [--pops-out OUT.pops] [--period NS] [--standin V] [--seed N]
     ditto_dx_cli.exe id
   whatif replays TAPE as recorded and, beside it, a run with the same inputs and other host operations:
     --set-op CYCLE:DATA   the host operation of tape cycle CYCLE gets the data word DATA (type and address kept)
     --ops-from TAPE2      every host operation comes from TAPE2 (another program, configuration and schedule);
                           the run covers the cycles both tapes cover; --set-op then edits TAPE2's operations
     --ops-script FILE     every host operation comes from FILE, a session that was never recorded: lines
                           "op CYCLE TYPE ADDR DATA" and "xpop CYCLE CORE J SNAP" (a pop of core CORE in cycle
                           CYCLE iff J < the RX FIFO count of that core in cycle SNAP: the XFER rule of isa A.6.8)
     --hold-m BIT:LEVEL    input BIT (0..12, the M index) is held at LEVEL from before the reset release
     --pops fast           the recorded pop operations are left out; an infinitely fast host pops instead
     --trace FILE          the what-if run per cycle (format of tools/ditto/trace.ml), for predict_tape.py
     --pops-out FILE       one line per pop of the what-if run: K CYCLE CORE COUNT WORD STATUS, STATUS ok,
                           rejected (FIFO empty, WORD "-") or after-horizon (not claimed)
   It prints "whatif: ..." lines, two lines
     WHATIF LATCH run=recorded|whatif kind=K cycle=C core=N pc=0x.. vpin=V expected=E observed=O err=S code=0x..
                  divcnt=D attn_first=none|CYCLE
   (the divergence latch of isa 8.9.2 after the last cycle; kind 0 = empty; attn_first: the first cycle in which
   ATTN reads 1) and, last, one of
     WHATIF RESULT OK tape=T id=0x.. cycles=N baseline_checkpoints=a/b ops=K changed_ops=J pops=P pops_rejected=X
                      pop_mode=recorded|fast horizon=none|CYCLE:SIGNAL first_q_diff=none|CYCLE:SIGNAL    (exit 0)
     WHATIF RESULT REFUSED tape=T why="..."     (exit 2; no file is written)
     WHATIF RESULT UNIMPLEMENTED ...            (exit 3; the stub of the red run)
   horizon: the first cycle in which the pads driven by the what-if run differ from the recorded run's;
   first_q_diff: the same for pads and program counters together. *)
module W = Ditto_dx.Whatif
module Q = Ditto.Q

let sp = Printf.sprintf

let usage () =
  prerr_endline
    "usage: ditto_dx_cli.exe whatif TAPE --registry REG [--set-op CYCLE:DATA]... [--ops-from TAPE2 | --ops-script FILE] [--hold-m BIT:LEVEL]... [--pops recorded|fast] [--trace OUT] [--pops-out OUT] [--period NS] [--standin V] [--seed N]\n       ditto_dx_cli.exe id";
  exit 3

let int_arg what s =
  match int_of_string_opt s with Some x -> x | None -> raise (W.Refused (sp "%s: %S is not a number" what s))

let parse_set_op s =
  match String.split_on_char ':' s with
  | [ c; d ] -> W.Set_op (int_arg "--set-op cycle" c, int_arg "--set-op data" d)
  | _ -> raise (W.Refused (sp "--set-op %S is not CYCLE:DATA" s))

let parse_hold s =
  match String.split_on_char ':' s with
  | [ b; l ] -> (int_arg "--hold-m bit" b, int_arg "--hold-m level" l)
  | _ -> raise (W.Refused (sp "--hold-m %S is not BIT:LEVEL" s))

let latch_line run = function
  | Error m -> sp "WHATIF LATCH-UNAVAILABLE run=%s why=%S" run m
  | Ok (l : W.latch) ->
    sp "WHATIF LATCH run=%s kind=%d cycle=%d core=%d pc=0x%02X vpin=%d expected=%d observed=%d err=%d code=0x%02X divcnt=%d attn_first=%s"
      run l.W.l_kind l.W.l_cycle l.W.l_core l.W.l_pc l.W.l_vpin l.W.l_expected l.W.l_observed l.W.l_err l.W.l_code
      l.W.l_divcnt (match l.W.l_attn_first with Some c -> string_of_int c | None -> "none")

let where = function
  | None -> "none"
  | Some (c, b) -> sp "%d:%s" c (match b with Some b -> Q.bit_name b | None -> "?")

let whatif tape rest =
  let registry = ref None and edits = ref [] and ops_from = ref None and pop_mode = ref W.Recorded in
  let ops_script = ref None and hold = ref [] in
  let trace = ref None and pops_out = ref None and period = ref 25 and standin = ref "good" and seed = ref 1 in
  try
    let rec go = function
      | [] -> ()
      | "--registry" :: v :: r -> registry := Some v; go r
      | "--set-op" :: v :: r -> edits := parse_set_op v :: !edits; go r
      | "--ops-from" :: v :: r -> ops_from := Some v; go r
      | "--ops-script" :: v :: r -> ops_script := Some v; go r
      | "--hold-m" :: v :: r -> hold := parse_hold v :: !hold; go r
      | "--pops" :: "recorded" :: r -> pop_mode := W.Recorded; go r
      | "--pops" :: "fast" :: r -> pop_mode := W.Fast; go r
      | "--pops" :: v :: _ -> raise (W.Refused (sp "--pops %S is neither recorded nor fast" v))
      | "--trace" :: v :: r -> trace := Some v; go r
      | "--pops-out" :: v :: r -> pops_out := Some v; go r
      | "--period" :: v :: r -> period := int_arg "--period" v; go r
      | "--standin" :: v :: r -> standin := v; go r
      | "--seed" :: v :: r -> seed := int_arg "--seed" v; go r
      | x :: _ -> raise (W.Refused (sp "unknown or incomplete option %S" x))
    in
    go rest;
    let registry_path = match !registry with Some p -> p | None -> raise (W.Refused "--registry is required") in
    let r =
      W.run ~standin:!standin ~seed:!seed ?ops_from:!ops_from ?ops_script:!ops_script ~hold_m:(List.rev !hold)
        ~edits:(List.rev !edits) ~pop_mode:!pop_mode
        ~registry_path ~tape_path:tape ()
    in
    List.iter (fun l -> print_endline ("whatif: " ^ l)) r.W.detail;
    let hz = match r.W.horizon with Some (c, _) -> c | None -> max_int in
    let status (p : W.pop) =
      match p.W.p_word with None -> "rejected" | Some _ -> if p.W.p_cycle >= hz then "after-horizon" else "ok"
    in
    let word (p : W.pop) = match p.W.p_word with Some w -> sp "%04X" w | None -> "-" in
    let pop_lines =
      List.mapi
        (fun k (p : W.pop) -> sp "%d %d %d %d %s %s" k p.W.p_cycle p.W.p_core p.W.p_count (word p) (status p))
        r.W.pops
    in
    List.iter (fun l -> print_endline ("whatif: pop " ^ l)) pop_lines;
    (match !pops_out with
     | Some path ->
       Out_channel.with_open_bin path (fun oc ->
           Out_channel.output_string oc
             "# ditto_dx pops 1: K CYCLE CORE COUNT WORD STATUS, one line per pop RX FIFO operation of the what-if run\n";
           List.iter (fun l -> Out_channel.output_string oc (l ^ "\n")) pop_lines)
     | None -> ());
    (match !trace with
     | Some path ->
       Ditto.Trace.write path
         { Ditto.Trace.period_ns = !period;
           rows = r.W.rows;
           meta = [ sp "ditto_dx what-if run of %s (V column = M)" tape ] }
     | None -> ());
    let rejected = List.length (List.filter (fun (p : W.pop) -> p.W.p_word = None) r.W.pops) in
    print_endline (latch_line "recorded" r.W.latch_recorded);
    print_endline (latch_line "whatif" r.W.latch_whatif);
    Printf.printf
      "WHATIF RESULT OK tape=%s id=0x%08X cycles=%d baseline_checkpoints=%d/%d ops=%d changed_ops=%d pops=%d pops_rejected=%d pop_mode=%s horizon=%s first_q_diff=%s\n"
      tape r.W.design_id r.W.cycles r.W.cp_ok r.W.cp_all r.W.n_ops r.W.changed_ops (List.length r.W.pops) rejected
      (match !pop_mode with W.Recorded -> "recorded" | W.Fast -> "fast")
      (where r.W.horizon) (where r.W.first_q);
    exit 0
  with
  | W.Refused m ->
    Printf.printf "WHATIF RESULT REFUSED tape=%s why=%S\n" tape m;
    exit 2
  | W.Unimplemented ->
    Printf.printf "WHATIF RESULT UNIMPLEMENTED tape=%s (stub: nothing replayed)\n" tape;
    exit 3

let () =
  match Array.to_list Sys.argv |> List.tl with
  | [ "id" ] -> Printf.printf "DITTO-DX design-id 0x%08X stub=%b\n" Ditto_rtl.Rreplay.compiled_id W.stub
  | "whatif" :: tape :: rest -> whatif tape rest
  | _ -> usage ()
