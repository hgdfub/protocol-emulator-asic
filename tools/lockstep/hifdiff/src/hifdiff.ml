(* tools/lockstep/hifdiff/src/hifdiff.ml: the host_if differential bench (W4-I part 2, role 乙, 2026-11-21; contract
   docs/plans/w4-i/diff/README.md). One stream (pads, rst_sync, environment) drives the RTL host_if
   (Protoemu_rtl.Host_if.circuit in Cyclesim, asynchronous reset emulated with Cyclesim.reset in every rst_sync cycle)
   and the reference Hif_ref.Chip (Contract P, tools/hif-ref); every cycle the observations of README section 2 are
   compared. The RTL is used only through its entry point and ports (hw/README.md 17.1, 17.2). *)
module SP = Hif_ref.Spi_pins
module T = Hif_ref.Types
module Bits = Hardcaml.Bits
module Cyclesim = Hardcaml.Cyclesim

let sp = Printf.sprintf

(* ------------------------------------------------------------------------------------------------ environment *)

type env = {
  busy : bool;
  halted : bool array;
  ran : bool array;
  ill : bool array;
  op_rej : bool;
  attn : bool;
  tx_cnt : int array;
  rx_cnt : int array;
  rx_head : int array;
  rmap : int array;
  rec_state : int;
  rec_ovf : bool;
  chain_empty : bool;
  rec_wcnt : int;
}

let param_word = 0x2988
let param2_word = 0x29
let default_design_id = 0xA5C31E69

let env0 =
  let rmap = Array.make 64 0 in
  rmap.(0x3A) <- param_word;
  rmap.(0x3B) <- param2_word;
  { busy = false; halted = [| true; true; true |]; ran = [| false; false; false |]; ill = [| false; false; false |];
    op_rej = false; attn = false; tx_cnt = [| 0; 0; 0 |]; rx_cnt = [| 0; 0; 0 |]; rx_head = [| 0; 0; 0 |]; rmap;
    rec_state = 0; rec_ovf = false; chain_empty = false; rec_wcnt = 0 }

let status_of e ~rec_mem : T.status =
  { T.busy = e.busy; halted = e.halted; ran = e.ran; tx_cnt = e.tx_cnt; rx_cnt = e.rx_cnt; rx_head = e.rx_head;
    attn = e.attn; op_rej = e.op_rej; ill = e.ill; rmap = (fun ra -> e.rmap.(ra)); rec_state = e.rec_state;
    rec_ovf = e.rec_ovf; chain_empty = e.chain_empty; rec_wcnt = e.rec_wcnt; rec_mem }

let bit b = if b then 1 else 0
let b1 v = Bits.of_int ~width:1 (bit v)
let bits3 a = Bits.of_int ~width:3 (bit a.(0) lor (bit a.(1) lsl 1) lor (bit a.(2) lsl 2))
let nib3 a = Bits.of_int ~width:12 ((a.(0) land 15) lor ((a.(1) land 15) lsl 4) lor ((a.(2) land 15) lsl 8))
let head3 a =
  Bits.of_int ~width:48 ((a.(0) land 0xFFFF) lor ((a.(1) land 0xFFFF) lsl 16) lor ((a.(2) land 0xFFFF) lsl 32))
let rmap_bits a = Bits.concat_msb (List.init 64 (fun i -> Bits.of_int ~width:16 (a.(63 - i) land 0xFFFF)))

(* every non-pad input except rmap (rmap is 1024 bits: set only when its array changes) *)
let rtl_inputs_base e =
  [ ("busy", b1 e.busy); ("halted", bits3 e.halted); ("ran", bits3 e.ran); ("ill", bits3 e.ill);
    ("op_rej", b1 e.op_rej); ("attn", b1 e.attn); ("tx_count", nib3 e.tx_cnt); ("rx_count", nib3 e.rx_cnt);
    ("rx_head", head3 e.rx_head); ("rec_state", Bits.of_int ~width:2 (e.rec_state land 3));
    ("rec_ovf", b1 e.rec_ovf); ("chain_empty", b1 e.chain_empty); ("rec_wcnt", Bits.of_int ~width:10 (e.rec_wcnt land 1023)) ]

let rtl_inputs e = rtl_inputs_base e @ [ ("rmap", rmap_bits e.rmap) ]

(* ------------------------------------------------------------------------------------------------ streams *)

type expect =
  | Min_op of int * int
  | Min_ops of int
  | Min_local of string * int
  | Min_err_set of int * int
  | Min_illegal of int
  | Min_frames of int
  | Min_cmds of int
  | Min_o7 of int
  | Min_mem_reads of int
  | Min_resets of int

type stream = {
  name : string;
  seed : int;
  pins : SP.pin array;
  rst : bool array;
  env : env array;
  rec_mem : int array;
  o7 : (int * int) list;
  expect : expect list;
}

