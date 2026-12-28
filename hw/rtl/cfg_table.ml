(* The per-core configuration table (W4-D step D2; hw/README.md section 15.9.1; isa.md at tag s13-w4a,
   §2.15.1-2.15.3 L1190-1276, §4.16 L3316-3345, RD-82, RD-41).

   One R+C register per stored address, named core<n>_cfg_0x<aa> (tools/lockstep/MAPPING.md), holding the
   logical value of that address in its 16-bit layout restricted to the stored bits of RD-82 (bits outside the
   mask are not stored, writes ignore them, they read 0). The register is as wide as the mask's highest bit + 1;
   for NCO_CTL (mask 0x00F1) bits 3:1 are flip-flops with D = 0 that synthesis removes. WRAP (0x10, reset
   0xFF00: WRAP_END = PROG_DEPTH - 1) is stored complemented (Rst.reg_init): flip-flop core<n>_cfg_0x10_cpl,
   logical value core<n>_cfg_0x10. SHADOW_A, SHADOW_EL (0x18, 0x19) exist only on a core with a shadow unit
   (SHD_PRESENT[n]); FOLLOW_EN (0x06 bit 1) is stored only on a core with FOLLOW (FOLLOW_RTL and SHD_PRESENT[n]).

   Writers, first row wins: a host write-config OP for this core (wcfg, wcfg_addr, wcfg_data; accepted by the
   OP decode of W4-G, which also makes the rejections: unused address, a shadow address on a core without a
   shadow unit, INSEL 13-15, VPIN_OD), then a CFGW retiring in this cycle and not killed by the per-core RESET
   OP (cfg[a] <- g ? Y : X; its address is firmware-writable, otherwise the word trapped and did not retire),
   else hold. The per-core RESET OP keeps the configuration. Strobes: tcfg_wr (any write to T_CFG 0x01: the
   timer clears PS at the next edge), nco_restart (any write to 0x02 or 0x03: W4-E restarts the NCO).

   [Variant] values other than [Good] are for test/rtl/test_core_unit.ml only: [Stub] gives the D1 tie values
   (the state before this step), [Nco_ctl_follow_bit] stores FOLLOW_EN on a core without FOLLOW, [Cfgw_beats_host]
   lets a same-address CFGW win over the host. W4-E step E1 adds the restart defects of hw/README.md 15.11.3 for
   test/rtl/test_core_units.ml (group nco): [Restart_low_only] (only 0x02 restarts), [Restart_host_only] (CFGW does
   not restart), [Restart_on_change] (a write restarts only if it changes the value; isa §7.6: no change detection). *)

open! Base
open Hardcaml
open Signal
module E = Protoemu_isa.Encoding
module G = E.Gates (Signal)

module Variant = struct
  type t =
    | Good
    | Stub
    | Nco_ctl_follow_bit
    | Cfgw_beats_host
    | Restart_low_only
    | Restart_host_only
    | Restart_on_change
  [@@deriving sexp_of]
end

module I = struct
  type 'a t =
    { clock : 'a
    ; rst_sync_n : 'a
    ; op_reset : 'a
    ; wcfg : 'a (* accepted write-config OP for this core *)
    ; wcfg_addr : 'a [@bits 6]
    ; wcfg_data : 'a [@bits 16]
    ; retire : 'a (* CFGW: the core's retire, DOUT and source registers *)
    ; dout : 'a [@bits 16]
    ; x : 'a [@bits 16]
    ; y : 'a [@bits 16]
    }
  [@@deriving hardcaml]
end

(* fields the core, the FIFOs, the timer and the divergence outlet read, the two write strobes, and the logical value
   of every address at its stored width (W7-R4, hw/README.md 26.2; rule 15.7): the bits [w-1:0] with w = msb(stored
   mask) + 1 ([field_width]); the bits above w are not stored and read 0 (isa L1211-1212, RD-82), so no padded 16-bit
   word is formed (until W7-R3 the boundary sink read the padding). 0 of that width where nothing is stored. *)
