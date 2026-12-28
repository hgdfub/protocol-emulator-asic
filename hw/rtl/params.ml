(* Build parameters of the product RTL (isa §1.10 "Model build constants" table; read map A.9 PARAM and
   PARAM2). The W4-W5 build is [w4_w5] (W4 plan 定3): FIFO_DEPTH 8, PKT_HW 0b111, LATCH_PRESENT 1,
   SHD_PRESENT 0b001, INIT_RTL 1, FOLLOW_RTL 0, record depth log2 9 (PARAM = 0x2988, PARAM2 = 0x29).

   Fixed by the storage decision (isa §1.10): N_CORES 3, PROG_DEPTH 256 (one RM_IHPSG13_1P_256x16 per
   core), PCW = TW = log2 PROG_DEPTH = 8, SCRUB_CYCLES = PROG_DEPTH; protocol version 1 (A.9).

   [validate] accepts exactly the values the isa table lists:
     FIFO_DEPTH     8 (baseline) or 6 (area-ladder step 4)
     PKT_HW         0b111 (baseline) or a single core's bit (area-ladder step 2)
     SHD_PRESENT    0b001 (baseline), 0b000 (step 5) or 0b111 (expansion rule §8.18)
     LATCH_PRESENT  1, or 0 only together with SHD_PRESENT = 0b000
     record depth   log2 9 (512x16, baseline) or 8 (256x16, area-ladder step 3)
     INIT_RTL, FOLLOW_RTL  either value

   [clkrec_tick] (W4-E step E1; W4 plan 定4; hw/README.md sections 2 and 15.11) is a generation parameter of the
   plan, not an isa §1.10 constant (no PARAM bit): NCO case 4 for a clock-recovery re-phase. [Suppress] (the W4-W5
   build) suppresses the tick of the re-phase cycle (isa §6.11, §7.3.1 case 4 at tag s13-w4a; owner ruling
   2026-11-19, rule (a)); [Frozen] keeps that tick (the earlier text), for comparison only. Both validate. *)

open! Base

module Clkrec_tick = struct
  type t =
    | Frozen
    | Suppress
  [@@deriving sexp_of]
end

type t =
  { fifo_depth : int
  ; pkt_hw : int
  ; latch_present : bool
  ; shd_present : int
  ; init_rtl : bool
  ; follow_rtl : bool
  ; rec_depth_log2 : int
  ; clkrec_tick : Clkrec_tick.t
  }
[@@deriving sexp_of]

let n_cores = 3
let prog_depth = 256
let pcw = 8
let tw = pcw
let scrub_cycles = prog_depth
let protocol_version = 1

let w4_w5 =
  { fifo_depth = 8
  ; pkt_hw = 0b111
  ; latch_present = true
  ; shd_present = 0b001
  ; init_rtl = true
  ; follow_rtl = false
  ; rec_depth_log2 = 9
  ; clkrec_tick = Clkrec_tick.Suppress
  }
;;

(* every problem found; [] = a valid build *)
let validate t =
  List.filter_map
    ~f:Fn.id
    [ (if t.fifo_depth = 8 || t.fifo_depth = 6
       then None
       else Some (Printf.sprintf "FIFO_DEPTH %d is not 8 or 6" t.fifo_depth))
    ; (if List.mem [ 0b111; 0b001; 0b010; 0b100 ] t.pkt_hw ~equal:Int.equal
       then None
       else Some (Printf.sprintf "PKT_HW %d is not 0b111 or one core's bit" t.pkt_hw))
    ; (if List.mem [ 0b001; 0b000; 0b111 ] t.shd_present ~equal:Int.equal
       then None
       else Some (Printf.sprintf "SHD_PRESENT %d is not 0b001, 0b000 or 0b111" t.shd_present))
    ; (if t.latch_present || t.shd_present = 0
       then None
       else Some "LATCH_PRESENT 0 needs SHD_PRESENT 0b000")
    ; (if t.rec_depth_log2 = 9 || t.rec_depth_log2 = 8
       then None
       else Some (Printf.sprintf "record depth log2 %d is not 9 or 8" t.rec_depth_log2))
    ]
;;

(* read map A.9, RA 0x3A: [3:0] FIFO_DEPTH; [7:4] PCW; [10:8] SHD_PRESENT; [11] INIT_RTL;
   [12] FOLLOW_RTL; [15:13] protocol version *)
let param_word t =
  t.fifo_depth
  lor (pcw lsl 4)
  lor (t.shd_present lsl 8)
  lor (Bool.to_int t.init_rtl lsl 11)
  lor (Bool.to_int t.follow_rtl lsl 12)
  lor (protocol_version lsl 13)
;;

(* read map A.9, RA 0x3B: [3:0] log2 of the record-SRAM depth; [5:4] N_CORES - 1 *)
let param2_word t = t.rec_depth_log2 lor ((n_cores - 1) lsl 4)

(* the record macro follows the record depth (isa §1.10; area-ladder step 3 = the 256x16 macro) *)
let rec_macro_name t =
  match t.rec_depth_log2 with
  | 9 -> "RM_IHPSG13_1P_512x16_c2_bm_bist"
  | 8 -> "RM_IHPSG13_1P_256x16_c2_bm_bist"
  | n -> raise_s [%message "Params.rec_macro_name: record depth log2 not 8 or 9" (n : int)]
;;