let env_string e =
  let bs a = String.concat "" (Array.to_list (Array.map (fun b -> if b then "1" else "0") a)) in
  let is a = String.concat "," (Array.to_list (Array.map string_of_int a)) in
  sp "%b/%s/%s/%s/%b/%b/%s/%s/%s/%s/%d/%b/%b/%d" e.busy (bs e.halted) (bs e.ran) (bs e.ill) e.op_rej e.attn (is e.tx_cnt)
    (is e.rx_cnt) (is e.rx_head) (is e.rmap) e.rec_state e.rec_ovf e.chain_empty e.rec_wcnt

let stream_md5 s =
  let b = Buffer.create (Array.length s.pins * 2) in
  Array.iteri
    (fun c (p : SP.pin) ->
       Buffer.add_char b (Char.chr (48 + bit p.SP.sck + (2 * bit p.SP.cs_n) + (4 * bit p.SP.mosi) + (8 * bit s.rst.(c))));
       if c = 0 || (s.env.(c) != s.env.(c - 1) && s.env.(c) <> s.env.(c - 1)) then
         Buffer.add_string b (sp "|%d:%s|" c (env_string s.env.(c))))
    s.pins;
  Buffer.add_string b (String.concat "," (Array.to_list (Array.map string_of_int s.rec_mem)));
  List.iter (fun (a, z) -> Buffer.add_string b (sp "|o7 %d %d" a z)) s.o7;
  Digest.to_hex (Digest.string (Buffer.contents b))

let env_range_error e =
  let bad = ref None in
  let chk c m = if !bad = None && not c then bad := Some m in
  chk (Array.length e.halted = 3 && Array.length e.ran = 3 && Array.length e.ill = 3) "core flag arrays must have 3 entries";
  chk (Array.length e.tx_cnt = 3 && Array.length e.rx_cnt = 3 && Array.length e.rx_head = 3) "count/head arrays must have 3 entries";
  chk (Array.length e.rmap = 64) "rmap must have 64 words";
  if !bad = None then begin
    Array.iteri (fun n v -> chk (v >= 0 && v <= 8) (sp "TX count of core %d = %d outside 0..8" n v)) e.tx_cnt;
    Array.iteri (fun n v -> chk (v >= 0 && v <= 8) (sp "RX count of core %d = %d outside 0..8" n v)) e.rx_cnt;
    Array.iteri (fun n v -> chk (v >= 0 && v <= 0xFFFF) (sp "RX head of core %d = %d not 16 bits" n v)) e.rx_head;
    Array.iteri (fun ra v -> chk (v >= 0 && v <= 0xFFFF) (sp "rmap word 0x%02x = %d not 16 bits" ra v)) e.rmap;
    chk (e.rmap.(0x3A) = param_word && e.rmap.(0x3B) = param2_word) "rmap words 0x3A/0x3B must hold PARAM/PARAM2";
    chk (e.rec_state >= 0 && e.rec_state <= 3) (sp "REC_STAT.STATE = %d" e.rec_state);
    chk (e.rec_wcnt >= 0 && e.rec_wcnt <= 512) (sp "REC_WCNT = %d outside 0..512" e.rec_wcnt)
  end;
  !bad

