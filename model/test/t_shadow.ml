(* Delivery 1 (part 2b2), second half: the shadow unit of isa chapter 8 without INIT and FOLLOW (E/L windows,
   EDGE/LEVEL/REL, claims, the divergence latch and counter, LEARN with engine learn), cycle-exact from
   isa 8.4-8.10 (8.6.3 normative). Test names carry the bin. Unless stated: core0 in SHADOW, CHECK vp0,
   E = L = 5 (W0 = -2, W1 = 8, WC = 2), vpN observes ui_in[N] (INSEL 0x3210), h = the START OP cycle, so the
   instruction at index i (all 1-cycle) retires in h+2+i. *)
open H

let pr = Printf.sprintf
let nop = 0x2500
let park = 0x6500
let wtick = 0x4000
let ldi_x n = 0x8000 lor n
let ldi_osr n = 0x9800 lor n
let djnz t = 0xC000 lor t
let nops n = List.init n (fun _ -> nop)
let set_ kind v l = 0xC800 lor (kind lsl 8) lor (1 lsl (4 + v)) lor (l lsl v)
let setv v l = set_ 0 v l
let setd v l = set_ 1 v l
let setx v l = set_ 2 v l
let outb ?(e = false) ?(ss = 0) v = 0xC400 lor (v lsl 5) lor (if e then 0x10 else 0) lor ss
let c0 s = core s 0
let field = T_engine.field
let contains = T_engine.contains
let warned = T_engine.warned

let late = 1
let extra = 2
let fw = 3

(* ---- event and ACCEPT log (newest first) ---- *)
let evs : (int * M.latch) list ref = ref []
let acs : (int * (int * int * int)) list ref = ref []

let st ?op s =
  let c = s.M.counter in
  let o = step ?op s in
  List.iter (fun e -> evs := (c, e) :: !evs) o.M.events;
  List.iter (fun a -> acs := (c, a) :: !acs) o.M.accepts;
  o

let go s n = while s.M.counter < n do ignore (st s) done
let op_at s n o = go s n; ignore (st ~op:o s)

let show (c, (e : M.latch)) =
  pr "[c=%d core%d k%d v%d exp%d obs%d err%d code0x%02X pc%d]" c e.M.lcore e.M.kind e.M.lvpin e.M.expected
    e.M.observed e.M.err e.M.code e.M.lpc

let events () = List.rev !evs

let events_are what want =
  let got = List.map (fun (c, (e : M.latch)) -> (c, e.M.kind, e.M.lvpin, e.M.err)) (events ()) in
  if got <> want then
    raise (Check (pr "%s: got %s, want %s" what (String.concat " " (List.map show (events ())))
                    (String.concat " " (List.map (fun (c, k, v, er) -> pr "[c=%d k%d v%d err%d]" c k v er) want))))

let no_events what = events_are what []

let accepts_are what want =
  let got = List.rev_map (fun (c, a) -> (c, a)) !acs in
  let got = List.filter_map (fun (c, (core, v, er)) -> if core = 0 then Some (c, v, er) else None) got in
  if got <> want then
    raise (Check (pr "%s: got %s, want %s" what
                    (String.concat " " (List.map (fun (c, v, er) -> pr "(c=%d v%d err%d)" c v er) got))
                    (String.concat " " (List.map (fun (c, v, er) -> pr "(c=%d v%d err%d)" c v er) want))))

let ev_fields what (c, (e : M.latch)) ~cycle ~kind ~vpin ~exp ~obs ~err ~code =
  eq (what ^ " cycle") c cycle; eq (what ^ " kind") e.M.kind kind; eq (what ^ " vpin") e.M.lvpin vpin;
  eq (what ^ " expected") e.M.expected exp; eq (what ^ " observed") e.M.observed obs;
  eq (what ^ " err") e.M.err err; eq (what ^ " code") e.M.code code

(* level of a line given its changes (ascending cycles) *)
let lvl ?(init = 0) changes n = List.fold_left (fun acc (c, v) -> if n >= c then v else acc) init changes

(* per-pin shadow state *)
let kk ?(core = 0) s v = field s (pr "core%d.SHD.%d.K" core v)
let aa ?(core = 0) s v = field s (pr "core%d.SHD.%d.A" core v)
let yy ?(core = 0) s v = field s (pr "core%d.SHD.%d.Y" core v)
let k_none = 0
let k_start = 1
let k_edge = 2
let k_level = 3
let k_rel = 4
let k_lrn = 5
let k_claim = 6

let shd ?build ?(e = 5) ?(l = 5) ?(check = 1) ?(learn = false) ?(od = 0) ?(insel = 0x3210) ?(cfg = []) ?(ops = [])
    ?(mode = true) prog =
  evs := []; acs := [];
  setup ?build ~progs:[ (0, prog) ]
    ~ops:([ wcfg 0 0x11 insel; wcfg 0 0x12 od; wcfg 0 0x19 ((l lsl 8) lor e);
            wcfg 0 0x18 (check lor (if learn then 0x10 else 0)) ]
          @ List.map (fun (a, d) -> wcfg 0 a d) cfg @ (if mode then [ mode_shadow 0 ] else []) @ ops) ()

(* START core0 in the current cycle h with V = f h; returns h *)
let begin_ s f =
  let h = s.M.counter in
  vfun := f h;
  ignore (st ~op:(start 0) s);
  h

(* SETX vp0=1 at h+2, SETV vp0=0 at t = h+23, PARK at index 22 *)
let p1 = [ setx 0 1 ] @ nops 20 @ [ setv 0 0; park ]

