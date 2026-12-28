(** The fixed V2 export list (model delivery 7; isa L240-243; tools/lockstep/MAPPING.md section 2). *)
open Modelrun_model

(** the 40 chip names, in export order *)
val chip : string list

(** the 102 per-core names without the "core<n>." prefix, in export order *)
val core_local : string list

(** 346 names: chip, then core0, core1, core2 *)
val fixed : string list

(** "core<n>.TXF.<k>" or "core<n>.RXF.<k>" *)
val fifo_entry : string -> bool

(** problems of one export against the fixed list (README H.5 rule 9): missing, extra or duplicate names, FIFO
    entry names that do not match the count; [] = none *)
val check_export : (string * Model.field) list -> string list