let check_stream s =
  let n = Array.length s.pins in
  let fail fmt = Printf.ksprintf (fun m -> Error m) fmt in
  if n < 2 then fail "stream shorter than 2 cycles"
  else if Array.length s.rst <> n || Array.length s.env <> n then fail "pins, rst and env lengths differ"
  else if Array.length s.rec_mem <> 512 then fail "rec_mem has %d words, not 512" (Array.length s.rec_mem)
  else if Array.exists (fun v -> v < 0 || v > 0xFFFF) s.rec_mem then fail "rec_mem word not 16 bits"
  else if not (s.rst.(0) && s.rst.(1)) then fail "rule 3: cycles 0 and 1 must have rst_sync = 1"
  else begin
    let in_win = Array.make n false in
    let r2 =
      List.find_map
        (fun (a, b) ->
           if b <= a || a < 4 || b + 4 > n then Some (sp "rule 2: O7 window [%d,%d) empty or within 4 cycles of an end" a b)
           else begin
             for c = a to b - 1 do in_win.(c) <- true done;
             let bad = ref None in
             for c = a - 4 to b + 3 do
               if !bad = None then
                 if not s.pins.(c).SP.cs_n then bad := Some (sp "rule 2: CS_n pad low at cycle %d, within 4 cycles of the O7 window [%d,%d)" c a b)
                 else if (c < a || c >= b) && s.pins.(c).SP.sck then
                   bad := Some (sp "rule 2: SCK pad high at cycle %d, next to the O7 window [%d,%d)" c a b)
                 else if s.rst.(c) then bad := Some (sp "rule 2: rst_sync at cycle %d, within 4 cycles of the O7 window [%d,%d)" c a b)
             done;
             !bad
           end)
        s.o7
    in
    match r2 with
    | Some m -> Error m
    | None -> (
        let masked = Array.mapi (fun c (p : SP.pin) -> if in_win.(c) then { p with SP.sck = false } else p) s.pins in
        match SP.check masked with
        | Error e -> fail "rule 1 (A.2.2): %s" e
        | Ok () -> (
            let r3 = ref None in
            for c = 1 to n - 1 do
              if !r3 = None && s.rst.(c - 1) && not s.rst.(c) then
                for k = max 0 (c - 3) to c do
                  if !r3 = None && ((not s.pins.(k).SP.cs_n) || s.pins.(k).SP.sck) then
                    r3 := Some (sp "rule 3: reset released at cycle %d with the CS_n pad low or SCK high at cycle %d" c k)
                done
            done;
            match !r3 with
            | Some m -> Error m
            | None ->
              (* zone of rule 4: from 4 cycles before a CS_n pad fall to 4 cycles after its rise = some cycle in
                 [c-5, c+4] has the CS_n pad low *)
              let low = Array.make (n + 1) 0 in
              for c = 0 to n - 1 do low.(c + 1) <- low.(c) + bit (not s.pins.(c).SP.cs_n) done;
              let zone c = let a = max 0 (c - 5) and z = min (n - 1) (c + 4) in low.(z + 1) - low.(a) > 0 in
              let r4 = ref None in
              for c = 0 to n - 1 do
                if !r4 = None && (c = 0 || s.env.(c) != s.env.(c - 1)) then begin
                  ( match env_range_error s.env.(c) with
                    | Some m -> r4 := Some (sp "rule 4 at cycle %d: %s" c m)
                    | None -> () );
                  if !r4 = None && c > 0 then begin
                    let p = s.env.(c - 1) and e = s.env.(c) in
                    if p.rec_state <> e.rec_state && (zone (c - 1) || zone c)
                       && not ((p.rec_state = 0 && e.rec_state = 2) || (p.rec_state = 1 && e.rec_state = 3))
                    then r4 := Some (sp "rule 4 at cycle %d: REC_STAT.STATE %d -> %d next to a frame" c p.rec_state e.rec_state)
                    else if p.rec_wcnt <> e.rec_wcnt && (p.rec_state = 3 || e.rec_state = 3) then
                      r4 := Some (sp "rule 4 at cycle %d: REC_WCNT %d -> %d with STATE 3" c p.rec_wcnt e.rec_wcnt)
                  end
                end
              done;
              match !r4 with Some m -> Error m | None -> Ok ()))
  end

(* ------------------------------------------------------------------------------------------------ observations *)

type local = L_arm | L_recclose | L_mark of int | L_reccfg | L_hifclr of int

type obs = {
  op : (int * int * int) option;
  locals : local list;
  miso : bool;
  hif_err : int;
  hif_crc : int;
  rec_cfg0 : int;
  rec_cfg1 : int;
  op_idle_bad : bool;
  strobe_idle_bad : bool;
}

let idle_obs =
  { op = None; locals = []; miso = false; hif_err = 0; hif_crc = 0xFFFF; rec_cfg0 = 0x0F14; rec_cfg1 = 0;
    op_idle_bad = false; strobe_idle_bad = false }

let local_of_ref = function
  | T.Arm -> L_arm
  | T.Recclose -> L_recclose
  | T.Mark t -> L_mark t
  | T.Reccfg _ -> L_reccfg
  | T.Hifclr m -> L_hifclr m

let obs_of_ref (o : T.outputs) =
  { op = (match o.T.op with None -> None | Some x -> Some (x.T.typ, x.T.addr, x.T.data));
    locals = (match o.T.local with None -> [] | Some l -> [ local_of_ref l ]);
    miso = o.T.miso; hif_err = o.T.hif_err; hif_crc = o.T.hif_crc; rec_cfg0 = o.T.rec_cfg0; rec_cfg1 = o.T.rec_cfg1;
    op_idle_bad = false; strobe_idle_bad = false }

let reccfg_payload (o : T.outputs) = match o.T.local with Some (T.Reccfg (a, b)) -> Some (a, b) | _ -> None

let obs_of_ports get =
  let opv = get "op_valid" = 1 in
  let ty = get "op_type" and ad = get "op_addr" and da = get "op_data" in
  let mark = get "mark" = 1 and hif = get "hifclr" = 1 in
  let mt = get "mark_tag" and hm = get "hifclr_m" in
  { op = (if opv then Some (ty, ad, da) else None);
    locals =
      List.concat
        [ (if get "arm" = 1 then [ L_arm ] else []); (if get "recclose" = 1 then [ L_recclose ] else []);
          (if mark then [ L_mark mt ] else []); (if get "reccfg" = 1 then [ L_reccfg ] else []);
          (if hif then [ L_hifclr hm ] else []) ];
    miso = get "miso" = 1; hif_err = get "err"; hif_crc = get "crc"; rec_cfg0 = get "rec_cfg0"; rec_cfg1 = get "rec_cfg1";
    op_idle_bad = (not opv) && (ty <> 0 || ad <> 0 || da <> 0);
    strobe_idle_bad = ((not mark) && mt <> 0) || ((not hif) && hm <> 0) }

