(* tools/ditto/dq: queries on a replay (tape.md 13.5 "Outputs": the value of any named signal in any cycle, a VCD
   of any window, a text waveform). W11-DITTO-D1, author 2; contract of the outputs: dq_cli.ml.

   The machine is the Cyclesim of the replay boundary exactly as the R1 judge builds it (tools/ditto/rtl/rreplay.ml
   [create]: Protoemu_rtl.Boundary.circuit, SRAM stand-in, Config.trace_all, the same power-up fill), stepped exactly
   as tape.md 13.2 says (Rreplay.reset_and_release, then M(c) and OP(c) per tape cycle, Rreplay.apply). rreplay.ml
   keeps no handle for a combinational node, so [create] is repeated here with Cyclesim.lookup_node added; the
   stepping, Q and MISR are Rreplay's and Ditto.Q's own functions. Every query replays the whole tape and compares
   every checkpoint (the result line says how many match), so an answer is never given on an unchecked replay.

   "State of cycle c" = what the chip holds during tape cycle c: registers and memory words before the clock edge
   that ends c, combinational nodes and output ports as settled in c with M(c) and OP(c) applied (the port values
   are read with ~clock_edge:Before, tape.md 13.2). The RTL probe log of a recorded run shows the same values in sim
   cycle R + c.

   [stub] and [plant_after_edge] are the stated bad implementations of the red runs: the batch runner copies this
   file with "let stub = false" changed to "let stub = true" (every query answers UNIMPLEMENTED), or with
   "let plant_after_edge = false" changed to true (the state is read after the clock edge, so every register and
   node is reported one cycle early), into a throwaway stage; never committed that way. *)
module H = Hardcaml
module Cyclesim = H.Cyclesim
module Bits = H.Bits
module T = Ditto.Tape
module Q = Ditto.Q
module M = Modelrun_model.Model
module R = Ditto_rtl.Rreplay

let stub = false
let plant_after_edge = false
let sp = Printf.sprintf

exception Refused of string
exception Unimplemented

let refuse fmt = Printf.ksprintf (fun m -> raise (Refused m)) fmt

(* ---------------------------------------------------------------- values *)

let hex_digits = "0123456789ABCDEF"

let hex_of_bits (b : Bits.t) =
  let w = Bits.width b in
  let nd = (w + 3) / 4 in
  let buf = Bytes.make nd '0' in
  for d = 0 to nd - 1 do
    let lo = 4 * d in
    let hi = min (lo + 3) (w - 1) in
    Bytes.set buf (nd - 1 - d) hex_digits.[Bits.to_int (Bits.select b hi lo)]
  done;
  Bytes.to_string buf

(* the binary digits of a hex string, most significant first, exactly [width] of them *)
let bin_of_hex ~width h =
  let b = Buffer.create (4 * String.length h) in
  String.iter
    (fun ch ->
       let v = String.index hex_digits ch in
       for k = 3 downto 0 do Buffer.add_char b (if (v lsr k) land 1 = 1 then '1' else '0') done)
    h;
  let s = Buffer.contents b in
  String.sub s (String.length s - width) width

(* ---------------------------------------------------------------- the machine *)

type src = Reg of Cyclesim.Reg.t | Mem of Cyclesim.Memory.t | Node of Cyclesim.Node.t

