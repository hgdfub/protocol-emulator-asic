(** "lockstep stimulus 1" (tools/lockstep/README.md section H.2): per row the reset column R, the synchronized
    inputs V and the OP of the cycle. *)
open Modelrun_model

(** [Run] = R 0, [Sync] = R 1 (rst_n high, rst_sync still asserted), [Low] = R L (rst_n low) *)
type rst = Run | Sync | Low

type row = { rst : rst; v : int; op : Model.op option }
type t = {
  sources : string list;
  period : int;
  build : Model.build;
  rows : row array;
  dout_preset : int option;
      (** the [dout_preset D] line (README H.2; W4 checker fixes 2, ruling 38): the RTL side's stand-in DOUT registers
          hold D at power-up (H.6); None without the line *)
}

exception Bad of string

(** FIFO_DEPTH 8, PKT_HW 0b111, LATCH_PRESENT 1, SHD_PRESENT 0b001, INIT_RTL 1, FOLLOW_RTL 0, record depth 9 (定3) *)
val w4w5_build : Model.build

(** "fifo_depth=8 pkt_hw=0b111 latch_present=1 shd_present=0b001 init_rtl=1 follow_rtl=0 rec_depth_log2=9" *)
val build_to_string : Model.build -> string

(** the seven [key=value] tokens of a build line, any order, each key once; raises [Bad] *)
val build_of_tokens : string list -> Model.build

(** [edit_build b "k=v,k=v"]: b with those keys replaced; raises [Bad] *)
val edit_build : Model.build -> string -> Model.build

val rst_to_string : rst -> string
val op_to_string : Model.op option -> string

(** "-" or T.AAA.DDDD; raises [Bad] *)
val op_of_string : string -> Model.op option

(** the rules S2-S5 and the field ranges on a value; raises [Bad] naming the row *)
val check : t -> unit

(** parse and check (S1-S5); raises [Bad "line N: ..."] *)
val of_string : string -> t

val read : string -> t
val to_string : t -> string
val write : string -> t -> unit

(** row k is the first row of a reset block *)
val first_of_block : t -> int -> bool
