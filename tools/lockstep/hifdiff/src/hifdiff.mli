(** The host_if differential bench (W4-I part 2, role 乙; contract docs/plans/w4-i/diff/README.md): one stream of
    pads, rst_sync and environment drives the RTL host_if (Protoemu_rtl.Host_if.circuit in Cyclesim) and the
    reference (Hif_ref.Chip, Contract P); every cycle the observations of README section 2 are compared. *)

module SP = Hif_ref.Spi_pins

(** {1 Environment: every status input of Contract P = every non-pad input of the RTL} *)

type env = {
  busy : bool;
  halted : bool array;   (** core 0..2 *)
  ran : bool array;
  ill : bool array;
  op_rej : bool;
  attn : bool;
  tx_cnt : int array;    (** 0..8 *)
  rx_cnt : int array;    (** 0..8 *)
  rx_head : int array;   (** 16 bits *)
  rmap : int array;      (** 64 read-map words, ra 0x00..0x3F; 0x3A/0x3B hold [param_word]/[param2_word] *)
  rec_state : int;       (** 0..3 *)
  rec_ovf : bool;
  chain_empty : bool;
  rec_wcnt : int;        (** 0..512 *)
}

val param_word : int    (** 0x2988, PARAM of the W4 plan 定3 build (hw/README section 2) *)
val param2_word : int   (** 0x29 *)
val default_design_id : int   (** 0xA5C31E69 *)

(** not BUSY, every core HALTED, RAN/ILL/OP_REJ/ATTN 0, counts 0, heads 0, rmap 0 except 0x3A/0x3B, STATE 0,
    OVF 0, CHAIN_EMPTY 0, REC_WCNT 0 *)
val env0 : env

(** The Contract P status of [env] (rmap word lookup; [rec_mem] as given). *)
val status_of : env -> rec_mem:(int -> int) -> Hif_ref.Types.status

(** The RTL's non-pad, non-reset inputs for [env] (name, value), packed as hw/README 17.2 says (core n at
    [4n+3:4n] / [16n+15:16n]; rmap word ra at [16ra+15:16ra]). Every input of the list: busy halted ran ill op_rej
    attn tx_count rx_count rx_head rmap rec_state rec_ovf chain_empty rec_wcnt. *)
val rtl_inputs : env -> (string * Hardcaml.Bits.t) list

(** {1 Streams} *)

(** Minimum counts checked after a run (README section 3 rule 5); counted on the reference side. *)
type expect =
  | Min_op of int * int        (** OP type, minimum number of OPs of that type *)
  | Min_ops of int             (** OPs of any type *)
  | Min_local of string * int  (** "arm" | "recclose" | "mark" | "reccfg" | "hifclr" *)
  | Min_err_set of int * int   (** HIF_ERR bit b, minimum number of 0 -> 1 changes of it *)
  | Min_illegal of int         (** reference Illegal events *)
  | Min_frames of int          (** reference Frame_start events *)
  | Min_cmds of int            (** distinct command bytes completed as byte 0 *)
  | Min_o7 of int              (** cycles with MISO = 1 while the CS_n pad is high (O7 bits) *)
  | Min_mem_reads of int       (** reference reads of the record SRAM image (always below REC_WCNT) *)
  | Min_resets of int          (** reset blocks after the first *)

type stream = {
  name : string;
  seed : int;
  pins : SP.pin array;     (** pad levels per cycle *)
  rst : bool array;        (** rst_sync per cycle *)
  env : env array;         (** environment per cycle *)
  rec_mem : int array;     (** 512 record-SRAM words, static *)
  o7 : (int * int) list;   (** declared O7 windows [a, b): CS_n pad high, SCK pad may be high *)
  expect : expect list;
}

(** Validity of README section 3 (rules 1-4). *)
val check_stream : stream -> (unit, string) result

(** md5 (hex) of the pad, rst and environment sequence *)
val stream_md5 : stream -> string