let s_op = function None -> "none" | Some (t, a, d) -> sp "t=%d,a=0x%03x,d=0x%04x" t a d
let s_local = function
  | L_arm -> "ARM"
  | L_recclose -> "RECCLOSE"
  | L_mark t -> sp "MARK(0x%04x)" t
  | L_reccfg -> "RECCFG"
  | L_hifclr m -> sp "HIFCLR(0x%02x)" m
let s_locals = function [] -> "none" | l -> String.concat "+" (List.map s_local l)

let compare_obs ~rtl ~ref_ =
  let d = ref [] in
  let add f a b = d := (f, a, b) :: !d in
  if rtl.miso <> ref_.miso then add "miso" (string_of_int (bit rtl.miso)) (string_of_int (bit ref_.miso));
  if rtl.op <> ref_.op then add "op" (s_op rtl.op) (s_op ref_.op);
  if rtl.locals <> ref_.locals then add "local" (s_locals rtl.locals) (s_locals ref_.locals);
  if rtl.hif_err <> ref_.hif_err then add "hif_err" (sp "0x%02x" rtl.hif_err) (sp "0x%02x" ref_.hif_err);
  if rtl.hif_crc <> ref_.hif_crc then add "hif_crc" (sp "0x%04x" rtl.hif_crc) (sp "0x%04x" ref_.hif_crc);
  if rtl.rec_cfg0 <> ref_.rec_cfg0 then add "rec_cfg0" (sp "0x%04x" rtl.rec_cfg0) (sp "0x%04x" ref_.rec_cfg0);
  if rtl.rec_cfg1 <> ref_.rec_cfg1 then add "rec_cfg1" (sp "0x%04x" rtl.rec_cfg1) (sp "0x%04x" ref_.rec_cfg1);
  let flag b = if b then "nonzero" else "0" in
  if rtl.op_idle_bad <> ref_.op_idle_bad then add "op_idle" (flag rtl.op_idle_bad) (flag ref_.op_idle_bad);
  if rtl.strobe_idle_bad <> ref_.strobe_idle_bad then add "strobe_idle" (flag rtl.strobe_idle_bad) (flag ref_.strobe_idle_bad);
  List.rev !d

let string_of_obs o =
  sp "miso=%d op=%s local=%s err=0x%02x crc=0x%04x cfg0=0x%04x cfg1=0x%04x%s%s" (bit o.miso) (s_op o.op) (s_locals o.locals)
    o.hif_err o.hif_crc o.rec_cfg0 o.rec_cfg1 (if o.op_idle_bad then " OP-IDLE-NONZERO" else "")
    (if o.strobe_idle_bad then " STROBE-IDLE-NONZERO" else "")

let rdb_ok ~in_rdboot ~req ~addr ~wcnt = (not req) || (in_rdboot && addr < wcnt)

(* ------------------------------------------------------------------------------------------------ macro model *)

module Macro = struct
  type t = { mutable d : int }
  let create ~seed = let r = Random.State.make [| seed; 0x5EED |] in { d = Random.State.int r 0x10000 }
  let dout t = t.d
  let step t ~req ~addr ~mem = if req then t.d <- mem.(addr land 511) land 0xFFFF
end

(* ------------------------------------------------------------------------------------------------ plants *)

type plant_at = At_cycle of int | At_op of int | At_local of int
type plant = { field : string; at : plant_at }

(* the observation fields, and the two checks of README section 2 that are not observation fields: rdb_read (an RTL
   record-SRAM read at address REC_WCNT is added in that cycle) and reccfg_payload (the payload expected in the next
   cycle from a reference Reccfg in that cycle has its bit 0 of REC_CFG0 inverted) *)
let plant_fields = [ "miso"; "op"; "local"; "hif_err"; "hif_crc"; "rec_cfg0"; "rec_cfg1"; "rdb_read"; "reccfg_payload" ]

let parse_plant s =
  match String.index_opt s '@' with
  | None -> Error ("plant must be FIELD@AT: '" ^ s ^ "'")
  | Some i ->
    let f = String.sub s 0 i and at = String.sub s (i + 1) (String.length s - i - 1) in
    let pre p =
      let k = String.length p in
      if String.length at > k && String.sub at 0 k = p then
        match int_of_string_opt (String.sub at k (String.length at - k)) with Some v when v >= 0 -> Some v | _ -> None
      else None
    in
    if not (List.mem f plant_fields) then Error ("unknown plant field '" ^ f ^ "'")
    else (
      match (int_of_string_opt at, pre "op", pre "local") with
      | Some c, _, _ when c >= 0 -> Ok { field = f; at = At_cycle c }
      | _, Some k, _ -> Ok { field = f; at = At_op k }
      | _, _, Some k -> Ok { field = f; at = At_local k }
      | _ -> Error ("bad plant position '" ^ at ^ "'"))

