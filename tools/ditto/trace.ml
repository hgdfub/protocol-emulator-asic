(* The per-cycle trace of a model run and the tape-word file: the two file formats between the driver
   (drive.ml), the encoder (encode.py) and the decoder / replay (tape.ml, replay.ml).

   TRACE FILE (text; written by Drive through [write], read by encode.py read_trace and by [read]):
     lines starting with '#' are comments; blank lines are ignored
     period P                  clock period in ns (20 or 25)
     cycles N                  number of cycle lines that follow
     C V M OP Q                one line per cycle C = 0 .. N-1 (C = the cycle counter, R = cycle 0), in order:
                               V  the 13-bit synchronized input (isa 1.5), 4 hex digits
                               M  the recorded quantity M = V AND NOT mask (tape 2.3), 4 hex digits
                               OP '-' (no OP) or TYPE.ADDR.DATA: decimal type 0-7, 3 hex digits addr, 4 hex data
                               Q  the 47-bit fold vector of tape 6.2 (Q.form), 12 hex digits
   TAPE-WORD FILE: one 16-bit word per line, 4 hex digits; '#' comments and blank lines are allowed. *)
open Modelrun_model
module M = Model

type row = { v : int; m : int; op : M.op option; q : int }
type t = { period_ns : int; rows : row array; meta : string list }

exception Bad_file of string

let sp = Printf.sprintf

let op_to_string = function
  | None -> "-"
  | Some (o : M.op) -> sp "%d.%03X.%04X" o.M.typ o.M.addr o.M.data

let hex what s =
  let ok = s <> "" && String.for_all (fun c -> (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F')) s in
  if not ok then raise (Bad_file (sp "%s: %S is not hex" what s));
  int_of_string ("0x" ^ s)

let op_of_string s =
  if s = "-" then None
  else
    match String.split_on_char '.' s with
    | [ t; a; d ] ->
      let typ = match int_of_string_opt t with Some x when x >= 0 && x <= 7 -> x | _ -> raise (Bad_file (sp "OP type %S" t)) in
      Some { M.typ; addr = hex "OP addr" a; data = hex "OP data" d }
    | _ -> raise (Bad_file (sp "OP %S is not TYPE.ADDR.DATA" s))

let to_string t =
  let b = Buffer.create ((40 * Array.length t.rows) + 512) in
  Buffer.add_string b "# ditto trace 1: C V M OP Q per cycle (tools/ditto/trace.ml)\n";
  List.iter (fun m -> Buffer.add_string b ("# " ^ m ^ "\n")) t.meta;
  Buffer.add_string b (sp "period %d\ncycles %d\n" t.period_ns (Array.length t.rows));
  Array.iteri
    (fun c r -> Buffer.add_string b (sp "%d %04X %04X %s %012X\n" c r.v r.m (op_to_string r.op) r.q))
    t.rows;
  Buffer.contents b

let write path t = Out_channel.with_open_bin path (fun oc -> Out_channel.output_string oc (to_string t))

let tokens l = String.split_on_char ' ' (String.trim l) |> List.filter (fun x -> x <> "")

let of_string text =
  let period = ref None and n = ref None and rows = ref [] and meta = ref [] and k = ref 0 in
  List.iter
    (fun l ->
       let l = String.trim l in
       if l = "" then ()
       else if l.[0] = '#' then meta := String.trim (String.sub l 1 (String.length l - 1)) :: !meta
       else
         match tokens l with
         | [ "period"; p ] -> period := int_of_string_opt p
         | [ "cycles"; x ] -> n := int_of_string_opt x
         | [ c; v; m; op; q ] ->
           if int_of_string_opt c <> Some !k then raise (Bad_file (sp "cycle line %S: expected cycle %d" l !k));
           rows := { v = hex "V" v; m = hex "M" m; op = op_of_string op; q = hex "Q" q } :: !rows;
           incr k
         | _ -> raise (Bad_file (sp "cannot read %S" l)))
    (String.split_on_char '\n' text);
  let period_ns = match !period with Some p -> p | None -> raise (Bad_file "no 'period' line") in
  let rows = Array.of_list (List.rev !rows) in
  (match !n with
   | Some x when x = Array.length rows -> ()
   | _ -> raise (Bad_file (sp "'cycles' line missing or not equal to the %d cycle lines" (Array.length rows))));
  { period_ns; rows; meta = List.rev !meta }

let read path = of_string (In_channel.with_open_bin path In_channel.input_all)

(* ------------------------------------------------------------------ tape-word files *)

let words_to_string (w : int array) =
  let b = Buffer.create ((5 * Array.length w) + 64) in
  Array.iter (fun x -> Buffer.add_string b (sp "%04X\n" x)) w;
  Buffer.contents b

let write_words path w = Out_channel.with_open_bin path (fun oc -> Out_channel.output_string oc (words_to_string w))

let words_of_string text =
  List.filter_map
    (fun l ->
       let l = match String.index_opt l '#' with Some i -> String.sub l 0 i | None -> l in
       let l = String.trim l in
       if l = "" then None
       else begin
         let x = hex "word" l in
         if x > 0xFFFF then raise (Bad_file (sp "word %S has more than 16 bits" l));
         Some x
       end)
    (String.split_on_char '\n' text)
  |> Array.of_list

let read_words path = words_of_string (In_channel.with_open_bin path In_channel.input_all)
