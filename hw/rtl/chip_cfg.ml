(* The chip configuration table and the write-config judge (W4-G step G1; hw/README.md sections 16.2.1, 16.2.2;
   isa.md at tag s13-w4a §2.15.1, §2.15.3, §2.15.4, §9.5, §9.7, §9.10, A.7; rd RD-36, RD-41, RD-83).

   Table: R+C registers chip_osel_uo_<k> (5 bits, k = 0..6) and chip_osel_uio_<j> (4 bits, j = 0..7), reset 0
   (const 0), and LISTEN_EN, reset 1, stored complemented (Rst.reg_init: flip-flop chip_listen_en_cpl, logical value
   chip_listen_en). The only writer is an accepted host write-config OP to the chip unit (wr, a, data; the OP decode of
   W4-G step G2 asserts wr only for an accepted write): a = 0x00 loads uo_out[0..2] from data[4:0], [9:5], [14:10],
   0x01 uo_out[3..5], 0x02 uo_out[6] from data[4:0], 0x03 uio[0..3] from data[4j+3:4j], 0x04 uio[4..7], 0x05 LISTEN_EN
   from data[0]; effect from the next cycle; reserved bits are not stored; any other address stores nothing. Each
   register is d = write ? new : q, without a register enable.

   Judge [reject]: 1 iff a write-config OP {unit, a, data} is rejected by a rule of the configuration maps, given the
   held uo_out selects and the held VPIN_OD bits of the three cores (the table of section 16.2.2). The A.8 row-5 check
   (addr[7:6] <> 0) and the scrub gate are the OP decode's.

   [Variant] values other than [Good] are planted defects for test/rtl/test_boundary.ml only (section 16.7). *)

open! Base
open Hardcaml
open Signal

module Variant = struct
  type t =
    | Good
    | Listen_en_reset0 (* LISTEN_EN stored directly with reset 0 *)
    | Uio_b_to_a (* a write to 0x04 loads uio[0..3]; uio[4..7] are never written *)
    | Od_rule_new_only (* VPIN_OD rejected only when the bit changes from 0 to 1 *)
    | Uo_od_ignored (* no rejection of an OSEL_UO write that selects an open-drain vpin *)
    | Uo_c_checks_high (* OSEL_UO_C also judges data[9:5] as a select *)
    | Insel_15_only (* VPIN_IN rejected only for code 15 *)
    | Chip_addr_6_ok (* chip address 0x06 accepted *)
  [@@deriving sexp_of]

  let planted =
    [ "listen_en_reset0", Listen_en_reset0
    ; "uio_b_to_a", Uio_b_to_a
    ; "od_rule_new_only", Od_rule_new_only
    ; "uo_od_ignored", Uo_od_ignored
    ; "uo_c_checks_high", Uo_c_checks_high
    ; "insel_15_only", Insel_15_only
    ; "chip_addr_6_ok", Chip_addr_6_ok
    ]
  ;;
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; wr : 'a (* an accepted write-config OP to the chip unit *)
    ; a : 'a [@bits 6]
    ; data : 'a [@bits 16]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { osel_uo : 'a [@bits 35] (* uo_out[k]'s select in [5k+4:5k] *)
    ; osel_uio : 'a [@bits 32] (* uio[j]'s select in [4j+3:4j] *)
    ; listen_en : 'a
    }
  [@@deriving hardcaml]
end

let n_uo = 7
let n_uio = 8

let create ?(variant = Variant.Good) scope (i : Signal.t I.t) : Signal.t O.t =
  let ( -- ) = Scope.naming scope in
  let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
  let at addr = i.wr &: (i.a ==:. addr) in
  let field ~lo ~w = select i.data (lo + w - 1) lo in
  let held ~name ~we ~d =
    let q = wire (width d) in
    q <== (reg spec (mux2 we d q) -- name);
    q
  in
  let uo =
    List.init n_uo ~f:(fun k ->
      held
        ~name:(Printf.sprintf "chip_osel_uo_%d" k)
        ~we:(at (k / 3))
        ~d:(field ~lo:(5 * (k % 3)) ~w:5))
  in
  let uio =
    List.init n_uio ~f:(fun j ->
      let we =
        match variant with
        | Variant.Uio_b_to_a -> if j < 4 then at 3 |: at 4 else gnd
        | _ -> at (3 + (j / 4))
      in
      held ~name:(Printf.sprintf "chip_osel_uio_%d" j) ~we ~d:(field ~lo:(4 * (j % 4)) ~w:4))
  in
  let listen_en = wire 1 in
  let d = mux2 (at 5) (bit i.data 0) listen_en in
  (match variant with
   | Variant.Listen_en_reset0 -> listen_en <== (reg spec d -- "chip_listen_en_cpl")
   | _ -> listen_en <== Rst.reg_init scope spec ~name:"chip_listen_en" ~init:1 d);
  { O.osel_uo = concat_lsb uo; osel_uio = concat_lsb uio; listen_en }
