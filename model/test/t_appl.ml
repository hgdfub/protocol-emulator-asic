(* Delivery 3 (part 3): model runs behind the shadow applicability values of isa 8.12.3 / 8.12.4 and the A2
   items of isa D.3 row 19. No model change: these are runs of the delivery-2 model.
   External peers: V(c) = pad(time c - 1) (isa 7.5.2, 7.5.4); chip-driven pads replayed: V(c) = pad output of
   cycle c - 2 (isa 1.5, λ = 3). The full tables run only with the environment variable WP7_APPL set; the
   fixed checks at the end always run, each with a negative control that must report. *)
open H
module S = T_shadow

let pr = Printf.sprintf
let ceil_div a b = if a >= 0 then (a + b - 1) / b else - ((- a) / b)
let floor_div a b = if a >= 0 then a / b else - ((- a + b - 1) / b)
let parity9 d = let rec pc x = if x = 0 then 0 else (x land 1) + pc (x lsr 1) in pc d land 1

type out = { nev : int; first : string; emin : int; emax : int; nacc : int; done_ : int }

let summary () =
  let evs = S.events () in
  let errs = List.map (fun (_, (_, _, er)) -> er) !S.acs in
  { nev = List.length evs; first = (match evs with e :: _ -> S.show e | [] -> "");
    emin = List.fold_left min max_int errs; emax = List.fold_left max min_int errs; nacc = List.length errs; done_ = 0 }

(* ================= U rows: a UART transmitter shadowed with INIT (isa 8.11.3, 8.12.3 U3M/U1M/U115k) =========
   core0 SHADOW runs the transmit loop of isa 4.22 with its ANCHOR replaced by INIT vp0,LOW (the peer starts),
   12-bit frames (start, 9 data, parity, stop: n = 11, as the 8.12.3 rows), H = P - 1, data pre-loaded in the
   TX FIFO (LEARN = 0). The peer sends the same frames at bit time N_p = pn/q, 3 idle bits between frames,
   frame g starting at sub-cycle phase (g mod Q)/Q. *)
let utx_prog = [ 0xCA11; 0xC600; 0xD300; 0xC810; 0x800A; 0x4000; 0xC400; 0xC005; 0x4000; 0xC811; 0x4000 ]

(* hcomp: H = P - 1 - hcomp; hcomp = 1 compensates the lag k = 1 of this INIT-first firmware (delivery 4 b) *)
let utx ?(frames = 32) ?(qph = 16) ?(hcomp = 0) ~pcode ~np:(pn, q) ~e ~l () =
  let u = qph * q and npu = qph * pn in
  let t0 = 700 in
  let span = 15 * npu in
  let tg g = (t0 * u) + (g * span) + ((g mod qph) * q) in
  let data g = (0x0A5 + (0x13B * g)) land 0x1FF in
  let word g = data g lor (parity9 (data g) lsl 9) in
  let bit g k = if k = 0 then 0 else if k <= 10 then (word g lsr (k - 1)) land 1 else 1 in
  let pad tau =
    let tu = tau * u in
    let g0 = floor_div (tu - (t0 * u)) span in
    let rec look = function
      | [] -> 1
      | g :: tl ->
        if g < 0 || g >= frames then look tl
        else let rel = tu - tg g in if rel >= 0 && rel < 12 * npu then bit g (rel / npu) else look tl
    in
    look [ g0; g0 - 1 ]
  in
  let s = S.shd ~e ~l ~insel:0x0000
      ~cfg:[ (0x02, pcode land 0xFFFF); (0x03, pcode lsr 16); (0x04, (pcode - 256 - (256 * hcomp)) land 0xFFFF);
             (0x05, (pcode - 256 - (256 * hcomp)) lsr 16); (0x10, 0x0A01) ]
      ~ops:(List.init 8 (fun g -> push 0 (word g))) utx_prog in
  vfun := (fun c -> pad (c - 1));
  ignore (S.st ~op:(start 0) s);
  let pushed = ref 8 in
  let fin = t0 + (((frames * span) + span) / u) in
  while s.M.counter < fin do
    let op = if !pushed < frames && List.length (core s 0).M.txf < 8 then (incr pushed; Some (push 0 (word (!pushed - 1)))) else None in
    ignore (S.st ?op s)
  done;
  { (summary ()) with done_ = !pushed - List.length (core s 0).M.txf }

