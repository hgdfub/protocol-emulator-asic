(** "follow stimulus 1" (docs/plans/w4-h-v2/README.md section 4): the pads of the whole TT top, per cycle. *)

type expect = { retire : int array; ops : int; types : int list }
(** vacuity guard: per core the least number of retires on the model of the derived stimulus, the least number of
    observed OPs, the OP types that must each be observed at least once *)

type t = {
  sources : string list;
  period : int;
  expect : expect option;
  rst_n : int array;  (** 0 or 1 *)
  ui : int array;  (** ui_in[7:0] *)
  uio : int array;  (** uio_in[7:0] *)
}

exception Bad of string

val length : t -> int

(** the 13 V pads {uio_in, ui_in[4:0]} of row k (isa 9.4 index order) *)
val v_pads : t -> int -> int

val sck : t -> int -> int
val cs_n : t -> int -> int

(** parse and check; raises [Bad "line N: ..."] *)
val of_string : string -> t

val read : string -> t
val to_string : t -> string
val write : string -> t -> unit

(** pad-level host: SPI frames at A.2.2 timing (tools/hif-ref Spi_pins) and free V pins *)
module B : sig
  type b

  val create : ?period:int -> ?sources:string list -> unit -> b

  (** called for every row pushed from now on with the row index and the current V pads; returns the V pads *)
  val set_pin_hook : b -> (int -> int -> int) -> unit

  val set_vpins : b -> int -> unit
  val vpins : b -> int

  (** [low] rows with rst_n = 0, SPI pads idle (CS_n 1, SCK 0, MOSI 0) *)
  val reset : b -> low:int -> unit

  (** rows with rst_n = 1 and SPI pads idle *)
  val idle : b -> int -> unit

  (** t_CSW idle rows, then one frame (CS_n low from its first row; the next row pushed has CS_n high); returns the
      absolute rows of its rising SCK pad edges *)
  val frame : ?timing:Hif_ref.Spi_pins.timing -> ?partial:bool list -> b -> int list -> int array

  val rows : b -> int
  val pins : b -> Hif_ref.Spi_pins.pin array
  val to_pads : ?expect:expect -> b -> t
end
