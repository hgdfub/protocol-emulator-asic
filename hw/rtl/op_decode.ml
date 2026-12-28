(* The OP decode of the boundary (W4-G step G2; hw/README.md section 16.9.1; isa.md at tag s13-w4a A.6.5 CTRL, A.6.7
   WREG, A.7 rejections, A.8 OP bus and Totality, §2.15.5 register indices, §3.13.3 OP gate; rd RD-05, RD-09).

   One OP per cycle h; its effect from h+1 (the outputs are strobes and data of cycle h for the blocks' next state).
   ok = valid AND NOT scrub: during the scrub an OP has no output and leaves OP_REJ. For ok, an OP is either accepted
   (its strobe) or rejected (chip_op_reject; the sticky register chip_op_rej <- 1 at h+1, nothing else changes).
   Bit n of every per-core strobe is core n; the data fields are shared. The table is section 16.9.1.

   [Variant] values other than [Good] are planted defects for test/rtl/test_boundary_g2.ml only. *)

open! Base
open Hardcaml
open Signal

module Variant = struct
  type t =
    | Good
    | Scrub_not_gated (* OPs act during the scrub *)
    | Mode_any_state (* switch-MODE accepted while not HALTED *)
    | Start_no_reject (* START of a core that is not HALTED is not rejected *)
    | Pc_wr_running (* PC write accepted while not HALTED *)
    | Wprog_running (* A.8 row 8 missing *)
    | Push_full_ok (* row 9 missing *)
    | Pop_empty_ok (* row 10 missing *)
    | Ctrl_data_ignored (* row 2: core control with data <> 0 accepted *)
    | Type7_ok (* row 1 missing *)
    | Core3_ok (* row 3: core field 3 accepted (no effect, no OP_REJ) *)
    | Wreg_idx5_ok (* core register index 5 accepted *)
    | Rej_not_sticky (* OP_REJ holds for one cycle only *)
    | Err_clr_ignored (* ERR_CLR does not clear OP_REJ *)
    | Cfg_high_ok (* row 5: a = addr[5:0] whatever addr[7:6] *)
    | Wevt_addr_ignored (* row 7: write events with addr <> 0 accepted *)
    | Stop_rejected_halted (* STOP of a HALTED core rejected *)
  [@@deriving sexp_of]

  let planted =
    [ "scrub_not_gated", Scrub_not_gated
    ; "mode_any_state", Mode_any_state
    ; "start_no_reject", Start_no_reject
    ; "pc_wr_running", Pc_wr_running
    ; "wprog_running", Wprog_running
    ; "push_full_ok", Push_full_ok
    ; "pop_empty_ok", Pop_empty_ok
    ; "ctrl_data_ignored", Ctrl_data_ignored
    ; "type7_ok", Type7_ok
    ; "core3_ok", Core3_ok
    ; "wreg_idx5_ok", Wreg_idx5_ok
    ; "rej_not_sticky", Rej_not_sticky
    ; "err_clr_ignored", Err_clr_ignored
    ; "cfg_high_ok", Cfg_high_ok
    ; "wevt_addr_ignored", Wevt_addr_ignored
    ; "stop_rejected_halted", Stop_rejected_halted
    ]
  ;;
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; op_valid : 'a
    ; op_type : 'a [@bits 3]
    ; op_addr : 'a [@bits 10]
    ; op_data : 'a [@bits 16]
    ; scrub : 'a (* the scrub is active in this cycle *)
    ; halted : 'a [@bits 3] (* bit n: core n HALTED in this cycle *)
    ; tx_count : 'a [@bits 12] (* [4n+3:4n]: core n's TX FIFO count held in this cycle *)
    ; rx_count : 'a [@bits 12]
    ; osel_uo : 'a [@bits 35] (* the held uo_out selects, for the judge *)
    ; vpin_od : 'a [@bits 12] (* bit 4n+i: core n's held VPIN_OD[i], for the judge *)
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { start : 'a [@bits 3]
    ; stop : 'a [@bits 3]
    ; step : 'a [@bits 3]
    ; reset : 'a [@bits 3]
    ; mode : 'a [@bits 3] (* accepted switch-MODE *)
    ; mode_val : 'a (* its new MODE, 1 = SHADOW (sub 6) *)
    ; wr : 'a [@bits 3] (* accepted write-register to a core *)
    ; wr_idx : 'a [@bits 3]
    ; wr_data : 'a [@bits 16]
    ; wcfg : 'a [@bits 3] (* accepted write-config to a core *)
    ; wcfg_addr : 'a [@bits 6]
    ; wcfg_data : 'a [@bits 16]
    ; chip_wr : 'a (* accepted write-config to the chip unit *)
    ; push : 'a [@bits 3]
    ; push_data : 'a [@bits 16]
    ; pop : 'a [@bits 3]
    ; wprog : 'a [@bits 3] (* accepted write-program *)
    ; prog_addr : 'a [@bits 8]
    ; prog_data : 'a [@bits 16]
    ; host_set : 'a [@bits 8] (* the host EVT pair of an accepted write-events OP *)
    ; host_clr : 'a [@bits 8]
    ; clear_latch : 'a
    ; err_clr : 'a (* accepted ERR_CLR (write register, unit 3, index 0) *)
    ; reject : 'a (* this OP is rejected *)
    ; op_rej : 'a (* chip_op_rej as held *)
    }
  [@@deriving hardcaml]
