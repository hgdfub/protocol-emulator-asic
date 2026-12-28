(* W4-B: the isa §5.8 next-address template (hw/rtl/next_addr.ml) against an independent transcription of
   §5.8 in this test, with the literal bit positions of the isa text (hw/README.md section 11.3; 03s §12.6
   "raw next-address check"). For TW = 8 and 7: every one of the 65,536 words, each with the all-zero state,
   the all-one state and 6 seeded random states of the other inputs; every output compared every time.
   Spot checks from the trap-cycle table (03s §6.3). Coverage of every stall term and select.
   usage: test_next_addr.exe [good|outb_row_mask]   (outb_row_mask = planted defect, must FAIL) *)
open Hardcaml
module E = Protoemu_isa.Encoding
module N = Protoemu_rtl.Next_addr

type st =
  { cond : int (* 32 bits *)
  ; vis : int
  ; vis_prev : int
  ; xne1 : bool
  ; texp : bool
  ; outb_blk : bool
  ; inb_blk : bool
  ; tx_empty_b : bool
  ; rx_full_b : bool
  ; evt : int
  ; init_hold : bool
  ; halt : bool
  ; n1 : int
  ; n2 : int
  }

type out =
  { q00 : bool
  ; q01 : bool
  ; edge : bool
  ; chg : bool
  ; c : bool
  ; sel_t : bool
  ; sel_s : bool
  ; stall : bool
  ; ren : bool
  ; addr : int
  }

(* which stall terms fired (for coverage) *)
type terms =
  { t_wait00 : bool
  ; t_wait01 : bool
  ; t_inbc : bool
  ; t_group : int (* -1 none, else D[9:8] of the firing misc op *)
  ; t_hold : bool
  ; t_selt_jmp : bool
  ; t_selt_djnz : bool
  }

(* isa §5.8, transcribed with the positions of the isa text (D[15:14], D[13], D[12:8], D[7], D[6], D[5],
   D[15:8] = 0xC0, D[15:10] = 110001, D[9:8], D[7:0], D[TW-1:0]; EDGE: vpin D[3:2], level D[1]; CHG: mask
   D[3:0]; condition indices EDGE = 3, CHG = 4, isa §5.4). *)
let reference ~tw w s =
  let b k = (w lsr k) land 1 = 1 in
  let q00 = w lsr 14 = 0 and q01 = w lsr 14 = 1 in
  let changed k = ((s.vis lxor s.vis_prev) lsr k) land 1 = 1 in
  let edge =
    let v = (w lsr 2) land 3 in
    changed v && (s.vis lsr v) land 1 = (w lsr 1) land 1
  in
  let chg = List.exists (fun k -> b k && changed k) [ 0; 1; 2; 3 ] in
  let idx = (w lsr 8) land 31 in
  let src = if idx = 3 then edge else if idx = 4 then chg else (s.cond lsr idx) land 1 = 1 in
  let c = src <> b 13 in
  let djnz = w lsr 8 = 0xC0 in
  let sel_t = (q00 && c) || (djnz && s.xne1) in
  let sel_s = q01 && (not (b 7)) && c && (b 6 || b 5) in
  let t_wait00 = q01 && (not (b 7)) && (not c) && (not (b 6)) && not (b 5) in
  let t_wait01 = q01 && (not (b 7)) && (not c) && (not (b 6)) && b 5 && not s.texp in
  let t_inbc = q01 && b 7 && (not (b 6)) && (not (b 5)) && s.inb_blk in
  let g = (w lsr 8) land 3 in
  let group =
    w lsr 10 = 0b110001
    &&
    match g with
    | 0 -> s.outb_blk
    | 1 -> s.inb_blk
    | 2 -> if b 7 then s.rx_full_b else s.tx_empty_b
    | _ -> s.evt land (w land 0xFF) = 0
  in
  let stall = t_wait00 || t_wait01 || t_inbc || group || s.init_hold in
  let ren = (not stall) && not s.halt in
  let addr = if sel_t then w land ((1 lsl tw) - 1) else if sel_s then s.n2 else s.n1 in
  ( { q00; q01; edge; chg; c; sel_t; sel_s; stall; ren; addr }
  , { t_wait00
    ; t_wait01
    ; t_inbc
    ; t_group = (if group then g else -1)
    ; t_hold = s.init_hold
    ; t_selt_jmp = q00 && c
    ; t_selt_djnz = djnz && s.xne1
    } )

let zero_st = { cond = 0; vis = 0; vis_prev = 0; xne1 = false; texp = false; outb_blk = false; inb_blk = false
              ; tx_empty_b = false; rx_full_b = false; evt = 0; init_hold = false; halt = false; n1 = 0; n2 = 0 }

