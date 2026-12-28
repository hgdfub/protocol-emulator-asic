(** Contract F: frame level, order only (brief 06 §2.4; isa A.13.1 write log L10855-10859;
    tape.md §13.1 L1614-1621). Converts a host write log to the ordered OPs and local actions. *)

open Types

(** One log entry per frame since the last chip reset, in order. *)
type frame_log = {
  mosi : int list;     (** every complete MOSI byte clocked, in order *)
  miso : int list;     (** MISO bytes 0 and 1 as logged (only as many as were clocked; extra ignored) *)
  partial_bits : int;  (** bits of an incomplete final MOSI byte (0-7); discarded (RD-57) *)
}

(** How an entry was decided from the log. *)
type basis =
  | Logged       (** fully decided by the logged bytes *)
  | Unconfirmed  (** MARK accepted at byte 0 (ACK 0xF8); a refusal at its action point is not
                     visible in the log (A.6.12) *)
  | Unknown      (** ARM or RECCLOSE whose MISO byte 1 was not clocked and whose S does not
                     decide the refusal *)

type entry = { frame : int; pos : int; action : action; basis : basis }

type result = {
  entries : entry list;            (** in issue order *)
  warnings : (int * string) list;  (** (frame, text): log bytes inconsistent with the protocol *)
}

val convert : build -> frame_log list -> result

val string_of_entry : entry -> string
