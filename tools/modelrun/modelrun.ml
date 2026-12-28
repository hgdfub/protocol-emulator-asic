(* modelrun: drive the protoemu reference model (model/src) from a small text script and write a pad-level 1-bit
   scalar VCD, plus an optional export of the final state (W3-U step U1, docs/plans/2026-11-14-w3u-subplan.md).
   CLI: modelrun_cli.ml. Tests: test/test_modelrun.ml. Receipts: docs/plans/w3-modelrun-tdd/.

   SCRIPT FORMAT
   One directive per line; '#' starts a comment; blank lines are ignored; tokens are separated by blanks.
   Numbers are decimal or 0x-hexadecimal. A cycle is a value of the chip's cycle counter: cycle 0 is the first
   cycle after the reset cycle. Times are whole ns.

     period P                   clock period in ns: 20 (50 MHz, the default) or 25 (40 MHz); at most once
     run N                      required, exactly once: simulate cycles 0 .. N-1; the VCD ends at N*P ns
     load C CORE FILE [PC0]     one WPROG per word of FILE to core CORE at pc PC0, PC0+1, ... (default 0), in
                                cycles C, C+1, ...; FILE holds 16-bit hex words, one per line, as tools/asm
                                writes them ('#' comments, blank lines and a 0x prefix are allowed); a relative
                                FILE is taken from the script's directory
     op C wprog CORE PC WORD    one host OP (isa A.8; constructors as model/test/h.ml) in cycle C:
     op C wcfg UNIT ADDR DATA     UNIT 0-2 = core 0-2, 3 = chip
     op C wreg UNIT IDX DATA
     op C start CORE            also: stop, step, reset, mode_drive, mode_shadow (CTRL sub-codes 1-6)
     op C clear_latch
     op C push CORE WORD
     op C pop CORE
     op C wevt SET CLR          set and clear masks, 0-255 each
     op C raw TYPE ADDR DATA    any OP-bus value: type 0-7, addr 0-0x3FF, data 0-0xFFFF
     pad T NAME LEVEL           the pad NAME takes LEVEL (0 or 1) at time T ns, 0 <= T < N*P; NAME is one of
                                the 13 external inputs of isa 1.5: ui_in_0 .. ui_in_4, uio_in_0 .. uio_in_7
     od NAME [NAME ...]         (W3 WP8b step B3) the named uio pads are open-drain lines: a pull-up, the
                                external device and the chip's own pull-down form a wired-AND, and the level
                                the model sees is closed over the chip's drive (OPEN-DRAIN LOOP below). NAME is
                                one of uio_in_0 .. uio_in_7 (open-drain exists only on uio, isa 9.7); several
                                od lines add up; a pad named twice is an error. For an od pad the script's pad
                                events are the EXTERNAL level (the device; 1 = released, pull-up included).

   Rules; a violation is a Script_error naming the line, and nothing is run or written:
   - every run starts with a chip reset: one cycle with rst_sync asserted (cycle -1, as model/test/h.ml fresh),
     then the scrub in cycles 0 .. 255 (h.ml setup waits for cycle 256). OPs are allowed in cycles 256
     (Model.scrub_cycles) .. N-1. At most one OP per cycle (isa 1.5); a load uses one cycle per word.
   - the runner checks only that each value fits its OP-bus field. Whether the chip accepts the OP is the
     model's decision (isa A.8); a rejected OP (OP_REJ) is reported as a note, and so is every model warning.
   - at most one event per pad and time. Before its first event a pad is 0; an event at time 0 also gives the
     level the pad had before the run.

   TIME, EDGES AND V
   - edge c is at c*P ns, and cycle c lasts from edge c to edge c+1 (isa 1.8). The reset cycle (-1) is not in
     the VCD, which starts at edge 0.
   - at edge e the first synchronizer stage samples the pad level just before e*P, so an event at exactly e*P
     is sampled at edge e+1; for e <= 0 the sample is the level at time 0. V(c) is the level sampled at edge
     c-1 (isa 1.5 P3: "A pad level captured by the first stage at edge c-1 is V in cycle c"). A pad change at
     time T, inside cycle e = floor(T/P), is therefore sampled at edge e+1 and is V from cycle e+2: exactly
     2*P after an edge-aligned change, and more than P but less than 2*P after any other. A pulse that no edge
     samples never reaches V.
   - Model.step for cycle c gets V(c) and the OP of cycle c. Its outputs are the pad values of cycle c and
     change in the VCD at edge c.

   OPEN-DRAIN LOOP (od pads only; the definition and the time convention of tools/rs1/rs1sim.ml lines 13-21)
   - pull_j(k) = uio_oe[j] AND NOT uio_out[j] in the model's outputs of cycle k: the chip pulls pad j low on
     the pad from edge k to edge k+1 (an open-drain vpin, isa 9.6: uio_oe = eoe, uio_out = 0; a push-pull
     source driving 0 is a pull-down too).
   - padS_j(k), the pad level sampled at edge k+1, = (the external level just before (k+1)*P) AND NOT pull_j(k).
   - V_j(c) = padS_j(c-2) for c >= 2, and V_j(0) = V_j(1) = the external level at time 0 (the chip drives nothing
     in the reset cycle and the scrub). So a pull-down that is on the pad from edge k is V = 0 from cycle k+2,
     exactly 2 cycles later, whatever the external level; the external level reaches V as for any other pad.
   - The same as vcd1.judge_view's open-drain line (line = 0 if uio_oe and not uio_out, else uio_in) sampled
     just before edge c-1. Pads not named by od stay open loop: V = the script's level, whatever the chip drives.
   - The one difference from rs1sim: a source driving 1 push-pull (uio_oe = uio_out = 1) on an od pad does not
     pull it low, so the level is the external one (rs1sim, which closes every uio pad, takes uio_out = 1). It is
     a wired-AND contention (design v1 appendix B "开漏推高": a testbench asserts !(od && oe && out)); a note
     names the first cycle of every such stretch on every od pad. It cannot arise from an open-drain vpin.

   POP LOG: every POP OP that the chip accepts (isa A.8, 2.11: the RX FIFO of the core is not empty at the start
   of the cycle) is one entry (cycle, core, word): the cycle of the OP and the head word it takes. A POP that
   the boundary rejects (OP_REJ, empty FIFO) is a note and no entry. pop_log_text gives one line per entry,
   "CYCLE CORE 0xWORD" (decimal cycle and core, 4 hex digits), in cycle order; no entry gives an empty text.

   VCD (read by test/judges/vcd1.py parse_file): $timescale 1ns, one $scope, 49 scalar wires, values 0 and 1
   only, whole-ns times, one value per wire and time, all wires in the #0 $dumpvars, then changes only, and a
   last time stamp N*P. The wires, in this order:
     ui_in_0..4, uio_in_0..7                    the pad levels at exactly the script's times (test-bench
                                                stimulus; NOT the synchronized V)
     uo_out_0..6, uio_out_0..7, uio_oe_0..7     the model's outputs of cycle c, from edge c
     v_ui_in_0..4, v_uio_in_0..7                V(c), the value the model saw in cycle c, from edge c
   For an od pad, uio_in_j stays the external level (the script's events) and v_uio_in_j is the looped V. A
   script with od lines has one more header line, "$comment open-drain pads (wired-AND loop): NAME ... $end";
   a script without od lines gives the same bytes as before step B3.
   uo_out_7 is MISO, driven by host_if outside the boundary (isa 1.4, 2.17 P7). The model does not produce it,
   so the VCD has no uo_out_7 (vcd1.py PAD_NAMES has uo_out_0..6 too).
   The same script gives a byte-identical VCD: no date, no randomness, output order fixed by wire index.

   INVALID OUTPUTS: when the model marks a cycle's outputs invalid (valid = false after the host error of
   isa 6.2.3: "model-only run until the next chip reset"), or raises Not_modelled, the run stops with a
   Run_error naming the cycle. No VCD and no state file is written (the CLI exits 1).

   EXPORT: export_text gives Model.export of the final state, one "NAME VALUE" line per field: 0x-hex, X
   (undetermined) or NM (not modelled yet). *)