(* ================= I2C master rows: the judge's master shadowed (isa 8.12.3 I2CmS/I2CmF) =================
   core0 SHADOW runs the read-one-byte loop of isa 4.22 (P = tLOW, H = tHIGH - 4, re-anchored at every observed
   SCL rise, ACK), entered by INIT vp0,LOW on the SCL fall that ends the START and SETV SCL low; SCL = vp0 on
   ui_in[0], SDA = vp1 on ui_in[1], both open-drain and CHECK. The judge (times in ns, given by the
   coordinator for Q58) makes START (SDA falls, SCL falls tHD;STA later), 9 clocks of tLOW / tHIGH (a slave
   may stretch one low phase), the slave's data bits on SDA 300 ns after each SCL fall (released by the
   model, not checked), the master's ACK (SDA low "data" ns after the 8th SCL fall). *)
type i2cmode = { name : string; tlow : int; thigh : int; thdsta : int; data : int }

let sm = { name = "Standard mode"; tlow = 5300; thigh = 4700; thdsta = 4500; data = 500 }
let fm = { name = "Fast mode"; tlow = 1600; thigh = 900; thdsta = 700; data = 300 }

let i2c_prog =
  [ 0xCA33; 0xD300; 0xC810; 0x99FE; 0x2706; 0x99FF; 0x8009; 0xC420; 0x4000; 0xC811; 0x4930; 0x050F; 0x4000;
    0xC530; 0xC007; 0x6500 ]