let ones_st ~tw = { cond = 0xFFFFFFFF; vis = 15; vis_prev = 15; xne1 = true; texp = true; outb_blk = true
                  ; inb_blk = true; tx_empty_b = true; rx_full_b = true; evt = 0xFF; init_hold = true
                  ; halt = true; n1 = (1 lsl tw) - 1; n2 = (1 lsl tw) - 1 }

let random_st rng ~tw =
  let bool () = Random.State.bool rng in
  (* init_hold and halt are rare, so that the other terms are visible in most states *)
  { cond = Random.State.bits rng lor ((Random.State.bits rng land 3) lsl 30)
  ; vis = Random.State.int rng 16
  ; vis_prev = Random.State.int rng 16
  ; xne1 = bool ()
  ; texp = bool ()
  ; outb_blk = bool ()
  ; inb_blk = bool ()
  ; tx_empty_b = bool ()
  ; rx_full_b = bool ()
  ; evt = (if bool () then 0 else Random.State.int rng 256)
  ; init_hold = Random.State.int rng 8 = 0
  ; halt = Random.State.int rng 8 = 0
  ; n1 = Random.State.int rng (1 lsl tw)
  ; n2 = Random.State.int rng (1 lsl tw)
  }

type sim =
  { set : st -> int -> unit
  ; get : unit -> out
  }

let make_sim ?variant ~tw () =
  let sim = Cyclesim.create (N.circuit ?variant ~tw ()) in
  let i n = Cyclesim.in_port sim n and o n = Cyclesim.out_port sim n in
  let d = i "d" and cond = i "cond" and vis = i "vis" and vis_prev = i "vis_prev" and xne1 = i "xne1"
  and texp = i "texp" and outb_blk = i "outb_blk" and inb_blk = i "inb_blk" and tx_empty_b = i "tx_empty_b"
  and rx_full_b = i "rx_full_b" and evt = i "evt" and init_hold = i "init_hold" and halt = i "halt"
  and n1 = i "n1" and n2 = i "n2" in
  let q00 = o "q00" and q01 = o "q01" and edge = o "edge" and chg = o "chg" and c = o "c" and sel_t = o "sel_t"
  and sel_s = o "sel_s" and stall = o "stall" and ren = o "ren" and addr = o "addr" in
  let b1 x = Bits.of_int ~width:1 (if x then 1 else 0) in
  let set s w =
    d := Bits.of_int ~width:16 w;
    cond := Bits.of_int ~width:32 s.cond;
    vis := Bits.of_int ~width:4 s.vis;
    vis_prev := Bits.of_int ~width:4 s.vis_prev;
    xne1 := b1 s.xne1;
    texp := b1 s.texp;
    outb_blk := b1 s.outb_blk;
    inb_blk := b1 s.inb_blk;
    tx_empty_b := b1 s.tx_empty_b;
    rx_full_b := b1 s.rx_full_b;
    evt := Bits.of_int ~width:8 s.evt;
    init_hold := b1 s.init_hold;
    halt := b1 s.halt;
    n1 := Bits.of_int ~width:tw s.n1;
    n2 := Bits.of_int ~width:tw s.n2;
    Cyclesim.cycle sim
  in
  let g r = Bits.to_int !r = 1 in
  let get () =
    { q00 = g q00; q01 = g q01; edge = g edge; chg = g chg; c = g c; sel_t = g sel_t; sel_s = g sel_s
    ; stall = g stall; ren = g ren; addr = Bits.to_int !addr }
  in
  { set; get }

let show o =
  Printf.sprintf "q00=%b q01=%b edge=%b chg=%b c=%b sel_t=%b sel_s=%b stall=%b ren=%b addr=%d" o.q00 o.q01
    o.edge o.chg o.c o.sel_t o.sel_s o.stall o.ren o.addr

