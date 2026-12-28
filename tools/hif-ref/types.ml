(* Types shared by Contract P (Chip), Contract F (Frames) and the pin helper.
   Spec: docs/specs/isa.md Appendix A (L9918-10945); brief 06 §2.3-2.4. See README.md. *)

(* Build constants (A.9 PARAM/PARAM2, isa L543, L560). *)
type build = {
  fifo_depth : int;      (* FIFO_DEPTH, 1..8 (8 baseline, 6 at area-ladder step 4) *)
  pcw : int;             (* PCW = log2 PROG_DEPTH: 8 baseline (256x16), 7 for 128 words *)
  shd_present : int;     (* 3-bit mask, bit n = core n has a shadow unit (0b001 baseline) *)
  init_rtl : bool;
  follow_rtl : bool;
  design_id : int;       (* 32-bit design ID (ID_H, ID_L; O7 identity walk) *)
  rec_depth_log2 : int;  (* log2 record-SRAM depth: 9 (512x16) or 8 (256x16) *)
}

let default_build = {
  fifo_depth = 8; pcw = 8; shd_present = 0b001; init_rtl = false; follow_rtl = false;
  design_id = 0xC0DE5A01; rec_depth_log2 = 9;
}

let prog_depth b = 1 lsl b.pcw

(* Boundary and recorder status as presented to host_if in cycle c (values before the edge
   ending c). Arrays are indexed by core 0..2. *)
type status = {
  busy : bool;               (* scrub active (S.BUSY, sampled at the CS_n fall) *)
  halted : bool array;       (* run state = HALTED *)
  ran : bool array;          (* RAN flag *)
  tx_cnt : int array;        (* TX FIFO count (registered) *)
  rx_cnt : int array;        (* RX FIFO count (registered) *)
  rx_head : int array;       (* RX FIFO head word (show-ahead), 16 bits *)
  attn : bool;
  op_rej : bool;
  ill : bool array;
  rmap : int -> int;         (* boundary read-map value for RA in 0x00-0x0A, 0x10-0x1A, 0x20-0x2A,
                                0x30-0x36 (A.9 layout, unused bits 0); never called for other RA *)
  rec_state : int;           (* REC_STAT.STATE 0..3 *)
  rec_ovf : bool;            (* REC_STAT.OVF *)
  chain_empty : bool;        (* REC_STAT.CHAIN_EMPTY *)
  rec_wcnt : int;            (* REC_WCNT *)
  rec_mem : int -> int;      (* record-SRAM word, called only for addr < rec_wcnt *)
}

let idle_status = {
  busy = false; halted = [| true; true; true |]; ran = [| false; false; false |];
  tx_cnt = [| 0; 0; 0 |]; rx_cnt = [| 0; 0; 0 |]; rx_head = [| 0; 0; 0 |];
  attn = false; op_rej = false; ill = [| false; false; false |];
  rmap = (fun _ -> 0);
  rec_state = 0; rec_ovf = false; chain_empty = false; rec_wcnt = 0;
  rec_mem = (fun _ -> 0);
}

(* Inputs of cycle c. Pad levels are the levels during cycle c; synchronizer stage 1 captures them
   at edge c+1 (the model owns both synchronizer stages and the edge-detect previous values). *)
type inputs = {
  rst_sync : bool;
  pad_sck : bool;
  pad_cs_n : bool;
  pad_mosi : bool;
  status : status;
}

(* OP bus value (A.8): type 0-6, addr 10 bits, data 16 bits. *)
type op = { typ : int; addr : int; data : int }

(* host_if-local actions (A.1, A.3.4), taking effect at the end of the cycle they appear in. *)
type local =
  | Arm
  | Mark of int               (* 16-bit tag *)
  | Recclose
  | Reccfg of int * int       (* new REC_CFG0, REC_CFG1 *)
  | Hifclr of int             (* mask M *)

type action = Op of op | Local of local

(* Outputs of cycle c. *)
type outputs = {
  op : op option;             (* OP issued in c *)
  local : local option;       (* local action taking effect at the end of c *)
  miso : bool;                (* MISO level in c *)
  hif_err : int;              (* register values in c *)
  hif_crc : int;
  rec_cfg0 : int;
  rec_cfg1 : int;
}

(* OP type codes (A.8). *)
let t_wprog = 0 and t_wcfg = 1 and t_ctrl = 2 and t_push = 3 and t_pop = 4 and t_wevt = 5
and t_wreg = 6

(* HIF_ERR bits (A.10.1). *)
let e_prog_ref = 0 and e_busy_ref = 1 and e_arm_ref = 2 and e_mark_ref = 3 and e_boot_ref = 4

let rec_cfg0_reset = 0x0F14
let rec_cfg1_reset = 0x0000
let crc_reset = 0xFFFF

let string_of_op o = Printf.sprintf "op(t=%d a=0x%03x d=0x%04x)" o.typ o.addr o.data

let string_of_local = function
  | Arm -> "ARM"
  | Mark t -> Printf.sprintf "MARK(0x%04x)" t
  | Recclose -> "RECCLOSE"
  | Reccfg (a, b) -> Printf.sprintf "RECCFG(0x%04x,0x%04x)" a b
  | Hifclr m -> Printf.sprintf "HIFCLR(0x%02x)" m

let string_of_action = function Op o -> string_of_op o | Local l -> string_of_local l
