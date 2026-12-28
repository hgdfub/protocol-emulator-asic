(* The protoemu 16-bit instruction encoding, defined once (design v1 §4 item 13; isa.md §5.9).
   Mirrors the class table of docs/specs/isa.md §5.2, which is regenerated from this module and checked
   (test/isa/regen52.sh). The legality predicates are data (type [pred]) with three interpreters:
   [eval], [render] and the functor [Gates]; see encoding.mli and hw/README.md section 10. *)

type kind =
  | Used
  | Reserved

type cls =
  { name : string
  ; kind : kind
  ; pattern : string
  }

type fields = (char * int) list

let cond_names =
  [| "TICK"; "TXNE"; "RXNF"; "EDGE"; "CHG" (* 0..4: WAIT only *)
   ; "ALWAYS"; "XZ"; "YZ"; "XNEY"; "P0"; "P1"; "P2"; "P3"; "BITC"; "J"; "K"; "SE0"; "CRCOK"
   ; "STUFFERR"; "PKTEOP"; "BAREEOP"; "UNDERRUN"; "OVERRUN"; "TOUT"; "EV0"; "EV1"; "EV2"; "EV3"
   ; "EV4"; "EV5"; "EV6"; "EV7"
  |]

let condition_index name =
  let rec go i =
    if i >= Array.length cond_names then invalid_arg ("Encoding.condition_index: unknown condition " ^ name)
    else if cond_names.(i) = name then i
    else go (i + 1)
  in
  go 0

(* CFGW is legal only at the firmware-writable configuration addresses (isa.md §2.15.3, §4.16). *)
let cfgw_fw = List.init 7 Fun.id @ List.init 7 (fun i -> i + 8)

(* ---- predicates as data ---- *)

type lit =
  | Dec of int
  | Bin of int

type cmp =
  | Eq
  | Ne
  | Le
  | Ge

type pred =
  | True
  | Cmp of cmp * char * lit
  | Bit of char * int * int
  | Mem of char * int list
  | Subset of char * char
  | Not of pred
  | And of pred list
  | Implies of pred * pred
  | Label of string * pred

let lit_value = function Dec n | Bin n -> n

let get (f : fields) c =
  match List.assoc_opt c f with
  | Some v -> v
  | None -> invalid_arg (Printf.sprintf "Encoding.eval: no field '%c'" c)

let rec eval p f =
  match p with
  | True -> true
  | Cmp (op, c, n) ->
    let v = get f c
    and n = lit_value n in
    (match op with Eq -> v = n | Ne -> v <> n | Le -> v <= n | Ge -> v >= n)
  | Bit (c, i, b) -> (get f c lsr i) land 1 = b
  | Mem (c, l) -> List.mem (get f c) l
  | Subset (a, b) -> get f a land lnot (get f b) = 0
  | Not p -> not (eval p f)
  | And l -> List.for_all (fun p -> eval p f) l
  | Implies (p, q) -> (not (eval p f)) || eval q f
  | Label (_, p) -> eval p f

let binary ~digits n = String.init digits (fun i -> if (n lsr (digits - 1 - i)) land 1 = 1 then '1' else '0')

let render ?(expand = false) ~width p =
  let lit c = function Dec n -> string_of_int n | Bin n -> binary ~digits:(width c) n in
  (* [top]: the whole predicate, an element of a top-level And, or the body of a top-level Label *)
  let rec go ~top p =
    match p with
    | True -> "—"
    | Cmp (op, c, n) ->
      let s = match op with Eq -> "=" | Ne -> "≠" | Le -> "≤" | Ge -> "≥" in
      Printf.sprintf "%c %s %s" c s (lit c n)
    | Bit (c, i, v) -> Printf.sprintf "%c%d = %d" c i v
    | Mem (c, l) -> Printf.sprintf "%c ∈ {%s}" c (String.concat ", " (List.map string_of_int l))
    | Subset (a, b) -> Printf.sprintf "%c ⊆ %c" a b
    | Not p -> "not (" ^ go ~top:false p ^ ")"
    | Implies (p, q) -> operand p ^ " ⇒ " ^ operand q
    | And [] -> "—"
    | And l -> String.concat (if top then "; " else " ∧ ") (List.map (go ~top) l)
    | Label (s, p) -> if expand then go ~top p else s
  and operand p =
    match p with
    | And (_ :: _) | Implies _ -> "(" ^ go ~top:false p ^ ")"
    | Label (_, q) when expand -> operand q
    | _ -> go ~top:false p
  in
  go ~top:true p

(* ---- the table ---- *)

let cond_edge = condition_index "EDGE"
let cond_chg = condition_index "CHG"
let eq0 c = Cmp (Eq, c, Dec 0)
let ne0 c = Cmp (Ne, c, Dec 0)

(* JMP, ASSERT, INBC: the frozen 26 conditions (design v1 §4 item 9, ruling S4) and ALWAYS. *)
let jcond = Cmp (Ge, 'c', Dec 5)
let side_set = Implies (eq0 'e', eq0 's')
let set_ok = And [ ne0 'm'; Subset ('v', 'm') ]