let apply_plant f o =
  match f with
  | "miso" -> { o with miso = not o.miso }
  | "op" -> { o with op = (match o.op with None -> Some (7, 0, 0) | Some _ -> None) }
  | "local" -> { o with locals = (if o.locals = [] then [ L_arm ] else []) }
  | "hif_err" -> { o with hif_err = o.hif_err lxor 1 }
  | "hif_crc" -> { o with hif_crc = o.hif_crc lxor 1 }
  | "rec_cfg0" -> { o with rec_cfg0 = o.rec_cfg0 lxor 1 }
  | "rec_cfg1" -> { o with rec_cfg1 = o.rec_cfg1 lxor 1 }
  | _ -> o

(* ------------------------------------------------------------------------------------------------ the RTL side *)

type side = Rtl of string | Ref_side

let variants = List.map fst Protoemu_rtl.Host_if.Variant.planted

let variant_of_string s =
  if s = "good" then Some Protoemu_rtl.Host_if.Variant.Good else List.assoc_opt s Protoemu_rtl.Host_if.Variant.planted

let circuits : (string * int, Hardcaml.Circuit.t) Hashtbl.t = Hashtbl.create 8

let circuit_for variant design_id =
  match Hashtbl.find_opt circuits (variant, design_id) with
  | Some c -> c
  | None ->
    let v =
      match variant_of_string variant with
      | Some v -> v
      | None -> invalid_arg (sp "unknown host_if variant '%s' (good, %s)" variant (String.concat ", " variants))
    in
    let c = Protoemu_rtl.Host_if.circuit ~variant:v ~design_id () in
    Hashtbl.replace circuits (variant, design_id) c;
    c

let out_names =
  [ "miso"; "op_valid"; "op_type"; "op_addr"; "op_data"; "arm"; "recclose"; "mark"; "mark_tag"; "reccfg"; "hifclr";
    "hifclr_m"; "rec_cfg0"; "rec_cfg1"; "err"; "crc"; "rdb_req"; "rdb_addr" ]

type rtl = {
  sim : Cyclesim.t_port_list;
  inp : string -> Bits.t ref;
  get : string -> int;
}

let make_rtl variant design_id =
  let sim = Cyclesim.create (circuit_for variant design_id) in
  let itbl = Hashtbl.create 32 in
  List.iter (fun (n, r) -> Hashtbl.replace itbl n r) (Cyclesim.in_ports sim);
  let inp n = match Hashtbl.find_opt itbl n with Some r -> r | None -> failwith ("host_if_test has no input port " ^ n) in
  let otbl = Hashtbl.create 32 in
  List.iter (fun n -> Hashtbl.replace otbl n (Cyclesim.out_port ~clock_edge:Hardcaml.Side.Before sim n)) out_names;
  let get n = Bits.to_int !(Hashtbl.find otbl n) in
  { sim; inp; get }

(* ------------------------------------------------------------------------------------------------ runs *)

type outcome = Same | Diff | Invalid of string | Error of string

type cover = {
  op_types : int array;
  local_kinds : int array;
  err_set : int array;
  illegal : int;
  frames : int;
  cmd_bytes : int array;
  o7_ones : int;
  mem_reads : int;
  resets : int;
  rdb_reads : int;
}

type report = {
  outcome : outcome;
  cycles : int;
  compared : int;
  first : int option;
  first_fields : string list;
  diffs : int;
  cover : cover;
  expect_ok : bool;
}

let empty_cover () =
  { op_types = Array.make 8 0; local_kinds = Array.make 5 0; err_set = Array.make 5 0; illegal = 0; frames = 0;
    cmd_bytes = Array.make 256 0; o7_ones = 0; mem_reads = 0; resets = 0; rdb_reads = 0 }

let add_cover a b =
  { op_types = Array.map2 ( + ) a.op_types b.op_types; local_kinds = Array.map2 ( + ) a.local_kinds b.local_kinds;
    err_set = Array.map2 ( + ) a.err_set b.err_set; illegal = a.illegal + b.illegal; frames = a.frames + b.frames;
    cmd_bytes = Array.map2 ( + ) a.cmd_bytes b.cmd_bytes; o7_ones = a.o7_ones + b.o7_ones;
    mem_reads = a.mem_reads + b.mem_reads; resets = a.resets + b.resets; rdb_reads = a.rdb_reads + b.rdb_reads }

let kind_index = function L_arm -> 0 | L_recclose -> 1 | L_mark _ -> 2 | L_reccfg -> 3 | L_hifclr _ -> 4
let kind_names = [| "arm"; "recclose"; "mark"; "reccfg"; "hifclr" |]

