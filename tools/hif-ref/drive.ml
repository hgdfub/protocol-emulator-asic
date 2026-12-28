(* Test/consistency driver: turns a list of host items into A.2.2-conforming pad sequences, steps
   Contract P once per cycle, and samples MISO the way a mode-0 host does (at each rising SCK edge:
   the MISO level of the cycle in which the pad SCK is first high). *)

open Types

type item =
  | Frame of { bytes : int list; partial : bool list }  (* complete bytes, then partial bits *)
  | Idle of int                                         (* extra cycles, CS_n high, SCK low *)
  | Pins of Spi_pins.pin list                           (* raw pad levels (O7, negative tests) *)
  | Reset of int                                        (* cycles with rst_sync = 1, pads idle *)

let frame ?(partial = []) bytes = Frame { bytes; partial }

type frame_obs = {
  t_fall : int;            (* first cycle with pad CS_n low *)
  t_rise : int;            (* first cycle with pad CS_n high again *)
  edges : int array;       (* rising SCK edges (first cycle with pad SCK high) *)
  mosi_bytes : int list;
  partial_bits : int;
  miso_bits : bool array;  (* MISO sampled at each edge *)
  miso_bytes : int list;   (* complete sampled MISO bytes *)
}

type result = {
  outs : outputs array;
  pins : Spi_pins.pin array;
  rst : bool array;
  frames : frame_obs list;
  events : (int * Chip.event) list;   (* cycle, event; in order *)
  chip : Chip.t;
}

let bytes_of_bits (b : bool array) =
  let n = Array.length b / 8 in
  List.init n (fun k ->
      let v = ref 0 in
      for i = 0 to 7 do v := (!v lsl 1) lor (if b.((8 * k) + i) then 1 else 0) done;
      !v)

let run ?(timing = Spi_pins.default_timing) ?(reset_cycles = 2) ?(tail = 24) ?chip build
    ~(status : int -> status) ?(on_cycle = fun _ _ _ -> ()) (items : item list) =
  (match Spi_pins.validate timing with
   | Ok () -> () | Error e -> invalid_arg ("Drive.run: timing violates A.2.2: " ^ e));
  (* 1. build the pad sequence *)
  let pins = ref [] and rst = ref [] and len = ref 0 in
  let push ?(r = false) p = pins := p :: !pins; rst := r :: !rst; incr len in
  let frames = ref [] in
  for _ = 1 to reset_cycles do push ~r:true Spi_pins.idle done;
  List.iter
    (function
      | Reset n -> for _ = 1 to n do push ~r:true Spi_pins.idle done
      | Idle n -> for _ = 1 to n do push Spi_pins.idle done
      | Pins l -> List.iter (fun p -> push p) l
      | Frame { bytes; partial } ->
        for _ = 1 to timing.t_csw do push Spi_pins.idle done;
        let t_fall = !len in
        let w, edges = Spi_pins.frame_wave timing (Spi_pins.bits_of ~bytes ~partial) in
        Array.iter (fun p -> push p) w;
        let t_rise = !len in
        frames :=
          (t_fall, t_rise, Array.map (fun e -> e + t_fall) edges, bytes, List.length partial)
          :: !frames)
    items;
  for _ = 1 to tail do push Spi_pins.idle done;
  let pins = Array.of_list (List.rev !pins) and rst = Array.of_list (List.rev !rst) in
  (* 2. step the model *)
  let chip = match chip with Some c -> c | None -> Chip.create build in
  let events = ref [] in
  let outs =
    Array.init (Array.length pins) (fun c ->
        let p = pins.(c) in
        let o =
          Chip.step chip
            { rst_sync = rst.(c); pad_sck = p.sck; pad_cs_n = p.cs_n; pad_mosi = p.mosi;
              status = status c }
        in
        let evs = Chip.events chip in
        List.iter (fun e -> events := (c, e) :: !events) evs;
        on_cycle c o evs;
        o)
  in
  let frames =
    List.rev_map
      (fun (t_fall, t_rise, edges, bytes, pb) ->
        let miso_bits = Array.map (fun e -> outs.(e).miso) edges in
        { t_fall; t_rise; edges; mosi_bytes = bytes; partial_bits = pb; miso_bits;
          miso_bytes = bytes_of_bits miso_bits })
      !frames
  in
  { outs; pins; rst; frames; events = List.rev !events; chip }

(* The A.13.1 write log of the frames driven (Contract F input). *)
let log_of (r : result) : Frames.frame_log list =
  List.map
    (fun f ->
      { Frames.mosi = f.mosi_bytes;
        miso = List.filteri (fun i _ -> i < 2) f.miso_bytes;
        partial_bits = f.partial_bits })
    r.frames

let constant s = fun (_ : int) -> s