(** {1 Observations and their comparison} *)

type local = L_arm | L_recclose | L_mark of int | L_reccfg | L_hifclr of int

type obs = {
  op : (int * int * int) option;  (** type, addr, data *)
  locals : local list;            (** in the order arm, recclose, mark, reccfg, hifclr *)
  miso : bool;
  hif_err : int;
  hif_crc : int;
  rec_cfg0 : int;
  rec_cfg1 : int;
  op_idle_bad : bool;             (** RTL: op_type/op_addr/op_data not 0 while op_valid = 0 *)
  strobe_idle_bad : bool;         (** RTL: mark_tag <> 0 without mark, or hifclr_m <> 0 without hifclr *)
}

(** the reset outputs: no OP, no local action, MISO 0, HIF_ERR 0, HIF_CRC 0xFFFF, REC_CFG0 0x0F14, REC_CFG1 0 *)
val idle_obs : obs

val obs_of_ref : Hif_ref.Types.outputs -> obs

(** (r0, r1) of a reference [Reccfg (r0, r1)] in this cycle *)
val reccfg_payload : Hif_ref.Types.outputs -> (int * int) option

(** The RTL observation from its output ports (port name -> value). *)
val obs_of_ports : (string -> int) -> obs

(** Differences (field, RTL value, reference value) in the field order miso, op, local, hif_err, hif_crc, rec_cfg0,
    rec_cfg1, op_idle, strobe_idle. *)
val compare_obs : rtl:obs -> ref_:obs -> (string * string * string) list

val string_of_obs : obs -> string

(** README section 2 [rdb_read]: a read is allowed only inside an accepted RDBOOT frame and below REC_WCNT. *)
val rdb_ok : in_rdboot:bool -> req:bool -> addr:int -> wcnt:int -> bool

(** {1 The record macro model (the RTL's rec_dout)} *)

module Macro : sig
  type t
  val create : seed:int -> t
  val dout : t -> int
  (** the edge ending a cycle with [req]: dout <- mem.(addr); otherwise held *)
  val step : t -> req:bool -> addr:int -> mem:int array -> unit
end

(** {1 Plants (bench self-test)} *)

type plant_at = At_cycle of int | At_op of int | At_local of int
type plant = { field : string; at : plant_at }

(** "F@AT", F in miso op local hif_err hif_crc rec_cfg0 rec_cfg1 rdb_read reccfg_payload; AT a cycle number, opN or
    localN *)
val parse_plant : string -> (plant, string) result

(** the RTL-side observation with field [f] altered (README section 5) *)
val apply_plant : string -> obs -> obs

(** {1 Runs} *)

type side = Rtl of string  (** "good" or a planted variant name *) | Ref_side

val variants : string list   (** Host_if.Variant.planted names *)

type outcome = Same | Diff | Invalid of string | Error of string

type cover = {
  op_types : int array;     (** 8 *)
  local_kinds : int array;  (** 5: arm recclose mark reccfg hifclr *)
  err_set : int array;      (** 5 *)
  illegal : int;
  frames : int;
  cmd_bytes : int array;    (** 256 *)
  o7_ones : int;
  mem_reads : int;
  resets : int;
  rdb_reads : int;          (** RTL rdb_req cycles *)
}

type report = {
  outcome : outcome;
  cycles : int;             (** stream length *)
  compared : int;           (** cycles compared *)
  first : int option;       (** first differing cycle *)
  first_fields : string list;
  diffs : int;              (** differing cycles counted *)
  cover : cover;
  expect_ok : bool;
}

(** Run [stream] on both sides. [print] gets every output line (README section 5). *)
val run :
  ?side:side -> ?plant:plant -> ?design_id:int -> ?all_diffs:bool -> ?print:(string -> unit) -> stream -> report

val expect_ok : expect list -> cover -> (unit, string) result
val string_of_outcome : outcome -> string
val add_cover : cover -> cover -> cover
val empty_cover : unit -> cover
