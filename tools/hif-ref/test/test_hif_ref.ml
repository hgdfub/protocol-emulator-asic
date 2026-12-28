(* tools/hif-ref tests (W4-I). Written from isa.md Appendix A before the implementation (test first).
   One PASS/FAIL line per test, SUMMARY lines per group and overall, exit 1 on any failure.

   Timing convention used for the expected cycles (isa §3.10 L2116, §10.8.1 L9502-9505): a pad
   edge whose first cycle at the new level is e is detected in cycle e+2 (d(e) = s+1 with s = e+1);
   a MISO bit launched in a detection cycle d is on the pin from d+1. *)

open Hif_ref
open Types

let failf fmt = Printf.ksprintf failwith fmt
let hexl l = String.concat " " (List.map (Printf.sprintf "%02X") l)
let eq_bytes what exp got = if exp <> got then failf "%s: expected [%s], got [%s]" what (hexl exp) (hexl got)
let eq_int what exp got = if exp <> got then failf "%s: expected 0x%X, got 0x%X" what exp got
let eq_bool what exp got = if exp <> got then failf "%s: expected %b, got %b" what exp got
let req cond fmt = Printf.ksprintf (fun s -> if not cond then failwith s) fmt

(* ------------------------------------------------------------------------------------------ *)
(* Test environment: boundary/recorder status with a small FIFO and run-state model.            *)

module Env = struct
  type t = {
    depth : int;
    mutable busy : bool;
    halted : bool array;
    ran : bool array;
    tx : int list array;            (* TX FIFO contents (host -> core), oldest first *)
    rx : int list array;            (* RX FIFO contents (core -> host), head first *)
    mutable attn : bool;
    mutable op_rej : bool;
    ill : bool array;
    mutable rmap : int -> int;
    mutable rec_state : int;
    mutable rec_ovf : bool;
    mutable chain_empty : bool;
    mutable rec_wcnt : int;
    mutable rec_mem : int -> int;
    mutable fifo_model : bool;      (* apply push/pop OPs to tx/rx from the next cycle *)
    mutable run_model : bool;       (* apply CTRL START/STEP/STOP/RESET to halted/ran *)
    mutable rec_model : bool;       (* apply ARM/RECCLOSE to rec_state *)
    mutable pre : int -> t -> unit; (* called before the status of cycle c is taken *)
    mutable post : int -> outputs -> Chip.event list -> unit;
    mutable violations : string list;
  }

  let create ?(depth = 8) () = {
    depth; busy = false; halted = [| true; true; true |]; ran = [| false; false; false |];
    tx = [| []; []; [] |]; rx = [| []; []; [] |]; attn = false; op_rej = false;
    ill = [| false; false; false |]; rmap = (fun _ -> 0); rec_state = 0; rec_ovf = false;
    chain_empty = false; rec_wcnt = 0; rec_mem = (fun _ -> 0); fifo_model = true;
    run_model = false; rec_model = false; pre = (fun _ _ -> ()); post = (fun _ _ _ -> ());
    violations = [];
  }

  let status (e : t) c : Types.status =
    e.pre c e;
    { busy = e.busy; halted = Array.copy e.halted; ran = Array.copy e.ran;
      tx_cnt = Array.map List.length e.tx; rx_cnt = Array.map List.length e.rx;
      rx_head = Array.map (function [] -> 0 | h :: _ -> h) e.rx;
      attn = e.attn; op_rej = e.op_rej; ill = Array.copy e.ill; rmap = e.rmap;
      rec_state = e.rec_state; rec_ovf = e.rec_ovf; chain_empty = e.chain_empty;
      rec_wcnt = e.rec_wcnt;
      rec_mem = (let w = e.rec_wcnt and m = e.rec_mem in
                 fun a -> if a < 0 || a >= w then failf "rec_mem called at %d >= REC_WCNT %d" a w else m a) }

  let on_cycle (e : t) c (o : outputs) evs =
    (match o.op with
     | Some op ->
       let k = (op.addr lsr 8) land 3 in
       if e.fifo_model && op.typ = t_push then begin
         if k > 2 || List.length e.tx.(k) >= e.depth then
           e.violations <- Printf.sprintf "c%d push into full TX %d" c k :: e.violations
         else e.tx.(k) <- e.tx.(k) @ [ op.data ]
       end;
       if e.fifo_model && op.typ = t_pop then begin
         match if k > 2 then [] else e.rx.(k) with
         | [] -> e.violations <- Printf.sprintf "c%d pop from empty RX %d" c k :: e.violations
         | _ :: t -> e.rx.(k) <- t
       end;
       if op.typ = t_wprog && k <= 2 && not e.halted.(k) then
         e.violations <- Printf.sprintf "c%d write-program to running core %d" c k :: e.violations;
       if e.run_model && op.typ = t_ctrl && k <= 2 then begin
         match op.addr land 0xF with
         | 1 | 3 -> if e.halted.(k) then (e.halted.(k) <- false; e.ran.(k) <- true)
         | 2 | 4 -> e.halted.(k) <- true
         | _ -> ()
       end
     | None -> ());
    (if e.rec_model then
       match o.local with
       | Some Arm -> e.rec_state <- 1; e.chain_empty <- false
       | Some Recclose -> e.rec_state <- (if e.rec_state = 0 then 2 else 3); e.chain_empty <- false
       | _ -> ());
    e.post c o evs
end

(* ------------------------------------------------------------------------------------------ *)
(* Running and observing                                                                        *)

let b0 = default_build
let tm = Spi_pins.default_timing
let f = Drive.frame

let run ?(build = b0) ?(timing = tm) ?(reset_cycles = 2) ?(tail = 24) ?env items =
  let env = match env with Some e -> e | None -> Env.create ~depth:build.fifo_depth () in
  Drive.run ~timing ~reset_cycles ~tail build ~status:(Env.status env) ~on_cycle:(Env.on_cycle env)
    items

