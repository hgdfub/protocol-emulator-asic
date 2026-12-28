(* ditto (W3 WP8a): the command-line side of tools/ditto. Exit 0 = OK, 1 = mismatch / non-canonical / refused,
   2 = usage or file error.

   ditto record SCRIPT OUT.trace [--gap G]          run a tools/modelrun script on the model (drive.ml), write
                                                    the per-cycle trace (trace.ml); G: OP respacing, default 72
   ditto decode WORDS                               decode (tape.ml); print one summary line per tape, or the
                                                    first non-canonical word and the rule
   ditto check WORDS TRACE                          decoded M and OP equal the trace's in every cycle (the
                                                    record round trip); the tape must cover the whole trace
   ditto replay WORDS --registry REG [--ref TRACE] [--vcd OUT] [--period P]
                                                    replay every tape (replay.ml) and print the report
   ditto corrupt WORDS OUT (--flip-cp K:BIT | --drop-record WIDX | --drop-pin N | --move-op K:BY)
                                                    write a corrupted copy (corrupt.ml; first tape); --drop-pin N
                                                    drops the N-th pin record (0 = the first after the origin) *)
open Ditto
open Modelrun_model
module M = Model

let sp = Printf.sprintf
let usage () = prerr_endline "usage: ditto record|decode|check|replay|corrupt ... (see ditto_cli.ml)"; exit 2

let decode_file path =
  let w = Trace.read_words path in
  match Tape.decode w with
  | tapes -> (w, tapes)
  | exception Tape.Bad (i, m) ->
    Printf.printf "decode: NON-CANONICAL word %d (0x%04X): %s\n" i (if i < Array.length w then w.(i) else 0) m;
    exit 1

let ending_s = function
  | Tape.Closed e -> sp "closed, e = %d" e
  | Tape.Overflow co -> sp "overflow, c_o = %d" co
  | Tape.Truncated x -> sp "truncated after cycle %d" x

let summary (t : Tape.tape) =
  let count k = List.length (List.filter (fun (r : Tape.recinfo) -> r.Tape.r_kind = k) t.Tape.recs) in
  sp "tape at word %d: %d words, design ID 0x%08X, %s; records: SHORT_PIN %d, LONG_PIN %d, HOST_OP %d, CHECKPOINT %d + forced %d, MARK %d, PAIR %d, OVERFLOW %d%s"
    t.Tape.first_word t.Tape.n_words t.Tape.design_id (ending_s t.Tape.ending) (count "SHORT_PIN") (count "LONG_PIN")
    (count "HOST_OP") (count "CHECKPOINT") (count "FORCED_CP") (count "MARK") (count "PAIR") (count "OVERFLOW")
    (if t.Tape.partial > 0 then sp ", %d words of an incomplete last record" t.Tape.partial else "")

let rec opts acc = function
  | k :: v :: rest when String.length k > 2 && String.sub k 0 2 = "--" -> opts ((k, v) :: acc) rest
  | x :: rest -> let a, p = opts acc rest in (a, x :: p)
  | [] -> (acc, [])