let i2cm ?(half = false) ?(stretch = 0) ?(phase = 0) ~clk ~(md : i2cmode) ~e ~l () =
  let cyc ns = ns * clk / 1000 in           (* exact for every value used, isa 10.1 *)
  let tlow = cyc md.tlow and thigh = cyc md.thigh in
  let jl = if half then 2 * tlow else tlow and jh = if half then 2 * thigh else thigh in
  let q = 16 in
  let t0 = 700 in
  (* judge edge times in units of 1/q cycle *)
  let ts = ((t0 * q) + phase) in
  let f0 = ts + (cyc md.thdsta * q) in
  let falls = Array.make 10 0 and rises = Array.make 9 0 in
  falls.(0) <- f0;
  for i = 0 to 8 do
    rises.(i) <- falls.(i) + ((jl + (if i = 3 then stretch else 0)) * q);
    falls.(i + 1) <- rises.(i) + (jh * q)
  done;
  let slave_bits = 0xA5 in
  let scl tu =
    if tu < f0 then 1
    else
      let rec go i = if i > 8 then 0 else if tu < rises.(i) then 0 else if tu < falls.(i + 1) then 1 else go (i + 1) in
      go 0
  in
  let sda tu =
    if tu < ts then 1
    else
      (* bits 0..7 from the slave, MSB first, changed 300 ns after the fall; ACK by the master *)
      let lv = ref 0 in
      for i = 0 to 7 do
        if tu >= falls.(i) + (cyc 300 * q) then lv := (slave_bits lsr (7 - i)) land 1
      done;
      if tu >= falls.(8) + (cyc 300 * q) then lv := 1;              (* the slave releases for the ACK *)
      if tu >= falls.(8) + (cyc md.data * q) then lv := 0;          (* the master's ACK *)
      !lv
  in
  let fin = (falls.(9) / q) + cyc md.data - 2 in
  let s = S.shd ~e ~l ~check:3 ~od:3 ~insel:0x0010
      ~cfg:[ (0x00, 0x0B99); (0x02, (tlow * 256) land 0xFFFF); (0x03, (tlow * 256) lsr 16);
             (0x04, ((thigh - 4) * 256) land 0xFFFF); (0x05, ((thigh - 4) * 256) lsr 16) ]
      ~ops:[ wreg 0 1 1; wreg 0 2 0xFFFF ] i2c_prog in
  vfun := (fun c -> let tu = (c - 1) * q in scl tu lor (sda tu lsl 1));
  ignore (S.st ~op:(start 0) s);
  while s.M.counter < fin do ignore (S.st s) done;
  (summary (), s)

(* smallest L (E fixed) and smallest E (L fixed) with no report, over the phase sweep and with/without stretch *)
let i2cm_clean ~clk ~md ~e ~l =
  List.for_all (fun phase -> List.for_all (fun stretch -> (fst (i2cm ~phase ~stretch ~clk ~md ~e ~l ())).nev = 0) [ 0; 37 ])
    [ 0; 5; 10; 15 ]

let rec first_ok f lo hi = if lo > hi then None else if f lo then Some lo else first_ok f (lo + 1) hi

(* ================= response-type rows (I2Cs, SPIs): reaction offset under Q58 reading B ==================
   Self-test of isa 8.4.3: core1 DRIVE and core0 SHADOW run the same minimal slave idiom
   (WAIT EDGE vp0 LOW,ANC; OUTB vp1; JMP), the master's clock on ui_in[0], core1's vp1 on uio[1] (push-pull,
   so the readback carries it), core0 checks vp1 through uio[1]. The reaction offset is measured as the
   cycles from the anchor (the WAIT's met cycle) to the retire of the first output write. *)
let resp ~half_period ~low ~e ~l ~cycles =
  let prog = [ 0x5800; 0xCA22 (* SETX vp1=1 *); 0x9AA5 (* LDI OSR,#0x2A5 *); 0x4310; 0xC420; 0x0503 ] in
  S.evs := []; S.acs := [];
  let s = setup ~progs:[ (0, prog); (1, prog) ]
      ~ops:[ wcfg 3 0x03 0x0060; wcfg 1 0x11 0x0000; wcfg 0 0x11 0x0060; wcfg 0 0x19 ((l lsl 8) lor e);
             wcfg 0 0x18 0x2; mode_shadow 0 ] () in
  let t0 = 600 in
  vfun := (fun c -> let tau = c - 1 in if tau < t0 then 1 else if (tau - t0) mod (half_period + low) < low then 0 else 1);
  let h = s.M.counter in
  ignore (S.st ~op:(start 1) s); ignore (S.st ~op:(start 0) s);
  S.op_at s (h + 6) (wevt ~set:1 ~clr:0);
  let offs = ref [] and anchor = ref (-1) in
  while s.M.counter < t0 + cycles do
    let c = s.M.counter in
    let o = S.st s in
    let m = o.M.mons.(0) and pc = o.M.pcs.(0) in
    if m.M.retire && pc = 3 then anchor := c;
    if m.M.retire && pc = 4 && !anchor >= 0 then begin offs := (c - !anchor) :: !offs; anchor := -1 end
  done;
  (summary (), List.sort_uniq compare !offs)

(* ================= USB pair skew (isa 8.12.2, 8.20 item 7): a DRIVE packet replayed with D- delayed ========= *)
let usb_prog = [ 0xD184; 0x98D2; 0x8008; 0xC400; 0x4000; 0xC003; 0xD188; 0xD108; 0x4000; 0x6500 ]

let usb_skew ~pcode ~e ~l ~skew =
  let cfg = [ (0x13, 0x34); (0x08, 0x03); (0x02, pcode); (0x14, 22) ] in
  (* run A: core1 DRIVE, pads recorded per cycle after its START OP *)
  let a = setup ~progs:[ (1, usb_prog) ] ~ops:(List.map (fun (x, d) -> wcfg 1 x d) cfg @ [ wcfg 1 0x11 0x0010; wcfg 3 0x03 0x0065 ]) () in
  vfun := (fun _ -> (1 lsl 1) lor (1 lsl 6));
  ignore (step a ~op:(start 1));
  let n = 1000 in
  let po = Array.make n 0 and pe = Array.make n 0 in
  for k = 1 to n - 1 do let o = step a in po.(k) <- o.M.uio_out land 3; pe.(k) <- o.M.uio_oe land 3 done;
  let pad j k =
    if k < 1 || k >= n then (if j = 0 then 0 else 1)
    else if (pe.(k) lsr j) land 1 = 1 then (po.(k) lsr j) land 1 else (if j = 0 then 0 else 1)
  in
  (* run B: core0 SHADOW, same program and configuration, V(c) = pad of cycle c - 2 (D- a further skew later) *)
  let s = S.shd ~e ~l ~check:3 ~insel:0x0065 ~cfg usb_prog in
  let h = S.begin_ s (fun h c -> let k = c - h - 2 in (pad 0 k lsl 5) lor (pad 1 (k - skew) lsl 6)) in
  S.go s (h + n);
  summary ()

(* ================= INIT anchor lag (isa 8.11.3 "Why d - λ", 8.20 item 9) =================
   Self-test: core1 DRIVE and core0 SHADOW run `ANCHOR; [NOP;] INIT vp0,LOW; SETV start; 8 data bits; stop`
   (k = 2, or 3 with the NOP); core1's pin is core0's peer through uio[0]. H = 15.0 >= 6.0, P = 16. *)
let init_lag ~nop =
  (* 10 NOPs after the SETX: the idle-high LEVEL resolves before the start bit (R1: >= E + L + 3 apart) *)
  let pre = [ 0x5800; 0xCA11 ] @ List.init 10 (fun _ -> 0x2500) @ [ 0x98B5; 0x8008; 0x4510 ]
            @ (if nop then [ 0x2500 ] else []) @ [ 0xD300; 0xC810 ] in
  let b = List.length pre in
  let prog = pre @ [ 0x4000; 0xC400; 0xC000 lor b; 0x4000; 0xC811; 0x6500 ] in
  S.evs := []; S.acs := [];
  let s = setup ~progs:[ (0, prog); (1, prog) ]
      ~ops:[ wcfg 3 0x03 0x0005; wcfg 0 0x11 0x0005; wcfg 0 0x02 0x1000; wcfg 1 0x02 0x1000; wcfg 0 0x04 0x0F00;
             wcfg 1 0x04 0x0F00; wcfg 0 0x19 0x0505; wcfg 0 0x18 1; mode_shadow 0 ] () in
  vfun := (fun _ -> 0);
  let h = s.M.counter in
  ignore (S.st ~op:(start 1) s); ignore (S.st ~op:(start 0) s);
  S.op_at s (h + 6) (wevt ~set:1 ~clr:0);
  S.go s (h + 260);
  let ks = List.filter (fun (_, w) -> T_engine.contains w "INIT anchor lag") s.M.warnings in
  (summary (), List.map snd ks)

(* ================= the lag of the INIT-first UART firmware (delivery 4 b, d) =================
   Self-test: core1 DRIVE runs the 4.22 transmit path (ANCHOR; SETV start; 8 bits; stop), core0 SHADOW the same
   with the ANCHOR replaced by INIT vp0,LOW (the U-row firmware); P = 16, H = P - 1 - hcomp. The DRIVE program
   anchors one cycle before its peer-first action (SETV start) retires, so its lag is k = 1. *)
let init_first_lag ~hcomp =
  let body = [ 0xC810; 0x8008; 0x4000; 0xC400; 0xC000 lor 0; 0x4000; 0xC811; 0x6500 ] in
  let pre = [ 0x5800; 0xCA11 ] @ List.init 10 (fun _ -> 0x2500) @ [ 0x98B5 ] in
  let b = List.length pre + 1 in
  let fix l = List.map (fun w -> if w = 0xC000 then 0xC000 lor (b + 2) else w) l in   (* DJNZ X,bit *)
  let drive = pre @ [ 0x4510 ] @ fix body and shadow = pre @ [ 0xD300 ] @ fix body in
  S.evs := []; S.acs := [];
  let hc = 0x0F00 - (256 * hcomp) in
  let s = setup ~progs:[ (0, shadow); (1, drive) ]
      ~ops:[ wcfg 3 0x03 0x0005; wcfg 0 0x11 0x0005; wcfg 0 0x02 0x1000; wcfg 1 0x02 0x1000; wcfg 0 0x04 hc;
             wcfg 1 0x04 0x0F00; wcfg 0 0x19 0x0505; wcfg 0 0x18 1; mode_shadow 0 ] () in
  vfun := (fun _ -> 0);
  let h = s.M.counter in
  ignore (S.st ~op:(start 1) s); ignore (S.st ~op:(start 0) s);
  S.op_at s (h + 6) (wevt ~set:1 ~clr:0);
  S.go s (h + 260);
  let ks = List.filter (fun (_, w) -> T_engine.contains w "INIT anchor lag" && T_engine.contains w "core0") s.M.warnings in
  (summary (), List.map snd ks)

(* the six U cells at the judge bound of isa 10.5 (|δ| = 2.25 %): N_p = N / (1 +- 0.0225) exactly *)
let u_rows_225 =
  [ ("U3M", 50, 0x0010AB, (20000, 1227), (20000, 1173), 6); ("U3M", 40, 0x000D55, (16000, 1227), (16000, 1173), 5);
    ("U1M", 50, 0x003200, (20000, 409), (20000, 391), 23); ("U1M", 40, 0x002800, (16000, 409), (16000, 391), 18);
    ("U115k", 50, 0x01B207, (1562500, 3681), (1562500, 3519), 211);
    ("U115k", 40, 0x015B39, (1250000, 3681), (1250000, 3519), 168) ]

(* ================= engine learn: overwrite only outside R1 (isa 8.10.3, 8.20 item 6) ================= *)
let el_overwrite ~l =
  let s = S.shd ~e:1 ~l ~learn:true ~cfg:[ (0x02, 0x880); (0x08, 0x01) ] [ 0x8006; 0xC400; 0x4000; 0xC001; 0x4000; 0x4000; 0x6500 ] in
  let h = S.begin_ s (fun h c -> S.lvl [ (h + 11, 1); (h + 28, 0); (h + 45, 1) ] c) in
  S.go s (h + 90);
  T_engine.warned s "learned level overwrites"

(* ================= the report (WP7_APPL set) ================= *)
let u_rows =
  [ ("U3M", 50, 0x0010AB, (2500, 153), (2500, 147), 6); ("U3M", 40, 0x000D55, (2000, 153), (2000, 147), 5);
    ("U1M", 50, 0x003200, (2500, 51), (2500, 49), 23); ("U1M", 40, 0x002800, (2000, 51), (2000, 49), 18);
    ("U115k", 50, 0x01B207, (390625, 918), (390625, 882), 211); ("U115k", 40, 0x015B39, (156250, 459), (156250, 441), 168) ]

let report_d4 () =
  List.iter (fun hcomp ->
      let o, ks = init_first_lag ~hcomp in
      Printf.printf "APPL4 INIT-first lag, H = P - 1 - %d: reports %d, ACCEPT err %d..%d over %d edges; model k report: %s\n%!"
        hcomp o.nev o.emin o.emax o.nacc (String.concat " | " ks))
    [ 0; 1 ];
  List.iter (fun (dev, rows) ->
      List.iter (fun (row, clk, pcode, fast, slow, el) ->
          let rf = utx ~hcomp:1 ~pcode ~np:fast ~e:el ~l:el () and rs = utx ~hcomp:1 ~pcode ~np:slow ~e:el ~l:el () in
          let lo = min rf.emin rs.emin and hi = max rf.emax rs.emax in
          Printf.printf "APPL4 %s %d MHz peer +-%s%%, H = P - 2 (lag compensated): E = L = %d: reports %d %s(frames %d+%d, ACCEPTs %d), err %d ... %d, needs E >= %d, L >= %d, slack E %d, L %d\n%!"
            row clk dev el (rf.nev + rs.nev) (if rf.first ^ rs.first <> "" then "[" ^ rf.first ^ rs.first ^ "] " else "")
            rf.done_ rs.done_ (rf.nacc + rs.nacc) lo hi (max 0 (- lo)) (max 0 hi) (el - max 0 (- lo)) (el - max 0 hi))
        rows)
    [ ("2", u_rows); ("2.25", u_rows_225) ]

let report () =
  List.iter (fun (row, clk, pcode, fast, slow, el) ->
      let rf = utx ~pcode ~np:fast ~e:el ~l:el () and rs = utx ~pcode ~np:slow ~e:el ~l:el () in
      let lo = min rf.emin rs.emin and hi = max rf.emax rs.emax in
      let tight = max (- lo) hi - 1 in
      let tf = utx ~pcode ~np:fast ~e:tight ~l:tight () and ts = utx ~pcode ~np:slow ~e:tight ~l:tight () in
      Printf.printf "APPL %s %d MHz peer +-2%%: E = L = %d: reports %d (frames %d+%d, ACCEPTs %d), err %d ... %d; at E = L = %d (max |err| - 1): reports %d %s\n%!"
        row clk el (rf.nev + rs.nev) rf.done_ rs.done_ (rf.nacc + rs.nacc) lo hi tight (tf.nev + ts.nev)
        (if tf.first <> "" then tf.first else ts.first))
    u_rows;
  List.iter (fun (clk, md, el) ->
      let o, _ = i2cm ~clk ~md ~e:el ~l:el () in
      let clean = i2cm_clean ~clk ~md ~e:el ~l:el in
      let lmin = first_ok (fun l -> i2cm_clean ~clk ~md ~e:el ~l) 0 el in
      let emin = first_ok (fun e -> i2cm_clean ~clk ~md ~e ~l:el) 0 el in
      let d, sd = i2cm ~half:true ~clk ~md ~e:el ~l:el () in
      let lt = sd.M.latch in
      Printf.printf "APPL I2C master %s %d MHz: E = L = %d: reports %d, clean over 4 phases x stretch {0, 37} %b; smallest clean L (E = %d) %s, smallest clean E (L = %d) %s; half-frequency defect: %d reports, latched kind %d vpin %d at %d, reference cycle t = %d\n%!"
        md.name clk el o.nev clean el (match lmin with Some x -> string_of_int x | None -> "none") el
        (match emin with Some x -> string_of_int x | None -> "none") d.nev lt.M.kind lt.M.lvpin lt.M.lcycle (lt.M.lcycle - 3 - el))
    [ (50, sm, 98); (40, sm, 78); (50, fm, 13); (40, fm, 10) ];
  List.iter (fun (name, clk, hi, lo, el) ->
      let o, offs = resp ~half_period:hi ~low:lo ~e:el ~l:el ~cycles:(20 * (hi + lo)) in
      Printf.printf "APPL %s %d MHz self-test E = L = %d: reports %d, ACCEPTs %d err %d..%d, reaction offset (anchor to output write) %s cycles\n%!"
        name clk el o.nev o.nacc o.emin o.emax (String.concat "," (List.map string_of_int offs)))
    [ ("I2Cs Sm", 50, 235, 265, 98); ("I2Cs Sm", 40, 188, 212, 78); ("I2Cs Fm", 50, 45, 80, 13);
      ("I2Cs Fm", 40, 36, 64, 10); ("SPIs SCK=clk/8", 50, 4, 4, 2); ("SPIs SCK=clk/8", 40, 4, 4, 2) ];
  List.iter (fun (clk, pcode, el) ->
      let res = List.init (el + 3) (fun sk -> (sk, (usb_skew ~pcode ~e:el ~l:el ~skew:sk).nev)) in
      let smax = List.fold_left (fun acc (sk, nv) -> if nv = 0 && sk = acc + 1 then sk else acc) (-1) res in
      Printf.printf "APPL USB pair skew %d MHz E = L = %d (self-fed packet, D- delayed): reports per skew %s; largest skew with no report %d\n%!"
        clk el (String.concat " " (List.map (fun (sk, nv) -> pr "%d:%d" sk nv) res)) smax)
    [ (50, 0x002155, 14); (40, 0x001AAB, 11) ];
  List.iter (fun nop ->
      let o, ks = init_lag ~nop in
      Printf.printf "APPL INIT anchor lag (%s): reports %d, ACCEPT err %d..%d over %d edges; model k report: %s\n%!"
        (if nop then "ANCHOR; NOP; INIT" else "ANCHOR; INIT") o.nev o.emin o.emax o.nacc (String.concat " | " ks))
    [ false; true ];
  List.iter (fun l -> Printf.printf "APPL engine learn P = 8.5, E = 1, L = %d (R1 %s): overwrite reported %b\n%!" l
                (if 1 + l + 2 < 8 then "holds" else "violated") (el_overwrite ~l)) [ 3; 4; 5 ]

(* ================= fixed checks ================= *)
let run () =
  test "appl.u3m_50_window_and_negative_control" (fun () ->
      let r = utx ~frames:8 ~pcode:0x0010AB ~np:(2500, 153) ~e:6 ~l:6 () in
      eq "no report at E = L = 6, fast peer" r.nev 0; ok "frames processed" (r.done_ >= 7);
      let r = utx ~frames:8 ~pcode:0x0010AB ~np:(2500, 153) ~e:2 ~l:2 () in
      ok "E = L = 2 is below the drift: reports" (r.nev > 0));
  test "appl.i2c_master_fm_50_and_preregistered_defect" (fun () ->
      let o, _ = i2cm ~clk:50 ~md:fm ~e:13 ~l:13 () in
      eq ("no report at E = L = 13 " ^ o.first) o.nev 0;
      let d, sd = i2cm ~half:true ~clk:50 ~md:fm ~e:13 ~l:13 () in
      ok "half frequency: a divergence" (d.nev > 0);
      eq "latched LATE" sd.M.latch.M.kind 1; eq "on SCL" sd.M.latch.M.lvpin 0);
  test "appl.spi_slave_self_test_offset" (fun () ->
      let o, offs = resp ~half_period:4 ~low:4 ~e:2 ~l:2 ~cycles:200 in
      eq ("no report at E = L = 2 " ^ o.first) o.nev 0; ok "ACCEPTs" (o.nacc > 5);
      ok "reaction offset 1 cycle" (offs = [ 1 ]));
  test "appl.usb_skew_threshold" (fun () ->
      eq "skew = L: no report" (usb_skew ~pcode:0x002155 ~e:14 ~l:14 ~skew:14).nev 0;
      ok "skew = L + 1: reports" ((usb_skew ~pcode:0x002155 ~e:14 ~l:14 ~skew:15).nev > 0));
  test "appl.init_lag_k2_err_minus_2" (fun () ->
      let o, ks = init_lag ~nop:false in
      eq ("no report " ^ o.first) o.nev 0; ok "edges accepted" (o.nacc > 3);
      eq "err min" o.emin (-2); eq "err max" o.emax (-2);
      ok "k = 2 reported" (List.exists (fun w -> T_engine.contains w "k = 2") ks));
  test "appl.engine_learn_overwrite_only_outside_r1" (fun () ->
      ok "L = 4 (R1 holds): none" (not (el_overwrite ~l:4)); ok "L = 5 (R1 violated): reported" (el_overwrite ~l:5));
  test "appl.init_first_lag_is_1" (fun () ->
      let o, ks = init_first_lag ~hcomp:0 in
      eq ("no report " ^ o.first) o.nev 0; eq "err -1 (uncompensated)" o.emax (-1); eq "err min" o.emin (-1);
      ok "the model reports no anchor" (ks <> [] && List.for_all (fun w -> T_engine.contains w "no anchor") ks);
      let o, _ = init_first_lag ~hcomp:1 in
      eq "err 0 with H = P - 2" o.emin 0; eq "err max" o.emax 0);
  (match Sys.getenv_opt "WP7_APPL" with
   | Some "d6" ->
     (* batch 3 option (c): U1M at 50 MHz with E = L = 22, H = P - 2 *)
     List.iter (fun (dev, fast, slow) ->
         let rf = utx ~hcomp:1 ~pcode:0x003200 ~np:fast ~e:22 ~l:22 () and rs = utx ~hcomp:1 ~pcode:0x003200 ~np:slow ~e:22 ~l:22 () in
         let lo = min rf.emin rs.emin and hi = max rf.emax rs.emax in
         Printf.printf "APPL6 U1M 50 MHz peer +-%s%%, H = P - 2: E = L = 22: reports %d (frames %d+%d, ACCEPTs %d), err %d ... %d, needs E >= %d, L >= %d, slack E %d, L %d\n%!"
           dev (rf.nev + rs.nev) rf.done_ rs.done_ (rf.nacc + rs.nacc) lo hi (max 0 (- lo)) (max 0 hi) (22 - max 0 (- lo)) (22 - max 0 hi))
       [ ("2", (2500, 51), (2500, 49)); ("2.25", (20000, 409), (20000, 391)) ]
   | Some "d4" -> report_d4 ()
   | Some _ -> report ()
   | None -> ())