let expect_ok el c =
  let count a = Array.fold_left ( + ) 0 a in
  let errs =
    List.filter_map
      (fun e ->
         let need what have k = if have >= k then None else Some (sp "%s %d < %d" what have k) in
         match e with
         | Min_op (t, k) ->
           if t < 0 || t > 7 then Some (sp "bad OP type %d" t) else need (sp "OP type %d" t) c.op_types.(t) k
         | Min_ops k -> need "OPs" (count c.op_types) k
         | Min_local (name, k) -> (
             match List.find_opt (fun i -> kind_names.(i) = name) [ 0; 1; 2; 3; 4 ] with
             | None -> Some ("unknown local action " ^ name)
             | Some i -> need ("local " ^ name) c.local_kinds.(i) k)
         | Min_err_set (b, k) ->
           if b < 0 || b > 4 then Some (sp "bad HIF_ERR bit %d" b) else need (sp "HIF_ERR bit %d set" b) c.err_set.(b) k
         | Min_illegal k -> need "illegal frames" c.illegal k
         | Min_frames k -> need "frames" c.frames k
         | Min_cmds k -> need "distinct command bytes" (Array.fold_left (fun a v -> a + bit (v > 0)) 0 c.cmd_bytes) k
         | Min_o7 k -> need "O7 MISO ones" c.o7_ones k
         | Min_mem_reads k -> need "record-SRAM reads" c.mem_reads k
         | Min_resets k -> need "resets" c.resets k)
      el
  in
  match errs with [] -> Ok () | l -> Stdlib.Error (String.concat "; " l)

let string_of_outcome = function
  | Same -> "SAME"
  | Diff -> "DIFF"
  | Invalid m -> "INVALID " ^ m
  | Error m -> "ERROR " ^ m

let string_of_cover c =
  let arr a = String.concat "," (Array.to_list (Array.map string_of_int a)) in
  sp "frames=%d illegal=%d cmds=%d ops=%s locals=%s err_set=%s o7_ones=%d mem_reads=%d rdb_reads=%d resets=%d" c.frames
    c.illegal (Array.fold_left (fun a v -> a + bit (v > 0)) 0 c.cmd_bytes) (arr c.op_types) (arr c.local_kinds)
    (arr c.err_set) c.o7_ones c.mem_reads c.rdb_reads c.resets

exception Stop