end

let create ?(variant = Variant.Good) ?(params = Params.w4_w5) scope (i : Signal.t I.t) : Signal.t O.t =
  let ( -- ) = Scope.naming scope in
  let is v = Poly.equal variant v in
  let n_cores = Params.n_cores in
  let ok = if is Variant.Scrub_not_gated then i.op_valid else i.op_valid &: ~:(i.scrub) in
  let ty k = i.op_type ==:. k in
  let u = select i.op_addr 9 8 in
  let low8 = select i.op_addr 7 0 in
  let a6 = select i.op_addr 5 0 in
  let sub = select i.op_addr 3 0 in
  let sub_is k = sub ==:. k in
  let data0 = i.op_data ==:. 0 in
  let unit_is n = u ==:. n in
  let is_core = ~:(unit_is 3) in
  let of_u v w = Mux_tree.mux u (List.init 4 ~f:(fun n -> if n < n_cores then select v ((w * n) + w - 1) (w * n) else zero w)) in
  let halted_u = of_u i.halted 1 in
  (* rows 3, 4, 6: a core-addressed OP; Core3_ok also accepts core field 3, which then addresses nothing *)
  let for_core cond = (is_core &: cond) |: if is Variant.Core3_ok then unit_is 3 else gnd in
  (* type 0: write program *)
  let pc_ok =
    if Params.prog_depth >= 256 then vdd else low8 <:. Params.prog_depth
  in
  let acc0 = for_core ((if is Variant.Wprog_running then vdd else halted_u) &: pc_ok) in
  (* type 1: write config *)
  let high_ok = if is Variant.Cfg_high_ok then vdd else select i.op_addr 7 6 ==:. 0 in
  let cfg_rej =
    Chip_cfg.reject params ~unit:u ~a:a6 ~data:i.op_data ~osel_uo:i.osel_uo ~vpin_od:i.vpin_od
  in
  let acc1 = high_ok &: ~:cfg_rej in
  (* type 2: core control, MODE switch, clear latch (A.6.5) *)
  let shape2 = (select i.op_addr 7 4 ==:. 0) &: if is Variant.Ctrl_data_ignored then vdd else data0 in
  let core_sub = List.fold [ 2; 3; 4; 5; 6 ] ~init:(sub_is 1) ~f:(fun acc k -> acc |: sub_is k) in
  let needs_halt =
    (if is Variant.Start_no_reject then gnd else sub_is 1)
    |: sub_is 3
    |: if is Variant.Mode_any_state then gnd else sub_is 5 |: sub_is 6
  in
  let stop_bad = if is Variant.Stop_rejected_halted then sub_is 2 &: halted_u else gnd in
  let acc2_core = is_core &: core_sub &: (~:needs_halt |: halted_u) &: ~:stop_bad in
  let acc2 = shape2 &: (acc2_core |: (unit_is 3 &: sub_is 1)) in
  (* types 3, 4: push TX, pop RX (counts at the start of the cycle, RD-09) *)
  let tx_u = of_u i.tx_count 4
  and rx_u = of_u i.rx_count 4 in
  let low0 = low8 ==:. 0 in
  let acc3 = for_core (low0 &: if is Variant.Push_full_ok then vdd else tx_u <:. params.Params.fifo_depth) in
  let acc4 = for_core (low0 &: data0 &: if is Variant.Pop_empty_ok then vdd else rx_u <>:. 0) in
  (* type 5: write events *)
  let acc5 = (if is Variant.Wevt_addr_ignored then vdd else i.op_addr ==:. 0) &: ~:data0 in
  (* type 6: write register (A.6.7) *)
  let idx_ok = if is Variant.Wreg_idx5_ok then low8 <=:. 5 else low8 <=:. 4 in
  let pc_rule = if is Variant.Pc_wr_running then vdd else ~:(low8 ==:. 3) |: halted_u in
  let acc6 = (is_core &: idx_ok &: pc_rule) |: (unit_is 3 &: low0) in
  let acc7 = if is Variant.Type7_ok then vdd else gnd in
  let accepted = Mux_tree.mux i.op_type [ acc0; acc1; acc2; acc3; acc4; acc5; acc6; acc7 ] in
  let reject = (ok &: ~:accepted) -- "chip_op_reject" in
  let take k acc = ok &: ty k &: acc in
  let t0 = take 0 acc0
  and t1 = take 1 acc1
  and t2 = take 2 acc2
  and t3 = take 3 acc3
  and t4 = take 4 acc4
  and t5 = take 5 acc5
  and t6 = take 6 acc6 in
  let per_core t cond = concat_lsb (List.init n_cores ~f:(fun n -> t &: unit_is n &: cond)) in
  let err_clr = t6 &: unit_is 3 in
  let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
  let rej_q = wire 1 in
  let cleared = if is Variant.Err_clr_ignored then gnd else err_clr &: bit i.op_data 0 in
  let held = if is Variant.Rej_not_sticky then gnd else rej_q in
  let op_rej = reg spec (mux2 reject vdd (mux2 cleared gnd held)) -- "chip_op_rej" in
  rej_q <== op_rej;
  let host_set, host_clr = Evt.host_pair ~accepted:t5 ~data:i.op_data () in
  { O.start = per_core t2 (sub_is 1)
  ; stop = per_core t2 (sub_is 2)
  ; step = per_core t2 (sub_is 3)
  ; reset = per_core t2 (sub_is 4)
  ; mode = per_core t2 (sub_is 5 |: sub_is 6)
  ; mode_val = sub_is 6
  ; wr = per_core t6 vdd
  ; wr_idx = sel_bottom low8 3
  ; wr_data = i.op_data
  ; wcfg = per_core t1 vdd
  ; wcfg_addr = a6
  ; wcfg_data = i.op_data
  ; chip_wr = t1 &: unit_is 3
  ; push = per_core t3 vdd
  ; push_data = i.op_data
  ; pop = per_core t4 vdd
  ; wprog = per_core t0 vdd
  ; prog_addr = uresize (sel_bottom low8 Params.pcw) 8
  ; prog_data = i.op_data
  ; host_set
  ; host_clr
  ; clear_latch = t2 &: unit_is 3
  ; err_clr
  ; reject
  ; op_rej
  }
;;

let circuit ?variant ?params () =
  let scope = Scope.create ~flatten_design:true () in
  let i = I.map2 I.port_names I.port_widths ~f:Signal.input in
  let o = create ?variant ?params scope i in
  Circuit.create_exn ~name:"op_decode_test" (O.to_list (O.map2 O.port_names o ~f:Signal.output))
;;
