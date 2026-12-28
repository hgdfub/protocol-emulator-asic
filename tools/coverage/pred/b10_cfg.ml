(* Batch b10-cfg: the SIM bins of area CFG (W4-N role 己, batch 2, 2026-11-22; contract tools/coverage/pred/README.md
   P.3-P.5): CFG-001 to CFG-022, CFG-024 to CFG-029, CFG-036, CFG-037, CFG-041, CFG-042 (32 predicates). CFG-030 has no
   predicate: NEEDS-SIGNAL (the view cannot tell a random-OP run from a directed one; it needs the stimulus kind).
   CFG-023, 040 are EXCL and 031-035, 038, 039 VARIANT. Written from isa 2.15 (map, effect timing, host-writable
   registers), A.8 (OP bus, totality rows) and 6.2.3 / 6.13 (packet phases). A rejection is OP_REJ rising, 0 before
   and 1 after the step (Pv2.rej_rise; fix 3, review docs/plans/w4-n-pred2-review/review.md Y3: OP_REJ is sticky, so
   "1 after" alone also holds for an accepted OP after an earlier rejection); "accepted" is OP_REJ 0 before and after
   (Pv2.rej_none). *)
module P = Lockstep.Pred
module B = Lockstep.Conv.Builder
open Modelrun_model
open Pv
open Pv2

let core_lab u a = sp "c%d-0x%02X" u a
let hx a = sp "0x%02X" a
let unused_addrs = List.filter (fun a -> not (List.mem a core_addrs)) (List.init 64 (fun a -> a))
let cfg_unchanged v u = List.for_all (fun a -> ca v u (cfgn a) = cb v u (cfgn a)) core_addrs
let osel_unchanged v = List.for_all (fun k -> let n = sp "OSEL_UO.%d" k in av v n = bv v n) [ 0; 1; 2; 3; 4; 5; 6 ]
let uio_unchanged v = List.for_all (fun k -> let n = sp "OSEL_UIO.%d" k in av v n = bv v n) [ 0; 1; 2; 3; 4; 5; 6; 7 ]

(* CFG-001: one case per (core, address); SHADOW_A / SHADOW_EL only on core0 (on core1 and core2 they are rejected,
   CFG-012); accepted, an effect field set (data has a stored bit), the stored value after *)
let cfg001 () v =
  match wcfg v with
  | Some (u, a, d) when u <= 2 && List.mem a core_addrs && (u = 0 || (a <> 0x18 && a <> 0x19)) && rej_none v ->
    (match cfg_masks a, ca v u (cfgn a) with m :: _, Some y when d land m <> 0 && stored_ok a d y -> [ core_lab u a ] | _ -> [])
  | _ -> []

