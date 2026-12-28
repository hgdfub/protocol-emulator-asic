(** The Verilator RTL side (tools/lockstep/README.md section H.11; docs/plans/w4-j/README.md 1, 4). *)

(** [Mapping.default] with the three DOUT rows on [prog_sram_<n>.i_SRAM_1P_behavioral_bm_bist.dr_r] and the internal
    rows [prog_sram_<n>_standin_mem] renamed [prog_sram_<n>.i_SRAM_1P_behavioral_bm_bist.memory] *)
val default_mapping : Lockstep.Mapping.t

(** the DOUT register and the SRAM array of macro [n] *)
val dout_name : int -> string

val mem_name : int -> string

(** DIR/design.txt as (key, rest of the line) pairs; [] without the file *)
val design : dir:string -> (string * string) list

(** the design's variant ("good" unless DIR/design.txt says otherwise) and label (the directory's name without one) *)
val variant : dir:string -> string

val label : dir:string -> string

(** starts DIR/sim and presents it as an RTL side named "verilator". [seed] (default 1): the power-up generator of the
    SRAM arrays and DOUT registers, as the cyclesim side's; [x_seed]: Verilator's randomised initial values with that
    seed (default: every variable 0); [dout_preset]: as H.2. The bench runs as the leader of a new process group; every
    failure of the bench (no READY, a reply out of protocol, the end of a channel, no reply within LOCKSTEP_VL_REPLY_S,
    default 60 s: README H.11 "Reply bound and the end of the bench") kills that group, reaps the bench and raises
    [Failure "the Verilator bench ..."]; an invalid LOCKSTEP_VL_REPLY_S raises [Failure "LOCKSTEP_VL_REPLY_S=..."]. *)
val create :
  ?seed:int -> ?x_seed:int -> ?dout_preset:int -> dir:string -> mapping:Lockstep.Mapping.t -> unit -> Lockstep.Rtl.t
