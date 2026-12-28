(** Contract P: cycle-level chip-side reference model of host_if (isa.md Appendix A; brief 06 §2.3).

    Call [step] once per clock cycle c with the inputs of cycle c; it returns the outputs of cycle c
    and advances the registers across the edge ending c. Cycle numbering follows isa §1.8/§3.1.1:
    a value written in c is visible from c+1. *)

open Types

type t

val create : build -> t

val step : t -> inputs -> outputs

(** Annotations of the last [step] (not compared with the RTL; used by the Contract-F consistency
    check and by tests). [frame] counts detected CS_n falls since the last chip reset, from 0;
    [pos] is a MOSI byte position within the frame. *)
type event =
  | Frame_start of { frame : int; status_byte : int; busy : bool }
  | Byte_done of { frame : int; pos : int; mosi : int; miso_next : int }
      (** MOSI byte [pos] completed in this cycle; [miso_next] is MISO byte [pos+1] (launched now) *)
  | Action of { frame : int; pos : int; action : action }
      (** an OP or local action issued in this cycle; for an XFER pop, [pos] is the byte whose last
          bit launched the popped word (the pop itself comes 4 cycles later) *)
  | Refused of { frame : int; pos : int; cmd : int; err_bit : int option; at_ap : bool }
      (** a refusal recorded at header completion ([pos] = last header byte); [err_bit] is the
          HIF_ERR bit set (None for RDBOOT); [at_ap] = refused only at the action point (MARK) *)
  | Illegal of { frame : int; pos : int }
  | Frame_end of { frame : int; bits : int }
      (** CS_n high detected for an active frame; [bits] MOSI bits were sampled in the frame *)
  | Dropped of { frame : int; pos : int; action : action }
      (** a second host action in one cycle (only with pins that violate A.2.2): not output *)

val events : t -> event list

(** Current frame counter (frames started since the last chip reset). *)
val frames : t -> int

val string_of_event : event -> string
