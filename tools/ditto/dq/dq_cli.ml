(* dq_cli: queries on a replay (tools/ditto/dq/dq.ml; tape.md 13.5). A tape is a STREAM tape-word file closed by
   RECCLOSE; REG is the design-ID registry (tape.md 7). Every query that replays compares every checkpoint of the tape.

     dq_cli.exe signals
         every readable name: "in|out|reg|node NAME WIDTH", "mem NAME WIDTH size=N"
     dq_cli.exe state TAPE --registry REG --at C [--grep TEXT]
         "KIND NAME WIDTH HEX" for every port, register, node and memory word (NAME@ADDR) in tape cycle C
     dq_cli.exe table TAPE --registry REG --from A --to B --signals S,S,... [--listing FILE.lst [--core N]]
         "cycle S:WIDTH ..." then one line per cycle "C HEX ..."; with a pasm listing a last column
         " | ADDR WORD SOURCE:LINE | source text" for the PC of core N (default 0); refused unless the tape wrote
         exactly the listing's words into that core
     dq_cli.exe lastchange TAPE --registry REG --signal S --before C
         "lastchange S before C: cycle X OLD -> NEW" (the last cycle X < C whose value differs from that of X - 1)
         or "lastchange S before C: none (value V since cycle 0)"
     dq_cli.exe vcd TAPE --registry REG --from A --to B --signals S,... --out FILE [--period NS]
     dq_cli.exe wave TAPE --registry REG --from A --to B --signals S,... [--cell N]
         a text waveform, N characters per cycle (default 3)
     dq_cli.exe line --listing FILE.lst --pc ADDR
         "line ADDR WORD SOURCE:LINE | source text"
     dq_cli.exe rx TAPE --registry REG [--core N] [--listing FILE.lst]
         "push K CYCLE WORD pc=PC" for every word the core put into its RX FIFO, "pop K CYCLE WORD" for every host pop
     dq_cli.exe cmp TAPE_A TAPE_B [--list]
         the decoded pin records, host operations and checkpoints of two tapes ("cmp NAME VALUE"); no replay
   A signal S is NAME, NAME[i], NAME[hi:lo] or a memory word NAME@ADDR. Values are hex, the state of the tape cycle
   before its clock edge. --move-pin FROM:TO (state, table, lastchange, vcd, wave, rx) moves the pin record of cycle
   FROM to cycle TO in the decoded input stream: a what-if question, marked "EDITED INPUT" and "edited=" in the output.

   Last line of a replaying query: "DQ RESULT PASS|MISMATCH tape=... id=0x... cycles=N checkpoints=K/N query=Q
   [edited=...] [first=misr@C(...)]"; a refused query prints only "DQ RESULT REFUSED query=Q why=...".
   Exit 0: PASS (cmp, line, signals: answered); 1: MISMATCH, REFUSED, UNIMPLEMENTED; 2: usage. *)
module D = Ditto_dq.Dq

let usage () =
  prerr_endline
    "usage: dq_cli.exe signals | state TAPE --registry REG --at C [--grep TEXT] | table TAPE --registry REG --from A --to B --signals S,... [--listing LST] [--core N]\n\
    \       | lastchange TAPE --registry REG --signal S --before C | vcd TAPE --registry REG --from A --to B --signals S,... --out FILE [--period NS]\n\
    \       | wave TAPE --registry REG --from A --to B --signals S,... [--cell N] | line --listing LST --pc ADDR\n\
    \       | rx TAPE --registry REG [--core N] [--listing LST] | cmp TAPE_A TAPE_B [--list]     common: [--move-pin FROM:TO]";
  exit 2

let is_opt k = String.length k > 2 && String.sub k 0 2 = "--"

let rec split pos opts = function
  | [] -> (List.rev pos, opts)
  | "--list" :: rest -> split pos (("--list", "1") :: opts) rest
  | k :: v :: rest when is_opt k -> split pos ((k, v) :: opts) rest
  | [ k ] when is_opt k -> prerr_endline ("missing value of " ^ k); usage ()
  | x :: rest -> split (x :: pos) opts rest