module O = struct
  type 'a t =
    { ws : 'a [@bits 8]
    ; we : 'a [@bits 8]
    ; osr_thr : 'a [@bits 4]
    ; vp_a : 'a [@bits 2]
    ; vp_b : 'a [@bits 2]
    ; isr_thr : 'a [@bits 4]
    ; nostall : 'a
    ; k_t : 'a [@bits 4]
    ; t_src : 'a
    ; halt_on_div : 'a
    ; tcfg_wr : 'a
    ; nco_restart : 'a
    ; shift_ctl : 'a [@bits 14] (* 0x00 *)
    ; t_cfg : 'a [@bits 5] (* 0x01 *)
    ; nco_per_l : 'a [@bits 16] (* 0x02 *)
    ; nco_per_h : 'a [@bits 8] (* 0x03 *)
    ; nco_h_l : 'a [@bits 16] (* 0x04 *)
    ; nco_h_h : 'a [@bits 8] (* 0x05 *)
    ; nco_ctl : 'a [@bits 8] (* 0x06; bits 3:1 (3:2 with FOLLOW) are 0 in every cycle *)
    ; be_ctl : 'a [@bits 5] (* 0x08 *)
    ; crc_poly : 'a [@bits 16] (* 0x09 *)
    ; crc_init : 'a [@bits 16] (* 0x0A *)
    ; crc_xorout : 'a [@bits 16] (* 0x0B *)
    ; crc_resid : 'a [@bits 16] (* 0x0C *)
    ; be_fmt : 'a [@bits 10] (* 0x0D *)
    ; pkt_ctl : 'a [@bits 1] (* 0x0E *)
    ; wrap : 'a [@bits 16] (* 0x10 *)
    ; vpin_in : 'a [@bits 16] (* 0x11 *)
    ; vpin_od : 'a [@bits 4] (* 0x12 *)
    ; be_pins : 'a [@bits 6] (* 0x13 *)
    ; pkt_cfg : 'a [@bits 6] (* 0x14 *)
    ; core_opt : 'a [@bits 1] (* 0x15 *)
    ; shadow_a : 'a [@bits 5] (* 0x18 *)
    ; shadow_el : 'a [@bits 16] (* 0x19 *)
    }
  [@@deriving hardcaml]
end

let has_shadow (p : Params.t) ~index = (p.shd_present lsr index) land 1 = 1
let has_follow (p : Params.t) ~index = p.follow_rtl && has_shadow p ~index

(* The stored bits of address [addr] of core [index] (RD-82), None where the address stores nothing (unused, or a
   shadow address on a core without a shadow unit: the host write is rejected, W4-G). *)
let stored_mask (p : Params.t) ~index addr =
  match addr with
  | 0x00 -> Some 0x3FFF
  | 0x01 -> Some 0x001F
  | 0x02 -> Some 0xFFFF
  | 0x03 -> Some 0x00FF
  | 0x04 -> Some 0xFFFF
  | 0x05 -> Some 0x00FF
  | 0x06 -> Some (if has_follow p ~index then 0x00F3 else 0x00F1)
  | 0x08 -> Some 0x001F
  | 0x09 | 0x0A | 0x0B | 0x0C -> Some 0xFFFF
  | 0x0D -> Some 0x03FF
  | 0x0E -> Some 0x0001
  | 0x10 -> Some 0xFFFF
  | 0x11 -> Some 0xFFFF
  | 0x12 -> Some 0x000F
  | 0x13 -> Some 0x003F
  | 0x14 -> Some 0x003F
  | 0x15 -> Some 0x0001
  | 0x18 -> if has_shadow p ~index then Some 0x001F else None
  | 0x19 -> if has_shadow p ~index then Some 0xFFFF else None
  | _ -> None
;;

(* firmware-writable addresses (isa §2.15.3 L1270-1271, §4.16 L3328-3334) *)
let fw_writable addr = (addr >= 0x00 && addr <= 0x06) || (addr >= 0x08 && addr <= 0x0E)

(* logical reset value (isa §2.17, RD-83): WRAP_END = PROG_DEPTH - 1, everything else 0 *)
let reset_value addr = if addr = 0x10 then (Params.prog_depth - 1) lsl 8 else 0

(* the index of the highest set bit of a non-zero mask *)
let msb_index m =
  let rec go k = if m lsr (k + 1) = 0 then k else go (k + 1) in
  go 0
;;

(* the width of address [addr]'s field in [O] (W7-R4): msb(mask) + 1 of its widest stored mask (0x06: 0x00F3, 0x18:
   0x001F on a core with a shadow unit; the other masks do not depend on the core) *)
let field_width addr =
  let full = { Params.w4_w5 with follow_rtl = true; shd_present = 0b111 } in
  match stored_mask full ~index:0 addr with
  | Some m -> msb_index m + 1
  | None -> raise_s [%message "Cfg_table.field_width: no stored address" (addr : int)]
;;

