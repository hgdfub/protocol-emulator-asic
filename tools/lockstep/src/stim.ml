(* "lockstep stimulus 1" (tools/lockstep/README.md section H.2). *)
open Modelrun_model

type rst = Run | Sync | Low
type row = { rst : rst; v : int; op : Model.op option }
type t = { sources : string list; period : int; build : Model.build; rows : row array; dout_preset : int option }

exception Bad of string

let sp = Printf.sprintf
let bad fmt = Printf.ksprintf (fun m -> raise (Bad m)) fmt

let w4w5_build =
  { Model.fifo_depth = 8; init_rtl = true; follow_rtl = false; shd_present = 1; latch_present = true; pkt_hw = 7;
    rec_depth_log2 = 9 }

let bin3 x = sp "0b%d%d%d" ((x lsr 2) land 1) ((x lsr 1) land 1) (x land 1)
let b01 b = if b then "1" else "0"

let build_to_string (b : Model.build) =
  sp "fifo_depth=%d pkt_hw=%s latch_present=%s shd_present=%s init_rtl=%s follow_rtl=%s rec_depth_log2=%d" b.Model.fifo_depth
    (bin3 b.Model.pkt_hw) (b01 b.Model.latch_present) (bin3 b.Model.shd_present) (b01 b.Model.init_rtl)
    (b01 b.Model.follow_rtl) b.Model.rec_depth_log2

let keys = [ "fifo_depth"; "pkt_hw"; "latch_present"; "shd_present"; "init_rtl"; "follow_rtl"; "rec_depth_log2" ]

(* decimal, 0x hex or 0b binary *)
let number s =
  let n = String.length s in
  let ok f s = s <> "" && String.for_all f s in
  let dec c = c >= '0' && c <= '9' in
  let hex c = dec c || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F') in
  if n > 2 && (String.sub s 0 2 = "0x" || String.sub s 0 2 = "0X") && ok hex (String.sub s 2 (n - 2)) then
    Some (int_of_string s)
  else if n > 2 && (String.sub s 0 2 = "0b" || String.sub s 0 2 = "0B") && ok (fun c -> c = '0' || c = '1') (String.sub s 2 (n - 2))
  then Some (int_of_string s)
  else if ok dec s && n <= 9 then Some (int_of_string s)
  else None

let set_key (b : Model.build) k v =
  let x = match number v with Some x -> x | None -> bad "build: %s=%S is not a number" k v in
  let bool () = match x with 0 -> false | 1 -> true | _ -> bad "build: %s must be 0 or 1 (got %s)" k v in
  match k with
  | "fifo_depth" -> if x <> 8 && x <> 6 then bad "build: fifo_depth must be 8 or 6 (got %s)" v; { b with Model.fifo_depth = x }
  | "pkt_hw" -> if x < 0 || x > 7 then bad "build: pkt_hw must be 0-7 (got %s)" v; { b with Model.pkt_hw = x }
  | "shd_present" -> if x < 0 || x > 7 then bad "build: shd_present must be 0-7 (got %s)" v; { b with Model.shd_present = x }
  | "latch_present" -> { b with Model.latch_present = bool () }
  | "init_rtl" -> { b with Model.init_rtl = bool () }
  | "follow_rtl" -> { b with Model.follow_rtl = bool () }
  | "rec_depth_log2" -> if x <> 8 && x <> 9 then bad "build: rec_depth_log2 must be 8 or 9 (got %s)" v; { b with Model.rec_depth_log2 = x }
  | _ -> bad "build: unknown key %S" k

let split_kv tok =
  match String.index_opt tok '=' with
  | Some i -> (String.sub tok 0 i, String.sub tok (i + 1) (String.length tok - i - 1))
  | None -> bad "build: %S is not key=value" tok

let accept_build (b : Model.build) =
  (match Model.create ~build:b () with
   | _ -> ()
   | exception Invalid_argument m -> bad "build: Model.create refuses it (%s)" m);
  b

let build_of_tokens toks =
  let seen = Hashtbl.create 8 in
  let b =
    List.fold_left
      (fun b tok ->
         let k, v = split_kv tok in
         if Hashtbl.mem seen k then bad "build: key %s given twice" k;
         Hashtbl.replace seen k ();
         set_key b k v)
      Model.default_build toks
  in
  List.iter (fun k -> if not (Hashtbl.mem seen k) then bad "build: key %s missing" k) keys;
  accept_build b

