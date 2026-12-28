(* Delivery 2 (part 2c), second half: the UART receive margins of isa 10.6.1 / 10.6.4 (WP7 Q56 reading A) and
   the CLKREC_ADV sample-position report of isa 6.11 (Q57), measured by running the model.

   UART: the reference receive firmware of isa 10.6.6 (and its r = 1 and parity-enabled variants), 9 data bits
   + even parity + stop (L = 12, TR = 10), against a peer of bit time N_p = pn/q cycles (exact, isa 10.5)
   sending back-to-back frames in bursts; burst b starts at sub-cycle phase (b mod Q)/Q. The model's inputs V
   are the synchronized pads: V(c) = pad(edge c - 1) (isa 7.5.2, 7.5.4: a level WAIT detects a pad edge t_e in
   d with 1 <= d - t_e < 2; an INB retiring in c samples the pad at edge c - 1; the engine sample of a tick
   in cycle x reads the pad at edge x - 1). Every time is exact, in units of 1/(Q q) cycle.

   The full search (every H of the 1/256 grid, one representative per tick pattern, every row) runs only when
   the environment variable WP7_UART_MARGINS is set; the regular test list runs the fixed checks at the end. *)
open H

let pr = Printf.sprintf

(* ---------------------------------------------------------------- the firmware of isa 10.6.6 *)
let prog_ref =
  [| 0x4A00; 0x6A10; 0x4000; 0x0A01; 0xD040; 0xD181; 0xCF04; 0x4000; 0xC520; 0xC007; 0xCF01; 0xAA00; 0xD000;
     0x7180; 0x4000; 0x2A11; 0xC680; 0xD040; 0xCF04; 0xBBFF; 0xA00E; 0x6580; 0xC015; 0xCE0F; 0xB3FE; 0x4580;
     0x261C; 0x4580; 0xC680; 0x4A00; 0x0501 |]

(* r = 1 variant and parity-enabled loop (isa 10.6.6 "Variants"); extra NOPs before the wrap give r = 2 + extra
   (the re-arm cliff), with the absolute targets of the frame-error path moved accordingly *)
let program ~r ~parity ~extra =
  let a = Array.copy prog_ref in
  if r = 1 then begin a.(0x0E) <- 0xC680; a.(0x0F) <- 0x4000; a.(0x10) <- 0x2A11 end;
  if parity then a.(0x08) <- 0xC540;
  let fix w =
    if w lsr 14 = 0 && w land 0xFF >= 0x11 then w + extra             (* JMP *)
    else if w lsr 8 = 0xC0 && w land 0xFF >= 0x11 then w + extra      (* DJNZ *)
    else w
  in
  let l = Array.to_list (Array.map fix a) in
  let head = List.filteri (fun i _ -> i <= 0x10) l and tail = List.filteri (fun i _ -> i > 0x10) l in
  (head @ List.init extra (fun _ -> 0x2500) @ tail, 0x10 + extra)

let pc_start_wait = 0x01
let pc_start_check = 0x03
let pc_inb = 0x08
let pc_stop r = if r = 1 then 0x10 else 0x0F
let l_bits = 12
let n_data = 9
let parity9 d = let rec pc x = if x = 0 then 0 else (x land 1) + pc (x lsr 1) in pc d land 1
let ceil_div a b = if a >= 0 then (a + b - 1) / b else - ((- a) / b)
let floor_div a b = if a >= 0 then a / b else - ((- a + b - 1) / b)