let run ?(side = Rtl "good") ?plant ?(design_id = default_design_id) ?(all_diffs = false) ?(print = fun _ -> ()) s =
  let n = Array.length s.pins in
  let p fmt = Printf.ksprintf print fmt in
  let side_s, var_s = match side with Rtl v -> ("rtl", v) | Ref_side -> ("ref", "-") in
  let plant_s =
    match plant with
    | None -> "none"
    | Some { field; at } ->
      field ^ "@" ^ (match at with At_cycle c -> string_of_int c | At_op k -> sp "op%d" k | At_local k -> sp "local%d" k)
  in
  p "HIFDIFF START stim=%s seed=%d cycles=%d pins_md5=%s variant=%s rtl=%s design_id=0x%08X plant=%s" s.name s.seed n
    (stream_md5 s) var_s side_s design_id plant_s;
  let finish outcome ~compared ~first ~first_fields ~diffs ~cover ~eok =
    p "HIFDIFF RESULT %s %s cycles=%d compared=%d first=%s ops=%d locals=%d diffs=%d" s.name
      (match outcome with Same -> "SAME" | Diff -> "DIFF" | Invalid _ -> "INVALID" | Error _ -> "ERROR")
      n compared (match first with Some c -> string_of_int c | None -> "-")
      (Array.fold_left ( + ) 0 cover.op_types) (Array.fold_left ( + ) 0 cover.local_kinds) diffs;
    { outcome; cycles = n; compared; first; first_fields; diffs; cover; expect_ok = eok }
  in
  match check_stream s with
  | Stdlib.Error e ->
    p "HIFDIFF CHECK INVALID %s" e;
    finish (Invalid e) ~compared:0 ~first:None ~first_fields:[] ~diffs:0 ~cover:(empty_cover ()) ~eok:false
  | Ok () -> (
      p "HIFDIFF CHECK OK";
      let build = { T.default_build with T.init_rtl = true; design_id } in
      let chip = Hif_ref.Chip.create build in
      let cur_wcnt = ref 0 and mem_reads = ref 0 and violation = ref None in
      let rec_mem a =
        if (a < 0 || a >= !cur_wcnt) && !violation = None then
          violation := Some (sp "the reference read record-SRAM word %d with REC_WCNT %d" a !cur_wcnt);
        incr mem_reads;
        s.rec_mem.(a land 511)
      in
      let plain_mem a = s.rec_mem.(a land 511) in
      match
        try
          Ok
            (match side with
             | Ref_side -> `Ref (Hif_ref.Chip.create build)
             | Rtl v -> `Rtl (make_rtl v design_id, Macro.create ~seed:((s.seed * 7919) + 17)))
        with e -> Stdlib.Error (Printexc.to_string e)
      with
      | Stdlib.Error m ->
        p "HIFDIFF ERROR %s" m;
        finish (Error m) ~compared:0 ~first:None ~first_fields:[] ~diffs:0 ~cover:(empty_cover ()) ~eok:false
      | Ok other ->
      (* counters *)
      let op_types = Array.make 8 0 and local_kinds = Array.make 5 0 and err_set = Array.make 5 0 in
      let cmd_bytes = Array.make 256 0 in
      let illegal = ref 0 and frames = ref 0 and o7_ones = ref 0 and resets = ref 0 and rdb_reads = ref 0 in
      let compared = ref 0 and first = ref None and first_fields = ref [] and diffs = ref 0 and printed = ref 0 in
      let nops = ref 0 and nlocals = ref 0 in
      let prev_err = ref 0 in
      (* frame tracking from the reference's events *)
      let in_frame = ref false and fr_idx = ref (-1) and fr_byte = ref (-1) and fr_cmd = ref (-1) and fr_refused = ref false in
      let pending_reccfg = ref None in
      (* context ring *)
      let ctx_n = 12 in
      let ring = Array.make ctx_n None in
      let ctx_line (c, (pin : SP.pin), rst, e, robs, refobs, evs) =
        sp "HIFDIFF CONTEXT c=%d pads sck=%d cs_n=%d mosi=%d rst=%d busy=%d state=%d wcnt=%d | rtl %s | ref %s | events %s" c
          (bit pin.SP.sck) (bit pin.SP.cs_n) (bit pin.SP.mosi) (bit rst) (bit e.busy) e.rec_state e.rec_wcnt
          (string_of_obs robs) (string_of_obs refobs)
          (match evs with [] -> "-" | l -> String.concat "; " (List.map Hif_ref.Chip.string_of_event l))
      in
      let last_env = ref s.env.(0) and status = ref (status_of s.env.(0) ~rec_mem) in
      let status2 = ref (status_of s.env.(0) ~rec_mem:plain_mem) in
      cur_wcnt := s.env.(0).rec_wcnt;
      let last_rmap = ref [||] and last_dout = ref (-1) in
      let set_env (r : rtl) e ~force =
        List.iter (fun (name, v) -> r.inp name := v) (rtl_inputs_base e);
        if force || e.rmap != !last_rmap then begin last_rmap := e.rmap; r.inp "rmap" := rmap_bits e.rmap end
      in
      (match other with `Rtl (r, _) -> set_env r s.env.(0) ~force:true | `Ref _ -> ());
      let outcome =
        try
          for c = 0 to n - 1 do
            let e = s.env.(c) in
            let pin = s.pins.(c) and rst = s.rst.(c) in
            let env_changed = e != !last_env in
            if env_changed then begin
              last_env := e;
              status := status_of e ~rec_mem;
              status2 := status_of e ~rec_mem:plain_mem;
              cur_wcnt := e.rec_wcnt
            end;
            if c > 0 && rst && not s.rst.(c - 1) then incr resets;
            (* the reference *)
            let rin = { T.rst_sync = rst; pad_sck = pin.SP.sck; pad_cs_n = pin.SP.cs_n; pad_mosi = pin.SP.mosi; status = !status } in
            let rout = Hif_ref.Chip.step chip rin in
            let evs = Hif_ref.Chip.events chip in
            (* the other side *)
            let robs, rdb =
              match other with
              | `Ref chip2 -> (obs_of_ref (Hif_ref.Chip.step chip2 { rin with T.status = !status2 }), None)
              | `Rtl (r, m) ->
                if rst then Cyclesim.reset r.sim;
                if env_changed || rst then set_env r e ~force:rst;
                r.inp "sck" := b1 pin.SP.sck;
                r.inp "cs_n" := b1 pin.SP.cs_n;
                r.inp "mosi" := b1 pin.SP.mosi;
                r.inp "rst_sync_n" := b1 (not rst);
                let dv = Macro.dout m in
                if dv <> !last_dout || rst then begin last_dout := dv; r.inp "rec_dout" := Bits.of_int ~width:16 dv end;
                Cyclesim.cycle r.sim;
                let o = obs_of_ports r.get in
                let req = r.get "rdb_req" = 1 and addr = r.get "rdb_addr" in
                Macro.step m ~req ~addr ~mem:s.rec_mem;
                (o, Some (req, addr))
            in
            (* reference events: frame tracking and counters *)
            if rst then begin in_frame := false; fr_cmd := -1 end;
            List.iter
              (function
                | Hif_ref.Chip.Frame_start { frame; _ } ->
                  incr frames; in_frame := true; fr_idx := frame; fr_byte := -1; fr_cmd := -1; fr_refused := false
                | Hif_ref.Chip.Byte_done { pos; mosi; _ } ->
                  fr_byte := pos;
                  if pos = 0 then begin fr_cmd := mosi; cmd_bytes.(mosi land 255) <- cmd_bytes.(mosi land 255) + 1 end
                | Hif_ref.Chip.Refused _ -> fr_refused := true
                | Hif_ref.Chip.Illegal _ -> incr illegal; fr_refused := true
                | Hif_ref.Chip.Frame_end _ -> in_frame := false
                | _ -> ())
              evs;
            let refobs = obs_of_ref rout in
            (* plant on the RTL side (README section 5) *)
            let pf, hit =
              match plant with
              | Some { field; at } ->
                ( field,
                  match at with
                  | At_cycle k -> c = k
                  | At_op k -> refobs.op <> None && !nops = k
                  | At_local k -> refobs.locals <> [] && !nlocals = k )
              | None -> ("", false)
            in
            let robs = if hit then apply_plant pf robs else robs in
            let rdb = if hit && pf = "rdb_read" then Some (true, e.rec_wcnt) else rdb in
            let d = compare_obs ~rtl:robs ~ref_:refobs in
            let d =
              match !pending_reccfg with
              | Some (r0, r1) when (not rst) && (robs.rec_cfg0 <> r0 || robs.rec_cfg1 <> r1) ->
                d @ [ ("reccfg_payload", sp "0x%04x,0x%04x" robs.rec_cfg0 robs.rec_cfg1, sp "0x%04x,0x%04x" r0 r1) ]
              | _ -> d
            in
            pending_reccfg :=
              (match reccfg_payload rout with
               | Some (r0, r1) when hit && pf = "reccfg_payload" -> Some (r0 lxor 1, r1)
               | x -> x);
            let d =
              match rdb with
              | Some (true, addr) ->
                incr rdb_reads;
                let in_rdboot = !in_frame && !fr_cmd = 0x03 && not !fr_refused in
                if rdb_ok ~in_rdboot ~req:true ~addr ~wcnt:e.rec_wcnt then d
                else d @ [ ("rdb_read", sp "read addr=%d" addr, sp "none allowed (in_rdboot=%b REC_WCNT=%d)" in_rdboot e.rec_wcnt) ]
              | _ -> d
            in
            let d =
              if List.exists (function Hif_ref.Chip.Dropped _ -> true | _ -> false) evs then d @ [ ("ref_dropped", "-", "Dropped event") ]
              else d
            in
            (* counters from the reference outputs *)
            (match refobs.op with Some (t, _, _) -> op_types.(t land 7) <- op_types.(t land 7) + 1; incr nops | None -> ());
            List.iter (fun l -> local_kinds.(kind_index l) <- local_kinds.(kind_index l) + 1) refobs.locals;
            if refobs.locals <> [] then incr nlocals;
            for b = 0 to 4 do
              if refobs.hif_err land (1 lsl b) <> 0 && !prev_err land (1 lsl b) = 0 then err_set.(b) <- err_set.(b) + 1
            done;
            prev_err := refobs.hif_err;
            if refobs.miso && c >= 4 && (let h = ref true in for k = c - 4 to c do if not s.pins.(k).SP.cs_n then h := false done; !h)
            then incr o7_ones;
            incr compared;
            ring.(c mod ctx_n) <- Some (c, pin, rst, e, robs, refobs, evs);
            (match !violation with Some m -> raise (Failure m) | None -> ());
            if d <> [] then begin
              incr diffs;
              if !first = None then begin
                first := Some c;
                first_fields := List.map (fun (f, _, _) -> f) d
              end;
              if !printed < 50 then begin
                incr printed;
                List.iter
                  (fun (f, a, b) ->
                     p "HIFDIFF DIFF cycle=%d field=%s rtl=%s ref=%s frame=%d byte=%d cmd=0x%02x" c f a b !fr_idx !fr_byte
                       (!fr_cmd land 0xFF))
                  d;
                if !printed = 1 then
                  for k = max 0 (c - ctx_n + 1) to c do
                    match ring.(k mod ctx_n) with Some x -> p "%s" (ctx_line x) | None -> ()
                  done
              end;
              if not all_diffs then raise Stop
            end
          done;
          None
        with
        | Stop -> None
        | Failure m -> Some m
        | Invalid_argument m -> Some ("Invalid_argument " ^ m)
        | Not_found -> Some "Not_found"
      in
      let cover =
        { op_types; local_kinds; err_set; illegal = !illegal; frames = !frames; cmd_bytes; o7_ones = !o7_ones;
          mem_reads = !mem_reads; resets = !resets; rdb_reads = !rdb_reads }
      in
      p "HIFDIFF COVER %s" (string_of_cover cover);
      let eok = expect_ok s.expect cover in
      p "HIFDIFF EXPECT %s" (match eok with Ok () -> "OK" | Stdlib.Error m -> "FAIL " ^ m);
      let eokb = match eok with Ok () -> true | Stdlib.Error _ -> false in
      let outcome =
        match outcome with
        | Some m -> Error m
        | None -> (
            if !first <> None then Diff else match eok with Ok () -> Same | Stdlib.Error m -> Invalid ("expect: " ^ m))
      in
      (match outcome with Error m -> p "HIFDIFF ERROR %s" m | _ -> ());
      finish outcome ~compared:!compared ~first:!first ~first_fields:!first_fields ~diffs:!diffs ~cover ~eok:eokb)