let () =
  let args = List.tl (Array.to_list Sys.argv) in
  match args with
  | [] -> usage ()
  | cmd :: rest ->
    let o, pos = opts [] rest in
    let get k = List.assoc_opt k o in
    try
      match cmd, pos with
      | "record", [ script; out ] ->
        let gap = match get "--gap" with Some g -> int_of_string g | None -> 72 in
        let tr = Drive.record ~gap ~meta:[ "script " ^ script ] (Modelrun.parse_file script) in
        Trace.write out tr;
        Printf.printf "record: %s -> %s: %d cycles\n" script out (Array.length tr.Trace.rows)
      | "decode", [ words ] ->
        let _, tapes = decode_file words in
        List.iter (fun t -> print_endline ("decode: " ^ summary t)) tapes
      | "check", [ words; trace ] ->
        let _, tapes = decode_file words in
        let tr = Trace.read trace in
        let n = Array.length tr.Trace.rows in
        (match tapes with
         | [ t ] ->
           let cov = Replay.covered_of t in
           if cov <> n then begin Printf.printf "check: the tape covers %d cycles, the trace has %d\n" cov n; exit 1 end;
           let ms = Tape.m_per_cycle t n and ops = Tape.op_per_cycle t n in
           let bad = ref 0 in
           Array.iteri
             (fun c (r : Trace.row) ->
                if ms.(c) <> r.Trace.m || ops.(c) <> r.Trace.op then begin
                  if !bad = 0 then
                    Printf.printf "check: first difference in cycle %d: tape M 0x%04X OP %s, trace M 0x%04X OP %s\n" c ms.(c)
                      (Trace.op_to_string ops.(c)) r.Trace.m (Trace.op_to_string r.Trace.op);
                  incr bad
                end)
             tr.Trace.rows;
           Printf.printf "check: %d cycles, M and OP differ in %d\n" n !bad;
           if !bad > 0 then exit 1
         | l -> Printf.printf "check: %d tapes, want 1\n" (List.length l); exit 1)
      | "replay", [ words ] ->
        let _, tapes = decode_file words in
        let registry = match get "--registry" with Some p -> Replay.read_registry p | None -> usage () in
        let reference = Option.map Trace.read (get "--ref") in
        let period_ns = match get "--period" with Some p -> int_of_string p | None -> 20 in
        let ok = ref true in
        List.iteri
          (fun k t ->
             print_endline ("replay: " ^ summary t);
             let r = Replay.replay ?reference ?vcd:(get "--vcd") ~period_ns ~registry t in
             List.iter print_endline (Replay.report_lines r);
             if not (r.Replay.cp_bad = None && r.Replay.ref_bad = 0 && r.Replay.stop = None && r.Replay.n_cp_ok = r.Replay.n_cp) then ok := false;
             (match t.Tape.ending with Tape.Closed _ -> () | _ -> ok := false);
             ignore k)
          tapes;
        if not !ok then exit 1
      | "corrupt", [ words; out ] ->
        let w, tapes = decode_file words in
        let t = match tapes with t :: _ -> t | [] -> usage () in
        let pair s = match String.split_on_char ':' s with [ a; b ] -> (int_of_string a, int_of_string b) | _ -> usage () in
        let w' =
          match get "--flip-cp", get "--drop-record", get "--drop-pin", get "--move-op" with
          | Some s, None, None, None -> let k, bit = pair s in Corrupt.flip_cp_bit w t ~k ~bit
          | None, Some s, None, None -> Corrupt.drop_record w t ~widx:(int_of_string s)
          | None, None, Some s, None ->
            let pins = List.filter (fun (r : Tape.recinfo) -> r.Tape.r_kind = "SHORT_PIN" || r.Tape.r_kind = "LONG_PIN") t.Tape.recs in
            let r = List.nth pins (int_of_string s) in
            Printf.printf "corrupt: dropping the %s of cycle %d at word %d\n" r.Tape.r_kind r.Tape.r_cycle r.Tape.r_widx;
            Corrupt.drop_record w t ~widx:r.Tape.r_widx
          | None, None, None, Some s ->
            let k, by = pair s in
            let c, (op : M.op) = List.nth t.Tape.ops k in
            Printf.printf "corrupt: moving HOST_OP %d (cycle %d, %s) by %+d\n" k c (Trace.op_to_string (Some op)) by;
            Corrupt.move_op w t ~k ~by
          | _ -> usage ()
        in
        Trace.write_words out w';
        let d = ref 0 in
        Array.iteri (fun i x -> if i >= Array.length w' || x <> w'.(i) then incr d) w;
        Printf.printf "corrupt: %s -> %s: %d words -> %d words, %d positions differ\n" words out (Array.length w) (Array.length w') !d
      | _ -> usage ()
    with
    | Modelrun.Script_error m | Modelrun.Run_error m | Drive.Drive_error m | Trace.Bad_file m ->
      prerr_endline ("ditto: " ^ m); exit 2
    | Replay.Refused m -> Printf.printf "replay: REFUSED: %s\n" m; exit 1
    | Sys_error m | Failure m | Invalid_argument m -> prerr_endline ("ditto: " ^ m); exit 2
