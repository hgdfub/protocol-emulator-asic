(* Delivery 5: the order of a core's instruction event against its pin events in one cycle (isa 8.9.3 lines
   7382-7388: "after all pin events of a core, that core's instruction event (ASSERT or trap)"; 3.14.4 line
   2338). core0 in SHADOW; an ASSERT failing (FAIL #k) in the cycle of an EXTRA, and in the cycle of a LATE on
   the highest vpin. (shd.lat007_priority_pin_before_assert and shd.lat020_trap_and_late_one_cycle cover a
   LATE with a failing ASSERT and with a trap.) *)
open H
module S = T_shadow

let run () =
  test "shd.d5_instruction_event_after_pin_events_same_cycle" (fun () ->
      (* EXTRA on vp0 (second unexplained change in h+14) and FAIL #9 retiring in h+14 *)
      let s = S.shd ([ S.setx 0 1 ] @ S.nops 11 @ [ 0x65C9 (* FAIL #9 *); 0x6500 ]) in
      let h = S.begin_ s (fun h -> S.lvl [ (h + 5, 1); (h + 12, 0); (h + 14, 1) ]) in
      S.go s (h + 20);
      S.events_are "EXTRA, then the ASSERT" [ (h + 14, S.extra, 0, -6); (h + 14, S.fw, 0, 0) ];
      eq "second event is the ASSERT (code 9)" (snd (List.nth (S.events ()) 1)).M.code 9;
      eq "latch takes the EXTRA" s.M.latch.M.kind S.extra; eq "latch code" s.M.latch.M.code 0;
      eq "counter" s.M.divcnt 2;
      (* LATE on vp3, the last pin, and FAIL #5 retiring in the same cycle h+10 *)
      let s = S.shd ~check:8 ([ 0xCA88 (* SETX vp3 = 1 *) ] @ S.nops 7 @ [ 0x65C5 (* FAIL #5 *); 0x6500 ]) in
      let h = S.begin_ s (fun _ -> S.lvl []) in
      S.go s (h + 15);
      S.events_are "LATE on vp3, then the ASSERT" [ (h + 10, S.late, 3, 6); (h + 10, S.fw, 0, 0) ];
      eq "latch vpin 3" s.M.latch.M.lvpin 3; eq "latch kind LATE" s.M.latch.M.kind S.late;
      eq "counter" s.M.divcnt 2)