open Modelrun_model
module M = Model

exception Script_error of string
exception Run_error of string

type pad_event = { t_ns : int; pad : int; level : int }
type timed_op = { cycle : int; op : M.op; text : string }
(* od: the pad indices (5-12, uio_in_0..7) of the open-drain pads, ascending *)
type script = { period_ns : int; cycles : int; ops : timed_op list; pads : pad_event list; od : int list }
(* pops: the accepted POPs (cycle, core, word), in cycle order *)
type result = { vcd : string; final : M.t; notes : string list; pops : (int * int * int) list }

let default_period_ns = 20
let periods = [ 20; 25 ]
let sp = Printf.sprintf

(* the VCD wires: 0-12 the pads, 13-35 the outputs, 36-48 V *)
let pad_names = Array.append (Array.init 5 (sp "ui_in_%d")) (Array.init 8 (sp "uio_in_%d"))
let out_names = Array.concat [ Array.init 7 (sp "uo_out_%d"); Array.init 8 (sp "uio_out_%d"); Array.init 8 (sp "uio_oe_%d") ]
let v_names = Array.map (fun n -> "v_" ^ n) pad_names
let wire_names = Array.concat [ pad_names; out_names; v_names ]
let n_pads = Array.length pad_names
let w_out = n_pads
let w_v = n_pads + Array.length out_names

