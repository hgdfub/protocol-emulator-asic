(* Host-side SPI pin sequences that meet isa A.2.2 (mode 0, MSB first), and a checker of the A.2.2
   environment assumption on an arbitrary pad sequence.

   Pad-level convention (the harness's, brief 06 §2.3): pins.(c) is the level during cycle c, captured
   by synchronizer stage 1 at edge c+1. A "rising SCK edge at cycle e" means sck(e-1) = 0, sck(e) = 1;
   the edge lies at the start of cycle e. Durations are counted in whole cycles (T). *)

type pin = { sck : bool; cs_n : bool; mosi : bool }

let idle = { sck = false; cs_n = true; mosi = false }

(* d_spi: rising edge to rising edge; high: SCK high cycles (low = d_spi - high); t_css: CS_n fall
   to first rising SCK edge; t_csh: last rising SCK edge to CS_n rise; t_csw: CS_n high between
   frames. MOSI changes at each falling SCK edge (setup = d_spi - high, hold = high). *)
type timing = { d_spi : int; high : int; t_css : int; t_csh : int; t_csw : int }

let default_timing = { d_spi = 8; high = 4; t_css = 8; t_csh = 5; t_csw = 8 }

let validate t =
  let errs = ref [] in
  let req c msg = if not c then errs := msg :: !errs in
  req (t.d_spi >= 8) "SCK period >= 8 T";
  req (t.high >= 2) "SCK high >= 2 T";
  req (t.d_spi - t.high >= 2) "SCK low >= 2 T";
  req (t.d_spi - t.high >= 1) "MOSI setup >= 1 T";
  req (t.high >= 2) "MOSI hold >= 2 T";
  req (t.t_css >= 8) "t_CSS >= 8 T";
  req (t.t_csh >= 4) "t_CSH >= 4 T";
  req (t.t_csh > t.high) "SCK low at the CS_n rising edge";
  req (t.t_csw >= 8) "t_CSW >= 8 T";
  match !errs with [] -> Ok () | l -> Error (String.concat "; " (List.rev l))

(* MSB-first bits of bytes, then the given partial bits. *)
let bits_of ~bytes ~partial =
  List.concat_map (fun b -> List.init 8 (fun i -> (b lsr (7 - i)) land 1 = 1)) bytes @ partial

(* One frame, offset 0 = first cycle with CS_n low. Returns the pins (CS_n low throughout; the
   caller appends the CS_n-high gap) and the offsets of the rising SCK edges. *)
let frame_wave t (bits : bool list) =
  let bits = Array.of_list bits in
  let n = Array.length bits in
  let edge m = t.t_css + (m * t.d_spi) in
  let len = if n = 0 then t.t_css else edge (n - 1) + t.t_csh in
  let pins =
    Array.init len (fun o ->
        let sck = n > 0 && o >= t.t_css && (o - t.t_css) mod t.d_spi < t.high && (o - t.t_css) / t.d_spi < n in
        (* MOSI bit m is driven from the falling edge after edge m-1 (offset 0 for m = 0) until the
           falling edge after edge m; the last bit is held until CS_n rises. *)
        let m =
          if o < t.t_css + t.high then 0
          else min (n - 1) (((o - t.t_css - t.high) / t.d_spi) + 1)
        in
        let mosi = n > 0 && bits.(max 0 m) in
        { sck; cs_n = false; mosi })
  in
  (pins, Array.init n edge)

(* Checker of the A.2.2 minimums (the formal environment assumption, isa L10718-10719) on a pad
   sequence. Checked: SCK low whenever CS_n changes; inside frames SCK period >= 8, high and low
   >= 2, MOSI stable in the cycle before each rising SCK edge and the 2 cycles from it (setup 1 T,
   hold 2 T); t_CSS >= 8; t_CSH >= 4; CS_n high >= 8 between frames. SCK high while CS_n is high
   (O7 entry) is reported as a violation of mode-0 framing. *)
let check (p : pin array) =
  let n = Array.length p in
  let errs = ref [] in
  let err c msg = errs := Printf.sprintf "cycle %d: %s" c msg :: !errs in
  let last_rise = ref (-1) and last_fall_cs = ref (-1) and last_rise_cs = ref (-1) in
  let in_frame_rises = ref 0 in
  let sck_run_start = ref 0 in
  for c = 0 to n - 1 do
    let cur = p.(c) in
    if cur.cs_n && cur.sck then err c "SCK high while CS_n high";
    if c > 0 then begin
      let prev = p.(c - 1) in
      if prev.cs_n <> cur.cs_n && (prev.sck || cur.sck) then err c "CS_n changes while SCK high";
      if prev.cs_n && not cur.cs_n then begin
        (* CS_n fall *)
        if !last_rise_cs >= 0 && c - !last_rise_cs < 8 then err c "t_CSW < 8";
        last_fall_cs := c; in_frame_rises := 0
      end;
      if (not prev.cs_n) && cur.cs_n then begin
        if !in_frame_rises > 0 && c - !last_rise < 4 then err c "t_CSH < 4";
        last_rise_cs := c
      end;
      if prev.sck <> cur.sck then begin
        if (not cur.cs_n) && c - !sck_run_start < 2 && !sck_run_start > !last_fall_cs then
          err c "SCK level shorter than 2";
        sck_run_start := c
      end;
      if (not prev.sck) && cur.sck && not cur.cs_n then begin
        if !in_frame_rises = 0 && c - !last_fall_cs < 8 then err c "t_CSS < 8";
        if !in_frame_rises > 0 && c - !last_rise < 8 then err c "SCK period < 8";
        if prev.mosi <> cur.mosi then err c "MOSI setup < 1";
        if c + 1 < n && p.(c + 1).mosi <> cur.mosi then err c "MOSI hold < 2";
        last_rise := c; incr in_frame_rises
      end
    end
  done;
  match !errs with [] -> Ok () | l -> Error (String.concat "; " (List.rev l))
