(* Part 2b1: bit engine (isa chapter 6) and VCD export. Bins named in the test names. P = 4 cycles
   (NCO_PER 0x000400) for the generic tests, so ticks fall at h+4k after a START in h. *)
open Protoemu_model
open H
module U = Usb

let nop = 0x2500
let park = 0x6500
let wtick = 0x4000
let outb0 = 0xC400
let ldi_x n = 0x8000 lor n
let ldi_osr n = 0x9800 lor n
let djnz t = 0xC000 lor t
let c0 s = core s 0
let pr = Printf.sprintf

let field s name =
  match List.assoc_opt name (M.export s) with
  | Some (M.V v) -> v
  | Some _ -> raise (Check (name ^ " is not a value"))
  | None -> raise (Check ("export has no field " ^ name))

let run1 ?build ?ops ?(cfg = []) prog =
  let s = setup ?build ~progs:[ (0, prog) ]
      ~ops:(List.map (fun (a, d) -> wcfg 0 a d) cfg @ (match ops with None -> [] | Some o -> o)) () in
  let h = start_core s 0 in
  (s, h)

let contains s sub =
  let n = String.length s and m = String.length sub in
  let rec go i = i + m <= n && (String.sub s i m = sub || go (i + 1)) in
  go 0

let warned s sub = List.exists (fun (_, w) -> contains w sub) s.M.warnings

(* line value (out & mask) of core 0 in the given cycles, in increasing order *)
let check_out ?(mask = 1) s l =
  List.iter (fun (n, want) -> goto s n; eq (pr "out at cycle %d" n) ((c0 s).M.out land mask) want) l

(* step n cycles; per cycle (cycle, outputs, snapshot of the cores after its edge) *)
let record s n =
  List.init n (fun _ ->
      let c = s.M.counter in
      let o = step s in
      (c, o, Array.map M.copy_core s.M.cores))