(* CFG-002: one case per unused address; rejected and the core's configuration unchanged *)
let cfg002 () v =
  match wcfg v with
  | Some (u, a, _) when u <= 2 && not (List.mem a core_addrs) && rej_rise v && cfg_unchanged v u -> [ hx a ]
  | _ -> []

(* the effect of an accepted chip write (isa 2.15.4) in the export after the step *)
let chip_eff v a d =
  match a with
  | 0 | 1 -> List.for_all (fun j -> av v (sp "OSEL_UO.%d" ((3 * a) + j)) = Some (fld d ((5 * j) + 4) (5 * j))) [ 0; 1; 2 ]
  | 2 -> av v "OSEL_UO.6" = Some (fld d 4 0)
  | 3 | 4 -> List.for_all (fun j -> av v (sp "OSEL_UIO.%d" ((4 * (a - 3)) + j)) = Some (fld d ((4 * j) + 3) (4 * j))) [ 0; 1; 2; 3 ]
  | _ -> av v "LISTEN_EN" = Some (d land 1)

(* CFG-003: the six chip addresses accepted with their effect, and "unused" (0x06-0x3F) rejected *)
let cfg003 () v =
  match wcfg v with
  | Some (3, a, d) when a <= 5 && rej_none v && chip_eff v a d -> [ hx a ]
  | Some (3, a, _) when a >= 6 && rej_rise v && osel_unchanged v && uio_unchanged v -> [ "unused" ]
  | _ -> []

(* CFG-004 (fix 3, review 3.9 and Y4; the batch-2 reading, any execution in t and t+1, is withdrawn): a host WCFG or a
   CFGW in t changes a field of core i, and core i has a consumer of that field in t and in t+1 whose action differs
   between the old and the new value: in t it acts by the old value, in t+1 by the new one; the hit is in t+1. The
   consumers (isa 2.15.3 effect column "next cycle"; 2.4, 3.3.2, 4.9, 7.6, 7.8.3):
   WRAP: the sequential next PC of a 1-cycle instruction that is not a control transfer (or a JMP not taken);
   SHIFT_CTL, VPIN_IN: a direct INB (not the engine's receive vpin) without an autopush, by the insert rule of isa 2.4
     (ISR, ISR_CNT, BITC) with ISR_DIR / ISR_THR of the value, and the inserted bit VIS[INSEL] of the value;
   BE_PINS: an OUTB of a vpin with TX_EN 1 and TXHOLD empty, routed to the engine (TXHOLD valid after) iff its vpin is
     VP_A of the value (isa 2.7 routing, as held in the retire cycle);
   T_CFG: a stall row (not the issue row) of a clock-unit timeout WAIT: T after = T - 1 iff PS = 2^k_T - 1 with k_T of
     the value (in t the old unit counts; the write clears PS from t+1, isa 7.8.3);
   NCO_PER: no consumer in t (the write restarts the NCO in t, isa 7.6); in t+1 without a restart or an anchor (fix 5)
     the tick monitor = (ACC + 256 >= P)
     with P of the value.
   Fix 4 (2026-11-22, ruling 69; isa 6.11, 6.13.2, 7.3.1, 9.6):
   NCO_H: an anchor (Pv2.anchor, running, no restart): ACC after = p - max(H, 1.0) with H of the value;
   NCO_CTL: a running row of generic receive (PKT_MODE 0, DIFF 0 (fix 5), TX_EN 0, RX_EN 1 as held) with a transition of VIS[VP_B]
     and no restart or anchor: ACC after = min(p / 2 + 256 CLKREC_ADV, p - 256) if CLKREC_EN of the value (a
     re-phase), else the normal update (ACC + 256, minus p when >= p);
   PKT_CFG: a row in which SE0_CNT rises with EOPQ 0 before: EOPQ after = (SE0_CNT after >= max(SE0_MIN, 1));
   VPIN_OD (core), OSEL_UO, OSEL_UIO, LISTEN (chip writes, unit 3, addresses 0-2, 3-4, 5): the pad equations of isa 9.6
     (uo_out, uio_oe, uio_out of every pad whose select is 0 or a vpin code 1-12) from the registers as held and V[4].
   CORE_OPT (fix 5, 2026-11-23; review docs/plans/w4-n-pred3-review/review.md 2.2, ruling 80; was listed as not
     reached): a failing ASSERT of the core whose FW entry the latch takes in the row (the latch empty, or cleared by an
     OP of the same row, isa 8.9.3: so a write in t and a clear-latch OP in t+1 give consumers in both): RUN HALTED after
     iff HALT_ON_DIV of the value.
   Not reached, with the reason: PKT_CTL (RX_ACCEPT is read once per packet, ACC_L <- RX_ACCEPT at a data PID's 8th
   bit, isa 6.13.4; consumers in t and t+1 would need two PID completions in consecutive cycles).
   [same] true is the plant: the hit in t when the t consumer acts by the old value. *)
let family a =
  match a with
  | 0x00 -> Some "SHIFT_CTL" | 0x01 -> Some "T_CFG" | 0x02 | 0x03 -> Some "NCO_PER" | 0x04 | 0x05 -> Some "NCO_H"
  | 0x06 -> Some "NCO_CTL" | 0x0E -> Some "PKT_CTL" | 0x10 -> Some "WRAP" | 0x11 -> Some "VPIN_IN" | 0x12 -> Some "VPIN_OD"
  | 0x13 -> Some "BE_PINS" | 0x14 -> Some "PKT_CFG" | 0x15 -> Some "CORE_OPT" | _ -> None

(* fix 4 (ruling 69, review 3.9): the chip families OSEL_UO, OSEL_UIO and LISTEN declared *)
let families =
  [ "SHIFT_CTL"; "T_CFG"; "NCO_PER"; "NCO_H"; "NCO_CTL"; "PKT_CTL"; "WRAP"; "VPIN_IN"; "VPIN_OD"; "BE_PINS"; "PKT_CFG"; "CORE_OPT"; "OSEL_UO";
    "OSEL_UIO"; "LISTEN" ]

(* (ISR, ISR_CNT, BITC) after a direct INB of word w of core i under SHIFT_CTL s and VPIN_IN vi; None for the engine's
   receive vpin or when the insert would trigger an autopush *)
let ins_pred v i w s vi =
  let k = fld w 6 5 in
  let eng = cfg_bit v i 0x08 1 && vp_b v i = Some k in
  match cb v i "ISR", cb v i "ISR_CNT", vis_now v with
  | Some isr, Some cnt, Some x when not eng ->
    let b = (x lsr ((vi lsr (4 * k)) land 0xF)) land 1 in
    let trig = cnt < 16 && cnt + 1 = thr4 (fld s 7 4) in
    if bit s 11 && trig then None
    else
      let isr1, cnt1 = B14_shift.ins_rule ~dir:(bit s 9) ~cnt ~isr ~b in
      Some [ isr1; cnt1; (if trig then 1 else 0) ]
  | _ -> None

let b2i b = if b then 1 else 0

(* the pad equations of isa 9.6 with the registers as [g] gives them (chip OSEL_UO.k, OSEL_UIO.j, LISTEN_EN; core
   CFG.0x12) and the vpin latches and MODE as held: (key, bit) for every pad whose select is 0 or 1-12 *)
let pad_bits (v : P.view) g =
  let listen = g "LISTEN_EN" = Some 1 && bit v.P.v 4 in
  let vp s =
    if s >= 1 && s <= 12 then
      let n = (s - 1) / 4 and k = (s - 1) mod 4 in
      match cb v n "OUT", cb v n "OE", g (cn n "CFG.0x12"), cb v n "MODE" with
      | Some o, Some e, Some od, Some md -> Some (bit o k, bit e k, bit od k, md = 0)
      | _ -> None
    else None
  in
  List.filter_map
    (fun k ->
       match g (sp "OSEL_UO.%d" k) with
       | Some 0 -> Some (sp "uo%d" k, 0)
       | Some s -> (match vp s with Some (o, e, od, drv) -> Some (sp "uo%d" k, if od then 0 else b2i (o && e && drv && not listen)) | None -> None)
       | None -> None)
    [ 0; 1; 2; 3; 4; 5; 6 ]
  @ List.concat_map
      (fun j ->
         match g (sp "OSEL_UIO.%d" j) with
         | Some 0 -> [ (sp "oe%d" j, 0); (sp "io%d" j, 0) ]
         | Some s ->
           (match vp s with
            | Some (o, e, od, drv) ->
              let eoe = if od then e && not o else e in
              [ (sp "oe%d" j, b2i (eoe && drv && not listen)); (sp "io%d" j, if od then 0 else b2i o) ]
            | None -> [])
         | None -> [])
      [ 0; 1; 2; 3; 4; 5; 6; 7 ]

let pad_obs (v : P.view) key =
  let o = v.P.outputs in
  let n = int_of_string (String.sub key 2 (String.length key - 2)) in
  ((match String.sub key 0 2 with "uo" -> o.Model.uo_out | "oe" -> o.Model.uio_oe | _ -> o.Model.uio_out) lsr n) land 1

let pads v g = match pad_bits v g with [] -> None | l -> Some (List.map snd l, List.map (fun (k, _) -> pad_obs v k) l)
let over v l n = match List.assoc_opt n l with Some x -> Some x | None -> bv v n
(* fix 5 (review w4-n-pred3-review 2.3 c, ruling 80): the pads compared are those in both lists (a pad whose select is
   13-19 / 13-15 under one value is not in that list, and comparing lists of different lengths would count a write
   that moves a pad between such a code and a listed one whatever the pads show).
   Fix 6 (2026-11-23, ruling 87 (d); review docs/plans/w4-n-pred5-review/review.md section 6): [full] true is the
   fix-4 compare of the whole lists, kept for the plant cfg004-uio-full-lists (the common-key condition weakened for
   OSEL_UIO only); the predicate never passes it *)
let pads_use ?(full = false) v ~held ~other =
  if full then (match pads v held, pads v other with Some (p, o), Some (q, _) -> p = o && p <> q | _ -> false)
  else
    let a = pad_bits v held and b = pad_bits v other in
    let ks = List.filter (fun k -> List.mem_assoc k b) (List.map fst a) in
    let p = List.map (fun k -> List.assoc k a) ks and q = List.map (fun k -> List.assoc k b) ks in
    ks <> [] && p = List.map (pad_obs v) ks && p <> q

let chip_names a =
  match a with
  | 0 | 1 -> List.init 3 (fun j -> sp "OSEL_UO.%d" ((3 * a) + j))
  | 2 -> [ "OSEL_UO.6" ]
  | 3 | 4 -> List.init 4 (fun j -> sp "OSEL_UIO.%d" ((4 * (a - 3)) + j))
  | _ -> [ "LISTEN_EN" ]

let chip_fam a = if a <= 2 then "OSEL_UO" else if a <= 4 then "OSEL_UIO" else "LISTEN"

(* the consumer of address a of core i in this row for the value x of the address: Some (prediction, observation).
   [nco_anchor] true (fix 6, the plant cfg004-nco-per-at-anchor only) drops the "no anchor" condition of NCO_PER *)
let c4 ?(nco_anchor = false) v i a x =
  let obs l = List.map (fun n -> Option.value ~default:(-1) (ca v i n)) l in
  match family a with
  | Some "WRAP" ->
    (match w1 v i, cb v i "PC" with
     | Some w, Some pc when (not (reads_cond w || is_djnz w)) || (is_jmp w && cval v i w = Some false) ->
       Some ([ next_pc (x land 0xFF, (x lsr 8) land 0xFF) pc ], obs [ "PC" ])
     | _ -> None)
  | Some "SHIFT_CTL" ->
    (match w1 v i, cfg v i 0x11 with
     | Some w, Some vi when is_inb w -> Option.map (fun p -> (p, obs [ "ISR"; "ISR_CNT"; "BITC" ])) (ins_pred v i w x vi)
     | _ -> None)
  | Some "VPIN_IN" ->
    (match w1 v i, cfg v i 0x00 with
     | Some w, Some s when is_inb w -> Option.map (fun p -> (p, obs [ "ISR"; "ISR_CNT"; "BITC" ])) (ins_pred v i w s x)
     | _ -> None)
  | Some "BE_PINS" ->
    (match w1 v i with
     | Some w when is_outb w && cfg_bit v i 0x08 0 && cb v i "TXHOLD.VALID" = Some 0 ->
       Some ([ (if fld w 6 5 = x land 3 then 1 else 0) ], obs [ "TXHOLD.VALID" ])
     | _ -> None)
  | Some "T_CFG" ->
    (match word_x v i, cb v i "T", cb v i "PS" with
     | Some w, Some t, Some ps
       when stall_x v i && (not (issue v i)) && (not (retire v i)) && tmo_wait v i w && (not (tsrc v i)) && not (bit x 4) ->
       Some ([ (if ps = (1 lsl (x land 0xF)) - 1 then t - 1 else t) ], obs [ "T" ])
     | _ -> None)
  | Some "NCO_PER" ->
    (match cb v i "ACC", cfg v i 0x02, cfg v i 0x03 with
     (* fix 5 (review w4-n-pred3-review 2.3 a, ruling 80): no restart and no anchor in the row (a restart or an anchor
        suppresses its tick under either P, e.g. the second write of the two-write idiom of isa 7.6) *)
     | Some acc, Some l, Some h when run_b v i = Some 2 (* a running row: the NCO is frozen while HALTED *) && (not (restart v i)) && (nco_anchor || not (anchor v i)) ->
       let p = max 0x100 (if a = 0x02 then (h lsl 16) lor x else (x lsl 16) lor l) in
       Some ([ (if acc + 256 >= p then 1 else 0) ], [ (if tick v i then 1 else 0) ])
     | _ -> None)
  | Some "NCO_H" ->
    (match nco_p v i, cfg v i 0x04, cfg v i 0x05 with
     | Some p, Some l, Some h when anchor v i && run_b v i = Some 2 && not (restart v i) ->
       let hr = if a = 0x04 then (h lsl 16) lor x else (x lsl 16) lor l in
       Some ([ p - max hr 0x100 ], obs [ "ACC" ])
     | _ -> None)
  | Some "NCO_CTL" ->
    (match nco_p v i, cb v i "ACC", cfg v i 0x08, cfg v i 0x13 with
     | Some p, Some acc, Some ctl, Some pins
       (* fix 5 (review w4-n-pred3-review 2.3 b, ruling 80): DIFF 0 as held (with DIFF 1 the trigger is a new J/K
          state, isa 6.11, not a VP_B change) *)
       when run_b v i = Some 2 && (not (bit pins 5)) && (not (bit pins 4)) && (not (bit ctl 0)) && bit ctl 1 && (not (restart v i)) && (not (anchor v i))
            && (let k = (pins lsr 2) land 3 in match vin v i k, vin_prev v i k with Some y, Some z -> y <> z | _ -> false) ->
       let s = acc + 256 in
       Some ([ (if bit x 0 then min ((p / 2) + (256 * fld x 7 4)) (p - 256) else if s >= p then s - p else s) ], obs [ "ACC" ])
     | _ -> None)
  | Some "PKT_CFG" ->
    (match cb v i "SE0_CNT", ca v i "SE0_CNT", cb v i "EOPQ" with
     | Some c0, Some c1, Some 0 when c1 > c0 -> Some ([ b2i (c1 >= max (x land 0x3F) 1) ], obs [ "EOPQ" ])
     | _ -> None)
  | Some "VPIN_OD" -> pads v (fun n -> if n = cn i "CFG.0x12" then Some x else bv v n)
  (* fix 5 (review w4-n-pred3-review 2.2, ruling 80): CORE_OPT (HALT_ON_DIV, bit 0): an ASSERT of core i that fails and
     retires in the row, with the latch taking its FW entry (LATCH.CORE i, KIND 3, CYCLE this cycle after: the latch
     was empty or cleared by an OP of the row, isa 8.9.3), no STOP OP and no step: RUN HALTED after iff HALT_ON_DIV
     of the value (isa 2.13, line 2365) *)
  | Some "CORE_OPT" ->
    (match wret v i with
     | Some w
       when is_assert w && cval v i w = Some false && (not (stop_op v i)) && cb v i "STEP" = Some 0 && av v "LATCH.CORE" = Some i
            && av v "LATCH.KIND" = Some 3 && av v "LATCH.CYCLE" = bv v "CYCLE" ->
       Some ([ b2i (bit x 0) ], [ b2i (halted_a v i) ])
     | _ -> None)
  | _ -> None

(* the consumer acts by [held] and would act differently by [other] *)
let c4_use ?(nco_anchor = false) v i a ~held ~other =
  match c4 ~nco_anchor v i a held, c4 ~nco_anchor v i a other with Some (p, o), Some (q, _) -> p = o && p <> q | _ -> false

(* fix 6 (2026-11-23, ruling 87 (d); review docs/plans/w4-n-pred5-review/review.md section 6): [weak] names a plant
   that drops or weakens one condition of fix 5 ("" for the predicate): "nco-per-anchor" (the NCO_PER consumer of t+1
   without "no anchor"), "uio-full-lists" (the OSEL_UIO pads compared as whole lists, the fix-4 compare) *)
let cfg004_w ~weak ~same () =
  let pend = per_core None and cp = ref None in
  fun v ->
    on_rst v pend None;
    if v.P.rst then cp := None;
    let rc =
      match !cp with
      | Some (l, olds) -> cp := None; if pads_use ~full:(weak = "uio-full-lists" && l = "OSEL_UIO") v ~held:(bv v) ~other:(over v olds) then [ l ] else []
      | None -> []
    in
    let r =
      List.concat_map
        (fun i ->
           match pend.(i) with
           | Some (a, o, n) when (not (reset_op v i)) && c4_use ~nco_anchor:(weak = "nco-per-anchor") v i a ~held:n ~other:o -> opt_list (family a)
           | _ -> [])
        cores
    in
    Array.fill pend 0 3 None;
    let wr =
      (match wcfg v with Some (u, a, _) when u <= 2 -> [ (u, a) ] | _ -> [])
      @ List.filter_map (fun i -> Option.map (fun (a, _) -> (i, a)) (cfgw_ret v i)) cores
    in
    let now =
      List.concat_map
        (fun (i, a) ->
           let n = cfgn a in
           match family a, cb v i n, ca v i n with
           | Some l, Some o, Some x when o <> x && not (reset_op v i) ->
             let t_ok = l = "NCO_PER" || c4_use v i a ~held:o ~other:x in
             if t_ok then (pend.(i) <- Some (a, o, x); [ l ]) else []
           | _ -> [])
        wr
    in
    let nowc =
      match wcfg v with
      | Some (3, a, _) when a <= 5 ->
        let vals f = List.filter_map (fun n -> Option.map (fun x -> (n, x)) (f v n)) (chip_names a) in
        let olds = vals bv and news = vals av in
        if olds <> news && pads_use ~full:(weak = "uio-full-lists" && chip_fam a = "OSEL_UIO") v ~held:(bv v) ~other:(over v news) then (cp := Some (chip_fam a, olds); [ chip_fam a ]) else []
      | _ -> []
    in
    uniq (if same then now @ nowc else r @ rc)

let cfg004 ~same () = cfg004_w ~weak:"" ~same ()

(* the engine used VP_A of the value n of BE_PINS, not of o, at the tick of this row (fix 3, review 3.10, 3.11, Y4): the
   two VP_A differ, the OUT latch bit of n's VP_A changes in this row, and core i retires no instruction that writes
   its vpin latches (OUTB, INB with a side-set, SETV, SETD, SETX) *)
let vpa_use v i ~o ~n =
  let k = n land 3 in
  o land 3 <> k
  && (match cb v i "OUT", ca v i "OUT" with Some x, Some y -> bit x k <> bit y k | _ -> false)
  && (match wret v i with Some w -> not (is_outb w || is_inb w || is_setv w || is_setd w || is_setx w) | None -> true)
  (* fix 5 (review w4-n-pred3-review 2.4, ruling 80): with DIFF 1 in n the slot drives a J or K pair (VP_A <> VP_B
     after), not SE0 / SE1, which writes both pins alike under either mapping (isa 6.10.3) *)
  && ((not (bit n 4)) || match ca v i "OUT" with Some y -> bit y k <> bit y ((n lsr 2) land 3) | None -> false)

(* fix 4 (ruling 69, review 3.10, 3.11): the consumers of the other B1 fields at a tick event of a running row, for the
   value x of address a (the other fields as held): Some (prediction, observation) (isa 6.5.2-6.5.5, 6.6, 6.9):
   BE_CTL: RXBIT after = VIS[VP_B] if the receive direction is active by x (generic, TX_EN 0, RX_EN 1), else RXBIT
     before; CRC_INIT: with a CRC_INIT request applied at the tick (REQ.CRC_INIT 1 before), CRC_R after = x AND mask;
   CRC_RESID: at such a tick in generic mode, CRC_OK after = (CRC_R after AND mask = x AND mask); CRC_POLY: a generic
     receive data bit with CRC_EN (no CRC_INIT or BE_RESET request): CRC_R after = crc_step of CRC_R before and the
     bit VIS[VP_B] with x; CRC_XOROUT, BE_FMT: the tick that latches a pending OUTCRC (generic, TX_EN 1, TX_PH 0,
     TXHOLD empty) and emits its first CRC slot: out[VP_A] after = bit W-1 (CRC_MSB_OUT 1) or bit 0 of (CRC_R XOR
     XOROUT) AND mask *)
let b1_use v i a x =
  let cx b = if b = a then Some x else cfg v i b in
  match cx 0x0D, cx 0x08, cx 0x13 with
  | Some fmt, Some ctl, Some pins when run_b v i = Some 2 ->
    let w = fld fmt 9 6 + 1 in
    let mk = mask w in
    let generic = not (bit pins 5) in
    let kb = (pins lsr 2) land 3 and ka = pins land 3 in
    let rx = generic && (not (bit ctl 0)) && bit ctl 1 in
    let req n = cb v i n = Some 1 in
    let one n = Option.value ~default:(-1) (ca v i n) in
    (match a with
     | 0x08 -> (match vin v i kb, cb v i "RXBIT" with Some s, Some rb -> Some ([ (if rx then s else rb) ], [ one "RXBIT" ]) | _ -> None)
     | 0x0A when req "REQ.CRC_INIT" -> Some ([ x land mk ], [ one "CRC_R" ])
     | 0x0C when req "REQ.CRC_INIT" && generic -> (match ca v i "CRC_R" with Some r -> Some ([ b2i (r land mk = x land mk) ], [ one "CRC_OK" ]) | None -> None)
     (* BE_FMT, added after run r3 of docs/plans/w4-n-pred4: CRC_W at a CRC_INIT application with no OUTCRC pending:
        CRC_R after = CRC_INIT AND mask(W of x) (isa 6.4.3: every CRC_R write is masked to the W in force) *)
     | 0x0D when req "REQ.CRC_INIT" && cb v i "REQ.OUTCRC" = Some 0 -> (match cfg v i 0x0A with Some ci -> Some ([ ci land mk ], [ one "CRC_R" ]) | None -> None)
     | 0x09 when rx && bit ctl 4 && (not (req "REQ.CRC_INIT")) && not (req "REQ.BE_RESET") ->
       (match vin v i kb, cb v i "CRC_R" with Some d, Some r -> Some ([ Pusb.crc_step w x r d ], [ one "CRC_R" ]) | _ -> None)
     (* REQ.OUTCRC is exported as 16 + W while an OUTCRC is pending, 0 otherwise (the model's export list); corrected
        after run r2 of docs/plans/w4-n-pred4, where the test "= 1" never held (b1-xor never hit) *)
     | (0x0B | 0x0D) when generic && bit ctl 0 && (match cb v i "REQ.OUTCRC" with Some q -> q >= 16 | None -> false) && cb v i "TX_PH" = Some 0 && cb v i "TXHOLD.VALID" = Some 0 ->
       (match cx 0x0B, cb v i "CRC_R", ca v i "OUT" with
        | Some xo, Some r, Some o ->
          let y = (r lxor xo) land mk in
          Some ([ (if bit fmt 5 then (y lsr (w - 1)) land 1 else y land 1) ], [ (o lsr ka) land 1 ])
        | _ -> None)
     | _ -> None)
  | _ -> None

(* the tick used the field by n and would have acted differently by o *)
let b1_used v i a ~o ~n = match b1_use v i a n, b1_use v i a o with Some (p, ob), Some (q, _) -> p = ob && p <> q | _ -> false
let b1_ok v i a ~o ~n = if a = 0x13 then vpa_use v i ~o ~n else b1_used v i a ~o ~n

(* CFG-005 (fix 3: the tick must use the written value): each B1 write of core i in t (address, value before, value
   after) is pending until the first tick event (mons.tick) in a row >= t+1; there a pending BE_PINS write whose VP_A
   the engine uses (vpa_use) hits "delivered" (tick_d), "engine-owned" (a tick event that is not delivered), or
   "suppressed" when a suppressed tick (a restart or an anchor in a running row in which case 5 of isa 7.3.1 would
   tick) came first. The other B1 fields have no consumer here (not reached). A per-core RESET or CLKREC_EN (a
   re-phase, not visible in the view) drops the pending writes. *)
let cfg005 ?(bepins_only = false) () =
  let b1_ok v i a ~o ~n = if bepins_only then a = 0x13 && vpa_use v i ~o ~n else b1_ok v i a ~o ~n in
  let pend = per_core [] in
  fun v ->
    on_rst v pend [];
    let r =
      List.concat_map
        (fun i ->
           match pend.(i) with
           | [] -> []
           | l ->
             if reset_op v i || cfg_bit v i 0x06 0 then (pend.(i) <- []; [])
             else if tick v i then begin
               pend.(i) <- [];
               List.concat_map
                 (fun (a, o, n, supp) ->
                    if b1_ok v i a ~o ~n then [ (if supp then "suppressed" else if tick_d v i then "delivered" else "engine-owned") ] else [])
                 l
             end
             else begin
               if (restart v i || anchor v i) && (not (halted_b v i)) && raw_tick v i then
                 pend.(i) <- List.map (fun (a, o, n, _) -> (a, o, n, true)) l;
               []
             end)
        cores
    in
    List.iter
      (fun i ->
         match b1_write v i with
         | Some a -> (match cb v i (cfgn a), ca v i (cfgn a) with Some o, Some n -> pend.(i) <- pend.(i) @ [ (a, o, n, false) ] | _ -> ())
         | None -> ())
      cores;
    uniq r

(* CFG-006 (fix 3: the tick must use the second value, not the first): two or more writes of one B1 address of core
   i with no tick event between; at the first tick event after the last one, BE_PINS, the engine uses VP_A of the
   last written value and not of the first (vpa_use) *)
let cfg006 ?(bepins_only = false) () =
  let b1_ok v i a ~o ~n = if bepins_only then a = 0x13 && vpa_use v i ~o ~n else b1_ok v i a ~o ~n in
  let st = per_core None in
  fun v ->
    on_rst v st None;
    let r =
      List.mem true
        (List.map
           (fun i ->
              match st.(i) with
              | Some (a, n, first, last) when tick v i -> st.(i) <- None; n >= 2 && b1_ok v i a ~o:first ~n:last
              | Some _ when reset_op v i -> st.(i) <- None; false
              | _ -> false)
           cores)
    in
    List.iter
      (fun i ->
         match b1_write v i with
         | Some a ->
           let last = match ca v i (cfgn a) with Some y -> y | None -> -1 in
           st.(i) <- (match st.(i) with Some (a', n, first, _) when a' = a -> Some (a, n + 1, first, last) | _ -> Some (a, 1, last, last))
         | None -> ())
      cores;
    hit r

(* CFG-007: a host WCFG and a CFGW of the same core and address in one row; the host value stored, not the CFGW's *)
let cfg007 () v =
  hit
    (any (fun i ->
         match cfgw_ret v i with
         | Some (a, x) ->
           (match wcfg_to v i a, ca v i (cfgn a) with
            | Some d, Some y -> stored_ok a d y && not (stored_ok a x y)
            | _ -> false)
         | None -> false))

(* CFG-008: WREG X, Y or TR and a firmware write of the same register retiring in the same row: the host value after,
   the firmware value different *)
let cfg008 () v =
  match wreg v with
  | Some (u, idx, d) when u <= 2 && idx <= 2 ->
    let r = [| "X"; "Y"; "TR" |].(idx) in
    (match fw_val v u r with Some f when v16 f <> v16 d && ca v u r = Some (v16 d) -> [ r ] | _ -> [])
  | _ -> []

(* CFG-009: the 15 core cases (index 0..4 on each core, with their effect; PC only while HALTED; FLAG_CLR with a bit
   set clears those flags), "chip-0" (ERR_CLR with bit 0: OP_REJ 0 after), "core-unknown", "chip-unknown" (OP_REJ) *)
let cfg009 () v =
  match wreg v with
  | Some (u, idx, d) when u <= 2 && idx <= 4 ->
    let ok =
      match idx with
      | 0 -> ca v u "X" = Some d
      | 1 -> ca v u "Y" = Some d
      | 2 -> ca v u "TR" = Some d
      | 3 -> halted_b v u && ca v u "PC" = Some (d land 0xFF)
      (* fix 3 (review 3.12): each flag cleared was 1 before *)
      | _ -> d land 7 <> 0 && List.for_all (fun (k, n) -> (not (bit d k)) || (cb v u n = Some 1 && ca v u n = Some 0)) [ (0, "UNDERRUN"); (1, "OVERRUN"); (2, "ILL") ]
    in
    if ok then [ sp "c%d-%d" u idx ] else []
  | Some (u, _, _) when u <= 2 && rej_rise v -> [ "core-unknown" ]
  | Some (3, 0, d) when bit d 0 && av v "OP_REJ" = Some 0 -> [ "chip-0" ]
  | Some (3, idx, _) when idx >= 1 && rej_rise v -> [ "chip-unknown" ]
  | _ -> []

let cfg010 () v = match wreg v with Some (u, 3, _) when u <= 2 && (run_b v u = Some 1 || run_b v u = Some 2) && rej_rise v -> P.one | _ -> []
let cfg011 () v = match wreg v with Some (3, 0, d) when bit d 0 && bv v "OP_REJ" = Some 1 && av v "OP_REJ" = Some 0 -> P.one | _ -> []

let cfg012 () v =
  match wcfg v with
  | Some (u, a, d) when (u = 1 || u = 2) && (a = 0x18 || a = 0x19) && d <> 0 && rej_rise v && ca v u (cfgn a) = Some 0 -> [ core_lab u a ]
  | _ -> []

let cfg013 () v =
  match ctrl v with
  | Some (u, s) when u <= 2 && (s = 5 || s = 6) && (run_b v u = Some 1 || run_b v u = Some 2) && rej_rise v && ca v u "MODE" = cb v u "MODE" -> P.one
  | _ -> []

let f4 d k = fld d ((4 * k) + 3) (4 * k)
let f5 d k = fld d ((5 * k) + 4) (5 * k)

let cfg014 () v =
  match wcfg v with
  | Some (u, 0x11, d) when u <= 2 && rej_rise v && ca v u (cfgn 0x11) = cb v u (cfgn 0x11) ->
    List.filter_map (fun k -> if f4 d k >= 13 then Some (sp "f%d" k) else None) [ 0; 1; 2; 3 ]
  | _ -> []

let uo_fields a d = if a <= 1 then [ f5 d 0; f5 d 1; f5 d 2 ] else [ f5 d 0 ]

let cfg015 () v =
  match wcfg v with
  | Some (3, a, d) when a <= 2 && rej_rise v && osel_unchanged v && List.exists (fun f -> f >= 20) (uo_fields a d) -> [ [| "A"; "B"; "C" |].(a) ]
  | _ -> []

let cfg016 () v =
  match wcfg v with
  | Some (3, a, d) when (a = 3 || a = 4) && rej_rise v && uio_unchanged v && List.exists (fun k -> f4 d k = 15) [ 0; 1; 2; 3 ] -> [ (if a = 3 then "A" else "B") ]
  | _ -> []

(* an output code 1..12 (vpin i of core n, code 1 + 4n + i) whose vpin is open-drain as held *)
let od_code v c = c >= 1 && c <= 12 && (let n = (c - 1) / 4 and k = (c - 1) mod 4 in cfg_bit v n 0x12 k)

let cfg017 () v =
  match wcfg v with
  | Some (3, a, d) when a <= 2 && rej_rise v && osel_unchanged v ->
    let fs = uo_fields a d in
    hit (List.for_all (fun f -> f < 20) fs && List.exists (od_code v) fs)
  | _ -> []

let cfg018 () v =
  match wcfg v with
  | Some (u, 0x12, d) when u <= 2 && rej_rise v && ca v u (cfgn 0x12) = cb v u (cfgn 0x12) ->
    hit
      (List.exists
         (fun k -> bit d k && (not (cfg_bit v u 0x12 k)) && List.exists (fun j -> bv v (sp "OSEL_UO.%d" j) = Some (1 + (4 * u) + k)) [ 0; 1; 2; 3; 4; 5; 6 ])
         [ 0; 1; 2; 3 ])
  | _ -> []

(* CFG-019: a rejected write with an illegal field and a legal field that differs from the held value; the register
   unchanged (VPIN_IN, OSEL_UO_A/B, OSEL_UIO_A/B) *)
let cfg019 () v =
  match wcfg v with
  | Some (u, 0x11, d) when u <= 2 && rej_rise v ->
    (match cfg v u 0x11 with
     | Some h ->
       hit
         (ca v u (cfgn 0x11) = Some h
          && List.exists (fun k -> f4 d k >= 13) [ 0; 1; 2; 3 ]
          && List.exists (fun k -> f4 d k < 13 && f4 d k <> f4 h k) [ 0; 1; 2; 3 ])
     | None -> [])
  | Some (3, a, d) when a <= 1 && rej_rise v && osel_unchanged v ->
    hit
      (List.exists (fun k -> f5 d k >= 20) [ 0; 1; 2 ]
       && List.exists (fun k -> f5 d k < 20 && bv v (sp "OSEL_UO.%d" ((3 * a) + k)) <> Some (f5 d k)) [ 0; 1; 2 ])
  | Some (3, a, d) when (a = 3 || a = 4) && rej_rise v && uio_unchanged v ->
    hit
      (List.exists (fun k -> f4 d k = 15) [ 0; 1; 2; 3 ]
       && List.exists (fun k -> f4 d k <> 15 && bv v (sp "OSEL_UIO.%d" ((4 * (a - 3)) + k)) <> Some (f4 d k)) [ 0; 1; 2; 3 ])
  | _ -> []

(* totality rows of isa A.8 on the OP as the gate sees it (Pv.op: live, outside the scrub) *)
let rawop v f = match op v with Some o when rej_rise v -> f o | _ -> []
let cfg020 () v = rawop v (fun o -> hit (typ o = 7))

(* fix 4 (review 3.14 low X3 notes, ruling 69): a label counts an OP only when its cause is the OP's only cause of
   rejection (exclusive labels); [x3] false (plants *-not-exclusive): the fix-3 predicates, which counted an OP under
   every cause it has *)
let only x3 l = if x3 && List.length l > 1 then [] else l

let cfg021 ?(x3 = true) () v =
  rawop v (fun o ->
      if typ o <> 2 then []
      else
        let u = unit_ o and s = low o land 0xF in
        only x3 (sel [ ("sub0", u <= 2 && s = 0); ("sub7-15", u <= 2 && s >= 7); ("chip-sub", u = 3 && s <> 1); ("addr74", low o lsr 4 <> 0); ("data", data o <> 0) ]))

(* CFG-022 with X3: a type 3 or 4 OP counts only without the CFG-025 causes (addr[7:0] <> 0; type 4 data <> 0) *)
let cfg022 ?(x3 = true) () v =
  rawop v (fun o ->
      if unit_ o = 3 && List.mem (typ o) [ 0; 3; 4 ] && ((not x3) || typ o = 0 || (low o = 0 && (typ o = 3 || data o = 0))) then [ sp "type%d" (typ o) ]
      else [])
let cfg024 () v = rawop v (fun o -> hit (typ o = 1 && low o land 0xC0 <> 0))

let cfg025 ?(x3 = true) () v =
  rawop v (fun o ->
      if unit_ o > 2 then []
      else only x3 (sel [ ("type3-addr", typ o = 3 && low o <> 0); ("type4-addr", typ o = 4 && low o <> 0); ("type4-data", typ o = 4 && data o <> 0) ]))

let cfg026 ?(x3 = true) () v = rawop v (fun o -> if typ o = 5 then only x3 (sel [ ("addr", o.Model.addr land 0x3FF <> 0); ("data0", data o = 0) ]) else [])

(* CFG-027: WPROG to a core that is not HALTED in h: "refetch" (its refetch row), "trap" (its trap row), "running"
   (any other running row); rejected and the program macro not written (the core's port has no write) *)
let cfg027 () v =
  rawop v (fun o ->
      let u = unit_ o in
      if typ o = 0 && u <= 2 && (run_b v u = Some 1 || run_b v u = Some 2) && (match port v u with Some p -> not p.Model.wen | None -> false)
      then [ (if refetch v u then "refetch" else if trap v u then "trap" else "running") ]
      else [])

let cfg028 () v =
  hit
    (any (fun i ->
         host_push v i = Some false && rej_rise v && ca v i "TXF.COUNT" = cb v i "TXF.COUNT"
         && List.for_all (fun k -> let n = sp "TXF.%d" k in ca v i n = cb v i n) (List.init (depth v) (fun k -> k))))

let cfg029 () v = hit (any (fun i -> host_pop v i = Some false && rej_rise v && cb v i "RXF.COUNT" = Some 0 && ca v i "RXF.COUNT" = Some 0))

(* CFG-036: the 17 cases: a write with a reserved bit set, accepted, the stored bits (chip: the effect) after *)
let res_core = [ (0x00, "SHIFT_CTL", 0xC000); (0x01, "T_CFG", 0xFFE0); (0x03, "NCO_PER_H", 0xFF00); (0x05, "NCO_H_H", 0xFF00); (0x06, "NCO_CTL", 0xFF0C);
                 (0x08, "BE_CTL", 0xFFE0); (0x0D, "BE_FMT", 0xFC00); (0x0E, "PKT_CTL", 0xFFFE); (0x12, "VPIN_OD", 0xFFF0); (0x13, "BE_PINS", 0xFFC0);
                 (0x14, "PKT_CFG", 0xFFC0); (0x15, "CORE_OPT", 0xFFFE); (0x18, "SHADOW_A", 0xFFE0) ]
let res_chip = [ (0, "OSEL_UO_A", 0x8000); (1, "OSEL_UO_B", 0x8000); (2, "OSEL_UO_C", 0xFFE0); (5, "LISTEN_CTL", 0xFFFE) ]

let cfg036 () v =
  match wcfg v with
  | Some (u, a, d) when rej_none v ->
    if u <= 2 then
      (match List.find_opt (fun (a', _, _) -> a' = a) res_core with
       | Some (_, l, m) when d land m <> 0 && (a <> 0x18 || u = 0) && (match ca v u (cfgn a) with Some y -> stored_ok a d y | None -> false) -> [ l ]
       | _ -> [])
    else (match List.find_opt (fun (a', _, _) -> a' = a) res_chip with Some (_, l, m) when d land m <> 0 && chip_eff v a d -> [ l ] | _ -> [])
  | _ -> []

(* CFG-037 (reading: the default build of isa 1.10: FIFO_DEPTH 8, PCW 8, SHD_PRESENT 0b001, INIT_RTL 1, FOLLOW_RTL 1
   (the model's default build has FOLLOW), protocol version 1: PARAM = 0x3988; PARAM2 [5:4] = 2 (three cores) and [3:0]
   = 8 or 9 (record SRAM 256 or 512 words, not fixed in the isa)); two cases, the two read addresses 0x3A (PARAM) and
   0x3B (PARAM2), in every non-reset row (after g1, where the single case never hit, to tell which register differs).
   After g2r2 (0x3A never, 0x3B hit): PARAM[12] FOLLOW_RTL is read as 0 or 1, 0x3988 or 0x2988: isa 1.10 leaves
   FOLLOW_RTL to the W5 area figures and builds the model with the RTL's values when it is compared with the RTL (V2);
   the other fields stay fixed (for main: which FOLLOW_RTL the V2 model build uses) *)
let cfg037 () (v : P.view) =
  if v.P.rst then []
  else sel [ ("0x3A", bv v "PARAM" = Some 0x3988 || bv v "PARAM" = Some 0x2988); ("0x3B", match bv v "PARAM2" with Some x -> fld x 5 4 = 2 && (fld x 3 0 = 8 || fld x 3 0 = 9) | None -> false) ]

(* CFG-041: a BE_PINS write that changes only VP_A / VP_B, during a packet transmit (TX_PH <> 0) or a receive packet
   (RX_PH <> HUNT = 0), stored, and the model not stopped after (no host error) *)
let cfg041 () v =
  match wcfg v with
  | Some (u, 0x13, d) when u <= 2 && av v "CYCLE" <> None ->
    (match cfg v u 0x13 with
     (* fix 4 (review DISAGREE low CFG-041, ruling 69): PKT_MODE 1 as held (a packet transmit or receive) *)
     | Some h when bit h 5 && d land 0x3F <> h && (d land 0x30) = (h land 0x30) && ca v u (cfgn 0x13) = Some (d land 0x3F) ->
       sel [ ("transmit", (match cb v u "TX_PH" with Some x -> x <> 0 | None -> false)); ("receive", (match cb v u "RX_PH" with Some x -> x <> 0 | None -> false)) ]
     | _ -> [])
  | _ -> []

(* CFG-042: a PKT_MODE change by a BE_PINS write while a PKT_TX_START request is pending, TX_PH 0 and RX_PH HUNT.
   Fix 4 (review 3.15, ruling 69): legal (REQ.OUTCRC 0 and CRC_P 0 before, isa 6.2.3), no tick event in the write row,
   and the judgement observed at the next tick event of the core: with the new PKT_MODE 1 the request starts the
   packet (TX_PH SYNC = 1 after), with 0 it is discarded (REQ.PKT_TX_START 0 and TX_PH 0 after); the hit is there *)
let cfg042 () =
  let pend = per_core None in
  fun v ->
    on_rst v pend None;
    let r =
      List.concat_map
        (fun u ->
           match pend.(u) with
           | Some _ when reset_op v u -> pend.(u) <- None; []
           | Some m when tick v u ->
             pend.(u) <- None;
             (* fix 5 (review w4-n-pred3-review 2.6, ruling 80): the discarded case needs TX_EN 1 as held at the tick (with
                TX_EN 0 packet mode discards the request too, isa 6.2.3) *)
             hit (if m then ca v u "TX_PH" = Some 1 else cfg_bit v u 0x08 0 && ca v u "REQ.PKT_TX_START" = Some 0 && ca v u "TX_PH" = Some 0)
           | _ -> [])
        cores
    in
    (match wcfg v with
     | Some (u, 0x13, d)
       when u <= 2 && cb v u "REQ.PKT_TX_START" = Some 1 && cb v u "TX_PH" = Some 0 && cb v u "RX_PH" = Some 0 && cb v u "REQ.OUTCRC" = Some 0
            && cb v u "CRC_P" = Some 0 && (not (tick v u))
            && (match cfg v u 0x13 with Some h -> bit h 5 <> bit d 5 | None -> false)
            && ca v u (cfgn 0x13) = Some (d land 0x3F) ->
       pend.(u) <- Some (bit d 5)
     | _ -> ());
    uniq r

let ls l = P.Labels l

let preds : P.pred list =
  let s id f = { P.id; cases = P.Single; make = f } in
  let l id c f = { P.id; cases = c; make = f } in
  [ l "CFG-001" (ls (List.concat_map (fun u -> List.filter_map (fun a -> if u = 0 || (a <> 0x18 && a <> 0x19) then Some (core_lab u a) else None) core_addrs) cores)) (fun () -> cfg001 ());
    l "CFG-002" (ls (List.map hx unused_addrs)) (fun () -> cfg002 ());
    l "CFG-003" (ls (List.map hx [ 0; 1; 2; 3; 4; 5 ] @ [ "unused" ])) (fun () -> cfg003 ());
    l "CFG-004" (ls families) (cfg004 ~same:false);
    l "CFG-005" (ls [ "delivered"; "engine-owned"; "suppressed" ]) (cfg005 ?bepins_only:None);
    s "CFG-006" (cfg006 ?bepins_only:None); s "CFG-007" (fun () -> cfg007 ());
    l "CFG-008" (ls [ "X"; "Y"; "TR" ]) (fun () -> cfg008 ());
    l "CFG-009" (ls (List.concat_map (fun u -> List.init 5 (fun k -> sp "c%d-%d" u k)) cores @ [ "chip-0"; "core-unknown"; "chip-unknown" ])) (fun () -> cfg009 ());
    s "CFG-010" (fun () -> cfg010 ()); s "CFG-011" (fun () -> cfg011 ());
    l "CFG-012" (ls [ "c1-0x18"; "c1-0x19"; "c2-0x18"; "c2-0x19" ]) (fun () -> cfg012 ());
    s "CFG-013" (fun () -> cfg013 ());
    l "CFG-014" (ls [ "f0"; "f1"; "f2"; "f3" ]) (fun () -> cfg014 ());
    l "CFG-015" (ls [ "A"; "B"; "C" ]) (fun () -> cfg015 ());
    l "CFG-016" (ls [ "A"; "B" ]) (fun () -> cfg016 ());
    s "CFG-017" (fun () -> cfg017 ()); s "CFG-018" (fun () -> cfg018 ()); s "CFG-019" (fun () -> cfg019 ()); s "CFG-020" (fun () -> cfg020 ());
    l "CFG-021" (ls [ "sub0"; "sub7-15"; "chip-sub"; "addr74"; "data" ]) (fun () -> cfg021 ());
    l "CFG-022" (ls [ "type0"; "type3"; "type4" ]) (fun () -> cfg022 ());
    s "CFG-024" (fun () -> cfg024 ());
    l "CFG-025" (ls [ "type3-addr"; "type4-addr"; "type4-data" ]) (fun () -> cfg025 ());
    l "CFG-026" (ls [ "addr"; "data0" ]) (fun () -> cfg026 ());
    l "CFG-027" (ls [ "running"; "trap"; "refetch" ]) (fun () -> cfg027 ());
    s "CFG-028" (fun () -> cfg028 ()); s "CFG-029" (fun () -> cfg029 ());
    l "CFG-036" (ls (List.map (fun (_, l, _) -> l) res_core @ List.map (fun (_, l, _) -> l) res_chip)) (fun () -> cfg036 ());
    l "CFG-037" (ls [ "0x3A"; "0x3B" ]) (fun () -> cfg037 ());
    l "CFG-041" (ls [ "transmit"; "receive" ]) (fun () -> cfg041 ());
    s "CFG-042" (fun () -> cfg042 ()) ]

(* ---- stimulus cfg-a (Pv.row c = c + 3); every OP at its counter, its effect in the export after that row ----
   256 VPIN_OD core0 = vp1; 257 OSEL_UO_A selects code 2 (core0 vp1, open-drain): rejected (CFG-017); 258 ERR_CLR
   (CFG-011); 259 VPIN_OD 0; 260-265 the six chip addresses (OSEL_UO.0-2 = 1,2,3; .3-5 = 4,5,6; .6 = 7; OSEL_UIO.0-3 =
   1-4, .4-7 = 5-8; LISTEN_EN 0); 266 chip 0x06 (unused); 267 VPIN_OD core0 = vp1 while OSEL_UO.1 selects it (CFG-018);
   268-271 VPIN_IN with field 0..3 = 13..15 (CFG-014); 272 VPIN_IN 0x00D1 (field 1 illegal, field 0 legal and new:
   CFG-019); 273-275 OSEL_UO_A/B/C with a field >= 20 (CFG-015; 273 also CFG-019); 276, 277 OSEL_UIO_A/B with a field
   15 (CFG-016); 278-281 SHADOW_A / SHADOW_EL on core1, core2 (CFG-012); 282-296 the raw totality OPs (CFG-020 .. 026);
   297 WREG core0 index 5, 298 WREG chip index 1 (CFG-009 unknown); 299 ERR_CLR; 300-314 WREG index 0..4 on core0,
   core1, core2 (all HALTED); 315 ERR_CLR with OP_REJ 0 (chip-0); 316-332 the 17 reserved-bit writes (CFG-036); 333-374
   the 42 unused core0 addresses (CFG-002); 375 ERR_CLR; 376-383 eight pushes into core2's TX FIFO, 384 a ninth (full:
   CFG-028); 385 a pop of core2's empty RX FIFO (CFG-029); 386 ERR_CLR.
   core2 (PC 4 after the WREG sweep), NOP at PC 4 and 5, WRAP 0x0404, START 453 (NOPs from 455): the CFG-004 family
   writes in 460, 462, ... 482 (WRAP 0x0504 in 472)
   (hit in the next row each); 485 WREG PC of core2 (running: CFG-010); 486 MODE SHADOW (running: CFG-013); 487 WPROG
   core2 (running: CFG-027); 488 ERR_CLR.
   core1 (PC 4), PC 4 = 0xFFFF, START 491: refetch 492 (WPROG: "refetch"), trap 493 (WPROG: "trap"); 494 ERR_CLR.
   core0 (PC 4 after the WREG sweep), BE_CTL TX_EN in 499 (a B1 write: first tick 511, delivered: CFG-005), NOP at
   PC 4, WRAP 0x0404, NCO_PER 8.0 written in 502 (restart while HALTED),
   START 503: refetch 504, NOPs from 505; ticks in the running cycles 511, 519, 527, 535, ... A B1 write (CRC_POLY) in
   513: first tick 519, delivered (CFG-005). BE_FMT 0x3C1 in 521 and 0x3C2 in 522 (CRC_W = 15: W = 16 for the OUTCRC 16 below): the tick of 527 sees 0x3C2
   (CFG-006). CRC_XOROUT
   in 534, NCO_PER (restart) in 535, a cycle whose case-5 tick it suppresses; the next tick 543 (CFG-005 suppressed).
   STOP 545; 546 WRAP 0x0504 (PC 4 -> 5); 547 WPROG PC 4 OUTCRC 16, 548 PC 5 PARK; START 550: refetch 551, OUTCRC 552; its CRC
   slots are engine-owned from the tick after 553 on (ticks 556, 564, ...); CRC_INIT written in 560: first tick 564 is
   a CRC slot (CFG-005 engine-owned). STOP 700; 701-706 WPROG PC 6..11: LDI X,#5; CFGW SHIFT_CTL,X; LDI X,#1; LDI Y,#2;
   LDI TR,#3; PARK; 707 WREG PC 6; START 708: refetch 709, PC 6 in 710, CFGW in 711 with the host WCFG SHIFT_CTL 7
   (CFG-007), LDI X in 712 with WREG X (CFG-008 X), LDI Y in 713 with WREG Y, LDI TR in 714 with WREG TR. STOP core2
   716, core0 717; 719 ERR_CLR; 720-781 the CFG-001 sweep (core0 22 addresses, core1 and core2 20 each). *)
let raw t a d = { Model.typ = t; addr = a; data = d }

let cfg001_vals =
  [ (0x00, 0x0001); (0x01, 0x0001); (0x02, 0x0400); (0x03, 0x0001); (0x04, 0x0200); (0x05, 0x0001); (0x06, 0x0001); (0x08, 0x0001);
    (0x09, 0x1234); (0x0A, 0x1234); (0x0B, 0x1234); (0x0C, 0x1234); (0x0D, 0x0001); (0x0E, 0x0001); (0x10, 0x0F00); (0x11, 0x0001);
    (0x12, 0x0001); (0x13, 0x0001); (0x14, 0x0016); (0x15, 0x0001); (0x18, 0x0010); (0x19, 0x0101) ]

let sweep001 = List.concat_map (fun u -> List.filter_map (fun (a, d) -> if u = 0 || (a <> 0x18 && a <> 0x19) then Some (B.wcfg u a d) else None) cfg001_vals) cores
let clr = B.wreg 3 0 1

let s_a =
  stim ~len:800
    (seq 256
       [ B.wcfg 0 0x12 0x0002; B.wcfg 3 0 0x0002; clr; B.wcfg 0 0x12 0x0000; B.wcfg 3 0 0x0C41; B.wcfg 3 1 0x18A4; B.wcfg 3 2 0x0007;
         B.wcfg 3 3 0x4321; B.wcfg 3 4 0x8765; B.wcfg 3 5 0x0000; B.wcfg 3 6 0x1234; B.wcfg 0 0x12 0x0002; B.wcfg 0 0x11 0x000D;
         B.wcfg 0 0x11 0x00E0; B.wcfg 0 0x11 0x0F00; B.wcfg 0 0x11 0xD000; B.wcfg 0 0x11 0x00D1; B.wcfg 3 0 0x0325; B.wcfg 3 1 0x03E0;
         B.wcfg 3 2 0x0019; B.wcfg 3 3 0x000F; B.wcfg 3 4 0xF000; B.wcfg 1 0x18 0x0010; B.wcfg 1 0x19 0x0101; B.wcfg 2 0x18 0x0010;
         B.wcfg 2 0x19 0x0101; raw 7 0 0; raw 2 0x000 0; raw 2 0x107 0; raw 2 0x302 0; raw 2 0x011 0; raw 2 0x001 5; raw 0 0x300 0x2500;
         raw 3 0x300 1; raw 4 0x300 0; raw 1 0x040 0; raw 3 0x001 5; raw 4 0x001 0; raw 4 0x000 7; raw 5 0x001 1; raw 5 0x000 0;
         B.wreg 0 5 0; B.wreg 3 1 0; clr ]
     @ seq 300 (List.concat_map (fun u -> [ B.wreg u 0 0x0101; B.wreg u 1 0x0202; B.wreg u 2 0x0303; B.wreg u 3 0x0004; B.wreg u 4 0x0007 ]) cores)
     @ seq 315
         [ clr; B.wcfg 2 0x00 0xC001; B.wcfg 2 0x01 0xFFE1; B.wcfg 2 0x03 0xFF01; B.wcfg 2 0x05 0xFF01; B.wcfg 2 0x06 0xFF0D; B.wcfg 2 0x08 0xFFE0;
           B.wcfg 2 0x0D 0xFC00; B.wcfg 2 0x0E 0xFFFE; B.wcfg 2 0x12 0xFFF0; B.wcfg 2 0x13 0xFFC0; B.wcfg 2 0x14 0xFFC5; B.wcfg 2 0x15 0xFFFE;
           B.wcfg 0 0x18 0xFFE0; B.wcfg 3 0 0x8000; B.wcfg 3 1 0x8000; B.wcfg 3 2 0xFFE0; B.wcfg 3 5 0xFFFE ]
     @ seq 333 (List.map (fun a -> B.wcfg 0 a 0xFFFF) unused_addrs)
     @ seq 375 ([ clr ] @ List.init 9 (fun k -> B.push 2 (0x100 + k)) @ [ B.pop 2; clr ])
     @ seq 450 [ B.wprog 2 4 0x2500; B.wprog 2 5 0x2500; B.wcfg 2 0x10 0x0404; B.ctrl 2 1 ]
     @ [ (460, B.wcfg 2 0x00 0x0002); (462, B.wcfg 2 0x01 0x0002); (464, B.wcfg 2 0x02 0x0400); (466, B.wcfg 2 0x04 0x0300); (468, B.wcfg 2 0x06 0x0000);
         (470, B.wcfg 2 0x0E 0x0001); (472, B.wcfg 2 0x10 0x0504); (474, B.wcfg 2 0x11 0x0001); (476, B.wcfg 2 0x12 0x0001); (478, B.wcfg 2 0x13 0x0001);
         (480, B.wcfg 2 0x14 0x0010); (482, B.wcfg 2 0x15 0x0001); (485, B.wreg 2 3 0x10); (486, B.ctrl 2 6); (487, B.wprog 2 5 0x2500); (488, clr);
         (490, B.wprog 1 4 0xFFFF); (491, B.ctrl 1 1); (492, B.wprog 1 3 0x2500); (493, B.wprog 1 5 0x2500); (494, clr);
         (499, B.wcfg 0 0x08 0x0001); (500, B.wprog 0 4 0x2500); (501, B.wcfg 0 0x10 0x0404); (502, B.wcfg 0 0x02 0x0800); (503, B.ctrl 0 1); (513, B.wcfg 0 0x09 0x1234);
         (521, B.wcfg 0 0x0D 0x03C1); (522, B.wcfg 0 0x0D 0x03C2); (534, B.wcfg 0 0x0B 0x00FF); (535, B.wcfg 0 0x02 0x0800); (545, B.ctrl 0 2); (546, B.wcfg 0 0x10 0x0504);
         (547, B.wprog 0 4 0xD20F); (548, B.wprog 0 5 0x6500); (550, B.ctrl 0 1); (560, B.wcfg 0 0x0A 0x0001);
         (700, B.ctrl 0 2) ]
     @ seq 701 [ B.wprog 0 6 0x8005; B.wprog 0 7 0xD000; B.wprog 0 8 0x8001; B.wprog 0 9 0x8802; B.wprog 0 10 0x9003; B.wprog 0 11 0x6500; B.wreg 0 3 6; B.ctrl 0 1 ]
     @ [ (711, B.wcfg 0 0x00 0x0007); (712, B.wreg 0 0 0x1111); (713, B.wreg 0 1 0x2222); (714, B.wreg 0 2 0x3333); (716, B.ctrl 2 2); (717, B.ctrl 0 2); (719, clr) ]
     @ seq 720 sweep001)

(* ---- stimulus cfg-b: packet phases (CFG-041, CFG-042) ----
   core0: BE_PINS 0x34 (VP_A 0, VP_B 1, DIFF, PKT_MODE), TX_EN, NCO_PER 8.0 (256-258), PC 0 CTL PKT_TX_START, PC 1
   PARK; START 270: refetch 271, CTL 272, the request pending from 273 to the first tick (running cycle 278); BE_PINS
   0x14 (PKT_MODE 0) in 274 (CFG-042). core1: the same configuration (261-265), START 280: CTL 282, applied at the tick
   of 288 (TX_PH <- SYNC, eight SYNC slots); BE_PINS 0x35 (VP_A 0 -> 1 only) in 300 (CFG-041 transmit). core2: the
   receive configuration Pusb.pkt_cfg (286-293), PARK (294), START 296; a DATA0 packet (payload 0 1 2 3) from t0 = 400;
   BE_PINS 0x38 (VP_B 1 -> 2 only) in t0 + 700, inside the payload (RX_PH PAYLOAD; CFG-041 receive). *)
let b_t0 = 400
let b_st = Pusb.packet_states (Pusb.data 0xC3 [ 0; 1; 2; 3 ])

let s_b =
  let line = Pusb.v_of_states ~t0:b_t0 ~p:Pusb.p_usb b_st in
  stim ~len:1300 ~vs:(fun c -> if c < 2 then 0 else line c)
    (seq 256 [ B.wcfg 0 0x13 0x34; B.wcfg 0 0x08 0x01; B.wcfg 0 0x02 0x0800; B.wprog 0 0 0xD184; B.wprog 0 1 0x6500;
               B.wcfg 1 0x13 0x34; B.wcfg 1 0x08 0x01; B.wcfg 1 0x02 0x0800; B.wprog 1 0 0xD184; B.wprog 1 1 0x6500 ]
     @ [ (270, B.ctrl 0 1); (274, B.wcfg 0 0x13 0x14); (280, B.ctrl 1 1) ]
     @ cfgs 2 286 (Pusb.pkt_cfg ())
     @ [ (294, B.wprog 2 0 0x6500); (296, B.ctrl 2 1); (300, B.wcfg 1 0x13 0x35); (b_t0 + 700, B.wcfg 2 0x13 0x38) ])

(* ---- stimulus cfg-c (fix 3, 2026-11-22; review Y3, 3.8, 3.12-3.14): every rejected OP right after an ERR_CLR, so
   that OP_REJ rises at it (isa line 1123: OP_REJ is chip-wide and sticky, cleared only by WREG ERR_CLR) ----
   256 OSEL_UO_A 0x0C41 (accepted: OSEL_UO.1 = code 2, core0 vp1); then for k = 0, 1, ...: ERR_CLR in 258 + 2k and the
   k-th OP of [cfgc_ops] in 259 + 2k: k 0 VPIN_OD core0 vp1 while OSEL_UO.1 selects it (CFG-018); 1-4 VPIN_IN with field
   0..3 = 13..15 (CFG-014 f0-f3); 5 VPIN_IN 0x00D1 (CFG-019: field 0 legal and new against the reset value 0); 6-8
   OSEL_UO_A/B/C with a field >= 20 (CFG-015); 9, 10 OSEL_UIO_A/B with a field 15 (CFG-016); 11-14 SHADOW_A / SHADOW_EL
   on core1 and core2 (CFG-012); 15-29 the 15 raw totality OPs of cfg-a (CFG-020 .. 026); 30 WREG core0 index 5, 31
   WREG chip index 1 (CFG-009); 32 a pop of core2's empty RX FIFO (CFG-029); 33-74 the 42 unused core0 addresses
   (CFG-002: 0x07 in 325, 0x0F in 327, 0x3F in 407). Then 420, 421 WPROG core2 NOP, PARK; START core2 422 (PARK from
   425); ERR_CLR 426, MODE SHADOW of the running core2 427 (CFG-013); ERR_CLR 428, WREG PC of core2 429 (CFG-010);
   ERR_CLR 430, WPROG core2 431 (CFG-027 running); 434 WPROG core1 PC 0 = 0xFFFF; START core1 436: refetch 437 (ERR_CLR),
   trap 438 (WPROG core1: CFG-027 trap; ILL <- 1, HALTED from 439, isa line 2349); ERR_CLR 440; 442 WREG core1 FLAG_CLR
   with bit 2 (ILL 1 -> 0: CFG-009 c1-4); STOP core2 445. *)
let cfgc_ops =
  [ B.wcfg 0 0x12 0x0002; B.wcfg 0 0x11 0x000D; B.wcfg 0 0x11 0x00E0; B.wcfg 0 0x11 0x0F00; B.wcfg 0 0x11 0xD000; B.wcfg 0 0x11 0x00D1;
    B.wcfg 3 0 0x0325; B.wcfg 3 1 0x03E0; B.wcfg 3 2 0x0019; B.wcfg 3 3 0x000F; B.wcfg 3 4 0xF000;
    B.wcfg 1 0x18 0x0010; B.wcfg 1 0x19 0x0101; B.wcfg 2 0x18 0x0010; B.wcfg 2 0x19 0x0101;
    raw 7 0 0; raw 2 0x000 0; raw 2 0x107 0; raw 2 0x302 0; raw 2 0x011 0; raw 2 0x001 5; raw 0 0x300 0x2500; raw 3 0x300 1; raw 4 0x300 0;
    raw 1 0x040 0; raw 3 0x001 5; raw 4 0x001 0; raw 4 0x000 7; raw 5 0x001 1; raw 5 0x000 0;
    B.wreg 0 5 0; B.wreg 3 1 0; B.pop 2 ]
  @ List.map (fun a -> B.wcfg 0 a 0xFFFF) unused_addrs

let s_c =
  stim ~len:460
    ([ (256, B.wcfg 3 0 0x0C41) ]
     @ List.concat (List.mapi (fun k o -> [ (258 + (2 * k), clr); (259 + (2 * k), o) ]) cfgc_ops)
     @ [ (420, B.wprog 2 0 0x2500); (421, B.wprog 2 1 0x6500); (422, B.ctrl 2 1); (426, clr); (427, B.ctrl 2 6); (428, clr); (429, B.wreg 2 3 0x10);
         (430, clr); (431, B.wprog 2 5 0x2500); (434, B.wprog 1 0 0xFFFF); (436, B.ctrl 1 1); (437, clr); (438, B.wprog 1 5 0x2500); (440, clr);
         (442, B.wreg 1 4 0x0004); (445, B.ctrl 2 2) ])

(* ---- stimulus cfg-d (fix 3, 2026-11-22; review Y4, 3.9-3.11): a consumer of the written field in the cycles or at
   the tick that decide ----
   core0 (VPIN_IN 0x3210, V bit 0 = 1 and bit 1 = 0; BE_CTL TX_EN; NCO_PER 8.0; T_CFG k_T 2; START 300: PC p in
   302 + p): 0 INB vp0 (ISR 1, ISR_CNT 1); 1 INB vp1 (303), host SHIFT_CTL 0x0200 (ISR_DIR MSB-first) in 303: the INB
   of 303 inserts LSB-first (ISR stays 1; MSB-first would give 2); 2 INB vp1 (304): MSB-first, ISR 2 (LSB-first would
   leave 1): CFG-004 SHIFT_CTL in 304; 3 INB vp0 (305), host VPIN_IN 0x3211 (vp0 <- pad 1) in 305: inserts pad 0 = 1
   (ISR 5); 4 INB vp0 (306): inserts pad 1 = 0 (ISR 10, not 11): CFG-004 VPIN_IN in 306; 5 OUTB vp2 (307), host
   BE_PINS 0x0002 (VP_A 0 -> 2) in 307: a direct write (TXHOLD stays empty, isa 4.9 step 3: VP_A as held in the retire
   cycle); 6 OUTB vp2 (308): the engine's TX vpin, TXHOLD valid after: CFG-004 BE_PINS in 308; 7 LDI TR,#10; 8 DELAY
   (e 310, k_T 2: PS 1, 2, 3 after 310-312, T 9 and PS 0 after 313); host T_CFG 0 in 314: T stays 9 after 314 (the old
   unit counts in the write cycle, PS cleared, isa 7.8.3), with k_T 0 the stall of 315 counts a unit: T 8 after 315:
   CFG-004 T_CFG in 315; 9 NOP; 10 PARK.
   core1 (BE_CTL TX_EN, CRC_XOROUT 0xFFFF, NCO_PER 4.0; START 340: ticks in 344, 348, ...): 0 LDI OSR,#0x7FF (342); 1
   OUTB vp0 (343: TXHOLD <- 1 with VP_A 0 as held), host BE_PINS 0x0001 (VP_A 0 -> 1) in 343: the tick of 344 emits
   the bit on vp1 (out[1] 0 -> 1): CFG-005 delivered in 344; 2 OUTCRC 1 (344); host BE_PINS 0x0002 in 345; 3 NOP; 4
   OUTB vp2 (346: TXHOLD <- 1, VP_A 2 as held); the tick of 348 latches the OUTCRC and its first (only) CRC slot,
   engine-owned, emits bit 0 of CRC_R XOR XOROUT = 1 on vp2 (out[2] 0 -> 1): CFG-005 engine-owned in 348; 5 PARK; host
   BE_PINS 0x0003 in 349; host NCO_PER_L 0x0400 in 352, a cycle whose case-5 tick it suppresses (ACC 768 before); the
   next tick, 356, is a data slot that emits TXHOLD on vp3 (out[3] 0 -> 1): CFG-005 suppressed in 356.
   core2 (BE_CTL TX_EN, NCO_PER 4.0; START 380: ticks in 384, 388, ...): host BE_PINS 0x0001 in 381 (refetch); 0 LDI
   OSR,#0x7FF (382); 1 OUTB vp1 (383: TXHOLD <- 1, VP_A 1 as held), host BE_PINS 0x0002 in 383, the second write with
   no tick between; the tick of 384 emits on vp2 (out[2] 0 -> 1; the first value would drive vp1): CFG-006 in 384; 2
   PARK. Added after run r2: host NCO_PER_L 0x0100 of core2 (running, PARK) in 390: a restart, ACC 0 after; in 391
   s = 0 + 256 >= 256 with the new P = 1.0 (a tick), < 1024 with the old P = 4.0 (none): CFG-004 NCO_PER in 391. *)
let s_d =
  stim ~len:420 ~vs:(fun c -> if c < 2 then 0 else 1)
    (prog 0 0 256 [ 0xC500; 0xC520; 0xC520; 0xC500; 0xC500; 0xC440; 0xC440; 0x900A; 0x6520; 0x2500; 0x6500 ]
     @ seq 267 [ B.wcfg 0 0x11 0x3210; B.wcfg 0 0x08 0x0001; B.wcfg 0 0x02 0x0800; B.wcfg 0 0x01 0x0002 ]
     @ prog 1 0 274 [ 0x9FFF; 0xC400; 0xD200; 0x2500; 0xC440; 0x6500 ]
     @ prog 2 0 280 [ 0x9FFF; 0xC420; 0x6500 ]
     @ seq 283 [ B.wcfg 1 0x08 0x0001; B.wcfg 1 0x0B 0xFFFF; B.wcfg 1 0x02 0x0400; B.wcfg 2 0x08 0x0001; B.wcfg 2 0x02 0x0400 ]
     @ [ (300, B.ctrl 0 1); (303, B.wcfg 0 0x00 0x0200); (305, B.wcfg 0 0x11 0x3211); (307, B.wcfg 0 0x13 0x0002); (314, B.wcfg 0 0x01 0x0000);
         (340, B.ctrl 1 1); (343, B.wcfg 1 0x13 0x0001); (345, B.wcfg 1 0x13 0x0002); (349, B.wcfg 1 0x13 0x0003); (352, B.wcfg 1 0x02 0x0400);
         (380, B.ctrl 2 1); (381, B.wcfg 2 0x13 0x0001); (383, B.wcfg 2 0x13 0x0002); (390, B.wcfg 2 0x02 0x0100) ])

(* ---- stimulus cfg-e (fix 4, 2026-11-22; ruling 69, review 3.9): CFG-004 consumers of the families NCO_H, NCO_CTL,
   VPIN_OD, OSEL_UO, OSEL_UIO and LISTEN, each written in t with its consumer acting by the old value in t and by the
   new one in t+1 (hit in t+1) ----
   V bit 4 = 1 from counter 2 (LISTEN = LISTEN_EN AND V[4], LISTEN_EN 1 from reset). Chip OSEL_UO_A 0x0001 in 290
   (uo pad 0 = code 1, core0 vp0). core0 (START 300): 0 SETX mask 3 = 1 (302: vp0 out 1 oe 1, vp1 out 0 oe 1); 1 PARK.
   Chip LISTEN_CTL 0 in 310: uo_out[0] = out AND oe AND gate is 0 in 310 (LISTEN) and 1 from 311: LISTEN in 311. Chip
   OSEL_UO_A 0 in 320: uo_out[0] 1 in 320 (code 1), 0 from 321 (code 0): OSEL_UO in 321. Chip OSEL_UIO_A 0x0001 in 330
   (uio pad 0 = core0 vp0): uio_oe[0], uio_out[0] 0 in 330, 1 from 331: OSEL_UIO in 331. Host VPIN_OD of core0 0x0001
   in 340 (no uo pad selects vp0): uio_oe[0] 1 in 340, eoe = oe AND NOT out = 0 from 341 (uio_out 0): VPIN_OD in 341.
   core1 (NCO_PER 8.0, NCO_H 3.0; START 350): 0, 1 WAIT ALWAYS,ANC (anchors in 352, 353); 2 PARK; host NCO_H_L 0x0200
   in 352: ACC 0x800 - 0x300 after 352, 0x800 - 0x200 after 353: NCO_H in 353.
   core2 (generic receive: BE_CTL RX_EN, BE_PINS VP_B 1, VPIN_IN INSEL1 = 5; NCO_PER 0x0880 (no ACC value of the
   normal update is p / 2 = 0x440); START 360): 0 PARK; V bit 5 toggles every cycle from 370 to 380 (a VP_B
   transition in each cycle 371-380); host NCO_CTL 0x0001 (CLKREC_EN, CLKREC_ADV 0) in 375: the normal ACC update in
   375, the re-phase ACC = min(p / 2, p - 256) = 0x440 in 376 (isa 6.11): NCO_CTL in 376 *)

let s_e =
  let vs c = (b2i (c >= 2) lsl 4) lor (b2i (c >= 370 && c <= 380 && (c - 370) land 1 = 1) lsl 5) in
  stim ~len:400 ~vs
    (prog 0 0 256 [ 0xCA31; 0x6500 ] @ prog 1 0 258 [ 0x4510; 0x4510; 0x6500 ] @ prog 2 0 261 [ 0x6500 ]
     @ seq 270 [ B.wcfg 1 0x02 0x0800; B.wcfg 1 0x04 0x0300; B.wcfg 2 0x02 0x0880; B.wcfg 2 0x08 0x0002; B.wcfg 2 0x13 0x0004; B.wcfg 2 0x11 0x0050 ]
     @ [ (290, B.wcfg 3 0 0x0001); (300, B.ctrl 0 1); (310, B.wcfg 3 5 0x0000); (320, B.wcfg 3 0 0x0000); (330, B.wcfg 3 3 0x0001);
         (340, B.wcfg 0 0x12 0x0001); (350, B.ctrl 1 1); (352, B.wcfg 1 0x04 0x0200); (360, B.ctrl 2 1); (375, B.wcfg 2 0x06 0x0001) ])

(* ---- stimulus cfg-f (fix 4, 2026-11-22; ruling 69, review 3.9 and CFG-041 DISAGREE low) ----
   core0 (packet receive configuration Pusb.pkt_cfg: pair D+ = V bit 0, D- = V bit 1, SE0_MIN 22; START 300): 0 PARK;
   the line is J (V 0b10) from counter 2, SE0 (0b00) in 320-349; host PKT_CFG 4 in 330 (SE0_CNT about 10): EOPQ stays
   0 in 330 (22 cycles not yet seen), and is 1 after 331 (at least 4 seen): CFG-004 PKT_CFG in 331.
   core1 (BE_CTL TX_EN, BE_FMT CRC_W 15, NCO P = 1.0; START 301): 0 OUTCRC 16 (303; its generic CRC phase, TX_PH 3,
   from the tick of 304 on); 1 PARK; host BE_PINS 0x0001 (VP_A 0 -> 1) in 308 inside that phase, PKT_MODE 0: the old
   CFG-041 transmit only (the bin is about a packet transmit) *)
let s_f =
  let vs c = if c < 2 then 0 else if c >= 320 && c <= 349 then 0 else 2 in
  stim ~len:380 ~vs
    (prog 0 0 256 [ 0x6500 ] @ prog 1 0 257 [ 0xD20F; 0x6500 ] @ cfgs 0 260 (Pusb.pkt_cfg ())
     @ seq 270 [ B.wcfg 1 0x08 0x0001; B.wcfg 1 0x0D 0x03C0 ]
     @ [ (300, B.ctrl 0 1); (301, B.ctrl 1 1); (308, B.wcfg 1 0x13 0x0001); (330, B.wcfg 0 0x14 4) ])

(* ---- stimuli b1-* (fix 4, 2026-11-22; ruling 69, review 3.10, 3.11): CFG-005 and CFG-006 consumers of the B1 fields
   BE_CTL, CRC_INIT, CRC_RESID, CRC_POLY, CRC_XOROUT and BE_FMT, one stimulus each, core0 only, NCO_PER 8.0: START 300,
   ticks in 308, 316, 324, ... (as cfg-b: START 270, tick 278). In each, a write in t used at the first tick >= t+1
   (CFG-005) and later two writes with no tick between, the last one used (CFG-006).
   b1-ctl (BE_PINS VP_B 1, VPIN_IN INSEL1 1: VP_B = V bit 1, high to 325, low from 326; PARK): BE_CTL 0x0002 (RX_EN) in
   310: the tick of 316 samples RXBIT <- 1 (RX_EN 0 would keep 0): delivered 316; BE_CTL 0 in 330, 0x0002 in 331: the
   tick of 332 samples RXBIT <- 0 (the first value would keep 1): CFG-006 332.
   b1-init (BE_FMT CRC_W 15, CRC_INIT 0x1234; 0 CTL CRC_INIT (302); 1-7 NOP; 8 CTL CRC_INIT (310); 9 PARK): CRC_INIT
   0xABCD in 304: CRC_R <- 0xABCD at 308: delivered 308; 0x5555 in 312, 0x0F0F in 313: CRC_R <- 0x0F0F at 316: CFG-006
   316.
   b1-resid (BE_FMT CRC_W 15, CRC_INIT 0x1234; 0-7 NOP; 8 CTL CRC_INIT (310); 9-15 NOP; 16 CTL CRC_INIT (318); 17 PARK):
   CRC_RESID 0x1234 in 312: CRC_OK <- 1 at the CRC_INIT tick 316 (CRC_RESID 0 would give 0): delivered 316; 0 in 320,
   0x1234 in 321: CFG-006 324.
   b1-poly (BE_FMT CRC_W 15, CRC_INIT 0xC000, CRC_POLY 0x1021, BE_PINS VP_B 1, VPIN_IN INSEL1 1, V bit 1 low to 324 and
   high from 325; 0-7 NOP; 8 CTL CRC_INIT (310: CRC_R 0xC000 at 316, receive off); 9 PARK): BE_CTL 0x0012 (RX_EN,
   CRC_EN) in 317, CRC_POLY 0x8005 in 318: the receive data bit 0 of 324 gives CRC_R 0x8000 XOR 0x8005 (0x1021 would
   give 0x9021): delivered 324; CRC_POLY 0x1021 in 326, 0x0003 in 327: data bit 1 at 332 on CRC_R 0x0005: 0x000A XOR
   0x0003: CFG-006 332.
   b1-xor (BE_CTL TX_EN, VP_A 0; 0 OUTCRC 1 (302); 1-8 NOP; 9 OUTCRC 1 (311); 10 PARK): CRC_XOROUT 1 in 304: the
   first (only) CRC slot of 308, engine-owned, emits bit 0 of CRC_R XOR XOROUT = 1 on vp0 (0 with XOROUT 0):
   engine-owned 308; XOROUT 0 in 313, 1 in 314: the slot of 316 emits by the last value: CFG-006 316.
   b1-fmt, first design (replaced after run r3, see s_b1fmt) (BE_CTL TX_EN, BE_FMT 0x0040 (W 2, CRC_MSB_OUT 0), CRC_INIT 2; 0 CTL CRC_INIT (302: CRC_R 2 at 308); 1-6
   NOP; 7 OUTCRC 2 (309); 8-22 NOP; 23 CTL CRC_INIT (325: CRC_R 2 at 332); 24-30 NOP; 31 OUTCRC 2 (333); 32 PARK):
   BE_FMT 0x0060 (CRC_MSB_OUT 1) in 311: the first CRC slot of 316 emits bit W-1 = 1 of CRC_R (bit 0 = 0 with the old
   value): engine-owned 316; BE_FMT 0x0040 in 335, 0x0060 in 336: the slot of 340 emits 1: CFG-006 340. *)
let nops n = List.init n (fun _ -> 0x2500)
(* corrected after run r1 of docs/plans/w4-n-pred4 (stimulus error, no expectation changed): b1-fmt's 33 program words
   from 256 ran into the set-up OPs from 280 (r1: Invalid_argument "Pv.stim: two OPs at one counter"); a program longer
   than 24 words now ends in 278 (wrong: it then starts before 256, inside the post-reset scrub, where its WPROGs are
   refused; found after run r4cd; no stimulus of this batch now has more than 24 words: b1-fmt was redesigned) *)
let b1s ?(vs = fun _ -> 0) pw setup ops =
  stim ~len:360 ~vs (prog 0 0 (min 256 (279 - List.length pw)) pw @ seq 280 (B.wcfg 0 0x02 0x0800 :: setup) @ [ (300, B.ctrl 0 1) ] @ ops)
let s_b1ctl = b1s ~vs:(fun c -> if c >= 2 && c <= 325 then 2 else 0) [ 0x6500 ] [ B.wcfg 0 0x13 0x0004; B.wcfg 0 0x11 0x0010 ] ([ (310, B.wcfg 0 0x08 0x0002); (330, B.wcfg 0 0x08 0); (331, B.wcfg 0 0x08 0x0002) ])
let s_b1init =
  b1s ([ 0xD181 ] @ nops 7 @ [ 0xD181; 0x6500 ]) [ B.wcfg 0 0x0D 0x03C0; B.wcfg 0 0x0A 0x1234 ]
    ([ (304, B.wcfg 0 0x0A 0xABCD); (312, B.wcfg 0 0x0A 0x5555); (313, B.wcfg 0 0x0A 0x0F0F) ])
let s_b1resid =
  b1s (nops 8 @ [ 0xD181 ] @ nops 7 @ [ 0xD181; 0x6500 ]) [ B.wcfg 0 0x0D 0x03C0; B.wcfg 0 0x0A 0x1234 ]
    ([ (312, B.wcfg 0 0x0C 0x1234); (320, B.wcfg 0 0x0C 0); (321, B.wcfg 0 0x0C 0x1234) ])
let s_b1poly =
  b1s ~vs:(fun c -> if c >= 325 then 2 else 0) (nops 8 @ [ 0xD181; 0x6500 ])
    [ B.wcfg 0 0x0D 0x03C0; B.wcfg 0 0x0A 0xC000; B.wcfg 0 0x09 0x1021; B.wcfg 0 0x13 0x0004; B.wcfg 0 0x11 0x0010 ]
    ([ (317, B.wcfg 0 0x08 0x0012); (318, B.wcfg 0 0x09 0x8005); (326, B.wcfg 0 0x09 0x1021); (327, B.wcfg 0 0x09 0x0003) ])
let s_b1xor =
  b1s ([ 0xD200 ] @ nops 8 @ [ 0xD200; 0x6500 ]) [ B.wcfg 0 0x08 0x0001 ]
    ([ (304, B.wcfg 0 0x0B 0x0001); (313, B.wcfg 0 0x0B 0); (314, B.wcfg 0 0x0B 0x0001) ])
(* b1-fmt redesigned after run r3 (2026-11-22): the first design (BE_CTL TX_EN, BE_FMT 0x0040 -> 0x0060 before the
   latching tick of an OUTCRC 2 with CRC_R = 2: the first CRC slot of 316 / 340 emits bit W-1 = 1 by CRC_MSB_OUT 1)
   never hit in r3 (raw/r3-20261122194905.txt lines 798-799: CFG-005 engine-owned want 319, CFG-006 want 343, both
   never), while the same OUTCRC path with CRC_XOROUT (b1-xor) is OK. Cause (found after run r4cd, the same error as
   the first REF stimuli): b1s put the 33 words from counter 246, so words 0-9 (the CTL CRC_INIT and the first OUTCRC)
   were written during the post-reset scrub (counters 0-255, isa 3.13: host operations refused) and never reached the
   program memory; a stimulus error of commit 32962f5, not a model or predicate finding. The BE_FMT case is now shown by its CRC_W field at a CRC_INIT
   application (engine off, as b1-init): BE_FMT 0x00C0 (W 4) and CRC_INIT 0x00FF set up; 0 CTL CRC_INIT (302); 1-7
   NOP; 8 CTL CRC_INIT (310); 9 PARK; BE_FMT 0x01C0 (W 8) in 304: CRC_R <- 0x00FF at the tick of 308 (W 4 would give
   0x000F): delivered 308; BE_FMT 0x00C0 in 312 and 0x0040 (W 2) in 313: CRC_R <- 0x0003 at 316: CFG-006 316
   (corrected after run r5cd: CFG-006 is not also in 308, see the expectation) *)
let s_b1fmt =
  b1s ([ 0xD181 ] @ nops 7 @ [ 0xD181; 0x6500 ]) [ B.wcfg 0 0x0D 0x00C0; B.wcfg 0 0x0A 0x00FF ]
    ([ (304, B.wcfg 0 0x0D 0x01C0); (312, B.wcfg 0 0x0D 0x00C0); (313, B.wcfg 0 0x0D 0x0040) ])
(* b1-fmt-out (added after run r5cd, 2026-11-22): the first b1-fmt design's CFG-005 half, now with a 9-word program
   from 256 (after the scrub): BE_CTL TX_EN, BE_FMT 0x0040 (W 2, CRC_MSB_OUT 0), CRC_INIT 2 set up; 0 CTL CRC_INIT
   (302: CRC_R <- 2 at the tick of 308); 1-6 NOP; 7 OUTCRC 2 (309); 8 PARK; BE_FMT 0x0060 (CRC_MSB_OUT 1) in 311: the
   tick of 316 latches the OUTCRC and its first CRC slot emits bit W-1 = 1 of CRC_R (bit 0 = 0 with the old value),
   engine-owned, as the first CRC slot of b1-xor: CFG-005 engine-owned 316 *)
let s_b1fmtout =
  b1s ([ 0xD181 ] @ nops 6 @ [ 0xD201; 0x6500 ]) [ B.wcfg 0 0x08 0x0001; B.wcfg 0 0x0D 0x0040; B.wcfg 0 0x0A 0x0002 ] [ (311, B.wcfg 0 0x0D 0x0060) ]

(* ---- stimulus cfg-x3 (fix 4, review 3.14 low X3 notes): raw OPs with two causes each, every one right after an
   ERR_CLR (OP_REJ rises at it): k-th OP in 259 + 2k: 0 core-control unit 0 low 0x10 (sub0 and addr74); 1 unit 0 low 0,
   data 3 (sub0 and data); 2 chip low 0x17 (chip-sub and addr74); 3 unit 1 low 8, data 1 (sub7-15 and data); 4 type 3
   core field 3 low 1 (CFG-022 and the addr cause of CFG-025); 5 type 4 core field 3 data 5 (CFG-022 and the data
   cause); 6 type 4 unit 0 low 1 data 5 (type4-addr and type4-data); 7 type 5 addr 1 data 0 (addr and data0). With
   exclusive labels none of these counts *)
let s_x3 =
  stim ~len:290
    (List.concat
       (List.mapi (fun k o -> [ (258 + (2 * k), clr); (259 + (2 * k), o) ])
          [ raw 2 0x010 0; raw 2 0x000 3; raw 2 0x317 0; raw 2 0x108 1; raw 3 0x301 0; raw 4 0x300 5; raw 4 0x001 5; raw 5 0x001 0 ]))

(* ---- stimuli of fix 5 (2026-11-23; review docs/plans/w4-n-pred3-review/review.md 2.2-2.4, 2.6, ruling 80), each the
   situation of a review item; written before the predicates were changed ----
   cfg-g (2.2, CORE_OPT reachable): core1 0 FAIL #1 (0x65C1), 1 FAIL #2 (0x65C2), 2 PARK; START 300: PC 0 in 302, PC
   1 in 303. Host WCFG core1 CORE_OPT (0x15) = 1 (HALT_ON_DIV) in 302 = t: FAIL #1 retires in t, the empty latch takes
   its FW entry, HALT_ON_DIV as held is 0: core1 runs on (the old value acts; 1 would halt it from t+1, isa 2.13 /
   line 2365). Clear-latch OP in 303 = t+1: FAIL #2 retires, the latch cleared by the OP of t+1 takes its entry (isa
   8.9.3), HALT_ON_DIV as held is 1: core1 HALTED from 304 (the new value acts; 0 would leave it running): CFG-004
   CORE_OPT in 303. *)
let s_g = stim ~len:330 (prog 1 0 256 [ 0x65C1; 0x65C2; 0x6500 ] @ [ (300, B.ctrl 1 1); (302, B.wcfg 1 0x15 0x0001); (303, B.clear_latch) ])

(* cfg-h (2.3 a, the two-write idiom of isa 7.6): core0 0 PARK, START 300 (P = 1.0 from reset); host NCO_PER_L 0x0800
   in 310 (a restart: ACC 0 after) and NCO_PER_H 0 in 311 (a second restart, which suppresses the tick of 311): the
   tick monitor of 311 is 0 under either P, so no NCO_PER consumer acts in 311 (the old reading counted it: 0 = the
   new-P prediction, 1 = the old-P prediction) *)
let s_h = stim ~len:330 (prog 0 0 256 [ 0x6500 ] @ [ (300, B.ctrl 0 1); (310, B.wcfg 0 0x02 0x0800); (311, B.wcfg 0 0x03 0x0000) ])

(* cfg-i (2.3 b, NCO_CTL with DIFF 1): core0 0 PARK; generic receive on a pair: BE_CTL RX_EN (0x0002), BE_PINS 0x0014
   (VP_A vp0, VP_B vp1, DIFF 1, PKT_MODE 0), VPIN_IN 0x0010 (vp0 = V bit 0, vp1 = V bit 1); START 300; NCO_CTL CLKREC_EN
   1 in 305; NCO_PER_L 0x0880 in 306 (restart: ACC 0, 0x100, 0x200, 0x300 after 306-309). The line (V bits 1:0) is J
   (0b10) from counter 2, K (0b01) in 310, SE1 (0b11) in 311-319, J from 320. Host NCO_CTL 0 in 310 = t: J -> K is a
   pair trigger (a new J/K state, isa 6.11), the re-phase by the old CLKREC_EN 1 gives ACC 0x440 after 310. In 311 K ->
   SE1 changes VP_B but is no J/K state: no trigger, the normal update (0x540) under either value; the old reading took
   any VP_B change as the trigger and counted 311 *)
let s_i =
  let vs c = if c < 2 then 0 else if c = 310 then 1 else if c >= 311 && c <= 319 then 3 else 2 in
  stim ~len:340 ~vs
    (prog 0 0 256 [ 0x6500 ] @ seq 257 [ B.wcfg 0 0x08 0x0002; B.wcfg 0 0x13 0x0014; B.wcfg 0 0x11 0x0010 ]
     @ [ (300, B.ctrl 0 1); (305, B.wcfg 0 0x06 0x0001); (306, B.wcfg 0 0x02 0x0880); (310, B.wcfg 0 0x06 0x0000) ])

(* cfg-j (2.3 c, OSEL_UO with code 13): no core runs, the latch stays empty (ATTN 0). Chip OSEL_UO_C (uo_out[6]) 0 ->
   13 (ATTN) in 300 and 13 -> 0 in 310: uo_out[6] is 0 under every value; the old reading compared pad lists of
   different lengths (a pad with select 13 is not in the list) and counted 301 and 311 *)
let s_j = stim ~len:330 [ (300, B.wcfg 3 0x02 13); (310, B.wcfg 3 0x02 0) ]

(* cfg-k (2.6, CFG-042 with TX_EN 0): core0 as in cfg-b without the TX_EN write: BE_PINS 0x34, NCO_PER 8.0, 0 CTL
   PKT_TX_START, 1 PARK; START 270: the request pending from 273; BE_PINS 0x14 (PKT_MODE 1 -> 0) in 274; the tick of
   278 discards the request under either PKT_MODE (packet mode with TX_EN 0 discards it too, isa 6.2.3); the old
   reading counted 278 *)
let s_k =
  stim ~len:300 (seq 256 [ B.wcfg 0 0x13 0x34; B.wcfg 0 0x02 0x0800; B.wprog 0 0 0xD184; B.wprog 0 1 0x6500 ] @ [ (270, B.ctrl 0 1); (274, B.wcfg 0 0x13 0x14) ])

(* cfg-se0 (2.4, CFG-005 / 006 at an SE0 slot after a VP swap): core0 packet transmit on a pair: BE_PINS 0x34 (VP_A
   vp0, VP_B vp1, DIFF 1, PKT_MODE 1), BE_CTL TX_EN, NCO_PER 2.0 (ticks in 302, 304, ...); 0 LDI OSR,#0; 1 CTL
   PKT_TX_START (303: s0 = 304); 2 OUTB vp0 (304: TXHOLD <- 0); 3 PARK. SYNC 304-318 (ends K), s8 = 320 the data bit 0
   (NRZI: J), s9 = 322 finds TXHOLD empty: the underrun abort, seven slots 322-334 holding J (isa 6.12.4), then EOP: SE0
   in 336 and 338, J in 340. Host BE_PINS 0x34 (unchanged) in 334 and 0x31 (VP_A vp1, VP_B vp0: the swap, legal,
   PKT_MODE and DIFF unchanged) in 335, no tick between: the SE0 slot of 336 writes 0 to both pins under either mapping
   (vp1 1 -> 0, vp0 stays 0); the old reading counted it (the new VP_A pin changes) as CFG-005 engine-owned and CFG-006 *)
let s_se0 =
  stim ~len:360
    (prog 0 0 256 [ 0x9800; 0xD184; 0xC400; 0x6500 ] @ seq 260 [ B.wcfg 0 0x13 0x34; B.wcfg 0 0x08 0x0001; B.wcfg 0 0x02 0x0200 ]
     @ [ (300, B.ctrl 0 1); (334, B.wcfg 0 0x13 0x34); (335, B.wcfg 0 0x13 0x31) ])

(* fix 6 (2026-11-23, ruling 87 (d); review docs/plans/w4-n-pred5-review/review.md section 6): one stimulus per fix-5
   condition of CFG-004 that had no red case. Each is green on the predicate and red on a plant that drops or weakens
   that one condition (cfg004_w ~weak).
   cfg-l (NCO_PER "no anchor"): core0 0 NOP, 1 WAIT ALWAYS,ANC (0x4510), 2 PARK; START 300 (refetch 301, NOP 302, the
   anchoring WAIT met in 303, isa 3.5.7); P = 1.0 from reset (a tick in every running cycle). Host NCO_PER_L 0x0800 in
   302 (P 8.0; a restart in t = 302, ACC 0 after, isa 7.6). In t+1 = 303 the anchor makes the tick 0 under either P
   (isa 7.3.1 case 3): no NCO_PER consumer acts there. Without "no anchor" the new-P prediction (0 + 256 < 0x800: no
   tick) equals the tick monitor (0, the anchor) and the old-P prediction (1) differs: the plant counts 303. No other
   NCO_PER write. *)
let s_l = stim ~len:330 (prog 0 0 256 [ 0x2500; 0x4510; 0x6500 ] @ [ (300, B.ctrl 0 1); (302, B.wcfg 0 0x02 0x0800) ])

(* cfg-m (the shared pads_use path, OSEL_UIO): no core runs (ATTN 0); V = 0x10 from counter 2, so LISTEN = LISTEN_EN
   (reset 1) and V[4] is active and uio_oe of an ATTN-selected uio pad is 0 (isa 9.6: uio_oe = not LISTEN for code 13).
   Chip OSEL_UIO_A (uio[0]-uio[3]) 0 -> 0x000D (uio[0] = 13, ATTN) in 300 (next-cycle effect, 301) and back to 0 in 310
   (311): every pad shows 0 under either value. The pads compared are those in both lists (uio[0] with code 13 is in
   neither list of its select), equal under both values: no hit. The fix-4 compare of whole lists (lists of different
   lengths differ) counts 301 and 311; the plant uses it for OSEL_UIO only.
   LISTEN gets no such case: a LISTEN_CTL write changes no output select, so the pad lists under the old and the new
   value have the same keys and the common-key filter keeps every pad; dropping it changes nothing for LISTEN (an
   equivalent plant, which no stimulus can kill). *)
let s_m = stim ~len:330 ~vs:(fun c -> if c >= 2 then 0x10 else 0) [ (300, B.wcfg 3 0x03 0x000D); (310, B.wcfg 3 0x03 0x0000) ]

let expects : P.expect list =
  let a = ex "cfg-a" and b = ex "cfg-b" in
  let f c = P.First (row c) in
  [ a "CFG-001" "c0-0x00" (f 711) (* corrected after g1 (was 720): the host WCFG SHIFT_CTL 7 of 711 (CFG-007) is an accepted write *); a "CFG-001" "c0-0x19" (f 741); a "CFG-001" "c1-0x00" (f 742); a "CFG-001" "c2-0x15" (f 482) (* corrected after g1 (was 781): the CFG-004 CORE_OPT write of 482 *);
    a "CFG-002" "0x07" (f 333); a "CFG-002" "0x0F" P.Never; a "CFG-002" "0x3F" P.Never (* fix 3, corrected (were 334, 374): review Y3 / 3.8, a rising OP_REJ is required; OP_REJ is 1 from 334 to the ERR_CLR of 375 *);
    a "CFG-003" "0x00" (f 260); a "CFG-003" "0x03" (f 263); a "CFG-003" "0x05" (f 265); a "CFG-003" "unused" (f 266);
    a "CFG-004" "SHIFT_CTL" P.Never (* fix 3, corrected (was 461): review Y4 / 3.9, a consumer whose action differs between the old and the new value is required in t and t+1; core2 executes NOPs there, which read no SHIFT_CTL field *); a "CFG-004" "NCO_PER" P.Never (* fix 3, corrected after run r2 (was 465): with the consumer rule the tick of t+1 must differ between the old and the new P; core2's NCO_PER_H is 1 from the reserved-bit write of 318 (0xFF01 stores 0x01), so P is 256.0 before and 260.0 after the write of 464 and no tick is due in 465 under either; the NCO_PER case is in cfg-d (391) *); a "CFG-004" "WRAP" (f 473);
    a "CFG-004" "CORE_OPT" P.Never (* fix 3, corrected (was 483): no consumer of CORE_OPT (HALT_ON_DIV needs a divergence event) *);
    a "CFG-005" "delivered" P.Never; a "CFG-005" "suppressed" P.Never; a "CFG-005" "engine-owned" P.Never;
    a "CFG-006" "-" P.Never (* fix 3, corrected (were 511, 543, 564 and 527): review Y4 / 3.10, 3.11, the tick must use the field so that the old and the new value act differently; BE_CTL, CRC_XOROUT, CRC_INIT and BE_FMT are not used at those ticks of cfg-a (no TXHOLD bit, no CRC slot, no CRC_INIT request) *); a "CFG-007" "-" (f 711);
    a "CFG-008" "X" (f 712); a "CFG-008" "Y" (f 713); a "CFG-008" "TR" (f 714);
    a "CFG-009" "core-unknown" P.Never; a "CFG-009" "chip-unknown" P.Never (* fix 3, corrected (were 297, 298): Y3, OP_REJ is 1 from 266 to 299 *); a "CFG-009" "c0-0" (f 300); a "CFG-009" "c0-3" (f 303);
    a "CFG-009" "c1-4" P.Never (* fix 3, corrected (was 309): review 3.12, FLAG_CLR needs the flag 1 before; core1 has UNDERRUN, OVERRUN and ILL 0 there *); a "CFG-009" "c2-2" (f 312); a "CFG-009" "chip-0" (f 258) (* the ERR_CLR of 258 *);
    a "CFG-010" "-" (f 485); a "CFG-011" "-" (f 258);
    (* fix 3, corrected to Never (were 278, 281, 486, 268, 271, 273, 275, 276, 277, 267, 272, 282-296, 487, 493 and 385):
       review Y3 (3.13, 3.14 and the Y3 rows of CFG-013 to 018, 027, 029), a rising OP_REJ is required (Pv2.rej_rise);
       OP_REJ is already 1 in each of these rows (since 266, 485, 492 and 384); the same cases with an ERR_CLR before
       them are in cfg-c *)
    a "CFG-012" "c1-0x18" P.Never; a "CFG-012" "c2-0x19" P.Never; a "CFG-013" "-" P.Never;
    a "CFG-014" "f0" P.Never; a "CFG-014" "f3" P.Never; a "CFG-015" "A" P.Never; a "CFG-015" "C" P.Never; a "CFG-016" "A" P.Never; a "CFG-016" "B" P.Never;
    a "CFG-017" "-" (f 257); a "CFG-018" "-" P.Never; a "CFG-019" "-" P.Never; a "CFG-020" "-" P.Never;
    a "CFG-021" "sub0" P.Never; a "CFG-021" "sub7-15" P.Never; a "CFG-021" "chip-sub" P.Never; a "CFG-021" "addr74" P.Never; a "CFG-021" "data" P.Never;
    a "CFG-022" "type0" P.Never; a "CFG-022" "type3" P.Never; a "CFG-022" "type4" P.Never; a "CFG-024" "-" P.Never;
    a "CFG-025" "type3-addr" P.Never; a "CFG-025" "type4-addr" P.Never; a "CFG-025" "type4-data" P.Never;
    a "CFG-026" "addr" P.Never; a "CFG-026" "data0" P.Never;
    a "CFG-027" "running" P.Never; a "CFG-027" "refetch" (f 492); a "CFG-027" "trap" P.Never;
    a "CFG-028" "-" (f 384); a "CFG-029" "-" P.Never;
    a "CFG-036" "SHIFT_CTL" (f 316); a "CFG-036" "NCO_CTL" (f 320); a "CFG-036" "SHADOW_A" (f 328); a "CFG-036" "OSEL_UO_C" (f 331); a "CFG-036" "LISTEN_CTL" (f 332);
    a "CFG-037" "0x3A" (P.First 3); a "CFG-037" "0x3B" (P.First 3);
    b "CFG-042" "-" (f 278) (* fix 4, corrected (was 274, the write row): review 3.15 / ruling 69, the request is
       judged at the next tick with the new value: core0's tick of 278 (NCO 8.0 from START 270), where PKT_MODE 0 (the
       new value) discards the PKT_TX_START request (REQ 0 and TX_PH 0 after) *); b "CFG-041" "transmit" (f 300); b "CFG-041" "receive" (f (b_t0 + 700)) ]
  (* fix 3 (2026-11-22): cfg-c and cfg-d, written before the predicates were changed. cfg-c is green on the old
     predicates as well (OP_REJ is 1 after each rejection there too; the red evidence of Y3 is the corrected cfg-a
     expectations); in cfg-d the old CFG-005 hits "delivered" first in 308 (core0's BE_CTL write of 268 at its first
     tick) *)
  @ (let c = ex "cfg-c" and d = ex "cfg-d" in
     [ c "CFG-018" "-" (f 259); c "CFG-014" "f0" (f 261); c "CFG-014" "f1" (f 263); c "CFG-014" "f2" (f 265); c "CFG-014" "f3" (f 267);
       c "CFG-019" "-" (f 269); c "CFG-015" "A" (f 271); c "CFG-015" "B" (f 273); c "CFG-015" "C" (f 275); c "CFG-016" "A" (f 277); c "CFG-016" "B" (f 279);
       c "CFG-012" "c1-0x18" (f 281); c "CFG-012" "c1-0x19" (f 283); c "CFG-012" "c2-0x18" (f 285); c "CFG-012" "c2-0x19" (f 287);
       c "CFG-020" "-" (f 289); c "CFG-021" "sub0" (f 291); c "CFG-021" "sub7-15" (f 293); c "CFG-021" "chip-sub" (f 295); c "CFG-021" "addr74" (f 297);
       c "CFG-021" "data" (f 299); c "CFG-022" "type0" (f 301); c "CFG-022" "type3" (f 303); c "CFG-022" "type4" (f 305); c "CFG-024" "-" (f 307);
       c "CFG-025" "type3-addr" (f 309); c "CFG-025" "type4-addr" (f 311); c "CFG-025" "type4-data" (f 313); c "CFG-026" "addr" (f 315); c "CFG-026" "data0" (f 317);
       c "CFG-009" "core-unknown" (f 319); c "CFG-009" "chip-unknown" (f 321); c "CFG-029" "-" (f 323);
       c "CFG-002" "0x07" (f 325); c "CFG-002" "0x0F" (f 327); c "CFG-002" "0x3F" (f 407);
       c "CFG-013" "-" (f 427); c "CFG-010" "-" (f 429); c "CFG-027" "running" (f 431); c "CFG-027" "trap" (f 438); c "CFG-009" "c1-4" (f 442);
       d "CFG-004" "SHIFT_CTL" (f 304); d "CFG-004" "VPIN_IN" (f 306); d "CFG-004" "BE_PINS" (f 308); d "CFG-004" "T_CFG" (f 315);
       d "CFG-004" "NCO_PER" (f 391) (* added after run r2 *); d "CFG-005" "delivered" (f 344); d "CFG-005" "engine-owned" (f 348); d "CFG-005" "suppressed" (f 356); d "CFG-006" "-" (f 384) ])
  (* fix 4 (2026-11-22): cfg-e, cfg-f and b1-*, written before the predicates were changed (red on the old ones: no
     consumer of these families and fields, so no CFG-004 / 005 / 006 hit; the old CFG-041 transmit hits in cfg-f 308) *)
  @ (let e = ex "cfg-e" and g = ex "cfg-f" in
     [ e "CFG-004" "LISTEN" (f 311); e "CFG-004" "OSEL_UO" (f 321); e "CFG-004" "OSEL_UIO" (f 331); e "CFG-004" "VPIN_OD" (f 341);
       e "CFG-004" "NCO_H" (f 353); e "CFG-004" "NCO_CTL" (f 376); g "CFG-004" "PKT_CFG" (f 331); g "CFG-041" "transmit" P.Never ])
  @ List.concat_map
      (fun (st, l5, r5, r6) -> [ ex st "CFG-005" l5 (f r5); ex st "CFG-006" "-" (f r6) ])
      [ ("b1-ctl", "delivered", 316, 332); ("b1-init", "delivered", 308, 308)
        (* CFG-006 corrected after run r2 of docs/plans/w4-n-pred4 (was 316, r2 got 308): the set-up write CRC_INIT 0x1234
           (282) and the write 0xABCD (304) have no tick event between (core0 is HALTED until the START of 300 and its first
           tick is the one of 308, where CFG-005 delivered is OK in r2), so at that tick two writes are pending and the
           request applies the last, 0xABCD, not 0x1234: an instance of CFG-006 before the intended pair 312 / 313 *); ("b1-resid", "delivered", 316, 324); ("b1-poly", "delivered", 324, 332);
        ("b1-xor", "engine-owned", 308, 316); ("b1-fmt", "delivered", 308, 316)
        (* redesigned after r3, see s_b1fmt; CFG-006 corrected after run r5cd (was 308, r5cd line 799 got row 319 = 316):
           the set-up writes are BE_FMT (281) then CRC_INIT (282), and CFG-006 follows consecutive B1 writes of one address
           (a write of another address starts a new run), so the BE_FMT writes of 281 and 304 are not a pair at the tick of
           308 (in b1-init the set-up order puts the two CRC_INIT writes in one run); the first CFG-006 is the intended
           pair BE_FMT 0x00C0 (312) / 0x0040 (313) at the tick of 316, with the CTL CRC_INIT of 310 applied there *) ]
  (* added after run r5cd: BE_FMT's CRC_MSB_OUT at the first CRC slot (s_b1fmtout) *)
  @ [ ex "b1-fmt-out" "CFG-005" "engine-owned" (f 316) ]
  (* fix 4 (X3): cfg-x3, no label of CFG-021, 022, 025, 026 counts a two-cause OP *)
  @ List.map
      (fun (b, l) -> ex "cfg-x3" b l P.Never)
      [ ("CFG-021", "sub0"); ("CFG-021", "sub7-15"); ("CFG-021", "chip-sub"); ("CFG-021", "addr74"); ("CFG-021", "data"); ("CFG-022", "type3");
        ("CFG-022", "type4"); ("CFG-025", "type4-addr"); ("CFG-025", "type4-data"); ("CFG-026", "addr"); ("CFG-026", "data0") ]
  (* fix 5 (2026-11-23): the review situations (stimuli above), written before the predicates were changed (red on
     the old ones: CORE_OPT never in cfg-g; NCO_PER first in 311 of cfg-h; NCO_CTL first in 311 of cfg-i; OSEL_UO first
     in 301 of cfg-j; CFG-042 first in 278 of cfg-k; CFG-005 engine-owned and CFG-006 first in 336 of cfg-se0) *)
  @ [ ex "cfg-g" "CFG-004" "CORE_OPT" (f 303); ex "cfg-h" "CFG-004" "NCO_PER" P.Never; ex "cfg-i" "CFG-004" "NCO_CTL" P.Never;
      ex "cfg-j" "CFG-004" "OSEL_UO" P.Never; ex "cfg-k" "CFG-042" "-" P.Never; ex "cfg-se0" "CFG-005" "engine-owned" P.Never;
      ex "cfg-se0" "CFG-006" "-" P.Never ]
  (* fix 6 (2026-11-23): cfg-l and cfg-m, the red cases of two fix-5 conditions of CFG-004 (green on the predicate; red
     on the plants cfg004-nco-per-at-anchor and cfg004-uio-full-lists, predictions below) *)
  @ [ ex "cfg-l" "CFG-004" "NCO_PER" P.Never; ex "cfg-m" "CFG-004" "OSEL_UIO" P.Never ]

(* fix 4: the two plants bepins-only are the fix-3 predicates of CFG-005 / 006 (a consumer for BE_PINS only); they
   record the red of the b1-* expectations on the old predicates (b1-fmt had a stimulus error in the red run r1) *)
let plants : P.plant list =
  [ { P.plant = "cfg004-hit-in-write-row"; target = "CFG-004"; wrong = cfg004 ~same:true };
    { P.plant = "cfg005-bepins-only"; target = "CFG-005"; wrong = cfg005 ~bepins_only:true };
    { P.plant = "cfg006-bepins-only"; target = "CFG-006"; wrong = cfg006 ~bepins_only:true };
    (* fix 4 (X3): the fix-3 predicates, which count an OP under every cause; killed by the cfg-x3 Never expectations *)
    { P.plant = "cfg021-not-exclusive"; target = "CFG-021"; wrong = (fun () -> cfg021 ~x3:false ()) };
    { P.plant = "cfg022-not-exclusive"; target = "CFG-022"; wrong = (fun () -> cfg022 ~x3:false ()) };
    { P.plant = "cfg025-not-exclusive"; target = "CFG-025"; wrong = (fun () -> cfg025 ~x3:false ()) };
    { P.plant = "cfg026-not-exclusive"; target = "CFG-026"; wrong = (fun () -> cfg026 ~x3:false ()) };
    (* fix 6 (ruling 87 (d)): one fix-5 condition of CFG-004 dropped or weakened each; killed by cfg-l and cfg-m *)
    { P.plant = "cfg004-nco-per-at-anchor"; target = "CFG-004"; wrong = cfg004_w ~weak:"nco-per-anchor" ~same:false };
    { P.plant = "cfg004-uio-full-lists"; target = "CFG-004"; wrong = cfg004_w ~weak:"uio-full-lists" ~same:false } ]

(* stated before the run (plan 定19): the plant hits in the write row, one row before the right predicate *)
let predict =
  [ (* fix 3, corrected (was cfg-a 461 / 460): with the consumer rule (review Y4) SHIFT_CTL hits in cfg-a no more; its
       consumer case is cfg-d, write in 303 *)
    pr "cfg004-hit-in-write-row" "cfg-d" "CFG-004" "SHIFT_CTL" (Some (row 304)) (Some (row 303));
    pr "cfg004-hit-in-write-row" "cfg-a" "CFG-004" "WRAP" (Some (row 473)) (Some (row 472));
    (* added after run r2: the plant reports every NCO_PER change in its write row, the first one core0's NCO_PER_L
       write of 269 (HALTED) *)
    pr "cfg004-hit-in-write-row" "cfg-d" "CFG-004" "NCO_PER" (Some (row 391)) (Some (row 269));
    (* fix 4: b1-fmt has no BE_PINS write, so the fix-3 predicates never hit there *)
    pr "cfg005-bepins-only" "b1-fmt" "CFG-005" "delivered" (Some (row 308)) None; pr "cfg006-bepins-only" "b1-fmt" "CFG-006" "-" (Some (row 316)) None (* right corrected after r5cd, as the expectation *);
    pr "cfg005-bepins-only" "b1-fmt-out" "CFG-005" "engine-owned" (Some (row 316)) None (* added after r5cd *);
    (* fix 4 (X3): the not-exclusive predicates count the two-cause OPs of cfg-x3 *)
    pr "cfg021-not-exclusive" "cfg-x3" "CFG-021" "sub0" None (Some (row 259)); pr "cfg021-not-exclusive" "cfg-x3" "CFG-021" "data" None (Some (row 261));
    pr "cfg022-not-exclusive" "cfg-x3" "CFG-022" "type3" None (Some (row 267)); pr "cfg022-not-exclusive" "cfg-x3" "CFG-022" "type4" None (Some (row 269));
    pr "cfg025-not-exclusive" "cfg-x3" "CFG-025" "type4-addr" None (Some (row 271)); pr "cfg026-not-exclusive" "cfg-x3" "CFG-026" "addr" None (Some (row 273));
    (* fix 6: the anchor row 303 of cfg-l (the new-P prediction 0 equals the tick monitor 0, the old-P one is 1); the
       first consumer row 301 of cfg-m (lists of different lengths) *)
    pr "cfg004-nco-per-at-anchor" "cfg-l" "CFG-004" "NCO_PER" None (Some (row 303));
    pr "cfg004-uio-full-lists" "cfg-m" "CFG-004" "OSEL_UIO" None (Some (row 301)) ]

let batch : P.batch = { P.batch = "b10-cfg"; preds; stims =
      [ ("cfg-a", s_a); ("cfg-b", s_b); ("cfg-c", s_c); ("cfg-d", s_d); ("cfg-e", s_e); ("cfg-f", s_f); ("b1-ctl", s_b1ctl); ("b1-init", s_b1init);
        ("b1-resid", s_b1resid); ("b1-poly", s_b1poly); ("b1-xor", s_b1xor); ("b1-fmt", s_b1fmt); ("cfg-x3", s_x3); ("b1-fmt-out", s_b1fmtout);
        ("cfg-g", s_g); ("cfg-h", s_h); ("cfg-i", s_i); ("cfg-j", s_j); ("cfg-k", s_k); ("cfg-se0", s_se0); ("cfg-l", s_l); ("cfg-m", s_m) ]; expects; plants }