let wait_ok =
  And
    [ Cmp (Ne, 'm', Bin 0b11) (* timeout mode 11 is the reserved second-reload cube *)
    ; Label
        ( "operand rules"
        , And
            [ Implies (Cmp (Eq, 'c', Dec cond_edge), Bit ('o', 0, 0))
            ; Implies (Cmp (Eq, 'c', Dec cond_chg), Cmp (Ne, 'o', Bin 0))
            ; Implies (Not (Mem ('c', [ cond_edge; cond_chg ])), Cmp (Eq, 'o', Bin 0))
            ] )
    ]

let jmp_conds = List.filter (fun i -> eval jcond [ 'c', i ]) (List.init (Array.length cond_names) Fun.id)

(* (name, kind, pattern, legality) in the order of isa.md §5.2; no word is in two rows. *)
let table ~tw =
  if tw <> 7 && tw <> 8 then invalid_arg "Encoding: tw must be 7 or 8";
  let tgt = String.make (8 - tw) '0' ^ String.make tw 't' in
  [ "JMP", Used, "00iccccc" ^ tgt, jcond
  ; "WAIT", Used, "01iccccc0mmaoooo", wait_ok
  ; "WAIT.rsvTR2", Reserved, "01iccccc011xxxxx", True
  ; "INBC", Used, "01iccccc100essss", And [ jcond; side_set ]
  ; "INBC.rsv", Reserved, "01iccccc101xxxxx", True
  ; "ASSERT", Used, "01iccccc11kkkkkk", jcond
  ; "LDI", Used, "100rrnnnnnnnnnnn", True
  ; "ALU", Used, "101ppgnnnnnnnnnn", True
  ; "DJNZ", Used, "11000000" ^ tgt, True
  ; "DJNZ.Y", Reserved, "11000001" ^ tgt, True
  ; "CALL", Reserved, "11000010" ^ tgt, True
  ; "RET", Reserved, "1100001100000000", True
  ; "OUTB", Used, "110001000vvessss", side_set
  ; "OUTB.rsvWT", Reserved, "110001001xxxxxxx", True
  ; "INB", Used, "110001010vvessss", side_set
  ; "INB.rsvWT", Reserved, "110001011xxxxxxx", True
  ; "PULLPUSH", Used, "11000110drressss", side_set
  ; "EVTW", Used, "11000111mmmmmmmm", ne0 'm'
  ; "SETV", Used, "11001000mmmmvvvv", set_ok
  ; "SETD", Used, "11001001mmmmvvvv", set_ok
  ; "SETX", Used, "11001010mmmmvvvv", set_ok
  ; "SET.rsvK3", Reserved, "11001011xxxxxxxx", True
  ; "EVTS", Used, "11001100mmmmmmmm", ne0 'm'
  ; "EVTC", Used, "11001101mmmmmmmm", ne0 'm'
  ; "EXT", Used, "11001110000gnnnn", True
  ; "MOV", Used, "1100111100dddsss", And [ Cmp (Le, 'd', Dec 4); Cmp (Le, 's', Dec 5) ]
  ; "MOV.rsvSRC", Reserved, "1100111100ddd11s", Cmp (Le, 'd', Dec 4)
  ; "CFGW", Used, "110100000gaaaaaa", Label ("a firmware-writable", Mem ('a', cfgw_fw))
  ; "CFGR", Reserved, "110100001xxxxxxx", True
  ; "CTL", Used, "11010001b00sssss", And [ ne0 's'; Not (And [ Cmp (Eq, 'b', Dec 1); Bit ('s', 4, 1) ]) ]
  ; "CTL.rsv", Reserved, "110100011001xxxx", True
  ; "OUTCRC", Used, "110100100000nnnn", True
  ; "INIT", Used, "110100110000opvv", True
  ; "INITF.rsv", Reserved, "11010011rrrrxxxx", ne0 'r'
  ]

(* ---- the compiled layout ---- *)

type row =
  { cls : cls
  ; mask : int
  ; value : int
  ; field_pos : (char * (int * int)) list
  ; pred : pred
  }

let compile (name, kind, pattern, pred) =
  if String.length pattern <> 16 then invalid_arg ("Encoding: pattern length " ^ pattern);
  let mask = ref 0
  and value = ref 0
  and pos = ref [] in
  String.iteri
    (fun i ch ->
      let bit = 15 - i in
      match ch with
      | '0' -> mask := !mask lor (1 lsl bit)
      | '1' ->
        mask := !mask lor (1 lsl bit);
        value := !value lor (1 lsl bit)
      | 'a' .. 'z' ->
        (match List.assoc_opt ch !pos with
         | None -> pos := (ch, (bit, 1)) :: !pos
         | Some (msb, w) ->
           if bit <> msb - w then invalid_arg ("Encoding: non-contiguous field in " ^ pattern);
           pos := (ch, (msb, w + 1)) :: List.remove_assoc ch !pos)
      | _ -> invalid_arg ("Encoding: bad pattern char in " ^ pattern))
    pattern;
  { cls = { name; kind; pattern }; mask = !mask; value = !value; field_pos = List.rev !pos; pred }

