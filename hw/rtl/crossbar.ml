(* The crossbar of the chip boundary (W4-G step G1; hw/README.md section 16.2.3; isa.md at tag s13-w4a §3.11.1 L1912ff
   readback, §3.12.3 edge history, §9.5 output crossbar, §9.6 pad equations, §9.7 open-drain, §9.8 LISTEN, §9.9 the
   readback-outside-the-cone obligation; rd RD-35, RD-40).

   Combinational pads from registers and m[4] only (no register between the crossbar and the pads):
     LISTEN = listen_en AND m[4]; for vpin code s = 1 + 4n + i: eoe = OD ? oe AND NOT out : oe,
     gate = NOT shadow[n] AND NOT LISTEN;
     uio[j]:    0 -> (oe 0, out 0); vpin OD 0 -> (eoe AND gate, out); vpin OD 1 -> (eoe AND gate, 0);
                13 -> (NOT LISTEN, ATTN); 14 -> (NOT LISTEN, TRIG_OUT); 15 -> (0, 0) (RD-35)
     uo_out[k]: 0 -> 0; vpin OD 0 -> out AND oe AND gate; vpin OD 1 -> 0; 13 -> ATTN; 14 -> TRIG_OUT;
                15..19 -> 0 (the TRACE/FRAME leg is outside the boundary); 20..31 -> 0 (RD-35)
     sd_j = uio_oe[j] AND NOT (s_j is a vpin with OD 1)   (wire chip_sd)
   Readback stages (R+C, reset 0, bit j = uio[j]): chip_rbv1 <- uio_out, chip_rbv2 <- chip_rbv1, chip_rbe1 <- sd,
   chip_rbe2 <- chip_rbe1; mask = chip_rbe2.
   VIS (wire chip_vis, 13 bits): VIS[i] = m[i] (i < 5), VIS[5+j] = rbe2[j] ? rbv2[j] : m[5+j];
   chip_vis_prev (13 bits, R+C, reset 0) <- VIS every cycle.
   Per core n, vpin v: vis[4n+v] = VIS[INSEL_v], vis_prev[4n+v] = VIS_PREV[INSEL_v], 0 for INSEL 13..15 (RD-35).
   m is V in step G1 (chip.ml passes the pins) and M from step G2 on; VIS is the same for both (RD-40).

   [Variant] values other than [Good] are planted defects for test/rtl/test_boundary.ml only (section 16.7). *)

open! Base
open Hardcaml
open Signal

module Variant = struct
  type t =
    | Good
    | Uo_od_passes (* no structural backstop: an open-drain vpin on uo_out shows out AND oe AND gate *)
    | Uio_no_mode_gate (* SHADOW does not gate uio_oe *)
    | Uio15_trig (* uio code 15 acts as TRIG_OUT *)
    | Sd_ignores_od (* sd = uio_oe: open-drain pads are masked too *)
    | Readback_one (* VIS reads rbv1/rbe1: one readback stage, lambda = 2 *)
    | Vis_prev_of_m (* VIS_PREV <- m instead of VIS *)
    | Insel_13_wraps (* INSEL 13..15 read VIS[12] *)
    | Vis_prev_current (* vis_prev reads VIS instead of VIS_PREV *)
    | Listen_low_active (* LISTEN = listen_en AND NOT m[4] *)
    | Listen_gates_instr (* LISTEN also zeroes ATTN and TRIG_OUT on uo_out *)
  [@@deriving sexp_of]

  let planted =
    [ "uo_od_passes", Uo_od_passes
    ; "uio_no_mode_gate", Uio_no_mode_gate
    ; "uio15_trig", Uio15_trig
    ; "sd_ignores_od", Sd_ignores_od
    ; "readback_one", Readback_one
    ; "vis_prev_of_m", Vis_prev_of_m
    ; "insel_13_wraps", Insel_13_wraps
    ; "vis_prev_current", Vis_prev_current
    ; "listen_low_active", Listen_low_active
    ; "listen_gates_instr", Listen_gates_instr
    ]
  ;;
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; m : 'a [@bits 13]
    ; listen_en : 'a
    ; osel_uo : 'a [@bits 35]
    ; osel_uio : 'a [@bits 32]
    ; vout : 'a [@bits 12] (* bit 4n+i: core n's vpin i out latch *)
    ; voe : 'a [@bits 12]
    ; od : 'a [@bits 12] (* bit 4n+i: core n's VPIN_OD[i] *)
    ; shadow : 'a [@bits 3] (* bit n: MODE[n] = SHADOW *)
    ; insel : 'a [@bits 48] (* [16n+15:16n]: core n's VPIN_IN *)
    ; attn : 'a
    ; trig_out : 'a
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { uo_out_lo : 'a [@bits 7]
    ; uio_out : 'a [@bits 8]
    ; uio_oe : 'a [@bits 8]
    ; mask : 'a [@bits 8]
    ; vis : 'a [@bits 12] (* bit 4n+v: core n's vis[v] *)
    ; vis_prev : 'a [@bits 12]
    ; listen : 'a
    ; vis_all : 'a [@bits 13] (* chip_vis, chip_vis_prev: the 13-bit VIS and VIS_PREV (W4-G step G2: the W6 hook) *)
    ; vis_prev_all : 'a [@bits 13]
    }
  [@@deriving hardcaml]
