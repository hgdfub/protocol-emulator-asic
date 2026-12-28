(** Stimuli of the host_if differential bench (docs/plans/w4-i/diff/README.md section 4): the stream builder, the
    directed stimuli d-* and the random stimuli r-<seed>, and the sets. *)

(** name -> (seed -> stream); the random stimuli are listed as "r" (use [get "r-<n>"]) *)
val stims : (string * (int -> Hifdiff.stream)) list

(** [get name seed]: a directed name, or "r-<n>" (seed n); raises Not_found *)
val get : string -> int -> Hifdiff.stream

(** set name -> members (stimulus name, design ID) *)
val sets : (string * (string * int) list) list

val directed : string list