let fr k (r : Drive.result) = List.nth r.frames k
let miso k r = (fr k r).miso_bytes
let det (fo : Drive.frame_obs) m = fo.edges.(m) + 2      (* detection cycle of rising edge m *)
let byte_end fo k = det fo ((8 * k) + 7)                  (* detection of byte k's last bit *)
let fall_det (fo : Drive.frame_obs) = fo.t_fall + 2

let ops (r : Drive.result) =
  List.concat (List.mapi (fun c (o : outputs) -> match o.op with Some op -> [ (c, op) ] | None -> []) (Array.to_list r.outs))
let locals (r : Drive.result) =
  List.concat (List.mapi (fun c (o : outputs) -> match o.local with Some l -> [ (c, l) ] | None -> []) (Array.to_list r.outs))
let actions (r : Drive.result) =
  List.concat
    (List.mapi
       (fun c (o : outputs) ->
         (match o.op with Some op -> [ (c, Op op) ] | None -> [])
         @ match o.local with Some l -> [ (c, Local l) ] | None -> [])
       (Array.to_list r.outs))

let last (r : Drive.result) = r.outs.(Array.length r.outs - 1)
let show_ops l = String.concat "; " (List.map (fun (c, o) -> Printf.sprintf "c%d %s" c (string_of_op o)) l)
let show_acts l = String.concat "; " (List.map (fun (c, a) -> Printf.sprintf "c%d %s" c (string_of_action a)) l)
let op typ addr data = { typ; addr; data }

let eq_ops what exp got =
  if exp <> got then failf "%s: expected {%s}, got {%s}" what (show_ops exp) (show_ops got)
let eq_acts what exp got =
  if exp <> got then failf "%s: expected {%s}, got {%s}" what (show_acts exp) (show_acts got)
let no_actions what r = eq_acts what [] (actions r)

(* words to bytes, high byte first *)
let wb l = List.concat_map (fun w -> [ (w lsr 8) land 0xFF; w land 0xFF ]) l

(* ------------------------------------------------------------------------------------------ *)
(* Registry                                                                                     *)

let tests : (string * string * (unit -> unit)) list ref = ref []
let t group name fn = tests := (group, name, fn) :: !tests

(* ========================================================================================== *)
(* helper: the A.2.2 pin generator and checker (test infrastructure, not the model)            *)

let () =
  t "helper" "timing validation: default ok, D=7 / high=1 / t_CSS=7 / t_CSH=4<=high rejected" (fun () ->
      req (Spi_pins.validate tm = Ok ()) "default timing rejected";
      List.iter
        (fun bad -> req (Spi_pins.validate bad <> Ok ()) "bad timing accepted")
        [ { tm with d_spi = 7 }; { tm with high = 1 }; { tm with t_css = 7 }; { tm with t_csh = 4 };
          { tm with t_csw = 7 }; { tm with d_spi = 8; high = 7 } ]);
  t "helper" "bits_of is MSB first" (fun () ->
      let b = Spi_pins.bits_of ~bytes:[ 0x80; 0x01 ] ~partial:[ true ] in
      req (b = [ true; false; false; false; false; false; false; false;
                 false; false; false; false; false; false; false; true; true ]) "wrong bit order");
  t "helper" "generated waves conform to A.2.2 (D=8, 12, 16)" (fun () ->
      List.iter
        (fun timing ->
          let r = Drive.run ~timing b0 ~status:(fun _ -> idle_status)
              [ f [ 0x01 ]; f [ 0x11; 0x10; 0xC6; 0x00 ] ~partial:[ true; false; true ]; f []; f [ 0xFF; 0x00; 0xA5 ] ] in
          match Spi_pins.check r.pins with Ok () -> () | Error e -> failf "D=%d: %s" timing.d_spi e)
        [ tm; { Spi_pins.d_spi = 12; high = 5; t_css = 9; t_csh = 6; t_csw = 10 };
          { Spi_pins.d_spi = 16; high = 8; t_css = 16; t_csh = 9; t_csw = 16 }; { tm with high = 2; t_csh = 4 } ]);
  t "helper" "checker is red on non-conforming waves" (fun () ->
      let r = Drive.run b0 ~status:(fun _ -> idle_status) [ f [ 0x5A; 0xA5 ] ] in
      let good = r.pins in
      req (Spi_pins.check good = Ok ()) "good wave rejected";
      let fo = List.hd r.frames in
      let mut name g = let p = Array.copy good in g p; req (Spi_pins.check p <> Ok ()) "%s accepted" name in
      let e1 = fo.edges.(1) in
      (* bit 1 of 0x5A is 1, bit 0 is 0: MOSI changes exactly at the rising edge -> setup violation *)
      mut "MOSI setup" (fun p -> p.(e1 - 1) <- { (p.(e1 - 1)) with mosi = not p.(e1).mosi });
      mut "MOSI hold" (fun p -> p.(e1 + 1) <- { (p.(e1 + 1)) with mosi = not p.(e1).mosi });
      mut "SCK period 7" (fun p -> p.(e1 - 1) <- { (p.(e1 - 1)) with sck = true; mosi = p.(e1).mosi });
      mut "t_CSS 7" (fun p -> p.(fo.t_fall) <- { (p.(fo.t_fall)) with cs_n = true });
      mut "t_CSH" (fun p -> for c = fo.t_rise - 2 to fo.t_rise - 1 do p.(c) <- { (p.(c)) with cs_n = true } done);
      mut "CS_n change with SCK high" (fun p ->
          let el = fo.edges.(Array.length fo.edges - 1) in
          for c = el + 1 to fo.t_rise + 1 do p.(c) <- { (p.(c)) with sck = true } done);
      mut "SCK high while CS_n high (O7 entry)" (fun p -> p.(3) <- { (p.(3)) with sck = true }))

(* ========================================================================================== *)
(* CRC (A.10.2)                                                                                 *)

let () =
  t "crc" "CRC-16/IBM-3740 check value 0x29B1 over \"123456789\"" (fun () ->
      eq_int "crc" 0x29B1 (Crc.of_bytes (List.init 9 (fun i -> Char.code "123456789".[i]))));
  t "crc" "A.10.2 vectors via program_word" (fun () ->
      eq_int "v1" 0x7DD3 (Crc.program_word Crc.init ~core:0 ~pc:0 ~word:0x2500);
      eq_int "v2" 0x90A8
        (Crc.program_word (Crc.program_word Crc.init ~core:1 ~pc:0x10 ~word:0xC600) ~core:1 ~pc:0x11 ~word:0x4510))

(* ========================================================================================== *)
(* reset (A.3.1 L10057-10060, §2.17, §3.13.2)                                                    *)

let reset_outputs what (o : outputs) =
  req (o.op = None && o.local = None) "%s: action during/after reset" what;
  eq_bool (what ^ " miso") false o.miso;
  eq_int (what ^ " hif_err") 0 o.hif_err;
  eq_int (what ^ " hif_crc") 0xFFFF o.hif_crc;
  eq_int (what ^ " rec_cfg0") 0x0F14 o.rec_cfg0;
  eq_int (what ^ " rec_cfg1") 0 o.rec_cfg1

(* manual stepping with explicit pads *)
let step_pins ?(build = b0) ?(status = fun _ -> idle_status) (pads : (bool * Spi_pins.pin) array) =
  let chip = Chip.create build in
  Array.mapi
    (fun c (rst, (p : Spi_pins.pin)) ->
      Chip.step chip { rst_sync = rst; pad_sck = p.sck; pad_cs_n = p.cs_n; pad_mosi = p.mosi; status = status c })
    pads

let () =
  t "reset" "reset values in and after reset (HIF_CRC 0xFFFF, REC_CFG0 0x0F14), no frame at release with CS_n high, then NOP gives 80 FE" (fun () ->
      let r = run ~reset_cycles:4 [ Drive.Idle 100; f [ 0x01; 0x00 ] ] in
      for c = 0 to 100 do reset_outputs (Printf.sprintf "cycle %d" c) r.outs.(c) done;
      eq_bytes "NOP" [ 0x80; 0xFE ] (miso 0 r));
  t "reset" "CS_n pad low across reset release: frame starts at the synchronized fall (MISO=S[7] from R+3)" (fun () ->
      let low = { Spi_pins.idle with cs_n = false } in
      let pads = Array.init 20 (fun c -> (c < 3, low)) in
      let o = step_pins pads in
      (* R = 3; V_cs(R)=V_cs(R+1)=1 (reset values), V_cs(R+2)=0 -> fall detected at R+2 = 5 *)
      eq_bool "miso R+2" false o.(5).miso;
      eq_bool "miso R+3" true o.(6).miso;
      eq_bool "miso R+12 (still S[7])" true o.(15).miso);
  t "reset" "reset in mid-frame: frame lost, registers back to reset values, no further OP" (fun () ->
      (* WPROG core 0 pc 0 two words; reset asserted after the first word's action point *)
      let r0 = run [ f [ 0x10; 0x00; 0x25; 0x00; 0x11; 0x22 ] ] in
      let fo = fr 0 r0 in
      let rst_at = byte_end fo 3 + 10 in
      (* the host also abandons the frame: pads idle from the reset on *)
      let pads = Array.mapi (fun c p -> (c < 2 || (c >= rst_at && c < rst_at + 3), if c >= rst_at then Spi_pins.idle else p)) r0.pins in
      let o = step_pins pads in
      let ops = List.filter_map (fun c -> o.(c).op) (List.init (Array.length o) Fun.id) in
      eq_int "OPs" 1 (List.length ops);
      eq_int "crc before reset" 0x7DD3 o.(rst_at - 1).hif_crc;
      for c = rst_at to Array.length o - 1 do reset_outputs (Printf.sprintf "cycle %d" c) o.(c) done)

(* ========================================================================================== *)
(* timing (A.2, A.3.3, A.8 issue cycles L10545-10547)                                           *)

let () =
  t "timing" "first MISO bit: 0 before, S[7] from CS_n fall pad + 3" (fun () ->
      let r = run [ f [ 0x01 ] ] in
      let fo = fr 0 r in
      eq_bool "t_fall+2" false r.outs.(fo.t_fall + 2).miso;
      eq_bool "t_fall+3" true r.outs.(fo.t_fall + 3).miso);
  t "timing" "MISO waveform of a 1-byte NOP is exact per cycle (launch at edge+2, pin at edge+3, H1 at rise+3)" (fun () ->
      let r = run [ f [ 0x01 ] ] in
      let fo = fr 0 r in
      (* bits: S = 0x80 (bits 0..7), then byte 1 = 0xFE launched at the 8th edge: MSB 1 *)
      let bit m = if m < 8 then (0x80 lsr (7 - m)) land 1 = 1 else true in
      for c = fo.t_fall to fo.t_rise + 6 do
        let exp =
          if c < fo.t_fall + 3 then false
          else if c >= fo.t_rise + 3 then false
          else begin
            let k = ref 0 in
            Array.iteri (fun i e -> if c >= e + 3 then k := i + 1) fo.edges;
            bit !k
          end
        in
        eq_bool (Printf.sprintf "miso c=%d" c) exp r.outs.(c).miso
      done);
  t "timing" "H1: CS_n rise mid-byte sets MISO to 0 exactly at rise+3" (fun () ->
      (* READ of 0x38 with ID 0xFFFF... : stop inside a 0xFF data byte *)
      let build = { b0 with design_id = 0xFFFF0000 } in
      let r = run ~build [ f [ 0x02; 0x38; 0x00 ] ~partial:[ false; false; false ] ] in
      let fo = fr 0 r in
      eq_bool "rise+2" true r.outs.(fo.t_rise + 2).miso;
      eq_bool "rise+3" false r.outs.(fo.t_rise + 3).miso);
  t "timing" "WPROG OP at the detection cycle of each word's last bit" (fun () ->
      let r = run [ f [ 0x10; 0x00; 0x12; 0x34; 0x56; 0x78 ] ] in
      let fo = fr 0 r in
      eq_ops "ops" [ (byte_end fo 3, op 0 0x000 0x1234); (byte_end fo 5, op 0 0x001 0x5678) ] (ops r));
  t "timing" "CTRL, WEVT, WREG OP at the detection cycle of the header's last bit" (fun () ->
      let r = run [ f [ 0x30; 0x02 ]; f [ 0x40; 0x01; 0x00 ]; f [ 0x52; 0x03; 0xAB; 0xCD ] ] in
      eq_ops "ops"
        [ (byte_end (fr 0 r) 1, op 2 0x002 0); (byte_end (fr 1 r) 2, op 5 0 0x0001);
          (byte_end (fr 2 r) 3, op 6 0x203 0xABCD) ] (ops r));
  t "timing" "XFER push at last-bit detection, pop 4 cycles after the word's launch, push before pop" (fun () ->
      let env = Env.create () in
      env.rx.(2) <- [ 0x1111; 0x2222 ];
      (* tt = 1, rr = 2: C = 0b10_01_10_00 = 0x98; N: n_rx 2, n_tx 2 *)
      let r = run ~env [ f [ 0x98; 0x22; 0xAA; 0x01; 0xBB; 0x02 ] ] in
      let fo = fr 0 r in
      eq_ops "ops"
        [ (byte_end fo 1 + 4, op 4 0x200 0); (byte_end fo 3, op 3 0x100 0xAA01);
          (byte_end fo 3 + 4, op 4 0x200 0); (byte_end fo 5, op 3 0x100 0xBB02) ] (ops r));
  t "timing" "ARM and RECCLOSE at byte 0's last bit; HIFCLR at M; MARK at TL; RECCFG at R1L" (fun () ->
      let env = Env.create () in
      env.rec_state <- 3; env.chain_empty <- true;
      let r = run ~env [ f [ 0x06 ]; f [ 0x04; 0x80 ]; f [ 0x05; 0x0F; 0x14; 0x00; 0x00 ] ] in
      let env2 = Env.create () in
      let r2 = run ~env:env2 [ f [ 0x07; 0xBE; 0xEF ]; f [ 0x08 ] ] in
      eq_acts "locals 1"
        [ (byte_end (fr 0 r) 0, Local Arm); (byte_end (fr 1 r) 1, Local (Hifclr 0x80));
          (byte_end (fr 2 r) 4, Local (Reccfg (0x0F14, 0))) ] (actions r);
      eq_acts "locals 2"
        [ (byte_end (fr 0 r2) 2, Local (Mark 0xBEEF)); (byte_end (fr 1 r2) 0, Local Recclose) ] (actions r2));
  t "timing" "HIF_ERR set at header completion, visible from the next cycle" (fun () ->
      let env = Env.create () in
      env.halted.(0) <- false;
      let r = run ~env [ f [ 0x10; 0x00 ] ] in
      let h = byte_end (fr 0 r) 1 in
      eq_int "at h" 0 r.outs.(h).hif_err;
      eq_int "at h+1" 1 r.outs.(h + 1).hif_err);
  t "timing" "HIF_CRC and REC_CFG0/1 change from the cycle after the action point" (fun () ->
      let r = run [ f [ 0x10; 0x00; 0x25; 0x00 ]; f [ 0x05; 0x00; 0x05; 0x00; 0x21 ] ] in
      let a = byte_end (fr 0 r) 3 and g = byte_end (fr 1 r) 4 in
      eq_int "crc at a" 0xFFFF r.outs.(a).hif_crc;
      eq_int "crc at a+1" 0x7DD3 r.outs.(a + 1).hif_crc;
      eq_int "cfg0 at g" 0x0F14 r.outs.(g).rec_cfg0;
      eq_int "cfg0 at g+1" 0x0005 r.outs.(g + 1).rec_cfg0;
      eq_int "cfg1 at g+1" 0x0021 r.outs.(g + 1).rec_cfg1);
  t "timing" "slower SCK (D=12 and D=16): same bytes, actions at the same edge-relative cycles" (fun () ->
      List.iter
        (fun timing ->
          let r = run ~timing [ f [ 0x01; 0x00 ]; f [ 0x23; 0x05; 0x00; 0x07 ] ] in
          eq_bytes "NOP" [ 0x80; 0xFE ] (miso 0 r);
          eq_bytes "WCFG" [ 0x80; 0xDC; 0x5A; 0x5A ] (miso 1 r);
          eq_ops "ops" [ (byte_end (fr 1 r) 3, op 1 0x305 0x0007) ] (ops r))
        [ { Spi_pins.d_spi = 12; high = 5; t_css = 9; t_csh = 6; t_csw = 10 };
          { Spi_pins.d_spi = 16; high = 8; t_css = 16; t_csh = 9; t_csw = 16 } ])

(* ========================================================================================== *)
(* status byte (A.4)                                                                            *)

let s_of setup =
  let env = Env.create () in
  setup env;
  let r = run ~env [ f [ 0x01 ] ] in
  List.hd (miso 0 r)

let () =
  t "status" "each S bit from its source" (fun () ->
      eq_int "idle" 0x80 (s_of ignore);
      eq_int "busy" 0xC0 (s_of (fun e -> e.busy <- true));
      eq_int "attn" 0xA0 (s_of (fun e -> e.attn <- true));
      eq_int "op_rej" 0x90 (s_of (fun e -> e.op_rej <- true));
      eq_int "ill0" 0x90 (s_of (fun e -> e.ill.(0) <- true));
      eq_int "ill2" 0x90 (s_of (fun e -> e.ill.(2) <- true));
      eq_int "state1" 0x80 (s_of (fun e -> e.rec_state <- 1));
      eq_int "state2" 0x88 (s_of (fun e -> e.rec_state <- 2));
      eq_int "state3" 0x88 (s_of (fun e -> e.rec_state <- 3));
      eq_int "rxne0" 0x81 (s_of (fun e -> e.rx.(0) <- [ 5 ]));
      eq_int "rxne1" 0x82 (s_of (fun e -> e.rx.(1) <- [ 5 ]));
      eq_int "rxne2" 0x84 (s_of (fun e -> e.rx.(2) <- [ 5; 6 ]));
      eq_int "tx only" 0x80 (s_of (fun e -> e.tx.(0) <- [ 5 ])));
  t "status" "S.ERR from HIF_ERR (after a refused WPROG)" (fun () ->
      let env = Env.create () in
      env.halted.(1) <- false;
      let r = run ~env [ f [ 0x11; 0x00 ]; f [ 0x01 ] ] in
      eq_bytes "S" [ 0x90 ] (miso 1 r));
  t "status" "S captured in the CS_n fall detection cycle (fall pad + 2)" (fun () ->
      let lay = run [ f [ 0x01 ] ] in
      let d0 = fall_det (fr 0 lay) in
      let at k = let env = Env.create () in env.pre <- (fun c e -> e.attn <- c >= k); List.hd (miso 0 (run ~env [ f [ 0x01 ] ])) in
      eq_int "attn from d0" 0xA0 (at d0);
      eq_int "attn from d0+1" 0x80 (at (d0 + 1)));
  t "status" "A.14 #1 status poll during the scrub (C0) and #2 link check (80 FE)" (fun () ->
      let env = Env.create () in
      env.busy <- true;
      let r = run ~env [ f [ 0x01 ] ] in
      eq_bytes "#1" [ 0xC0 ] (miso 0 r);
      eq_bytes "#2" [ 0x80; 0xFE ] (miso 0 (run [ f [ 0x01; 0x00 ] ])))

(* ========================================================================================== *)
(* NOP, READ, RDBOOT (A.6.1, A.6.2, A.6.14)                                                     *)

let () =
  t "nop" "NOP returns S, FE, then 5A filler (RD-58); no action" (fun () ->
      let r = run [ f [ 0x01; 0x00; 0x00; 0xFF ] ] in
      eq_bytes "miso" [ 0x80; 0xFE; 0x5A; 0x5A ] (miso 0 r);
      no_actions "nop" r);
  t "nop" "NOP works while BUSY" (fun () ->
      let env = Env.create () in
      env.busy <- true;
      let r = run ~env [ f [ 0x01; 0x00 ] ] in
      eq_bytes "miso" [ 0xC0; 0xFE ] (miso 0 r); no_actions "nop" r);
  t "read" "A.14 #3 read the design ID" (fun () ->
      let r = run ~build:{ b0 with design_id = 0x12AB34CD } [ f [ 0x02; 0x38; 0; 0; 0; 0; 0 ] ] in
      eq_bytes "miso" [ 0x80; 0xFD; 0x5A; 0x12; 0xAB; 0x34; 0xCD ] (miso 0 r);
      no_actions "read" r);
  t "read" "burst wraps at 0xFF -> 0x00; unused addresses read 0 whatever the boundary presents" (fun () ->
      let env = Env.create () in
      env.rmap <- (fun ra -> 0xBE00 lor ra);
      let r = run ~env [ f ([ 0x02; 0xFE; 0x00 ] @ List.init 6 (fun _ -> 0)) ] in
      eq_bytes "miso" [ 0x80; 0xFD; 0x5A; 0x00; 0x00; 0x00; 0x00; 0xBE; 0x00 ] (miso 0 r);
      let rd ra = let r = run ~env [ f [ 0x02; ra; 0x00; 0x00; 0x00 ] ] in List.nth (miso 0 r) 3 * 256 + List.nth (miso 0 r) 4 in
      List.iter (fun ra -> eq_int (Printf.sprintf "unused 0x%02X" ra) 0 (rd ra)) [ 0x0B; 0x0F; 0x1B; 0x2F; 0x37; 0x3C; 0x3F; 0x46; 0x80; 0xFF ];
      List.iter (fun ra -> eq_int (Printf.sprintf "boundary 0x%02X" ra) (0xBE00 lor ra) (rd ra)) [ 0x00; 0x0A; 0x10; 0x1A; 0x20; 0x2A; 0x30; 0x36 ]);
  t "read" "host_if/recorder registers 0x40-0x45 and PARAM/PARAM2 from build constants" (fun () ->
      let build = { b0 with fifo_depth = 6; pcw = 8; shd_present = 1; init_rtl = false; follow_rtl = true; rec_depth_log2 = 9 } in
      let env = Env.create ~depth:6 () in
      env.rec_state <- 3; env.rec_ovf <- true; env.chain_empty <- true; env.rec_wcnt <- 0x123;
      env.halted.(0) <- false;
      let r = run ~build ~env
          [ f [ 0x10; 0x00 ]; f [ 0x05; 0x00; 0x05; 0x01; 0x87 ];
            f ([ 0x02; 0x3A; 0x00 ] @ List.init 4 (fun _ -> 0)); f ([ 0x02; 0x40; 0x00 ] @ List.init 12 (fun _ -> 0)) ] in
      eq_bytes "PARAM PARAM2" [ 0x98; 0xFD; 0x5A; 0x31; 0x86; 0x00; 0x29 ] (miso 2 r);
      eq_bytes "0x40-0x45" [ 0x98; 0xFD; 0x5A; 0x00; 0x01; 0xFF; 0xFF; 0x00; 0x0F; 0x01; 0x23; 0x00; 0x05; 0x01; 0x87 ] (miso 3 r));
  t "read" "holding register: word value taken in the launch cycle of its first bit, never torn" (fun () ->
      let lay = run [ f [ 0x02; 0x02; 0x00; 0x00; 0x00 ] ] in
      let launch = byte_end (fr 0 lay) 2 in
      let rd k = let env = Env.create () in
        env.pre <- (fun c e -> e.rmap <- (fun _ -> if c >= k then 0xABCD else 0x1234));
        List.filteri (fun i _ -> i >= 3) (miso 0 (run ~env [ f [ 0x02; 0x02; 0x00; 0x00; 0x00 ] ])) in
      eq_bytes "change at launch+1" [ 0x12; 0x34 ] (rd (launch + 1));
      eq_bytes "change at launch" [ 0xAB; 0xCD ] (rd launch);
      eq_bytes "change mid-high-byte" [ 0x12; 0x34 ] (rd (launch + 20)));
  t "read" "works while BUSY, data bytes 00/FF/5A are data, no register changes" (fun () ->
      let env = Env.create () in
      env.busy <- true;
      env.rmap <- (fun ra -> if ra = 0x30 then 0xFF00 else if ra = 0x31 then 0x5AFF else 0);
      let r = run ~env [ f [ 0x02; 0x30; 0x00; 0; 0; 0; 0 ] ] in
      eq_bytes "miso" [ 0xC0; 0xFD; 0x5A; 0xFF; 0x00; 0x5A; 0xFF ] (miso 0 r);
      no_actions "read" r;
      Array.iter (fun (o : outputs) -> eq_int "hif_err" 0 o.hif_err; eq_int "crc" 0xFFFF o.hif_crc) r.outs);
  t "read" "A.14 #4 #5 #6: HIFCLR 9F, WPROG 2 words at core 1 pc 0x10, READ HIF_CRC = 90 A8" (fun () ->
      let r = run [ f [ 0x04; 0x9F ]; f [ 0x11; 0x10; 0xC6; 0x00; 0x45; 0x10 ]; f [ 0x02; 0x41; 0x00; 0x00; 0x00 ] ] in
      eq_bytes "#4" [ 0x80; 0xFB ] (miso 0 r);
      eq_bytes "#5" [ 0x80; 0xEE; 0x5A; 0x5A; 0x5A; 0x5A ] (miso 1 r);
      eq_bytes "#6" [ 0x80; 0xFD; 0x5A; 0x90; 0xA8 ] (miso 2 r));
  t "rdboot" "accepted in state 3: FC 5A 5A then W[A+j], 0 from REC_WCNT on, SRAM read only below REC_WCNT" (fun () ->
      let env = Env.create () in
      env.rec_state <- 3; env.chain_empty <- true; env.rec_wcnt <- 3;
      env.rec_mem <- (fun a -> [| 0x1111; 0x22FF; 0x005A |].(a));
      let r = run ~env [ f ([ 0x03; 0x00; 0x01; 0x00 ] @ List.init 6 (fun _ -> 0)) ] in
      eq_bytes "miso" [ 0x88; 0xFC; 0x5A; 0x5A; 0x22; 0xFF; 0x00; 0x5A; 0x00; 0x00 ] (miso 0 r);
      no_actions "rdboot" r);
  t "rdboot" "refused in states 0, 1, 2: ACK 00, 00 to the end, no error bit (A.6.14)" (fun () ->
      List.iter
        (fun st ->
          let env = Env.create () in
          env.rec_state <- st; env.rec_wcnt <- 2; env.rec_mem <- (fun _ -> 0x7777);
          let r = run ~env [ f [ 0x03; 0x00; 0x00; 0x00; 0x00; 0x00 ] ] in
          let s = if st >= 2 then 0x88 else 0x80 in
          eq_bytes (Printf.sprintf "state %d" st) [ s; 0x00; 0x00; 0x00; 0x00; 0x00 ] (miso 0 r);
          no_actions "rdboot" r;
          eq_int "hif_err" 0 (last r).hif_err)
        [ 0; 1; 2 ]);
  t "rdboot" "address does not wrap past 0xFFFF into the written range (RD-55)" (fun () ->
      let env = Env.create () in
      env.rec_state <- 3; env.chain_empty <- true; env.rec_wcnt <- 4; env.rec_mem <- (fun a -> 0x1000 + a);
      let r = run ~env [ f ([ 0x03; 0xFF; 0xFE; 0x00 ] @ List.init 10 (fun _ -> 0)) ] in
      eq_bytes "miso" ([ 0x88; 0xFC; 0x5A; 0x5A ] @ List.init 10 (fun _ -> 0)) (miso 0 r);
      let r = run ~env [ f ([ 0x03; 0x00; 0x02; 0x00 ] @ List.init 6 (fun _ -> 0)) ] in
      eq_bytes "A=2" [ 0x88; 0xFC; 0x5A; 0x5A; 0x10; 0x02; 0x10; 0x03; 0x00; 0x00 ] (miso 0 r))

(* S82 (design v1 §13 L735, owner 2026-12-11; isa A.6.14 L10555-10557, A.3.3 L10200-10201): RDBOOT is accepted
   only while REC_STAT.STATE = 3 and CHAIN_EMPTY = 1, both taken in the cycle byte 0 completes; otherwise ACK 00,
   00 to the end of the frame, no error bit (H3). Added by W7-R2M before the model change (test first). *)
let () =
  t "rdboot" "S82: refused in state 3 with CHAIN_EMPTY = 0: ACK 00, 00 to the end, no action, no register write" (fun () ->
      let env = Env.create () in
      env.rec_state <- 3; env.chain_empty <- false; env.rec_wcnt <- 3; env.rec_mem <- (fun _ -> 0x7777);
      let r = run ~env [ f [ 0x03; 0x00; 0x00; 0x00; 0x00; 0x00; 0x00; 0x00 ] ] in
      eq_bytes "miso" [ 0x88; 0x00; 0x00; 0x00; 0x00; 0x00; 0x00; 0x00 ] (miso 0 r);
      no_actions "rdboot" r;
      Array.iter
        (fun (o : outputs) ->
          eq_int "hif_err" 0 o.hif_err; eq_int "crc" 0xFFFF o.hif_crc;
          eq_int "cfg0" 0x0F14 o.rec_cfg0; eq_int "cfg1" 0 o.rec_cfg1)
        r.outs);
  t "rdboot" "S82 neighbours: state 3 with CHAIN_EMPTY = 1 accepted; states 0, 1, 2 refused also with CHAIN_EMPTY = 1" (fun () ->
      List.iter
        (fun (st, acc) ->
          let env = Env.create () in
          env.rec_state <- st; env.chain_empty <- true; env.rec_wcnt <- 2; env.rec_mem <- (fun a -> 0x4300 + a);
          let r = run ~env [ f [ 0x03; 0x00; 0x00; 0x00; 0x00; 0x00; 0x00; 0x00 ] ] in
          let s = if st >= 2 then 0x88 else 0x80 in
          eq_bytes (Printf.sprintf "state %d" st)
            (if acc then [ s; 0xFC; 0x5A; 0x5A; 0x43; 0x00; 0x43; 0x01 ] else [ s; 0x00; 0x00; 0x00; 0x00; 0x00; 0x00; 0x00 ])
            (miso 0 r);
          no_actions "rdboot" r;
          eq_int "hif_err" 0 (last r).hif_err)
        [ (3, true); (0, false); (1, false); (2, false) ]);
  t "rdboot" "S82: CHAIN_EMPTY taken when byte 0 completes (A.3.3): 1 from that cycle accepted, 1 one cycle later refused for the whole frame" (fun () ->
      let bytes = [ 0x03; 0x00; 0x00; 0x00; 0x00; 0x00 ] in
      let d = byte_end (fr 0 (run [ f bytes ])) 0 in
      let go k =
        let env = Env.create () in
        env.rec_state <- 3; env.rec_wcnt <- 1; env.rec_mem <- (fun _ -> 0xBEEF);
        env.pre <- (fun c e -> e.chain_empty <- c >= k);
        run ~env [ f bytes ]
      in
      eq_bytes "CHAIN_EMPTY 1 from the byte-0 cycle" [ 0x88; 0xFC; 0x5A; 0x5A; 0xBE; 0xEF ] (miso 0 (go d));
      let r = go (d + 1) in
      eq_bytes "CHAIN_EMPTY 1 one cycle later" [ 0x88; 0x00; 0x00; 0x00; 0x00; 0x00 ] (miso 0 r);
      no_actions "late" r;
      eq_int "hif_err" 0 (last r).hif_err)

(* ========================================================================================== *)
(* HIFCLR, RECCFG (A.6.9, A.6.10, A.10.3, RD-53)                                                *)

let refused_wprog_env () = let env = Env.create () in env.halted.(0) <- false; env

let () =
  t "hifclr" "A.14 #4 04 9F: FB, clears HIF_ERR and resets the CRC" (fun () ->
      let env = refused_wprog_env () in
      (* PROG_REF via refused WPROG core 0, then a CRC change via WPROG core 1, then HIFCLR *)
      let r = run ~env [ f [ 0x10; 0x00 ]; Drive.Idle 500; f [ 0x11; 0x00; 0x25; 0x00 ]; f [ 0x04; 0x9F ] ] in
      let fo = fr 2 r in
      let a = byte_end fo 1 in
      eq_bytes "miso" [ 0x90; 0xFB ] (miso 2 r);
      eq_int "hif_err before" 1 r.outs.(a).hif_err;
      req (r.outs.(a).hif_crc <> 0xFFFF) "crc unchanged before HIFCLR";
      eq_int "hif_err after" 0 r.outs.(a + 1).hif_err;
      eq_int "crc after" 0xFFFF r.outs.(a + 1).hif_crc);
  t "hifclr" "M[4:0] clears only the named bits; M[7] alone resets only the CRC" (fun () ->
      let env = Env.create () in
      env.halted.(0) <- false; env.rec_state <- 2;
      (* PROG_REF (bit 0), MARK_REF (bit 3), BOOT_REF (bit 4) *)
      let r = run ~env [ f [ 0x10; 0x00 ]; f [ 0x07; 0x00; 0x00 ]; f [ 0x08 ]; f [ 0x04; 0x08 ]; f [ 0x04; 0x80 ] ] in
      eq_int "after 3 refusals" 0x19 r.outs.(byte_end (fr 3 r) 1).hif_err;
      eq_int "after clear 0x08" 0x11 r.outs.(byte_end (fr 3 r) 1 + 1).hif_err;
      eq_int "after 0x80" 0x11 (last r).hif_err;
      eq_bytes "miso" [ 0x98; 0xFB ] (miso 4 r));
  t "hifclr" "illegal masks 0x00, 0x20, 0x40, 0x60: FF from byte 2, nothing cleared, no action" (fun () ->
      List.iter
        (fun m ->
          let env = refused_wprog_env () in
          let r = run ~env [ f [ 0x10; 0x00 ]; f [ 0x04; m; 0x00; 0x00 ] ] in
          eq_bytes (Printf.sprintf "M=%02X" m) [ 0x90; 0xFB; 0xFF; 0xFF ] (miso 1 r);
          eq_int "hif_err kept" 1 (last r).hif_err;
          req (locals r = []) "local action on illegal HIFCLR")
        [ 0x00; 0x20; 0x40; 0x60; 0x9F lor 0x20 ]);
  t "hifclr" "never refused: works while BUSY" (fun () ->
      let env = Env.create () in
      env.busy <- true;
      let r = run ~env [ f [ 0x04; 0x80 ] ] in
      eq_bytes "miso" [ 0xC0; 0xFB ] (miso 0 r);
      eq_acts "act" [ (byte_end (fr 0 r) 1, Local (Hifclr 0x80)) ] (actions r));
  t "reccfg" "legal write: FA 5A 5A 5A 5A, both registers at R1L's last bit" (fun () ->
      let r = run [ f [ 0x05; 0x0F; 0x15; 0x00; 0x21; 0x00 ] ] in
      eq_bytes "miso" [ 0x80; 0xFA; 0x5A; 0x5A; 0x5A; 0x5A ] (miso 0 r);
      eq_acts "act" [ (byte_end (fr 0 r) 4, Local (Reccfg (0x0F15, 0x0021))) ] (actions r);
      eq_int "cfg0" 0x0F15 (last r).rec_cfg0; eq_int "cfg1" 0x0021 (last r).rec_cfg1);
  t "reccfg" "illegal value at each byte position (RD-53): FF from the following byte, nothing written" (fun () ->
      List.iter
        (fun (name, bytes, exp) ->
          let r = run [ f bytes ] in
          eq_bytes name exp (miso 0 r);
          req (locals r = []) "%s: local action" name;
          eq_int (name ^ " cfg0") 0x0F14 (last r).rec_cfg0; eq_int (name ^ " cfg1") 0 (last r).rec_cfg1)
        [ ("R0[15:12]", [ 0x05; 0x1F; 0x14; 0x00; 0x00 ], [ 0x80; 0xFA; 0xFF; 0xFF; 0xFF ]);
          ("TRACE_W=3", [ 0x05; 0x0F; 0x16; 0x00; 0x00 ], [ 0x80; 0xFA; 0x5A; 0xFF; 0xFF ]);
          ("R1[15:9]", [ 0x05; 0x0F; 0x14; 0x02; 0x00 ], [ 0x80; 0xFA; 0x5A; 0x5A; 0xFF ]);
          ("PAIR_A=13", [ 0x05; 0x0F; 0x14; 0x00; 0x1B; 0x00 ], [ 0x80; 0xFA; 0x5A; 0x5A; 0x5A; 0xFF ]);
          ("PAIR_B=13", [ 0x05; 0x0F; 0x14; 0x01; 0xA1; 0x00 ], [ 0x80; 0xFA; 0x5A; 0x5A; 0x5A; 0xFF ]);
          ("PAIR_A=PAIR_B", [ 0x05; 0x0F; 0x14; 0x00; 0x67; 0x00 ], [ 0x80; 0xFA; 0x5A; 0x5A; 0x5A; 0xFF ]) ]);
  t "reccfg" "PAIR_EN = 0 makes any pair indices legal; PAIR_EN=1 A=12 B=0 legal" (fun () ->
      let r = run [ f [ 0x05; 0x00; 0x14; 0x01; 0xFE ]; f [ 0x05; 0x00; 0x14; 0x00; 0x19 ] ] in
      eq_bytes "1" [ 0x80; 0xFA; 0x5A; 0x5A; 0x5A ] (miso 0 r);
      eq_acts "acts" [ (byte_end (fr 0 r) 4, Local (Reccfg (0x0014, 0x01FE))); (byte_end (fr 1 r) 4, Local (Reccfg (0x0014, 0x0019))) ] (actions r));
  t "reccfg" "H2: an illegal R1 leaves REC_CFG0 unchanged in every cycle; partial header writes nothing" (fun () ->
      let r = run [ f [ 0x05; 0x00; 0x05; 0x00; 0x1B ]; f [ 0x05; 0x00; 0x05; 0x00 ] ~partial:[ false; false ] ] in
      eq_bytes "miso" [ 0x80; 0xFA; 0x5A; 0x5A; 0x5A ] (miso 0 r);
      Array.iter (fun (o : outputs) -> eq_int "cfg0" 0x0F14 o.rec_cfg0) r.outs;
      no_actions "reccfg" r);
  t "reccfg" "never refused: works while BUSY" (fun () ->
      let env = Env.create () in
      env.busy <- true;
      let r = run ~env [ f [ 0x05; 0x00; 0x05; 0x00; 0x00 ] ] in
      eq_bytes "miso" [ 0xC0; 0xFA; 0x5A; 0x5A; 0x5A ] (miso 0 r);
      eq_int "cfg0" 0x0005 (last r).rec_cfg0)

(* ========================================================================================== *)
(* ARM, MARK, RECCLOSE (A.6.11-A.6.13)                                                         *)

let arm_env ?(st = 3) ?(ce = true) () =
  let env = Env.create () in env.rec_state <- st; env.chain_empty <- ce; env

let () =
  t "arm" "accepted (state 3 or 2, chain empty, RAN=0, not BUSY): F9, 5A after, ARM at byte 0's last bit" (fun () ->
      List.iter
        (fun st ->
          let r = run ~env:(arm_env ~st ()) [ f [ 0x06; 0x00; 0x00 ] ] in
          eq_bytes "miso" [ 0x88; 0xF9; 0x5A ] (miso 0 r);
          eq_acts "act" [ (byte_end (fr 0 r) 0, Local Arm) ] (actions r);
          eq_int "hif_err" 0 (last r).hif_err)
        [ 3; 2 ]);
  t "arm" "refused: BUSY -> BUSY_REF; RAN, state 0/1, CHAIN_EMPTY=0 -> ARM_REF; 00 after" (fun () ->
      List.iter
        (fun (name, setup, s, bit) ->
          let env = arm_env () in
          setup env;
          let r = run ~env [ f [ 0x06; 0x00; 0x00 ] ] in
          eq_bytes name [ s; 0x00; 0x00 ] (miso 0 r);
          no_actions name r;
          eq_int (name ^ " bit at a") 0 r.outs.(byte_end (fr 0 r) 0).hif_err;
          eq_int (name ^ " bit at a+1") bit r.outs.(byte_end (fr 0 r) 0 + 1).hif_err)
        [ ("busy", (fun (e : Env.t) -> e.busy <- true), 0xC8, 0x02);
          ("ran1", (fun (e : Env.t) -> e.ran.(1) <- true), 0x88, 0x04);
          ("state0", (fun (e : Env.t) -> e.rec_state <- 0), 0x80, 0x04);
          ("state1", (fun (e : Env.t) -> e.rec_state <- 1), 0x80, 0x04);
          ("chain", (fun (e : Env.t) -> e.chain_empty <- false), 0x88, 0x04);
          ("busy+ran", (fun (e : Env.t) -> e.busy <- true; e.ran.(0) <- true), 0xC8, 0x02) ]);
  t "arm" "conditions taken at byte 0's last bit (the action point), BUSY at the CS_n fall" (fun () ->
      let lay = run [ f [ 0x06; 0x00 ] ] in
      let a = byte_end (fr 0 lay) 0 in
      let go pre = let env = arm_env () in env.pre <- pre; run ~env [ f [ 0x06; 0x00 ] ] in
      let r = go (fun c e -> e.ran.(2) <- c > a) in
      eq_acts "ran rises after a" [ (a, Local Arm) ] (actions r);
      let r = go (fun c e -> e.ran.(2) <- c >= a) in
      eq_acts "ran at a" [] (actions r); eq_int "ARM_REF" 4 (last r).hif_err;
      let r = go (fun c e -> e.chain_empty <- c >= a) in
      eq_acts "chain empty at a" [ (a, Local Arm) ] (actions r);
      let r = go (fun c e -> e.busy <- c < a) in
      eq_bytes "busy until a" [ 0xC8; 0x00 ] (miso 0 r);
      eq_int "BUSY_REF" 2 (last r).hif_err);
  t "mark" "accepted: F8 5A 5A, MARK(tag) at TL's last bit; works while BUSY" (fun () ->
      let r = run [ f [ 0x07; 0x12; 0x34; 0x00 ] ] in
      eq_bytes "miso" [ 0x80; 0xF8; 0x5A; 0x5A ] (miso 0 r);
      eq_acts "act" [ (byte_end (fr 0 r) 2, Local (Mark 0x1234)) ] (actions r);
      let env = Env.create () in
      env.busy <- true; env.rec_state <- 1;
      let r = run ~env [ f [ 0x07; 0xFF; 0x00 ] ] in
      eq_bytes "busy" [ 0xC0; 0xF8; 0x5A ] (miso 0 r);
      eq_acts "busy act" [ (byte_end (fr 0 r) 2, Local (Mark 0xFF00)) ] (actions r));
  t "mark" "refused at byte 0 (not recording): 00 00 00, MARK_REF at header completion" (fun () ->
      let env = Env.create () in
      env.rec_state <- 3;
      let r = run ~env [ f [ 0x07; 0x12; 0x34; 0x00 ] ] in
      eq_bytes "miso" [ 0x88; 0x00; 0x00; 0x00 ] (miso 0 r);
      no_actions "mark" r;
      let h = byte_end (fr 0 r) 2 in
      eq_int "at h" 0 r.outs.(h).hif_err; eq_int "at h+1" 0x08 r.outs.(h + 1).hif_err);
  t "mark" "refused at the action point after ACK F8 (RD-52): MISO F8 5A 5A, MARK_REF, no action" (fun () ->
      let lay = run [ f [ 0x07; 0x12; 0x34; 0x00 ] ] in
      let ap = byte_end (fr 0 lay) 2 in
      let env = Env.create () in
      env.pre <- (fun c e -> e.rec_state <- (if c >= ap - 30 then 2 else 0));
      let r = run ~env [ f [ 0x07; 0x12; 0x34; 0x00 ] ] in
      eq_bytes "miso" [ 0x80; 0xF8; 0x5A; 0x5A ] (miso 0 r);
      no_actions "mark" r;
      eq_int "MARK_REF" 0x08 r.outs.(ap + 1).hif_err;
      let env = Env.create () in
      env.pre <- (fun c e -> e.rec_state <- (if c >= ap + 1 then 2 else 0));
      eq_acts "state changes after ap" [ (ap, Local (Mark 0x1234)) ] (actions (run ~env [ f [ 0x07; 0x12; 0x34; 0x00 ] ])));
  t "mark" "partial header: no action and no MARK_REF" (fun () ->
      let env = Env.create () in
      env.rec_state <- 2;
      let r = run ~env [ f [ 0x07; 0x12 ] ~partial:[ true; true; true ]; f [ 0x01 ] ] in
      eq_bytes "miso" [ 0x88; 0x00 ] (miso 0 r);
      eq_int "hif_err" 0 (last r).hif_err; eq_bytes "next S" [ 0x88 ] (miso 1 r));
  t "recclose" "accepted in states 0 and 1 (also while BUSY): F7, 5A after, RECCLOSE at byte 0" (fun () ->
      List.iter
        (fun (st, busy) ->
          let env = Env.create () in
          env.rec_state <- st; env.busy <- busy;
          let r = run ~env [ f [ 0x08; 0x00; 0x00 ] ] in
          eq_bytes "miso" [ (if busy then 0xC0 else 0x80); 0xF7; 0x5A ] (miso 0 r);
          eq_acts "act" [ (byte_end (fr 0 r) 0, Local Recclose) ] (actions r))
        [ (0, false); (1, false); (0, true) ]);
  t "recclose" "refused in states 2 and 3: 00, BOOT_REF" (fun () ->
      List.iter
        (fun st ->
          let env = Env.create () in
          env.rec_state <- st;
          let r = run ~env [ f [ 0x08; 0x00 ] ] in
          eq_bytes "miso" [ 0x88; 0x00 ] (miso 0 r);
          no_actions "recclose" r;
          eq_int "BOOT_REF" 0x10 r.outs.(byte_end (fr 0 r) 0 + 1).hif_err)
        [ 2; 3 ])

(* ========================================================================================== *)
(* WPROG, WCFG, CTRL, WEVT, WREG (A.6.3-A.6.7)                                                  *)

let uart_loop = [ 0xC600; 0x4510; 0xC810; 0x8008; 0x4000; 0xC400; 0xC004; 0x4000; 0xC811; 0x4000 ]

let () =
  t "wprog" "A.14 #5: EE 5A.., OPs {core 1, pc 0x10/0x11}, CRC 0x90A8" (fun () ->
      let r = run [ f [ 0x11; 0x10; 0xC6; 0x00; 0x45; 0x10 ] ] in
      eq_bytes "miso" [ 0x80; 0xEE; 0x5A; 0x5A; 0x5A; 0x5A ] (miso 0 r);
      eq_ops "ops" [ (byte_end (fr 0 r) 3, op 0 0x110 0xC600); (byte_end (fr 0 r) 5, op 0 0x111 0x4510) ] (ops r);
      eq_int "crc" 0x90A8 (last r).hif_crc);
  t "wprog" "CRC vectors 0x7DD3 and the 10-word UART loop 0x2FC5 (A.10.2)" (fun () ->
      eq_int "v1" 0x7DD3 (last (run [ f [ 0x10; 0x00; 0x25; 0x00 ] ])).hif_crc;
      let r = run [ f ([ 0x10; 0x00 ] @ wb uart_loop) ] in
      eq_int "uart" 0x2FC5 (last r).hif_crc;
      eq_int "10 OPs" 10 (List.length (ops r)));
  t "wprog" "A.14 #11 P5: core not HALTED -> 00 00 00, PROG_REF, no OP, no CRC change" (fun () ->
      let env = Env.create () in
      env.halted.(0) <- false;
      let r = run ~env [ f [ 0x10; 0x00; 0x12; 0x34 ] ] in
      eq_bytes "miso" [ 0x80; 0x00; 0x00; 0x00 ] (miso 0 r);
      eq_ops "ops" [] (ops r);
      eq_int "PROG_REF" 0x01 (last r).hif_err; eq_int "crc" 0xFFFF (last r).hif_crc);
  t "wprog" "BUSY -> BUSY_REF (not PROG_REF), also when the core is not HALTED" (fun () ->
      List.iter
        (fun h ->
          let env = Env.create () in
          env.busy <- true; env.halted.(2) <- h;
          let r = run ~env [ f [ 0x12; 0x00; 0x12; 0x34 ] ] in
          eq_bytes "miso" [ 0xC0; 0x00; 0x00; 0x00 ] (miso 0 r);
          eq_ops "ops" [] (ops r); eq_int "BUSY_REF" 0x02 (last r).hif_err)
        [ true; false ]);
  t "wprog" "PCW=7: PC 0x80 illegal (EF FF FF, nothing); PCW=8: legal" (fun () ->
      let r = run ~build:{ b0 with pcw = 7 } [ f [ 0x10; 0x80; 0x12; 0x34 ] ] in
      eq_bytes "pcw7" [ 0x80; 0xEF; 0xFF; 0xFF ] (miso 0 r);
      no_actions "pcw7" r; eq_int "crc" 0xFFFF (last r).hif_crc;
      let r = run [ f [ 0x10; 0x80; 0x12; 0x34 ] ] in
      eq_ops "pcw8" [ (byte_end (fr 0 r) 3, op 0 0x080 0x1234) ] (ops r));
  t "wprog" "refused and illegal PC: 00 then FF, no error bit" (fun () ->
      let env = Env.create () in
      env.halted.(0) <- false;
      let r = run ~build:{ b0 with pcw = 7 } ~env [ f [ 0x10; 0x80; 0x12; 0x34 ] ] in
      eq_bytes "miso" [ 0x80; 0x00; 0xFF; 0xFF ] (miso 0 r);
      eq_int "hif_err" 0 (last r).hif_err);
  t "wprog" "address wraps mod PROG_DEPTH (PCW 7 and 8)" (fun () ->
      let r = run ~build:{ b0 with pcw = 7 } [ f [ 0x11; 0x7F; 0; 1; 0; 2 ] ] in
      eq_ops "pcw7" [ (byte_end (fr 0 r) 3, op 0 0x17F 0x0001); (byte_end (fr 0 r) 5, op 0 0x100 0x0002) ] (ops r);
      let r = run [ f [ 0x12; 0xFF; 0; 1; 0; 2 ] ] in
      eq_ops "pcw8" [ (byte_end (fr 0 r) 3, op 0 0x2FF 0x0001); (byte_end (fr 0 r) 5, op 0 0x200 0x0002) ] (ops r));
  t "wprog" "partial word at CS_n rise is discarded (no OP, no CRC update)" (fun () ->
      let r = run [ f [ 0x10; 0x00; 0x25; 0x00; 0x12 ] ~partial:[ true; true; false; true ] ] in
      eq_int "one OP" 1 (List.length (ops r)); eq_int "crc" 0x7DD3 (last r).hif_crc;
      let r = run [ f [ 0x10; 0x00; 0x25; 0x00; 0x12; 0x34 ] ~partial:[ true ] ] in
      eq_int "two OPs" 2 (List.length (ops r)));
  t "wprog" "HALTED taken when byte 0 completes; the decision holds for the frame" (fun () ->
      let bytes = [ 0x10; 0x00; 0x12; 0x34 ] in
      let a = byte_end (fr 0 (run [ f bytes ])) 0 in
      let go pre = let env = Env.create () in env.pre <- pre; env.fifo_model <- true; run ~env [ f bytes ] in
      let r = go (fun c e -> e.halted.(0) <- c >= a) in
      eq_int "halted at a" 1 (List.length (ops r));
      let r = go (fun c e -> e.halted.(0) <- c >= a + 1) in
      eq_int "halted from a+1" 0 (List.length (ops r)); eq_int "PROG_REF" 1 (last r).hif_err;
      let r = go (fun c e -> e.halted.(0) <- c < a - 40) in
      eq_int "unhalted before a" 0 (List.length (ops r)));
  t "wprog" "data words 0000, FFFF, 5A5A are data" (fun () ->
      let r = run [ f ([ 0x10; 0x05 ] @ wb [ 0x0000; 0xFFFF; 0x5A5A ]) ] in
      eq_bytes "miso" [ 0x80; 0xEF; 0x5A; 0x5A; 0x5A; 0x5A; 0x5A; 0x5A ] (miso 0 r);
      eq_ops "ops" [ (byte_end (fr 0 r) 3, op 0 0x005 0); (byte_end (fr 0 r) 5, op 0 0x006 0xFFFF); (byte_end (fr 0 r) 7, op 0 0x007 0x5A5A) ] (ops r));
  t "wcfg" "A.14 #8 23 05 00 00: DC 5A 5A, OP {chip, 0x05}" (fun () ->
      let r = run [ f [ 0x23; 0x05; 0x00; 0x00 ] ] in
      eq_bytes "miso" [ 0x80; 0xDC; 0x5A; 0x5A ] (miso 0 r);
      eq_ops "ops" [ (byte_end (fr 0 r) 3, op 1 0x305 0) ] (ops r));
  t "wcfg" "a > 0x3F illegal; a wraps mod 64; a running core is no refusal" (fun () ->
      let r = run [ f [ 0x20; 0x40; 0x12; 0x34 ] ] in
      eq_bytes "illegal" [ 0x80; 0xDF; 0xFF; 0xFF ] (miso 0 r); no_actions "illegal" r;
      let env = Env.create () in
      env.halted.(1) <- false;
      let r = run ~env [ f [ 0x21; 0x3F; 0; 1; 0; 2 ] ] in
      eq_ops "wrap" [ (byte_end (fr 0 r) 3, op 1 0x13F 1); (byte_end (fr 0 r) 5, op 1 0x100 2) ] (ops r));
  t "wcfg" "BUSY: 00, BUSY_REF at header completion" (fun () ->
      let env = Env.create () in
      env.busy <- true;
      let r = run ~env [ f [ 0x22; 0x01; 0x00; 0x01 ] ] in
      eq_bytes "miso" [ 0xC0; 0x00; 0x00; 0x00 ] (miso 0 r); no_actions "wcfg" r;
      let h = byte_end (fr 0 r) 1 in
      eq_int "h" 0 r.outs.(h).hif_err; eq_int "h+1" 2 r.outs.(h + 1).hif_err);
  t "ctrl" "every legal (u, SUB): ACK = NOT C, 5A, OP {unit, sub}" (fun () ->
      let pairs = List.concat_map (fun u -> List.init 6 (fun s -> (u, s + 1))) [ 0; 1; 2 ] @ [ (3, 1) ] in
      List.iter
        (fun (u, s) ->
          let c = 0x30 + u in
          let r = run [ f [ c; s; 0x00 ] ] in
          eq_bytes (Printf.sprintf "u%d s%d" u s) [ 0x80; 0xFF lxor c; 0x5A ] (miso 0 r);
          eq_ops "op" [ (byte_end (fr 0 r) 1, op 2 ((u lsl 8) lor s) 0) ] (ops r))
        pairs);
  t "ctrl" "A.14 #7 31 01 -> CE, #12 33 01 -> CC" (fun () ->
      eq_bytes "#7" [ 0x80; 0xCE ] (miso 0 (run [ f [ 0x31; 0x01 ] ]));
      eq_bytes "#12" [ 0x80; 0xCC ] (miso 0 (run [ f [ 0x33; 0x01 ] ])));
  t "ctrl" "illegal (u, SUB), including SUB[7:4] != 0 (RD-61): ACK then FF, nothing" (fun () ->
      List.iter
        (fun (c, s) ->
          let r = run [ f [ c; s; 0x00; 0x00 ] ] in
          eq_bytes (Printf.sprintf "%02X %02X" c s) [ 0x80; 0xFF lxor c; 0xFF; 0xFF ] (miso 0 r);
          no_actions "ctrl" r; eq_int "hif_err" 0 (last r).hif_err)
        [ (0x30, 0x00); (0x30, 0x07); (0x31, 0x11); (0x32, 0xFF); (0x33, 0x02); (0x33, 0x00); (0x33, 0x81); (0x30, 0x41) ]);
  t "ctrl" "BUSY: 00 [00], BUSY_REF; BUSY with illegal SUB: 00 FF, no bit" (fun () ->
      let env = Env.create () in
      env.busy <- true;
      let r = run ~env [ f [ 0x30; 0x01; 0x00 ]; f [ 0x30; 0x09; 0x00 ] ] in
      eq_bytes "legal" [ 0xC0; 0x00; 0x00 ] (miso 0 r);
      eq_bytes "illegal" [ 0xD0; 0x00; 0xFF ] (miso 1 r);
      no_actions "ctrl" r; eq_int "BUSY_REF only once" 2 (last r).hif_err);
  t "wevt" "40 SET CLR: BF 5A 5A, OP data {CLR, SET} at CLR's last bit" (fun () ->
      let r = run [ f [ 0x40; 0x05; 0xA0; 0x00 ]; f [ 0x40; 0x00; 0x01 ] ] in
      eq_bytes "miso" [ 0x80; 0xBF; 0x5A; 0x5A ] (miso 0 r);
      eq_ops "ops" [ (byte_end (fr 0 r) 2, op 5 0 0xA005); (byte_end (fr 1 r) 2, op 5 0 0x0100) ] (ops r));
  t "wevt" "SET = CLR = 0 illegal: BF 5A FF; BUSY refused" (fun () ->
      let r = run [ f [ 0x40; 0x00; 0x00; 0x00 ] ] in
      eq_bytes "illegal" [ 0x80; 0xBF; 0x5A; 0xFF ] (miso 0 r); no_actions "illegal" r;
      let env = Env.create () in
      env.busy <- true;
      let r = run ~env [ f [ 0x40; 0x01; 0x00; 0x00 ] ] in
      eq_bytes "busy" [ 0xC0; 0x00; 0x00; 0x00 ] (miso 0 r); no_actions "busy" r;
      eq_int "BUSY_REF at header" 2 r.outs.(byte_end (fr 0 r) 2 + 1).hif_err;
      eq_int "not before" 0 r.outs.(byte_end (fr 0 r) 2).hif_err);
  t "wreg" "5u IDX DH DL: ACK 5A 5A 5A, OP {unit, IDX} value at DL; IDX passed through" (fun () ->
      let r = run [ f [ 0x53; 0x00; 0x00; 0x01; 0x00 ]; f [ 0x50; 0xFF; 0xFF; 0xFF ] ] in
      eq_bytes "miso" [ 0x80; 0xAC; 0x5A; 0x5A; 0x5A ] (miso 0 r);
      eq_ops "ops" [ (byte_end (fr 0 r) 3, op 6 0x300 0x0001); (byte_end (fr 1 r) 3, op 6 0x0FF 0xFFFF) ] (ops r));
  t "wreg" "BUSY: refused, BUSY_REF when DL completes" (fun () ->
      let env = Env.create () in
      env.busy <- true;
      let r = run ~env [ f [ 0x51; 0x03; 0x00; 0x10 ] ] in
      eq_bytes "miso" [ 0xC0; 0x00; 0x00; 0x00 ] (miso 0 r); no_actions "wreg" r;
      let h = byte_end (fr 0 r) 3 in
      eq_int "h" 0 r.outs.(h).hif_err; eq_int "h+1" 2 r.outs.(h + 1).hif_err)

(* ========================================================================================== *)
(* XFER (A.6.8)                                                                                 *)

let () =
  t "xfer" "A.14 #9: 84 84, CNT 53, 3 pushes (t3 discarded), 5 pops, order push then pop+4" (fun () ->
      let env = Env.create () in
      env.rx.(1) <- [ 0xA001; 0xA002; 0xA003; 0xA004; 0xA005 ];
      env.tx.(0) <- [ 1; 2; 3; 4; 5 ];
      let ts = [ 0x1111; 0x2222; 0x3333; 0x4444; 0x0000 ] in
      let r = run ~env [ f ([ 0x84; 0x84 ] @ wb ts) ] in
      eq_bytes "miso" ([ 0x82; 0x53 ] @ wb [ 0xA001; 0xA002; 0xA003; 0xA004; 0xA005 ]) (miso 0 r);
      let fo = fr 0 r in
      let pop j = (byte_end fo (1 + (2 * j)) + 4, op 4 0x100 0) and push j w = (byte_end fo (3 + (2 * j)), op 3 0x000 w) in
      eq_ops "ops" [ pop 0; push 0 0x1111; pop 1; push 1 0x2222; pop 2; push 2 0x3333; pop 3; pop 4 ] (ops r);
      req (env.violations = []) "env violations: %s" (String.concat ", " env.violations));
  t "xfer" "illegal forms (bits[1:0] != 0, tt = rr = 3): FF from byte 1, nothing" (fun () ->
      List.iter
        (fun c ->
          let env = Env.create () in
          env.rx.(0) <- [ 1; 2 ];
          let r = run ~env [ f [ c; 0x11; 0; 1; 0; 2 ] ] in
          eq_bytes (Printf.sprintf "%02X" c) [ 0x81; 0xFF; 0xFF; 0xFF; 0xFF; 0xFF ] (miso 0 r);
          no_actions "xfer" r; eq_int "hif_err" 0 (last r).hif_err)
        [ 0x81; 0x82; 0x83; 0xBC; 0xBD; 0x87 ]);
  t "xfer" "tt = 3: tx_free 0, MOSI discarded; rr = 3: rx_avail 0, MISO words 0000" (fun () ->
      let env = Env.create () in
      env.rx.(0) <- [ 0x1234 ];
      let r = run ~env [ f [ 0xB0; 0xFF; 0xAB; 0xCD; 0x00; 0x00 ] ] in
      eq_bytes "tt=3" [ 0x81; 0x10; 0x12; 0x34; 0x00; 0x00 ] (miso 0 r);
      eq_ops "tt=3 ops" [ (byte_end (fr 0 r) 1 + 4, op 4 0x000 0) ] (ops r);
      let env = Env.create () in
      env.rx.(0) <- [ 0x1234 ];
      let r = run ~env [ f [ 0x8C; 0xFF; 0xAB; 0xCD; 0x00; 0x00 ] ] in
      eq_bytes "rr=3" [ 0x81; 0x08; 0x00; 0x00; 0x00; 0x00 ] (miso 0 r);
      eq_ops "rr=3 ops" [ (byte_end (fr 0 r) 3, op 3 0x000 0xABCD); (byte_end (fr 0 r) 5, op 3 0x000 0x0000) ] (ops r));
  t "xfer" "tt = rr (same core) moves both directions of that core" (fun () ->
      let env = Env.create () in
      env.rx.(1) <- [ 0x0102 ];
      let r = run ~env [ f [ 0x94; 0x11; 0xCA; 0xFE ] ] in
      eq_bytes "miso" [ 0x82; 0x18; 0x01; 0x02 ] (miso 0 r);
      eq_ops "ops" [ (byte_end (fr 0 r) 1 + 4, op 4 0x100 0); (byte_end (fr 0 r) 3, op 3 0x100 0xCAFE) ] (ops r));
  t "xfer" "BUSY: CNT 00, MISO 00, no transfer, BUSY_REF at header completion" (fun () ->
      let env = Env.create () in
      env.busy <- true; env.rx.(0) <- [ 0x1111 ];
      let r = run ~env [ f [ 0x80; 0x11; 0x22; 0x33 ] ] in
      eq_bytes "miso" [ 0xC1; 0x00; 0x00; 0x00 ] (miso 0 r);
      no_actions "xfer" r;
      let h = byte_end (fr 0 r) 1 in
      eq_int "h" 0 r.outs.(h).hif_err; eq_int "h+1" 2 r.outs.(h + 1).hif_err);
  t "xfer" "committed pop is issued although CS_n rose meanwhile; unlaunched words are not popped" (fun () ->
      let timing = { tm with high = 2; t_csh = 4 } in
      let env = Env.create () in
      env.rx.(0) <- [ 1; 2; 3; 4 ];
      let r = run ~timing ~env [ f [ 0xB0; 0x40 ]; f [ 0xB0; 0x40; 0x00; 0x00 ] ] in
      let p0 = byte_end (fr 0 r) 1 + 4 and p1 = byte_end (fr 1 r) 1 + 4 and p2 = byte_end (fr 1 r) 3 + 4 in
      req (p0 >= (fr 0 r).t_rise) "CS_n pad did not rise before the pop";
      eq_ops "ops" [ (p0, op 4 0 0); (p1, op 4 0 0); (p2, op 4 0 0) ] (ops r);
      eq_bytes "frame 2" [ 0x81; 0x30; 0x00; 0x02 ] (miso 1 r);
      let env = Env.create () in
      env.rx.(0) <- [ 1; 2 ];
      (* byte 0 complete, then only 7 of N's 8 bits (0x40 = 0100 0000) *)
      let r = run ~env [ f [ 0xB0 ] ~partial:[ false; true; false; false; false; false; false ] ] in
      eq_ops "N incomplete" [] (ops r));
  t "xfer" "word counter does not wrap (RD-62): 20 words, 8 pushes and 8 pops" (fun () ->
      let env = Env.create () in
      env.rx.(2) <- List.init 8 (fun i -> 0x100 + i);
      let ws = List.init 20 (fun i -> 0x200 + i) in
      let r = run ~env [ f ([ 0x98; 0xFF ] @ wb ws) ] in
      let o = ops r in
      eq_int "pushes" 8 (List.length (List.filter (fun (_, op) -> op.typ = 3) o));
      eq_int "pops" 8 (List.length (List.filter (fun (_, op) -> op.typ = 4) o));
      eq_bytes "miso" ([ 0x84; 0x88 ] @ wb (List.init 8 (fun i -> 0x100 + i)) @ List.init 24 (fun _ -> 0)) (miso 0 r));
  t "xfer" "FIFO_DEPTH 6: tx_free = 6 - count" (fun () ->
      let env = Env.create ~depth:6 () in
      env.tx.(1) <- [ 1; 2 ];
      let r = run ~build:{ b0 with fifo_depth = 6 } ~env [ f [ 0x9C; 0x0F ] ] in
      eq_bytes "miso" [ 0x80; 0x04 ] (miso 0 r));
  t "xfer" "MISO word j = RX head in the launch cycle of its first bit" (fun () ->
      let lay = run [ f [ 0xB0; 0x10; 0x00; 0x00 ] ] in
      let launch = byte_end (fr 0 lay) 1 in
      let go k = let env = Env.create () in env.fifo_model <- false;
        env.pre <- (fun c e -> e.rx.(0) <- [ (if c >= k then 0xBBBB else 0xAAAA) ]);
        miso 0 (run ~env [ f [ 0xB0; 0x10; 0x00; 0x00 ] ]) in
      eq_bytes "change at launch+1" [ 0x81; 0x10; 0xAA; 0xAA ] (go (launch + 1));
      eq_bytes "change at launch" [ 0x81; 0x10; 0xBB; 0xBB ] (go launch));
  t "xfer" "payload 0000 / FFFF / 5A5A are data; n = 0 transfers nothing but CNT still reports" (fun () ->
      let env = Env.create () in
      env.rx.(0) <- [ 0xFFFF; 0x0000; 0x5A5A ];
      let r = run ~env [ f ([ 0x80; 0x33 ] @ wb [ 0xFFFF; 0x5A5A; 0x0000 ]) ] in
      eq_bytes "miso" ([ 0x81; 0x38 ] @ wb [ 0xFFFF; 0x0000; 0x5A5A ]) (miso 0 r);
      eq_int "ops" 6 (List.length (ops r));
      req (List.map (fun (_, o) -> o.data) (List.filter (fun (_, o) -> o.typ = 3) (ops r)) = [ 0xFFFF; 0x5A5A; 0x0000 ]) "push data";
      let env = Env.create () in
      env.rx.(0) <- [ 1 ];
      let r = run ~env [ f [ 0x80; 0x00; 0x12; 0x34 ] ] in
      eq_bytes "n=0" [ 0x81; 0x18; 0x00; 0x00 ] (miso 0 r); no_actions "n=0" r)

(* ========================================================================================== *)
(* illegal commands (A.5, A.7, H2), H1, H3, BUSY                                                *)

let legal_c c =
  (c >= 0x01 && c <= 0x08) || (c >= 0x10 && c <= 0x12) || (c >= 0x20 && c <= 0x23)
  || (c >= 0x30 && c <= 0x33) || c = 0x40 || (c >= 0x50 && c <= 0x53)
  || (c land 0xC0 = 0x80 && c land 3 = 0 && c land 0x3C <> 0x3C)

let () =
  t "illegal" "all 256 command bytes: FF from byte 1 iff not in A.5; byte 1 of every legal C" (fun () ->
      for c = 0 to 255 do
        let r = run ~tail:12 [ f [ c; 0x01; 0x01; 0x01 ] ] in
        let m = miso 0 r in
        if legal_c c then begin
          let exp1 =
            if c land 0xC0 = 0x80 then (if c land 0x30 = 0x30 then 0x00 else 0x08)
            else if c = 0x03 || c = 0x06 then 0x00
            else 0xFF lxor c
          in
          eq_int (Printf.sprintf "C=%02X byte 1" c) exp1 (List.nth m 1)
        end
        else eq_bytes (Printf.sprintf "C=%02X" c) [ 0x80; 0xFF; 0xFF; 0xFF ] m
      done);
  t "illegal" "A.14 #10 13 00 -> FF; long illegal frames: all FF, no action, no register write" (fun () ->
      let env = Env.create () in
      env.halted.(0) <- false;
      let r = run ~env [ f [ 0x10; 0x00 ]; f [ 0x13; 0x00 ]; f (0x09 :: List.init 12 (fun i -> i * 17)); f [ 0x00; 0x00 ]; f [ 0xFF; 0xFF ] ] in
      eq_bytes "#10" [ 0x90; 0xFF ] (miso 1 r);
      eq_bytes "0x09" (0x90 :: List.init 12 (fun _ -> 0xFF)) (miso 2 r);
      eq_bytes "0x00" [ 0x90; 0xFF ] (miso 3 r); eq_bytes "0xFF" [ 0x90; 0xFF ] (miso 4 r);
      no_actions "illegal" r;
      let a = (fr 1 r).t_fall in
      for c = a to Array.length r.outs - 1 do
        eq_int "hif_err" 1 r.outs.(c).hif_err; eq_int "crc" 0xFFFF r.outs.(c).hif_crc;
        eq_int "cfg0" 0x0F14 r.outs.(c).rec_cfg0
      done);
  t "h1" "CS_n high resets the frame state: partial frames leave nothing behind" (fun () ->
      let r = run [ f [ 0x10; 0x00; 0x12 ] ~partial:[ true; false; true ]; f [ 0x01; 0x00 ]; f [ 0x11 ] ~partial:[ false; false ];
                    f [ 0x12; 0x20; 0xAB; 0xCD ] ] in
      eq_bytes "NOP" [ 0x80; 0xFE ] (miso 1 r);
      eq_bytes "WPROG" [ 0x80; 0xED; 0x5A; 0x5A ] (miso 3 r);
      eq_ops "ops" [ (byte_end (fr 3 r) 3, op 0 0x220 0xABCD) ] (ops r));
  t "h3" "read frames (NOP, READ, RDBOOT accepted and refused) write no register and act on nothing" (fun () ->
      let setup = [ f [ 0x10; 0x00 ]; f [ 0x11; 0x00; 0x12; 0x34 ]; f [ 0x05; 0x00; 0x05; 0x00; 0x21 ] ] in
      let reads = [ f [ 0x01; 0x00; 0x00 ]; f [ 0x02; 0x40; 0x00; 0x00; 0x00; 0x00; 0x00 ];
                    f [ 0x03; 0x00; 0x00; 0x00; 0x00; 0x00; 0x00; 0x00 ]; f [ 0x01 ] ] in
      List.iter
        (fun st ->
          let env = Env.create () in
          env.halted.(0) <- false; env.rec_state <- st; env.chain_empty <- (st = 3); env.rec_wcnt <- 2; env.rec_mem <- (fun a -> 0x4321 + a);
          let r0 = run ~env setup in
          let o0 = last r0 in
          req (o0.hif_err = 1 && o0.hif_crc <> 0xFFFF && o0.rec_cfg0 = 5 && o0.rec_cfg1 = 0x21) "setup did not change registers";
          let r = run ~env (setup @ reads) in
          eq_bytes "RDBOOT" (if st = 3 then [ 0x98; 0xFC; 0x5A; 0x5A; 0x43; 0x21; 0x43; 0x22 ] else [ 0x90; 0; 0; 0; 0; 0; 0; 0 ]) (miso 5 r);
          for c = (fr 3 r).t_fall to Array.length r.outs - 1 do
            let o = r.outs.(c) in
            req (o.op = None && o.local = None) "state %d: action at %d" st c;
            eq_int "hif_err" o0.hif_err o.hif_err; eq_int "crc" o0.hif_crc o.hif_crc;
            eq_int "cfg0" o0.rec_cfg0 o.rec_cfg0; eq_int "cfg1" o0.rec_cfg1 o.rec_cfg1
          done)
        [ 3; 0 ]);
  t "busy" "BUSY sampled at the CS_n fall only" (fun () ->
      let bytes = [ 0x22; 0x01; 0x00; 0x01 ] in
      let d0 = fall_det (fr 0 (run [ f bytes ])) in
      let go k = let env = Env.create () in env.pre <- (fun c e -> e.busy <- c < k); run ~env [ f bytes ] in
      let r = go (d0 + 1) in
      eq_bytes "busy at d0" [ 0xC0; 0x00; 0x00; 0x00 ] (miso 0 r); no_actions "busy at d0" r;
      eq_int "BUSY_REF" 2 (last r).hif_err;
      let r = go d0 in
      eq_bytes "busy ends at d0" [ 0x80; 0xDD; 0x5A; 0x5A ] (miso 0 r);
      eq_int "one OP" 1 (List.length (ops r)));
  t "busy" "while BUSY: OP-issuing commands and ARM refused with BUSY_REF; local and read commands not" (fun () ->
      let env = Env.create () in
      env.busy <- true; env.rec_state <- 0;
      let cmds = [ [ 0x10; 0x00 ]; [ 0x20; 0x00 ]; [ 0x30; 0x01 ]; [ 0x40; 0x01; 0x00 ]; [ 0x50; 0x00; 0x00; 0x00 ]; [ 0x80; 0x00 ]; [ 0x06 ] ] in
      let r = run ~env (List.map (fun b -> f (b @ [ 0x00 ])) cmds) in
      List.iteri (fun i _ -> eq_int (Printf.sprintf "ACK %d" i) 0x00 (List.nth (miso i r) 1)) cmds;
      no_actions "busy" r; eq_int "BUSY_REF" 2 (last r).hif_err;
      let r = run ~env [ f [ 0x04; 0x80 ]; f [ 0x05; 0x00; 0x14; 0x00; 0x00 ]; f [ 0x07; 0x00; 0x01 ]; f [ 0x08 ]; f [ 0x01; 0x00 ]; f [ 0x02; 0x00; 0x00 ] ] in
      eq_int "acts" 4 (List.length (actions r)); eq_int "no error" 0 (last r).hif_err)

(* ========================================================================================== *)
(* O7 self-test (isa §9.14 L8859-8885), P7 MISO clause (§3.13.2 L2285)                         *)

let p ?(sck = false) ?(cs_n = true) ?(mosi = false) () = { Spi_pins.sck; cs_n; mosi }
let rep n x = List.init n (fun _ -> x)

(* the host procedure of §9.14: returns pins and the cycles (relative to the Pins start) at which
   MISO is read *)
let o7_walk () =
  let pins = ref [] and reads = ref [] and n = ref 0 in
  let add k x = for _ = 1 to k do pins := x :: !pins; incr n done in
  add 8 (p ());
  add 8 (p ~sck:true ()); reads := (!n - 1) :: !reads;
  for _ = 1 to 31 do
    add 8 (p ~sck:true ~mosi:true ()); reads := (!n - 1) :: !reads;
    add 4 (p ~sck:true ())
  done;
  add 12 (p ());
  (List.rev !pins, List.rev !reads)

let () =
  t "o7" "identity walk returns the 32-bit design ID; MISO 0 after SCK falls; no action" (fun () ->
      let build = { b0 with design_id = 0xA5C3_1E96 } in
      let pins, reads = o7_walk () in
      let r = run ~build [ Drive.Pins pins ] in
      let base = 2 in
      let v = List.fold_left (fun acc rc -> (acc lsl 1) lor (if r.outs.(base + rc).miso then 1 else 0)) 0 reads in
      eq_int "ID" 0xA5C31E96 v;
      eq_bool "MISO 0 at the end" false (last r).miso;
      no_actions "o7" r);
  t "o7" "latency: MOSI rise at pad t gives the next ID bit at t+4, not before" (fun () ->
      let build = { b0 with design_id = 0x8000_0000 } in
      let pins = rep 8 (p ()) @ rep 10 (p ~sck:true ()) @ rep 10 (p ~sck:true ~mosi:true ()) @ rep 8 (p ()) in
      let r = run ~build [ Drive.Pins pins ] in
      let t0 = 2 + 8 and t1 = 2 + 18 in
      eq_bool "ST+2" false r.outs.(t0 + 2).miso;
      eq_bool "ST+4 = ID[31]" true r.outs.(t0 + 4).miso;
      eq_bool "rise+3 still ID[31]" true r.outs.(t1 + 3).miso;
      eq_bool "rise+4 = ID[30]" false r.outs.(t1 + 4).miso;
      let t2 = 2 + 28 in
      eq_bool "SCK low +3" false r.outs.(t2 + 3).miso);
  t "o7" "index wraps mod 32 and re-entry restarts at ID[31] (stable value)" (fun () ->
      let build = { b0 with design_id = 0x4000_0001 } in
      let walk k = List.concat (List.init k (fun _ -> rep 8 (p ~sck:true ~mosi:true ()) @ rep 4 (p ~sck:true ()))) in
      let pins = rep 8 (p ()) @ rep 8 (p ~sck:true ()) @ walk 33 @ rep 8 (p ~sck:true ())
                 @ rep 8 (p ()) @ rep 12 (p ~sck:true ()) @ rep 8 (p ()) in
      let r = run ~build [ Drive.Pins pins ] in
      let after33 = 2 + 8 + 8 + (33 * 12) + 7 in
      eq_bool "33 rises -> ID[30]" true r.outs.(after33).miso;
      let reentry = after33 + 1 + 8 + 11 in
      eq_bool "re-entry -> ID[31] = 0" false r.outs.(reentry).miso;
      eq_bool "ID[30] check value" true r.outs.(after33).miso);
  t "o7" "literal reading (questions Q4): the first ST cycle drives ID[31 - held IDX]" (fun () ->
      let build = { b0 with design_id = 0x0400_0000 } in    (* ID[26] = 1, ID[31] = 0 *)
      let walk k = List.concat (List.init k (fun _ -> rep 8 (p ~sck:true ~mosi:true ()) @ rep 4 (p ~sck:true ()))) in
      let pins = rep 8 (p ()) @ rep 8 (p ~sck:true ()) @ walk 5 @ rep 8 (p ()) @ rep 12 (p ~sck:true ()) @ rep 8 (p ()) in
      let r = run ~build [ Drive.Pins pins ] in
      let st2 = 2 + 8 + 8 + 60 + 8 in       (* second SCK rise at pad *)
      eq_bool "st2+3 = ID[26]" true r.outs.(st2 + 3).miso;
      eq_bool "st2+4 = ID[31]" false r.outs.(st2 + 4).miso);
  t "p7" "MISO = 0 whenever CS_n pad high and SCK pad low for >= 4 cycles (frames of every kind)" (fun () ->
      let env = Env.create () in
      env.rx.(0) <- [ 0xFFFF; 0xFFFF ]; env.rmap <- (fun _ -> 0xFFFF);
      let r = run ~env [ f [ 0x01 ]; f [ 0x02; 0x00; 0x00; 0x00 ] ~partial:[ true ]; f [ 0x80; 0x20; 0xFF ];
                         f [ 0xFF; 0xFF ]; f [ 0x01; 0x00 ] ] in
      eq_bytes "S" [ 0x81 ] (miso 0 r);
      for c = 3 to Array.length r.outs - 1 do
        let quiet = ref true in
        for k = c - 3 to c do let q = r.pins.(k) in if not q.cs_n || q.sck then quiet := false done;
        if !quiet then eq_bool (Printf.sprintf "miso c=%d" c) false r.outs.(c).miso
      done)

(* ========================================================================================== *)
(* Contract F (A.13.1 write log; tape §13.1)                                                    *)

let fl ?(partial_bits = 0) mosi miso = { Frames.mosi; miso; partial_bits }
let fe ?(basis = Frames.Logged) frame pos action = { Frames.frame; pos; action; basis }

let a14_log =
  [ fl [ 0x01 ] [ 0xC0 ]; fl [ 0x01; 0x00 ] [ 0x80; 0xFE ]; fl [ 0x02; 0x38; 0; 0; 0; 0; 0 ] [ 0x80; 0xFD ];
    fl [ 0x04; 0x9F ] [ 0x80; 0xFB ]; fl [ 0x11; 0x10; 0xC6; 0x00; 0x45; 0x10 ] [ 0x80; 0xEE ];
    fl [ 0x02; 0x41; 0; 0; 0 ] [ 0x80; 0xFD ]; fl [ 0x31; 0x01 ] [ 0x80; 0xCE ]; fl [ 0x23; 0x05; 0; 0 ] [ 0x80; 0xDC ];
    fl ([ 0x84; 0x84 ] @ wb [ 0x1111; 0x2222; 0x3333; 0x4444; 0x0000 ]) [ 0x82; 0x53 ];
    fl [ 0x13; 0x00 ] [ 0x82; 0xFF ]; fl [ 0x10; 0x00; 0x12; 0x34 ] [ 0x80; 0x00 ]; fl [ 0x33; 0x01 ] [ 0x80; 0xCC ] ]

let a14_expected =
  let pop p = fe 8 p (Op (op 4 0x100 0)) and push p w = fe 8 p (Op (op 3 0x000 w)) in
  [ fe 3 1 (Local (Hifclr 0x9F)); fe 4 3 (Op (op 0 0x110 0xC600)); fe 4 5 (Op (op 0 0x111 0x4510));
    fe 6 1 (Op (op 2 0x101 0)); fe 7 3 (Op (op 1 0x305 0));
    pop 1; push 3 0x1111; pop 3; push 5 0x2222; pop 5; push 7 0x3333; pop 7; pop 9;
    fe 11 1 (Op (op 2 0x301 0)) ]

let show_entries l = String.concat "; " (List.map Frames.string_of_entry l)
let eq_entries what exp (got : Frames.result) =
  if got.warnings <> [] then failf "%s: warnings %s" what (String.concat ", " (List.map snd got.warnings));
  if exp <> got.entries then failf "%s: expected {%s}, got {%s}" what (show_entries exp) (show_entries got.entries)

let () =
  t "contract-f" "A.14 frames as a write log -> the expected ordered OPs and local actions" (fun () ->
      eq_entries "a14" a14_expected (Frames.convert b0 a14_log));
  t "contract-f" "BUSY, refused and illegal frames yield nothing; HIFCLR/RECCFG while BUSY do" (fun () ->
      let log = [ fl [ 0x22; 0x01; 0x00; 0x01 ] [ 0xC0; 0x00 ]; fl [ 0x10; 0x00; 0x12; 0x34 ] [ 0x80; 0x00 ];
                  fl [ 0x40; 0x00; 0x00 ] [ 0x80; 0xBF ]; fl [ 0x80; 0x11; 0x00; 0x01 ] [ 0xC1; 0x00 ];
                  fl [ 0x04; 0x01 ] [ 0xC0; 0xFB ]; fl [ 0x05; 0x00; 0x05; 0x00; 0x00 ] [ 0xC0; 0xFA ];
                  fl [ 0x05; 0x00; 0x16; 0x00; 0x00 ] [ 0xC0; 0xFA ]; fl [ 0x30; 0x07 ] [ 0x80; 0xCF ] ] in
      eq_entries "f" [ fe 4 1 (Local (Hifclr 0x01)); fe 5 4 (Local (Reccfg (0x0005, 0))) ] (Frames.convert b0 log));
  t "contract-f" "partial final byte discarded (RD-57); a pop needs only its preceding byte" (fun () ->
      let log = [ fl ~partial_bits:5 [ 0x10; 0x00; 0x25; 0x00; 0x12 ] [ 0x80; 0xEF ];
                  fl ~partial_bits:3 ([ 0xB0; 0x33 ] @ [ 0x00; 0x00; 0x00 ]) [ 0x81; 0x30 ] ] in
      eq_entries "f" [ fe 0 3 (Op (op 0 0x000 0x2500)); fe 1 1 (Op (op 4 0 0)); fe 1 3 (Op (op 4 0 0)) ] (Frames.convert b0 log));
  t "contract-f" "MARK: F8 -> unconfirmed MARK, 00 -> none; ARM/RECCLOSE with and without byte 1" (fun () ->
      let log = [ fl [ 0x07; 0x12; 0x34 ] [ 0x80; 0xF8 ]; fl [ 0x07; 0x12; 0x34 ] [ 0x88; 0x00 ];
                  fl [ 0x06; 0x00 ] [ 0x88; 0xF9 ]; fl [ 0x06; 0x00 ] [ 0x88; 0x00 ];
                  fl [ 0x06 ] [ 0xC8 ]; fl [ 0x06 ] [ 0x80 ]; fl [ 0x06 ] [ 0x88 ];
                  fl [ 0x08 ] [ 0x88 ]; fl [ 0x08 ] [ 0x80 ]; fl [ 0x08; 0x00 ] [ 0x80; 0xF7 ] ] in
      eq_entries "f"
        [ fe ~basis:Frames.Unconfirmed 0 2 (Local (Mark 0x1234)); fe 2 0 (Local Arm);
          fe ~basis:Frames.Unknown 5 0 (Local Arm); fe ~basis:Frames.Unknown 6 0 (Local Arm);
          fe ~basis:Frames.Unknown 8 0 (Local Recclose); fe 9 0 (Local Recclose) ]
        (Frames.convert b0 log));
  t "contract-f" "XFER: eff counts from N and the logged CNT; words beyond them yield nothing" (fun () ->
      let log = [ fl ([ 0x98; 0x8F ] @ wb [ 1; 2; 3; 4 ]) [ 0x80; 0x52 ] ] in
      let pop p = fe 0 p (Op (op 4 0x200 0)) and push p w = fe 0 p (Op (op 3 0x100 w)) in
      eq_entries "f" [ pop 1; push 3 1; pop 3; push 5 2; pop 5; pop 7; pop 9 ] (Frames.convert b0 log));
  t "contract-f" "inconsistent logs give warnings" (fun () ->
      let r = Frames.convert b0 [ fl [ 0x10; 0x00; 0x12; 0x34 ] [ 0x80; 0x12 ]; fl [ 0x80; 0x11 ] [ 0x80; 0x99 ] ] in
      eq_int "warnings" 2 (List.length r.warnings))

(* ========================================================================================== *)
(* Contract F = Contract P projected to order; invariants (A.3.3, A.8 Totality rows 8-10)       *)

let rand_frame rs =
  let r n = Random.State.int rs n in
  let pick l = List.nth l (r (List.length l)) in
  let c =
    match r 22 with
    | 0 -> 0x01 | 1 -> 0x02 | 2 -> 0x03 | 3 -> 0x04 | 4 -> 0x05 | 5 | 6 -> 0x06 | 7 -> 0x07 | 8 -> 0x08
    | 9 | 10 -> 0x10 + r 3 | 11 -> 0x20 + r 4 | 12 | 13 -> 0x30 + r 4 | 14 -> 0x40 | 15 -> 0x50 + r 4
    | 16 | 17 | 18 -> 0x80 lor (r 4 lsl 4) lor (r 4 lsl 2) | 19 -> r 256 | 20 -> 0x80 lor r 64 | _ -> 0x31
  in
  let args =
    match c with
    | 0x04 -> [ pick [ 0x9F; 0x01; 0x80; 0x00; 0x20; 0x1F; r 256 ] ]
    | 0x05 -> pick [ [ 0x0F; 0x15; 0x00; 0x00 ]; [ 0x00; 0x05; 0x00; 0x21 ]; [ r 256; r 256; r 2; r 256 ]; [ 0x0F; 0x16; 0; 0 ] ]
    | 0x07 -> [ r 256; r 256 ]
    | 0x03 -> [ 0; r 4 ]
    | c when c >= 0x30 && c <= 0x33 -> [ pick [ 1; 2; 3; 4; 5; 6; 7; 0; 0x11; r 256 ] ]
    | 0x40 -> pick [ [ 0; 0 ]; [ r 256; r 256 ]; [ 0; 1 ] ]
    | c when c >= 0x50 && c <= 0x53 -> [ r 256; r 256; r 256 ]
    | c when c >= 0x20 && c <= 0x23 -> [ pick [ r 64; r 256; 0x3F ] ]
    | _ -> [ r 256 ]
  in
  let body = List.init (2 * r 7) (fun _ -> pick [ 0x00; 0xFF; 0x5A; r 256 ]) in
  let bytes = (c :: args) @ body in
  let n = List.length bytes in
  let bytes = if r 5 = 0 then List.filteri (fun i _ -> i < r (n + 1)) bytes else bytes in
  let partial = if r 4 = 0 then List.init (r 8) (fun _ -> r 2 = 1) else [] in
  Drive.frame bytes ~partial

let rand_env rs =
  let env = Env.create () in
  env.run_model <- true; env.rec_model <- true;
  let r n = Random.State.int rs n in
  env.rmap <- (fun ra -> (ra * 0x0101) land 0xFFFF);
  env.pre <- (fun c e ->
      e.busy <- c < 300;
      if r 150 = 0 then (let k = r 3 in if List.length e.rx.(k) < 8 then e.rx.(k) <- e.rx.(k) @ [ r 65536 ]);
      if r 150 = 0 then (let k = r 3 in match e.tx.(k) with _ :: t -> e.tx.(k) <- t | [] -> ());
      if r 400 = 0 then e.halted.(r 3) <- true;
      if r 300 = 0 then e.attn <- not e.attn;
      if r 500 = 0 then e.op_rej <- not e.op_rej;
      if r 200 = 0 then (match e.rec_state with 0 -> e.rec_state <- 2 | 1 -> e.rec_state <- 3 | _ -> ());
      if r 150 = 0 && e.rec_state >= 2 then e.chain_empty <- true;
      if r 600 = 0 then (e.rec_wcnt <- r 40; e.rec_mem <- (fun a -> (a * 7919) land 0xFFFF)));
  env

let random_run seed nframes =
  let rs = Random.State.make [| seed |] in
  let env = rand_env rs in
  let items = List.init nframes (fun i -> if i mod 17 = 0 then Drive.Idle (Random.State.int rs 300) else rand_frame rs) in
  (env, Drive.run b0 ~status:(Env.status env) ~on_cycle:(Env.on_cycle env) items)

let () =
  t "consistency" "random conforming runs: Contract F of the log = Contract P projected to order" (fun () ->
      List.iter
        (fun seed ->
          let env, r = random_run seed 400 in
          let fres = Frames.convert b0 (Drive.log_of r) in
          (match Consistency.check ~p_events:r.events ~f:fres with
           | Ok n -> req (n >= 100) "seed %d: only %d actions matched" seed n
           | Error e -> failf "seed %d: %s" seed e);
          req (env.violations = []) "seed %d: %s" seed (String.concat ", " env.violations))
        [ 1; 2; 3; 4; 5 ]);
  t "consistency" "A.14 frames through Contract P: projection equals the expected list, MISO as in A.14" (fun () ->
      let env = Env.create () in
      env.pre <- (fun c e -> e.busy <- c < 30; if c = 200 then e.halted.(0) <- false);
      env.rx.(1) <- [ 0xA001; 0xA002; 0xA003; 0xA004; 0xA005 ];   (* A.14 #9: rx_avail = 5 *)
      env.tx.(0) <- [ 1; 2; 3; 4; 5 ];
      let items = List.map (fun (l : Frames.frame_log) -> Drive.frame l.mosi) a14_log in
      let r = Drive.run b0 ~status:(Env.status env) ~on_cycle:(Env.on_cycle env) items in
      let proj = List.map (fun (p : Consistency.p_item) -> fe p.frame p.pos p.action) (Consistency.project r.events) in
      if proj <> a14_expected then failf "projection {%s}" (show_entries proj);
      eq_bytes "#9" ([ 0x82; 0x53 ] @ wb [ 0xA001; 0xA002; 0xA003; 0xA004; 0xA005 ]) (miso 8 r);
      (* S of #11: RX of core 1 emptied by the 5 pops of #9, HIF_ERR still 0 -> 0x80 *)
      eq_bytes "#11" [ 0x80; 0x00; 0x00; 0x00 ] (miso 10 r);
      match Consistency.check ~p_events:r.events ~f:(Frames.convert b0 (Drive.log_of r)) with
      | Ok n -> eq_int "matched" 14 n
      | Error e -> failwith e);
  t "consistency" "the check is red on mutated F results (drop, swap, alter, add, warning)" (fun () ->
      let _, r = random_run 7 200 in
      let fres = Frames.convert b0 (Drive.log_of r) in
      (match Consistency.check ~p_events:r.events ~f:fres with Ok n -> req (n > 20) "too few (%d)" n | Error e -> failwith e);
      let es = Array.of_list fres.entries in
      let n = Array.length es in
      let mutate name g =
        let l = g (Array.to_list es) in
        match Consistency.check ~p_events:r.events ~f:{ fres with entries = l } with
        | Ok _ -> failf "mutation %s not detected" name | Error _ -> ()
      in
      let k = ref (n / 2) in
      while !k + 1 < n && not (es.(!k).basis = Frames.Logged && es.(!k + 1).basis = Frames.Logged && es.(!k) <> es.(!k + 1)) do incr k done;
      let k = !k in
      req (k + 1 < n) "no Logged pair to mutate";
      mutate "drop" (List.filteri (fun i _ -> i <> k));
      mutate "swap" (List.mapi (fun i e -> if i = k then es.(k + 1) else if i = k + 1 then es.(k) else e));
      mutate "alter" (List.mapi (fun i (e : Frames.entry) ->
          if i = k then { e with action = (match e.action with Op o -> Op { o with data = o.data lxor 1 } | Local _ -> Op (op 7 0 0)) } else e));
      mutate "add" (fun l -> l @ [ fe 9999 0 (Local Arm) ]);
      mutate "pos" (List.mapi (fun i (e : Frames.entry) -> if i = k then { e with pos = e.pos + 2 } else e));
      match Consistency.check ~p_events:r.events ~f:{ fres with warnings = [ (0, "x") ] } with
      | Ok _ -> failwith "warning not detected" | Error _ -> ());
  t "invariants" "host actions: at most one per cycle, >= 4 cycles apart, <= 2 in any 64 cycles; OP fields in A.8 range" (fun () ->
      List.iter
        (fun seed ->
          let _, r = random_run seed 400 in
          let acts = actions r in
          req (List.length acts > 100) "seed %d: only %d actions" seed (List.length acts);
          let cyc = List.map fst acts in
          let rec pairs = function a :: (b :: _ as tl) -> (a, b) :: pairs tl | _ -> [] in
          List.iter (fun (a, b) -> req (b - a >= 4) "seed %d: actions at %d and %d" seed a b) (pairs cyc);
          let arr = Array.of_list cyc in
          Array.iteri (fun i c -> if i + 2 < Array.length arr then req (arr.(i + 2) - c >= 64) "seed %d: 3 actions within 64 cycles from %d" seed c) arr;
          List.iter
            (fun (c, a) ->
              match a with
              | Op o ->
                let core = o.addr lsr 8 in
                req (o.typ <= 6) "type 7 at %d" c;
                req (not ((o.typ = 0 || o.typ = 3 || o.typ = 4) && core = 3)) "core 3 at %d" c;
                req (not (o.typ = 2 && (o.data <> 0 || (o.addr lsr 4) land 0xF <> 0))) "ctrl fields at %d" c;
                req (not (o.typ = 1 && (o.addr lsr 6) land 3 <> 0)) "wcfg a at %d" c;
                req (not ((o.typ = 3 || o.typ = 4) && o.addr land 0xFF <> 0)) "fifo addr at %d" c;
                req (not (o.typ = 4 && o.data <> 0)) "pop data at %d" c;
                req (not (o.typ = 5 && (o.addr <> 0 || o.data = 0))) "wevt at %d" c
              | Local _ -> ())
            acts)
        [ 11; 12; 13 ])

(* ========================================================================================== *)

let () =
  let all = List.rev !tests in
  let groups = ref [] in
  let fails = ref 0 in
  List.iter
    (fun (g, name, fn) ->
      let ok, msg =
        try fn (); (true, "") with
        | Failure m -> (false, m)
        | e -> (false, "exception " ^ Printexc.to_string e)
      in
      if not ok then incr fails;
      Printf.printf "%s %s: %s%s\n%!" (if ok then "PASS" else "FAIL") g name (if ok then "" else "-- " ^ msg);
      let p, n = try List.assoc g !groups with Not_found -> (0, 0) in
      groups := (g, ((if ok then p + 1 else p), n + 1)) :: List.remove_assoc g !groups)
    all;
  List.iter (fun (g, (p, n)) -> Printf.printf "GROUP %s: pass=%d fail=%d\n" g p (n - p)) (List.rev !groups);
  let n = List.length all in
  let model_n = List.length (List.filter (fun (g, _, _) -> g <> "helper") all) in
  let model_p = List.fold_left (fun acc (g, (p, _)) -> if g = "helper" then acc else acc + p) 0 !groups in
  Printf.printf "SUMMARY hif_ref: pass=%d fail=%d total=%d (model tests: pass=%d of %d; helper tests: %d)\n"
    (n - !fails) !fails n model_p model_n (n - model_n);
  exit (if !fails = 0 then 0 else 1)