(* the tick slots of a core: (cycle, delivered, core state after the slot's edge) *)
let slots ?(core = 0) r =
  List.filter_map (fun (c, o, cs) -> let m = o.M.mons.(core) in if m.M.tick then Some (c, m.M.tick_d, cs.(core)) else None) r

let rec take n = function [] -> [] | x :: tl -> if n <= 0 then [] else x :: take (n - 1) tl

let levels_from ?(f = fun k -> k.M.out land 1) sl c n = take n (List.filter_map (fun (c', _, k) -> if c' >= c then Some (f k) else None) sl)

let eql what got want =
  if got <> want then
    raise (Check (pr "%s: got %s, want %s" what (U.string_of_bits got) (U.string_of_bits want)))

let pair_st k = U.st_of_pins (k.M.out land 1) ((k.M.out lsr 1) land 1)

(* generic transmit of nbits from OSR or the TX FIFO through "OUTB; WAIT TICK; DJNZ". The first OUTB must
   retire in h+5, after the delivered (hold-slot) tick of h+4: an OUTB in h+4 would leave that tick
   pending, release the first WAIT TICK at once (isa 3.8.4 case B) and overwrite the unsent first bit. *)
let tx_prog ?(pre = []) ?(post = []) ~osr nbits =
  let osr_load = match osr with Some v -> [ ldi_osr v ] | None -> [] in
  let prefix = pre @ osr_load @ [ ldi_x nbits ] in
  let pad = List.init (max 0 (3 - List.length prefix)) (fun _ -> nop) in
  let body_start = List.length pad + List.length prefix in
  pad @ prefix @ [ outb0; wtick; djnz body_start ] @ post @ [ park ]

let crc5_cfg = [ (0x09, 0x05); (0x0A, 0x1F); (0x0B, 0x1F); (0x0D, (4 lsl 6) lor 0x20) ]
let crc16_cfg = [ (0x09, 0x8005); (0x0A, 0xFFFF); (0x0B, 0xFFFF); (0x0D, (15 lsl 6) lor 0x20) ]

let setup_vector = U.bits_of_string "10101000111"   (* SETUP ADDR 0x15 ENDP 0xE, isa 6.9.3 *)

(* ---------------------------------------------------------------- packet-mode helpers *)
(* core 0 as a USB pair device: D+ = vp0 on ui_in[0], D- = vp1 on ui_in[1] *)
let pkt_cfg ?(be_ctl = 0x02) ?(pins = 0x34) ?(acc = 1) ?(nco = 0x2155) ?(shift = 0x0800) () =
  [ (0x11, 0x0010); (0x13, pins); (0x08, be_ctl); (0x02, nco); (0x06, 0x70); (0x14, 22); (0x00, shift);
    (0x0E, acc) ]

let p_usb = 33.333

let tx_cfg_ext = [ (0x11, 0x0010); (0x13, 0x34); (0x08, 0x03); (0x02, 0x400); (0x14, 22) ]
let ack_prog_ext = [ 0xD184; 0x98D2; ldi_x 8; outb0; wtick; djnz 3; 0xD188; 0xD108; wtick; park ]

(* receive a list of line states on core 0 (firmware PARK); returns the state after the packet *)
let rx_states ?(cfg = pkt_cfg ()) ?(p = p_usb) ?(skew = 0) ?(prog = [ park ]) ?(extra = 60) states =
  let s, h = run1 ~cfg prog in
  let t0 = h + 40 in
  vfun := U.v_of_states ~t0 ~p ~skew ~base:0 states;
  let e = U.end_cycle ~t0 ~p states in
  goto s (e + extra);
  (s, h, t0)

let run () =
  (* ---------------- generic transmit ---------------- *)
  test "eng.beg001_tx_single_ended_nrzi_off" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x01) ]
          [ ldi_osr 0x0B; outb0; wtick; outb0; wtick; outb0; wtick; outb0; wtick; park ] in
      check_out s [ (h + 4, 0); (h + 5, 1); (h + 12, 1); (h + 13, 0); (h + 16, 0); (h + 17, 1) ];
      eq "NRZI_ST tracks the line" (field s "core0.NRZI_ST") 1; eq "STUFF_CNT" (field s "core0.STUFF_CNT") 0);
  test "eng.beg002_tx_nrzi" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x05) ]
          [ ldi_osr 0x0B; outb0; wtick; outb0; wtick; outb0; wtick; outb0; wtick; park ] in
      check_out s [ (h + 5, 0); (h + 12, 0); (h + 13, 1); (h + 17, 1) ];
      eq "NRZI_ST" (field s "core0.NRZI_ST") 1);
  test "eng.beg003_tx_pair" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x01); (0x13, 0x14) ]
          [ ldi_osr 0x0B; outb0; wtick; outb0; wtick; outb0; wtick; outb0; wtick; park ] in
      check_out ~mask:3 s [ (h + 5, 1); (h + 12, 1); (h + 13, 2); (h + 17, 1) ];
      eq "oe untouched" (c0 s).M.oe 0);
  test "eng.beg004_006_stuff_slot_owned_txhold_held" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x09); (0x0D, 0x0A) ]
          [ ldi_osr 0x0F; outb0; wtick; outb0; wtick; outb0; wtick; outb0; wtick; park ] in
      check_out s [ (h + 5, 1); (h + 16, 1); (h + 17, 0) ];
      eqb "stuff tick not delivered" (c0 s).M.tickp false;
      check_out s [ (h + 20, 0); (h + 21, 1) ];
      eq "pc still at the last WAIT TICK" (c0 s).M.pc 8;
      eq "STUFF_CNT after the 4th bit" (field s "core0.STUFF_CNT") 1;
      goto s (h + 22); eq "pc" (c0 s).M.pc 9);
  test "eng.beg004_stuff_cases" (fun () ->
      List.iter (fun (n, rv, iv) ->
          let bits = [ 1; 1; 0; 1; 1; 1; 0; 0; 0; 1 ] in
          let v = U.value_of_bits bits in
          let fmt = (n - 1) lor (rv lsl 3) lor (iv lsl 4) in
          let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x09); (0x0D, fmt) ] (tx_prog ~osr:(Some v) 10) in
          let sl = slots (record s 90) in
          let want = U.stuff ~n ~rv ~iv bits in
          eql (pr "N=%d r=%d i=%d" n rv iv) (levels_from sl (h + 8) (List.length want)) want)
        [ (1, 0, 1); (1, 1, 0); (2, 1, 0); (3, 0, 0); (3, 1, 1); (8, 1, 0); (8, 0, 1) ]);
  test "eng.beg007_stuff_due_with_txhold_empty" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x09); (0x0D, 0x0A) ]
          [ ldi_osr 7; outb0; wtick; outb0; wtick; outb0; wtick; park ] in
      check_out s [ (h + 16, 1); (h + 17, 0) ];
      eqb "stuff slot owned" (c0 s).M.tickp false;
      check_out s [ (h + 21, 0) ];
      eqb "hold slot delivered" (c0 s).M.tickp true);
  test "eng.beg008_009_011_014_crc5_setup_vector" (fun () ->
      eql "software CRC5 of the SETUP vector" (U.crc5 setup_vector) (U.bits_of_string "10111");
      let s, h = run1 ~cfg:([ (0x02, 0x400); (0x08, 0x11) ] @ crc5_cfg)
          (tx_prog ~pre:[ 0xD181 ] ~osr:(Some (U.value_of_bits setup_vector)) ~post:[ 0xD204; wtick ] 11) in
      let r = record s 80 in
      let sl = slots r in
      eql "11 data bits then the CRC" (levels_from sl (h + 8) 16) (setup_vector @ U.bits_of_string "10111");
      let k53 = List.find (fun (c, _, _) -> c = h + 52) r |> fun (_, _, cs) -> cs.(0) in
      eq "TX_PH = CRC after the first CRC slot" k53.M.tx_ph 3;
      let k69 = List.find (fun (c, _, _) -> c = h + 68) r |> fun (_, _, cs) -> cs.(0) in
      eq "TX_PH = NORMAL after the last CRC slot" k69.M.tx_ph 0;
      let pc_at n = List.find (fun (c, _, _) -> c = n) r |> fun (_, _, cs) -> cs.(0).M.pc in
      eq "WAIT TICK (index 7) still waiting in h+73" (pc_at (h + 72)) 7;
      eq "released by the first delivered tick after the CRC (h+72)" (pc_at (h + 73)) 8);
  test "eng.beg008_crc16_data_vectors" (fun () ->
      List.iter (fun (bytes, crc) ->
          eql "software CRC16" (U.crc16 (U.bytes_bits bytes)) (U.bits_of_string crc);
          let words = match bytes with [ a; b; c; d ] -> [ a lor (b lsl 8); c lor (d lsl 8) ] | _ -> [] in
          let s, h = run1 ~cfg:([ (0x02, 0x400); (0x08, 0x11); (0x00, 0x0400) ] @ crc16_cfg)
              ~ops:(List.map (push 0) words) (tx_prog ~pre:[ 0xD181 ] ~osr:None ~post:[ 0xD20F; wtick ] 32) in
          let sl = slots (record s 220) in
          eql "32 data bits then the CRC16" (levels_from sl (h + 8) 48) (U.bytes_bits bytes @ U.bits_of_string crc))
        [ ([ 0x00; 0x01; 0x02; 0x03 ], "1111011101011110"); ([ 0x23; 0x45; 0x67; 0x89 ], "0111000000111000") ]);
  test "eng.beg012_080_outcrc_width_differs" (fun () ->
      List.iter (fun (field_n, want) ->
          let s, h = run1 ~cfg:([ (0x02, 0x400); (0x08, 0x11) ] @ crc5_cfg)
              (tx_prog ~pre:[ 0xD181 ] ~osr:(Some (U.value_of_bits setup_vector)) ~post:[ 0xD200 lor field_n; wtick ] 11) in
          let sl = slots (record s 90) in
          eql (pr "OUTCRC %d" (field_n + 1)) (levels_from sl (h + 52) (String.length want)) (U.bits_of_string want);
          ok "width warning" (warned s "width"))
        [ (2, "101"); (6, "1011100") ]);
  test "eng.beg010_mark_f_bit_before_crc" (fun () ->
      let prog = [ 0xD181; ldi_osr 0x715; ldi_x 10; outb0; wtick; djnz 3; nop; outb0; 0xD204; wtick; park ] in
      let s, h = run1 ~cfg:([ (0x02, 0x400); (0x08, 0x11) ] @ crc5_cfg) prog in
      goto s (h + 50); ok "mark F" (c0 s).M.txhold.M.tf;
      let sl = slots (record s 40) in
      let all = take 10 setup_vector in
      ignore all;
      eql "b10 then the CRC" (levels_from sl (h + 52) 6) ([ List.nth setup_vector 10 ] @ U.bits_of_string "10111"));
  test "eng.beg061_outcrc_in_emitting_tick_cycle_no_mark" (fun () ->
      let prog = [ 0xD181; ldi_osr 0x715; ldi_x 10; outb0; wtick; djnz 3; outb0; 0xD204; wtick; park ] in
      let s, h = run1 ~cfg:([ (0x02, 0x400); (0x08, 0x11) ] @ crc5_cfg) prog in
      goto s (h + 49); ok "no mark F" (not (c0 s).M.txhold.M.tf);
      let sl = slots (record s 40) in
      eql "CRC at h+52" (levels_from sl (h + 52) 5) (U.bits_of_string "10111"));
  test "eng.beg015_second_outcrc_waits_for_the_phase" (fun () ->
      let s, h = run1 ~cfg:([ (0x02, 0x400); (0x08, 0x11) ] @ crc5_cfg)
          (tx_prog ~pre:[ 0xD181 ] ~osr:(Some 0x715) ~post:[ 0xD204; 0xD202; wtick ] 11) in
      let sl = slots (record s 100) in
      eql "CRC5 then a 3-slot CRC phase from the emptied register" (levels_from sl (h + 52) 8)
        (U.bits_of_string "10111111"));
  test "eng.beg017_be_reset_restarts_the_run" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x09); (0x0D, 0x0A) ]
          [ ldi_osr 0x0F; outb0; wtick; outb0; wtick; 0xD182; outb0; wtick; outb0; wtick; park ] in
      check_out s [ (h + 5, 1); (h + 13, 1); (h + 17, 1); (h + 21, 1) ];
      eq "STUFF_CNT counted from the BE_RESET" (field s "core0.STUFF_CNT") 2);
  test "eng.beg019_033_crc_init_recomputes_crc_ok" (fun () ->
      List.iter (fun (resid, want) ->
          let s, h = run1 ~cfg:[ (0x02, 0x400); (0x0A, 0x0A); (0x0C, resid); (0x0D, 4 lsl 6) ] [ 0xD181; park ] in
          goto s (h + 4); eqb "before the tick" (c0 s).M.crc_ok false;
          goto s (h + 5); eqb (pr "CRC_OK with RESID 0x%X" resid) (c0 s).M.crc_ok want;
          eq "CRC_R" (field s "core0.CRC_R") 0x0A)
        [ (0x0A, true); (0x0B, false) ]);
  test "eng.beg024_idle_slot" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x05); (0x00, 0x3400) ] [ outb0; park ] in
      goto s (h + 3); ok "TXHOLD kind IDLE" ((c0 s).M.txhold.M.tv && (c0 s).M.txhold.M.tidle);
      check_out s [ (h + 4, 0); (h + 5, 1) ];
      eq "NRZI_ST" (field s "core0.NRZI_ST") 1; eqb "UNDERRUN" (c0 s).M.underrun true;
      eqb "idle slot delivered" (c0 s).M.tickp true; ok "consumed" (not (c0 s).M.txhold.M.tv));
  test "eng.beg026_outb_in_emitting_tick_cycle" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x01) ] [ ldi_osr 1; outb0; outb0; park ] in
      check_out s [ (h + 5, 1); (h + 8, 1); (h + 9, 0) ];
      ok "no overwrite warning" (not (warned s "second OUTB")));
  test "eng.beg027_028_tx_en_cleared_keeps_txhold" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x800); (0x08, 0x01) ] [ ldi_osr 1; outb0; park ] in
      goto s (h + 4);
      ignore (step s ~op:(wcfg 0 0x08 0));
      goto s (h + 9);
      ok "TXHOLD kept through the no-direction slot" (c0 s).M.txhold.M.tv;
      eqb "no-direction slot delivered" (c0 s).M.tickp true; eq "line" ((c0 s).M.out land 1) 0;
      goto s (h + 10);
      ignore (step s ~op:(wcfg 0 0x08 1));
      check_out s [ (h + 16, 0); (h + 17, 1) ]);
  test "eng.beg043_parity_width1" (fun () ->
      List.iter (fun (v, par) ->
          let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x11); (0x09, 1); (0x0D, 0x20) ]
              (tx_prog ~pre:[ 0xD181 ] ~osr:(Some v) ~post:[ 0xD200; wtick ] 8) in
          let sl = slots (record s 60) in
          eql (pr "parity of 0x%02X" v) (levels_from sl (h + 8) 9) (U.byte_bits v @ [ par ]))
        [ (0x53, 0); (0x57, 1) ]);
  test "eng.stub_replaced_crc_init_at_tick" (fun () ->
      let s, h = run1 ~cfg:[ (0x0A, 0x1F); (0x0D, 4 lsl 6) ] [ 0xD181; nop; nop ] in
      goto s (h + 6); eq "CRC_R" (field s "core0.CRC_R") 0x1F);
  test "eng.beg065_outcrc_with_tx_en_0_latched" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400) ] [ 0xD207; park ] in
      goto s (h + 5);
      eq "CRC_P" (field s "core0.CRC_P") 1; eq "SLOT_CNT" (field s "core0.SLOT_CNT") 7;
      ok "request consumed" ((c0 s).M.rq_outcrc = None); eq "TX_PH" (field s "core0.TX_PH") 0);

  (* ---------------- generic receive ---------------- *)
  let rx_generic ?(be_ctl = 0x02) ?(fmt = 0) ?(extra = []) prog pat =
    let s, h = run1 ~cfg:([ (0x02, 0x800); (0x08, be_ctl); (0x13, 0x04); (0x11, 0x0010); (0x0D, fmt) ] @ extra) prog in
    vfun := (fun n -> if n <= h then 0 else match List.nth_opt pat ((n - h - 1) / 8) with Some b -> b lsl 1 | None -> 0);
    (s, h)
  in
  test "eng.beg030_rx_single_ended_rxbit_and_inb" (fun () ->
      let pat = [ 1; 0; 1; 1; 0; 0; 1; 0 ] in
      let s, h = rx_generic [ wtick; 0xC520 (* INB vp1 *); 0x0500 ] pat in
      List.iteri (fun m b -> goto s (h + (8 * (m + 1)) + 1); eq (pr "RXBIT after tick %d" (m + 1)) (c0 s).M.rxbit b) pat;
      goto s (h + 72); eq "ISR" (c0 s).M.isr (U.value_of_bits pat); eq "ISR_CNT" (c0 s).M.isr_cnt 8);
  test "eng.beg031_rx_pair_se0_no_bit" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x800); (0x08, 0x02); (0x13, 0x14); (0x11, 0x0010) ] [ park ] in
      (* J at tick 1, SE0 at tick 2, K at tick 3 *)
      vfun := (fun n -> if n <= h + 8 then 2 else if n <= h + 16 then 0 else 1);
      let sl = slots (record s 30) in
      let d = List.map (fun (_, del, k) -> (del, k.M.rxbit)) (take 3 sl) in
      ok "J data, SE0 owned, K data" (d = [ (true, 0); (false, 0); (true, 1) ]));
  test "eng.beg032_073_destuff_and_stuff_error" (fun () ->
      let s, h = rx_generic ~fmt:0x0A ~be_ctl:0x0A [ park ] [ 1; 1; 1; 0; 1; 1; 1; 1 ] in
      let sl = slots (record s 70) in
      let d = List.map (fun (_, del, k) -> (del, k.M.rxbit)) (take 4 sl) in
      ok "stuff bit removed, owned" (d = [ (true, 1); (true, 1); (true, 1); (false, 1) ]);
      eqb "STUFF_ERR after the bad stuff bit" (c0 s).M.stuff_err true);
  test "eng.beg033_rx_crc_ok_residual" (fun () ->
      let frame = setup_vector @ U.crc5 setup_vector in
      List.iter (fun (bits, want) ->
          let s, h = rx_generic ~be_ctl:0x12 ~fmt:(4 lsl 6) ~extra:[ (0x09, 5); (0x0A, 0x1F); (0x0C, 0x0C) ]
              [ 0xD181; park ] bits in
          goto s (h + 130); eqb "CRC_OK" (c0 s).M.crc_ok want)
        [ (frame, true); (List.mapi (fun k b -> if k = 3 then 1 - b else b) frame, false) ]);
  test "eng.beg037_040_041_clock_recovery_single_ended" (fun () ->
      List.iter (fun (clk, want) ->
          let s, h = run1 ~cfg:[ (0x02, 0x800); (0x08, 0x02); (0x13, 0x04); (0x11, 0x0010); (0x06, 0x20 lor clk) ] [ park ] in
          vfun := (fun n -> if n >= h + 11 then 2 else 0);
          goto s (h + 11);
          let tickp = (c0 s).M.tickp and acc = (c0 s).M.acc in
          ignore (step s);
          eq (pr "ACC after the edge (CLKREC_EN %d)" clk) (c0 s).M.acc (if want then 1536 else (acc + 256) mod 2048);
          eqb "TICKP untouched" (c0 s).M.tickp tickp)
        [ (1, true); (0, false) ]);
  test "eng.beg038_042_pair_recovery_and_last_jk" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x800); (0x08, 0x02); (0x13, 0x14); (0x11, 0x0010); (0x06, 0x01) ] [ park ] in
      (* J until h+10, SE0 h+10..h+12, J h+13..h+15, K from h+16 *)
      vfun := (fun n -> if n < h + 10 then 2 else if n < h + 13 then 0 else if n < h + 16 then 2 else 1);
      goto s (h + 14); eq "LAST_JK = J" (field s "core0.LAST_JK") 0;
      ok "no re-phase on J after SE0" ((c0 s).M.acc <> 1024);
      goto s (h + 17); eq "re-phase on K: ACC = p/2" (c0 s).M.acc 1024; eq "LAST_JK = K" (field s "core0.LAST_JK") 1);
  test "eng.beg034_tx_and_rx_enabled_transmits" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x03); (0x13, 0x04); (0x11, 0x0010) ] [ ldi_osr 1; outb0; park ] in
      vfun := (fun _ -> 2);
      check_out s [ (h + 5, 1) ];
      eq "RXBIT untouched" (c0 s).M.rxbit 0);

  (* ---------------- host error with the engine ---------------- *)
  test "eng.beg062_082_host_error_during_crc_phase" (fun () ->
      let s, h = run1 ~cfg:([ (0x02, 0x400); (0x08, 0x11) ] @ crc5_cfg)
          (tx_prog ~pre:[ 0xD181 ] ~osr:(Some 0x715) ~post:[ 0xD204; wtick ] 11) in
      goto s (h + 54);
      eq "TX_PH = CRC" (field s "core0.TX_PH") 3;
      ignore (step s ~op:(wcfg 0 0x13 0x10));
      let o = step s in
      eqb "stopped (DIFF changed in a CRC phase)" o.M.valid false);

  (* ---------------- packet transmit ---------------- *)
  let ack_prog = [ 0xD184; 0x98D2; ldi_x 8; outb0; wtick; djnz 3; 0xD188; 0xD108; wtick; park ] in
  let tx_cfg = [ (0x11, 0x0010); (0x13, 0x34); (0x08, 0x03); (0x02, 0x400); (0x14, 22) ] in
  test "eng.pktx001_003_006_ack_reply_cycle_exact" (fun () ->
      let s, h = run1 ~cfg:tx_cfg ack_prog in
      vfun := (fun _ -> 2);
      let k = 0b01 and j = 0b10 and se0 = 0 in
      let want = [ k; j; k; j; k; j; k; k ] @ [ j; j; k; j; j; k; k; k ] @ [ se0; se0; j; j ] in
      List.iteri (fun i w ->
          goto s (h + 5 + (4 * i));
          eq (pr "line after slot s%d" i) ((c0 s).M.out land 3) w;
          eq (pr "oe after slot s%d" i) (c0 s).M.oe (if i < 19 then 3 else 0)) want;
      goto s (h + 85); eq "pc: WAIT TICK released by s20" (c0 s).M.pc 8;
      goto s (h + 86); eq "pc" (c0 s).M.pc 9);
  test "eng.pktx001_tx_ph_sequence" (fun () ->
      let s, h = run1 ~cfg:tx_cfg ack_prog in
      vfun := (fun _ -> 2);
      List.iter (fun (n, ph) -> goto s n; eq (pr "TX_PH at h+%d" (n - h)) (field s "core0.TX_PH") ph)
        [ (h + 4, 0); (h + 5, 1); (h + 32, 1); (h + 33, 2); (h + 68, 2); (h + 69, 4); (h + 77, 6); (h + 80, 6); (h + 81, 0) ]);
  let tx_packet ?(cfg = tx_cfg) ?(shift = 0x0400) bits =
    let words = let rec go l = match l with [] -> [] | _ -> U.value_of_bits (take 16 l) :: go (List.filteri (fun i _ -> i >= 16) l) in go bits in
    let prog = [ 0xD184; ldi_x (List.length bits); outb0; wtick; djnz 2; 0xD188; wtick; park ] in
    let s, h = run1 ~cfg:(cfg @ [ (0x00, shift) ]) ~ops:(List.map (push 0) words) prog in
    vfun := (fun _ -> 2);
    let r = record s (4 * (List.length bits + 60)) in
    (s, h, slots r)
  in
  test "eng.pktx004_005_usb_vectors_on_the_line" (fun () ->
      List.iter (fun (name, pid, payload, crc) ->
          let s, h, sl = tx_packet (U.byte_bits pid @ payload) in
          let states = List.map (fun (_, _, k) -> pair_st k) (List.filter (fun (c, _, _) -> c >= h + 4) sl) in
          eql name (U.decode_tx states) (U.sync @ U.byte_bits pid @ payload @ U.bits_of_string crc);
          ignore s)
        [ ("IN token", 0x69, U.bits_of_string "00001110010", "01110");
          ("SETUP token", 0x2D, setup_vector, "10111");
          ("DATA0 00 01 02 03", 0xC3, U.bytes_bits [ 0; 1; 2; 3 ], "1111011101011110");
          ("DATA1 23 45 67 89", 0x4B, U.bytes_bits [ 0x23; 0x45; 0x67; 0x89 ], "0111000000111000");
          ("DATA0 empty", 0xC3, [], "0000000000000000");
          ("ACK", 0xD2, [], "") ]);
  test "eng.pktx008_stuff_before_se0" (fun () ->
      let s, h, sl = tx_packet (U.byte_bits 0xFC) in
      let states = List.map (fun (_, _, k) -> pair_st k) (List.filter (fun (c, _, _) -> c >= h + 4) sl) in
      let rec before_se0 = function [] -> [] | U.SE0 :: _ -> [] | x :: tl -> x :: before_se0 tl in
      eq "J/K slots before the EOP: 8 SYNC + 8 PID + 1 stuff" (List.length (before_se0 states)) 17;
      ignore s);
  test "eng.pktx012_abort_by_late_outb" (fun () ->
      let s, h = run1 ~cfg:tx_cfg [ 0xD184; ldi_osr 0xC3; ldi_x 8; outb0; wtick; djnz 3; park ] in
      vfun := (fun _ -> 2);
      goto s (h + 65); let last = (c0 s).M.out land 3 in
      goto s (h + 69);
      eqb "UNDERRUN at the triggering tick" (c0 s).M.underrun true; eq "TX_PH ABORT" (field s "core0.TX_PH") 5;
      eq "line held" ((c0 s).M.out land 3) last;
      goto s (h + 93); eq "line held through 7 ABORT slots" ((c0 s).M.out land 3) last;
      goto s (h + 97); eq "SE0" ((c0 s).M.out land 3) 0;
      goto s (h + 105); eq "J" ((c0 s).M.out land 3) 2;
      goto s (h + 109); eq "released" (c0 s).M.oe 0; eq "TX_PH" (field s "core0.TX_PH") 0);
  test "eng.pktx013_abort_by_nostall_underrun" (fun () ->
      let s, h = run1 ~cfg:(tx_cfg @ [ (0x00, 0x1408) ]) ~ops:[ push 0 0xC3 ] [ 0xD184; ldi_x 9; outb0; wtick; djnz 2; park ] in
      vfun := (fun _ -> 2);
      goto s (h + 69); eqb "UNDERRUN" (c0 s).M.underrun true; eq "TX_PH ABORT" (field s "core0.TX_PH") 5);
  test "eng.pktx017_end_with_start_discarded" (fun () ->
      let s, h = run1 ~cfg:tx_cfg [ 0xD18C; park ] in
      vfun := (fun _ -> 2);
      goto s (h + 5);
      eq "packet started" (field s "core0.TX_PH") 1; eq "END_P" (field s "core0.END_P") 0;
      ok "warning" (warned s "PKT_TX_END"));
  test "eng.pktx018_019_start_discarded" (fun () ->
      List.iter (fun (cfg, what) ->
          let s, h = run1 ~cfg:([ (0x02, 0x400) ] @ cfg) [ 0xD184; park ] in
          goto s (h + 5); eq ("TX_PH: " ^ what) (field s "core0.TX_PH") 0; ok ("warning: " ^ what) (warned s "PKT_TX_START"))
        [ ([], "PKT_MODE 0"); ([ (0x13, 0x34); (0x08, 0x02); (0x11, 0x0010) ], "TX_EN 0") ]);
  test "eng.pktx021_outcrc_in_packet_mode_discarded" (fun () ->
      let s, h = run1 ~cfg:tx_cfg [ 0xD204; park ] in
      vfun := (fun _ -> 2);
      goto s (h + 5);
      ok "request consumed" ((c0 s).M.rq_outcrc = None); eq "CRC_P" (field s "core0.CRC_P") 0;
      ok "warning" (warned s "OUTCRC"));
  test "eng.pktx022_idle_phase_discards_txhold" (fun () ->
      let s, h = run1 ~cfg:tx_cfg [ outb0; park ] in
      vfun := (fun _ -> 2);
      goto s (h + 4); ok "TXHOLD valid" (c0 s).M.txhold.M.tv;
      goto s (h + 5); ok "discarded at the IDLE-phase tick" (not (c0 s).M.txhold.M.tv);
      ok "reported" (warned s "stray OUTB"));
  test "eng.pktx024_diff0_drives_vp_a_only" (fun () ->
      let s, h = run1 ~cfg:[ (0x11, 0x0010); (0x13, 0x24); (0x08, 0x03); (0x02, 0x400) ] ack_prog in
      vfun := (fun _ -> 2);
      let want = [ 1; 0; 1; 0; 1; 0; 1; 1 ] @ [ 0; 0; 1; 0; 0; 1; 1; 1 ] @ [ 0; 0; 0 ] in
      List.iteri (fun i w ->
          goto s (h + 5 + (4 * i));
          eq (pr "vp0 after s%d" i) ((c0 s).M.out land 1) w; eq "vp1 never written" ((c0 s).M.out land 2) 0;
          eq "oe on vp0 only" (c0 s).M.oe 1) want);
  test "eng.pktx051_outcrc_during_packet_pending_then_discarded" (fun () ->
      let prog = [ 0xD184; 0x98D2; ldi_x 8; outb0; 0xD204; wtick; djnz 3; 0xD188; wtick; park ] in
      let s, h = run1 ~cfg:tx_cfg prog in
      vfun := (fun _ -> 2);
      goto s (h + 60); ok "pending in the DATA phase" ((c0 s).M.rq_outcrc <> None);
      goto s (h + 100); ok "discarded after the release" ((c0 s).M.rq_outcrc = None);
      eq "CRC_P" (field s "core0.CRC_P") 0; ok "warning" (warned s "OUTCRC"));

  (* ---------------- packet receive ---------------- *)
  test "eng.pkrx012_013_ack_received" (fun () ->
      let s, _, _ = rx_states (U.packet_states (U.pid_packet 0xD2)) in
      let c = c0 s in
      eq "PIDREG" c.M.pidreg 0xD2; eqb "PKT_EOP" c.M.pkt_eop true; eqb "CRC_OK (valid handshake)" c.M.crc_ok true;
      eqb "STUFF_ERR" c.M.stuff_err false; eqb "BARE_EOP" c.M.bare_eop false; eq "RX_PH" (field s "core0.RX_PH") 0);
  test "eng.pkrx013_pid_classes" (fun () ->
      List.iter (fun (pid, valid) ->
          let s, _, _ = rx_states (U.packet_states (U.pid_packet pid)) in
          eq (pr "PIDREG 0x%02X" pid) (c0 s).M.pidreg pid; eqb (pr "verdict 0x%02X" pid) (c0 s).M.crc_ok valid)
        [ (0xE1, false); (0x69, false); (0xA5, false); (0x2D, false); (0xC3, false); (0x4B, false); (0xD2, true);
          (0x5A, true); (0x1E, true); (0x3C, true) ]);
  test "eng.pkrx014_pid_check_failure" (fun () ->
      let s, _, _ = rx_states (U.packet_states (U.pid_packet 0xD3)) in
      eqb "CRC_OK" (c0 s).M.crc_ok false; eqb "PKT_EOP" (c0 s).M.pkt_eop true);
  test "eng.pkrx016_017_token" (fun () ->
      let payload = U.bits_of_string "00001110010" in
      let s, _, _ = rx_states (U.packet_states (U.token 0x69 payload)) in
      eq "ISR = ADDR | ENDP << 7" (c0 s).M.isr 0x270; eq "ISR_CNT" (c0 s).M.isr_cnt 11;
      eqb "CRC_OK" (c0 s).M.crc_ok true;
      let bad = U.byte_bits 0x69 @ payload @ U.bits_of_string "01111" in
      let s, _, _ = rx_states (U.packet_states bad) in
      eqb "CRC_OK with a CRC5 error" (c0 s).M.crc_ok false);
  test "eng.pkrx018_data_through_holdback" (fun () ->
      let s, _, _ = rx_states (U.packet_states (U.data 0xC3 [ 0; 1; 2; 3 ])) in
      ok "FIFO: payload words, then the status word" ((c0 s).M.rxf = [ 0x0100; 0x0302; 0x4400 ]);
      eq "ISR cleared" (c0 s).M.isr_cnt 0; eqb "CRC_OK" (c0 s).M.crc_ok true);
  test "eng.pkrx033_status_word_odd_n" (fun () ->
      let s, _, _ = rx_states (U.packet_states (U.data 0x4B [ 0x23; 0x45; 0x67 ])) in
      ok "FIFO" ((c0 s).M.rxf = [ 0x4523; 0x6367 ]));
  test "eng.pkrx019_rx_accept_0" (fun () ->
      let s, _, _ = rx_states ~cfg:(pkt_cfg ~acc:0 ()) (U.packet_states (U.data 0xC3 [ 0; 1; 2; 3 ])) in
      ok "nothing stored" ((c0 s).M.rxf = []); eqb "CRC_OK" (c0 s).M.crc_ok true; eqb "PKT_EOP" (c0 s).M.pkt_eop true);
  test "eng.pkrx022_030_dribble" (fun () ->
      List.iter (fun t ->
          let s, _, _ = rx_states (U.packet_states ~dribble:t (U.data 0xC3 [ 0; 1; 2; 3 ])) in
          ok (pr "FIFO with dribble t = %d" t) ((c0 s).M.rxf = [ 0x0100; 0x0302; 0x4400 ]))
        [ 0; 1; 3; 7 ]);
  test "eng.pkrx031_stuff_error_in_a_byte" (fun () ->
      let s, _, _ = rx_states (U.packet_states ~stuffed:false (U.data 0xC3 [ 0xFF; 0xFF ])) in
      eqb "STUFF_ERR" (c0 s).M.stuff_err true; eqb "CRC_OK" (c0 s).M.crc_ok false;
      let last = List.nth (c0 s).M.rxf (List.length (c0 s).M.rxf - 1) in
      eq "status bit 15" ((last lsr 15) land 1) 1; eq "status bit 14" ((last lsr 14) land 1) 0);
  test "eng.pkrx015_close_in_pid_phase" (fun () ->
      let s, _, _ = rx_states (U.packet_states [ 1; 0; 0; 1 ]) in
      eqb "PKT_EOP" (c0 s).M.pkt_eop true; eqb "CRC_OK" (c0 s).M.crc_ok false; ok "no status word" ((c0 s).M.rxf = []));
  test "eng.pkrx021_nine_bytes_invalid" (fun () ->
      let s, _, _ = rx_states (U.packet_states (U.data 0xC3 [ 1; 2; 3; 4; 5; 6; 7; 8; 9 ])) in
      eqb "CRC_OK" (c0 s).M.crc_ok false;
      let last = List.nth (c0 s).M.rxf (List.length (c0 s).M.rxf - 1) in
      eq "status n = 9, invalid" (last land 0xFF00) 0x0900);
  test "eng.pkrx034_fifo_full_at_status_push" (fun () ->
      let prog = List.init 6 (fun _ -> 0xC6A0) @ [ park ] in
      let s, _, _ = rx_states ~prog (U.packet_states (U.data 0xC3 [ 0; 1; 2; 3 ])) in
      eq "FIFO count" (List.length (c0 s).M.rxf) 8; eqb "OVERRUN" (c0 s).M.overrun true; eq "ISR cleared" (c0 s).M.isr_cnt 0);
  test "eng.pkrx039_066_clock_recovery_rate_and_skew" (fun () ->
      List.iter (fun (rate, skew) ->
          let bytes = [ 0x11; 0x22; 0x33; 0x44; 0x55; 0x66; 0x77; 0x88 ] in
          let s, _, _ = rx_states ~p:(p_usb *. rate) ~skew (U.packet_states (U.data 0xC3 bytes)) in
          ok (pr "8-byte DATA0 at rate %.3f skew %d" rate skew)
            ((c0 s).M.rxf = [ 0x2211; 0x4433; 0x6655; 0x8877; 0x4800 ]))
        [ (1.015, 5); (0.985, -5); (1.015, -5); (0.985, 5); (1.0, 10) ]);
  test "eng.pkrx040_rx_en_0" (fun () ->
      let s, _, _ = rx_states ~cfg:(pkt_cfg ~be_ctl:0 ()) (U.packet_states (U.pid_packet 0xD2)) in
      eqb "PKT_EOP" (c0 s).M.pkt_eop false; eq "PIDREG" (c0 s).M.pidreg 0);
  test "eng.pkrx041_diff0_single_ended_receive" (fun () ->
      let s, _, _ = rx_states ~cfg:(pkt_cfg ~pins:0x24 ()) (U.packet_states (U.pid_packet 0xD2)) in
      eq "PIDREG" (c0 s).M.pidreg 0xD2; eqb "CRC_OK" (c0 s).M.crc_ok true);
  let se0_test w want =
    let s, h = run1 ~cfg:(pkt_cfg ()) [ park ] in
    let t = h + 100 in
    vfun := (fun n -> if n >= t && n < t + w then 0 else 2);
    goto s (t + w + 1);
    eqb (pr "BARE_EOP after an SE0 of %d cycles" w) (c0 s).M.bare_eop want
  in
  test "eng.pkrx002_005_se0_widths" (fun () ->
      List.iter (fun (w, want) -> se0_test w want) [ (12, false); (21, false); (22, true); (32, true) ]);
  test "eng.pkrx008_009_invalid_eop" (fun () ->
      let s, h = run1 ~cfg:(pkt_cfg ()) [ park ] in
      let t = h + 100 in
      vfun := (fun n -> if n >= t && n < t + 32 then 0 else if n >= t + 32 && n < t + 40 then 1 else 2);
      goto s (t + 50); eqb "no BARE_EOP after SE0 then K" (c0 s).M.bare_eop false);
  test "eng.pkrx011_sync_variants" (fun () ->
      List.iter (fun (sync_bits, found) ->
          let s, _, _ = rx_states (U.packet_states ~sync_bits (U.pid_packet 0xD2)) in
          eqb (pr "PKT_EOP with SYNC %s" (U.string_of_bits sync_bits)) (c0 s).M.pkt_eop found;
          eqb "BARE_EOP otherwise" (c0 s).M.bare_eop (not found))
        [ (U.sync, true); ([ 0; 0; 0; 0; 1 ], true); ([ 0; 0; 0; 1 ], true); ([ 0; 0; 1 ], false) ]);
  test "eng.pkrx043_clr_pkt_same_cycle_as_close" (fun () ->
      let states = U.packet_states (U.pid_packet 0xD2) in
      let s, h = run1 ~cfg:(pkt_cfg () @ [ (0x10, 0x0000) ]) [ 0xD110 ] in
      let t0 = h + 40 in
      vfun := U.v_of_states ~t0 ~p:p_usb states;
      (* e: first J cycle after the EOP's SE0 *)
      let e = ref (t0 + 1) in
      while not (!vfun !e = 2 && !vfun (!e - 1) = 0) do incr e done;
      goto s (!e + 1); eqb "close wins over CLR_PKT in e" (c0 s).M.pkt_eop true;
      goto s (!e + 2); eqb "cleared by the next CLR_PKT" (c0 s).M.pkt_eop false);
  test "eng.shift014_collision_firmware_insert" (fun () ->
      let s, _, _ = rx_states ~cfg:(pkt_cfg ~shift:0 () @ [ (0x10, 0x0000) ]) ~prog:[ 0xC540 (* INB vp2 *) ]
          (U.packet_states (U.token 0x69 (U.bits_of_string "00001110010"))) in
      eqb "OVERRUN" (c0 s).M.overrun true; ok "reported" (warned s "collision"));
  test "eng.pkrx080_host_error_diff_change_in_packet" (fun () ->
      let states = U.packet_states (U.data 0xC3 [ 0; 1; 2; 3 ]) in
      let s, h = run1 ~cfg:(pkt_cfg ()) [ park ] in
      let t0 = h + 40 in
      vfun := U.v_of_states ~t0 ~p:p_usb states;
      goto s (t0 + 600);
      ok "RX_PH <> HUNT" (field s "core0.RX_PH" <> 0);
      ignore (step s ~op:(wcfg 0 0x13 0x24));
      eqb "stopped" (step s).M.valid false);

  (* ---------------- receive and transmit together ---------------- *)
  test "eng.pktx026_turnaround_nak_reply" (fun () ->
      (* host sends IN; firmware: LDI TR; WAIT PKTEOP,TR,ANC; slot; CTL PKT_TX_START; NAK; H = 0x005FFF *)
      let prog = [ 0x97FF (* LDI TR,#2047 *); 0x5330; park; 0xD184; ldi_osr 0x5A; ldi_x 8; outb0; wtick; djnz 6;
                   0xD188; 0xD108; wtick; park ] in
      let cfg = pkt_cfg ~be_ctl:0x03 () @ [ (0x04, 0x5FFF) ] in
      let states = U.packet_states (U.token 0x69 (U.bits_of_string "00001110010")) in
      let s, h = run1 ~cfg prog in
      let t0 = h + 40 in
      vfun := U.v_of_states ~t0 ~p:p_usb states;
      let e = ref (t0 + 1) in
      while not (!vfun !e = 2 && !vfun (!e - 1) = 0) do incr e done;
      let d = !e + 1 in
      goto s (d + 1); eq "WAIT met in d = e+1, slot skipped" (c0 s).M.pc 3;
      goto s (d + 96); eq "latches untouched (reset value) in d+96" ((c0 s).M.out land 3) 0;
      goto s (d + 97); eq "first SYNC K at edge d+97" ((c0 s).M.out land 3) 1; eq "OE" (c0 s).M.oe 3);
  test "eng.loopback_data0_core0_to_core1_and_mask" (fun () ->
      let bits = U.byte_bits 0xC3 @ U.bytes_bits [ 0; 1; 2; 3 ] in
      let words = [ 0x00C3; 0x0201; 0x0003 ] in
      let dev = [ (0x11, 0x0065); (0x13, 0x34); (0x08, 0x03); (0x02, 0x2155); (0x06, 0x70); (0x14, 22); (0x00, 0x0400) ] in
      let rcv = [ (0x11, 0x0065); (0x13, 0x34); (0x08, 0x02); (0x02, 0x2155); (0x06, 0x70); (0x14, 22); (0x00, 0x0800);
                  (0x0E, 1) ] in
      let prog = [ 0xD184; ldi_x (List.length bits); outb0; wtick; djnz 2; 0xD188; wtick; park ] in
      let s = setup ~progs:[ (0, prog); (1, [ park ]) ]
          ~ops:(List.map (fun (a, d) -> wcfg 0 a d) dev @ List.map (fun (a, d) -> wcfg 1 a d) rcv
                @ [ wcfg 3 0x03 0x0021; wcfg 3 0x05 0 ] @ List.map (push 0) words) () in
      vfun := (fun _ -> 0x40);
      ignore (step s ~op:(start 1));
      ignore (start_core s 0);
      idle s 3000;
      let c1 = core s 1 in
      ok "core1 FIFO" (c1.M.rxf = [ 0x0100; 0x0302; 0x4400 ]); eq "core1 PIDREG" c1.M.pidreg 0xC3;
      eqb "core1 CRC_OK" c1.M.crc_ok true;
      eqb "core0 never decodes its own packet" (c0 s).M.pkt_eop false; eq "core0 PIDREG" (c0 s).M.pidreg 0);

  (* ---------------- B1, export, per-core reset, VCD ---------------- *)
  test "eng.beg045_b1_registers_change_only_at_ticks" (fun () ->
      let names = [ "NRZI_ST"; "STUFF_CNT"; "CRC_R"; "TX_PH"; "SLOT_CNT"; "CRC_P"; "END_P"; "RXBIT"; "TXCLS"; "SYNC_Z";
                    "PIDREG"; "RX_BITS"; "HB"; "CRC_BB"; "STF_PEND"; "STF_STK"; "ACC_L" ] in
      let snap s = List.map (fun n -> field s ("core0." ^ n)) names in
      let states = U.packet_states (U.data 0xC3 [ 0; 1; 2; 3 ]) in
      let s, h = run1 ~cfg:(pkt_cfg ~be_ctl:0x03 ()) [ park ] in
      vfun := U.v_of_states ~t0:(h + 40) ~p:p_usb states;
      for _ = 1 to 2600 do
        let before = snap s in
        let o = step s in
        if snap s <> before && not o.M.mons.(0).M.tick then raise (Check (pr "B1 change without a tick at %d" (s.M.counter - 1)))
      done;
      ok "the packet was received" ((c0 s).M.rxf <> []));
  test "eng.beg047_per_core_reset_clears_the_engine" (fun () ->
      let s, h, _ = rx_states (U.packet_states (U.pid_packet 0xD2)) in
      ignore h;
      ignore (step s ~op:(creset 0));
      eq "PIDREG" (c0 s).M.pidreg 0; eqb "PKT_EOP" (c0 s).M.pkt_eop false; eq "NRZI_ST" (field s "core0.NRZI_ST") 0;
      eq "BE_PINS kept" (c0 s).M.cfg.(0x13) 0x34);
  test "eng.export_engine_values" (fun () ->
      let s = fresh () in
      List.iter (fun n -> ignore (field s ("core0." ^ n)))
        [ "NRZI_ST"; "TX_PH"; "RX_PH"; "SE0_CNT"; "EOPQ"; "LAST_JK"; "HB"; "SYNC_Z" ];
      ok "shadow unit exported (part 2b2)" (List.mem_assoc "core0.SHD.0.K" (M.export s)));
  test "vcd.pins_and_changes" (fun () ->
      let s, h = run1 ~ops:[ wcfg 3 0x00 1; wcfg 3 0x05 0 ] [ 0xCA11; park ] in
      let vcd = Vcd.create ~period_ns:20 () in
      for _ = 1 to 6 do let v = !vfun s.M.counter in let o = step s in Vcd.sample vcd ~v o done;
      let txt = Vcd.contents vcd in
      ok "header" (contains txt "$enddefinitions $end");
      let lines = String.split_on_char '\n' txt in
      let id =
        match List.find_opt (fun l -> contains l " uo_out_0 $end") lines with
        | Some l -> List.nth (String.split_on_char ' ' l) 3
        | None -> raise (Check "no uo_out_0 variable")
      in
      (* samples are cycles h+1 .. h+6; uo_out[0] becomes 1 in cycle h+3, the third sample, at time 40 *)
      let rec after_time = function
        | [] -> raise (Check "no #40")
        | "#40" :: tl -> tl
        | _ :: tl -> after_time tl
      in
      let block = let rec upto = function [] -> [] | l :: tl -> if String.length l > 0 && l.[0] = '#' then [] else l :: upto tl in upto (after_time lines) in
      ok "uo_out_0 rises at #40" (List.mem ("1" ^ id) block);
      ignore h)

(* ---- second batch: gaps found by the engine mutants (receipts/15) and further checklist bins ---- *)
let run2 () =
  test "eng.pin029_direct_write_beats_engine" (fun () ->
      (* engine emits 1 at the tick of h+8; SETV vp0=0 retires in h+8: the direct write wins, NRZI_ST advances *)
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x01) ] [ nop; nop; ldi_osr 1; outb0; nop; nop; 0xC810; park ] in
      check_out s [ (h + 9, 0) ];
      eq "engine state advanced as if written" (field s "core0.NRZI_ST") 1);
  test "eng.pktx028_eop_in_s0_masked" (fun () ->
      let prog = List.init 24 (fun _ -> nop) @ [ 0xD184; park ] in
      let s, h = run1 ~cfg:tx_cfg_ext prog in
      vfun := (fun n -> if n >= h + 5 && n < h + 28 then 0 else 2);
      goto s (h + 29);
      eq "packet started at s0 = h+28" (field s "core0.TX_PH") 1;
      eqb "no BARE_EOP from an EOP in s0" (c0 s).M.bare_eop false);
  test "eng.beg022_strobes_accumulate" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x800); (0x0A, 0x15); (0x0D, 4 lsl 6) ] [ 0xD181; 0xD182; park ] in
      goto s (h + 8);
      ok "both pending" ((c0 s).M.rq_crc_init && (c0 s).M.rq_be_reset);
      goto s (h + 9);
      ok "both applied" (not ((c0 s).M.rq_crc_init || (c0 s).M.rq_be_reset)); eq "CRC_R" (field s "core0.CRC_R") 0x15);
  test "eng.beg036_pair_on_one_latch_vp_b_wins" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x01); (0x13, 0x10) ] [ nop; nop; ldi_osr 1; outb0; park ] in
      check_out s [ (h + 9, 0) ]; eq "NRZI_ST (K)" (field s "core0.NRZI_ST") 1);
  test "eng.beg076_outb_to_vp_b_in_pair_mode" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x400); (0x08, 0x01); (0x13, 0x14) ] [ ldi_osr 1; 0xC420; park ] in
      check_out ~mask:3 s [ (h + 4, 2) ]; ok "reported" (warned s "VP_B"));
  test "eng.pktx016_start_while_transmitting" (fun () ->
      let s, h = run1 ~cfg:tx_cfg_ext [ 0xD184; nop; nop; nop; 0xD184; park ] in
      vfun := (fun _ -> 2);
      goto s (h + 9); eq "still SYNC" (field s "core0.TX_PH") 1; eq "SLOT_CNT" (field s "core0.SLOT_CNT") 5;
      ok "reported" (warned s "being transmitted"));
  test "eng.pktx023_tx_en_cleared_mid_packet" (fun () ->
      let s, h = run1 ~cfg:tx_cfg_ext ack_prog_ext in
      vfun := (fun _ -> 2);
      (* cleared after the last OUTB (h+63): later OUTBs would be direct writes (isa 2.7) and abort the packet *)
      goto s (h + 65);
      ignore (step s ~op:(wcfg 0 0x08 0x02));
      goto s (h + 77); eq "EOP done, RELEASE next" (field s "core0.TX_PH") 6;
      goto s (h + 81); eq "released" (c0 s).M.oe 0; eq "IDLE" (field s "core0.TX_PH") 0;
      eqb "no abort" (c0 s).M.underrun false);
  test "eng.tick026_anchor_beats_rephase" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x800); (0x08, 0x02); (0x13, 0x04); (0x11, 0x0010); (0x06, 0x01) ] [ 0x4A10; park ] in
      vfun := (fun n -> if n >= h + 11 then 2 else 0);
      goto s (h + 12); eq "ACC = p - h (anchor), not p/2 (re-phase)" (c0 s).M.acc 1792);
  test "eng.tick037_restart_in_a_due_engine_tick" (fun () ->
      let s, h = run1 ~cfg:[ (0x02, 0x800); (0x08, 0x01); (0x0A, 0x15); (0x0D, 4 lsl 6) ] [ 0xD181; ldi_osr 1; outb0; park ] in
      goto s (h + 8);
      ignore (step s ~op:(wcfg 0 0x02 0x800));
      ok "nothing emitted, request kept" ((c0 s).M.out land 1 = 0 && (c0 s).M.txhold.M.tv && (c0 s).M.rq_crc_init);
      goto s (h + 17);
      ok "emitted at the tick h+16 after the restart" ((c0 s).M.out land 1 = 1 && not (c0 s).M.rq_crc_init));
  test "eng.beg046_halted_monitor_frozen" (fun () ->
      let s, h = run1 ~cfg:(pkt_cfg ()) [ park ] in
      vfun := (fun n -> if n >= h + 10 then 0 else 2);
      goto s (h + 15);
      ignore (step s ~op:(stop 0));
      let c = field s "core0.SE0_CNT" in
      eq "SE0_CNT counted h+10..h+15" c 6;
      idle s 15; eq "frozen while halted" (field s "core0.SE0_CNT") 6);
  test "eng.pkrx001_monitor_off" (fun () ->
      let s, h = run1 ~cfg:(pkt_cfg ~be_ctl:0 ()) [ park ] in
      vfun := (fun n -> if n >= h + 10 then 0 else 2);
      goto s (h + 40); eq "SE0_CNT held at 0" (field s "core0.SE0_CNT") 0; eq "EOPQ" (field s "core0.EOPQ") 0);
  test "eng.pkrx007_se0_min_0_acts_as_1" (fun () ->
      let s, h = run1 ~cfg:(pkt_cfg () @ [ (0x14, 0) ]) [ park ] in
      vfun := (fun n -> if n = h + 100 then 0 else 2);
      goto s (h + 102); eqb "BARE_EOP after a 1-cycle SE0" (c0 s).M.bare_eop true);
  test "eng.beg077_inb_on_vp_b_in_packet_mode" (fun () ->
      let s, _, _ = rx_states ~prog:[ 0x5300; 0xC520; park ] (U.packet_states (U.pid_packet 0xD2)) in
      eq "ISR = RXBIT of the last PID bit" (c0 s).M.isr 1; eq "ISR_CNT" (c0 s).M.isr_cnt 1);
  test "eng.pktx014_abort_after_handshake_pid_is_valid_at_own_receiver" (fun () ->
      let dev = [ (0x11, 0x0065); (0x13, 0x34); (0x08, 0x03); (0x02, 0x2155); (0x06, 0x70); (0x14, 22) ] in
      let rcv = [ (0x11, 0x0065); (0x13, 0x34); (0x08, 0x02); (0x02, 0x2155); (0x06, 0x70); (0x14, 22); (0x00, 0x0800) ] in
      let prog = [ 0xD184; 0x98D2; ldi_x 8; outb0; wtick; djnz 3; park ] in
      let s = setup ~progs:[ (0, prog); (1, [ park ]) ]
          ~ops:(List.map (fun (a, d) -> wcfg 0 a d) dev @ List.map (fun (a, d) -> wcfg 1 a d) rcv
                @ [ wcfg 3 0x03 0x0021; wcfg 3 0x05 0 ]) () in
      vfun := (fun _ -> 0x40);
      ignore (step s ~op:(start 1));
      ignore (start_core s 0);
      idle s 1500;
      eqb "core0 UNDERRUN (abort)" (c0 s).M.underrun true;
      let c1 = core s 1 in
      eq "core1 PIDREG" c1.M.pidreg 0xD2; eqb "core1 PKT_EOP" c1.M.pkt_eop true;
      eqb "core1 verdict: valid handshake" c1.M.crc_ok true; eqb "stuff error only in the dropped tail" c1.M.stuff_err false)

