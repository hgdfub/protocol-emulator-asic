(* W6-A1 (role 甲, 2026-12-01): the recorder core, the contract of hw/README.md section 20 (written before this
   code, from docs/specs/tape.md, sha256 prefix cc8eacd6c777028a; "L" numbers are its lines). One module: the bundle
   former (tape §4.3-§4.4, §5.1-§5.7), the checkpoint schedule and the MISR (§6.1-§6.3), the recorder states and the
   closing sequence (§8.1-§8.5), the FF queue, the SRAM FIFO / BOOT buffer and the record-macro port (§9.2-§9.3), and
   the record macro itself (instance rec_sram, RD-76). Readings: RD-108 (a RECCFG in cycle a acts from a+1; the PAIR
   decision of a uses the value being written), RD-109 (closing words enter the FF queue from e on, as many per cycle
   as the queue has free entries at the start of the cycle; a same-cycle pop does not count).

   Every register is R+C on rst_sync_n through Rst.spec, without a register enable (feedback muxes); the only
   non-zero reset value (rec_p_sched = 4) is stored complemented (Rst.reg_init, RD-41). Multiplexers with more than
   two inputs are Mux_tree trees or AND-OR terms of mux2 (lint, section 15.7). [Variant] holds the planted defects of
   section 20.7 for the negative controls of test/rtl/recorder/test_recorder.ml only. *)

open! Base
open! Hardcaml
open! Signal

module Variant = struct
  type t =
    | Good
    | Short_at_2048
    | Pair_new
    | Pair_always
    | Host_ivl
    | Cp_first
    | Window_b3
    | P_immediate
    | Snapshot_mc
    | Fold_no_19
    | Boot_misr_kept
    | State_at_drain
    | Close_counts_pop
    | Recclose_offers
    | Accept_no_h
    | Reserve_6
    | Chain_empty_no_nwv
    | Write_first
    | Ren_on_write
    | Boot_addr_kept
    | Hist_not_cleared

  let planted =
    [ "short_at_2048", Short_at_2048
    ; "pair_new", Pair_new
    ; "pair_always", Pair_always
    ; "host_ivl", Host_ivl
    ; "cp_first", Cp_first
    ; "window_b3", Window_b3
    ; "p_immediate", P_immediate
    ; "snapshot_mc", Snapshot_mc
    ; "fold_no_19", Fold_no_19
    ; "boot_misr_kept", Boot_misr_kept
    ; "state_at_drain", State_at_drain
    ; "close_counts_pop", Close_counts_pop
    ; "recclose_offers", Recclose_offers
    ; "accept_no_h", Accept_no_h
    ; "reserve_6", Reserve_6
    ; "chain_empty_no_nwv", Chain_empty_no_nwv
    ; "write_first", Write_first
    ; "ren_on_write", Ren_on_write
    ; "boot_addr_kept", Boot_addr_kept
    ; "hist_not_cleared", Hist_not_cleared
    ]
  ;;
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; m : 'a [@bits 13]
    ; op_valid : 'a
    ; op_type : 'a [@bits 3]
    ; op_addr : 'a [@bits 10]
    ; op_data : 'a [@bits 16]
    ; uo_out_lo : 'a [@bits 7]
    ; uio_out : 'a [@bits 8]
    ; uio_oe : 'a [@bits 8]
    ; pc : 'a [@bits 24]
    ; cnt : 'a [@bits 32]
    ; osel_uo : 'a [@bits 35]
    ; arm : 'a
    ; recclose : 'a
    ; mark : 'a
    ; mark_tag : 'a [@bits 16]
    ; reccfg : 'a
    ; reccfg_pair : 'a [@bits 9]
    ; p_stream : 'a [@bits 3]
    ; p_boot : 'a [@bits 3]
    ; pair_cfg : 'a [@bits 9]
    ; rdb_req : 'a
    ; rdb_addr : 'a [@bits 9]
    ; may_consume : 'a
    ; ser_ready : 'a
    ; ser_idle : 'a
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { rec_state : 'a [@bits 2]
    ; rec_ovf : 'a
    ; chain_empty : 'a
    ; rec_wcnt : 'a [@bits 10]
    ; rec_dout : 'a [@bits 16]
    ; take : 'a
    }
  [@@deriving hardcaml]
end

