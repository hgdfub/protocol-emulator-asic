(* Build parameters (hw/rtl/params.ml) against isa §1.10 and read map A.9, written from the spec:
   W4-W5 build = FIFO_DEPTH 8, PKT_HW 0b111, LATCH_PRESENT 1, SHD_PRESENT 0b001, INIT_RTL 1, FOLLOW_RTL 0,
   record depth log2 9 (W4 plan 定3); PARAM = 0x2988 and PARAM2 = 0x29; the values isa §1.10 lists are
   accepted and others rejected. W4-E step E1: clkrec_tick = Suppress by default, Frozen also accepted (plan 定4). *)
open! Base
open Protoemu_rtl

let () =
  Check.start "params";
  let p = Params.w4_w5 in
  Check.check (p.fifo_depth = 8) "FIFO_DEPTH %d, expected 8" p.fifo_depth;
  Check.check (p.pkt_hw = 0b111) "PKT_HW %d, expected 7" p.pkt_hw;
  Check.check p.latch_present "LATCH_PRESENT 0, expected 1";
  Check.check (p.shd_present = 0b001) "SHD_PRESENT %d, expected 1" p.shd_present;
  Check.check p.init_rtl "INIT_RTL 0, expected 1";
  Check.check (not p.follow_rtl) "FOLLOW_RTL 1, expected 0";
  Check.check (p.rec_depth_log2 = 9) "record depth log2 %d, expected 9" p.rec_depth_log2;
  (* W4-E step E1 (hw/README.md section 2; W4 plan 定4): NCO case 4 is generated with Suppress by default *)
  Check.check
    (Poly.equal p.clkrec_tick Params.Clkrec_tick.Suppress)
    "clkrec_tick %s, expected Suppress"
    (Sexp.to_string (Params.Clkrec_tick.sexp_of_t p.clkrec_tick));
  Check.check (Params.n_cores = 3) "N_CORES %d" Params.n_cores;
  Check.check (Params.prog_depth = 256) "PROG_DEPTH %d" Params.prog_depth;
  Check.check (Params.pcw = 8 && Params.tw = 8) "PCW %d TW %d" Params.pcw Params.tw;
  Check.check (Params.scrub_cycles = 256) "SCRUB_CYCLES %d" Params.scrub_cycles;
  Check.check (Params.param_word p = 0x2988) "PARAM 0x%04x, expected 0x2988" (Params.param_word p);
  Check.check (Params.param2_word p = 0x29) "PARAM2 0x%02x, expected 0x29" (Params.param2_word p);
  Check.check (List.is_empty (Params.validate p)) "W4-W5 build rejected: %s" (String.concat ~sep:"; " (Params.validate p));
  Check.check
    (String.equal (Params.rec_macro_name p) "RM_IHPSG13_1P_512x16_c2_bm_bist")
    "record macro %s" (Params.rec_macro_name p);
  let r8 = { p with Params.rec_depth_log2 = 8 } in
  Check.check
    (String.equal (Params.rec_macro_name r8) "RM_IHPSG13_1P_256x16_c2_bm_bist")
    "record macro at depth 2^8: %s" (Params.rec_macro_name r8);
  (* PARAM of another valid build, field by field: FIFO_DEPTH 6, SHD 0, INIT 0, FOLLOW 1 *)
  let other = { p with Params.fifo_depth = 6; shd_present = 0; latch_present = false; init_rtl = false; follow_rtl = true } in
  Check.check (Params.param_word other = 0x3086) "PARAM of the step-4/5 build 0x%04x, expected 0x3086" (Params.param_word other);
  Check.check (Params.param2_word r8 = 0x28) "PARAM2 at depth 2^8 0x%02x, expected 0x28" (Params.param2_word r8);
  let good =
    [ "ladder step 4 (FIFO 6)", { p with Params.fifo_depth = 6 }
    ; "ladder step 2 (PKT_HW one core)", { p with Params.pkt_hw = 0b100 }
    ; "ladder step 5 (no shadow, no latch)", { p with Params.shd_present = 0; latch_present = false }
    ; "expansion rule (SHD 0b111)", { p with Params.shd_present = 0b111 }
    ; "ladder step 3 (record 256x16)", r8
    ; "FOLLOW_RTL 1", { p with Params.follow_rtl = true }
    ; "clkrec_tick Frozen (the comparison build of plan 定4)", { p with Params.clkrec_tick = Params.Clkrec_tick.Frozen }
    ]
  in
  List.iter good ~f:(fun (what, q) ->
    Check.check (List.is_empty (Params.validate q)) "%s rejected: %s" what (String.concat ~sep:"; " (Params.validate q)));
  let bad =
    [ "LATCH_PRESENT 0 with SHD_PRESENT 0b001", { p with Params.latch_present = false }, "LATCH_PRESENT"
    ; "FIFO_DEPTH 7", { p with Params.fifo_depth = 7 }, "FIFO_DEPTH"
    ; "PKT_HW 0b011", { p with Params.pkt_hw = 0b011 }, "PKT_HW"
    ; "SHD_PRESENT 0b010", { p with Params.shd_present = 0b010 }, "SHD_PRESENT"
    ; "record depth log2 10", { p with Params.rec_depth_log2 = 10 }, "record depth"
    ]
  in
  List.iter bad ~f:(fun (what, q, word) ->
    let problems = Params.validate q in
    Check.check
      (List.exists problems ~f:(fun m -> String.is_substring m ~substring:word))
      "%s not rejected for %s: [%s]" what word (String.concat ~sep:"; " problems));
  Check.finish ()
;;
