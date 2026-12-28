(* tools/ditto/ft: freeze-test (docs/specs/tape.md 13.6), STREAM tapes only. W11-DITTO-D1, author 2.

   [generate] turns a tape into a dune expect test: a directory with a dune file and one .ml that holds the design
   ID and the tape's words and prints [replay_lines] of them. The expected block of that test is the canonical text
   "all N checkpoints match" with N = the number of checkpoints the decoder finds in the tape; it is written from
   that count and never from the output of a replay. [generate] replays the tape first and writes nothing when a
   checkpoint does not match.

   [replay_lines] (what the generated test prints): the tape is replayed on the Cyclesim of the RTL boundary as
   the R1 judge builds it (Rreplay.create, stand-in "good") with the stepping of tape.md 13.2 (Rreplay's own
   functions); the MISR (Ditto.Q.misr_step over Q of every cycle) is compared at every checkpoint, the forced one
   included, and the replay goes on after a mismatch. Output: "all N checkpoints match", or one line per checkpoint
   that does not match, or "refused: ..." (the ID is not the one compiled into this RTL, the words are not one
   closed STREAM tape).

   A BOOT tape (a container with TAPE_FORMAT, REC_CFG0, the host's log and the words, tape.md 13.1) is not
   covered: BOOT tapes are not replayed by this tool chain.

   [stub] and [plant_no_refuse] are the stated bad implementations of the red runs (the batch runner builds them
   from a changed copy of this file in a throwaway stage; never committed that way): the stub writes and replays
   nothing; the plant writes a test for any tape, with the replay's output as the expected block. *)
module T = Ditto.Tape
module Q = Ditto.Q
module R = Ditto_rtl.Rreplay

let stub = false
let plant_no_refuse = false
let sp = Printf.sprintf

exception Refused of string
exception Unimplemented

let refuse fmt = Printf.ksprintf (fun m -> raise (Refused m)) fmt
let canonical n = sp "all %d checkpoints match" n

let decode (words : int array) : T.tape =
  let tapes =
    try T.decode words with
    | T.Bad (i, m) -> refuse "not a canonical STREAM tape (word %d: %s); freeze-test covers STREAM tapes only" i m
    | Invalid_argument m | Failure m -> refuse "not a canonical STREAM tape (%s); freeze-test covers STREAM tapes only" m
  in
  let t = match tapes with [ t ] -> t | l -> refuse "the words hold %d STREAM tapes, not 1" (List.length l) in
  (match t.T.ending with
   | T.Closed _ -> ()
   | T.Overflow c -> refuse "the tape ends in OVERFLOW (cycle %d): only a tape closed by RECCLOSE is frozen" c
   | T.Truncated c -> refuse "the tape is truncated after cycle %d: only a tape closed by RECCLOSE is frozen" c);
  if t.T.cps = [] then refuse "the tape has no checkpoint";
  t

type cmp = { index : int; cp : T.cp; got : int option }  (* got = None: the replay did not reach the checkpoint *)

(* the whole tape on the RTL; the checkpoints that do not match, numbered from 0 in tape order *)
let mismatches (t : T.tape) : cmp list =
  let n = Ditto.Replay.covered_of t in
  let ms = T.m_per_cycle t n and ops = T.op_per_cycle t n in
  let s = R.create ~standin:"good" () in
  R.reset_and_release s;
  let sched = Hashtbl.create 64 in
  List.iteri (fun i (cp : T.cp) -> if not cp.T.forced then Hashtbl.replace sched cp.T.cyc (i, cp)) t.T.cps;
  let seen = Hashtbl.create 64 in
  let misr = ref 0 and bad = ref [] in
  for c = 0 to n - 1 do
    R.apply s ~rst_sync_n:true ~m:ms.(c) ~op:ops.(c);
    s.R.pre ();
    misr := Q.misr_step !misr (R.q_now s);
    (match Hashtbl.find_opt sched c with
     | Some (i, cp) ->
       Hashtbl.replace seen i ();
       if cp.T.misr <> !misr then bad := { index = i; cp; got = Some !misr } :: !bad
     | None -> ());
    s.R.post ()
  done;
  List.iteri
    (fun i (cp : T.cp) ->
       if cp.T.forced then begin if cp.T.misr <> !misr then bad := { index = i; cp; got = Some !misr } :: !bad end
       else if not (Hashtbl.mem seen i) then bad := { index = i; cp; got = None } :: !bad)
    t.T.cps;
  List.sort (fun a b -> compare a.index b.index) !bad

let cmp_line (m : cmp) =
  sp "checkpoint %d (%s, cycle %d, tape word %d): tape MISR 0x%08X, replay %s" m.index
    (if m.cp.T.forced then "forced" else "scheduled")
    m.cp.T.cyc m.cp.T.widx m.cp.T.misr
    (match m.got with Some g -> sp "MISR 0x%08X" g | None -> "did not reach that cycle")

let check_compiled (t : T.tape) =
  if t.T.design_id <> R.compiled_id then
    refuse "the tape's design ID 0x%08X is not the ID compiled into this RTL (0x%08X)" t.T.design_id R.compiled_id

(* what a generated test prints *)
let replay_lines ~design_id (words : int array) : string list =
  if stub then [ "unimplemented (stub: nothing replayed)" ]
  else
    match
      let t = decode words in
      if t.T.design_id <> design_id then
        refuse "the test names design ID 0x%08X, the tape's is 0x%08X" design_id t.T.design_id;
      check_compiled t;
      (t, mismatches t)
    with
    | exception Refused m -> [ "refused: " ^ m ]
    | t, [] -> [ canonical (List.length t.T.cps) ]
    | _, bad -> List.map cmp_line bad

(* ---------------------------------------------------------------- the generator *)

let valid_name s =
  s <> ""
  && String.length s <= 48
  && (match s.[0] with 'a' .. 'z' -> true | _ -> false)
  && String.for_all (function 'a' .. 'z' | '0' .. '9' | '_' -> true | _ -> false) s

let rec mkdir_p d =
  if d <> "" && d <> "." && d <> "/" && not (Sys.file_exists d) then begin
    mkdir_p (Filename.dirname d);
    Sys.mkdir d 0o755
  end

let write_file path text = Out_channel.with_open_bin path (fun oc -> Out_channel.output_string oc text)
let w_begin = "(* FT-WORDS-BEGIN *)"
let w_end = "(* FT-WORDS-END *)"

let words_block (words : int array) =
  let b = Buffer.create 4096 in
  Array.iteri
    (fun i w ->
       if i mod 12 = 0 then Buffer.add_string b (if i = 0 then "     " else "\n     ") else Buffer.add_char b ' ';
       Buffer.add_string b (sp "0x%04X;" w))
    words;
  Buffer.contents b

let test_ml ~lib ~tape_path ~(t : T.tape) ~(words : int array) ~cycles ~(expected : string list) =
  let n = List.length t.T.cps in
  let block =
    match expected with
    | [ one ] -> sp "{| %s |}" one
    | l -> sp "{|\n%s\n  |}" (String.concat "\n" (List.map (fun x -> "    " ^ x) l))
  in
  String.concat "\n"
    [
      sp "(* %s: written by freeze-test (tools/ditto/ft, docs/specs/tape.md 13.6) from the tape" lib;
      sp "   %s (%d words, %d cycles, %d checkpoints, design ID 0x%08X). Not edited by hand." tape_path
        (Array.length words) cycles n t.T.design_id;
      "   The test replays the words below on the RTL of this tree and compares the MISR at every checkpoint. The";
      sp "   expected text is the canonical \"%s\", written from the number of checkpoints in the tape;" (canonical n);
      "   it is not the captured output of a replay. Run it with \"dune runtest <this directory>\" in a tree whose";
      "   design ID has been written (tools/design-id/set_design_id.py); with another ID the test is red (\"refused\"). *)";
      sp "let design_id = 0x%08X" t.T.design_id;
      "";
      "let words =";
      sp "  [| %s" w_begin;
      words_block words;
      sp "     %s |]" w_end;
      "";
      sp "let%%expect_test \"%s: the replay matches every checkpoint of the tape\" =" lib;
      "  List.iter print_endline (Ditto_ft.Ft.replay_lines ~design_id words);";
      sp "  [%%expect %s]" block;
      "";
    ]

let test_dune ~lib ~tape_path =
  String.concat "\n"
    [
      sp "; written by freeze-test (tools/ditto/ft) from %s; not edited by hand" tape_path;
      "(library";
      sp " (name %s)" lib;
      " (libraries ditto_ft)";
      " (inline_tests)";
      " (preprocess";
      "  (pps ppx_jane)))";
      "";
    ]

type written = { dir : string; lib : string; id : int; n_words : int; cycles : int; n_cp : int }

(* Ok: the test was written. Error lines: the comparisons of the checkpoints that do not match; nothing written. *)
let generate ~tape_path ~registry_path ~name ~out_dir : (written, string list) result =
  if stub then raise Unimplemented;
  if not (valid_name name) then
    refuse "--name %S: a library name is a lowercase letter, then lowercase letters, digits and '_' (at most 48)" name;
  if Sys.file_exists out_dir then refuse "the output directory %s exists; freeze-test does not write over anything" out_dir;
  let registry =
    try Ditto.Replay.read_registry registry_path with
    | Ditto.Replay.Refused m -> refuse "%s" m
    | Sys_error m -> refuse "%s" m
  in
  let words =
    try Ditto.Trace.read_words tape_path with
    | Ditto.Trace.Bad_file m -> refuse "%s: %s; freeze-test covers STREAM tapes only (a file of tape words)" tape_path m
    | Sys_error m -> refuse "%s" m
  in
  let t = decode words in
  if not (List.mem t.T.design_id registry) then
    refuse "design ID 0x%08X is not in the registry %s" t.T.design_id registry_path;
  check_compiled t;
  let bad = mismatches t in
  if bad <> [] && not plant_no_refuse then Error (List.map cmp_line bad)
  else begin
    let n_cp = List.length t.T.cps and cycles = Ditto.Replay.covered_of t in
    let lib = "ft_" ^ name in
    (* the expected block: from the checkpoint count. (The plant takes the replay's output instead.) *)
    let expected = if plant_no_refuse && bad <> [] then List.map cmp_line bad else [ canonical n_cp ] in
    mkdir_p out_dir;
    write_file (Filename.concat out_dir "dune") (test_dune ~lib ~tape_path);
    write_file (Filename.concat out_dir (lib ^ ".ml")) (test_ml ~lib ~tape_path ~t ~words ~cycles ~expected);
    Ok { dir = out_dir; lib; id = t.T.design_id; n_words = Array.length words; cycles; n_cp }
  end