(* ---------------------------------------------------------------- the script *)

let serr line fmt = Printf.ksprintf (fun m -> raise (Script_error (sp "line %d: %s" line m))) fmt

let is_hex_digit c = (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F')

let strip_comment l = match String.index_opt l '#' with Some i -> String.sub l 0 i | None -> l

let tokens l =
  String.map (fun c -> if c = '\t' || c = '\r' then ' ' else c) l
  |> String.split_on_char ' ' |> List.filter (fun t -> t <> "")

let num line what s =
  let n = String.length s in
  let dec = n > 0 && String.for_all (fun c -> c >= '0' && c <= '9') s in
  let hex = n > 2 && (String.sub s 0 2 = "0x" || String.sub s 0 2 = "0X") && String.for_all is_hex_digit (String.sub s 2 (n - 2)) in
  match if dec || hex then int_of_string_opt s else None with
  | Some v -> v
  | None -> serr line "%s: %S is not a decimal or 0x number" what s

let field line what s lo hi =
  let v = num line what s in
  if v < lo || v > hi then serr line "%s %d is outside %d..%d" what v lo hi;
  v

let parse_op line kind args =
  let unit_ s = field line "unit" s 0 3 in
  let w16 what s = field line what s 0 0xFFFF in
  let ctrl sub = match args with
    | [ u ] -> { M.typ = 2; addr = (unit_ u lsl 8) lor sub; data = 0 }
    | _ -> serr line "op %s takes one CORE" kind
  in
  match kind, args with
  | "wprog", [ u; pc; w ] -> { M.typ = 0; addr = (unit_ u lsl 8) lor field line "pc" pc 0 255; data = w16 "word" w }
  | "wcfg", [ u; a; d ] -> { M.typ = 1; addr = (unit_ u lsl 8) lor field line "address" a 0 255; data = w16 "data" d }
  | "wreg", [ u; i; d ] -> { M.typ = 6; addr = (unit_ u lsl 8) lor field line "index" i 0 255; data = w16 "data" d }
  | "start", _ -> ctrl 1
  | "stop", _ -> ctrl 2
  | "step", _ -> ctrl 3
  | "reset", _ -> ctrl 4
  | "mode_drive", _ -> ctrl 5
  | "mode_shadow", _ -> ctrl 6
  | "clear_latch", [] -> { M.typ = 2; addr = (3 lsl 8) lor 1; data = 0 }
  | "push", [ u; w ] -> { M.typ = 3; addr = unit_ u lsl 8; data = w16 "word" w }
  | "pop", [ u ] -> { M.typ = 4; addr = unit_ u lsl 8; data = 0 }
  | "wevt", [ st; cl ] ->
    let st = field line "set mask" st 0 255 and cl = field line "clear mask" cl 0 255 in
    { M.typ = 5; addr = 0; data = (cl lsl 8) lor st }
  | "raw", [ t; a; d ] -> { M.typ = field line "type" t 0 7; addr = field line "addr" a 0 0x3FF; data = w16 "data" d }
  | _ -> serr line "unknown OP or wrong arguments: %s" (String.concat " " (kind :: args))

(* the 16-bit words of a program file *)
let read_words line path =
  let text = try In_channel.with_open_bin path In_channel.input_all with Sys_error m -> serr line "load: %s" m in
  List.concat
    (List.mapi
       (fun k l ->
          match tokens (strip_comment l) with
          | [] -> []
          | [ w ] ->
            let h = if String.length w > 2 && (String.sub w 0 2 = "0x" || String.sub w 0 2 = "0X") then String.sub w 2 (String.length w - 2) else w in
            if h = "" || String.length h > 4 || not (String.for_all is_hex_digit h) then
              serr line "load: %s line %d: %S is not a 16-bit hex word" path (k + 1) w;
            [ int_of_string ("0x" ^ h) ]
          | _ -> serr line "load: %s line %d: one 16-bit hex word per line" path (k + 1))
       (String.split_on_char '\n' text))

let parse ?(dir = ".") text =
  let period = ref None and run = ref None and ops = ref [] and pads = ref [] and od = ref [] in
  List.iteri
    (fun k raw ->
       let line = k + 1 in
       match tokens (strip_comment raw) with
       | [] -> ()
       | [ "period"; p ] ->
         if !period <> None then serr line "period given twice";
         let p = num line "period" p in
         if not (List.mem p periods) then serr line "period %d ns: only 20 (50 MHz) or 25 (40 MHz)" p;
         period := Some p
       | [ "run"; n ] ->
         if !run <> None then serr line "run given twice";
         let n = num line "run" n in
         if n < 1 then serr line "run needs at least 1 cycle";
         run := Some n
       | "load" :: c :: u :: file :: rest ->
         let c = num line "cycle" c and u = field line "unit" u 0 3 in
         let pc0 = match rest with [] -> 0 | [ p ] -> field line "pc" p 0 255 | _ -> serr line "load C CORE FILE [PC0]" in
         let path = if Filename.is_relative file then Filename.concat dir file else file in
         let ws = read_words line path in
         if ws = [] then serr line "load: %s has no words" file;
         if pc0 + List.length ws > M.prog_depth then
           serr line "load: %d words from pc %d pass the program depth %d" (List.length ws) pc0 M.prog_depth;
         List.iteri
           (fun i w ->
              let op = { M.typ = 0; addr = (u lsl 8) lor (pc0 + i); data = w } in
              ops := (line, { cycle = c + i; op; text = sp "wprog %d 0x%02X 0x%04X" u (pc0 + i) w }) :: !ops)
           ws
       | "op" :: c :: kind :: args ->
         let c = num line "cycle" c in
         let op = parse_op line kind args in
         ops := (line, { cycle = c; op; text = String.concat " " (kind :: args) }) :: !ops
       | [ "pad"; t; name; lv ] ->
         let t = num line "time" t in
         let pad =
           match List.find_opt (fun i -> pad_names.(i) = name) (List.init n_pads (fun i -> i)) with
           | Some i -> i
           | None -> serr line "pad %s is not one of the 13 external inputs (ui_in_0..4, uio_in_0..7)" name
         in
         let level = field line "level" lv 0 1 in
         pads := (line, { t_ns = t; pad; level }) :: !pads
       | [ "od" ] -> serr line "od needs at least one pad name (uio_in_0 .. uio_in_7)"
       | "od" :: names ->
         List.iter
           (fun name ->
              let pad =
                match List.find_opt (fun i -> pad_names.(i) = name) (List.init n_pads (fun i -> i)) with
                | Some i when i >= 5 -> i
                | Some _ -> serr line "od %s: open-drain exists only on the uio pads (isa 9.7); use uio_in_0 .. uio_in_7" name
                | None -> serr line "od %s is not one of the uio pads uio_in_0 .. uio_in_7" name
              in
              match List.assoc_opt pad !od with
              | Some l -> serr line "od: %s is named twice (also on line %d)" name l
              | None -> od := (pad, line) :: !od)
           names
       | _ -> serr line "cannot read %S" (String.trim (strip_comment raw)))
    (String.split_on_char '\n' text);
  let period_ns = Option.value !period ~default:default_period_ns in
  let cycles = match !run with Some n -> n | None -> raise (Script_error "the script has no 'run N' line") in
  let end_ns = cycles * period_ns in
  let ops = List.rev !ops and pads = List.rev !pads in
  let seen = Hashtbl.create 64 in
  List.iter
    (fun (line, o) ->
       if o.cycle < M.scrub_cycles then
         serr line "OP in cycle %d: the scrub runs in cycles 0..%d; host OPs start in cycle %d" o.cycle
           (M.scrub_cycles - 1) M.scrub_cycles;
       if o.cycle >= cycles then serr line "OP in cycle %d: the run ends after cycle %d" o.cycle (cycles - 1);
       match Hashtbl.find_opt seen o.cycle with
       | Some l -> serr line "two OPs in cycle %d (the other from line %d); at most one OP per cycle" o.cycle l
       | None -> Hashtbl.replace seen o.cycle line)
    ops;
  let seen = Hashtbl.create 64 in
  List.iter
    (fun (line, e) ->
       if e.t_ns >= end_ns then serr line "pad event at %d ns: the run ends at %d ns" e.t_ns end_ns;
       match Hashtbl.find_opt seen (e.pad, e.t_ns) with
       | Some l -> serr line "two events for %s at %d ns (the other from line %d)" pad_names.(e.pad) e.t_ns l
       | None -> Hashtbl.replace seen (e.pad, e.t_ns) line)
    pads;
  { period_ns; cycles;
    ops = List.stable_sort (fun a b -> compare a.cycle b.cycle) (List.map snd ops);
    pads = List.stable_sort (fun a b -> compare (a.t_ns, a.pad) (b.t_ns, b.pad)) (List.map snd pads);
    od = List.sort compare (List.map fst !od) }

let parse_file path =
  let text = try In_channel.with_open_bin path In_channel.input_all with Sys_error m -> raise (Script_error m) in
  parse ~dir:(Filename.dirname path) text

(* ---------------------------------------------------------------- the run *)

(* VCD identifier codes from '!' .. '~' (the scheme of model/src/vcd.ml and test/judges/vcd1.py) *)
let ident k =
  let rec go k acc =
    let acc = String.make 1 (Char.chr (33 + (k mod 94))) ^ acc in
    if k < 94 then acc else go ((k / 94) - 1) acc
  in
  go k ""

let edge_ns sc c = c * sc.period_ns

let run ?(on_cycle = fun _ _ (_ : M.outputs) -> ()) sc =
  let evs = Array.of_list sc.pads and ops = Array.of_list sc.ops in
  let nev = Array.length evs in
  let notes = ref [] in
  let note c fmt = Printf.ksprintf (fun m -> notes := sp "cycle %d: %s" c m :: !notes) fmt in
  let s = M.create () in
  ignore (M.step s ~rst:true ());  (* the reset cycle (-1); the cycle counter is 0 from edge 0 *)
  (* the first synchronizer stage: the level sampled at edge e is every event before e*P (for e <= 0, the
     events at time 0: the level held from before the run); V(c) = the sample of edge c-1 *)
  let sampled = Array.make n_pads 0 and se = ref 0 in
  let sample e =
    let limit = if e <= 0 then 1 else edge_ns sc e in
    while !se < nev && evs.(!se).t_ns < limit do
      sampled.(evs.(!se).pad) <- evs.(!se).level;
      incr se
    done;
    Array.fold_left (fun (acc, i) b -> (acc lor (b lsl i), i + 1)) (0, 0) sampled |> fst
  in
  (* the VCD body: one "#t" per time, changes in wire order *)
  let ids = Array.mapi (fun k _ -> ident k) wire_names in
  let buf = Buffer.create (1 lsl 16) in
  let last = Array.make (Array.length wire_names) 0 and now = ref 0 in
  let put t k v =
    if last.(k) <> v then begin
      if t <> !now then begin Buffer.add_string buf (sp "#%d\n" t); now := t end;
      Buffer.add_string buf (sp "%d%s\n" v ids.(k));
      last.(k) <- v
    end
  in
  let pe = ref 0 in
  let pads_until t =
    while !pe < nev && evs.(!pe).t_ns <= t do
      let e = evs.(!pe) in
      put e.t_ns e.pad e.level;
      incr pe
    done
  in
  let edge_values v uo uio oe =
    Array.init (Array.length wire_names) (fun k ->
        if k < w_out then last.(k)
        else if k < w_out + 7 then (uo lsr (k - w_out)) land 1
        else if k < w_out + 15 then (uio lsr (k - w_out - 7)) land 1
        else if k < w_v then (oe lsr (k - w_out - 15)) land 1
        else (v lsr (k - w_v)) land 1)
  in
  (* the open-drain loop: od_mask has bit j for an od pad uio_in_j; pull.(k land 3) holds pull(k), the od pads
     the chip pulls low in cycle k (all 0 before cycle 0); V(c) uses pull(c-2) *)
  let od_mask = List.fold_left (fun m p -> m lor (1 lsl (p - 5))) 0 sc.od in
  let pull = Array.make 4 0 and pp_prev = ref 0 in
  let pops = ref [] in
  let opi = ref 0 in
  for c = 0 to sc.cycles - 1 do
    let v_ext = sample (c - 1) in
    let v = v_ext land lnot (pull.((c - 2) land 3) lsl 5) in
    let op =
      if !opi < Array.length ops && ops.(!opi).cycle = c then begin incr opi; Some ops.(!opi - 1) end else None
    in
    (match op with
     | Some o when M.check_op s o.op = M.OReject -> note c "OP %s rejected by the boundary (OP_REJ, isa A.8)" o.text
     | _ -> ());
    (* an accepted POP takes the head of the core's RX FIFO as it is at the start of the cycle (isa 2.11) *)
    let popped =
      match op with
      | Some o when not s.M.scrub_active ->
        (match M.check_op s o.op with M.OPop k -> Some (c, k, List.hd s.M.cores.(k).M.rxf) | _ -> None)
      | _ -> None
    in
    let o =
      try M.step s ~v ?op:(Option.map (fun o -> o.op) op) ()
      with M.Not_modelled m -> raise (Run_error (sp "cycle %d: the model raised Not_modelled (%s); nothing written" c m))
    in
    if not o.M.valid then
      raise
        (Run_error
           (sp "cycle %d: model outputs invalid after a host error (%s); nothing written" c
              (Option.value s.M.stopped ~default:"no message")));
    Option.iter (fun p -> pops := p :: !pops) popped;
    List.iter (fun m -> note c "model: %s" m) o.M.warn;
    on_cycle c v o;
    let uo, uio, oe = (o.M.uo_out, o.M.uio_out, o.M.uio_oe) in
    pull.(c land 3) <- oe land lnot uio land od_mask;
    let pp = oe land uio land od_mask in
    List.iter
      (fun p ->
         let j = p - 5 in
         if (pp lsr j) land 1 = 1 && (!pp_prev lsr j) land 1 = 0 then
           note c "open-drain pad %s is driven 1 push-pull by the chip (uio_oe = uio_out = 1; wired-AND contention): the loop takes the external level"
             pad_names.(p))
      sc.od;
    pp_prev := pp;
    if c = 0 then begin
      (* events at time 0 are the pads' initial levels; every wire is in the $dumpvars *)
      while !pe < nev && evs.(!pe).t_ns = 0 do last.(evs.(!pe).pad) <- evs.(!pe).level; incr pe done;
      let vals = edge_values v uo uio oe in
      Buffer.add_string buf "#0\n$dumpvars\n";
      Array.iteri (fun k x -> Buffer.add_string buf (sp "%d%s\n" x ids.(k)); last.(k) <- x) vals;
      Buffer.add_string buf "$end\n"
    end
    else begin
      let t = edge_ns sc c in
      pads_until t;
      Array.iteri (fun k x -> if k >= w_out then put t k x) (edge_values v uo uio oe)
    end
  done;
  pads_until (edge_ns sc sc.cycles - 1);
  Buffer.add_string buf (sp "#%d\n" (edge_ns sc sc.cycles));
  let h = Buffer.create 4096 in
  Buffer.add_string h "$version protoemu tools/modelrun (W3-U U1) $end\n";
  Buffer.add_string h
    (sp "$comment period %d ns; edge c at c*%d ns; v_* = V(c), the pad level sampled at edge c-1 (isa 1.5 P3) $end\n"
       sc.period_ns sc.period_ns);
  if sc.od <> [] then
    Buffer.add_string h
      (sp "$comment open-drain pads (wired-AND loop): %s; their v_* = (the external level sampled at edge c-1) AND NOT (the chip's pull-down uio_oe AND NOT uio_out of cycle c-2); their uio_in_* = the external level $end\n"
         (String.concat " " (List.map (fun p -> pad_names.(p)) sc.od)));
  Buffer.add_string h "$timescale 1ns $end\n";
  Buffer.add_string h "$scope module protoemu $end\n";
  Array.iteri (fun k name -> Buffer.add_string h (sp "$var wire 1 %s %s $end\n" ids.(k) name)) wire_names;
  Buffer.add_string h "$upscope $end\n$enddefinitions $end\n";
  Buffer.add_buffer h buf;
  { vcd = Buffer.contents h; final = s; notes = List.rev !notes; pops = List.rev !pops }

(* ---------------------------------------------------------------- the POP log *)

let pop_log_text pops = String.concat "" (List.map (fun (c, k, w) -> sp "%d %d 0x%04X\n" c k w) pops)

(* ---------------------------------------------------------------- the final state *)

let export_text (s : M.t) =
  let b = Buffer.create 8192 in
  Buffer.add_string b (sp "# protoemu tools/modelrun: Model.export of the final state (cycle counter %d)\n" s.M.counter);
  List.iter
    (fun (name, f) ->
       Buffer.add_string b
         (match f with M.V x -> sp "%s 0x%X\n" name x | M.X -> sp "%s X\n" name | M.NM -> sp "%s NM\n" name))
    (M.export s);
  Buffer.contents b