(* ---- third batch ---- *)
let run3 () =
  test "eng.pkrx010_keepalive_never_releases_wait_pktEOP" (fun () ->
      let states = [ U.SE0; U.SE0; U.J ] @ List.init 10 (fun _ -> U.J) @ U.packet_states (U.pid_packet 0xD2) in
      let s, h = run1 ~cfg:(pkt_cfg ()) [ 0x5300 (* WAIT PKTEOP *); ldi_x 1; park ] in
      let t0 = h + 40 in
      vfun := U.v_of_states ~t0 ~p:p_usb states;
      goto s (t0 + int_of_float (5. *. p_usb));
      eqb "keep-alive: BARE_EOP" (c0 s).M.bare_eop true; eq "WAIT PKTEOP not released" (c0 s).M.x 0;
      goto s (U.end_cycle ~t0 ~p:p_usb states + 10);
      eq "released by the ACK" (c0 s).M.x 1; eqb "PKT_EOP" (c0 s).M.pkt_eop true);
  test "eng.pkrx037_bus_reset_bare_eop_at_its_end" (fun () ->
      let s, h = run1 ~cfg:(pkt_cfg ()) [ park ] in
      let t = h + 50 in
      vfun := (fun n -> if n >= t && n < t + 200 then 0 else 2);
      goto s (t + 199); eqb "not yet" (c0 s).M.bare_eop false;
      goto s (t + 201); eqb "BARE_EOP at the end of the reset" (c0 s).M.bare_eop true);
  test "eng.pktx037_tick_unit_timeout_skips_owned_slots" (fun () ->
      (* no OUTB: SYNC s0..s7, abort s8..s14, EOP s15..s17, release s18 are owned; s19 = h+80 is delivered *)
      let s, h = run1 ~cfg:(tx_cfg_ext @ [ (0x01, 0x10) ]) [ 0xD184; 0x9001 (* LDI TR,#1 *); 0x6520; ldi_x 7; park ] in
      vfun := (fun _ -> 2);
      goto s (h + 80); eqb "no delivered tick yet" (c0 s).M.tickp false; eq "DELAY waiting" (c0 s).M.pc 2;
      goto s (h + 81); eq "DELAY retires in h+81" (c0 s).M.pc 2;
      goto s (h + 82); eq "slot" (c0 s).M.pc 3; eqb "UNDERRUN from the abort" (c0 s).M.underrun true;
      goto s (h + 83); eq "x" (c0 s).M.x 7)