let layout_cache = Hashtbl.create 2

let layout ~tw =
  match Hashtbl.find_opt layout_cache tw with
  | Some l -> l
  | None ->
    let l = List.map compile (table ~tw) in
    Hashtbl.add layout_cache tw l;
    l

let row ~tw name =
  match List.find_opt (fun r -> r.cls.name = name) (layout ~tw) with
  | Some r -> r
  | None -> invalid_arg ("Encoding.row: unknown class " ^ name)

let field_pos r f =
  match List.assoc_opt f r.field_pos with
  | Some p -> p
  | None -> invalid_arg (Printf.sprintf "Encoding.field_pos: %s has no field '%c'" r.cls.name f)

let fields_of r w =
  List.map (fun (ch, (msb, width)) -> ch, (w lsr (msb - width + 1)) land ((1 lsl width) - 1)) r.field_pos

(* ---- the gate interpreter ---- *)

module type Gate_ops = sig
  type t

  val width : t -> int
  val of_int : width:int -> int -> t
  val select : t -> int -> int -> t
  val ( &: ) : t -> t -> t
  val ( |: ) : t -> t -> t
  val ( ~: ) : t -> t
  val ( ==: ) : t -> t -> t
  val ( <: ) : t -> t -> t
  val vdd : t
  val gnd : t
end

module Gates (G : Gate_ops) = struct
  open G

  let word w =
    if width w <> 16 then invalid_arg (Printf.sprintf "Encoding.Gates: word of width %d, not 16" (width w))

  let field r f w =
    word w;
    let msb, wd = field_pos r f in
    select w msb (msb - wd + 1)

  let fixed r w =
    word w;
    if r.mask = 0 then vdd else (w &: of_int ~width:16 r.mask) ==: of_int ~width:16 r.value

  let const r f n =
    let _, wd = field_pos r f in
    if n < 0 || n >= 1 lsl wd
    then invalid_arg (Printf.sprintf "Encoding.Gates: %d does not fit field '%c' of %s" n f r.cls.name);
    of_int ~width:wd n

  let pred r w =
    let rec go p =
      match p with
      | True -> vdd
      | Cmp (op, f, n) ->
        let v = field r f w
        and k = const r f (lit_value n) in
        (match op with
         | Eq -> v ==: k
         | Ne -> ~:(v ==: k)
         | Le -> ~:(k <: v)
         | Ge -> ~:(v <: k))
      | Bit (f, i, b) ->
        let msb, wd = field_pos r f in
        if i < 0 || i >= wd || (b <> 0 && b <> 1)
        then invalid_arg (Printf.sprintf "Encoding.Gates: bit %d = %d of field '%c' of %s" i b f r.cls.name);
        (* the bit is selected from the word itself, not from a field slice: a slice of which only one bit
           is read is an unused-bits warning in the generated Verilog (hw/README.md section 15.7) *)
        let p = msb - wd + 1 + i in
        let v = select w p p in
        if b = 1 then v else ~:v
      | Mem (f, l) ->
        let v = field r f w in
        List.fold_left (fun acc n -> acc |: (v ==: const r f n)) gnd l
      | Subset (a, b) ->
        let va = field r a w
        and vb = field r b w in
        if width va <> width vb
        then invalid_arg (Printf.sprintf "Encoding.Gates: fields '%c' and '%c' of %s differ in width" a b r.cls.name);
        (va &: ~:vb) ==: of_int ~width:(width va) 0
      | Not p -> ~:(go p)
      | And l -> List.fold_left (fun acc p -> acc &: go p) vdd l
      | Implies (p, q) -> ~:(go p) |: go q
      | Label (_, p) -> go p
    in
    word w;
    go r.pred

  let member r w = fixed r w &: pred r w
end

(* ---- decoding and encoding ---- *)

let classes ~tw = List.map (fun r -> r.cls) (layout ~tw)

let decode ~tw w =
  if w < 0 || w > 0xFFFF then invalid_arg "Encoding.decode: not a 16-bit word";
  List.find_map
    (fun r ->
      if w land r.mask = r.value
      then (
        let f = fields_of r w in
        if eval r.pred f then Some (r.cls, f) else None)
      else None)
    (layout ~tw)

let encode ~tw name f =
  let r =
    match List.find_opt (fun r -> r.cls.name = name) (layout ~tw) with
    | Some r -> r
    | None -> invalid_arg ("Encoding.encode: unknown class " ^ name)
  in
  let w =
    List.fold_left
      (fun acc (ch, (msb, width)) ->
        let v =
          match List.assoc_opt ch f with
          | Some v -> v
          | None -> invalid_arg (Printf.sprintf "Encoding.encode: %s needs field '%c'" name ch)
        in
        if v < 0 || v >= 1 lsl width
        then invalid_arg (Printf.sprintf "Encoding.encode: %s field '%c'=%d out of range" name ch v);
        acc lor (v lsl (msb - width + 1)))
      r.value r.field_pos
  in
  match decode ~tw w with
  | Some (c', _) when c'.name = name -> w
  | _ -> invalid_arg (Printf.sprintf "Encoding.encode: %s with these fields is not a legal word" name)