let () =
  let pos, o = split [] [] (List.tl (Array.to_list Sys.argv)) in
  let get k = List.assoc_opt k o in
  let need k = match get k with Some v -> v | None -> prerr_endline ("missing " ^ k); usage () in
  let int_of k v = match int_of_string_opt v with Some x -> x | None -> prerr_endline (k ^ ": not a number: " ^ v); usage () in
  let need_int k = int_of k (need k) in
  let opt_int k = Option.map (int_of k) (get k) in
  let known =
    [ "--registry"; "--at"; "--grep"; "--from"; "--to"; "--signals"; "--listing"; "--core"; "--signal"; "--before"; "--out";
      "--period"; "--cell"; "--pc"; "--move-pin"; "--list" ]
  in
  List.iter (fun (k, _) -> if not (List.mem k known) then begin prerr_endline ("unknown option " ^ k); usage () end) o;
  let move =
    match get "--move-pin" with
    | None -> None
    | Some s -> (
        match String.split_on_char ':' s with
        | [ a; b ] -> Some (int_of "--move-pin" a, int_of "--move-pin" b)
        | _ -> prerr_endline "--move-pin FROM:TO"; usage ())
  in
  let signals () = String.split_on_char ',' (need "--signals") |> List.filter (( <> ) "") in
  let registry_path () = need "--registry" in
  let finish name f =
    match f () with
    | lines, v ->
      List.iter print_endline lines;
      exit (if v = "PASS" then 0 else 1)
    | exception D.Refused m ->
      Printf.printf "DQ RESULT REFUSED query=%s why=%S\n" name m;
      exit 1
    | exception D.Unimplemented ->
      Printf.printf "DQ RESULT UNIMPLEMENTED query=%s (stub: nothing replayed)\n" name;
      exit 1
  in
  let plain lines = (lines, "PASS") in
  match pos with
  | [ "signals" ] -> finish "signals" (fun () -> plain (D.q_signals ()))
  | [ "state"; tape ] ->
    let at = need_int "--at" and registry_path = registry_path () in
    finish "state" (fun () -> D.q_state ?move ?grep:(get "--grep") ~registry_path ~tape_path:tape ~at ())
  | [ "table"; tape ] ->
    let a = need_int "--from" and b = need_int "--to" and signals = signals () and registry_path = registry_path () in
    finish "table" (fun () ->
        D.q_table ?move ?listing:(get "--listing") ?core:(opt_int "--core") ~registry_path ~tape_path:tape ~a ~b ~signals ())
  | [ "lastchange"; tape ] ->
    let signal = need "--signal" and before = need_int "--before" and registry_path = registry_path () in
    finish "lastchange" (fun () -> D.q_lastchange ?move ~registry_path ~tape_path:tape ~signal ~before ())
  | [ "vcd"; tape ] ->
    let a = need_int "--from" and b = need_int "--to" and signals = signals () and registry_path = registry_path () in
    let out = need "--out" and period_ns = Option.value (opt_int "--period") ~default:25 in
    finish "vcd" (fun () -> D.q_vcd ?move ~registry_path ~tape_path:tape ~a ~b ~signals ~out ~period_ns ())
  | [ "wave"; tape ] ->
    let a = need_int "--from" and b = need_int "--to" and signals = signals () and registry_path = registry_path () in
    let cell = Option.value (opt_int "--cell") ~default:3 in
    finish "wave" (fun () -> D.q_wave ?move ~registry_path ~tape_path:tape ~a ~b ~signals ~cell ())
  | [ "line" ] ->
    let listing = need "--listing" and pc = need_int "--pc" in
    finish "line" (fun () -> plain (D.q_line ~listing ~pc ()))
  | [ "rx"; tape ] ->
    let registry_path = registry_path () in
    finish "rx" (fun () -> D.q_rx ?move ?listing:(get "--listing") ?core:(opt_int "--core") ~registry_path ~tape_path:tape ())
  | [ "cmp"; a; b ] -> finish "cmp" (fun () -> plain (D.q_cmp ~list:(get "--list" <> None) ~path_a:a ~path_b:b ()))
  | _ -> usage ()