let run () =
  (* ================= the worked examples of isa 8.6.6 (E = L = 5) ================= *)
  test "shd.shd004_on_time" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 26, 0) ]) in
      go s (h + 45);
      no_events "events"; accepts_are "accepts" [ (h + 26, 0, 0) ]);
  test "shd.shd005_late_within_l" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 31, 0) ]) in
      go s (h + 45);
      no_events "events"; accepts_are "accepts" [ (h + 31, 0, 5) ]);
  test "shd.shd006_lat001_late_by_one" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1) ]) in
      go s (h + 31);
      ok "no ATTN before" (not (M.attn s));
      ignore (st s);
      events_are "events" [ (h + 31, late, 0, 6) ];
      ev_fields "LATE" (List.hd (events ())) ~cycle:(h + 31) ~kind:late ~vpin:0 ~exp:0 ~obs:1 ~err:6 ~code:0;
      let l = s.M.latch in
      eq "latch kind" l.M.kind 1; eq "latch cycle" l.M.lcycle (h + 31); eq "latch core" l.M.lcore 0;
      eq "latch PC (PARK)" l.M.lpc 22; eq "latch vpin" l.M.lvpin 0; eq "latch err" l.M.err 6;
      eq "export LATCH.ERR" (field s "LATCH.ERR") 6;
      eq "counter" s.M.divcnt 1;
      ok "ATTN from h+32" (M.attn s); ok "TRIG_OUT h+32" (M.trig s);
      ignore (st s); ok "TRIG_OUT h+33" (M.trig s);
      ignore (st s); ok "TRIG_OUT low h+34" (not (M.trig s)));
  test "shd.shd007_early_claim_accepted" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 21, 0) ]) in
      go s (h + 45);
      no_events "events"; accepts_are "accepts" [ (h + 23, 0, -5) ]);
  test "shd.shd008_too_early" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 20, 0) ]) in
      go s (h + 45);
      events_are "events" [ (h + 22, extra, 0, -6); (h + 31, late, 0, 6) ];
      ev_fields "EXTRA" (List.hd (events ())) ~cycle:(h + 22) ~kind:extra ~vpin:0 ~exp:1 ~obs:0 ~err:(-6) ~code:0;
      eq "counter" s.M.divcnt 2; eq "latch keeps the first" s.M.latch.M.kind extra);
  test "shd.shd009_lat002_glitch" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 12, 0); (h + 14, 1); (h + 26, 0) ]) in
      go s (h + 45);
      events_are "events" [ (h + 14, extra, 0, -6) ];
      ev_fields "EXTRA" (List.hd (events ())) ~cycle:(h + 14) ~kind:extra ~vpin:0 ~exp:0 ~obs:1 ~err:(-6) ~code:0;
      eq "export LATCH.ERR (9-bit two's complement)" (field s "LATCH.ERR") 0x1FA;
      eq "export LATCH.KIND" (field s "LATCH.KIND") 2);
  test "shd.shd010_od_ack_after_lsb0" (fun () ->
      let s = shd ~od:1 [ setx 0 0; park ] in
      let h = begin_ s (fun h -> lvl ~init:0 [ (h + 3, 1); (h + 5, 0) ]) in
      go s (h + 30);
      no_events "events"; eq "K after the window" (kk s 0) k_none);
  test "shd.shd011_od_ack_from_high" (fun () ->
      let s = shd ~od:1 [ setx 0 0; park ] in
      let h = begin_ s (fun h -> lvl ~init:1 [ (h + 5, 0) ]) in
      go s (h + 30);
      no_events "slave pulls low in the window";
      let s = shd ~od:1 [ setx 0 0; park ] in
      let h = begin_ s (fun _ -> lvl ~init:1 []) in
      go s (h + 30);
      events_are "line stays high" [ (h + 10, late, 0, 6) ];
      ev_fields "LATE" (List.hd (events ())) ~cycle:(h + 10) ~kind:late ~vpin:0 ~exp:0 ~obs:1 ~err:6 ~code:0);

  (* ================= EDGE, LEVEL, REL, claims ================= *)
  test "shd.shd012_edge_window_bounds" (fun () ->
      for d = -2 to 8 do
        let s = shd p1 in
        let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 23 + d, 0) ]) in
        go s (h + 45);
        no_events (pr "d = %d" d);
        accepts_are (pr "d = %d" d) [ (h + 23 + max d 0, 0, d - 3) ]
      done;
      (* E = 1: a change at t+1 is before the window: EXTRA err -2 *)
      let s = shd ~e:1 p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 24, 0) ]) in
      go s (h + 45);
      events_are "E = 1, change at t+1" [ (h + 24, extra, 0, -2) ]);
  test "shd.shd012_change_away_from_y_while_pending" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 12, 0); (h + 25, 1) ]) in
      go s (h + 45);
      events_are "events" [ (h + 14, extra, 0, -6); (h + 25, extra, 0, -1) ]);
  test "shd.shd013_level_late_then_claims" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl [ (h + 14, 1); (h + 26, 0) ]) in
      go s (h + 45);
      events_are "events" [ (h + 10, late, 0, 6); (h + 16, extra, 0, -6) ];
      ev_fields "LATE" (List.hd (events ())) ~cycle:(h + 10) ~kind:late ~vpin:0 ~exp:1 ~obs:0 ~err:6 ~code:0;
      accepts_are "the later EDGE" [ (h + 26, 0, 0) ]);
  test "shd.shd014_shd028_rel_installed_e0_e1" (fun () ->
      let prog = [ setx 0 1 ] @ nops 20 @ [ setd 0 0; park ] in
      (* E = 0: REL installed (W0 - 1 = 2); a change at t+2 is EXTRA err -1, at t+3 released *)
      let s = shd ~e:0 prog in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 25, 0) ]) in
      go s (h + 24);
      eq "K = REL after the release" (kk s 0) k_rel; eq "Y = the held level" (yy s 0) 1;
      go s (h + 45);
      events_are "E = 0, change at t+2" [ (h + 25, extra, 0, -1) ];
      let s = shd ~e:0 prog in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 26, 0); (h + 28, 1); (h + 30, 0) ]) in
      go s (h + 45);
      no_events "E = 0, changes from t+3 on are released";
      let s = shd ~e:1 prog in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 24, 0) ]) in
      go s (h + 45);
      events_are "E = 1, change at t+1" [ (h + 24, extra, 0, -2) ];
      let s = shd ~e:1 prog in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 25, 0) ]) in
      go s (h + 45);
      no_events "E = 1, change at t+2");
  test "shd.shd015_rel_not_installed_e2_e5" (fun () ->
      let prog = [ setx 0 1 ] @ nops 20 @ [ setd 0 0; park ] in
      let s = shd ~e:2 prog in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 24, 0) ]) in
      go s (h + 24); eq "K = NONE after the release (E = 2)" (kk s 0) k_none;
      go s (h + 45); no_events "E = 2, change at t+1 released";
      let s = shd ~e:5 prog in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 21, 0) ]) in
      go s (h + 45); no_events "E = 5, claim of age 2 matched by the REL";
      let s = shd ~e:2 prog in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 23, 0) ]) in
      go s (h + 45); events_are "E = 2, change in the REL cycle" [ (h + 23, extra, 0, -3) ]);
  test "shd.shd015_rel_second_early_change_e5" (fun () ->
      (* isa 8.5.3 (s13-w3a): for E >= λ+1 only the first change in [t+λ-E, t] can be the early release *)
      let s = shd ~e:5 ([ setx 0 1 ] @ nops 20 @ [ setd 0 0; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 21, 0); (h + 22, 1) ]) in
      go s (h + 45);
      events_are "second change while the claim is pending" [ (h + 22, extra, 0, -6) ]);
  test "shd.shd016_claim_matched_by_edge" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 22, 0) ]) in
      go s (h + 45);
      no_events "events"; accepts_are "accepts" [ (h + 23, 0, -4) ]);
  test "shd.shd017_claim_then_edge_other_level" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl [ (h + 22, 1); (h + 26, 0) ]) in
      go s (h + 45);
      events_are "events" [ (h + 10, late, 0, 6); (h + 23, extra, 0, -6) ];
      accepts_are "the EDGE installed after the EXTRA" [ (h + 26, 0, 0) ]);
  test "shd.shd018_claim_absorbed_by_level" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 22, 0) ]) in
      op_at s (h + 22) (wcfg 0 0x12 1);   (* VPIN_OD 0 -> 1 from h+23: md Z without an event *)
      go s (h + 24);
      eq "K = LEVEL (the claim absorbed)" (kk s 0) k_level; eq "Y" (yy s 0) 0;
      go s (h + 45);
      no_events "events"; accepts_are "no ACCEPT for a LEVEL" []);
  test "shd.shd019_unexplained_change_e012" (fun () ->
      List.iter (fun e ->
          let s = shd ~e [ setx 0 1; park ] in
          let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 14, 0) ]) in
          go s (h + 30);
          events_are (pr "E = %d" e) [ (h + 14, extra, 0, -(e + 1)) ])
        [ 0; 1; 2 ]);
  test "shd.shd020_claim_e3_same_cycle_only" (fun () ->
      let s = shd ~e:3 p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 23, 0) ]) in
      go s (h + 45);
      no_events "change in the event cycle"; accepts_are "accepts" [ (h + 23, 0, -3) ];
      let s = shd ~e:3 p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 22, 0) ]) in
      go s (h + 45);
      events_are "change one cycle before" [ (h + 22, extra, 0, -4); (h + 31, late, 0, 6) ]);
  test "shd.shd021_lat005_overlap_edge" (fun () ->
      let prog = [ setx 0 1 ] @ nops 20 @ [ setv 0 0; nop; setv 0 1; nop; setv 0 0; park ] in
      let s = shd prog in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 30, 0) ]) in
      go s (h + 45);
      events_are "events" [ (h + 25, fw, 0, -1); (h + 27, fw, 0, -1) ];
      ev_fields "0x41" (List.hd (events ())) ~cycle:(h + 25) ~kind:fw ~vpin:0 ~exp:1 ~obs:1 ~err:(-1) ~code:0x41;
      accepts_are "the last EDGE accepted" [ (h + 30, 0, 0) ]);
  test "shd.shd022_overlap_level_and_rel" (fun () ->
      let s = shd [ setx 0 1; nop; setv 0 0; park ] in
      let h = begin_ s (fun h -> lvl []) in
      go s (h + 20);
      events_are "LEVEL pending" [ (h + 4, fw, 0, -1); (h + 12, late, 0, 6) ];
      ev_fields "0x41" (List.hd (events ())) ~cycle:(h + 4) ~kind:fw ~vpin:0 ~exp:0 ~obs:0 ~err:(-1) ~code:0x41;
      let s = shd ~e:0 ([ setx 0 1 ] @ nops 12 @ [ setd 0 0; setx 0 1; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1) ]) in
      go s (h + 30);
      events_are "REL pending (E = 0)" [ (h + 16, fw, 0, -2) ];
      ev_fields "0x41" (List.hd (events ())) ~cycle:(h + 16) ~kind:fw ~vpin:0 ~exp:1 ~obs:1 ~err:(-2) ~code:0x41);
  test "shd.shd023_event_in_resolving_cycle" (fun () ->
      let s = shd ([ setx 0 1 ] @ nops 20 @ [ setv 0 0 ] @ nops 7 @ [ setv 0 1; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1) ]) in
      go s (h + 45);
      events_are "LATE cycle" [ (h + 31, late, 0, 6); (h + 39, late, 0, 6) ];
      let s = shd ([ setx 0 1 ] @ nops 20 @ [ setv 0 0; nop; nop; setv 0 1; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 26, 0); (h + 29, 1) ]) in
      go s (h + 45);
      no_events "accept cycle"; accepts_are "both accepted" [ (h + 26, 0, 0); (h + 29, 0, 0) ]);
  test "shd.shd024_attribution_example" (fun () ->
      let s = shd ([ setx 0 0 ] @ nops 20 @ [ setv 0 1 ] @ nops 7 @ [ setv 0 0; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 26, 1); (h + 30, 0) ]) in
      go s (h + 50);
      no_events "events"; accepts_are "accepts" [ (h + 26, 0, 0); (h + 31, 0, -4) ]);
  test "shd.shd025_el_write_moves_bound" (fun () ->
      let s = shd ~l:10 p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1) ]) in
      op_at s (h + 28) (wcfg 0 0x19 ((2 lsl 8) lor 5));
      go s (h + 45);
      events_are "L 10 -> 2 under a pending EDGE" [ (h + 29, late, 0, 3) ];
      let s = shd ~e:8 [ setx 0 1; park ] in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 15, 0) ]) in
      op_at s (h + 17) (wcfg 0 0x19 ((5 lsl 8) lor 5));
      go s (h + 30);
      events_are "E 8 -> 5 under a claim" [ (h + 18, extra, 0, -6) ]);
  test "shd.shd026_vpin_od_write_no_event" (fun () ->
      let s = shd [ setx 0 1; park ] in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 15, 0); (h + 25, 1) ]) in
      op_at s (h + 12) (wcfg 0 0x12 1);
      go s (h + 14); eq "K kept" (kk s 0) k_none;
      op_at s (h + 20) (wcfg 0 0x12 0);
      go s (h + 35);
      events_are "only the change on the driven pin" [ (h + 27, extra, 0, -6) ]);
  test "shd.shd027_halted_frozen" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 30, 0) ]) in
      op_at s (h + 27) (stop 0);
      go s (h + 28); eq "A at the halt" (aa s 0) 5; eq "K" (kk s 0) k_edge;
      go s (h + 40); eq "A frozen" (aa s 0) 5;
      op_at s (h + 40) (start 0);
      go s (h + 50);
      events_are "LATE after 3 more processed cycles" [ (h + 44, late, 0, 6) ]);
  test "shd.cls019_set_same_value_no_event" (fun () ->
      let s = shd [ setx 0 1; nop; nop; setv 0 1; setx 0 1; park ] in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1) ]) in
      go s (h + 30);
      no_events "no event, no 0x41"; eq "K" (kk s 0) k_none);

  (* ================= START, MODE switch, CHECK writes, per-core reset ================= *)
  test "shd.shd001_start_on_mode_switch" (fun () ->
      (* core0 drives vp0 in DRIVE, then STOP and switch to SHADOW: START; the refetch cycle installs LEVEL(1) *)
      let s = shd ~mode:false [ setx 0 1; park ] in
      let h = begin_ s (fun _ -> lvl []) in
      op_at s (h + 5) (stop 0);
      go s (h + 8); eq "K NONE in DRIVE" (kk s 0) k_none;
      op_at s (h + 8) (mode_shadow 0);
      eq "K START from h+9" (kk s 0) k_start;
      op_at s (h + 10) (start 0);   (* refetch u = h+11 *)
      go s (h + 12); eq "K = LEVEL from u" (kk s 0) k_level; eq "Y" (yy s 0) 1; eq "A" (aa s 0) 1;
      go s (h + 25);
      events_are "LATE at u+8" [ (h + 19, late, 0, 6) ];
      let s = shd ~mode:false [ park ] in
      let h = begin_ s (fun _ -> lvl []) in
      op_at s (h + 5) (stop 0); op_at s (h + 8) (mode_shadow 0); op_at s (h + 10) (start 0);
      go s (h + 12); eq "released pin: NONE" (kk s 0) k_none);
  test "shd.shd002_check_writes" (fun () ->
      let s = shd ~check:0 p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 26, 0) ]) in
      op_at s (h + 5) (wcfg 0 0x18 1);
      eq "START at the write's effect edge" (kk s 0) k_start;
      go s (h + 7); eq "the START cycle installs LEVEL(mn)" (kk s 0) k_level;
      op_at s (h + 24) (wcfg 0 0x18 0x13);   (* LEARN and CHECK[1] change, CHECK[0] stays *)
      go s (h + 25); eq "pending EDGE kept" (kk s 0) k_edge;
      op_at s (h + 28) (wcfg 0 0x18 0x10);
      eq "CHECK 1 -> 0: NONE" (kk s 0) k_none;
      go s (h + 45); no_events "events"; accepts_are "accepts" [ (h + 26, 0, 0) ]);
  test "shd.shd038_start_cycle_setv_absorbed" (fun () ->
      let s = shd ~check:0 (nops 4 @ [ setx 0 1; park ]) in
      let h = begin_ s (fun _ -> lvl []) in
      op_at s (h + 5) (wcfg 0 0x18 1);   (* START at edge h+6; SETX retires in u = h+6 *)
      go s (h + 7); eq "LEVEL(mn) with reference u" (kk s 0) k_level; eq "A" (aa s 0) 1;
      go s (h + 20);
      events_are "LATE at u+8" [ (h + 14, late, 0, 6) ]);
  test "shd.shd039_start_cycle_learn_outb_no_slot" (fun () ->
      let s = shd ~check:0 ~learn:true (nops 4 @ [ outb 0; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 8, 1) ]) in
      op_at s (h + 5) (wcfg 0 0x18 0x11);
      go s (h + 7); eq "NONE (no learn slot)" (kk s 0) k_none;
      go s (h + 30);
      eq "no insert" (c0 s).M.isr_cnt 0; no_events "events");
  test "shd.shd003_run026_per_core_reset" (fun () ->
      let s = shd [ setx 0 1; park ] in
      let h = begin_ s (fun _ -> lvl []) in
      op_at s (h + 10) (creset 0);   (* the LATE of h+10 is discarded *)
      no_events "no event in the reset cycle"; eq "counter" s.M.divcnt 0; eq "latch empty" s.M.latch.M.kind 0;
      ok "no TRIG_OUT" (not (M.trig s));
      eq "START from h+11" (kk s 0) k_start;
      op_at s (h + 12) (start 0);
      go s (h + 14); eq "latches cleared: NONE" (kk s 0) k_none;
      go s (h + 30);
      events_are "the program restarts at PC 0: SETX in h+14, LATE in h+22" [ (h + 22, late, 0, 6) ]);
  test "shd.shd037_shd047_mode_drive" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1) ]) in
      op_at s (h + 25) (stop 0);
      eq "EDGE pending" (kk s 0) k_edge;
      op_at s (h + 27) (mode_drive 0);
      eq "DRIVE: NONE" (kk s 0) k_none; eqb "MODE" (c0 s).M.shadow false;
      op_at s (h + 28) (mode_drive 0);
      eqb "DRIVE -> DRIVE accepted" s.M.op_rej false; eq "still NONE" (kk s 0) k_none;
      op_at s (h + 29) (start 0);
      go s (h + 50); no_events "no report in DRIVE");
  test "shd.shd046_mode_shadow_to_shadow" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 30, 0) ]) in
      op_at s (h + 25) (stop 0);
      op_at s (h + 27) (mode_shadow 0);
      eq "START" (kk s 0) k_start;
      op_at s (h + 35) (start 0);
      go s (h + 37); eq "LEVEL(0) from the latches" (kk s 0) k_level; eq "Y" (yy s 0) 0;
      go s (h + 60); no_events "the pending EDGE was dropped silently");

  (* ================= E <= 2 same-cycle cases ================= *)
  test "shd.shd041_change_with_edge_event_e012" (fun () ->
      List.iter (fun e ->
          let s = shd ~e p1 in
          let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 23, 0) ]) in
          go s (h + 45);
          events_are (pr "E = %d" e) [ (h + 23, extra, 0, -3) ];
          eq "nothing installed" (kk s 0) k_none)
        [ 0; 1; 2 ]);
  test "shd.shd042_change_with_rel_event_e01" (fun () ->
      List.iter (fun e ->
          let s = shd ~e ([ setx 0 1 ] @ nops 20 @ [ setd 0 0; park ]) in
          let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 23, 0) ]) in
          go s (h + 24); eq (pr "E = %d: REL not installed" e) (kk s 0) k_none;
          go s (h + 45);
          events_are (pr "E = %d" e) [ (h + 23, extra, 0, -3) ])
        [ 0; 1 ]);
  test "shd.shd043_change_with_learn_start" (fun () ->
      let s = shd ~e:2 ~learn:true ([ setx 0 1 ] @ nops 20 @ [ outb 0; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 23, 0) ]) in
      go s (h + 24);
      eq "LRN installed" (kk s 0) k_lrn; eq "Y = 0" (yy s 0) 0;
      go s (h + 45);
      events_are "events" [ (h + 23, extra, 0, -3) ]);
  test "shd.shd044_claim_aged_after_e_decrease" (fun () ->
      let s = shd ~e:8 p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 19, 0) ]) in
      op_at s (h + 22) (wcfg 0 0x19 ((5 lsl 8) lor 5));
      go s (h + 45);
      events_are "events" [ (h + 23, extra, 0, -7) ]);
  test "shd.shd045_two_late_extra_one_pin" (fun () ->
      let s = shd ~e:0 ~l:10 p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 30, 0) ]) in
      op_at s (h + 28) (wcfg 0 0x19 ((2 lsl 8) lor 0));
      go s (h + 45);
      events_are "LATE then EXTRA in one cycle" [ (h + 29, late, 0, 3); (h + 30, extra, 0, -1) ];
      let s = shd ~e:0 ~l:10 p1 in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 31, 0) ]) in
      op_at s (h + 30) (wcfg 0 0x19 ((2 lsl 8) lor 0));
      go s (h + 45);
      events_are "steps 1-2 and steps 3-4 in one cycle" [ (h + 31, late, 0, 3); (h + 31, extra, 0, -1) ];
      eq "counter +2" s.M.divcnt 2; eq "latch takes the steps 1-2 event" s.M.latch.M.kind late);

  (* ================= err extremes, two pins, latch priority ================= *)
  test "shd.shd034_err_extremes" (fun () ->
      let s = shd ~e:0 ~l:255 [ setx 0 1; park ] in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 265);
      events_are "L = 255" [ (h + 260, late, 0, 255) ];
      let s = shd ~e:255 ~l:0 [ setx 0 1; park ] in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 10, 0) ]) in
      go s (h + 270);
      events_are "E = 255" [ (h + 262, extra, 0, -256) ];
      eq "export LATCH.ERR = -256" (field s "LATCH.ERR") 0x100;
      let s = shd ~e:0 ~l:0 ([ setx 0 0 ] @ nops 17 @ [ setv 0 1; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 8, 1); (h + 278, 0) ]) in
      op_at s (h + 9) (wcfg 0 0x19 (255 lsl 8));
      go s (h + 285);
      events_are "away from y at A = 258" [ (h + 8, extra, 0, -1); (h + 278, extra, 0, 255) ]);
  test "shd.shd036_two_pins_one_cycle" (fun () ->
      let s = shd ~check:3 [ 0xCA33 (* SETX vp0,vp1 = 1 *); park ] in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 15);
      events_are "vp0 then vp1" [ (h + 10, late, 0, 6); (h + 10, late, 1, 6) ];
      eq "latch vpin 0" s.M.latch.M.lvpin 0; eq "counter" s.M.divcnt 2);
  test "shd.shd036_lat023_late_and_ldrop_one_pin" (fun () ->
      let s = shd ~learn:true ([ setx 0 1 ] @ nops 7 @ [ outb ~e:true ~ss:0 0; park ]) in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 12);
      events_are "LATE before FW 0x41" [ (h + 10, late, 0, 6); (h + 10, fw, 0, -3) ];
      ev_fields "ldrop" (List.nth (events ()) 1) ~cycle:(h + 10) ~kind:fw ~vpin:0 ~exp:0 ~obs:0 ~err:(-3) ~code:0x41;
      eq "latch LATE" s.M.latch.M.kind late; eq "counter" s.M.divcnt 2);
  test "shd.lat007_priority_pin_before_assert" (fun () ->
      let s = shd ~check:3 ([ 0xCA22 (* SETX vp1 = 1 *) ] @ nops 7 @ [ 0x65C9 (* FAIL #9 *); park ]) in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 15);
      events_are "vp1 LATE, then core0's ASSERT" [ (h + 10, late, 1, 6); (h + 10, fw, 0, 0) ];
      eq "latch takes the pin event" s.M.latch.M.lvpin 1; eq "latch kind" s.M.latch.M.kind late;
      eq "counter" s.M.divcnt 2);
  test "shd.lat001_late_entry_fields_vp2" (fun () ->
      let s = shd ~check:4 [ setx 2 1; nop; park ] in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 11);
      let l = s.M.latch in
      eq "kind" l.M.kind 1; eq "cycle" l.M.lcycle (h + 10); eq "core" l.M.lcore 0; eq "PC" l.M.lpc 2;
      eq "vpin" l.M.lvpin 2; eq "expected" l.M.expected 1; eq "observed" l.M.observed 0; eq "err" l.M.err 6;
      eq "code" l.M.code 0);
  test "shd.lat017_halt_on_div_pin_event" (fun () ->
      let s = shd ~cfg:[ (0x15, 1) ] ([ setx 0 1 ] @ nops 7 @ [ ldi_x 5; 0x8806 (* LDI Y 6 *); park ]) in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 15);
      eqs "halted" (ru (c0 s).M.run) "HALTED"; eq "the retiring LDI X completed" (c0 s).M.x 5;
      eq "PC = its successor" (c0 s).M.pc 9; eq "LDI Y not executed" (c0 s).M.y 0;
      let s = shd ~cfg:[ (0x15, 1) ] [ setx 0 1; park ] in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 15);
      eqs "halted (stalled PARK)" (ru (c0 s).M.run) "HALTED"; eq "PC stays at the PARK" (c0 s).M.pc 1);
  test "shd.lat020_trap_and_late_one_cycle" (fun () ->
      let s = shd ([ setx 0 1 ] @ nops 7 @ [ 0xFFFF ]) in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 15);
      events_are "pin event before the trap" [ (h + 10, late, 0, 6); (h + 10, fw, 0, 0) ];
      eq "trap code in the second event" (snd (List.nth (events ()) 1)).M.code 0x40;
      eq "latch LATE" s.M.latch.M.kind late; eq "counter" s.M.divcnt 2; eqb "ILL" (c0 s).M.ill true);
  test "shd.lat021_clear_keeps_shadow_state" (fun () ->
      let s = shd p1 in
      let h = begin_ s (fun h -> lvl []) in
      go s (h + 25);
      ok "LATE latched" (s.M.latch.M.kind = late);
      let k = kk s 0 and a = aa s 0 in
      op_at s (h + 25) clear_latch;
      eq "latch empty" s.M.latch.M.kind 0; eq "counter 0" s.M.divcnt 0;
      eq "K kept" (kk s 0) k; eq "A advanced as usual" (aa s 0) (a + 1));
  test "shd.run040_step_ended_by_latched_late" (fun () ->
      let s = shd ~cfg:[ (0x15, 1) ] [ setx 0 1; park ] in
      let h = s.M.counter in
      vfun := (fun _ -> 0);
      ignore (st ~op:(stepop 0) s);     (* SETX in h+2, HALTED from h+3, A = 1 *)
      op_at s (h + 5) (stepop 0);      (* refetch h+6 (A 1 -> 2), PARK stalls from h+7 *)
      go s (h + 20);
      events_are "A = 1 at the halt: LATE in the 8th processed cycle after it" [ (h + 13, late, 0, 6) ];
      eqs "halted" (ru (c0 s).M.run) "HALTED"; eqb "STEP 0" (c0 s).M.step false; eq "PC at the PARK" (c0 s).M.pc 1);

  (* ================= core1 DRIVE checked by core0 SHADOW; self-fed engine runs ================= *)
  test "shd.shd032_core1_drive_checked_by_core0" (fun () ->
      evs := []; acs := [];
      let prog = [ 0x5800 (* WAIT EVT0 *); setx 0 1 ] @ nops 15 @ [ setv 0 0 ] @ nops 15 @ [ setv 0 1; park ] in
      let s = setup ~progs:[ (0, prog); (1, prog) ]
          ~ops:[ wcfg 3 0x03 0x0005; wcfg 0 0x11 0x0005; wcfg 0 0x19 0; wcfg 0 0x18 1; mode_shadow 0 ] () in
      vfun := (fun _ -> 0);
      let h = s.M.counter in
      ignore (st ~op:(start 1) s); ignore (st ~op:(start 0) s);
      op_at s (h + 6) (wevt ~set:1 ~clr:0);
      go s (h + 60);
      no_events "E = L = 0"; accepts_are "accepts" [ (h + 27, 0, 0); (h + 43, 0, 0) ]);
  test "shd.shd029_self_fed_generic_engine" (fun () ->
      evs := []; acs := [];
      let cfg = [ (0x02, 0x400); (0x08, 0x1D); (0x09, 0x05); (0x0A, 0x1F); (0x0B, 0x1F); (0x0D, 0x12D) ] in
      let prog = [ ldi_osr 0x7F; ldi_x 8; setx 0 1; 0x5810 (* WAIT EVT0,ANC *); wtick; outb 0; wtick; djnz 5;
                   0xD204 (* OUTCRC 5 *); wtick; wtick; wtick; park ] in
      let s = setup ~progs:[ (0, prog); (1, prog) ]
          ~ops:(List.map (fun (a, d) -> wcfg 0 a d) cfg @ List.map (fun (a, d) -> wcfg 1 a d) cfg
                @ [ wcfg 3 0x03 0x0005; wcfg 0 0x11 0x0005; wcfg 0 0x19 0; wcfg 0 0x18 1; mode_shadow 0 ]) () in
      vfun := (fun _ -> 0);
      let h = s.M.counter in
      ignore (st ~op:(start 1) s); ignore (st ~op:(start 0) s);
      op_at s (h + 6) (wevt ~set:1 ~clr:0);
      let changes = ref 0 in
      while s.M.counter < h + 120 do
        let before = (core s 1).M.out land 1 in
        ignore (st s);
        if (core s 1).M.out land 1 <> before then incr changes
      done;
      ok "the DRIVE core emitted a frame" (!changes >= 4);
      no_events "E = L = 0";
      ok "every ACCEPT has err 0" (List.for_all (fun (_, (_, _, er)) -> er = 0) !acs);
      eq "one ACCEPT per DRIVE latch change of the frame" (List.length !acs) !changes);
  test "shd.shd029_self_fed_usb_packet" (fun () ->
      evs := []; acs := [];
      let cfg = [ (0x13, 0x34); (0x08, 0x03); (0x02, 0x400); (0x14, 22) ] in
      let prog = [ 0x5810; 0xD184; 0x98D2; ldi_x 8; outb 0; wtick; djnz 4; 0xD188; 0xD108; wtick; park ] in
      let s = setup ~progs:[ (0, prog); (1, prog) ]
          ~ops:(List.map (fun (a, d) -> wcfg 0 a d) cfg @ List.map (fun (a, d) -> wcfg 1 a d) cfg
                @ [ wcfg 1 0x11 0x0010; wcfg 3 0x03 0x0065; wcfg 0 0x11 0x0065; wcfg 0 0x19 0; wcfg 0 0x18 3;
                    mode_shadow 0 ]) () in
      vfun := (fun _ -> (1 lsl 1) lor (1 lsl 6));   (* J on the undriven lines *)
      let h = s.M.counter in
      ignore (st ~op:(start 1) s); ignore (st ~op:(start 0) s);
      op_at s (h + 6) (wevt ~set:1 ~clr:0);
      go s (h + 160);
      eq "core1 released the pins" (core s 1).M.oe 0;
      eq "core1 back to IDLE" (core s 1).M.tx_ph 0;
      ok "core0 predicted the packet" (List.length !acs >= 10);
      no_events "E = L = 0";
      ok "every ACCEPT has err 0" (List.for_all (fun (_, (_, _, er)) -> er = 0) !acs));

  (* ================= mute cores, SHD_PRESENT = 0b111 ================= *)
  test "shd.pin038_mute_core1" (fun () ->
      evs := []; acs := [];
      let s = setup ~progs:[ (1, [ setx 0 1; 0x65C7 (* FAIL #7 *); park ]) ] ~ops:[ mode_shadow 1 ] () in
      vfun := (fun _ -> 0);
      let h = s.M.counter in
      ignore (st ~op:(start 1) s);
      go s (h + 20);
      events_are "only the FW entry" [ (h + 3, fw, 0, 0) ];
      eq "latch core 1" s.M.latch.M.lcore 1; eq "code" s.M.latch.M.code 7;
      eq "latch written by SETX" ((core s 1).M.out land 1) 1;
      (* A2 ruling A10 (WP7 Q71, delivery 7): the export list is fixed; core1 has no shadow unit, its per-pin state
         is exported as 0 (this line asserted the name's absence up to delivery 6) *)
      eq "core1 per-pin state exported as 0 (no shadow unit)" (kk ~core:1 s 0) 0);
  test "build.cfg034_shd_present_111" (fun () ->
      evs := []; acs := [];
      let b = { M.default_build with shd_present = 7 } in
      let s = setup ~build:b ~progs:[ (0, [ setx 0 1; park ]); (1, [ setx 0 1; park ]) ]
          ~ops:[ wcfg 1 0x18 1; wcfg 1 0x19 0x0505; wcfg 1 0x15 1; wcfg 0 0x18 1; wcfg 0 0x19 0x0505;
                 mode_shadow 1; mode_shadow 0 ] () in
      eqb "CHECK writable on core1" s.M.op_rej false;
      vfun := (fun _ -> 0);
      let h = s.M.counter in
      ignore (st ~op:(start 1) s); ignore (st ~op:(start 0) s);
      go s (h + 20);
      (* core1: SETX at h+2, LATE at h+10; core0: SETX at h+3, LATE at h+11 *)
      events_are "core1 LATE then core0 LATE" [ (h + 10, late, 0, 6); (h + 11, late, 0, 6) ];
      eq "latch core 1" s.M.latch.M.lcore 1;
      eqs "HALT_ON_DIV[1] halts core1" (ru (core s 1).M.run) "HALTED";
      eqs "core0 runs" (ru (c0 s).M.run) "RUN";
      eq "core1 per-pin state exported" (kk ~core:1 s 0) k_none);
  test "build.cfg034_lower_core_first" (fun () ->
      evs := []; acs := [];
      let b = { M.default_build with shd_present = 7 } in
      let s = setup ~build:b ~progs:[ (0, [ setx 0 1; park ]); (1, [ nop; setx 0 1; park ]) ]
          ~ops:[ wcfg 1 0x18 1; wcfg 1 0x19 0x0505; wcfg 0 0x18 1; wcfg 0 0x19 0x0505; mode_shadow 1;
                 mode_shadow 0 ] () in
      vfun := (fun _ -> 0);
      let h = s.M.counter in
      ignore (st ~op:(start 1) s); ignore (st ~op:(start 0) s);
      go s (h + 20);
      events_are "same cycle: core0 first" [ (h + 11, late, 0, 6); (h + 11, late, 0, 6) ];
      eq "first event core 0" (snd (List.hd (events ()))).M.lcore 0;
      eq "latch core 0" s.M.latch.M.lcore 0);

  (* ================= LEARN on a direct vpin (isa 8.10.1-8.10.3) ================= *)
  test "lrn.lrn001_learn_outb_direct" (fun () ->
      let s = shd ~learn:true ~cfg:[ (0x00, 0x0400) (* AUTOPULL *); (0x02, 0x400) ]
          (nops 4 @ [ outb ~e:true ~ss:0x5 0 (* side-set vp1 out 1 *); park ]) in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 6); eqb "tick pending" (c0 s).M.tickp true;
      go s (h + 7);
      eq "retired at once (PC)" (c0 s).M.pc 5;
      eq "OSR" (c0 s).M.osr 0; eq "OSR_CNT" (c0 s).M.osr_cnt 0; eqb "UNDERRUN" (c0 s).M.underrun false;
      eqb "TICKP consumed" (c0 s).M.tickp false;
      eq "side-set applied" ((c0 s).M.out lsr 1 land 1) 1; eq "no latch write on vp0" ((c0 s).M.out land 1) 0;
      eq "LRN" (kk s 0) k_lrn);
  test "lrn.lrn002_003_slot_sample_latch_insert" (fun () ->
      List.iter (fun (init, chg, want) ->
          let s = shd ~learn:true (nops 4 @ [ outb 0; park ]) in
          let h = begin_ s (fun h -> lvl ~init (if chg then [ (h + 10, 1 - init) ] else [])) in
          let t = h + 6 in
          go s (t + 8);
          eq "no insert before t+9" (c0 s).M.isr_cnt 0;
          go s (t + 9);
          eq "learned level in the latch" ((c0 s).M.out land 1) want;
          eq "inserted" (c0 s).M.isr_cnt 1; eq "ISR bit 0" ((c0 s).M.isr land 1) want;
          no_events "events";
          accepts_are "accepts" (if chg then [ (h + 10, 0, 1) ] else []))
        [ (0, true, 1); (1, true, 0); (1, false, 1) ];
      (* MSB-first, ISR_THR 1 with AUTOPUSH: BITC and a push *)
      let s = shd ~learn:true ~cfg:[ (0x00, 0x0A10) ] (nops 4 @ [ outb 0; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 10, 1) ]) in
      go s (h + 16);
      eqb "BITC" (c0 s).M.bitc true; ok "pushed" ((c0 s).M.rxf = [ 1 ]); eq "ISR cleared" (c0 s).M.isr_cnt 0);
  test "lrn.lrn004_extra_cases" (fun () ->
      let s = shd ~e:0 ~learn:true (nops 4 @ [ outb 0; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 7, 1); (h + 10, 0); (h + 12, 1) ]) in
      go s (h + 20);
      events_are "early change, then a second change" [ (h + 7, extra, 0, -2); (h + 12, extra, 0, 3) ];
      accepts_are "the in-window change" [ (h + 10, 0, 1) ];
      eq "the slot still samples" ((c0 s).M.isr land 1) 1);
  test "lrn.lrn005_claim_counts_as_change" (fun () ->
      let s = shd ~learn:true ([ setx 0 1 ] @ nops 20 @ [ outb 0; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 21, 0) ]) in
      go s (h + 24);
      eq "LRN" (kk s 0) k_lrn; eq "Y = 1" (yy s 0) 1;
      go s (h + 40);
      no_events "events"; accepts_are "claim accepted" [ (h + 23, 0, -5) ];
      eq "learned 0" ((c0 s).M.isr land 1) 0);
  test "lrn.lrn006_released_pin_changes_ignored" (fun () ->
      let s = shd ~learn:true (nops 20 @ [ outb 0; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 21, 1); (h + 22, 0); (h + 27, 1) ]) in
      go s (h + 40);
      no_events "events"; accepts_are "the change after t" [ (h + 27, 0, 2) ]);
  test "lrn.lrn007_lat023_ldrop" (fun () ->
      let s = shd ~learn:true ([ setx 0 1 ] @ nops 20 @ [ outb ~e:true ~ss:0 0; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1); (h + 26, 0) ]) in
      go s (h + 45);
      events_are "ldrop" [ (h + 23, fw, 0, -3) ];
      ev_fields "0x41" (List.hd (events ())) ~cycle:(h + 23) ~kind:fw ~vpin:0 ~exp:0 ~obs:1 ~err:(-3) ~code:0x41;
      accepts_are "the latch event's EDGE" [ (h + 26, 0, 0) ];
      eq "no learn insert" (c0 s).M.isr_cnt 0);
  test "lrn.lrn008_overlap_and_ldrop" (fun () ->
      let s = shd ~learn:true ([ setx 0 1 ] @ nops 20 @ [ setv 0 0; nop; outb ~e:true ~ss:1 0; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1) ]) in
      go s (h + 26);
      events_are "one FW 0x41 with the overlap's err" [ (h + 25, fw, 0, -1) ];
      eq "counter +1" s.M.divcnt 1;
      let s = shd ~learn:true ([ setx 0 1 ] @ nops 20 @ [ outb 0; nop; setv 0 0; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 5, 1) ]) in
      go s (h + 26);
      events_are "LRN pending, new EDGE" [ (h + 25, fw, 0, -1) ];
      ev_fields "0x41" (List.hd (events ())) ~cycle:(h + 25) ~kind:fw ~vpin:0 ~exp:0 ~obs:1 ~err:(-1) ~code:0x41);
  test "lrn.lrn009_instruction_write_beats_learned" (fun () ->
      let s = shd ~learn:true (nops 4 @ [ outb 0 ] @ nops 7 @ [ setv 0 0; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 10, 1) ]) in
      go s (h + 15);
      eq "SETV wins at t+9" ((c0 s).M.out land 1) 0; eq "learned bit still inserted" ((c0 s).M.isr land 1) 1);
  test "lrn.lrn010_insert_full_fifo" (fun () ->
      let s = shd ~learn:true ~cfg:[ (0x00, 0x0810) ] ([ ldi_x 1 ] @ List.init 8 (fun _ -> 0xC6A0) @ [ outb 0; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 15, 1) ]) in
      go s (h + 25);
      eq "FIFO full" (List.length (c0 s).M.rxf) 8; eqb "OVERRUN" (c0 s).M.overrun true;
      eq "ISR cleared as if pushed" (c0 s).M.isr_cnt 0);
  test "lrn.lrn011_mov_and_clr_isr_same_cycle" (fun () ->
      let s = shd ~learn:true ([ ldi_x 0x0F0 ] @ nops 3 @ [ outb 0 ] @ nops 7 @ [ 0xCF10 (* MOV ISR, X *); park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 10, 1) ]) in
      go s (h + 16);
      eq "MOV first, learned bit 0" (c0 s).M.isr 0x0F1; eq "ISR_CNT" (c0 s).M.isr_cnt 1;
      let s = shd ~learn:true ([ ldi_x 0x0F0; 0xCF10 ] @ nops 2 @ [ outb 0 ] @ nops 7 @ [ 0xD104 (* CLR_ISR *); park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 10, 1) ]) in
      go s (h + 16);
      eq "CLR_ISR first" (c0 s).M.isr 1; eq "ISR_CNT" (c0 s).M.isr_cnt 1);
  test "shift.shift016_learn_vs_inb" (fun () ->
      let s = shd ~learn:true (nops 4 @ [ outb 0 ] @ nops 7 @ [ 0xC520 (* INB vp1 *); park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 10, 1) ]) in
      go s (h + 16);
      eq "only the INB bit" (c0 s).M.isr_cnt 1; eq "INB read vp1 = 0" ((c0 s).M.isr land 1) 0;
      eqb "OVERRUN" (c0 s).M.overrun true);
  test "shift.shift017_learn_vs_push" (fun () ->
      let s = shd ~learn:true ([ ldi_x 7 ] @ nops 3 @ [ outb 0 ] @ nops 7 @ [ 0xC6A0; park ]) in
      let h = begin_ s (fun h -> lvl [ (h + 10, 1) ]) in
      go s (h + 16);
      ok "PUSH performed" ((c0 s).M.rxf = [ 7 ]); eq "learned bit dropped" (c0 s).M.isr_cnt 0;
      eqb "OVERRUN" (c0 s).M.overrun true);
  test "shift.shift019_learn_insert_during_stall" (fun () ->
      let s = shd ~learn:true (nops 4 @ [ outb 0; 0xC600 (* PULL OSR: stalls, TX FIFO empty *) ]) in
      let h = begin_ s (fun h -> lvl [ (h + 10, 1) ]) in
      go s (h + 16);
      eq "inserted alone" (c0 s).M.isr_cnt 1; eqb "no OVERRUN" (c0 s).M.overrun false);
  test "lrn.lrn019_not_check_or_drive" (fun () ->
      let s = shd ~learn:true (nops 2 @ [ ldi_osr 1; outb 1; park ]) in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 8);
      eq "OUTB to a non-CHECK vpin writes its latch" ((c0 s).M.out lsr 1 land 1) 1; eq "OSR shifted" (c0 s).M.osr 0;
      let s = shd ~mode:false ~learn:true (nops 2 @ [ ldi_osr 1; outb 0; park ]) in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 8);
      eq "LEARN = 1 in DRIVE: ordinary OUTB" ((c0 s).M.out land 1) 1);
  test "lrn.lrn020_learn_regs_cleared" (fun () ->
      List.iter (fun how ->
          let s = shd ~e:1 ~l:2 ~learn:true ~cfg:[ (0x02, 0x800); (0x08, 0x01) ] [ ldi_x 1; outb 0; wtick; park ] in
          let h = begin_ s (fun h -> lvl [ (h + 11, 1) ]) in
          go s (h + 15);
          eq "learn register valid" (field s "core0.LEARN.VALID") 1;
          (match how with
           | `Mode -> op_at s (h + 15) (stop 0); op_at s (h + 16) (mode_shadow 0)
           | `Reset -> op_at s (h + 15) (creset 0));
          eq "cleared" (field s "core0.LEARN.VALID") 0)
        [ `Mode; `Reset ]);

  (* ================= engine learn (isa 8.10.3) ================= *)
  (* P = 8 (ticks at h+8k), E = 1, L = 2: a slot at tick x samples s(x+5), consumed at the next tick x+8 *)
  let el_cfg extra = [ (0x02, 0x800); (0x08, 0x01) ] @ extra in
  let el ?(extra = []) ?(e = 1) ?(l = 2) prog = shd ~e ~l ~learn:true ~cfg:(el_cfg extra) prog in
  let el_prog n = [ ldi_x n; outb 0; wtick; djnz 1; wtick; wtick; park ] in
  test "lrn.lrn012_013_engine_learn_bits" (fun () ->
      let s = el (el_prog 4) in
      let h = begin_ s (fun h -> lvl [ (h + 11, 1); (h + 19, 0); (h + 27, 1) ]) in
      go s (h + 9);
      eq "no engine write at the slot tick" ((c0 s).M.out land 1) 0;
      eq "LRN on VP_A" (kk s 0) k_lrn;
      eq "TXHOLD.VALUE kept (Q54)" (field s "core0.TXHOLD.VALUE") 0;
      go s (h + 60);
      no_events "events";
      accepts_are "accepts" [ (h + 11, 0, 0); (h + 19, 0, 0); (h + 27, 0, 0) ];
      eq "ISR = 1,0,1,1 LSB first" (c0 s).M.isr 0xD; eq "ISR_CNT" (c0 s).M.isr_cnt 4;
      eq "RXBIT" (c0 s).M.rxbit 1; eq "latch = last learned level" ((c0 s).M.out land 1) 1;
      eq "NRZI_ST follows the receive side" (field s "core0.NRZI_ST") 1);
  test "lrn.lrn012_txhold_value_kept_q54" (fun () ->
      (* an ordinary OUTB leaves TXHOLD.VALUE = 1; LEARN is then enabled; the learn OUTB keeps the value *)
      let s = shd ~e:1 ~l:2 ~cfg:(el_cfg []) [ ldi_osr 1; outb 0; wtick; outb 0; park ] in
      let h = begin_ s (fun _ -> lvl []) in
      op_at s (h + 5) (wcfg 0 0x18 0x11);
      go s (h + 11);
      eq "TXHOLD.VALID" (field s "core0.TXHOLD.VALID") 1;
      eq "TXHOLD.VALUE kept" (field s "core0.TXHOLD.VALUE") 1;
      eq "OSR untouched by the learn OUTB" (c0 s).M.osr_cnt 15);
  test "lrn.lrn013_engine_learn_nrzi_whatever_rx_en" (fun () ->
      (* NRZI on, RX_EN = 0: line levels 1,1,0,0 decode as 0,1,0,1 from NRZI_ST = 0 *)
      let s = el ~extra:[ (0x08, 0x05) ] (el_prog 4) in
      let h = begin_ s (fun h -> lvl [ (h + 11, 1); (h + 27, 0) ]) in
      go s (h + 60);
      eq "ISR" (c0 s).M.isr 0xA; eq "ISR_CNT" (c0 s).M.isr_cnt 4);
  test "lrn.lrn014_engine_learn_peer_stuff" (fun () ->
      let stf = [ (0x08, 0x09); (0x0D, 0x09) ] in   (* STUFF_EN, N = 2, run value 1, insert 0 *)
      let s = el ~extra:stf [ ldi_x 3; outb 0; wtick; djnz 1; wtick; wtick; park ] in
      let h = begin_ s (fun h -> lvl [ (h + 11, 1); (h + 27, 0); (h + 35, 1) ]) in
      let r = T_engine.record s 60 in
      let sl = T_engine.slots r in
      ok "slot at h+24 is an engine-owned stuff slot"
        (List.exists (fun (c, d, _) -> c = h + 24 && not d) sl);
      ok "slot at h+32 delivered" (List.exists (fun (c, d, _) -> c = h + 32 && d) sl);
      eq "ISR = 1,1,1 (stuff bit removed)" (c0 s).M.isr 0x7; eq "ISR_CNT" (c0 s).M.isr_cnt 3;
      eqb "no STUFF_ERR" (c0 s).M.stuff_err false;
      let s = el ~extra:stf [ ldi_x 3; outb 0; wtick; djnz 1; wtick; wtick; park ] in
      let h = begin_ s (fun h -> lvl [ (h + 11, 1) ]) in
      go s (h + 60);
      eqb "wrong stuff value: STUFF_ERR" (c0 s).M.stuff_err true);
  test "lrn.lrn015_engine_learn_crc_check" (fun () ->
      let crc = [ (0x08, 0x11); (0x09, 1); (0x0A, 0); (0x0B, 0); (0x0C, 0); (0x0D, 0) ] in
      let prog = [ 0xD181 (* CTL CRC_INIT *); ldi_x 3; outb 0; wtick; djnz 2; 0xD200 (* OUTCRC 1 *); wtick; wtick;
                   0x51C5 (* ASSERT CRCOK,#5 *); park ] in
      let s = el ~extra:crc prog in
      let h = begin_ s (fun h -> lvl [ (h + 11, 1); (h + 19, 0); (h + 27, 1); (h + 35, 0) ]) in
      go s (h + 60);
      no_events "valid parity: ASSERT passes";
      let s = el ~extra:crc prog in
      let h = begin_ s (fun h -> lvl [ (h + 11, 1); (h + 19, 0); (h + 27, 1) ]) in
      go s (h + 60);
      events_are "corrupted parity: ASSERT fails" [ (h + 50, fw, 0, 0) ];
      eq "code 5" s.M.latch.M.code 5);
  test "lrn.lrn016_diag016_overwrite" (fun () ->
      (* P = 8.5 (ticks 8 or 9 apart), L = 5: a level written at a tick edge overwrites an unconsumed one *)
      let s = el ~l:5 ~extra:[ (0x02, 0x880) ] (el_prog 6) in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 90);
      ok "overwrite reported" (warned s "learned level overwrites"));
  test "lrn.lrn017_engine_learn_ends_before_the_sample_tick" (fun () ->
      let s = el [ ldi_x 1; outb 0; wtick; park ] in
      let h = begin_ s (fun h -> lvl [ (h + 11, 1) ]) in
      go s (h + 14);
      eq "level held" (field s "core0.LEARN.VALID") 1;
      op_at s (h + 14) (wcfg 0 0x18 1);   (* LEARN <- 0 before the tick of h+16 *)
      go s (h + 18);
      eq "discarded at the tick" (field s "core0.LEARN.VALID") 0; eq "no insert" (c0 s).M.isr_cnt 0);
  test "lrn.lrn018_diag015_packet_or_pair_excepted" (fun () ->
      let s = shd ~learn:true ~cfg:[ (0x02, 0x800); (0x08, 0x01); (0x13, 0x14) ] [ ldi_osr 1; outb 0; wtick; park ] in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 12);
      eq "ordinary OUTB: OSR shifted" (c0 s).M.osr 0; eq "OSR_CNT" (c0 s).M.osr_cnt 15;
      ok "reported" (warned s "outside LEARN's scope");
      eq "pair written by the engine at h+8" ((c0 s).M.out land 3) 1);
  test "lrn.lrn021_engine_second_outb" (fun () ->
      let s = el [ outb 0; outb 0; wtick; park ] in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 10);
      ok "overwrite warning" (warned s "second OUTB"));
  test "lrn.lrn022_engine_no_level" (fun () ->
      let s = el [ ldi_x 1; outb 0; wtick; park ] in
      let h = begin_ s (fun _ -> lvl []) in
      go s (h + 9);
      eq "nothing received at the first tick" (c0 s).M.isr_cnt 0; eq "NRZI_ST" (field s "core0.NRZI_ST") 0;
      eq "RXBIT" (c0 s).M.rxbit 0);
  test "lrn.lrn023_engine_no_rephase" (fun () ->
      let ticks clk =
        let s = el ~extra:[ (0x06, clk) ] (el_prog 4) in
        let h = begin_ s (fun h -> lvl [ (h + 11, 1); (h + 19, 0); (h + 27, 1) ]) in
        let r = T_engine.record s 50 in
        List.map (fun (c, _, _) -> c - h) (T_engine.slots r)
      in
      ok "same ticks with CLKREC_EN = 1" (ticks 0x01 = ticks 0x00));

  (* ================= export ================= *)
  test "export.shadow_unit_fields" (fun () ->
      let s = fresh () in
      let ex = M.export s in
      List.iter (fun n -> ok ("export has " ^ n) (List.mem_assoc n ex))
        [ "core0.SHD.0.K"; "core0.SHD.3.A"; "core0.SHD.2.Y"; "core0.LEARN.LVL"; "core0.LEARN.VALID";
          "core0.LEARN.REQ"; "PARAM"; "PARAM2" ];
      ok "no field is marked not modelled" (List.for_all (fun (_, f) -> f <> M.NM) ex))