;;

(* the per-core addresses that store something (isa §2.15.3), as Cfg_table.stored_mask *)
let core_used (p : Params.t) ~index a = Option.is_some (Cfg_table.stored_mask p ~index a)

let reject ?(variant = Variant.Good) (p : Params.t) ~unit ~a ~data ~osel_uo ~vpin_od =
  if width unit <> 2 || width a <> 6 || width data <> 16 || width osel_uo <> 35 || width vpin_od <> 12
  then Stdlib.invalid_arg "Chip_cfg.reject: port widths";
  let is v = a ==:. v in
  let any l = reduce ~f:( |: ) l in
  let f5 lo = select data (lo + 4) lo in
  let f4 lo = select data (lo + 3) lo in
  (* a 5-bit uo_out code: s = 1..12 selects vpin s-1 = 4n+i *)
  let od_of_code c =
    Mux_tree.mux c (List.init 32 ~f:(fun s -> if s >= 1 && s <= 12 then bit vpin_od (s - 1) else gnd))
  in
  let bad_uo c =
    match variant with
    | Variant.Uo_od_ignored -> c >=:. 20
    | _ -> c >=:. 20 |: od_of_code c
  in
  let chip =
    let uo_ab = any [ bad_uo (f5 0); bad_uo (f5 5); bad_uo (f5 10) ] in
    let uo_c =
      match variant with
      | Variant.Uo_c_checks_high -> bad_uo (f5 0) |: bad_uo (f5 5)
      | _ -> bad_uo (f5 0)
    in
    let uio = any (List.init 4 ~f:(fun j -> f4 (4 * j) ==:. 15)) in
    let unused =
      match variant with
      | Variant.Chip_addr_6_ok -> a >=:. 7
      | _ -> a >=:. 6
    in
    any [ (is 0 |: is 1) &: uo_ab; is 2 &: uo_c; (is 3 |: is 4) &: uio; unused ]
  in
  let uo_sel = List.init n_uo ~f:(fun k -> select osel_uo ((5 * k) + 4) (5 * k)) in
  let selected s = any (List.map uo_sel ~f:(fun c -> c ==:. s)) in
  let core n =
    let unused =
      ~:(any (List.filter_map (List.init 64 ~f:Fn.id) ~f:(fun x -> if core_used p ~index:n x then Some (is x) else None)))
    in
    let insel =
      any
        (List.init 4 ~f:(fun v ->
           match variant with
           | Variant.Insel_15_only -> f4 (4 * v) ==:. 15
           | _ -> f4 (4 * v) >=:. 13))
    in
    let od =
      any
        (List.init 4 ~f:(fun i ->
           let k = (4 * n) + i in
           let sets =
             match variant with
             | Variant.Od_rule_new_only -> bit data i &: ~:(bit vpin_od k)
             | _ -> bit data i
           in
           sets &: selected (k + 1)))
    in
    let pkt = if (p.pkt_hw lsr n) land 1 = 1 then gnd else bit data 5 in
    any [ unused; is 0x11 &: insel; is 0x12 &: od; is 0x13 &: pkt ]
  in
  Mux_tree.mux unit [ core 0; core 1; core 2; chip ]
;;

let circuit ?variant () =
  let scope = Scope.create ~flatten_design:true () in
  let i = I.map2 I.port_names I.port_widths ~f:Signal.input in
  let o = create ?variant scope i in
  Circuit.create_exn ~name:"chip_cfg_test" (O.to_list (O.map2 O.port_names o ~f:Signal.output))
;;

(* the judge alone, every argument an input port of the same name, output "reject" *)
let judge_circuit ?variant p =
  let inp n w = Signal.input n w in
  let r =
    reject
      ?variant
      p
      ~unit:(inp "unit" 2)
      ~a:(inp "a" 6)
      ~data:(inp "data" 16)
      ~osel_uo:(inp "osel_uo" 35)
      ~vpin_od:(inp "vpin_od" 12)
  in
  Circuit.create_exn ~name:"wcfg_judge_test" [ Signal.output "reject" r ]
;;
