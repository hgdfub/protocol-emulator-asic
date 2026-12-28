(** The name map: items to RTL sources (tools/lockstep/MAPPING.md section 3). *)

type src =
  | Node of string
  | Signed of string
  | Cpl of string * int
  | Acc_as_r of string
  | Fifo of string * string  (** storage memory, read pointer *)
  | Const0
  | Derive of (string * int) list
      (** W7-R4M: 1 iff every term's item, read through its own row before the edge, has the value, else 0 *)

type inputs = {
  rst_sync_n : string option;
  m : string option;
  op : (string * string * string * string) option;  (** valid, type, addr, data *)
  zeros : string list;
}

type t = { rows : (string * src) list; inputs : inputs; internal : (string * string) list }

(** pad.*, pc.*, port.*, mon.* in table order *)
val pre_items : string list

(** the fixed list with core<n>.TXF and core<n>.RXF after each core<n>.RXF.COUNT *)
val post_items : string list

val default : t
val to_string : t -> string

(** "node NAME", "cpl NAME 0xINIT", ... and "ITEM node NAME" (the text form of one row) *)
val src_to_string : src -> string
val row_to_string : string * src -> string

(** raises [Failure "mapping line N: ..."] *)
val of_string : string -> t

val read : string -> t
val find : t -> string -> src option

(** the RTL names a source reads *)
val nodes : src -> string list

(** register-array FIFO storage (MAPPING.md section 3): Some prefix for a name ending in "_<k>" (the prefix keeps the
    "_": "core0_txf_mem_<k>" -> Some "core0_txf_mem_"), None for a memory name *)
val reg_array : string -> string option

(** the register of storage word s of a register-array name ("core0_txf_mem_<k>", 3 -> "core0_txf_mem_3"); a memory
    name is returned unchanged *)
val reg_array_name : string -> int -> string

(** the RTL names a source reads, a register-array FIFO storage expanded to its [depth] registers (the self-check) *)
val nodes_d : depth:int -> src -> string list

(** the closed list of MAPPING.md section 4 for a build *)
val const0_allowed : Modelrun_model.Model.build -> string -> bool

(** the 34 per-core items of the bit engine (W4-F), local names (core<n>. omitted): MAPPING.md section 4 item 5, retired
    2026-11-21 (engine V2): none of them may be const0 *)
val w4f_core_items : string list

(** exchange the sources of two items *)
val swap : t -> string -> string -> t

(** remove an item's row *)
val drop : t -> string -> t

(** W7-R4M: the problems of a derive row (empty for other rows): pre item only; terms name scalar post items with a
    node, signed, cpl or const0 row; a term whose item is [left_out] (a scope run, README H.10) needs no row *)
val derive_problems : ?left_out:(string -> bool) -> t -> string -> src -> string list

(** the RTL names a derive row reads through its terms' rows ([] for other rows; none for a [left_out] term) *)
val derive_nodes : ?left_out:(string -> bool) -> t -> src -> string list

(** README H.11 "Bit select" (W4-J fix round, 2026-11-22): [bit_select "P[i]"] = Some ("P", i) for a name of the form
    P[i], P non-empty without '[', i a decimal number (digits only, at most 9); None otherwise. Whether P is a port of
    the side and i < width(P) is the side's check. *)
val bit_select : string -> (string * int) option
