(** One RTL side of the lockstep (README H.6): a record of closures, so that faults can wrap it. *)
open Modelrun_model

type t = {
  side : string;
  registers : string list;      (** every RTL register and memory (structural self-check) *)
  input_ports : string list;    (** the input ports the side has *)
  resolves : string -> bool;    (** a node (port, register, named wire) or memory exists *)
  width : string -> int option;
  apply : row:int -> rst:Stim.rst -> first:bool -> m:int -> op:Model.op option -> unit;
      (** set the inputs of a row; [first] = first row of a reset block *)
  read_pre : string -> int option;  (** after [apply], before the edge *)
  edge : unit -> unit;
  read_post : string -> int option;  (** after the edge *)
  read_mem : string -> int -> int option;  (** a memory word after the edge *)
  mem_size : string -> int option;  (** the number of words of a memory *)
}
