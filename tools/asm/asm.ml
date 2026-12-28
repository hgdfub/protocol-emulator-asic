(* The protoemu assembler: isa.md §5.10 (draft: docs/plans/2026-09-29-isa-draft/03-instructions-encoding.md).

   lex      every source line into tokens;
   pass 1   macro definitions and invocations (token-level substitution; labels local to each expansion),
            addresses (every instruction statement is exactly one word), labels, .define, wrap markers,
            .config;
   pass 2   operands, expressions and range checks; every word is built by Protoemu_isa.Encoding.encode
            from named fields (design v1 §4 item 13: the encoding is defined once), and the class the word
            decodes to decides the reserved-row check;
   pass 3   configuration records, and the warnings that need the configuration or the control flow.

   No bit position of the instruction word appears here. What does appear is the value of a single field
   where the encoding library leaves its composition to the user: the side-set nibble (§4.1.2 rule 5), the
   WAIT EDGE operand (§4.3), the imm10 two's complement (§4.7), and the intended layouts of the reserved
   rows WAIT.rsvTR2 and CFGR (§4.20), whose bits hw/isa leaves unassigned ('x'). *)

module E = Protoemu_isa.Encoding

(* ---------------------------------------------------------------------------------------------- *)
(* Public types *)

type loc =
  { file : string
  ; line : int
  }

type kind =
  | E_syntax
  | E_symbol
  | E_range
  | E_illegal
  | E_reserved
  | E_cfgw
  | E_too_long
  | E_macro
  | E_recursion
  | E_directive
  | W_outb_overwrite
  | W_inbc
  | W_sideset_outb
  | W_outcrc_packet
  | W_outcrc_width
  | W_toggle
  | W_wait_form
  | W_assert_always
  | W_jmp_slot

let kind_name = function
  | E_syntax -> "syntax"
  | E_symbol -> "symbol"
  | E_range -> "range"
  | E_illegal -> "illegal-word"
  | E_reserved -> "reserved-row"
  | E_cfgw -> "cfgw-not-writable"
  | E_too_long -> "too-long"
  | E_macro -> "macro"
  | E_recursion -> "macro-recursion"
  | E_directive -> "directive"
  | W_outb_overwrite -> "outb-before-emission"
  | W_inbc -> "inbc-consumes-tick"
  | W_sideset_outb -> "sideset-on-outb-bit"
  | W_outcrc_packet -> "outcrc-in-packet-mode"
  | W_outcrc_width -> "outcrc-width"
  | W_toggle -> "toggle-limit"
  | W_wait_form -> "wait-form"
  | W_assert_always -> "assert-always"
  | W_jmp_slot -> "jmp-in-timeout-slot"

let is_error = function
  | E_syntax | E_symbol | E_range | E_illegal | E_reserved | E_cfgw | E_too_long | E_macro | E_recursion
  | E_directive -> true
  | W_outb_overwrite | W_inbc | W_sideset_outb | W_outcrc_packet | W_outcrc_width | W_toggle | W_wait_form
  | W_assert_always | W_jmp_slot -> false

type diag =
  { where : loc
  ; kind : kind
  ; msg : string
  }

let format_diag d =
  Printf.sprintf "%s:%d: %s: [%s] %s" d.where.file d.where.line
    (if is_error d.kind then "error" else "warning")
    (kind_name d.kind) d.msg

type options =
  { tw : int
  ; prog_depth : int
  ; r : float
  ; enabled_reserved : string list
  }

let default_options = { tw = 8; prog_depth = 256; r = 0.8; enabled_reserved = [] }

type word =
  { addr : int
  ; value : int
  ; cls : string
  ; src : loc
  ; chain : (string * loc) list
  ; text : string
  }

type record =
  | Rec_wrap_target of int
  | Rec_wrap of int
  | Rec_config of
      { name : string
      ; addr : int
      ; value : int
      }

type node =
  | Instr of
      { mnemonic : string
      ; alias : bool
      }
  | Label of string
  | Define of string
  | Wrap_target
  | Wrap
  | Config of string
  | Macro_def of string
  | Expansion of
      { name : string
      ; body : node list
      }

type program =
  { name : string
  ; opts : options
  ; words : word list
  ; records : record list
  ; nodes : node list
  ; warnings : diag list
  }

type counter = (node -> int) -> node -> int

type count_row =
  { program : string
  ; total : int
  ; per_class : (string * int) list
  ; macro_expansions : int
  ; reserved_used : int
  ; budget : int
  ; headroom : int
  ; row_opts : options
  }

type calibration =
  { cal_program : string
  ; expected : int
  ; counted : int
  ; emitted : int
  ; cal_ok : bool
  }

exception Fail of diag

let fail where kind fmt = Printf.ksprintf (fun msg -> raise (Fail { where; kind; msg })) fmt
let lc = String.lowercase_ascii
let uc = String.uppercase_ascii

(* ---------------------------------------------------------------------------------------------- *)
(* Tables from the draft that are not instruction encoding *)

(* Per-core configuration map, Programmer model §2.15.3: name and address. Which addresses CFGW may
   write (FW) is encoding legality and lives only in hw/isa (Encoding.cfgw_fw, §4.16). *)
let config_map =
  [ "SHIFT_CTL", 0x00
  ; "T_CFG", 0x01
  ; "NCO_PER_L", 0x02
  ; "NCO_PER_H", 0x03
  ; "NCO_H_L", 0x04
  ; "NCO_H_H", 0x05
  ; "NCO_CTL", 0x06
  ; "BE_CTL", 0x08
  ; "CRC_POLY", 0x09
  ; "CRC_INIT", 0x0A
  ; "CRC_XOROUT", 0x0B
  ; "CRC_RESID", 0x0C
  ; "BE_FMT", 0x0D
  ; "PKT_CTL", 0x0E
  ; "WRAP", 0x10
  ; "VPIN_IN", 0x11
  ; "VPIN_OD", 0x12
  ; "BE_PINS", 0x13
  ; "PKT_CFG", 0x14
  ; "CORE_OPT", 0x15
  ; "SHADOW_A", 0x18
  ; "SHADOW_EL", 0x19
  ]

let config_lookup n = List.find_opt (fun (name, _) -> name = uc n) config_map
let fw_writable a = List.mem a E.cfgw_fw

(* Configuration fields the warnings read (§2.15.3, §6.3): BE_CTL TX_EN [0]; BE_PINS VP_A [1:0],
   PKT_MODE [5]; BE_FMT CRC_W [9:6] (width - 1). *)
let be_pins_addr = 0x13
let be_ctl_addr = 0x08
let be_fmt_addr = 0x0D
let be_pins_vp_a v = v land 0x3
let be_ctl_tx_en v = v land 0x1 <> 0
let be_pins_pkt_mode v = v land 0x20 <> 0
let be_fmt_crc_width v = ((v lsr 6) land 0xF) + 1

