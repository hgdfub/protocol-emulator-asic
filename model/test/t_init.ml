(* Delivery 2 (part 2c), first half: INIT claims and FOLLOW (isa 8.11.3, 8.11.4, 8.6.3 with iend; 7.5.6,
   7.5.8). The INIT hold itself, its timeout, operands and the INIT k report are tested since part 2a and
   delivery 1. Conventions as t_shadow.ml: core0 in SHADOW, CHECK vp0, vpN observes ui_in[N], h = START OP
   cycle, the instruction at index i retires in h+2+i; NCO_PER 0x800 (P = 8) and H = 4.0 unless stated. *)
open H
module S = T_shadow

let nop = 0x2500
let park = 0x6500
let anchor = 0x4510                 (* WAIT ALWAYS,ANC *)
let init_hi v = 0xD304 lor v        (* INIT vpV,HIGH *)
let init_lo v = 0xD300 lor v        (* INIT vpV,LOW *)
let nops = S.nops
let setx = S.setx
let setv = S.setv
let setd = S.setd
let outb = S.outb
let lvl = S.lvl
let late = S.late
let extra = S.extra
let k_iclaim = 7

let base_cfg follow = [ (0x02, 0x800); (0x04, 0x0400); (0x06, if follow then 0x02 else 0x00) ]

(* run and return the tick cycles of core0 in [a, b), logging events as t_shadow does *)
let ticks s a b =
  let l = ref [] in
  while s.M.counter < b do
    let c = s.M.counter in
    let o = S.st s in
    if c >= a && o.M.mons.(0).M.tick then l := c :: !l
  done;
  List.rev !l

let eq_ticks what got want =
  if got <> want then
    raise (Check (Printf.sprintf "%s: ticks got [%s], want [%s]" what
                    (String.concat "; " (List.map string_of_int got)) (String.concat "; " (List.map string_of_int want))))

(* FOLLOW run: the same program and line with FOLLOW_EN = 1 and = 0; ticks relative to h in [a, b) *)
let fol ?build ?(e = 5) ?(l = 5) ?(check = 1) ?(learn = false) ?(cfg = []) ?(ops = fun _ _ -> ()) prog line a b =
  let one follow =
    let s = S.shd ?build ~e ~l ~check ~learn ~cfg:(base_cfg follow @ cfg) prog in
    let h = S.begin_ s line in
    ops s h;
    List.map (fun c -> c - h) (ticks s (h + a) (h + b))
  in
  (one true, one false)

(* SETX vp0=1 at h+2, ANCHOR at h+12, SETV vp0=0 at t = h+13 *)
let p_fol = [ setx 0 1 ] @ nops 9 @ [ anchor; setv 0 0; park ]

