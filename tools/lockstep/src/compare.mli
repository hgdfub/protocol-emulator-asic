(** Rule helpers of the comparator (README H.5), pure and unit-tested. *)
open Modelrun_model

(** two's complement value of the low [width] bits *)
val sext : width:int -> int -> int

(** NCO_PER = (CFG.0x03 land 0xFF) lsl 16 lor CFG.0x02 of core n in an export *)
val nco_per : (string * Model.field) list -> core:int -> int option

(** max(NCO_PER, 0x100) - ACC of core n (rule 5) *)
val expected_r : (string * Model.field) list -> core:int -> int option

(** the model's logical value of an item: ACC as is, LATCH.ERR as signed 9-bit, others as is *)
val model_logical : string -> int -> int

(** rule 14 (since W6-C4, plan W6 W定2): Some reason if a core1/core2 SHD.* or LEARN.* is not 0 (no shadow unit there);
    core0's SHD.* and LEARN.* are compared, never INVALID *)
val d3_violation : (string * Model.field) list -> string option

(** rules 2 and 3: X outside DOUT, X in DOUT outside the window of its core, NM anywhere *)
val x_problems : (string * Model.field) list -> window:bool array -> string list

(** Some n for "core<n>.DOUT" *)
val dout_core : string -> int option