type res = {
  ok : bool; why : string;
  mrg : int * int;        (* minimum R1 margin of the loop's own samples (num, den) in cycles *)
  mrg_eng : int * int;    (* minimum margin of the engine samples of the data and parity bits, k = 1..10 *)
  r_meas : int;           (* cycles from the stop-sampling retire to the next start WAIT issue (minimum) *)
  slack : int;            (* min over frames of (detection cycle of the next start edge - start WAIT issue) *)
  frames : int; words_ok : bool; formula_ok : bool;
}

(* probe: Some off inverts the pad for one cycle at the predicted sample edge of every data and parity bit,
   shifted by off cycles (isa 7.5.4 rows: direct j = 1 sample at ceil(t_e) + 2 + ceil(H + kP), engine sample
   2 cycles earlier); with off = 0 every such bit must be received inverted, with off <> 0 none *)
let uart_run ?(bursts = 64) ?(frames = 16) ?(qph = 64) ?(extra = 0) ?probe ~np:(pn, q) ~hcode ~pcode ~r ~parity () =
  let prog, wrap_end = program ~r ~parity ~extra in
  let u = qph * q and npu = qph * pn in
  let stride = (frames * l_bits * ((pn / q) + 2)) + 80 in
  let t0 = 600 in
  let tb b = ((t0 + (b * stride)) * qph + (b mod qph)) * q in
  let data g = (0x0A5 + (0x13B * g)) land 0x1FF in
  let bit_of g k =
    if k = 0 then 0 else if k <= n_data then (data g lsr (k - 1)) land 1
    else if k = n_data + 1 then parity9 (data g) else 1
  in
  let t_frame g = tb (g / frames) + ((g mod frames) * l_bits * npu) in
  let edge g k = ceil_div (t_frame g) u + 2 + ceil_div (hcode + (k * pcode)) 256 - (if parity then 2 else 0) in
  let pad tau =
    let b = floor_div (tau - t0) stride in
    if b < 0 || b >= bursts then 1
    else
      let rel = (tau * u) - tb b in
      if rel < 0 then 1
      else
        let i = rel / npu in
        let f = i / l_bits and k = i mod l_bits in
        if f >= frames then 1
        else
          let g = (b * frames) + f in
          let lv = bit_of g k in
          match probe with
          | Some off ->
            (* the probe of bit k' of frame g' may fall in the neighbouring bit: look at k' = k-1, k, k+1 *)
            let hit = List.exists (fun k' -> k' >= 1 && k' <= n_data + 1 && edge g k' + off = tau) [ k - 1; k; k + 1 ] in
            if hit then 1 - lv else lv
          | None -> lv
  in
  let s =
    setup ~progs:[ (0, prog) ]
      ~ops:[ wcfg 0 0x11 0x0330; wcfg 0 0x00 0x1000; wcfg 0 0x13 0x0008; wcfg 0 0x08 0x0012; wcfg 0 0x0D 0x0020;
             wcfg 0 0x09 0x0001; wcfg 0 0x0A 0x0000; wcfg 0 0x0C 0x0000; wcfg 0 0x06 0x0000;
             wcfg 0 0x02 (pcode land 0xFFFF); wcfg 0 0x03 (pcode lsr 16); wcfg 0 0x04 (hcode land 0xFFFF);
             wcfg 0 0x05 (hcode lsr 16); wcfg 0 0x10 ((wrap_end lsl 8) lor 0x01); wreg 0 1 0x1000;
             wreg 0 2 (n_data + 1) ] ()
  in
  vfun := (fun c -> pad (c - 1) lsl 3);
  ignore (step s ~op:(start 0));
  let total = bursts * frames in
  let fin = t0 + (bursts * stride) + 200 in
  let mrg = ref max_int and mrg_eng = ref max_int and r_meas = ref max_int and slack = ref max_int in
  let fail = ref None and formula_ok = ref true and words = ref [] in
  let g = ref (-1) and ticks = Array.make l_bits 0 and nt = ref 0 and d = ref 0 and ninb = ref 0 in
  let stop_c = ref (-1) and waiting = ref false in
  let note why = if !fail = None then fail := Some why in
  let pcs = pc_stop r in
  let hp k = ceil_div (hcode + (k * pcode)) 256 in
  let engine k = parity && k >= 1 && k <= n_data + 1 in
  let chk k sc =
    let lo = t_frame !g + (k * npu) in
    let su = sc * u in
    let m = min (su - lo) (lo + npu - su) in
    if k < !nt && sc <> ticks.(k) + (if engine k then -1 else 1) then formula_ok := false;
    if sc <> ceil_div (t_frame !g) u + 2 + hp k - (if engine k then 2 else 0) then formula_ok := false;
    if m <= 0 then note (pr "frame %d bit %d sampled outside its bit (margin %d/%d cycle)" !g k m u);
    mrg := min !mrg m
  in
  while s.M.counter < fin && !fail = None do
    let c = s.M.counter in
    let op =
      match (core s 0).M.rxf with w :: _ -> words := w :: !words; Some (pop 0) | [] -> None
    in
    let o = step ?op s in
    let m = o.M.mons.(0) and pc = o.M.pcs.(0) in
    if m.M.issue && pc = pc_start_wait && !waiting then begin
      waiting := false;
      if !stop_c >= 0 then r_meas := min !r_meas (c - !stop_c);
      if !g + 1 < total && (!g + 1) mod frames <> 0 then
        slack := min !slack (ceil_div (t_frame (!g + 1)) u + 1 - c)
    end;
    if m.M.retire && pc = pc_start_wait then begin
      incr g; d := c; nt := 0; ninb := 0;
      if !g >= total then note (pr "extra anchor in %d" c)
      else if c <> ceil_div (t_frame !g) u + 1 then
        note (pr "frame %d anchored in %d, its start edge detected in %d" !g c (ceil_div (t_frame !g) u + 1))
    end;
    if m.M.tick && !g >= 0 && c > !d && !nt < l_bits then begin ticks.(!nt) <- c; incr nt end;
    if !g >= 0 && !g < total then begin
      if m.M.retire && pc = pc_start_check then chk 0 (c - 1);
      if m.M.retire && pc = pc_inb then begin
        incr ninb;
        let k = !ninb in
        if k < !nt then begin
          let x = ticks.(k) in
          let lo = t_frame !g + (k * npu) in
          let su = (x - 1) * u in
          mrg_eng := min !mrg_eng (min (su - lo) (lo + npu - su));
          chk k (if parity then x - 1 else c - 1)
        end
        else note "INB without its tick"
      end;
      if m.M.retire && pc = pcs then begin chk (l_bits - 1) (c - 1); stop_c := c; waiting := true end
    end
  done;
  let inv = probe = Some 0 in
  let want =
    List.init (if !fail = None then total else 0) (fun g ->
        let d = if inv then data g lxor 0x1FF else data g and p = if inv then 1 - parity9 (data g) else parity9 (data g) in
        (d lor (p lsl 9)) lsl 1)
  in
  let got = List.rev !words in
  let words_ok = !fail <> None || got = want in
  if !fail = None && not words_ok then note "received words differ from the frames sent";
  if !fail = None && !g + 1 <> total then note (pr "%d frames anchored of %d" (!g + 1) total);
  { ok = !fail = None; why = (match !fail with Some w -> w | None -> ""); mrg = (!mrg, u); mrg_eng = (!mrg_eng, u);
    r_meas = !r_meas; slack = !slack; frames = !g + 1; words_ok; formula_ok = !formula_ok }

(* ---------------------------------------------------------------- rows and the search of isa 10.6.1 *)
type row = { clk : int; dev : string; fast : int * int; slow : int * int; pcode : int; nnom : int * int }

let rows = [
  { clk = 50; dev = "2.25"; fast = (163, 10); slow = (341, 20); pcode = 0x10AB; nnom = (50, 3) };
  { clk = 50; dev = "2.00"; fast = (2500, 153); slow = (2500, 147); pcode = 0x10AB; nnom = (50, 3) };
  { clk = 40; dev = "2.25"; fast = (326, 25); slow = (341, 25); pcode = 0x0D55; nnom = (40, 3) };
  { clk = 40; dev = "2.00"; fast = (2000, 153); slow = (2000, 147); pcode = 0x0D55; nnom = (40, 3) } ]

let lt (a, b) (c, d) = a * d < c * b
let rmin x y = if lt y x then y else x
let rstr (a, b) = pr "%.4f" (float_of_int a /. float_of_int b)
(* margins are guarantees: round down (isa 10.6.4) *)
let rdown (a, b) digits = let f = 10. ** float_of_int digits in floor (float_of_int a /. float_of_int b *. f) /. f

(* R2 by the formula of isa 10.6.1 for the faster peer *)
let rmax_formula row hcode =
  let pn, q = row.fast in
  (l_bits * pn / q) - 2 - ceil_div (hcode + ((l_bits - 1) * row.pcode)) 256

let pattern row hcode = List.init l_bits (fun k -> ceil_div (hcode + (k * row.pcode)) 256)

(* one candidate per tick pattern: the smallest grid H giving it, H >= 1.0, while R2 holds at r *)
let candidates row r =
  let rec go h last acc =
    if rmax_formula row h < r then List.rev acc
    else
      let p = pattern row h in
      if Some p = last then go (h + 1) last acc else go (h + 1) (Some p) (h :: acc)
  in
  go 0x100 None []

let both ?bursts ?frames ?qph row hcode r parity =
  let f = uart_run ?bursts ?frames ?qph ~np:row.fast ~hcode ~pcode:row.pcode ~r ~parity () in
  let sl = uart_run ?bursts ?frames ?qph ~np:row.slow ~hcode ~pcode:row.pcode ~r ~parity () in
  (f, sl)

let search row r parity =
  let cands = candidates row r in
  let scr = List.map (fun h -> (h, both ~bursts:16 ~frames:8 ~qph:16 row h r parity)) cands in
  let good = List.filter (fun (_, (f, s)) -> f.ok && s.ok) scr in
  match good with
  | [] -> (List.length cands, None)
  | _ ->
    let m (f, s) = rmin f.mrg s.mrg in
    let best = List.fold_left (fun acc (_, fs) -> let x = m fs in if lt acc x then x else acc) (m (snd (List.hd good))) good in
    (* every candidate within 4/64 cycle of the screening best is run with the full sweep *)
    let near = List.filter (fun (_, fs) -> let a, b = m fs and c, d = best in (a * d * 64) + (4 * b * d) >= c * b * 64) good in
    let full = List.map (fun (h, _) -> (h, both row h r parity)) near in
    let fullok = List.filter (fun (_, (f, s)) -> f.ok && s.ok) full in
    let pick =
      List.fold_left
        (fun acc (h, fs) -> match acc with
           | None -> Some (h, fs)
           | Some (_, fs0) -> if lt (m fs0) (m fs) then Some (h, fs) else acc)
        None fullok
    in
    (List.length cands, pick)

let report_row row r parity =
  let ncand, pick = search row r parity in
  let loop = if parity then "parity-enabled" else "direct" in
  match pick with
  | None -> Printf.printf "UART-ROW %d MHz +-%s%% r=%d %s loop: no H with R1 and R2 (%d candidates)\n%!" row.clk row.dev r loop ncand
  | Some (h, (f, s)) ->
    let m = rmin f.mrg s.mrg and me = rmin f.mrg_eng s.mrg_eng in
    let nn, nd = row.nnom in
    let bits (a, b) = (a * nd, b * nn) in
    Printf.printf
      "UART-ROW %d MHz +-%s%% r=%d %s loop: best H = %.4f (0x%06X), margin %.2f cycles = %.3f bit, r_max = %d (formula) / %d (model: r %d + min slack %d), engine samples (k = 1..10) %.2f cycles, %d candidates, frames %d+%d, formula %b, words %b\n%!"
      row.clk row.dev r loop (float_of_int h /. 256.) h (rdown m 2) (rdown (bits m) 3) (rmax_formula row h)
      (min f.r_meas s.r_meas + min f.slack s.slack) (min f.r_meas s.r_meas) (min f.slack s.slack) (rdown me 2) ncand
      f.frames s.frames (f.formula_ok && s.formula_ok) (f.words_ok && s.words_ok)

(* ---------------------------------------------------------------- CLKREC_ADV sample position (isa 6.11) *)
(* generic receive, CLKREC_EN = 1, USB low-speed rate; transitions every 45 cycles at phase (j mod 64)/64; on a
   pair the later pin crosses skew cycles after the earlier one (the reference). Position = pad edge sampled by
   the first tick after the re-phase, minus the bit centre (edge + N/2), in cycles. *)
let clkrec ~clk ~pair ~adv ~skews =
  let pcode = if clk = 50 then 0x2155 else 0x1AAB and nn = if clk = 50 then 100 else 80 in   (* N = nn/3 *)
  let qph = 64 and spacing = 45 and t0 = 600 in
  let u = qph * 3 in
  let nsk = List.length skews in
  let nj = qph * nsk in
  let tj j = ((t0 + (spacing * j)) * qph + (j mod qph)) * 3 in
  let skew j = List.nth skews (j / qph) in
  (* level of the earlier and the later pin: transition j moves the pair to K (j even) or J (j odd) *)
  let state_after j = if j mod 2 = 0 then 1 else 0 in       (* 1 = K, 0 = J *)
  let pin_level tau which =
    (* which = 0: the pin that crosses first, 1: the other *)
    let tu = tau * u in
    let rec last j acc = if j >= nj then acc else
        let t = tj j + (if which = 1 then skew j * u else 0) in
        if tu >= t then last (j + 1) (Some j) else acc in
    match last 0 None with None -> 0 | Some j -> state_after j
  in
  let v_of c =
    let tau = c - 1 in
    if pair then begin
      let a = pin_level tau 0 and b = pin_level tau 1 in
      (* K = (D+ 1, D- 0); D+ crosses first for even j's ... here: pin 0 is D+ (vp0 = ui_in[0]), pin 1 is D- *)
      let dp = a and dm = 1 - b in
      dp lor (dm lsl 1)
    end
    else pin_level tau 0 lsl 1
  in
  let s = setup ~progs:[ (0, [ 0x6500 ]) ]
      ~ops:[ wcfg 0 0x11 0x0010; wcfg 0 0x13 (if pair then 0x14 else 0x04); wcfg 0 0x08 0x02;
             wcfg 0 0x06 (0x01 lor (adv lsl 4)); wcfg 0 0x02 pcode ] () in
  vfun := v_of;
  ignore (step s ~op:(start 0));
  let p = pcode in
  let acc = min ((p / 2) + (256 * adv)) (p - 256) in
  let m = ceil_div (p - acc) 256 in
  let lo = ref max_int and hi = ref min_int and mok = ref true in
  let next_j = ref 0 and det = ref (-1) in
  let fin = t0 + (spacing * nj) + 60 in
  while s.M.counter < fin do
    let c = s.M.counter in
    let o = step s in
    if !next_j < nj && !det < 0 then begin
      let j = !next_j in
      let later = tj j + (if pair then skew j * u else 0) in
      det := ceil_div later u + 1
    end;
    if !det >= 0 && o.M.mons.(0).M.tick && c > !det then begin
      let j = !next_j in
      if c - !det <> m then mok := false;
      let pos = ((c - 1) * u) - tj j - (nn * qph / 2) in    (* (N/2) * u = nn/3/2 * 192 = nn * 32 *)
      lo := min !lo pos; hi := max !hi pos;
      incr next_j; det := -1
    end
  done;
  (m, (!lo, u), (!hi, u), !mok, !next_j = nj)

let report_clkrec () =
  List.iter (fun (clk, pair, adv, skews) ->
      let m, lo, hi, mok, all = clkrec ~clk ~pair ~adv ~skews in
      Printf.printf "CLKREC %d MHz %s CLKREC_ADV = %d: m = %d, sample position %s ... %s cycles from the bit centre (skew %d..%d, %d phases), first tick d+m for every transition %b, all transitions seen %b\n%!"
        clk (if pair then "pair" else "single-ended") adv m (rstr lo) (rstr hi) (List.hd skews)
        (List.nth skews (List.length skews - 1)) 64 mok all)
    [ (50, false, 2, [ 0 ]); (50, false, 1, [ 0 ]); (40, false, 2, [ 0 ]); (40, false, 1, [ 0 ]);
      (50, true, 7, List.init 11 Fun.id); (50, true, 6, List.init 11 Fun.id);
      (40, true, 6, List.init 9 Fun.id); (40, true, 5, List.init 9 Fun.id) ]

(* ---------------------------------------------------------------- tests *)
let row50 = List.hd rows

let run () =
  test "uart.uart001_direct_r2_samples_follow_the_contract" (fun () ->
      List.iter (fun np ->
          let x = uart_run ~bursts:4 ~frames:4 ~qph:4 ~np ~hcode:0x04A8 ~pcode:0x10AB ~r:2 ~parity:false () in
          ok ("run ok: " ^ x.why) x.ok; ok "every sample at the formula's edge" x.formula_ok;
          ok "words" x.words_ok; eq "r measured" x.r_meas 2; eq "frames" x.frames 16)
        [ row50.fast; row50.slow ]);
  test "uart.uart_r1_variant" (fun () ->
      let x = uart_run ~bursts:4 ~frames:4 ~qph:4 ~np:row50.fast ~hcode:0x04A8 ~pcode:0x10AB ~r:1 ~parity:false () in
      ok ("run ok: " ^ x.why) x.ok; eq "r measured" x.r_meas 1; ok "formula" x.formula_ok);
  test "uart.uart_parity_loop_engine_samples_two_cycles_earlier" (fun () ->
      let x = uart_run ~bursts:4 ~frames:4 ~qph:4 ~np:row50.slow ~hcode:0x0600 ~pcode:0x10AB ~r:2 ~parity:true () in
      ok ("run ok: " ^ x.why) x.ok; ok "formula (engine samples at S_k - 2)" x.formula_ok; ok "words" x.words_ok);
  test "uart.uart_sample_instants_probe" (fun () ->
      (* the model reads the pad exactly at the edges the margins are computed for: a 1-cycle glitch there
         inverts every data and parity bit; the same glitch one cycle later or earlier changes nothing *)
      List.iter (fun (parity, hcode) ->
          let at off = uart_run ~bursts:4 ~frames:4 ~qph:4 ~probe:off ~np:row50.slow ~hcode ~pcode:0x10AB ~r:2 ~parity () in
          let x = at 0 in
          ok (pr "parity %b: glitch at the sample edge inverts the bits: %s" parity x.why) (x.ok && x.words_ok);
          List.iter (fun off -> let y = at off in
                      ok (pr "parity %b: glitch %+d cycle leaves them: %s" parity off y.why) (y.ok && y.words_ok)) [ -1; 1 ])
        [ (false, 0x04A8); (true, 0x0653) ]);
  test "uart.uart033_rearm_cliff" (fun () ->
      (* 50 MHz, fast peer +2.25 %, H = 0x0004A8: r_max = 4 by isa 10.6.1 *)
      eq "r_max formula" (rmax_formula row50 0x04A8) 4;
      let at extra = uart_run ~bursts:16 ~frames:16 ~qph:16 ~extra ~np:row50.fast ~hcode:0x04A8 ~pcode:0x10AB ~r:2 ~parity:false () in
      let ok4 = at 2 and bad5 = at 3 in
      ok ("r = 4 holds: " ^ ok4.why) ok4.ok; eq "r measured 4" ok4.r_meas 4;
      ok "r = 5 loses the anchor" (not bad5.ok));
  test "clkrec.diag023_first_tick_after_rephase_d_plus_m" (fun () ->
      let m, _, _, mok, all = clkrec ~clk:50 ~pair:true ~adv:7 ~skews:[ 0; 5; 10 ] in
      eq "m (isa 6.11, 50 MHz pair, CLKREC_ADV 7)" m 10; ok "every first tick at d + m" mok; ok "all seen" all);
  (* WP7_UART_MARGINS: comma-separated jobs, "clkrec" and/or rows "50-2.25", "50-2.00", "40-2.25", "40-2.00" *)
  match Sys.getenv_opt "WP7_UART_MARGINS" with
  | None -> ()
  | Some jobs ->
    let jobs = String.split_on_char ',' jobs in
    if List.mem "clkrec" jobs then report_clkrec ();
    List.iter (fun row ->
        if List.mem (pr "%d-%s" row.clk row.dev) jobs then
          List.iter (fun (r, parity) -> report_row row r parity) [ (2, false); (1, false); (2, true); (1, true) ])
      rows
