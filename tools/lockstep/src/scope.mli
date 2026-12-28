(** Named scopes of a lockstep run (tools/lockstep/README.md section H.10). A scope run compares the items of the
    scope's compared list only; [left_out] are the other items, by name, in item order (MAPPING.md section 1: the
    pre items, then the post items in export order). *)

type t = { name : string; left_out : string list }

(** scope D: the closed lists of README H.10 (w4-d-v2 README section 2.3) *)
val d : t

(** every scope ([d]) *)
val all : t list

(** "D" -> [d]; anything else raises [Failure "--scope must be D (got <v>)"] *)
val of_string : string -> t

(** [compared t item]: the item (a pre item, an export name, or a FIFO row core<n>.TXF / core<n>.RXF) is compared in
    the scope *)
val compared : t -> string -> bool