let create ?(variant = Variant.Good) ?(params = Params.w4_w5) ~index scope (i : Signal.t I.t) : Signal.t O.t =
  let is v = Poly.equal variant v in
  let ( -- ) = Scope.naming scope in
  let nm s = Printf.sprintf "core%d_%s" index s in
  let spec = Rst.spec ~clock:i.clock ~rst_sync_n:i.rst_sync_n () in
  let cfgw_row = E.row ~tw:Params.tw "CFGW" in
  let cfgw = i.retire &: ~:(i.op_reset) &: G.fixed cfgw_row i.dout in
  let cfgw_a = G.field cfgw_row 'a' i.dout in
  let fw_data = mux2 (G.field cfgw_row 'g' i.dout) i.y i.x in
  let host_at a = i.wcfg &: (i.wcfg_addr ==:. a) in
  let fw_at a = cfgw &: (cfgw_a ==:. a) in
  (* the logical value of address a at its stored width (field_width a, the register's width; the bits above it read
     0 and are not formed: rule 15.7, hw/README.md 26.2); zero of that width where nothing is stored *)
  let value a =
    match stored_mask params ~index a with
    | _ when is Variant.Stub -> of_int ~width:(field_width a) (reset_value a)
    | None -> zero (field_width a)
    | Some mask ->
      let mask = if is Variant.Nco_ctl_follow_bit && a = 0x06 then mask lor 0x2 else mask in
      let w = msb_index mask + 1 in
      if w <> field_width a
      then raise_s [%message "Cfg_table: register width differs from field_width" (a : int) (w : int)];
      let cur = wire w in
      let host = host_at a, sel_bottom i.wcfg_data w in
      let rows =
        if fw_writable a
        then (
          let fw = fw_at a, sel_bottom fw_data w in
          if is Variant.Cfgw_beats_host then [ fw; host ] else [ host; fw ])
        else [ host ]
      in
      let picked = List.fold_right rows ~init:cur ~f:(fun (c, v) acc -> mux2 c v acc) in
      let next = if mask = (1 lsl w) - 1 then picked else picked &: of_int ~width:w mask in
      let name = nm (Printf.sprintf "cfg_0x%02x" a) in
      let q =
        Rst.reg_init scope spec ~name ~init:(reset_value a land ((1 lsl w) - 1)) next
      in
      cur <== q;
      q
  in
  let shift_ctl = value 0x00
  and t_cfg = value 0x01
  and wrap = value 0x10
  and be_pins = value 0x13
  and core_opt = value 0x15 in
  let nco_per_l = value 0x02 in
  let nco_per_h = value 0x03 in
  let wr_any a = if is Variant.Stub then gnd else host_at a |: (if fw_writable a then fw_at a else gnd) in
  let named s e =
    let w = Signal.wire (width e) -- nm s in
    w <== e;
    w
  in
  (* planted [Restart_on_change] only: a write to a (logical value cur) that changes its value; the good circuit
     never calls it *)
  let changed a cur =
    let w = msb_index (Option.value_exn (stored_mask params ~index a)) + 1 in
    let data = sel_bottom (mux2 (host_at a) i.wcfg_data fw_data) w in
    wr_any a &: (data <>: sel_bottom cur w)
  in
  { O.ws = sel_bottom wrap 8
  ; we = select wrap 15 8
  ; osr_thr = select shift_ctl 3 0
  ; isr_thr = select shift_ctl 7 4
  ; nostall = bit shift_ctl 12
  ; k_t = select t_cfg 3 0
  ; t_src = bit t_cfg 4
  ; vp_a = select be_pins 1 0
  ; vp_b = select be_pins 3 2
  ; halt_on_div = bit core_opt 0
  ; tcfg_wr = named "tcfg_wr" (wr_any 0x01)
  ; nco_restart =
      named
        "nco_restart"
        (if is Variant.Restart_low_only
         then wr_any 0x02
         else if is Variant.Restart_host_only
         then host_at 0x02 |: host_at 0x03
         else if is Variant.Restart_on_change
         then changed 0x02 nco_per_l |: changed 0x03 nco_per_h
         else wr_any 0x02 |: wr_any 0x03)
  ; shift_ctl
  ; t_cfg
  ; nco_per_l
  ; nco_per_h
  ; nco_h_l = value 0x04
  ; nco_h_h = value 0x05
  ; nco_ctl = value 0x06
  ; be_ctl = value 0x08
  ; crc_poly = value 0x09
  ; crc_init = value 0x0A
  ; crc_xorout = value 0x0B
  ; crc_resid = value 0x0C
  ; be_fmt = value 0x0D
  ; pkt_ctl = value 0x0E
  ; wrap
  ; vpin_in = value 0x11
  ; vpin_od = value 0x12
  ; be_pins
  ; pkt_cfg = value 0x14
  ; core_opt
  ; shadow_a = value 0x18
  ; shadow_el = value 0x19
  }
;;
