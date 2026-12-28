open Modelrun_model
type t = {
  side : string;
  registers : string list;
  input_ports : string list;
  resolves : string -> bool;
  width : string -> int option;
  apply : row:int -> rst:Stim.rst -> first:bool -> m:int -> op:Model.op option -> unit;
  read_pre : string -> int option;
  edge : unit -> unit;
  read_post : string -> int option;
  read_mem : string -> int -> int option;
  mem_size : string -> int option;
}