(* CTL strobe names (§4.17): bank, bit of s *)
let ctl_strobes =
  [ "CLR_UNDERRUN", (0, 0)
  ; "CLR_OVERRUN", (0, 1)
  ; "CLR_ISR", (0, 2)
  ; "CLR_OSR", (0, 3)
  ; "CLR_PKT", (0, 4)
  ; "CRC_INIT", (1, 0)
  ; "BE_RESET", (1, 1)
  ; "PKT_TX_START", (1, 2)
  ; "PKT_TX_END", (1, 3)
  ]

(* Condition indices come from hw/isa by name. *)
let cond_index name =
  let u = uc name in
  let rec go i =
    if i >= Array.length E.cond_names then None else if E.cond_names.(i) = u then Some i else go (i + 1)
  in
  go 0

let cond_of name =
  match cond_index name with
  | Some i -> i
  | None -> invalid_arg ("Asm: hw/isa has no condition " ^ name)

let c_tick = cond_of "TICK"
let c_edge = cond_of "EDGE"
let c_chg = cond_of "CHG"
let c_always = cond_of "ALWAYS"

let mnemonics =
  [ "JMP"; "NOP"; "WAIT"; "ANCHOR"; "DELAY"; "PARK"; "INBC"; "ASSERT"; "FAIL"; "LDI"; "ADD"; "SUB"; "AND"
  ; "XOR"; "NOT"; "INC"; "DEC"; "DJNZ"; "OUTB"; "INB"; "PULL"; "PUSH"; "EVTW"; "EVTS"; "EVTC"; "SETV"
  ; "SETD"; "SETX"; "EXT"; "MOV"; "CFGW"; "CTL"; "OUTCRC"; "INIT"
  ; (* reserved rows (§4.20), rejected unless the build enables them *)
    "CALL"; "RET"; "CFGR"
  ]

(* the rows of the §5.10.3 alias table *)
let is_alias mn nops =
  match mn with
  | "NOP" | "ANCHOR" | "DELAY" | "PARK" | "FAIL" | "NOT" | "INC" | "DEC" | "PULL" | "PUSH" | "ADD" | "SUB"
  | "AND" | "XOR" -> true
  | "JMP" -> nops = 1
  | _ -> false

(* ---------------------------------------------------------------------------------------------- *)
(* Lexer *)

type tok =
  | Id of string
  | Num of int
  | P of string

let show_tok = function
  | Id s -> s
  | Num n -> string_of_int n
  | P p -> "'" ^ p ^ "'"

let parse_number where lit =
  let bad () = fail where E_syntax "bad number %s" lit in
  let digits base s =
    if s = "" then bad ();
    String.fold_left
      (fun acc ch ->
        let d =
          match ch with
          | '0' .. '9' -> Char.code ch - Char.code '0'
          | 'a' .. 'f' -> Char.code ch - Char.code 'a' + 10
          | 'A' .. 'F' -> Char.code ch - Char.code 'A' + 10
          | _ -> bad ()
        in
        if d >= base then bad ();
        let v = (acc * base) + d in
        if v > 0xFFFF_FFFF then fail where E_range "number %s does not fit in 32 bits" lit;
        v)
      0 s
  in
  let n = String.length lit in
  let prefix = if n > 2 then lc (String.sub lit 0 2) else "" in
  if prefix = "0x" then digits 16 (String.sub lit 2 (n - 2))
  else if prefix = "0b" then digits 2 (String.sub lit 2 (n - 2))
  else digits 10 lit

let is_id_start c = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c = '_'
let is_id_char c = is_id_start c || (c >= '0' && c <= '9')