end

let n_uo = 7
let n_uio = 8
let n_vpins = 12

let create ?(variant = Variant.Good) scope (i : Signal.t I.t) : Signal.t O.t =
  let ( -- ) = Scope.naming scope in
  let is v = Poly.equal variant v in
  let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
  let listen =
    (if is Variant.Listen_low_active then i.listen_en &: ~:(bit i.m 4) else i.listen_en &: bit i.m 4) -- "chip_listen"
  in
  let nlisten = ~:listen in
  (* vpin k = 4n + i, code k + 1 *)
  let out k = bit i.vout k
  and oe k = bit i.voe k
  and od k = bit i.od k
  and drv k = ~:(bit i.shadow (k / 4)) in
  let eoe k = mux2 (od k) (oe k &: ~:(out k)) (oe k) in
  let gate k = drv k &: nlisten in
  let gate_uio k = if is Variant.Uio_no_mode_gate then nlisten else gate k in
  let vpin_items f = List.init n_vpins ~f in
  let uio_oe_items =
    (gnd :: vpin_items (fun k -> eoe k &: gate_uio k))
    @ [ nlisten; nlisten; (if is Variant.Uio15_trig then nlisten else gnd) ]
  in
  let uio_out_items =
    (gnd :: vpin_items (fun k -> out k &: ~:(od k)))
    @ [ i.attn; i.trig_out; (if is Variant.Uio15_trig then i.trig_out else gnd) ]
  in
  let uio_od_items = (gnd :: vpin_items od) @ [ gnd; gnd; gnd ] in
  let instr x = if is Variant.Listen_gates_instr then x &: nlisten else x in
  let uo_items =
    (gnd :: vpin_items (fun k ->
       let v = out k &: oe k &: gate k in
       if is Variant.Uo_od_passes then v else v &: ~:(od k)))
    @ [ instr i.attn; instr i.trig_out ]
    @ List.init 17 ~f:(fun _ -> gnd)
  in
  let uo_sel k = select i.osel_uo ((5 * k) + 4) (5 * k) in
  let uio_sel j = select i.osel_uio ((4 * j) + 3) (4 * j) in
  let uo_out_lo = concat_lsb (List.init n_uo ~f:(fun k -> Mux_tree.mux (uo_sel k) uo_items)) in
  let uio_oe = concat_lsb (List.init n_uio ~f:(fun j -> Mux_tree.mux (uio_sel j) uio_oe_items)) in
  let uio_out = concat_lsb (List.init n_uio ~f:(fun j -> Mux_tree.mux (uio_sel j) uio_out_items)) in
  let sd =
    (if is Variant.Sd_ignores_od
     then uio_oe
     else
       concat_lsb
         (List.init n_uio ~f:(fun j -> bit uio_oe j &: ~:(Mux_tree.mux (uio_sel j) uio_od_items))))
    -- "chip_sd"
  in
  let rbv1 = reg spec uio_out -- "chip_rbv1" in
  let rbv2 = reg spec rbv1 -- "chip_rbv2" in
  let rbe1 = reg spec sd -- "chip_rbe1" in
  let rbe2 = reg spec rbe1 -- "chip_rbe2" in
  let rbv, rbe = if is Variant.Readback_one then (rbv1, rbe1) else (rbv2, rbe2) in
  let vis =
    concat_lsb
      (bits_lsb (sel_bottom i.m 5)
       @ List.init n_uio ~f:(fun j -> mux2 (bit rbe j) (bit rbv j) (bit i.m (5 + j))))
    -- "chip_vis"
  in
  let vis_prev = reg spec (if is Variant.Vis_prev_of_m then i.m else vis) -- "chip_vis_prev" in
  let pick src code =
    let tail = if is Variant.Insel_13_wraps then List.init 3 ~f:(fun _ -> bit src 12) else [ gnd; gnd; gnd ] in
    Mux_tree.mux code (bits_lsb src @ tail)
  in
  let insel k =
    let n = k / 4
    and v = k % 4 in
    select i.insel ((16 * n) + (4 * v) + 3) ((16 * n) + (4 * v))
  in
  let vis_o = concat_lsb (List.init n_vpins ~f:(fun k -> pick vis (insel k))) in
  let vis_prev_o =
    concat_lsb
      (List.init n_vpins ~f:(fun k -> pick (if is Variant.Vis_prev_current then vis else vis_prev) (insel k)))
  in
  { O.uo_out_lo; uio_out; uio_oe; mask = rbe2; vis = vis_o; vis_prev = vis_prev_o; listen; vis_all = vis; vis_prev_all = vis_prev }
;;

let circuit ?variant () =
  let scope = Scope.create ~flatten_design:true () in
  let i = I.map2 I.port_names I.port_widths ~f:Signal.input in
  let o = create ?variant scope i in
  Circuit.create_exn ~name:"crossbar_test" (O.to_list (O.map2 O.port_names o ~f:Signal.output))
;;
