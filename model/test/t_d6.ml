(* Delivery 6: the A2 rulings of 2026-11-15 that change the model. Q63: several LEARN inserts in one cycle (the
   engine's bit, else the lowest vpin's; every other learned bit dropped with OVERRUN <- 1; the isa 2.4 rows of
   an inserting INB/INBC, a PUSH or an engine action apply first). Q71: a CHECK[VP_A] 1 -> 0 write clears the
   engine learn request REQ. (Q68: test diag.init_k_after_an_init_anchor_reading in t_d4.ml.) Plus the U1M
   cell at 50 MHz with E = L = 22 (batch 3 option (c)). *)
open H
module S = T_shadow

let el_cfg = [ (0x02, 0x800); (0x08, 0x01) ]
let c0 s = core s 0

(* engine learn slot on vp0 (OUTB in h+2, tick h+8, sample h+13, inserted at the tick of h+16) and a direct
   learn slot on vp1 (learn OUTB in h+11, sampled in h+16); vp0 learns 1, vp1 learns 0 *)
let eng_and_direct extra =
  let s = S.shd ~e:1 ~l:2 ~check:3 ~learn:true ~cfg:el_cfg ([ S.outb 0 ] @ S.nops 8 @ [ S.outb 1 ] @ extra @ [ 0x6500 ]) in
  let h = S.begin_ s (fun h c -> S.lvl [ (h + 11, 1) ] c) in
  (s, h)

let run () =
  test "lrn.q63_engine_bit_beats_direct_bit" (fun () ->
      let s, h = eng_and_direct [] in
      S.go s (h + 16);
      eq "nothing inserted before h+16" (c0 s).M.isr_cnt 0;
      S.go s (h + 17);
      eq "one insert" (c0 s).M.isr_cnt 1; eq "the engine's bit" ((c0 s).M.isr land 1) 1;
      eqb "the dropped direct bit sets OVERRUN" (c0 s).M.overrun true;
      eq "vp1's latch still takes its learned level" (((c0 s).M.out lsr 1) land 1) 0;
      eq "vp0's latch took the engine's learned level" ((c0 s).M.out land 1) 1);
  test "lrn.q63_lowest_vpin_of_two_direct_bits" (fun () ->
      (* two direct learn slots (vp1, vp2) sampled in one cycle: L 20 -> 2 written in h+10, in effect from h+11,
         resolves both; vp1 learns 1, vp2 learns 0; the order of the two OUTBs does not matter *)
      List.iter (fun (first, second) ->
          let s = S.shd ~e:1 ~l:20 ~check:6 ~learn:true (S.nops 2 @ [ S.outb first; S.outb second; 0x6500 ]) in
          let h = S.begin_ s (fun h c -> S.lvl [ (h + 7, 1) ] c lsl 1) in
          S.op_at s (h + 10) (wcfg 0 0x19 ((2 lsl 8) lor 1));
          eq "nothing inserted before h+11" (c0 s).M.isr_cnt 0;
          S.go s (h + 12);
          eq "one insert" (c0 s).M.isr_cnt 1; eq "vp1's bit (the lowest vpin)" ((c0 s).M.isr land 1) 1;
          eqb "OVERRUN" (c0 s).M.overrun true)
        [ (1, 2); (2, 1) ]);
  test "lrn.q63_inserting_inb_drops_every_learned_bit" (fun () ->
      let s, h = eng_and_direct (S.nops 4 @ [ 0xC560 (* INB vp3, reads 0, in h+16 *) ]) in
      S.go s (h + 17);
      eq "only the INB's bit" (c0 s).M.isr_cnt 1; eq "INB bit 0" ((c0 s).M.isr land 1) 0;
      eqb "OVERRUN" (c0 s).M.overrun true);
  test "lrn.q71_check_vpa_1_to_0_clears_req" (fun () ->
      let s = S.shd ~e:1 ~l:2 ~learn:true ~cfg:el_cfg [ S.outb 0; 0x6500 ] in
      let h = S.begin_ s (fun _ -> S.lvl []) in
      S.go s (h + 10);
      eq "REQ set by the engine learn slot of h+8" (S.field s "core0.LEARN.REQ") 1;
      S.op_at s (h + 10) (wcfg 0 0x18 0x10);   (* LEARN stays 1, CHECK[VP_A = vp0] 1 -> 0 *)
      eq "REQ cleared with the write's effect" (S.field s "core0.LEARN.REQ") 0;
      eq "the pin's state NONE" (S.kk s 0) S.k_none);
  test "appl.u1m_50_e22_compensated_h" (fun () ->
      (* batch 3 option (c): U1M at 50 MHz E = L = 22, H = P - 2, +-2 % and +-2.25 % (delivery 4 method) *)
      List.iter (fun np ->
          let r = T_appl.utx ~frames:8 ~hcomp:1 ~pcode:0x003200 ~np ~e:22 ~l:22 () in
          eq ("no report " ^ r.T_appl.first) r.T_appl.nev 0)
        [ (2500, 51); (2500, 49); (20000, 409); (20000, 391) ])
