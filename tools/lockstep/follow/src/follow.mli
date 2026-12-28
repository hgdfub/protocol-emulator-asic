(** The top-level observe-and-follow lockstep (docs/plans/w4-h-v2/README.md sections 2-8). *)
open Modelrun_model

type obs_row = { rst_n : int; rst_sync_n : int; v : int; op : Model.op option; miso : int }

(** "good" and the names of Host_if.Variant.planted *)
val variants : string list

(** the observe pass (README 4 step 1) *)
val observe : ?seed:int -> ?host_variant:string -> Pads.t -> obs_row array

(** the lockstep stimulus of the observed rows; raises Lockstep.Stim.Bad when S1-S5 do not hold *)
val derive : Pads.t -> obs_row array -> Lockstep.Stim.t

type obs_fault = Op_late | Op_drop of int | V_sync1

(** "op-late", "op-drop:<i>", "v-sync1"; raises Failure *)
val obs_fault_of_string : string -> obs_fault

val obs_fault_to_string : obs_fault -> string

(** the altered stimulus and its first altered row (None: the fault changes nothing) *)
val apply_obs_fault : obs_fault -> Lockstep.Stim.t -> Lockstep.Stim.t * int option

exception Guard of int * string

(** the follow side (README 4 step 2) for [stim], the stimulus the loop runs, derived from [pads] *)
val side :
  ?seed:int -> ?host_variant:string -> guard:bool -> mapping:Lockstep.Mapping.t -> pads:Pads.t -> stim:Lockstep.Stim.t -> unit ->
  Lockstep.Rtl.t

type latency = {
  pad_v_holds : int list;  (** the L in 0..4 with V(k) = pads(k - L) in every row of the window *)
  pad_v_rows : int;
  v_changes : int;
  sck_op : (int * (int * int) list) list;  (** OP type, (latency, count) list; latency -1 = no SCK rise within 64 rows *)
  csn_fall : (int * int) list;
  csn_rise : (int * int) list;
}

val latency : Pads.t -> obs_row array -> latency
val latency_lines : latency -> string list

type opts = {
  seed : int;
  host_variant : string;
  obs_fault : obs_fault option;
  guard : bool;
  mapping : Lockstep.Mapping.t;
  stim_out : string option;
  op_trace : string option;
  context : int;
  stop_at_first : bool;
  out : string -> unit;
}

val default_opts : mapping:Lockstep.Mapping.t -> opts

type outcome = {
  code : int;  (** 0 PASS, 1 MISMATCH, 2 ERROR, 3 INVALID, 4 MODEL-ONLY *)
  result : string;  (** the FOLLOW RESULT line *)
  first_altered : int option;
  detect_row : int option;  (** the guard's row or the first mismatching row *)
  ops : int;
}

val run : opts -> path:string -> Pads.t -> outcome

(** "<row> <T.AAA.DDDD>" per observed OP *)
val op_trace_lines : obs_row array -> string list

(** the first difference of two OP traces (index, line of a, line of b; "-" past the end), None if equal *)
val opdiff : string list -> string list -> (int * string * string) option