(* ';' starts a comment. U+2212 (the minus sign of the draft's examples) is read as '-'. *)
let lex where s =
  let n = String.length s in
  let rec go i acc =
    if i >= n then List.rev acc
    else (
      let c = s.[i] in
      if c = ';' then List.rev acc
      else if c = ' ' || c = '\t' || c = '\r' then go (i + 1) acc
      else if is_id_char c then (
        let j = ref i in
        while !j < n && is_id_char s.[!j] do
          incr j
        done;
        let w = String.sub s i (!j - i) in
        go !j ((if is_id_start c then Id w else Num (parse_number where w)) :: acc))
      else if i + 1 < n && (String.sub s i 2 = "<<" || String.sub s i 2 = ">>") then
        go (i + 2) (P (String.sub s i 2) :: acc)
      else if i + 2 < n && String.sub s i 3 = "\xE2\x88\x92" then go (i + 3) (P "-" :: acc)
      else if String.contains ",:#!|=()+-*/&^~." c then go (i + 1) (P (String.make 1 c) :: acc)
      else fail where E_syntax "unexpected character %C" c)
  in
  go 0 []

(* ---------------------------------------------------------------------------------------------- *)
(* Expressions (§5.10.1): literals, symbols, + - * / & | ^ ~ << >> and parentheses, 32-bit signed *)

type expr =
  | Lit of int
  | Sym of string
  | Neg of expr
  | Lnot of expr
  | Bin of string * expr * expr

let parse_expr where toks =
  let binary ops next toks =
    let lhs, rest = next toks in
    let rec more lhs = function
      | P op :: rest when List.mem op ops ->
        let rhs, rest = next rest in
        more (Bin (op, lhs, rhs)) rest
      | rest -> lhs, rest
    in
    more lhs rest
  in
  let rec e_or t = binary [ "|" ] e_xor t
  and e_xor t = binary [ "^" ] e_and t
  and e_and t = binary [ "&" ] e_shift t
  and e_shift t = binary [ "<<"; ">>" ] e_add t
  and e_add t = binary [ "+"; "-" ] e_mul t
  and e_mul t = binary [ "*"; "/" ] e_unary t
  and e_unary = function
    | P "-" :: r ->
      let e, r = e_unary r in
      Neg e, r
    | P "~" :: r ->
      let e, r = e_unary r in
      Lnot e, r
    | P "+" :: r -> e_unary r
    | t -> e_atom t
  and e_atom = function
    | Num n :: r -> Lit n, r
    | Id s :: r -> Sym s, r
    | P "(" :: r ->
      (match e_or r with
       | e, P ")" :: r -> e, r
       | _ -> fail where E_syntax "missing ')'")
    | [] -> fail where E_syntax "expected an expression"
    | t :: _ -> fail where E_syntax "unexpected %s in an expression" (show_tok t)
  in
  match e_or toks with
  | e, [] -> e
  | _, t :: _ -> fail where E_syntax "unexpected %s after an expression" (show_tok t)

let wrap32 x = ((x + 0x8000_0000) land 0xFFFF_FFFF) - 0x8000_0000

let rec eval where (lookup : loc -> string -> int) e =
  match e with
  | Lit n -> wrap32 n
  | Sym s -> lookup where s
  | Neg e -> wrap32 (-eval where lookup e)
  | Lnot e -> wrap32 (lnot (eval where lookup e))
  | Bin (op, a, b) ->
    let a = eval where lookup a in
    let b = eval where lookup b in
    let shift () = if b < 0 || b > 31 then fail where E_range "shift count %d is outside 0..31" b in
    wrap32
      (match op with
       | "+" -> a + b
       | "-" -> a - b
       | "*" -> a * b
       | "/" -> if b = 0 then fail where E_range "division by zero" else a / b
       | "&" -> a land b
       | "|" -> a lor b
       | "^" -> a lxor b
       | "<<" ->
         shift ();
         a lsl b
       | ">>" ->
         shift ();
         a asr b
       | _ -> fail where E_syntax "unknown operator %s" op)

(* ---------------------------------------------------------------------------------------------- *)
(* Pass 1: lines, macros, labels, directives, addresses *)

type chain = (string * loc) list

type sline =
  { toks : tok list
  ; lloc : loc
  ; ltext : string
  ; lchain : chain
  }

type macro =
  { mparams : string list
  ; mbody : sline list
  }

(* an instruction statement, one word *)
type stmt =
  { mn : string
  ; ops : tok list list
  ; sloc : loc
  ; stext : string
  ; schain : chain
  ; saddr : int
  }

type sym =
  | S_label of int
  | S_define of expr * loc

type pending =
  | P_wrap_target of int * loc
  | P_wrap of int
  | P_config of string * int * expr * loc

type state =
  { o : options
  ; syms : (string, sym) Hashtbl.t
  ; macros : (string, macro) Hashtbl.t
  ; mutable pc : int
  ; mutable stmts : stmt list (* reversed *)
  ; mutable pend : pending list (* reversed *)
  ; mutable evaluating : string list
  ; mutable nexp : int
  ; mutable wt_seen : bool
  ; mutable w_seen : bool
  }

let chain_string ch =
  String.concat " < " (List.map (fun (n, (l : loc)) -> Printf.sprintf "%s at %s:%d" n l.file l.line) ch)

(* an error on a line inside a macro expansion names the invocation chain *)
let in_chain ch where f =
  try f () with
  | Fail d when ch <> [] && d.where = where ->
    raise (Fail { d with msg = Printf.sprintf "%s (in macro %s)" d.msg (chain_string ch) })

let split_on sep toks =
  let rec go cur acc = function
    | [] -> List.rev (List.rev cur :: acc)
    | t :: r when t = sep -> go [] (List.rev cur :: acc) r
    | t :: r -> go (t :: cur) acc r
  in
  go [] [] toks

(* comma-separated operands (commas inside parentheses do not split) *)
let operands where toks =
  if toks = [] then []
  else (
    let rec go depth cur acc = function
      | [] -> List.rev (List.rev cur :: acc)
      | P "," :: r when depth = 0 -> go depth [] (List.rev cur :: acc) r
      | (P "(" as t) :: r -> go (depth + 1) (t :: cur) acc r
      | (P ")" as t) :: r -> go (depth - 1) (t :: cur) acc r
      | t :: r -> go depth (t :: cur) acc r
    in
    let ops = go 0 [] [] toks in
    if List.mem [] ops then fail where E_syntax "empty operand";
    ops)

let define st where name sym =
  if Hashtbl.mem st.syms name then fail where E_symbol "symbol %s is already defined" name;
  Hashtbl.replace st.syms name sym

let directive st l d args =
  let where = l.lloc in
  let no_args () =
    match args with
    | [] -> ()
    | t :: _ -> fail where E_syntax "unexpected %s after .%s" (show_tok t) d
  in
  match d with
  | "define" ->
    (match args with
     | Id n :: (_ :: _ as e) ->
       define st where n (S_define (parse_expr where e, where));
       Define n
     | _ -> fail where E_directive ".define needs a name and an expression")
  | "wrap_target" ->
    no_args ();
    if st.wt_seen then fail where E_directive "a second .wrap_target (a core has one loop)";
    st.wt_seen <- true;
    st.pend <- P_wrap_target (st.pc, where) :: st.pend;
    Wrap_target
  | "wrap" ->
    no_args ();
    if st.w_seen then fail where E_directive "a second .wrap (a core has one loop)";
    if st.pc = 0 then fail where E_directive ".wrap before any instruction";
    st.w_seen <- true;
    st.pend <- P_wrap (st.pc - 1) :: st.pend;
    Wrap
  | "config" ->
    (match args with
     | Id n :: P "," :: (_ :: _ as e) ->
       (match config_lookup n with
        | Some (name, a) ->
          st.pend <- P_config (name, a, parse_expr where e, where) :: st.pend;
          Config name
        | None ->
          fail where E_directive "unknown per-core configuration register %s (Programmer model §2.15.3)" n)
     | _ -> fail where E_directive ".config needs NAME, expr")
  | "macro" -> fail where E_macro ".macro must start its line"
  | "endm" -> fail where E_macro ".endm without .macro"
  | _ -> fail where E_directive "unknown directive .%s" d

let statement st l m args =
  let where = l.lloc in
  let mn = uc m in
  if not (List.mem mn mnemonics) then fail where E_syntax "unknown mnemonic or macro %s" m;
  if st.pc >= st.o.prog_depth then
    fail where E_too_long "program longer than PROG_DEPTH = %d words" st.o.prog_depth;
  let ops = operands where args in
  st.stmts <- { mn; ops; sloc = where; stext = l.ltext; schain = l.lchain; saddr = st.pc } :: st.stmts;
  st.pc <- st.pc + 1;
  Instr { mnemonic = mn; alias = is_alias mn (List.length ops) }

let define_macro st l args rest =
  let where = l.lloc in
  let name, ptoks =
    match args with
    | Id n :: p -> n, p
    | _ -> fail where E_macro ".macro needs a name"
  in
  if Hashtbl.mem st.macros name then fail where E_macro "macro %s is already defined" name;
  if List.mem (uc name) mnemonics then fail where E_macro "macro name %s is a mnemonic" name;
  let params =
    List.map
      (function
        | [ Id p ] -> p
        | _ -> fail where E_macro "macro parameters must be identifiers")
      (operands where ptoks)
  in
  let rec no_dups = function
    | [] -> ()
    | p :: r ->
      if List.mem p r then fail where E_macro "parameter %s given twice" p;
      no_dups r
  in
  no_dups params;
  let rec body acc = function
    | [] -> fail where E_macro ".macro %s has no .endm" name
    | b :: r ->
      (match b.toks with
       | P "." :: Id d :: tail when lc d = "endm" ->
         if tail <> [] then fail b.lloc E_syntax "unexpected text after .endm";
         List.rev acc, r
       | P "." :: Id d :: _ when lc d = "macro" -> fail b.lloc E_macro "a .macro inside the body of %s" name
       | _ -> body (b :: acc) r)
  in
  let mbody, rest = body [] rest in
  Hashtbl.replace st.macros name { mparams = params; mbody };
  name, rest

let rec process_lines st = function
  | [] -> []
  | l :: rest ->
    (match l.toks with
     | P "." :: Id d :: args when lc d = "macro" ->
       let name, rest = define_macro st l args rest in
       Macro_def name :: process_lines st rest
     | _ ->
       let nodes = in_chain l.lchain l.lloc (fun () -> process_line st l) in
       nodes @ process_lines st rest)

and process_line st l =
  let where = l.lloc in
  let labels, toks =
    match l.toks with
    | Id n :: P ":" :: rest ->
      (* a label's value is the address of the next emitted word *)
      define st where n (S_label st.pc);
      [ Label n ], rest
    | toks -> [], toks
  in
  labels
  @
  match toks with
  | [] -> []
  | P "." :: Id d :: args -> [ directive st l (lc d) args ]
  | Id m :: args ->
    (match Hashtbl.find_opt st.macros m with
     | Some mac -> [ expand st l m mac args ]
     | None -> [ statement st l m args ])
  | t :: _ -> fail where E_syntax "unexpected %s" (show_tok t)

and expand st l name mac args =
  let where = l.lloc in
  if List.exists (fun (n, _) -> n = name) l.lchain then fail where E_recursion "macro %s invokes itself" name;
  let argv = operands where args in
  if List.length argv <> List.length mac.mparams then
    fail where E_macro "macro %s takes %d argument(s), %d given" name (List.length mac.mparams)
      (List.length argv);
  st.nexp <- st.nexp + 1;
  let k = st.nexp in
  let binding = List.combine mac.mparams argv in
  let locals =
    List.filter_map
      (fun b ->
        match b.toks with
        | Id n :: P ":" :: _ -> Some n
        | _ -> None)
      mac.mbody
  in
  (* '@' cannot occur in a source identifier, so a renamed local label cannot collide *)
  let subst =
    List.concat_map (function
      | Id s as t ->
        (match List.assoc_opt s binding with
         | Some a -> a
         | None -> if List.mem s locals then [ Id (Printf.sprintf "%s@%d" s k) ] else [ t ])
      | t -> [ t ])
  in
  let chain = (name, where) :: l.lchain in
  let body = List.map (fun b -> { b with toks = subst b.toks; lchain = chain }) mac.mbody in
  Expansion { name; body = process_lines st body }

(* ---------------------------------------------------------------------------------------------- *)
(* Pass 2: operands and words *)

type flow =
  | Seq (* next(p) *)
  | Jump of int (* always the target *)
  | Branch of int (* target or next(p) *)
  | Skip of bool * bool (* WAIT with a slot: met path to next(next(p)) possible, timeout path to next(p) possible *)
  | Stop (* never falls through (PARK, RET) *)

type meta =
  { flow : flow
  ; pins : int list (* vpins written directly by SET or side-set *)
  ; outb : int option (* OUTB data vpin *)
  ; ss : (int * int) option (* side-set vpin, kind (0 OUT, 1 OE) *)
  ; outcrc : int option (* OUTCRC width *)
  ; tick_wait : int option (* WAIT TICK (not inverted): its timeout mode m *)
  }

let meta0 = { flow = Seq; pins = []; outb = None; ss = None; outcrc = None; tick_wait = None }

let rec lookup st where name =
  match Hashtbl.find_opt st.syms name with
  | None -> fail where E_symbol "undefined symbol %s" name
  | Some (S_label a) -> a
  | Some (S_define (e, dl)) ->
    if List.mem name st.evaluating then fail dl E_symbol ".define %s depends on itself" name;
    st.evaluating <- name :: st.evaluating;
    let v = eval dl (lookup st) e in
    st.evaluating <- List.tl st.evaluating;
    v

let eval_toks st where toks = eval where (lookup st) (parse_expr where toks)

let imm st where = function
  | P "#" :: e -> eval_toks st where e
  | _ -> fail where E_syntax "expected a #immediate"

(* EXT count and OUTCRC width are written bare in the draft; '#' is accepted too *)
let bare_or_imm st where = function
  | P "#" :: e -> eval_toks st where e
  | e -> eval_toks st where e

let in_range where what lo hi v =
  if v < lo || v > hi then fail where E_range "%s %d is outside %d..%d" what v lo hi;
  v

let keyword = function
  | [ Id s ] -> Some (uc s)
  | _ -> None

let choose where what table toks =
  match keyword toks with
  | Some k when List.mem_assoc k table -> List.assoc k table
  | _ -> fail where E_syntax "expected %s" what

let numbered prefix s =
  let s = lc s
  and n = String.length prefix in
  let len = String.length s in
  if len > n && String.sub s 0 n = prefix then (
    let digits = String.sub s n (len - n) in
    if String.for_all (fun c -> c >= '0' && c <= '9') digits then int_of_string_opt digits else None)
  else None

let vpin where = function
  | [ Id s ] ->
    (match numbered "vp" s with
     | Some n -> in_range where "vpin" 0 3 n
     | None -> fail where E_syntax "expected vp0..vp3, got %s" s)
  | _ -> fail where E_syntax "expected a vpin vp0..vp3"

(* a '|'-joined list of <prefix>N, or a #-immediate *)
let mask st where prefix hi toks =
  match toks with
  | P "#" :: e -> in_range where (prefix ^ " mask") 0 ((1 lsl (hi + 1)) - 1) (eval_toks st where e)
  | _ ->
    List.fold_left
      (fun acc part ->
        match part with
        | [ Id s ] ->
          (match numbered prefix s with
           | Some n -> acc lor (1 lsl in_range where (prefix ^ " index") 0 hi n)
           | None -> fail where E_syntax "expected %s0..%s%d, got %s" prefix prefix hi s)
        | _ -> fail where E_syntax "expected a |-joined list of %s0..%s%d" prefix prefix hi)
      0 (split_on (P "|") toks)

let bits m = List.filter (fun i -> m land (1 lsl i) <> 0) [ 0; 1; 2; 3 ]

let condition where toks =
  let i, rest =
    match toks with
    | P "!" :: r -> 1, r
    | r -> 0, r
  in
  match rest with
  | Id s :: r ->
    (match cond_index s with
     | Some c -> i, c, r
     | None -> fail where E_syntax "unknown condition %s" s)
  | _ -> fail where E_syntax "expected a condition"

let plain_condition where toks =
  match condition where toks with
  | i, c, [] -> i, c
  | _, _, t :: _ -> fail where E_syntax "unexpected %s after the condition" (show_tok t)

let cond_hint c =
  if List.mem c E.jmp_conds then None
  else Some (Printf.sprintf "%s is a WAIT-only condition, not in the JMP condition set" E.cond_names.(c))

(* ss vpN.OUT=b | ss vpN.OE=b -> ((vpin, kind), s) with s[3:2] = vpin, s[1] = kind, s[0] = level *)
let sideset st where = function
  | Id kw :: Id v :: P "." :: Id k :: P "=" :: (_ :: _ as e) when uc kw = "SS" ->
    let n = vpin where [ Id v ] in
    let kind = choose where "OUT or OE" [ "OUT", 0; "OE", 1 ] [ Id k ] in
    let level = in_range where "side-set level" 0 1 (eval_toks st where e) in
    (n, kind), (n lsl 2) lor (kind lsl 1) lor level
  | _ -> fail where E_syntax "expected ss vpN.OUT=b or ss vpN.OE=b"

let opt_sideset st where = function
  | [] -> None, 0, 0
  | [ t ] ->
    let vk, s = sideset st where t in
    Some vk, 1, s
  | _ -> fail where E_syntax "too many operands"

let side_pins = function
  | Some (v, _) -> [ v ]
  | None -> []

let target st where toks = in_range where "jump target" 0 (st.o.prog_depth - 1) (eval_toks st where toks)

(* The only way a word is made. *)
let encode st where ?hint cls fields =
  let tw = st.o.tw in
  match E.encode ~tw cls fields with
  | exception Invalid_argument m ->
    fail where E_illegal "illegal word: %s%s" m
      (match hint with
       | Some h -> " (" ^ h ^ ")"
       | None -> "")
  | w ->
    (match E.decode ~tw w with
     | Some (c, _) when c.E.kind = E.Reserved && not (List.mem c.E.name st.o.enabled_reserved) ->
       fail where E_reserved "0x%04X is in the reserved row %s (isa.md §4.20), not enabled in this build" w
         c.E.name
     | Some (c, _) -> w, c.E.name
     | None -> fail where E_illegal "illegal word 0x%04X" w)

(* §5.10.3: every alias is rewritten to the statement it stands for *)
let desugar mn ops =
  let always inv = if inv then [ P "!"; Id "ALWAYS" ] else [ Id "ALWAYS" ] in
  match mn, ops with
  | "NOP", [] -> "JMP", [ always true; [ Num 0 ] ]
  | "JMP", [ t ] -> "JMP", [ always false; t ]
  | "ANCHOR", [] -> "WAIT", [ always false; [ Id "ANC" ] ]
  | "DELAY", [] -> "WAIT", [ always true; [ Id "TR" ] ]
  | "PARK", [] -> "WAIT", [ always true ]
  | "FAIL", [ k ] -> "ASSERT", [ always true; k ]
  | "NOT", [ r ] -> "XOR", [ r; [ P "#"; P "-"; Num 1 ] ]
  | "INC", [ r ] -> "ADD", [ r; [ P "#"; Num 1 ] ]
  | "DEC", [ r ] -> "SUB", [ r; [ P "#"; Num 1 ] ]
  | _ -> mn, ops

let regs_xy = [ "X", 0; "Y", 1 ]

let cfg_address st where = function
  | P "#" :: e -> in_range where "configuration address" 0 63 (eval_toks st where e)
  | [ Id n ] ->
    (match config_lookup n with
     | Some (_, a) -> a
     | None -> fail where E_symbol "unknown configuration register %s (Programmer model §2.15.3)" n)
  | _ -> fail where E_syntax "expected a configuration register name or #address"

let encode_stmt st s =
  let where = s.sloc in
  let warns = ref [] in
  let warn k fmt = Printf.ksprintf (fun m -> warns := (k, m) :: !warns) fmt in
  let enc ?hint cls fields = encode st where ?hint cls fields in
  let mn, ops = desugar s.mn s.ops in
  let (value, cls), meta =
    match mn, ops with
    | "JMP", [ c; t ] ->
      let i, c = plain_condition where c in
      let t = target st where t in
      let flow = if c <> c_always then Branch t else if i = 0 then Jump t else Seq in
      enc ?hint:(cond_hint c) "JMP" [ 'i', i; 'c', c; 't', t ], { meta0 with flow }
    | "WAIT", c :: opts ->
      let i, c, rest = condition where c in
      let o, opts =
        if c = c_edge then (
          match rest, opts with
          | [ v ], dir :: opts ->
            let n = vpin where [ v ] in
            let level = choose where "RISE or FALL" [ "RISE", 1; "FALL", 0 ] dir in
            (n lsl 2) lor (level lsl 1), opts
          | _ -> fail where E_syntax "expected WAIT [!]EDGE vpN, RISE|FALL")
        else if c = c_chg then (
          if rest = [] then fail where E_syntax "expected WAIT [!]CHG vpA[|vpB...]";
          mask st where "vp" 3 rest, opts)
        else (
          (match rest with
           | t :: _ -> fail where E_syntax "unexpected %s after the condition" (show_tok t)
           | [] -> ());
          0, opts)
      in
      let mode = ref None
      and anc = ref 0 in
      List.iter
        (fun op ->
          match keyword op with
          | Some (("TR" | "POLL" | "TR2") as k) ->
            if !mode <> None then fail where E_syntax "at most one of TR and POLL";
            mode
            := Some
                 (match k with
                  | "TR" -> 1
                  | "POLL" -> 2
                  | _ -> 3)
          | Some "ANC" ->
            if !anc = 1 then fail where E_syntax "ANC given twice";
            anc := 1
          | _ -> fail where E_syntax "expected TR, POLL or ANC")
        opts;
      let m = Option.value !mode ~default:0
      and a = !anc in
      if i = 1 && (c = c_tick || c = c_edge || c = c_chg) then
        warn W_wait_form "WAIT on inverted %s (rarely intended)" E.cond_names.(c);
      if i = 0 && c = c_always && m = 0 && a = 0 then
        warn W_wait_form "WAIT ALWAYS without timeout or anchor is a 1-cycle no-op";
      let can_meet = not (i = 1 && c = c_always)
      and can_time_out = not (i = 0 && c = c_always) in
      let flow = if m = 0 then if can_meet then Seq else Stop else Skip (can_meet, can_time_out) in
      let tick_wait = if i = 0 && c = c_tick then Some m else None in
      let w =
        if m = 3 then (* reserved row: intended a at [4] and o at [3:0] of its unassigned bits (§4.20.1) *)
          enc "WAIT.rsvTR2" [ 'i', i; 'c', c; 'x', (a lsl 4) lor o ]
        else enc "WAIT" [ 'i', i; 'c', c; 'm', m; 'a', a; 'o', o ]
      in
      w, { meta0 with flow; tick_wait }
    | "INBC", c :: rest ->
      let i, c = plain_condition where c in
      let ss, e, sv = opt_sideset st where rest in
      warn W_inbc "INBC consumes a pending tick; placed between WAIT TICK and its INB it takes that INB's tick";
      enc ?hint:(cond_hint c) "INBC" [ 'i', i; 'c', c; 'e', e; 's', sv ], { meta0 with ss; pins = side_pins ss }
    | "ASSERT", [ c; k ] ->
      let i, c = plain_condition where c in
      let k = in_range where "ASSERT code" 0 63 (imm st where k) in
      if i = 0 && c = c_always then warn W_assert_always "ASSERT ALWAYS can never fail";
      enc ?hint:(cond_hint c) "ASSERT" [ 'i', i; 'c', c; 'k', k ], meta0
    | "LDI", [ r; n ] ->
      let r = choose where "X, Y, TR or OSR" [ "X", 0; "Y", 1; "TR", 2; "OSR", 3 ] r in
      let n = in_range where "LDI immediate" 0 2047 (imm st where n) in
      enc "LDI" [ 'r', r; 'n', n ], meta0
    | ("ADD" | "SUB" | "AND" | "XOR"), [ g; n ] ->
      let p = List.assoc mn [ "ADD", 0; "SUB", 1; "AND", 2; "XOR", 3 ] in
      let g = choose where "X or Y" regs_xy g in
      let v = imm st where n in
      (* 0xFE00..0xFFFF are accepted as the same negatives (§4.7) *)
      let v = if v >= 0xFE00 && v <= 0xFFFF then v - 0x10000 else v in
      let v = in_range where "ALU immediate (sext imm10)" (-512) 511 v in
      enc "ALU" [ 'p', p; 'g', g; 'n', v land 0x3FF ], meta0
    | "DJNZ", [ r; t ] ->
      let cls = choose where "X (Y is the reserved DJNZ.Y)" [ "X", "DJNZ"; "Y", "DJNZ.Y" ] r in
      let t = target st where t in
      enc cls [ 't', t ], { meta0 with flow = Branch t }
    | ("OUTB" | "INB"), v :: rest ->
      let n = vpin where v in
      let ss, e, sv = opt_sideset st where rest in
      ( enc mn [ 'v', n; 'e', e; 's', sv ]
      , { meta0 with ss; pins = side_pins ss; outb = (if mn = "OUTB" then Some n else None) } )
    | ("PULL" | "PUSH"), r :: rest ->
      let d, what, regs =
        if mn = "PULL" then 0, "OSR, X, Y or TR", [ "OSR", 0; "X", 1; "Y", 2; "TR", 3 ]
        else 1, "ISR, X, Y or PIDREG", [ "ISR", 0; "X", 1; "Y", 2; "PIDREG", 3 ]
      in
      let r = choose where what regs r in
      let ss, e, sv = opt_sideset st where rest in
      enc "PULLPUSH" [ 'd', d; 'r', r; 'e', e; 's', sv ], { meta0 with ss; pins = side_pins ss }
    | ("EVTW" | "EVTS" | "EVTC"), [ m ] -> enc mn [ 'm', mask st where "ev" 7 m ], meta0
    | ("SETV" | "SETD" | "SETX"), [ (P "#" :: _ as m); v ] ->
      let m = in_range where "SET mask" 0 15 (imm st where m) in
      let v = in_range where "SET values" 0 15 (imm st where v) in
      enc mn [ 'm', m; 'v', v ], { meta0 with pins = bits m }
    | ("SETV" | "SETD" | "SETX"), (_ :: _ as assigns) ->
      let m, v =
        List.fold_left
          (fun (m, v) op ->
            match op with
            | Id p :: P "=" :: (_ :: _ as e) ->
              let n = vpin where [ Id p ] in
              if m land (1 lsl n) <> 0 then fail where E_syntax "vp%d given twice" n;
              let b = in_range where "SET level" 0 1 (eval_toks st where e) in
              m lor (1 lsl n), v lor (b lsl n)
            | _ -> fail where E_syntax "expected %s vpA=b[, vpB=b...] or %s #mask, #value" mn mn)
          (0, 0) assigns
      in
      enc mn [ 'm', m; 'v', v ], { meta0 with pins = bits m }
    | "EXT", [ g; n ] ->
      let g = choose where "X or Y" regs_xy g in
      let cnt = in_range where "EXT count" 1 16 (bare_or_imm st where n) in
      enc "EXT" [ 'g', g; 'n', cnt - 1 ], meta0
    | "MOV", [ d; sr ] ->
      let d = choose where "X, Y, ISR, OSR, TR or TR2" [ "X", 0; "Y", 1; "ISR", 2; "OSR", 3; "TR", 4; "TR2", 5 ] d in
      let w =
        match keyword sr with
        | Some "T" -> enc "MOV.rsvSRC" [ 'd', d; 's', 0 ] (* reserved sources 6 (T) and 7 (CRC), §4.20.9 *)
        | Some "CRC" -> enc "MOV.rsvSRC" [ 'd', d; 's', 1 ]
        | _ ->
          let s =
            choose where "X, Y, ISR, OSR, TR, PIDREG, T or CRC"
              [ "X", 0; "Y", 1; "ISR", 2; "OSR", 3; "TR", 4; "PIDREG", 5 ]
              sr
          in
          enc "MOV" [ 'd', d; 's', s ]
      in
      w, meta0
    | "CFGW", [ a; g ] ->
      let a = cfg_address st where a in
      let g = choose where "X or Y" regs_xy g in
      if not (fw_writable a) then
        fail where E_cfgw "CFGW to configuration address 0x%02X, which is not firmware-writable (Programmer model §2.15.3)" a;
      enc "CFGW" [ 'g', g; 'a', a ], meta0
    | "CFGR", [ g; a ] ->
      let g = choose where "X or Y" regs_xy g in
      let a = cfg_address st where a in
      (* reserved row: intended g at [6] and a at [5:0] of its unassigned bits (§4.20.10) *)
      enc "CFGR" [ 'x', (g lsl 6) lor a ], meta0
    | "CTL", [ l ] ->
      let parts =
        List.map
          (function
            | [ Id n ] ->
              (match List.assoc_opt (uc n) ctl_strobes with
               | Some bs -> bs
               | None -> fail where E_syntax "unknown CTL strobe %s" n)
            | _ -> fail where E_syntax "expected CTL strobe[|strobe...]")
          (split_on (P "|") l)
      in
      let b = fst (List.hd parts) in
      if List.exists (fun (b', _) -> b' <> b) parts then
        fail where E_syntax "CTL strobes of one instruction must belong to one bank";
      enc "CTL" [ 'b', b; 's', List.fold_left (fun acc (_, bit) -> acc lor (1 lsl bit)) 0 parts ], meta0
    | "OUTCRC", [ n ] ->
      let width = in_range where "OUTCRC width" 1 16 (bare_or_imm st where n) in
      enc "OUTCRC" [ 'n', width - 1 ], { meta0 with outcrc = Some width }
    | "INIT", v :: lvl :: rest ->
      let n = vpin where v in
      let p = choose where "HIGH or LOW" [ "HIGH", 1; "LOW", 0 ] lvl in
      let o =
        match rest with
        | [] -> 0
        | [ t ] -> choose where "TR" [ "TR", 1 ] t
        | _ -> fail where E_syntax "too many operands for INIT"
      in
      enc "INIT" [ 'o', o; 'p', p; 'v', n ], meta0
    | "CALL", [ t ] ->
      let t = target st where t in
      enc "CALL" [ 't', t ], { meta0 with flow = Jump t }
    | "RET", [] -> enc "RET" [], { meta0 with flow = Stop }
    | _ -> fail where E_syntax "wrong operands for %s" s.mn
  in
  ( ({ addr = s.saddr; value; cls; src = where; chain = s.schain; text = s.stext } : word)
  , meta
  , List.rev !warns )

(* ---------------------------------------------------------------------------------------------- *)
(* Pass 3: warnings that need the configuration records or the control flow *)

let flow_warnings opts encoded records =
  let arr = Array.of_list encoded in
  let n = Array.length arr in
  let word p =
    let w, _, _ = arr.(p) in
    w
  in
  let meta p =
    let _, m, _ = arr.(p) in
    m
  in
  let last_config a =
    List.fold_left
      (fun acc r ->
        match r with
        | Rec_config c when c.addr = a -> Some c.value
        | _ -> acc)
      None records
  in
  let be_pins = last_config be_pins_addr
  and be_ctl = last_config be_ctl_addr
  and be_fmt = last_config be_fmt_addr in
  (* the engine's transmit vpin is known only from a BE_CTL record with TX_EN = 1 and a BE_PINS record *)
  let tx =
    match be_ctl, be_pins with
    | Some c, Some p when be_ctl_tx_en c -> Some (be_pins_vp_a p)
    | _ -> None
  in
  let packet =
    match be_pins with
    | Some v -> be_pins_pkt_mode v
    | None -> false
  in
  let crc_width = Option.map be_fmt_crc_width be_fmt in
  let wrap_start =
    List.fold_left
      (fun acc r ->
        match r with
        | Rec_wrap_target a -> a
        | _ -> acc)
      0 records
  in
  let wrap_end =
    List.fold_left
      (fun acc r ->
        match r with
        | Rec_wrap a -> a
        | _ -> acc)
      (opts.prog_depth - 1) records
  in
  (* Programmer model §2.2.3 *)
  let next p = if p = wrap_end then wrap_start else (p + 1) mod opts.prog_depth in
  let inside = List.filter (fun q -> q < n) in
  let succ p =
    inside
      (match (meta p).flow with
       | Seq -> [ next p ]
       | Jump t -> [ t ]
       | Branch t -> [ t; next p ]
       | Skip (met, time_out) ->
         (if time_out then [ next p ] else []) @ if met then [ next (next p) ] else []
       | Stop -> [])
  in
  let found = ref [] in
  let add p k fmt = Printf.ksprintf (fun m -> found := (p, k, m) :: !found) fmt in
  Array.iteri (fun p (_, _, ws) -> List.iter (fun (k, m) -> found := (p, k, m) :: !found) ws) arr;
  (* direct pin writes: SET, side-set, and OUTB unless its vpin is the engine's transmit vpin *)
  let direct p =
    let m = meta p in
    m.pins
    @
    match m.outb with
    | Some v when tx <> Some v -> [ v ]
    | _ -> []
  in
  for p = 0 to n - 1 do
    let m = meta p in
    (match m.outb, m.ss with
     | Some v, Some (v', 0) when v = v' && tx <> Some v ->
       add p W_sideset_outb "side-set vp%d.OUT hits the same latch as this OUTB's direct data bit (the side-set wins)" v
     | _ -> ());
    (match m.outcrc with
     | Some w ->
       if packet then add p W_outcrc_packet "OUTCRC while the configuration records set packet mode (use CTL PKT_TX_END)";
       (match crc_width with
        | Some cw when cw <> w ->
          add p W_outcrc_width "OUTCRC width %d differs from the configured CRC width %d (BE_FMT.CRC_W + 1)" w cw
        | _ -> ())
     | None -> ());
    List.iter
      (fun q ->
        match List.filter (fun v -> List.mem v (direct p)) (direct q) with
        | v :: _ ->
          add q W_toggle "vp%d is written by consecutive instructions at 0x%02X and 0x%02X (toggle limit)" v p q
        | [] -> ())
      (succ p);
    (match m.flow with
     | Skip (_, true) ->
       let slot = next p in
       if slot < n && (word slot).cls = "JMP" then
         add slot W_jmp_slot "JMP in the timeout slot of the WAIT at 0x%02X costs the timeout path 1 cycle" p
     | Seq | Jump _ | Branch _ | Skip (_, false) | Stop -> ());
    match tx, m.outb with
    | Some v, Some v' when v = v' ->
      (* a second OUTB to the transmit vpin reachable without a WAIT TICK retiring on its met path *)
      let seen = Array.make n false in
      let rec walk q =
        if not seen.(q) then (
          seen.(q) <- true;
          let mq = meta q in
          if mq.outb = Some v then
            add q W_outb_overwrite
              "a second OUTB to the engine's transmit vpin vp%d can execute before the bit of the OUTB at 0x%02X is emitted"
              v p
          else
            match mq.tick_wait with
            | Some 0 -> ()
            | Some _ -> List.iter walk (inside [ next q ])
            | None -> List.iter walk (succ q))
      in
      List.iter walk (succ p)
    | _ -> ()
  done;
  let sorted = List.stable_sort (fun (p, _, _) (q, _, _) -> compare p q) (List.rev !found) in
  List.map
    (fun (p, kind, m) ->
      let w = word p in
      { where = w.src
      ; kind
      ; msg = (if w.chain = [] then m else Printf.sprintf "%s (in macro %s)" m (chain_string w.chain))
      })
    sorted

(* ---------------------------------------------------------------------------------------------- *)

let check_options o =
  if o.tw <> 7 && o.tw <> 8 then invalid_arg "Asm: tw must be 7 or 8";
  if o.prog_depth < 1 || o.prog_depth > 1 lsl o.tw then invalid_arg "Asm: prog_depth must be in 1 .. 2^tw";
  if not (o.r > 0. && o.r <= 1.) then invalid_arg "Asm: r must be in (0, 1]";
  List.iter
    (fun n ->
      if not (List.exists (fun (c : E.cls) -> c.E.name = n && c.E.kind = E.Reserved) (E.classes ~tw:o.tw)) then
        invalid_arg ("Asm: not a reserved row of hw/isa: " ^ n))
    o.enabled_reserved

let assemble ?(opts = default_options) ~file src =
  check_options opts;
  let st =
    { o = opts
    ; syms = Hashtbl.create 64
    ; macros = Hashtbl.create 8
    ; pc = 0
    ; stmts = []
    ; pend = []
    ; evaluating = []
    ; nexp = 0
    ; wt_seen = false
    ; w_seen = false
    }
  in
  try
    let lines =
      List.mapi
        (fun i text ->
          let lloc = { file; line = i + 1 } in
          { toks = lex lloc text; lloc; ltext = text; lchain = [] })
        (String.split_on_char '\n' src)
    in
    let nodes = process_lines st lines in
    let encoded = List.map (fun s -> in_chain s.schain s.sloc (fun () -> encode_stmt st s)) (List.rev st.stmts) in
    let words = List.map (fun (w, _, _) -> w) encoded in
    let nw = List.length words in
    let records =
      List.rev_map
        (function
          | P_wrap_target (a, where) ->
            if a >= nw then fail where E_directive ".wrap_target is not followed by an instruction";
            Rec_wrap_target a
          | P_wrap a -> Rec_wrap a
          | P_config (name, addr, e, where) ->
            let value = in_range where ("value of " ^ name) 0 0xFFFF (eval where (lookup st) e) in
            Rec_config { name; addr; value })
        st.pend
    in
    let warnings = flow_warnings opts encoded records in
    Ok { name = Filename.remove_extension (Filename.basename file); opts; words; records; nodes; warnings }
  with
  | Fail d -> Error [ d ]

(* ---------------------------------------------------------------------------------------------- *)
(* Counting (§5.10.7) and calibration (§5.10.8) *)

let standard_counter self = function
  | Instr _ -> 1
  | Expansion e -> List.fold_left (fun acc n -> acc + self n) 0 e.body
  | Label _ | Define _ | Wrap_target | Wrap | Config _ | Macro_def _ -> 0

let count ?(counter = standard_counter) p =
  let rec self n = counter self n in
  List.fold_left (fun acc n -> acc + self n) 0 p.nodes

let rec expansions nodes =
  List.fold_left
    (fun acc n ->
      match n with
      | Expansion e -> acc + 1 + expansions e.body
      | Instr _ | Label _ | Define _ | Wrap_target | Wrap | Config _ | Macro_def _ -> acc)
    0 nodes

let count_row ?(counter = standard_counter) p =
  let classes = E.classes ~tw:p.opts.tw in
  let per_class =
    List.filter_map
      (fun (c : E.cls) ->
        let k = List.length (List.filter (fun (w : word) -> w.cls = c.E.name) p.words) in
        if k > 0 then Some (c.E.name, k) else None)
      classes
  in
  let reserved_used =
    List.length
      (List.filter
         (fun (w : word) -> List.exists (fun (c : E.cls) -> c.E.name = w.cls && c.E.kind = E.Reserved) classes)
         p.words)
  in
  let total = count ~counter p in
  let budget = int_of_float (Float.floor ((float_of_int p.opts.prog_depth *. p.opts.r) +. 1e-9)) in
  { program = p.name
  ; total
  ; per_class
  ; macro_expansions = expansions p.nodes
  ; reserved_used
  ; budget
  ; headroom = budget - total
  ; row_opts = p.opts
  }

let json_string s =
  let b = Buffer.create (String.length s + 2) in
  Buffer.add_char b '"';
  String.iter
    (fun c ->
      match c with
      | '"' -> Buffer.add_string b "\\\""
      | '\\' -> Buffer.add_string b "\\\\"
      | c when Char.code c < 0x20 -> Buffer.add_string b (Printf.sprintf "\\u%04x" (Char.code c))
      | c -> Buffer.add_char b c)
    s;
  Buffer.add_char b '"';
  Buffer.contents b

let count_row_json r =
  Printf.sprintf
    "{\"program\":%s,\"tw\":%d,\"prog_depth\":%d,\"r\":%g,\"total_words\":%d,\"words_per_class\":{%s},\"macro_expansions\":%d,\"reserved_rows_used\":%d,\"budget\":%d,\"headroom\":%d}"
    (json_string r.program) r.row_opts.tw r.row_opts.prog_depth r.row_opts.r r.total
    (String.concat "," (List.map (fun (c, k) -> Printf.sprintf "%s:%d" (json_string c) k) r.per_class))
    r.macro_expansions r.reserved_used r.budget r.headroom

let calibrate ?(counter = standard_counter) progs =
  List.map
    (fun (p, expected) ->
      let counted = count ~counter p
      and emitted = List.length p.words in
      { cal_program = p.name; expected; counted; emitted; cal_ok = counted = expected && counted = emitted })
    progs

(* ---------------------------------------------------------------------------------------------- *)
(* Output files *)

let hex_text p = String.concat "" (List.map (fun (w : word) -> Printf.sprintf "%04X\n" w.value) p.words)

let lst_text p =
  let b = Buffer.create 1024 in
  Printf.bprintf b "; pasm listing: program %s, TW %d, PROG_DEPTH %d\n" p.name p.opts.tw p.opts.prog_depth;
  Printf.bprintf b "; addr word file:line [macro invocations, innermost first] | source line\n";
  List.iter
    (fun (w : word) ->
      let ch =
        match w.chain with
        | [] -> ""
        | ch ->
          " ["
          ^ String.concat " < "
              (List.map (fun (n, (l : loc)) -> Printf.sprintf "%s@%s:%d" n l.file l.line) ch)
          ^ "]"
      in
      Printf.bprintf b "%02X %04X %s:%d%s | %s\n" w.addr w.value w.src.file w.src.line ch (String.trim w.text))
    p.words;
  Buffer.contents b

let cfg_text p =
  String.concat ""
    (List.map
       (function
         | Rec_wrap_target a -> Printf.sprintf "wrap_target 0x%02X\n" a
         | Rec_wrap a -> Printf.sprintf "wrap 0x%02X\n" a
         | Rec_config c -> Printf.sprintf "config %s 0x%02X 0x%04X\n" c.name c.addr c.value)
       p.records)

(* ---------------------------------------------------------------------------------------------- *)
(* Command line *)

exception Usage of string

let usage = "usage: pasm [--tw 8|7] [--prog-depth N] [--r R] [--enable-reserved CLASS]... FILE.s"

let main argv =
  try
    let rec parse (o, depth, file) = function
      | [] -> o, depth, file
      | "--tw" :: v :: rest ->
        (match int_of_string_opt v with
         | Some ((7 | 8) as t) -> parse ({ o with tw = t }, depth, file) rest
         | _ -> raise (Usage "--tw must be 8 or 7"))
      | "--prog-depth" :: v :: rest ->
        (match int_of_string_opt v with
         | Some d -> parse (o, Some d, file) rest
         | None -> raise (Usage "--prog-depth needs an integer"))
      | "--r" :: v :: rest ->
        (match float_of_string_opt v with
         | Some r -> parse ({ o with r }, depth, file) rest
         | None -> raise (Usage "--r needs a number"))
      | "--enable-reserved" :: v :: rest ->
        parse ({ o with enabled_reserved = o.enabled_reserved @ [ v ] }, depth, file) rest
      | f :: rest when file = None && f <> "" && f.[0] <> '-' -> parse (o, depth, Some f) rest
      | a :: _ -> raise (Usage ("unexpected argument " ^ a))
    in
    let args =
      match Array.to_list argv with
      | _ :: args -> args
      | [] -> []
    in
    let o, depth, file = parse (default_options, None, None) args in
    let file =
      match file with
      | Some f -> f
      | None -> raise (Usage "no input file")
    in
    let o =
      { o with
        prog_depth =
          (match depth with
           | Some d -> d
           | None -> 1 lsl o.tw)
      }
    in
    (try check_options o with
     | Invalid_argument m -> raise (Usage m));
    let src =
      try In_channel.with_open_bin file In_channel.input_all with
      | Sys_error m -> raise (Usage m)
    in
    let base = Filename.remove_extension file in
    let outs = [ base ^ ".hex"; base ^ ".lst"; base ^ ".cfg" ] in
    match assemble ~opts:o ~file src with
    | Error ds ->
      List.iter (fun d -> prerr_endline (format_diag d)) ds;
      List.iter (fun f -> if Sys.file_exists f then Sys.remove f) outs;
      1
    | Ok p ->
      List.iter (fun d -> prerr_endline (format_diag d)) p.warnings;
      List.iter2
        (fun f text -> Out_channel.with_open_bin f (fun oc -> Out_channel.output_string oc text))
        outs
        [ hex_text p; lst_text p; cfg_text p ];
      print_endline (count_row_json (count_row p));
      0
  with
  | Usage m ->
    prerr_endline ("pasm: " ^ m);
    prerr_endline usage;
    2
