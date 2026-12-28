(* The signals of the shadow unit of one core (W6-B1; hw/README-shadow.md sections 2 and 3; isa.md at tag s13-w5a
   §8.1.3, §8.2.1, §8.2.2, §8.4, §8.6, §8.9.3, §8.11.3). Core_units.unit_ builds [To_shadow] from the unit's own
   signals on every core with a shadow unit (Cfg_table.has_shadow) and passes it to Shadow.create; the returned
   [From_shadow.pins] go through Core_units.Unit_o.shd to the boundary's divergence latch (hw/rtl/div_latch.ml). The
   fields marked B2 are driven since W6-B2 (LEARN, hw/README-shadow.md section 9), which also added [tick] and the
   From_shadow rows after [lrn_sample]. An input that no logic reads is not a port of a Hardcaml circuit. The ACCEPT hook stays Core_units.Hook
   (FOLLOW_RTL 0). *)

open! Base
open Hardcaml

(* unit -> shadow unit, per cycle c (bit v of a 4-bit field = vpin v) *)
module To_shadow = struct
  type 'a t =
    { processed : 'a (* core n running and no per-core RESET OP of core n in c (L7019-L7022) *)
    ; mode : 'a (* MODE as held in c, 1 = SHADOW *)
    ; check : 'a [@bits 4] (* CHECK = SHADOW_A[3:0] as held in c *)
    ; learn : 'a (* LEARN = SHADOW_A[4] as held (unread in W6-B1) *)
    ; e : 'a [@bits 8] (* E = SHADOW_EL[7:0] as held *)
    ; l : 'a [@bits 8] (* L = SHADOW_EL[15:8] as held *)
    ; od : 'a [@bits 4] (* VPIN_OD[3:0] as held *)
    ; vis : 'a [@bits 4] (* s(c) = VIS[INSEL[v]](c) *)
    ; vis_prev : 'a [@bits 4] (* s(c-1) = VIS_PREV[INSEL[v]](c) *)
    ; vout : 'a [@bits 4] (* the latches as held in c: md *)
    ; voe : 'a [@bits 4]
    ; vout_mn : 'a [@bits 4] (* the latches after c's instruction and engine writes, without the RESET row: mn *)
    ; voe_mn : 'a [@bits 4]
    ; init_anchor : 'a (* the INIT hold of core n ends in c through the peer edge *)
    ; init_v : 'a [@bits 2] (* INIT's vpin V as held *)
    ; mode_switch : 'a (* an accepted switch-MODE OP of core n in c (§8.2.2) *)
    ; mode_new : 'a (* its new MODE *)
    ; shadow_a_wr : 'a (* an accepted write-config OP of core n to SHADOW_A (0x18) in c (§8.2.1) *)
    ; check_new : 'a [@bits 4] (* its data[3:0] *)
    ; core_reset : 'a (* a per-core RESET OP of core n in c (§3.14.7) *)
    ; lrn_start : 'a [@bits 4] (* bit v: a learn slot with reference cycle c starts on v (Core.O.lrn_start) *)
    ; lrn_eng : 'a (* B2: c is the tick of an engine learn slot (on VP_A) *)
    ; vp_a : 'a [@bits 2] (* B2: VP_A = BE_PINS[1:0], as held *)
    ; pkt_mode : 'a (* B2: PKT_MODE = BE_PINS[5] (0 without packet hardware), DIFF = BE_PINS[4], TX_EN = BE_CTL[0] *)
    ; diff : 'a
    ; tx_en : 'a
    ; tick : 'a (* B2: a tick event of the core in c (Nco.O.tick): consumes the learn register *)
    }
  [@@deriving hardcaml]
end

(* shadow unit -> divergence latch: the core's pin events of cycle c (§8.9.3) *)
module Pin_events = struct
  type 'a t =
    { count : 'a [@bits 4] (* number of pin events in c, 0..12 (at most 3 per vpin) *)
    ; kind : 'a [@bits 2] (* the highest-priority one: 01 LATE, 10 EXTRA, 11 FW *)
    ; vpin : 'a [@bits 2]
    ; expected : 'a
    ; observed : 'a
    ; err : 'a [@bits 9] (* two's complement *)
    ; code : 'a [@bits 8] (* 0x00 or 0x41 *)
    }
  [@@deriving hardcaml]

  let none () = map port_widths ~f:Signal.zero
end

(* shadow unit -> unit, per cycle c (W6-B1 rows; W6-B2 adds its rows of hw/README-shadow.md section 3) *)
module From_shadow = struct
  type 'a t =
    { pins : 'a Pin_events.t [@rtlprefix "pins_"] (* to the divergence latch; all 0 in a non-processed cycle *)
    ; lrn_sample : 'a [@bits 4] (* bit v: step 1 LRN does LEARN_SAMPLE(v, s) in c: the learned write of out[v] *)
    ; lrn_mask : 'a [@bits 4] (* B2: bit v: an OUTB to v retiring in c is a learn OUTB (README-shadow 9.1) *)
    ; lrn_ins : 'a [@bits 4] (* B2: bit v: the sample of pin v in c is a direct-vpin LEARN insert at edge c+1 *)
    ; eng_learn : 'a (* B2: engine learn holds in c *)
    ; learn_lvl : 'a (* B2: the learn register (core<n>_learn_lvl, _valid) as held in c *)
    ; learn_valid : 'a
    }
  [@@deriving hardcaml]
end
