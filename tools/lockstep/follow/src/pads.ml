(* "follow stimulus 1" (docs/plans/w4-h-v2/README.md section 4). Role 乙, 2026-11-21. *)

type expect = { retire : int array; ops : int; types : int list }

type t = {
  sources : string list;
  period : int;
  expect : expect option;
  rst_n : int array;
  ui : int array;
  uio : int array;
}

exception Bad of string

let sp = Printf.sprintf
let bad fmt = Printf.ksprintf (fun m -> raise (Bad m)) fmt
let length t = Array.length t.rst_n
let v_pads t k = ((t.uio.(k) land 0xFF) lsl 5) lor (t.ui.(k) land 0x1F)
let sck t k = (t.ui.(k) lsr 7) land 1
let cs_n t k = (t.ui.(k) lsr 6) land 1

let hex2 s =
  let ok c = (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F') in
  if String.length s = 2 && String.for_all ok s then int_of_string ("0x" ^ s) else bad "%S is not 2 hex digits" s

let num s =
  if s <> "" && String.length s <= 9 && String.for_all (fun c -> c >= '0' && c <= '9') s then int_of_string s
  else bad "%S is not a decimal number" s

let expect_of_tokens toks =
  let retire = ref None and ops = ref None and types = ref None in
  List.iter
    (fun tok ->
       match String.index_opt tok '=' with
       | None -> bad "expect: %S is not key=value" tok
       | Some i ->
         let k = String.sub tok 0 i and v = String.sub tok (i + 1) (String.length tok - i - 1) in
         let ints () = if v = "" then [] else List.map num (String.split_on_char ',' v) in
         (match k with
          | "retire" ->
            let l = ints () in
            if List.length l <> 3 then bad "expect: retire needs 3 numbers";
            retire := Some (Array.of_list l)
          | "ops" -> ops := Some (num v)
          | "types" ->
            (* any decimal numbers (docs/plans/w4-h-v2/README.md 10, amendment 5): a listed type that is never
               observed, type 7 included, is FOLLOW EXPECT FAIL and RESULT INVALID, not a pad-file error *)
            let l = ints () in
            types := Some l
          | _ -> bad "expect: unknown key %S" k))
    toks;
  match !retire, !ops, !types with
  | Some retire, Some ops, Some types -> { retire; ops; types }
  | _ -> bad "expect: retire, ops and types are all required"

let of_string text =
  let lines = String.split_on_char '\n' text in
  let sources = ref [] and period = ref None and expect = ref None and total = ref None in
  let rows = ref [] and nrows = ref 0 in
  let header = ref false in
  List.iteri
    (fun i l ->
       let lbad fmt = Printf.ksprintf (fun m -> raise (Bad (sp "line %d: %s" (i + 1) m))) fmt in
       let l = if String.length l > 0 && l.[String.length l - 1] = '\r' then String.sub l 0 (String.length l - 1) else l in
       if not !header then begin
         if l <> "follow stimulus 1" then lbad "the first line must be 'follow stimulus 1'";
         header := true
       end
       else if String.trim l = "" then ()
       else
         let toks = List.filter (( <> ) "") (String.split_on_char ' ' l) in
         try
           match toks with
           | "source" :: _ ->
             if !total <> None then lbad "source after pads";
             sources := (if String.length l > 7 then String.sub l 7 (String.length l - 7) else "") :: !sources
           | [ "period"; p ] ->
             if !period <> None then lbad "period given twice";
             if !total <> None then lbad "period after pads";
             (match p with "20" -> period := Some 20 | "25" -> period := Some 25 | _ -> lbad "period %s: 20 or 25" p)
           | "expect" :: r ->
             if !expect <> None then lbad "expect given twice";
             if !total <> None then lbad "expect after pads";
             expect := Some (expect_of_tokens r)
           | [ "pads"; n ] ->
             if !total <> None then lbad "pads given twice";
             let n = num n in
             if n < 1 then lbad "pads %d: at least 1" n;
             total := Some n
           | [ c; r; u; o ] when !total <> None ->
             let c = num c in
             if c < 1 then lbad "count %d: at least 1" c;
             let r = match r with "0" -> 0 | "1" -> 1 | _ -> lbad "rst_n %S is not 0 or 1" r in
             let u = hex2 u and o = hex2 o in
             if !nrows = 0 && r <> 0 then lbad "row 0 must have rst_n = 0 (the chip starts in reset)";
             rows := (c, r, u, o) :: !rows;
             nrows := !nrows + c
           | _ -> lbad "unrecognised line %S" l
         with Bad m when not (String.length m > 5 && String.sub m 0 5 = "line ") -> lbad "%s" m)
    lines;
  if not !header then bad "empty file";
  let n = match !total with Some n -> n | None -> bad "no pads line" in
  if !nrows <> n then bad "pads %d but the rows give %d cycles" n !nrows;
  let rst_n = Array.make n 0 and ui = Array.make n 0 and uio = Array.make n 0 in
  let k = ref 0 in
  List.iter
    (fun (c, r, u, o) ->
       for _ = 1 to c do rst_n.(!k) <- r; ui.(!k) <- u; uio.(!k) <- o; incr k done)
    (List.rev !rows);
  { sources = List.rev !sources; period = (match !period with Some p -> p | None -> bad "no period line"); expect = !expect;
    rst_n; ui; uio }

let read path =
  let ic = open_in_bin path in
  let s = really_input_string ic (in_channel_length ic) in
  close_in ic;
  of_string s

let to_string t =
  let b = Buffer.create (64 * 1024) in
  Buffer.add_string b "follow stimulus 1\n";
  List.iter (fun s -> Buffer.add_string b ("source " ^ s ^ "\n")) t.sources;
  Buffer.add_string b (sp "period %d\n" t.period);
  (match t.expect with
   | Some e ->
     Buffer.add_string b
       (sp "expect retire=%s ops=%d types=%s\n" (String.concat "," (List.map string_of_int (Array.to_list e.retire))) e.ops
          (String.concat "," (List.map string_of_int e.types)))
   | None -> ());
  let n = length t in
  Buffer.add_string b (sp "pads %d\n" n);
  let k = ref 0 in
  while !k < n do
    let j = ref !k in
    while !j + 1 < n && t.rst_n.(!j + 1) = t.rst_n.(!k) && t.ui.(!j + 1) = t.ui.(!k) && t.uio.(!j + 1) = t.uio.(!k) do incr j done;
    Buffer.add_string b (sp "%d %d %02x %02x\n" (!j - !k + 1) t.rst_n.(!k) t.ui.(!k) t.uio.(!k));
    k := !j + 1
  done;
  Buffer.contents b

let write path t =
  let oc = open_out_bin path in
  output_string oc (to_string t);
  close_out oc

module B = struct
  module P = Hif_ref.Spi_pins

  type b = {
    period : int;
    sources : string list;
    mutable rows : (int * int * int) list;  (* rst_n, ui, uio; newest first *)
    mutable pins : P.pin list;
    mutable n : int;
    mutable vp : int;
    mutable hook : (int -> int -> int) option;
  }

  let create ?(period = 20) ?(sources = []) () = { period; sources; rows = []; pins = []; n = 0; vp = 0; hook = None }
  let set_pin_hook b f = b.hook <- Some f
  let set_vpins b v = b.vp <- v land 0x1FFF
  let vpins b = b.vp

  let push b ~rst_n (p : P.pin) =
    (match b.hook with Some f -> b.vp <- f b.n b.vp land 0x1FFF | None -> ());
    let bit x = if x then 1 else 0 in
    let ui = (bit p.P.sck lsl 7) lor (bit p.P.cs_n lsl 6) lor (bit p.P.mosi lsl 5) lor (b.vp land 0x1F) in
    b.rows <- (rst_n, ui, (b.vp lsr 5) land 0xFF) :: b.rows;
    b.pins <- p :: b.pins;
    b.n <- b.n + 1

  let reset b ~low = for _ = 1 to low do push b ~rst_n:0 P.idle done
  let idle b k = for _ = 1 to k do push b ~rst_n:1 P.idle done

  let frame ?(timing = P.default_timing) ?(partial = []) b bytes =
    (match P.validate timing with Ok () -> () | Error e -> invalid_arg ("Pads.B.frame: timing violates A.2.2: " ^ e));
    idle b timing.P.t_csw;
    let t0 = b.n in
    let w, edges = P.frame_wave timing (P.bits_of ~bytes ~partial) in
    Array.iter (fun p -> push b ~rst_n:1 p) w;
    Array.map (fun e -> e + t0) edges

  let rows b = b.n
  let pins b = Array.of_list (List.rev b.pins)

  let to_pads ?expect b =
    let r = Array.of_list (List.rev b.rows) in
    { sources = b.sources; period = b.period; expect; rst_n = Array.map (fun (x, _, _) -> x) r; ui = Array.map (fun (_, x, _) -> x) r;
      uio = Array.map (fun (_, _, x) -> x) r }
end