type machine = {
  r : R.sim;                                    (* the view Rreplay's stepping functions take *)
  internal : (string list * src * int) list;    (* mangled names, handle, width; in Cyclesim's order *)
  ins : (string * int) list;                    (* input ports: name, width *)
  outs : (string * int) list;
  in_bits : string -> Bits.t;
  out_bits : string -> Bits.t;                  (* the port value of the cycle (~clock_edge:Before) *)
}

let create ?(seed = 1) ?(standin = "good") () : machine =
  let variant = try R.standin_variant standin with R.Refused m -> raise (Refused m) in
  let circuit = Protoemu_rtl.Boundary.circuit ~storage:(Protoemu_rtl.Sram.Impl.Standin variant) () in
  let sim = Cyclesim.create ~config:Cyclesim.Config.trace_all circuit in
  let internals = (Cyclesim.traced sim).Cyclesim.Traced.internal_signals in
  let classify (s : Cyclesim.Traced.internal_signal) =
    match Cyclesim.lookup_mem sim s with
    | Some m -> Some (Mem m)
    | None -> (
        match Cyclesim.lookup_reg sim s with
        | Some r -> Some (Reg r)
        | None -> ( match Cyclesim.lookup_node sim s with Some n -> Some (Node n) | None -> None))
  in
  let all =
    List.map
      (fun (s : Cyclesim.Traced.internal_signal) ->
         (s.Cyclesim.Traced.mangled_names, classify s, H.Signal.width s.Cyclesim.Traced.signal))
      internals
  in
  (* power-up, as Rreplay.create: every stand-in memory, then every stand-in dout register, from [seed] *)
  let rng = Random.State.make [| seed |] in
  List.iter
    (fun (ns, k, _) ->
       if List.exists (R.ends_with ~suffix:"_standin_mem") ns then
         match k with
         | Some (Mem m) ->
           for a = 0 to Cyclesim.Memory.memory_size m - 1 do
             Cyclesim.Memory.of_int m ~address:a (Random.State.int rng 0x10000)
           done
         | _ -> ())
    all;
  List.iter
    (fun (ns, k, _) ->
       if List.exists (R.ends_with ~suffix:"_standin_dout") ns then
         match k with Some (Reg r) -> Cyclesim.Reg.of_int r (Random.State.int rng 0x10000) | _ -> ())
    all;
  Cyclesim.cycle_after_clock_edge sim;
  let sigs =
    Array.of_list
      (List.map
         (fun (ns, k, w) -> (ns, (match k with Some (Mem m) -> R.KMem m | Some (Reg r) -> R.KReg r | _ -> R.KOther), w))
         all)
  in
  let out_names = List.map fst (Cyclesim.out_ports sim) in
  let set name v =
    let p = Cyclesim.in_port sim name in
    p := Bits.of_int ~width:(Bits.width !p) v
  in
  let out_bits name = !(Cyclesim.out_port ~clock_edge:H.Side.Before sim name) in
  let r =
    {
      R.sigs;
      out_names;
      out_width = (fun name -> Bits.width (out_bits name));
      set;
      out = (fun name -> Bits.to_int (out_bits name));
      pre = (fun () -> Cyclesim.cycle_check sim; Cyclesim.cycle_before_clock_edge sim);
      post = (fun () -> Cyclesim.cycle_at_clock_edge sim; Cyclesim.cycle_after_clock_edge sim);
      reset = (fun () -> Cyclesim.reset sim);
    }
  in
  {
    r;
    internal = List.filter_map (fun (ns, k, w) -> match k with Some h -> Some (ns, h, w) | None -> None) all;
    ins = List.map (fun (n, p) -> (n, Bits.width !p)) (Cyclesim.in_ports sim);
    outs = List.map (fun n -> (n, Bits.width (out_bits n))) out_names;
    in_bits = (fun name -> !(Cyclesim.in_port sim name));
    out_bits;
  }

let first_name ns = match ns with x :: _ -> x | [] -> "?"

(* "KIND NAME WIDTH" per signal; a memory also "size=N" *)
let signal_lines (m : machine) =
  List.map (fun (n, w) -> sp "in %s %d" n w) m.ins
  @ List.map (fun (n, w) -> sp "out %s %d" n w) m.outs
  @ List.map
      (fun (ns, h, w) ->
         let al = match ns with _ :: (_ :: _ as rest) -> " aliases=" ^ String.concat "," rest | _ -> "" in
         match h with
         | Reg _ -> sp "reg %s %d%s" (first_name ns) w al
         | Node _ -> sp "node %s %d%s" (first_name ns) w al
         | Mem mm -> sp "mem %s %d size=%d%s" (first_name ns) w (Cyclesim.Memory.memory_size mm) al)
      m.internal

(* a signal expression: NAME, NAME[i], NAME[hi:lo]; a memory word NAME@ADDR, also with a bit range *)
type reader = { rname : string; width : int; kind : string; get : unit -> Bits.t }

let int_arg what s = match int_of_string_opt s with Some x -> x | None -> refuse "%s: %S is not a number" what s

let reader (m : machine) (expr : string) : reader =
  let base, slice =
    match String.index_opt expr '[' with
    | None -> (expr, None)
    | Some i ->
      let n = String.length expr in
      if n < i + 3 || expr.[n - 1] <> ']' then refuse "signal %S: a bit range is written [i] or [hi:lo]" expr;
      let inner = String.sub expr (i + 1) (n - i - 2) in
      let sl =
        match String.split_on_char ':' inner with
        | [ a ] -> let a = int_arg expr a in (a, a)
        | [ a; b ] -> (int_arg expr a, int_arg expr b)
        | _ -> refuse "signal %S: a bit range is written [i] or [hi:lo]" expr
      in
      (String.sub expr 0 i, Some sl)
  in
  let base, addr =
    match String.index_opt base '@' with
    | None -> (base, None)
    | Some i -> (String.sub base 0 i, Some (int_arg expr (String.sub base (i + 1) (String.length base - i - 1))))
  in
  let full_w, kind, get =
    match List.assoc_opt base m.ins, List.assoc_opt base m.outs with
    | Some w, _ -> (w, "in", fun () -> m.in_bits base)
    | None, Some w -> (w, "out", fun () -> m.out_bits base)
    | None, None -> (
        match List.filter (fun (ns, _, _) -> List.mem base ns) m.internal with
        | [] -> refuse "no signal named %s (dq signals lists the names)" base
        | _ :: _ :: _ -> refuse "signal name %s is not unique" base
        | [ (_, h, w) ] -> (
            match h, addr with
            | Reg rg, None -> (w, "reg", fun () -> Bits.of_int ~width:w (Cyclesim.Reg.to_int rg))
            | Node nd, None -> (w, "node", fun () -> Bits.of_int ~width:w (Cyclesim.Node.to_int nd))
            | Mem mm, Some a ->
              if a < 0 || a >= Cyclesim.Memory.memory_size mm then
                refuse "memory %s has %d words; no word %d" base (Cyclesim.Memory.memory_size mm) a;
              (w, "mem", fun () -> Bits.of_int ~width:w (Cyclesim.Memory.to_int mm ~address:a))
            | Mem _, None -> refuse "%s is a memory: name a word as %s@ADDR" base base
            | _, Some _ -> refuse "%s is not a memory" base))
  in
  (match kind, addr with ("in" | "out"), Some _ -> refuse "%s is not a memory" base | _ -> ());
  match slice with
  | None -> { rname = expr; width = full_w; kind; get }
  | Some (hi, lo) ->
    if lo < 0 || hi < lo || hi >= full_w then refuse "signal %S: %s is %d bits wide" expr base full_w;
    { rname = expr; width = hi - lo + 1; kind; get = (fun () -> Bits.select (get ()) hi lo) }

(* ---------------------------------------------------------------- the tape *)

type input = {
  path : string;
  tape : T.tape;
  n : int;                       (* cycles [0, n) *)
  ms : int array;
  ops : M.op option array;
  edited : string;               (* "" or what was changed in the decoded input stream *)
}

let decode_file path : T.tape =
  let words =
    try Ditto.Trace.read_words path with
    | Ditto.Trace.Bad_file m -> refuse "%s: %s" path m
    | Sys_error m -> refuse "%s" m
  in
  match (try T.decode words with T.Bad (i, m) -> refuse "%s: decode: word %d: %s" path i m) with
  | [ t ] -> t
  | l -> refuse "%s holds %d tapes, not 1" path (List.length l)

(* the pin record of cycle [a] moved to cycle [b]: an edit of the decoded input stream, for a what-if question *)
let move_pin (t : T.tape) ~covered a b : T.tape =
  if a = 0 then refuse "--move-pin: the origin record of cycle 0 cannot be moved";
  let rec go prev = function
    | [] -> refuse "--move-pin: the tape has no pin record in cycle %d" a
    | (c, v) :: rest when c = a ->
      let next = match rest with (c2, _) :: _ -> c2 | [] -> covered in
      if b <= prev || b >= next then
        refuse "--move-pin: cycle %d is not strictly between the neighbouring pin records (cycles %d and %d)" b prev next;
      (b, v) :: rest
    | (c, v) :: rest -> (c, v) :: go c rest
  in
  { t with T.pins = go (-1) t.T.pins }

let load ?move ~registry_path path : input =
  let registry =
    try Ditto.Replay.read_registry registry_path with
    | Ditto.Replay.Refused m -> refuse "%s" m
    | Sys_error m -> refuse "%s" m
  in
  let t = decode_file path in
  if not (List.mem t.T.design_id registry) then
    refuse "design ID 0x%08X is not in the registry %s" t.T.design_id registry_path;
  if t.T.design_id <> R.compiled_id then
    refuse "design ID 0x%08X is not the ID compiled into this replay RTL (0x%08X)" t.T.design_id R.compiled_id;
  (match t.T.ending with
   | T.Closed _ -> ()
   | T.Overflow c -> refuse "the tape ends in OVERFLOW (cycle %d): queries are answered only on a tape closed by RECCLOSE" c
   | T.Truncated c -> refuse "the tape is truncated after cycle %d: queries are answered only on a tape closed by RECCLOSE" c);
  let n = Ditto.Replay.covered_of t in
  let t, edited =
    match move with None -> (t, "") | Some (a, b) -> (move_pin t ~covered:n a b, sp "move-pin:%d:%d" a b)
  in
  { path; tape = t; n; ms = T.m_per_cycle t n; ops = T.op_per_cycle t n; edited }

(* ---------------------------------------------------------------- the replay *)

type outcome = { cycles : int; cp_ok : int; cp_n : int; first : string }

(* tape.md 13.2 stepping over the whole tape; [on_cycle c] sees the state of cycle c; every checkpoint compared *)
let run (m : machine) (ti : input) ~(on_cycle : int -> unit) : outcome =
  let t = ti.tape in
  let sched = Hashtbl.create 64 in
  List.iter (fun (cp : T.cp) -> if not cp.T.forced then Hashtbl.replace sched cp.T.cyc cp) t.T.cps;
  let forced = List.find_opt (fun (cp : T.cp) -> cp.T.forced) t.T.cps in
  R.reset_and_release m.r;
  let misr = ref 0 and n_ok = ref 0 and first = ref "" and last_ok = ref "origin" in
  for c = 0 to ti.n - 1 do
    R.apply m.r ~rst_sync_n:true ~m:ti.ms.(c) ~op:ti.ops.(c);
    m.r.R.pre ();
    if not plant_after_edge then on_cycle c;
    misr := Q.misr_step !misr (R.q_now m.r);
    (match Hashtbl.find_opt sched c with
     | Some cp ->
       if cp.T.misr = !misr then begin incr n_ok; if !first = "" then last_ok := string_of_int c end
       else if !first = "" then first := sp "first=misr@%d(window:%s..%d)" c !last_ok c
     | None -> ());
    m.r.R.post ();
    if plant_after_edge then on_cycle c
  done;
  (match forced with
   | Some cp ->
     if cp.T.misr = !misr then incr n_ok
     else if !first = "" then first := sp "first=misr@%d(forced;window:%s..%d)" cp.T.cyc !last_ok cp.T.cyc
   | None -> ());
  { cycles = ti.n; cp_ok = !n_ok; cp_n = List.length t.T.cps; first = !first }

let verdict (o : outcome) = if o.cp_ok = o.cp_n && o.first = "" then "PASS" else "MISMATCH"

let result_line ~query (ti : input) (o : outcome) =
  sp "DQ RESULT %s tape=%s id=0x%08X cycles=%d checkpoints=%d/%d query=%s%s%s" (verdict o) ti.path ti.tape.T.design_id
    o.cycles o.cp_ok o.cp_n query
    (if ti.edited = "" then "" else " edited=" ^ ti.edited)
    (if o.first = "" then "" else " " ^ o.first)

let check_window (ti : input) a b =
  if a < 0 || b < a then refuse "window %d..%d: needs 0 <= from <= to" a b;
  if b >= ti.n then refuse "window %d..%d: the tape covers cycles 0..%d" a b (ti.n - 1)

(* ---------------------------------------------------------------- the firmware listing (pasm FILE.lst) *)

type lrow = { l_addr : int; l_word : int; l_loc : string; l_text : string }

let read_listing path : lrow list =
  let text = try In_channel.with_open_bin path In_channel.input_all with Sys_error m -> refuse "%s" m in
  List.filter_map
    (fun l ->
       if l = "" || l.[0] = ';' then None
       else
         let left, right =
           let rec find i = if i + 2 >= String.length l then None else if String.sub l i 3 = " | " then Some i else find (i + 1) in
           match find 0 with
           | Some i -> (String.sub l 0 i, String.sub l (i + 3) (String.length l - i - 3))
           | None -> refuse "%s: no ' | ' in the listing line %S" path l
         in
         match String.split_on_char ' ' left |> List.filter (( <> ) "") with
         | a :: w :: loc :: _ -> (
             match int_of_string_opt ("0x" ^ a), int_of_string_opt ("0x" ^ w) with
             | Some a, Some w -> Some { l_addr = a; l_word = w; l_loc = loc; l_text = String.trim right }
             | _ -> refuse "%s: cannot read the listing line %S" path l)
         | _ -> refuse "%s: cannot read the listing line %S" path l)
    (String.split_on_char '\n' text)

let lrow_text (r : lrow) = sp "%02X %04X %s | %s" r.l_addr r.l_word r.l_loc r.l_text

(* the program the tape wrote into a core (write-program OPs, tape.md 2.5 type 0, addr = core, pc) against the
   listing: (listing words found on the tape, listing words, program writes on the tape) *)
let program_check (t : T.tape) ~core (lst : lrow list) =
  let prog = Hashtbl.create 64 and writes = ref 0 in
  List.iter
    (fun (_, (o : M.op)) ->
       if o.M.typ = 0 && o.M.addr lsr 8 = core then begin incr writes; Hashtbl.replace prog (o.M.addr land 0xFF) o.M.data end)
    t.T.ops;
  let same = List.length (List.filter (fun r -> Hashtbl.find_opt prog r.l_addr = Some r.l_word) lst) in
  (same, List.length lst, !writes)

(* ---------------------------------------------------------------- queries; each returns the lines to print *)

let guard () = if stub then raise Unimplemented

let q_signals () =
  guard ();
  signal_lines (create ())

(* per-cycle table of a window; with a listing, the firmware line of core [core]'s PC as a last column *)
let table_rows (m : machine) (ti : input) ~a ~b ~(readers : reader list) ~(pc_text : (unit -> string) option) =
  let rows = ref [] in
  let o =
    run m ti ~on_cycle:(fun c ->
        if c >= a && c <= b then
          rows := (c, List.map (fun r -> hex_of_bits (r.get ())) readers, (match pc_text with Some f -> f () | None -> "")) :: !rows)
  in
  (List.rev !rows, o)

let firmware_column (m : machine) (ti : input) ~core listing =
  match listing with
  | None -> (None, [])
  | Some path ->
    let lst = read_listing path in
    let same, n, writes = program_check ti.tape ~core lst in
    if same <> n then
      refuse "the listing %s is not the program on the tape: %d of its %d words were written to core %d" path same n core;
    let pc = reader m (sp "core%d_pc" core) in
    let f () =
      let v = Bits.to_int (pc.get ()) in
      match List.find_opt (fun r -> r.l_addr = v) lst with Some r -> lrow_text r | None -> sp "%02X (not in the listing)" v
    in
    (Some f, [ sp "# dq listing: program on the tape = listing %s in %d/%d words (core %d; %d program writes on the tape)" path same n core writes ])

let q_table ?move ?listing ?(core = 0) ~registry_path ~tape_path ~a ~b ~(signals : string list) () =
  guard ();
  let ti = load ?move ~registry_path tape_path in
  check_window ti a b;
  let m = create () in
  let readers = List.map (reader m) signals in
  let pc_text, lhead = firmware_column m ti ~core listing in
  let rows, o = table_rows m ti ~a ~b ~readers ~pc_text in
  let head =
    sp "cycle %s%s" (String.concat " " (List.map (fun r -> sp "%s:%d" r.rname r.width) readers))
      (if pc_text = None then "" else sp " | core%d firmware: addr word source:line | source text" core)
  in
  ( [ sp "# dq table: tape=%s cycles %d..%d; values in hex (name:width); the state of each tape cycle before its clock edge" tape_path a b ]
    @ (if ti.edited = "" then [] else [ sp "# dq EDITED INPUT (%s): this is not the recorded tape" ti.edited ])
    @ lhead @ [ head ]
    @ List.map (fun (c, vs, tx) -> sp "%d %s%s" c (String.concat " " vs) (if pc_text = None then "" else " | " ^ tx)) rows
    @ [ result_line ~query:"table" ti o ],
    verdict o )

let q_state ?move ?grep ~registry_path ~tape_path ~at () =
  guard ();
  let ti = load ?move ~registry_path tape_path in
  check_window ti at at;
  let m = create () in
  let keep name = match grep with None -> true | Some g ->
    let n = String.length name and k = String.length g in
    let rec has i = i + k <= n && (String.sub name i k = g || has (i + 1)) in
    has 0
  in
  let lines = ref [] in
  let add kind name w v = if keep name then lines := sp "%s %s %d %s" kind name w v :: !lines in
  let o =
    run m ti ~on_cycle:(fun c ->
        if c = at then begin
          List.iter (fun (n, w) -> add "in" n w (hex_of_bits (m.in_bits n))) m.ins;
          List.iter (fun (n, w) -> add "out" n w (hex_of_bits (m.out_bits n))) m.outs;
          List.iter
            (fun (ns, h, w) ->
               let nm = first_name ns in
               match h with
               | Reg rg -> add "reg" nm w (hex_of_bits (Bits.of_int ~width:w (Cyclesim.Reg.to_int rg)))
               | Node nd -> add "node" nm w (hex_of_bits (Bits.of_int ~width:w (Cyclesim.Node.to_int nd)))
               | Mem mm ->
                 for ad = 0 to Cyclesim.Memory.memory_size mm - 1 do
                   add "mem" (sp "%s@%d" nm ad) w (hex_of_bits (Bits.of_int ~width:w (Cyclesim.Memory.to_int mm ~address:ad)))
                 done)
            m.internal
        end)
  in
  ( [ sp "# dq state: tape=%s cycle %d: KIND NAME WIDTH VALUE(hex); the state of that tape cycle before its clock edge" tape_path at ]
    @ (if ti.edited = "" then [] else [ sp "# dq EDITED INPUT (%s): this is not the recorded tape" ti.edited ])
    @ List.rev !lines
    @ [ result_line ~query:"state" ti o ],
    verdict o )

let q_lastchange ?move ~registry_path ~tape_path ~signal ~before () =
  guard ();
  let ti = load ?move ~registry_path tape_path in
  if before < 1 || before > ti.n then refuse "--before %d: needs 1 <= cycle <= %d" before ti.n;
  let m = create () in
  let r = reader m signal in
  let prev = ref "" and last = ref None and first_v = ref "" in
  let o =
    run m ti ~on_cycle:(fun c ->
        if c < before then begin
          let v = hex_of_bits (r.get ()) in
          if c = 0 then first_v := v else if v <> !prev then last := Some (c, !prev, v);
          prev := v
        end)
  in
  let l =
    match !last with
    | Some (c, old, nw) -> sp "lastchange %s before %d: cycle %d %s -> %s" signal before c old nw
    | None -> sp "lastchange %s before %d: none (value %s since cycle 0)" signal before !first_v
  in
  ( (if ti.edited = "" then [] else [ sp "# dq EDITED INPUT (%s): this is not the recorded tape" ti.edited ])
    @ [ l; result_line ~query:"lastchange" ti o ],
    verdict o )

let vcd_name s = String.map (fun c -> if c = '[' || c = ']' || c = ':' || c = '@' then '_' else c) s

let q_vcd ?move ~registry_path ~tape_path ~a ~b ~(signals : string list) ~out ~period_ns () =
  guard ();
  let ti = load ?move ~registry_path tape_path in
  check_window ti a b;
  let m = create () in
  let readers = List.map (reader m) signals in
  let rows, o = table_rows m ti ~a ~b ~readers ~pc_text:None in
  let buf = Buffer.create 65536 in
  Buffer.add_string buf
    (sp "$comment protoemu tools/ditto/dq: replay of %s%s, tape cycles %d..%d; time = tape cycle x %d ns $end\n" tape_path
       (if ti.edited = "" then "" else sp " (EDITED INPUT %s)" ti.edited) a b period_ns);
  Buffer.add_string buf "$timescale 1ns $end\n$scope module boundary $end\n";
  List.iteri (fun k r -> Buffer.add_string buf (sp "$var wire %d s%d %s $end\n" r.width k (vcd_name r.rname))) readers;
  Buffer.add_string buf "$upscope $end\n$enddefinitions $end\n";
  let last = ref [] in
  List.iter
    (fun (c, vs, _) ->
       Buffer.add_string buf (sp "#%d\n" (c * period_ns));
       List.iteri
         (fun k v ->
            let r = List.nth readers k in
            let changed = match List.nth_opt !last k with Some p -> p <> v | None -> true in
            if changed then
              if r.width = 1 then Buffer.add_string buf (sp "%ss%d\n" (bin_of_hex ~width:1 v) k)
              else Buffer.add_string buf (sp "b%s s%d\n" (bin_of_hex ~width:r.width v) k))
         vs;
       last := vs)
    rows;
  Buffer.add_string buf (sp "#%d\n" ((b + 1) * period_ns));
  (try Out_channel.with_open_bin out (fun oc -> Buffer.output_buffer oc buf) with Sys_error e -> refuse "%s" e);
  ( [ sp "# dq vcd: wrote %s: %d signals, tape cycles %d..%d, %d ns per cycle" out (List.length readers) a b period_ns;
      result_line ~query:"vcd" ti o ],
    verdict o )

(* the text waveform: [cell] characters per cycle. 1 bit: _ low, - high, / and \ in the first character of the cycle
   in which the value changed. Wider: |HEX where the value changes (and in the first cycle), blank while it holds; a
   value that does not fit before the next change ends in + *)
let wave_lines ~a ~b ~cell (readers : reader list) (rows : (int * string list * string) list) =
  let n = b - a + 1 in
  let lw = List.fold_left (fun acc r -> max acc (String.length r.rname)) 5 readers + 2 in
  let pad s = s ^ String.make (max 0 (lw - String.length s)) ' ' in
  let ruler = Bytes.make (n * cell) ' ' in
  let next_free = ref 0 in
  for j = 0 to n - 1 do
    let c = a + j in
    let s = string_of_int c in
    let pos = j * cell in
    if (j = 0 || c mod 5 = 0) && pos >= !next_free && pos + String.length s <= n * cell then begin
      Bytes.blit_string s 0 ruler pos (String.length s);
      next_free := pos + String.length s + 1
    end
  done;
  let col k = List.map (fun (_, vs, _) -> List.nth vs k) rows in
  let row k (r : reader) =
    let vs = Array.of_list (col k) in
    let body = Bytes.make (n * cell) ' ' in
    if r.width = 1 then
      Array.iteri
        (fun j v ->
           let hi = v = "1" in
           let lvl = if hi then '-' else '_' in
           Bytes.fill body (j * cell) cell lvl;
           if j > 0 && vs.(j - 1) <> v then Bytes.set body (j * cell) (if hi then '/' else '\\'))
        vs
    else begin
      let changes = List.filter (fun j -> j = 0 || vs.(j - 1) <> vs.(j)) (List.init n (fun j -> j)) in
      let rec put = function
        | [] -> ()
        | j :: rest ->
          let limit = (match rest with j2 :: _ -> j2 | [] -> n) * cell in
          let s = "|" ^ vs.(j) in
          let room = limit - (j * cell) in
          let s = if String.length s <= room then s else String.sub s 0 (room - 1) ^ "+" in
          Bytes.blit_string s 0 body (j * cell) (String.length s);
          put rest
      in
      put changes
    end;
    pad r.rname ^ Bytes.to_string body
  in
  (pad "cycle" ^ Bytes.to_string ruler) :: List.mapi row readers

let q_wave ?move ~registry_path ~tape_path ~a ~b ~(signals : string list) ~cell () =
  guard ();
  if cell < 2 || cell > 12 then refuse "--cell %d: 2..12 characters per cycle" cell;
  let ti = load ?move ~registry_path tape_path in
  check_window ti a b;
  let m = create () in
  let readers = List.map (reader m) signals in
  let rows, o = table_rows m ti ~a ~b ~readers ~pc_text:None in
  ( [ sp "# dq wave: tape=%s cycles %d..%d, %d characters per cycle; 1 bit: _ low, - high; wider: |HEX at each change" tape_path a b cell ]
    @ (if ti.edited = "" then [] else [ sp "# dq EDITED INPUT (%s): this is not the recorded tape" ti.edited ])
    @ wave_lines ~a ~b ~cell readers rows
    @ [ result_line ~query:"wave" ti o ],
    verdict o )

let q_line ~listing ~pc () =
  guard ();
  let lst = read_listing listing in
  match List.find_opt (fun r -> r.l_addr = pc) lst with
  | Some r -> [ "line " ^ lrow_text r ]
  | None -> refuse "address 0x%02X is not in the listing %s (%d words)" pc listing (List.length lst)

(* the RX FIFO of a core (hw/rtl/fifo.ml: registers core<n>_rxf_mem_<k>, read pointer core<n>_rxf_rd, count
   core<n>_rxf_count; a push writes mem[(rd + count) mod depth]): every accepted push (the cycle in which the PUSH
   retired, the word, the PC of that cycle) and every host pop (OP type 4 on the tape; the word is the head) *)
let q_rx ?move ?listing ?(core = 0) ~registry_path ~tape_path () =
  guard ();
  let ti = load ?move ~registry_path tape_path in
  let m = create () in
  let rd = reader m (sp "core%d_rxf_rd" core) and cnt = reader m (sp "core%d_rxf_count" core) in
  let pc = reader m (sp "core%d_pc" core) in
  let head = reader m (sp "rx_head[%d:%d]" ((16 * core) + 15) (16 * core)) in
  let mems =
    let rec go k acc =
      match reader m (sp "core%d_rxf_mem_%d" core k) with r -> go (k + 1) (r :: acc) | exception Refused _ -> List.rev acc
    in
    Array.of_list (go 0 [])
  in
  let depth = Array.length mems in
  if depth = 0 then refuse "core %d has no RX FIFO registers" core;
  let lst = match listing with Some p -> Some (read_listing p) | None -> None in
  (match lst with
   | Some l ->
     let same, n, _ = program_check ti.tape ~core l in
     if same <> n then refuse "the listing is not the program on the tape: %d of its %d words were written to core %d" same n core
   | None -> ());
  let gi (r : reader) = Bits.to_int (r.get ()) in
  let events = ref [] and prev = ref None and n_push = ref 0 and n_pop = ref 0 in
  let o =
    run m ti ~on_cycle:(fun c ->
        let rdv = gi rd and cv = gi cnt and pcv = gi pc in
        (match !prev with
         | Some (rd0, c0, pc0) ->
           let w0 = (rd0 + c0) mod depth in
           if (rdv + cv) mod depth = (w0 + 1) mod depth && cv >= 1 then begin
             let word = gi mems.(w0) in
             let tx =
               match lst with
               | Some l -> ( match List.find_opt (fun r -> r.l_addr = pc0) l with Some r -> " | " ^ lrow_text r | None -> "")
               | None -> ""
             in
             events := sp "push %d %d %04X pc=%02X%s" !n_push (c - 1) word pc0 tx :: !events;
             incr n_push
           end
         | None -> ());
        (match ti.ops.(c) with
         | Some (op : M.op) when op.M.typ = 4 && op.M.addr lsr 8 = core ->
           if cv > 0 then begin
             events := sp "pop %d %d %04X" !n_pop c (gi head) :: !events;
             incr n_pop
           end
           else events := sp "pop-rejected - %d (the FIFO is empty)" c :: !events
         | _ -> ());
        prev := Some (rdv, cv, pcv))
  in
  ( [ sp "# dq rx: tape=%s core %d RX FIFO (%d words deep): push K CYCLE WORD pc=PC | pop K CYCLE WORD" tape_path core depth ]
    @ (if ti.edited = "" then [] else [ sp "# dq EDITED INPUT (%s): this is not the recorded tape" ti.edited ])
    @ List.rev !events
    @ [ sp "# dq rx: %d pushes, %d pops" !n_push !n_pop; result_line ~query:"rx" ti o ],
    verdict o )

(* two tapes as decoded: pin records, host operations, checkpoints (no replay, no registry) *)
let q_cmp ?(list = false) ~path_a ~path_b () =
  guard ();
  let ta = decode_file path_a and tb = decode_file path_b in
  let pa = ta.T.pins and pb = tb.T.pins in
  let same_seq = List.map snd pa = List.map snd pb in
  let rec zip x y = match x, y with a :: x, b :: y -> (a, b) :: zip x y | _ -> [] in
  let pairs = zip pa pb in
  let count f = List.length (List.filter (fun ((ca, _), (cb, _)) -> f (cb - ca)) pairs) in
  let ops_eq = ta.T.ops = tb.T.ops in
  let cps = zip ta.T.cps tb.T.cps in
  let cp_eq = List.length (List.filter (fun ((x : T.cp), (y : T.cp)) -> x.T.cyc = y.T.cyc && x.T.misr = y.T.misr) cps) in
  let detail =
    if not list then []
    else
      List.concat
        (List.mapi
           (fun k ((ca, va), (cb, vb)) -> if ca <> cb || va <> vb then [ sp "pin %d A=%d:%04X B=%d:%04X" k ca va cb vb ] else [])
           pairs)
      @ List.concat
          (List.mapi
             (fun k ((ca, (oa : M.op)), (cb, (ob : M.op))) ->
                if ca <> cb || oa <> ob then
                  [ sp "op %d A=%d:%d.%03X.%04X B=%d:%d.%03X.%04X" k ca oa.M.typ oa.M.addr oa.M.data cb ob.M.typ ob.M.addr ob.M.data ]
                else [])
             (zip ta.T.ops tb.T.ops))
  in
  [ sp "# dq cmp: A=%s B=%s (decoded records; no replay)" path_a path_b;
    sp "cmp pin_records %d/%d" (List.length pa) (List.length pb);
    sp "cmp same_value_sequence %d" (if same_seq then 1 else 0);
    sp "cmp same_cycle %d" (count (fun d -> d = 0));
    sp "cmp one_cycle_later_in_B %d" (count (fun d -> d = 1));
    sp "cmp one_cycle_earlier_in_B %d" (count (fun d -> d = -1));
    sp "cmp other_shift %d" (count (fun d -> d < -1 || d > 1));
    sp "cmp host_ops %d" (List.length tb.T.ops);
    sp "cmp host_ops_in_A %d" (List.length ta.T.ops);
    sp "cmp host_ops_equal %d" (if ops_eq then 1 else 0);
    sp "cmp checkpoints_equal %d/%d" cp_eq (List.length ta.T.cps);
    sp "cmp cycles %d/%d" (Ditto.Replay.covered_of ta) (Ditto.Replay.covered_of tb) ]
  @ detail
  @ [ sp "DQ RESULT CMP a=%s b=%s" path_a path_b ]