let name = "protoemu_recorder"
let instance = "u_recorder"
let sram_instance = "rec_sram"
let queue_entries = 12 (* tape L1084 *)
let misr_poly = 0x04C11DB7 (* tape L821-822 *)

let w16 v = of_int ~width:16 v
let any l = reduce ~f:( |: ) l
let gate c x = mux2 c x (zero (width x))

let create ?(variant = Variant.Good) ?(params = Params.w4_w5) ?(design_id = Design_id.value) storage scope
  (i : Signal.t I.t) : Signal.t O.t
  =
  let is v = Poly.equal variant v in
  let ( -- ) = Scope.naming scope in
  let d = params.rec_depth_log2 in
  let s = 1 lsl d in
  let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
  let reg_named ?(sp = spec) nm w =
    let dw = wire w in
    reg sp dw -- nm, dw
  in
  (* registers (section 20.3) *)
  let state, state_d = reg_named "rec_state_q" 2 in
  let ovf, ovf_d = reg_named "rec_ovf_q" 1 in
  let started, started_d = reg_named "rec_started" 1 in
  let prev_m, prev_m_d = reg_named "rec_prev_m" 13 in
  let hist2, hist2_d =
    let sp =
      if is Hist_not_cleared
      then Rst.spec ~style:Rst.Style.Async_only ~clock:i.clock ~rst_sync_n:i.rst_sync_n ()
      else spec
    in
    reg_named ~sp "rec_hist2" 13
  in
  let ivl, ivl_d = reg_named "rec_ivl" 16 in
  let p_sched_d = wire 3 in
  let p_sched = Rst.reg_init scope spec ~name:"rec_p_sched" ~init:4 p_sched_d in
  let arm_cnt, arm_cnt_d = reg_named "rec_arm_cnt" 3 in
  let close_left, close_left_d = reg_named "rec_close_left" 3 in
  let q, q_d = reg_named "rec_q" 4 in
  let ffq = List.init queue_entries ~f:(fun k -> reg_named (Printf.sprintf "rec_ffq_%d" k) 16) in
  let e = Array.of_list (List.map ffq ~f:fst) in
  let wp, wp_d = reg_named "rec_wp" d in
  let rp, rp_d = reg_named "rec_rp" d in
  let count, count_d = reg_named "rec_count" (d + 1) in
  let wcnt, wcnt_d = reg_named "rec_wcnt_q" (d + 1) in
  let nwv, nwv_d = reg_named "rec_nwv" 1 in
  let misr, misr_d = reg_named "rec_misr" 32 in
  (* derived (20.4) *)
  let st0 = bit state 0 in
  let recording = ~:(bit state 1) in
  let boot = st0 in
  let stream = ~:st0 in
  let origin_r = recording &: ~:started in
  let origin_b = i.arm in
  let origin = origin_r |: origin_b in
  let bun = origin_b |: (recording &: ~:(i.recclose)) in
  (* the pin record (L569-598), with the pair held in c (L615-616) *)
  let delta = i.m ^: prev_m in
  let delta_nz = delta <>:. 0 in
  let one_hot = delta_nz &: ((delta &: (delta -:. 1)) ==:. 0) in
  let index =
    concat_msb
      (List.rev
         (List.init 4 ~f:(fun b ->
            any (List.filter_map (List.init 13 ~f:Fn.id) ~f:(fun j ->
              if j land (1 lsl b) <> 0 then Some (bit delta j) else None)))))
  in
  let ivl_short =
    let le2047 = select ivl 15 11 ==:. 0 in
    if is Short_at_2048 then le2047 |: (ivl ==:. 2048) else le2047
  in
  let pair_src = if is Pair_new then mux2 i.reccfg i.reccfg_pair i.pair_cfg else i.pair_cfg in
  let onehot16 v = Mux_tree.mux v (List.init 16 ~f:(fun k -> of_int ~width:16 (1 lsl k))) in
  let pair_bits = onehot16 (select pair_src 4 1) |: onehot16 (select pair_src 8 5) in
  let pin_present = ~:origin &: delta_nz in
  let short1 = one_hot &: ivl_short in
  let short2 = ~:short1 &: bit pair_src 0 &: (uresize delta 16 ==: pair_bits) &: ivl_short in
  let is_short = short1 |: short2 in
  let long = pin_present &: ~:is_short in
  let p0 =
    mux2
      is_short
      (concat_msb [ gnd; mux2 short1 index (of_int ~width:4 13); select ivl 10 0 ])
      (concat_msb [ of_int ~width:3 4; i.m ])
  in
  let pin = [| gate pin_present p0; gate long ivl |] in
  let np = concat_msb [ long; pin_present &: is_short ] in
  (* the host record (L613-632), none in an origin cycle (L526) *)
  let set_of x = mux2 (bit x 0) (concat_msb [ vdd; gnd; select x 4 1; select x 8 5 ]) (zero 10) in
  let set_new = set_of i.reccfg_pair
  and set_held = set_of i.pair_cfg in
  let pair_rec = i.reccfg &: (if is Pair_always then vdd else set_new <>: set_held) in
  let host_present = ~:origin &: (i.op_valid |: i.mark |: pair_rec) in
  let host_pair = ~:(i.op_valid) &: ~:(i.mark) in
  let j = if is Host_ivl then ivl else gate ~:pin_present ivl in
  let h0 =
    mux2
      i.op_valid
      (concat_msb [ of_int ~width:3 5; i.op_type; i.op_addr ])
      (mux2 i.mark (w16 0xE800) (w16 0xF400 |: uresize set_new 16))
  in
  let h1 = mux2 i.op_valid i.op_data (mux2 i.mark i.mark_tag j) in
  let host = [| gate host_present h0; gate host_present h1; gate (host_present &: ~:host_pair) j |] in
  let nh = concat_msb [ host_present; host_present &: ~:host_pair ] in
  (* the MISR (L800-830) *)
  let qlo =
    concat_msb
      (List.rev
         (List.init 7 ~f:(fun k ->
            let sel = select i.osel_uo ((5 * k) + 4) (5 * k) in
            let top = select i.osel_uo ((5 * k) + 4) ((5 * k) + 2) in
            let tr16_19 =
              if is Fold_no_19
              then (top ==:. 4) &: (select i.osel_uo ((5 * k) + 1) (5 * k) <>:. 3)
              else top ==:. 4
            in
            bit i.uo_out_lo k &: ~:((sel ==:. 15) |: tr16_19))))
  in
  let u = concat_msb [ select i.pc 8 0; i.uio_oe; i.uio_out; qlo ] ^: uresize (select i.pc 23 9) 32 in
  let x = if is Boot_misr_kept then misr else gate ~:(i.arm) misr in
  let m_next = concat_msb [ select x 30 0; gnd ] ^: gate (msb x) (of_int ~width:32 misr_poly) ^: u in
  let snap = if is Snapshot_mc then misr else m_next in
  (* the scheduled checkpoint (L637-647, L752-781) *)
  let p_next = mux2 boot i.p_boot i.p_stream in
  let p_this = if is P_immediate then p_next else p_sched in
  let mask7 = Mux_tree.mux p_this (List.init 8 ~f:(fun k -> of_int ~width:7 ((1 lsl k) - 1))) in
  let on_grid = (select i.cnt 7 0 ==:. 0) &: ((select i.cnt 14 8 &: mask7) ==:. 0) in
  let arm_win = (arm_cnt >=:. 1) &: (arm_cnt <=:. (if is Window_b3 then 3 else 4)) in
  let sched = on_grid &: ~:(origin |: arm_win) in
  let seq = Mux_tree.mux p_this (List.init 8 ~f:(fun k -> select i.cnt (k + 13) (k + 8))) in
  let cp =
    [| gate sched (concat_msb [ of_int ~width:3 6; gnd; p_this; p_next; seq ])
     ; gate sched (select snap 31 16)
     ; gate sched (select snap 15 0)
    |]
  in
  let nc = concat_msb [ sched; sched ] in
  (* the bundle (L509-526): origin words, else pin, host, checkpoint, laid into 9 slots *)
  let n3 x = uresize x 3 in
  let off_h, off_c = if is Cp_first then (n3 np +: n3 nc, n3 np) else (n3 np, n3 np +: n3 nh) in
  let place piece off k =
    any
      (List.init (Array.length piece) ~f:(fun t ->
         let at = k - t in
         if at >= 0 && at <= 5 then gate (off ==:. at) piece.(t) else zero 16))
  in
  let lm v = concat_msb [ of_int ~width:3 4; v ] in
  let arm_words =
    [| w16 0xE400 |: uresize set_held 16
     ; select i.cnt 31 16
     ; select i.cnt 15 0
     ; lm hist2
     ; zero 16
     ; lm prev_m
     ; zero 16
     ; lm i.m
     ; zero 16
    |]
  in
  let reset_words = [| w16 0xE001; w16 (design_id lsr 16); w16 (design_id land 0xFFFF); lm i.m; zero 16 |] in
  let origin_r_only = origin_r &: ~:origin_b in
  let bundle =
    Array.init 9 ~f:(fun k ->
      any
        [ gate origin_b arm_words.(k)
        ; (if k < 5 then gate origin_r_only reset_words.(k) else zero 16)
        ; (if k < 2 then pin.(k) else zero 16)
        ; place host off_h k
        ; place cp off_c k
        ])
  in
  let n =
    mux2
      origin_b
      (of_int ~width:4 9)
      (mux2 origin_r_only (of_int ~width:4 5) (uresize np 4 +: uresize nh 4 +: uresize nc 4))
  in
  (* acceptance (L1098-1110) *)
  let full = mux2 stream (count ==:. s) (wcnt ==:. s) in
  let q_nz = q <>:. 0 in
  let read0 = stream &: i.may_consume &: ~:nwv &: (count <>:. 0) in
  let read, h =
    if is Write_first
    then (
      let h = q_nz &: ~:full in
      read0 &: ~:h, h)
    else (read0, q_nz &: ~:full &: ~:read0)
  in
  let ow = d + 2 in
  let o = uresize q ow +: uresize (mux2 stream count wcnt) ow in
  let reserve = if is Reserve_6 then 6 else 7 in
  let cap_ok =
    o +: uresize n ow
    <=: mux2 stream (of_int ~width:ow (12 + s - reserve)) (of_int ~width:ow (s - reserve)) +: uresize read ow
  in
  let fifo_ok = uresize n 5 +: uresize q 5 <=: of_int ~width:5 12 +: (if is Accept_no_h then zero 5 else uresize h 5) in
  let n_nz = n <>:. 0 in
  let accept = ~:n_nz |: origin |: (fifo_ok &: cap_ok) in
  let offered = if is Recclose_offers then origin_b |: recording else bun in
  let overflow = offered &: ~:origin &: n_nz &: ~:accept in
  let end_ = (recording &: i.recclose) |: overflow in
  let wbun = bun &: n_nz &: ~:overflow in
  (* the closing sequence (L908-920, RD-109), laid at the end of 7 slots: pos = 7 - left *)
  let kind = mux2 end_ overflow ovf in
  let left = mux2 end_ (mux2 overflow (of_int ~width:3 7) (of_int ~width:3 5)) close_left in
  let free = of_int ~width:4 12 -: q in
  let free = if is Close_counts_pop then free +: uresize h 4 else free in
  let wclose = mux2 (uresize left 4 <=: free) left (sel_bottom free 3) in
  let cw =
    [| w16 0xEC00
     ; ivl
     ; w16 0xD000
     ; select misr 31 16
     ; select misr 15 0
     ; w16 0xF000 |: uresize kind 16
     ; gate ~:kind ivl
    |]
  in
  let pos = ~:left in
  let src =
    Array.init 9 ~f:(fun k ->
      let cl =
        if k <= 6
        then Mux_tree.mux pos (List.init 8 ~f:(fun p -> if p + k <= 6 then cw.(p + k) else zero 16))
        else zero 16
      in
      mux2 wbun bundle.(k) cl)
  in
  let nw = mux2 wbun n (uresize wclose 4) in
  (* the FF queue (L1084-1088): pop the head under h, write nw words at base = q - h *)
  let base = q -: uresize h 4 in
  let base_is = Array.init queue_entries ~f:(fun v -> base ==:. v) in
  let nw_gt = Array.init 9 ~f:(fun k -> nw >:. k) in
  List.iteri ffq ~f:(fun jj (_, dw) ->
    let kept = if jj + 1 < queue_entries then mux2 h e.(jj + 1) e.(jj) else gate ~:h e.(jj) in
    let terms = List.init (Int.min jj 8 + 1) ~f:(fun k -> base_is.(jj - k) &: nw_gt.(k), src.(k)) in
    let hit = any (List.map terms ~f:fst) in
    let word = any (List.map terms ~f:(fun (c, w) -> gate c w)) in
    dw <== mux2 hit word kept);
  q_d <== base +: nw;
  close_left_d <== left -: wclose;
  (* the record-macro port (L1144-1167) *)
  let rdb = i.rdb_req &: ~:h &: ~:read in
  let named nm x =
    let w = wire (width x) in
    w <== x;
    w -- nm
  in
  let men = named "rec_men" i.rst_sync_n in
  let wen = named "rec_wen" (h &: i.rst_sync_n) in
  let ren_any = read |: rdb in
  let ren_any = if is Ren_on_write then ren_any |: h else ren_any in
  let ren = named "rec_ren" (ren_any &: i.rst_sync_n) in
  let waddr = mux2 stream wp (sel_bottom wcnt d) in
  let rdb_a = if d = 9 then i.rdb_addr else sel_bottom i.rdb_addr d in
  let addr = named "rec_addr" (mux2 read rp (mux2 rdb rdb_a waddr)) in
  let din = named "rec_din" e.(0) in
  let dout =
    match d with
    | 9 ->
      (Sram.Rec_512.create
         storage
         ~instance:sram_instance
         scope
         { Sram.Rec_512.I.clock = i.clock; men; wen; ren; addr; din })
        .dout
    | 8 ->
      (Sram.Prog.create storage ~instance:sram_instance scope { Sram.Prog.I.clock = i.clock; men; wen; ren; addr; din })
        .dout
    | n -> raise_s [%message "Recorder: record depth log2 not 8 or 9" (n : int)]
  in
  let take = stream &: i.may_consume &: nwv &: i.ser_ready in
  let hs = h &: stream
  and hb = h &: boot in
  count_d <== count +: uresize hs (d + 1) -: uresize read (d + 1);
  wp_d <== wp +: uresize hs d;
  rp_d <== rp +: uresize read d;
  (let next = wcnt +: uresize hb (d + 1) in
   wcnt_d <== (if is Boot_addr_kept then next else gate ~:(i.arm) next));
  nwv_d <== mux2 read vdd (nwv &: ~:take);
  (* the other registers at edge c+1 (20.4) *)
  state_d <== mux2 i.arm (of_int ~width:2 1) (mux2 end_ (concat_msb [ vdd; st0 ]) state);
  ovf_d <== (~:(i.arm) &: (overflow |: ovf));
  ivl_d <== mux2 (i.arm |: wbun) (of_int ~width:16 1) (mux2 (recording &: ~:end_) (ivl +:. 1) ivl);
  misr_d <== mux2 (i.arm |: (recording &: ~:end_)) m_next misr;
  p_sched_d <== mux2 i.arm i.p_boot (mux2 (sched &: wbun) p_next p_sched);
  arm_cnt_d <== mux2 i.arm (of_int ~width:3 1) (mux2 ((arm_cnt >=:. 1) &: (arm_cnt <=:. 4)) (arm_cnt +:. 1) arm_cnt);
  started_d <== vdd;
  prev_m_d <== i.m;
  hist2_d <== prev_m;
  (* status outputs (L1093-1097), from the values held in c *)
  let cl0 = close_left ==:. 0
  and q0 = q ==:. 0 in
  let nwv_ok = if is Chain_empty_no_nwv then vdd else ~:nwv in
  let chain_empty =
    mux2 stream (cl0 &: q0 &: (count ==:. 0) &: nwv_ok &: i.ser_idle) ((state ==:. 3) &: cl0 &: q0)
  in
  let rec_state =
    if is State_at_drain then mux2 (close_left <>:. 0) (concat_msb [ gnd; st0 ]) state else state
  in
  { O.rec_state; rec_ovf = ovf; chain_empty; rec_wcnt = uresize wcnt 10; rec_dout = dout; take }
;;

let hierarchical ?variant ?params ?design_id storage scope i =
  let module H = Hierarchy.In_scope (I) (O) in
  H.hierarchical ~scope ~name ~instance (create ?variant ?params ?design_id storage) i
;;

let circuit ?variant ?params ?design_id ?(storage = Sram.Impl.Standin Sram.Standin_variant.Good) () =
  let module C = Circuit.With_interface (I) (O) in
  C.create_exn ~name (create ?variant ?params ?design_id storage (Scope.create ~flatten_design:true ()))
;;