let run_tw variant tw =
  let rng = Random.State.make [| 0x5e8; tw |] in
  let s = make_sim ?variant ~tw () in
  let bad = ref 0 and first = ref "" and evals = ref 0 in
  let cov = Hashtbl.create 16 in
  let bump k = Hashtbl.replace cov k (1 + Option.value ~default:0 (Hashtbl.find_opt cov k)) in
  for w = 0 to 0xFFFF do
    let states = zero_st :: ones_st ~tw :: List.init 6 (fun _ -> random_st rng ~tw) in
    List.iter
      (fun st ->
        s.set st w;
        incr evals;
        let got = s.get () in
        let want, t = reference ~tw w st in
        if got <> want
        then (
          incr bad;
          if !first = ""
          then first := Printf.sprintf "word 0x%04x: rtl {%s} vs isa 5.8 {%s}" w (show got) (show want))
        else (
          if t.t_wait00 then bump "stall: WAIT m=00 unmet";
          if t.t_wait01 then bump "stall: WAIT m=01 unmet, not expired";
          if t.t_inbc then bump "stall: INBC inb_blk";
          if t.t_group = 0 && w land 0x80 <> 0 then bump "stall: op 0x04 with bit 7 = 1 (OUTB.rsvWT)";
          if t.t_group >= 0 then bump (Printf.sprintf "stall: misc op group entry %d" t.t_group);
          if t.t_hold then bump "stall: init_hold";
          if t.t_selt_jmp then bump "sel_t: JMP taken";
          if t.t_selt_djnz then bump "sel_t: DJNZ taken";
          if want.sel_s then bump "sel_s: WAIT m=01/10 met";
          bump (if want.edge then "edge = 1" else "edge = 0");
          bump (if want.chg then "chg = 1" else "chg = 0");
          if (not want.ren) && not want.stall then bump "ren = 0 by halt alone"))
      states
  done;
  Chk.check (!bad = 0) "tw%d: %d of %d evaluations differ from isa 5.8 (first: %s)" tw !bad !evals !first;
  Printf.printf "   tw%d: %d evaluations, %d differ\n%!" tw !evals !bad;
  List.iter
    (fun k -> Chk.covered (Printf.sprintf "tw%d %s" tw k) (Option.value ~default:0 (Hashtbl.find_opt cov k)))
    [ "stall: WAIT m=00 unmet"; "stall: WAIT m=01 unmet, not expired"; "stall: INBC inb_blk"
    ; "stall: op 0x04 with bit 7 = 1 (OUTB.rsvWT)"; "stall: misc op group entry 0"; "stall: misc op group entry 1"
    ; "stall: misc op group entry 2"; "stall: misc op group entry 3"; "stall: init_hold"; "sel_t: JMP taken"
    ; "sel_t: DJNZ taken"; "sel_s: WAIT m=01/10 met"; "edge = 0"; "edge = 1"; "chg = 0"; "chg = 1"
    ; "ren = 0 by halt alone" ];
  (* spot checks from the trap-cycle table (03s §6.3), on the RTL alone *)
  let quiet = { zero_st with cond = 0xFFFFFFFF } in
  let spot name w st pred =
    s.set st w;
    let o = s.get () in
    Chk.check (pred o) "tw%d spot %s (word 0x%04x): %s" tw name w (show o)
  in
  for e = 0 to 255 do
    spot "EVTW m = 0 stalls whatever EVT is" 0xC700 { zero_st with evt = e } (fun o -> o.stall && not o.ren)
  done;
  spot "OUTB.rsvWT stalls on outb_blk" 0xC480 { zero_st with outb_blk = true } (fun o -> o.stall && not o.ren);
  spot "INB.rsvWT stalls on inb_blk" 0xC580 { zero_st with inb_blk = true } (fun o -> o.stall);
  spot "WAIT.rsvTR2 met selects n2" 0x4560 { quiet with n1 = 1; n2 = 2 } (fun o -> o.sel_s && (not o.stall) && o.addr = 2);
  spot "INBC.rsv never stalls" 0x45A0 { (ones_st ~tw) with init_hold = false; halt = false } (fun o -> not o.stall);
  for k = 0 to 4 do
    spot (Printf.sprintf "ASSERT index %d never stalls" k) (0x40C0 lor (k lsl 8))
      { (ones_st ~tw) with init_hold = false; halt = false; cond = 0 }
      (fun o -> not o.stall)
  done;
  spot "0xFFFF (op 0x3F) neither stalls nor selects" 0xFFFF { (ones_st ~tw) with init_hold = false; halt = false }
    (fun o -> (not o.stall) && (not o.sel_t) && (not o.sel_s) && o.ren && o.addr = (1 lsl tw) - 1);
  spot "JMP index 3 (EDGE) takes its operand from t[3:0]" 0x0302
    { zero_st with vis = 0b0001; vis_prev = 0b0000; n1 = 5 }
    (* D[3:2] = 0 (vpin 0), D[1] = 1 (rise): vpin 0 rose, so EDGE = 1 and the JMP selects t = 0x02 *)
    (fun o -> o.edge && o.sel_t && o.addr = 0x02)

let () =
  let variant =
    match Chk.variant_arg ~known:[ "outb_row_mask" ] with
    | None -> N.Variant.Good
    | Some _ -> N.Variant.Outb_row_mask
  in
  Chk.start (if variant = N.Variant.Good then "test_next_addr" else "test_next_addr outb_row_mask");
  List.iter (fun tw -> Chk.guard (Printf.sprintf "tw%d" tw) (fun () -> run_tw (Some variant) tw)) [ 8; 7 ];
  Chk.finish ()
