(* Delivery 9 (W4, specification tag s13-w4a): a packet close of any class against a same-cycle MOV ISR, src or
   CTL CLR_ISR. Line numbers are those of docs/specs/isa.md at s13-w4a (sha256 a478ebce...2212).
   - isa 2.4 precedence table l.784: a packet close (6.13.5) and MOV ISR, src or CTL CLR_ISR in one cycle: the
     close acts alone, on ISR as held in that cycle; the firmware write is not performed and OVERRUN <- 1; the
     same in 4.15 MOV l.3298-3301 and 4.17 CTL Bank 0 l.3371-3372.
   - A packet close is the valid or invalid EOP after a SYNC (6.13.5 l.5538), of every class: token, handshake,
     special, data with ACC_L = 1 or 0, and a close in phase PID (class table l.5540-5545; 6.13.2 l.5440). An EOP in
     HUNT is no close: BARE_EOP (6.13.2 l.5439).
   - Unchanged: a firmware insert or push is not performed only against an engine insert, clear or push (isa 2.4
     l.783; 6.13.5 l.5578-5581). A token close is none of these, so INB and PUSH are performed there. A data close
     with ACC_L = 1 pushes the status word and clears ISR, ISR_CNT and BITC (6.13.5 l.5555-5557).
   Conventions: h = the START OP cycle; the instruction at index i retires in h+2+i unless it waits; a DELAY
   (WAIT !ALWAYS,TR; clock units, k_T = 0) issued in c with TR = n retires in c+n-1 and its slot word retires in
   c+n (isa 7.8.5 l.6755-6757; t_core wait.m01_timeout_worked_example_3_5_3); "after c" is the core state at the
   edge that ends cycle c. The line (T_engine.p_usb, D+ = vp0, D- = vp1) starts in h+40; e is the first non-SE0
   cycle after the EOP's SE0 (6.13.2 l.5418), the cycle of the close (or of BARE_EOP). *)
open H
module E = T_engine
module U = Usb

let pr = Printf.sprintf
let park = 0x6500
let ldi_x n = 0x8000 lor n
let ldi_tr n = 0x9000 lor n
let delay = 0x6520       (* DELAY = WAIT !ALWAYS,TR *)
let mov_isr_x = 0xCF10   (* MOV ISR, X *)
let clr_isr = 0xD104     (* CTL CLR_ISR (bank 0, s2) *)
let inbc1 = 0x4580       (* INBC ALWAYS: inserts 1 *)
let inbc0 = 0x6580       (* INBC !ALWAYS: inserts 0 *)
let inb_vp0 = 0xC500     (* INB vp0 (D+; not VP_B, so the pin level, not RXBIT) *)
let push_x = 0xC6A0      (* PUSH X *)
let push_isr = 0xC680    (* PUSH ISR *)
let c0 s = core s 0
let t0_rel = 40
let src = 0x0A5          (* X, the source of MOV ISR, X *)

(* ---- the line ---- *)
(* e relative to the line's start: the first non-SE0 cycle after an SE0 *)
let e_of states =
  let f = U.v_of_states ~t0:0 ~p:E.p_usb states in
  let n = ref 1 in
  while not (f !n land 3 <> 0 && f (!n - 1) land 3 = 0) do
    if !n > 100000 then raise (Check "no EOP in the line");
    incr n
  done;
  !n

let token = U.packet_states (U.token 0x69 (U.bits_of_string "00001110010"))   (* IN, ADDR 0x70, ENDP 4 *)
let handshake = U.packet_states (U.pid_packet 0xD2)                          (* ACK, class 10 *)
let special = U.packet_states (U.pid_packet 0x3C)                            (* PRE, class 00 *)
let data = U.packet_states (U.data 0xC3 [ 0x01; 0x02 ])                      (* DATA0, n = 2 *)
let pid_phase = U.packet_states [ 1; 0; 0; 1 ]                               (* SYNC, 4 PID bits, EOP *)
(* the ACK with an invalid EOP: SE0 SE0 K (6.13.2 l.5418-5419: valid only if the state in e is J) *)
let handshake_bad_eop =
  let l = List.length handshake in
  List.mapi (fun i st -> if i = l - 1 then U.K else st) handshake
let bare_line = [ U.SE0; U.SE0; U.J ]                                        (* an EOP with no SYNC *)

(* ---- configurations and firmware prefixes ---- *)
(* ISR_THR 3, AUTOPUSH 0; the prefix leaves ISR = 0x2C5, ISR_CNT = 3, BITC = 1 (the third insert triggers) and
   X = src before the line starts; nothing in a handshake, special, ACC_L = 0 data or PID-phase packet touches ISR *)
let cfg3 ?(acc = 0) () = E.pkt_cfg ~acc ~shift:0x0030 ()
let prefix3 = [ ldi_x 0x2C0; mov_isr_x; inbc1; inbc0; inbc1; ldi_x src ]

(* the token: ISR_THR 11, AUTOPUSH 0; the engine's PID-completion clear and 11 inserts leave ISR = 0x270,
   ISR_CNT = 11, BITC = 1 (the 11th insert triggers, no autopush) *)
let cfg_tok = E.pkt_cfg ~shift:0x00B0 ()
let prefix_tok = [ ldi_x src ]

(* ---- one run: the action retires in e ---- *)
type snap = { isr : int; cnt : int; bitc : bool; over : bool; pc : int; eop : bool; bare : bool; ph : int;
              rxf : int list }

let snap s =
  let k = c0 s in
  { isr = k.M.isr; cnt = k.M.isr_cnt; bitc = k.M.bitc; over = k.M.overrun; pc = k.M.pc; eop = k.M.pkt_eop;
    bare = k.M.bare_eop; ph = E.field s "core0.RX_PH"; rxf = k.M.rxf }

(* core 0 receives [states] from h+40 and runs [prefix], then LDI TR,#n; DELAY; [action]; PARK with n chosen so that
   [action] retires in e. Returns (state after e-1, state after e, "collision" reported in cycle e). *)
let at_close ?(is_bare = false) ~cfg ~prefix ~action states =
  let e0 = e_of states in
  let k = List.length prefix in
  let n = t0_rel - 3 + e0 - k in
  ok (pr "precondition: TR = %d fits LDI TR (1 .. 2047)" n) (n >= 1 && n <= 2047);
  let s, h = E.run1 ~cfg (prefix @ [ ldi_tr n; delay; action; park ]) in
  vfun := U.v_of_states ~t0:(h + t0_rel) ~p:E.p_usb states;
  let e = h + t0_rel + e0 in
  goto s e;
  let b = snap s in
  let reported_before = E.warned s "collision" in
  let o = step s in
  let a = snap s in
  eq "precondition: after e-1 the action is the next word (the DELAY retired in e-1)" b.pc (k + 2);
  eq "precondition: the action retired in e" a.pc (k + 3);
  eqb "precondition: OVERRUN 0 before e" b.over false;
  ok "precondition: no collision reported before e" (not reported_before);
  if is_bare then begin
    eq "precondition: RX_PH HUNT in e (no SYNC)" b.ph 0;
    eqb "precondition: BARE_EOP set in e (isa 6.13.2 l.5439)" a.bare true;
    eqb "precondition: no PKT_EOP" a.eop false
  end
  else begin
    ok "precondition: a packet open in e (RX_PH PID or PAYLOAD)" (b.ph <> 0);
    eqb "precondition: PKT_EOP 0 before e" b.eop false;
    eqb "precondition: PKT_EOP 1 after e: the close is in e (isa 6.13.2 l.5440)" a.eop true;
    eq "precondition: RX_PH HUNT after e" a.ph 0
  end;
  (b, a, List.exists (fun w -> E.contains w "collision") o.M.warn)

(* the firmware write is not performed against a close that does not touch ISR (isa 2.4 l.784) *)
let not_performed what (b, a, rep) =
  eq (pr "%s: ISR after e = ISR in e: the close acts alone, on ISR as held; the firmware write is not performed (isa 2.4 l.784; 4.15 l.3300-3301; 4.17 l.3371-3372)" what) a.isr b.isr;
  eq (pr "%s: ISR_CNT as held (isa 2.4 l.784)" what) a.cnt b.cnt;
  eqb (pr "%s: BITC as held (isa 2.4 l.784)" what) a.bitc b.bitc;
  eqb (pr "%s: OVERRUN <- 1 (isa 2.4 l.784; 4.15 l.3301; 4.17 l.3372)" what) a.over true;
  ok (pr "%s: the collision is reported in e, like the other collisions" what) rep;
  ok (pr "%s: no status word or other FIFO push at this close (isa 6.13.5 l.5555)" what) (a.rxf = b.rxf)

(* the discriminating preconditions: a performed write would show *)
let pre_clr (b, _, _) =
  ok "precondition: ISR, ISR_CNT and BITC in e all nonzero, so a performed CLR_ISR would show"
    (b.isr <> 0 && b.cnt <> 0 && b.bitc)

let pre_mov (b, _, _) =
  ok "precondition: ISR in e <> src, ISR_CNT <> 0 and BITC = 1, so a performed MOV ISR, X would show"
    (b.isr <> src && b.cnt <> 0 && b.bitc)

let clr_case what ~cfg ~prefix states =
  let r = at_close ~cfg ~prefix ~action:clr_isr states in
  pre_clr r; not_performed what r

let mov_case what ~cfg ~prefix states =
  let r = at_close ~cfg ~prefix ~action:mov_isr_x states in
  pre_mov r; not_performed what r

let run () =
  (* ================= CTL CLR_ISR in the close cycle (isa 2.4 l.784; 4.17 l.3371-3372) ================= *)
  test "close.shift015_clr_isr_token_close" (fun () ->
      clr_case "token (IN)" ~cfg:cfg_tok ~prefix:prefix_tok token);
  test "close.shift015_clr_isr_handshake_close" (fun () ->
      clr_case "handshake (ACK)" ~cfg:(cfg3 ()) ~prefix:prefix3 handshake);
  test "close.shift015_clr_isr_special_close" (fun () ->
      clr_case "special (PRE)" ~cfg:(cfg3 ()) ~prefix:prefix3 special);
  test "close.shift015_clr_isr_data_acc0_close" (fun () ->
      clr_case "data, ACC_L = 0" ~cfg:(cfg3 ~acc:0 ()) ~prefix:prefix3 data);
  test "close.shift015_clr_isr_pid_phase_close" (fun () ->
      clr_case "close in phase PID" ~cfg:(cfg3 ()) ~prefix:prefix3 pid_phase);
  test "close.shift015_clr_isr_invalid_eop_close" (fun () ->
      clr_case "handshake, invalid EOP (SE0 then K; isa 6.13.5 l.5538)" ~cfg:(cfg3 ()) ~prefix:prefix3 handshake_bad_eop);
  (* ================= MOV ISR, src in the close cycle (isa 2.4 l.784; 4.15 l.3298-3301) ================= *)
  test "close.shift015_mov_isr_token_close" (fun () ->
      mov_case "token (IN)" ~cfg:cfg_tok ~prefix:prefix_tok token);
  test "close.shift015_mov_isr_handshake_close" (fun () ->
      mov_case "handshake (ACK)" ~cfg:(cfg3 ()) ~prefix:prefix3 handshake);
  test "close.shift015_mov_isr_special_close" (fun () ->
      mov_case "special (PRE)" ~cfg:(cfg3 ()) ~prefix:prefix3 special);
  test "close.shift015_mov_isr_data_acc0_close" (fun () ->
      mov_case "data, ACC_L = 0" ~cfg:(cfg3 ~acc:0 ()) ~prefix:prefix3 data);
  test "close.shift015_mov_isr_pid_phase_close" (fun () ->
      mov_case "close in phase PID" ~cfg:(cfg3 ()) ~prefix:prefix3 pid_phase);
  test "close.shift015_mov_isr_invalid_eop_close" (fun () ->
      mov_case "handshake, invalid EOP (SE0 then K; isa 6.13.5 l.5538)" ~cfg:(cfg3 ()) ~prefix:prefix3 handshake_bad_eop);
  (* ================= unchanged: a data close with ACC_L = 1 (isa 2.4 l.784; 6.13.5 l.5555-5557) ================= *)
  test "close.shift015_data_acc1_close_unchanged" (fun () ->
      List.iter (fun (what, action) ->
          let b, a, rep = at_close ~cfg:(E.pkt_cfg ()) ~prefix:prefix_tok ~action data in
          ok (pr "%s: the status word 0x4200 (n = 2, DATA0, CRC_OK) pushed in e (isa 6.13.5 l.5555-5557)" what)
            (a.rxf = b.rxf @ [ 0x4200 ]);
          eq (pr "%s: ISR = 0 after the close's clear, not src: the firmware write is not performed (isa 2.4 l.784; 6.13.5 l.5556-5557)" what) a.isr 0;
          eq (pr "%s: ISR_CNT = 0" what) a.cnt 0;
          eqb (pr "%s: BITC = 0" what) a.bitc false;
          eqb (pr "%s: OVERRUN <- 1 (isa 2.4 l.784)" what) a.over true;
          ok (pr "%s: reported" what) rep)
        [ ("CTL CLR_ISR", clr_isr); ("MOV ISR, X", mov_isr_x) ]);
  (* ================= unchanged: firmware inserts and pushes at a token close (isa 2.4 l.783; 6.13.5 l.5578-5581)
     ================= *)
  test "close.shift014_insert_and_push_at_token_close_performed" (fun () ->
      (* INB vp0 in e: D+ = 0 in the J of e, inserted at ISR_CNT 11 (not a trigger with ISR_THR 11: BITC <- 0) *)
      let b, a, rep = at_close ~cfg:cfg_tok ~prefix:prefix_tok ~action:inb_vp0 token in
      eq "INB: precondition: ISR_CNT 11 in e (the token's 11 inserts)" b.cnt 11;
      eq "INB: performed: ISR_CNT 12 (isa 2.4 l.783: no engine insert, clear or push in e)" a.cnt 12;
      eq "INB: ISR: the 0 of D+ at position 11, the token fields kept" a.isr b.isr;
      eqb "INB: BITC <- 0 (an insert that does not trigger, isa 2.4 l.765)" a.bitc false;
      eqb "INB: OVERRUN 0" a.over false;
      ok "INB: no collision reported" (not rep);
      (* PUSH X in e *)
      let b, a, rep = at_close ~cfg:cfg_tok ~prefix:prefix_tok ~action:push_x token in
      ok "PUSH X: performed: X appended to the RX FIFO (isa 2.4 l.783)" (a.rxf = b.rxf @ [ src ]);
      eq "PUSH X: ISR unchanged" a.isr b.isr; eq "PUSH X: ISR_CNT unchanged" a.cnt b.cnt;
      eqb "PUSH X: OVERRUN 0" a.over false;
      ok "PUSH X: no collision reported" (not rep);
      (* PUSH ISR in e: a firmware RX FIFO push (isa 2.4 l.783, PUSH ISR included), not a write of row l.784 *)
      let b, a, rep = at_close ~cfg:cfg_tok ~prefix:prefix_tok ~action:push_isr token in
      ok "PUSH ISR: performed: ISR[10:0] appended to the RX FIFO (isa 2.4 l.774, l.783)"
        (a.rxf = b.rxf @ [ b.isr land 0x7FF ]);
      eq "PUSH ISR: ISR <- 0" a.isr 0; eq "PUSH ISR: ISR_CNT <- 0" a.cnt 0;
      eqb "PUSH ISR: BITC <- 0" a.bitc false;
      eqb "PUSH ISR: OVERRUN 0" a.over false;
      ok "PUSH ISR: no collision reported" (not rep));
  (* ================= unchanged: an EOP in HUNT is no close (isa 6.13.2 l.5439, l.5442) ================= *)
  test "close.bare_eop_is_not_a_close" (fun () ->
      let r = at_close ~is_bare:true ~cfg:(cfg3 ()) ~prefix:prefix3 ~action:clr_isr bare_line in
      pre_clr r;
      let _, a, rep = r in
      eq "CLR_ISR at BARE_EOP: performed: ISR 0" a.isr 0; eq "ISR_CNT 0" a.cnt 0; eqb "BITC 0" a.bitc false;
      eqb "OVERRUN 0" a.over false; ok "no collision reported" (not rep);
      let r = at_close ~is_bare:true ~cfg:(cfg3 ()) ~prefix:prefix3 ~action:mov_isr_x bare_line in
      pre_mov r;
      let _, a, rep = r in
      eq "MOV ISR, X at BARE_EOP: performed: ISR = src" a.isr src; eq "ISR_CNT 0" a.cnt 0; eqb "BITC 0" a.bitc false;
      eqb "OVERRUN 0" a.over false; ok "no collision reported" (not rep))