let edit_build b s =
  let toks = List.filter (( <> ) "") (String.split_on_char ',' s) in
  accept_build (List.fold_left (fun b tok -> let k, v = split_kv tok in set_key b k v) b toks)

let rst_to_string = function Run -> "0" | Sync -> "1" | Low -> "L"

let op_to_string = function
  | None -> "-"
  | Some (o : Model.op) -> sp "%d.%03X.%04X" o.Model.typ o.Model.addr o.Model.data

let is_hex c = (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F')
let hexn what n s =
  if String.length s <> n || not (String.for_all is_hex s) then bad "%s %S is not %d hex digits" what s n;
  int_of_string ("0x" ^ s)

let op_of_string s =
  if s = "-" then None
  else
    match String.split_on_char '.' s with
    | [ t; a; d ] ->
      let typ = match t with "0" | "1" | "2" | "3" | "4" | "5" | "6" | "7" -> int_of_string t | _ -> bad "OP type %S is not 0-7" t in
      let addr = hexn "OP addr" 3 a in
      if addr > 0x3FF then bad "OP addr %S is above 3FF" a;
      Some { Model.typ; addr; data = hexn "OP data" 4 d }
    | _ -> bad "OP %S is not - or T.AAA.DDDD" s

let rst_of_string = function "0" -> Run | "1" -> Sync | "L" -> Low | s -> bad "R %S is not 0, 1 or L" s

(* S2-S5 on the rows; [line k] names row k in messages *)
let check_rows ~line (rows : row array) =
  let n = Array.length rows in
  if n < 1 then bad "no rows";
  if rows.(0).rst <> Low then bad "%s: row 0 must have R = L (the chip starts in reset, S2)" (line 0);
  (* state machine over blocks: low_seen, syncs in the current block; after = rows since the block ended *)
  let syncs = ref 0 and in_block = ref false and after = ref 2 in
  Array.iteri
    (fun k r ->
       if r.v < 0 || r.v > 0x1FFF then bad "%s: V out of range" (line k);
       (match r.op with
        | Some o when o.Model.typ < 0 || o.Model.typ > 7 || o.Model.addr < 0 || o.Model.addr > 0x3FF || o.Model.data < 0 || o.Model.data > 0xFFFF ->
          bad "%s: OP field out of range" (line k)
        | _ -> ());
       (match r.rst with
        | Low ->
          if !in_block && !syncs > 0 then bad "%s: R = L after a 1 row of the same reset block (S3)" (line k);
          in_block := true; syncs := 0
        | Sync ->
          if not !in_block then bad "%s: R = 1 not preceded by an L row (S3)" (line k);
          if !syncs >= 2 then bad "%s: a third R = 1 row in one reset block (S3: L rows, then exactly two 1 rows)" (line k);
          incr syncs
        | Run ->
          if !in_block then begin
            if !syncs <> 2 then bad "%s: the reset block ends after %d R = 1 rows, not 2 (S3)" (line k) !syncs;
            in_block := false; after := 0
          end
          else incr after);
       if r.rst <> Run && r.v <> 0 then bad "%s: V must be 0000 in a reset-block row (S4)" (line k);
       if r.rst = Run && !after < 2 && r.v <> 0 then bad "%s: V must be 0000 in cycles R and R+1 after a reset block (S4, RD-74)" (line k);
       if r.rst <> Run && r.op <> None then bad "%s: no OP in a reset-block row (S5, RD-64)" (line k))
    rows

let check t =
  if t.period <> 20 && t.period <> 25 then bad "period %d: 20 or 25" t.period;
  (match t.dout_preset with Some d when d < 0 || d > 0xFFFF -> bad "dout_preset %d: 0000-FFFF (4 hex digits)" d | _ -> ());
  ignore (accept_build t.build);
  check_rows ~line:(fun k -> sp "row %d" k) t.rows

let tokens l = List.filter (( <> ) "") (String.split_on_char ' ' (String.map (fun c -> if c = '\t' then ' ' else c) l))

let of_string text =
  let lines = String.split_on_char '\n' text in
  let header = ref false and sources = ref [] and period = ref None and build = ref None and nrows = ref None in
  let dout_preset = ref None in
  let rows = ref [] and lines_of_rows = ref [] and k = ref 0 in
  let rows_line = ref 0 in
  List.iteri
    (fun i raw ->
       let ln = i + 1 in
       let l = String.trim raw in
       let lbad fmt = Printf.ksprintf (fun m -> raise (Bad (sp "line %d: %s" ln m))) fmt in
       if l = "" || l.[0] = '#' then ()
       else if not !header then begin
         if l <> "lockstep stimulus 1" then lbad "the first line must be 'lockstep stimulus 1'";
         header := true
       end
       else
         match tokens l with
         | "source" :: _ ->
           if !nrows <> None then lbad "source after rows";
           sources := String.trim (String.sub l 6 (String.length l - 6)) :: !sources
         | [ "period"; p ] ->
           if !period <> None then lbad "period given twice";
           if !nrows <> None then lbad "period after rows";
           (match p with "20" -> period := Some 20 | "25" -> period := Some 25 | _ -> lbad "period %s: 20 or 25" p)
         | "build" :: toks ->
           if !build <> None then lbad "build given twice";
           if !nrows <> None then lbad "build after rows";
           (try build := Some (build_of_tokens toks) with Bad m -> lbad "%s" m)
         | "dout_preset" :: rest ->
           (* README H.2 (W4 checker fixes 2, ruling 38): at most once, before rows, exactly 4 hex digits *)
           if !dout_preset <> None then lbad "dout_preset given twice";
           if !nrows <> None then lbad "dout_preset after rows";
           (match rest with
            | [ d ] -> (try dout_preset := Some (hexn "dout_preset" 4 d) with Bad m -> lbad "%s" m)
            | _ -> lbad "dout_preset needs exactly one value of 4 hex digits")
         | [ "rows"; n ] ->
           if !nrows <> None then lbad "rows given twice";
           (match int_of_string_opt n with Some x when x >= 1 && String.for_all (fun c -> c >= '0' && c <= '9') n -> nrows := Some x | _ -> lbad "rows %S: a number >= 1" n);
           rows_line := ln
         | [ kk; r; v; op ] when !nrows <> None ->
           if int_of_string_opt kk <> Some !k || not (String.for_all (fun c -> c >= '0' && c <= '9') kk) then lbad "row number %S, expected %d" kk !k;
           (match !nrows with Some n when !k >= n -> lbad "more row lines than 'rows %d'" n | _ -> ());
           let row =
             try
               let rst = rst_of_string r in
               let vv = hexn "V" 4 v in
               if vv > 0x1FFF then bad "V %S is above 1FFF" v;
               { rst; v = vv; op = op_of_string op }
             with Bad m -> lbad "%s" m
           in
           rows := row :: !rows; lines_of_rows := ln :: !lines_of_rows; incr k
         | _ -> lbad "cannot read %S" l)
    lines;
  if not !header then bad "line 1: the first line must be 'lockstep stimulus 1'";
  let period = match !period with Some p -> p | None -> bad "no 'period' line" in
  let build = match !build with Some b -> b | None -> bad "no 'build' line" in
  let n = match !nrows with Some n -> n | None -> bad "no 'rows' line" in
  if !k <> n then bad "line %d: 'rows %d' but %d row lines" !rows_line n !k;
  let rows = Array.of_list (List.rev !rows) and lns = Array.of_list (List.rev !lines_of_rows) in
  let t = { sources = List.rev !sources; period; build; rows; dout_preset = !dout_preset } in
  check_rows ~line:(fun k -> sp "line %d" lns.(k)) rows;
  t

let read path = of_string (In_channel.with_open_bin path In_channel.input_all)

let to_string t =
  let b = Buffer.create ((24 * Array.length t.rows) + 512) in
  Buffer.add_string b "lockstep stimulus 1\n";
  List.iter (fun s -> Buffer.add_string b ("source " ^ s ^ "\n")) t.sources;
  Buffer.add_string b (sp "period %d\nbuild %s\n" t.period (build_to_string t.build));
  (match t.dout_preset with Some d -> Buffer.add_string b (sp "dout_preset %04X\n" d) | None -> ());
  Buffer.add_string b (sp "rows %d\n" (Array.length t.rows));
  Array.iteri (fun k r -> Buffer.add_string b (sp "%d %s %04X %s\n" k (rst_to_string r.rst) r.v (op_to_string r.op))) t.rows;
  Buffer.contents b

let write path t = Out_channel.with_open_bin path (fun oc -> Out_channel.output_string oc (to_string t))

let first_of_block t k = t.rows.(k).rst <> Run && (k = 0 || t.rows.(k - 1).rst = Run)
