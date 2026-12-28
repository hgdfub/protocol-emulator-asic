(** The fault hook (README H.6 table). *)
open Modelrun_model

type rows = { lo : int; hi : int option }  (** rows lo .. hi (None = to the end) *)

type t =
  | Flip of string * int * rows
  | Add of string * int * rows
  | Set of string * int * rows
  | Fifo_tail of int * string  (** core, "TXF" or "RXF" *)
  | Drop_op of int
  | V_flip of int * int  (** bit, row *)
  | Map_swap of string * string
  | Map_drop of string
  | Extra_reg of string
  | Rtl_build of string  (** "key=value" *)
  | Model_invalid of rows
  | Model_x of string * rows  (** the model's export value of the item reads X *)
  | Model_set of string * int * rows  (** the model's export value of the item reads V value *)
  | Model_drop of string * rows  (** the item is missing from the model's export *)
  | Model_add of string * int * rows  (** the name is appended to the model's export with V value (W4-C fix) *)
  | Model_rename of string * string * rows  (** the item appears under the new name, in place, same value (W4-C fix) *)
  | Model_dup of string * int option * rows
      (** the item appears twice, the copy right after it, with V value or (None) the item's own value (W4-C fix) *)

(** raises [Failure] with the reason *)
val of_string : string -> t

val to_string : t -> string

(** Map_swap and Map_drop applied in order *)
val apply_mapping : t list -> Mapping.t -> Mapping.t

(** the RTL-side build after Rtl_build faults *)
val rtl_build : t list -> Model.build -> Model.build

(** the read, input and register faults around an RTL side; [mapping] is the mapping the comparator uses *)
val wrap : t list -> mapping:Mapping.t -> Rtl.t -> Rtl.t

(** a Model_invalid fault covers row k *)
val model_invalid : t list -> int -> bool

(** Model_x, Model_set, Model_drop, Model_add, Model_rename, Model_dup applied, in order, to the model's export after row k
    (what the comparator sees) *)
val model_export : t list -> row:int -> (string * Model.field) list -> (string * Model.field) list