let run () =
  (* ================= INIT claims (isa 8.11.3, 8.6.3 step 2 with iend) ================= *)
  test "init.init016_iclaim_on_released_pin_absorbed_by_level" (fun () ->
      let s = S.shd ~cfg:(base_cfg false) [ init_hi 0; setx 0 1; park ] in
      let h = S.begin_ s (fun h -> lvl [ (h + 10, 1) ]) in
      S.go s (h + 11);
      eq "ICLAIM after the peer edge (released pin)" (S.kk s 0) k_iclaim; eq "A" (S.aa s 0) 1;
      S.go s (h + 12);
      eq "LEVEL absorbs it" (S.kk s 0) S.k_level;
      S.go s (h + 30); S.no_events "events"; S.accepts_are "no ACCEPT" []);
  test "init.init027_iclaim_edge_to_p_silent" (fun () ->
      let s = S.shd ~cfg:(base_cfg false) ([ setx 0 0 ] @ nops 9 @ [ init_hi 0; setv 0 1; park ]) in
      let h = S.begin_ s (fun h -> lvl [ (h + 20, 1) ]) in
      S.go s (h + 21);
      eq "ICLAIM on the driven pin" (S.kk s 0) k_iclaim;
      S.go s (h + 40);
      S.no_events "events"; S.accepts_are "accepted without an err: no ACCEPT" []);
  test "init.init028_iclaim_edge_to_not_p_extra" (fun () ->
      (* E = 2: a plain claim would expire as EXTRA at once; the INIT claim waits for the event *)
      let s = S.shd ~e:2 ~cfg:(base_cfg false) ([ setx 0 1 ] @ nops 10 @ [ init_hi 0; setv 0 0; park ]) in
      let h = S.begin_ s (fun h -> lvl [ (h + 20, 1); (h + 24, 0) ]) in
      S.go s (h + 40);
      S.events_are "events" [ (h + 10, late, 0, 6); (h + 21, extra, 0, -3) ];
      S.accepts_are "the EDGE installed after the EXTRA" [ (h + 24, 0, 0) ]);
  test "init.init029_iclaim_absorbed_by_rel" (fun () ->
      let s = S.shd ~e:2 ~cfg:(base_cfg false) ([ setx 0 0 ] @ nops 9 @ [ init_hi 0; setd 0 0; park ]) in
      let h = S.begin_ s (fun h -> lvl [ (h + 20, 1) ]) in
      S.go s (h + 40);
      S.no_events "no EXTRA: the REL absorbs the INIT claim"; eq "NONE" (S.kk s 0) S.k_none);
  test "init.init017_iclaim_counted_by_learn_slot" (fun () ->
      let s = S.shd ~learn:true ~cfg:(base_cfg false) [ init_hi 0; outb 0; park ] in
      let h = S.begin_ s (fun h -> lvl [ (h + 10, 1) ]) in
      S.go s (h + 12);
      eq "LRN" (S.kk s 0) S.k_lrn; eq "Y = 1: the claim is the slot's change" (S.yy s 0) 1;
      S.go s (h + 30); S.no_events "events"; S.accepts_are "no ACCEPT for an INIT claim" []);
  test "init.init018_edge_with_claim_pending" (fun () ->
      let s = S.shd ~cfg:(base_cfg false) ([ setx 0 1 ] @ nops 9 @ [ init_hi 0; park ]) in
      let h = S.begin_ s (fun h -> lvl [ (h + 5, 1); (h + 18, 0); (h + 19, 1) ]) in
      S.go s (h + 20);
      S.events_are "second unexplained change" [ (h + 19, extra, 0, -6) ];
      eq "INIT edge not kept" (S.kk s 0) S.k_none);
  test "init.init025_edge_consumed_by_edge_window" (fun () ->
      let s = S.shd ~cfg:(base_cfg false) ([ setx 0 0 ] @ nops 9 @ [ setv 0 1; init_hi 0; park ]) in
      let h = S.begin_ s (fun h -> lvl [ (h + 15, 1) ]) in
      S.go s (h + 16);
      eq "no INIT claim" (S.kk s 0) S.k_none; eq "hold ended" (S.field s "core0.INIT_HOLD") 0;
      S.go s (h + 30); S.no_events "events"; S.accepts_are "the EDGE" [ (h + 15, 0, 0) ]);
  test "init.shd035_iclaim_age_saturates" (fun () ->
      let s = S.shd ~cfg:(base_cfg false) [ init_hi 0; park ] in
      let h = S.begin_ s (fun h -> lvl [ (h + 10, 1) ]) in
      S.go s (h + 600);
      eq "ICLAIM never expires" (S.kk s 0) k_iclaim; eq "A saturates at 511" (S.aa s 0) 511;
      S.no_events "events");
  test "init.init019_no_check_anchor_only" (fun () ->
      let s = S.shd ~check:0 ~cfg:(base_cfg false) [ init_hi 0; park ] in
      let h = S.begin_ s (fun h -> lvl [ (h + 10, 1) ]) in
      let tk = ticks s (h + 10) (h + 20) in
      eq_ticks "anchor at d - λ: tick 0 at d + ⌈H - 3⌉" (List.map (fun c -> c - h) tk) [ 11; 19 ];
      eq "no claim" (S.kk s 0) S.k_none);

  (* ================= FOLLOW (isa 8.11.4) ================= *)
  test "fol.fol001_late_peer_delays_ticks" (fun () ->
      let on, off = fol p_fol (fun h -> lvl [ (h + 5, 1); (h + 18, 0) ]) 13 40 in
      eq_ticks "FOLLOW on, err +2" on [ 16; 26; 34 ]; eq_ticks "FOLLOW off" off [ 16; 24; 32 ]);
  test "fol.fol002_early_peer_upper_clamp" (fun () ->
      let on, off = fol p_fol (fun h -> lvl [ (h + 5, 1); (h + 11, 0) ]) 13 33 in
      eq_ticks "FOLLOW on, err -5: next tick in the next cycle" on [ 14; 22; 30 ];
      eq_ticks "FOLLOW off" off [ 16; 24; 32 ]);
  test "fol.fol003_err0_no_change_negative_acc_kept" (fun () ->
      let on, off = fol ~cfg:[ (0x04, 0x1400) ] p_fol (fun h -> lvl [ (h + 5, 1); (h + 16, 0) ]) 13 45 in
      eq_ticks "FOLLOW on" on [ 32; 40 ]; eq_ticks "FOLLOW off" off [ 32; 40 ]);
  test "fol.fol004_late_peer_lower_clamp" (fun () ->
      let on, off = fol ~cfg:[ (0x02, 0x400) ] p_fol (fun h -> lvl [ (h + 5, 1); (h + 21, 0) ]) 13 30 in
      eq_ticks "FOLLOW on, err +5 clamped at 0" on [ 16; 20; 25; 29 ];
      eq_ticks "FOLLOW off" off [ 16; 20; 24; 28 ]);
  test "fol.fol005_two_pins_lowest_vpin" (fun () ->
      let two h n = lvl [ (h + 5, 1); (h + 18, 0) ] n lor (lvl [ (h + 5, 1); (h + 18, 0) ] n lsl 1) in
      let on, _ = fol ~check:3 ([ 0xCA33 ] @ nops 9 @ [ anchor; setv 1 0; nop; setv 0 0; park ]) two 13 40 in
      eq_ticks "vp0 err 0, vp1 err 2: vp0 decides" on [ 16; 24; 32 ];
      let on, _ = fol ~check:3 ([ 0xCA33 ] @ nops 9 @ [ anchor; setv 0 0; nop; setv 1 0; park ]) two 13 40 in
      eq_ticks "vp0 err 2, vp1 err 0: vp0 decides" on [ 16; 26; 34 ]);
  test "fol.fol006_no_correction_for_level" (fun () ->
      let on, off = fol [ anchor; setx 0 1; park ] (fun h -> lvl [ (h + 8, 1) ]) 3 30 in
      eq_ticks "a LEVEL onset is not an ACCEPT" on off);
  test "fol.fol006_no_correction_for_iclaim" (fun () ->
      let on, off = fol ([ setx 0 0 ] @ nops 9 @ [ init_hi 0; setv 0 1; park ]) (fun h -> lvl [ (h + 20, 1) ]) 13 50 in
      eq_ticks "an INIT claim accepted without an err" on off);
  test "fol.fol007_anchor_beats_follow" (fun () ->
      let prog = [ setx 0 1 ] @ nops 9 @ [ setv 0 0 ] @ nops 4 @ [ anchor; park ] in
      let on, off = fol prog (fun h -> lvl [ (h + 5, 1); (h + 17, 0) ]) 13 40 in
      eq_ticks "ACCEPT in the anchor cycle" on off);
  test "fol.fol007_follow_beats_rephase" (fun () ->
      (* generic receive with clock recovery on vp1 (ui_in[1]), whose line changes in the ACCEPT cycle *)
      let line h n = lvl [ (h + 5, 1); (h + 18, 0) ] n lor (lvl [ (h + 18, 1) ] n lsl 1) in
      let one fl =
        let s = S.shd ~cfg:[ (0x02, 0x800); (0x04, 0x0400); (0x06, if fl then 0x03 else 0x01); (0x08, 0x02); (0x13, 0x04) ] p_fol in
        let h = S.begin_ s line in
        List.map (fun c -> c - h) (ticks s (h + 13) (h + 30))
      in
      eq_ticks "FOLLOW wins over the re-phase" (one true) [ 16; 26 ];
      eq_ticks "the re-phase alone" (one false) [ 16; 22 ]);
  test "fol.fol008_no_effect_core1_or_drive" (fun () ->
      let s = setup ~ops:[ wcfg 1 0x06 0x02 ] () in
      eq "FOLLOW_EN reads 0 on core1 (no shadow unit)" ((core s 1).M.cfg.(6) land 2) 0;
      let on, off = fol ~cfg:[] p_fol (fun h -> lvl [ (h + 5, 1); (h + 18, 0) ]) 13 40 in
      ignore on;
      let s = S.shd ~mode:false ~cfg:(base_cfg true) p_fol in
      let h = S.begin_ s (fun h -> lvl [ (h + 5, 1); (h + 18, 0) ]) in
      eq_ticks "DRIVE: no ACCEPT, no correction" (List.map (fun c -> c - h) (ticks s (h + 13) (h + 40))) off);
  test "fol.fol009_tick_of_the_cycle_unaffected" (fun () ->
      let prog = [ setx 0 1 ] @ nops 9 @ [ anchor ] @ nops 3 @ [ setv 0 0; park ] in
      let on, off = fol prog (fun h -> lvl [ (h + 5, 1); (h + 14, 0) ]) 13 33 in
      eq_ticks "the tick of the ACCEPT cycle h+16 stays" on [ 16; 19; 27 ];
      eq_ticks "FOLLOW off" off [ 16; 24; 32 ]);
  test "fol.fol010_learn_slot_accept" (fun () ->
      let on, off = fol ~learn:true [ anchor; outb 0; park ] (fun h -> lvl [ (h + 8, 1) ]) 3 25 in
      eq_ticks "learn slot ACCEPT err +2" on [ 6; 16; 24 ]; eq_ticks "FOLLOW off" off [ 6; 14; 22 ]);
  test "fol.fol011_follow_en_by_cfgw" (fun () ->
      let prog = [ 0x8002 (* LDI X 2 *); 0xD006 (* CFGW NCO_CTL, X *); setx 0 1 ] @ nops 7 @ [ anchor; setv 0 0; park ] in
      let s = S.shd ~cfg:(base_cfg false) prog in
      let h = S.begin_ s (fun h -> lvl [ (h + 5, 1); (h + 18, 0) ]) in
      eq_ticks "FOLLOW_EN set by firmware" (List.map (fun c -> c - h) (ticks s (h + 13) (h + 40))) [ 16; 26; 34 ]);
  test "fol.tick038_restart_beats_follow" (fun () ->
      let on, _ =
        fol ~ops:(fun s h -> S.op_at s (h + 13) (wcfg 0 0x02 0x400)) p_fol (fun h -> lvl [ (h + 5, 1); (h + 11, 0) ]) 13 22
      in
      eq_ticks "the restart in the ACCEPT cycle wins" on [ 17; 21 ]);
  test "build.cfg032_follow_rtl_0" (fun () ->
      let b = { M.default_build with follow_rtl = false } in
      let on, off = fol ~build:b p_fol (fun h -> lvl [ (h + 5, 1); (h + 18, 0) ]) 13 40 in
      eq_ticks "FOLLOW_EN reads 0: no correction" on off)
