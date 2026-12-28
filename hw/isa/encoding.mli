(** The protoemu 16-bit instruction encoding, defined once (isa.md §5.9; design v1 §4 item 13).

    Every class is a 16-character pattern, MSB first: ['0'] / ['1'] are fixed bits and each
    lowercase letter is a contiguous field. A word belongs to a class when its fixed bits match
    and the class's legality predicate holds on the fields. A word that belongs to no class, or
    only to a [Reserved] class, is ILLEGAL and halts the core (isa.md §5.7). The table is the one
    in docs/specs/isa.md §5.2; that table is regenerated from this module and checked
    (test/isa/regen52.sh, hw/README.md section 12). The predicates are data ({!pred}) with three
    interpreters: {!eval}, {!render} and {!Gates} (hw/README.md section 10). *)

type kind =
  | Used
  | Reserved

type cls =
  { name : string
  ; kind : kind
  ; pattern : string
  }

(** Field values of a decoded word, keyed by the pattern letter. *)
type fields = (char * int) list

(** Condition names by 5-bit index (0..31), isa.md §5.4. *)
val cond_names : string array

(** [condition_index name] is the index of [name] in {!cond_names}. Raises [Invalid_argument]
    for an unknown name. *)
val condition_index : string -> int

(** Indices legal in JMP, ASSERT and INBC: the frozen 26 conditions of design v1 §4 item 9
    plus ALWAYS (so NEVER = inverted ALWAYS is the canonical NOP). Derived from the JMP
    predicate. *)
val jmp_conds : int list

(** Configuration addresses CFGW may write (0x00-0x06, 0x08-0x0E; isa.md §2.15.3). CFGW to any
    other address is an illegal word. *)
val cfgw_fw : int list

(** {1 Legality predicates as data} *)

(** A constant; the radix only matters for {!render}. *)
type lit =
  | Dec of int  (** rendered in decimal *)
  | Bin of int  (** rendered in binary, one digit per bit of the field *)

type cmp =
  | Eq
  | Ne
  | Le
  | Ge

(** A predicate on the unsigned values of a word's fields (hw/README.md section 10.2). *)
type pred =
  | True
  | Cmp of cmp * char * lit  (** field op constant *)
  | Bit of char * int * int  (** [Bit (f, i, v)]: bit [i] of field [f] (0 = its LSB) equals [v] *)
  | Mem of char * int list  (** the field's value is an element of the list *)
  | Subset of char * char  (** [Subset (a, b)]: a land (lnot b) = 0 *)
  | Not of pred
  | And of pred list  (** [And []] is true *)
  | Implies of pred * pred
  | Label of string * pred  (** the predicate; the string is its short text (isa.md §5.2) *)

(** Interpreter 1: evaluation. Raises [Invalid_argument] when the predicate names a field that is
    not in the list. *)
val eval : pred -> fields -> bool

(** Interpreter 2: text. [width] gives a field's width (for [Bin] constants). The short form
    ([expand] false, the default) of a row's predicate is the Predicate column of isa.md §5.2;
    [~expand:true] replaces every [Label] by its body. Rules: hw/README.md section 10.2. *)
val render : ?expand:bool -> width:(char -> int) -> pred -> string

(** {1 Compiled layout} *)

(** One row of the table, compiled. Bit [b] of [mask] is 1 iff the pattern character at position
    [15 - b] is ['0'] or ['1']; [value] holds those bits; [field_pos] lists every letter of the
    pattern in pattern order with its (most significant bit, width). *)
type row =
  { cls : cls
  ; mask : int
  ; value : int
  ; field_pos : (char * (int * int)) list
  ; pred : pred
  }

(** The 34 rows for jump-target width [tw] (8: 256x16 program storage; 7: 2x64x16), in the order
    of isa.md §5.2. Raises [Invalid_argument] if [tw] is not 7 or 8. *)
val layout : tw:int -> row list

(** [row ~tw name] is the row of class [name]. Raises [Invalid_argument] if unknown. *)
val row : tw:int -> string -> row

(** [field_pos r f] is the (msb, width) of field [f] of row [r]. Raises [Invalid_argument] if the
    row has no such field. *)
val field_pos : row -> char -> int * int

(** The fields of word [w] at the positions of row [r] (whether or not [w] is in the row). *)
val fields_of : row -> int -> fields

(** {1 Interpreter 3: gates} *)

(** The operations the gate interpreter needs; [Hardcaml.Signal] (gates) and [Hardcaml.Bits]
    (constants) both provide them. [select s hi lo] is bits [hi] down to [lo]; [==:] and [<:]
    (unsigned) give one bit. *)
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

(** Every function takes the 16-bit instruction word and raises [Invalid_argument] for another
    width, for a field the row does not have, or for a [Cmp] / [Mem] constant that does not fit the
    field's width. *)
module Gates (G : Gate_ops) : sig
  (** The field's bits of the word. *)
  val field : row -> char -> G.t -> G.t

  (** 1 iff the word's fixed bits equal the row's ([vdd] for a row without fixed bits). *)
  val fixed : row -> G.t -> G.t

  (** The row's predicate on the word's fields, with the meaning of {!eval}. *)
  val pred : row -> G.t -> G.t

  (** [fixed] AND [pred]: 1 iff {!decode} would return this row for the word. *)
  val member : row -> G.t -> G.t
end

(** {1 Decoding and encoding} *)

(** The class table for jump-target width [tw]: the [cls] of every row of {!layout}. *)
val classes : tw:int -> cls list

(** [decode ~tw w] is the unique row of [w] (its class and fields), or [None] if [w] matches no
    row. A [Reserved] class is returned too; its words are ILLEGAL (isa.md §5.7), so a caller that
    wants legality tests [kind = Used]. *)
val decode : tw:int -> int -> (cls * fields) option

(** [encode ~tw name fields] builds the word of class [name]. Raises [Invalid_argument] if the
    class is unknown, a field is missing or out of range, or the word would be illegal. *)
val encode : tw:int -> string -> fields -> int
