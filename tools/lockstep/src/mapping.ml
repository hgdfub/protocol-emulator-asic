(* The name map: items to RTL sources (tools/lockstep/MAPPING.md section 3). *)
open Modelrun_model

type src =
  | Node of string
  | Signed of string
  | Cpl of string * int
  | Acc_as_r of string
  | Fifo of string * string
  | Const0
  | Derive of (string * int) list

type inputs = {
  rst_sync_n : string option;
  m : string option;
  op : (string * string * string * string) option;
  zeros : string list;
}

type t = { rows : (string * src) list; inputs : inputs; internal : (string * string) list }

let sp = Printf.sprintf
let cores = [ 0; 1; 2 ]

let has_sub s sub =
  let n = String.length s and k = String.length sub in
  let rec go i = i + k <= n && (String.sub s i k = sub || go (i + 1)) in
  go 0

let count_sub s sub =
  let n = String.length s and k = String.length sub in
  let c = ref 0 in
  for i = 0 to n - k do if String.sub s i k = sub then incr c done;
  !c

(* the register-array FIFO form (MAPPING.md section 3; W4-C scope step 2026-11-19, ruling 15): a fifo MEM that ends in
   "_<k>" (once, as the suffix, after a non-empty name) names the registers MEM_0 .. MEM_<FIFO_DEPTH-1> *)
let reg_array m =
  let n = String.length m in
  if n > 4 && String.sub m (n - 4) 4 = "_<k>" && count_sub m "<k>" = 1 then Some (String.sub m 0 (n - 3)) else None

let reg_array_name m s = match reg_array m with Some p -> p ^ string_of_int s | None -> m

let pre_items =
  [ "pad.uo_out"; "pad.uio_out"; "pad.uio_oe" ]
  @ List.map (sp "pc.%d") cores
  @ List.concat_map (fun n -> List.map (sp "port.%d.%s" n) [ "MEN"; "WEN"; "REN"; "ADDR"; "DIN" ]) cores
  @ List.concat_map (fun n -> List.map (sp "mon.%d.%s" n) [ "refetch"; "issue"; "stall"; "retire"; "trap"; "hold"; "halted" ]) cores

let post_items =
  List.concat_map
    (fun n ->
       match String.length n > 5 && String.sub n 0 4 = "core" && String.ends_with ~suffix:".RXF.COUNT" n with
       | true -> let c = String.sub n 0 5 in [ n; c ^ ".TXF"; c ^ ".RXF" ]
       | false -> [ n ])
    Names.fixed

(* chip "LATCH.KIND" -> "chip_latch_kind"; core "core0.TXHOLD.VALUE" -> "core0_txhold_value" *)
let rtl_name item =
  let low = String.lowercase_ascii (String.map (fun c -> if c = '.' then '_' else c) item) in
  if String.length item > 5 && String.sub item 0 4 = "core" && item.[5] = '.' then low else "chip_" ^ low

let core_of item =
  if String.length item > 5 && String.sub item 0 4 = "core" && item.[5] = '.' then Some (Char.code item.[4] - Char.code '0') else None

let local item = match core_of item with Some _ -> String.sub item 6 (String.length item - 6) | None -> item

(* MAPPING.md section 4 item 5 (W4 chip V2 round 1, 2026-11-21): the per-core items of the bit engine (W4-F). Item 5
   is retired (engine V2, 2026-11-21, docs/plans/w4-f-v2/README.md 1.1): W4-F built the engine, every one of these
   items has its RTL register under the default name, and none of them may be const0. The list stays for the tests and
   the chip runner's "w4f" group. *)
let w4f_core_items =
  [ "TXHOLD.VALID"; "TXHOLD.VALUE"; "TXHOLD.IDLE"; "TXHOLD.F"; "REQ.CRC_INIT"; "REQ.BE_RESET"; "REQ.PKT_TX_START"; "REQ.PKT_TX_END";
    "REQ.OUTCRC"; "CRC_OK"; "STUFF_ERR"; "PKT_EOP"; "BARE_EOP"; "NRZI_ST"; "STUFF_CNT"; "CRC_R"; "TX_PH"; "SLOT_CNT"; "CRC_P"; "END_P";
    "RXBIT"; "TXCLS"; "SYNC_Z"; "PIDREG"; "RX_BITS"; "HB"; "CRC_BB"; "STF_PEND"; "STF_STK"; "ACC_L"; "SE0_CNT"; "EOPQ"; "RX_PH"; "LAST_JK" ]

(* MAPPING.md section 4. Item 1 since W6-C1 (2026-12-01; plan W6 W定2, ruling W6-15): SHD.* only on a core without a
   shadow unit (SHD_PRESENT[n] = 0, isa §8.2.3; core0's SHD rows name the W6-B1 registers core0_shd_<v>_k/_y/_a);
   LEARN.* likewise since W6-C4 (2026-12-01, ruling W6-27 (3); core0's LEARN rows name the W6-B2 registers
   core0_learn_lvl/_valid/_req; docs/plans/w6-c4/README.md section 2) *)
let const0_allowed (b : Model.build) item =
  let shd n = (b.Model.shd_present lsr n) land 1 = 1 in
  match core_of item with
  | Some n when n >= 0 && n <= 2 ->
    let l = local item in
    let shd_learn =
      (match String.split_on_char '.' l with
       | [ "SHD"; v; f ] -> List.mem v [ "0"; "1"; "2"; "3" ] && List.mem f [ "K"; "Y"; "A" ] && not (shd n)
       | [ "LEARN"; f ] -> List.mem f [ "LVL"; "VALID"; "REQ" ] && not (shd n)
       | _ -> false)
    in
    let init = List.mem l [ "INIT_HOLD"; "INIT_HOLD.O"; "INIT_HOLD.P"; "INIT_HOLD.V"; "INIT_HOLD.TR0" ] && not (b.Model.init_rtl && shd n) in
    let cfg = List.mem l [ "CFG.0x18"; "CFG.0x19" ] && not (shd n) in
    shd_learn || init || cfg
  | Some _ -> false
  | None ->
    (not b.Model.latch_present)
    && (List.mem item [ "DIVCNT"; "TP0"; "TP1" ]
        || List.mem item (List.map (sp "LATCH.%s") [ "KIND"; "CYCLE"; "CORE"; "PC"; "VPIN"; "EXPECTED"; "OBSERVED"; "ERR"; "CODE" ]))

let pre_src item =
  match String.split_on_char '.' item with
  | [ "pad"; "uo_out" ] -> Node "uo_out_lo"
  | [ "pad"; p ] -> Node p
  | [ "pc"; n ] -> Node (sp "core%s_pc" n)
  (* the macro-side port names prog<n>_* of W4-G (hw/README.md 16.2.6, 16.11; MAPPING.md, 2026-11-21) *)
  | [ "port"; n; f ] -> Node (sp "prog%s_%s" n (String.lowercase_ascii f))
  (* W7-R4M (2026-12-13, ruling W7-141): the RTL of 4d5de8f5 has no wire core<n>_hold; the hold monitor (isa L1574: a
     running, non-refetch cycle with INIT_HOLD = 1) is derived from the rows core<n>.RUN (2 = RUN) and core<n>.INIT_HOLD *)
  | [ "mon"; n; "hold" ] -> Derive [ (sp "core%s.RUN" n, 2); (sp "core%s.INIT_HOLD" n, 1) ]
  | [ "mon"; n; f ] -> Node (sp "core%s_%s" n f)
  | _ -> invalid_arg item

let post_src build item =
  let l = local item in
  (* item 5 of section 4 is retired (engine V2, 2026-11-21): the engine items are never const0 *)
  if const0_allowed build item then Const0
  else
    match core_of item, l with
    | Some n, "DOUT" -> Node (sp "prog_sram_%d_standin_dout" n)
    | Some n, "ACC" -> Signed (sp "core%d_acc" n)  (* the ACC form of W4-E E1 (hw/README.md 15.11.1; MAPPING.md, 2026-11-21) *)
    | Some n, "CFG.0x10" -> Cpl (sp "core%d_cfg_0x10_cpl" n, 0xFF00)
    | Some n, ("TXF" | "RXF") -> let f = String.lowercase_ascii l in Fifo (sp "core%d_%s_mem_<k>" n f, sp "core%d_%s_rd" n f)
    | None, "LISTEN_EN" -> Cpl ("chip_listen_en_cpl", 0x1)
    | None, "LATCH.ERR" -> Signed "chip_latch_err"
    | _ -> Node (rtl_name item)

let default =
  let build =
    { Model.fifo_depth = 8; init_rtl = true; follow_rtl = false; shd_present = 1; latch_present = true; pkt_hw = 7;
      rec_depth_log2 = 9 }
  in
  { rows = List.map (fun i -> (i, pre_src i)) pre_items @ List.map (fun i -> (i, post_src build i)) post_items;
    inputs = { rst_sync_n = Some "rst_sync_n"; m = Some "ext"; op = Some ("op_valid", "op_type", "op_addr", "op_data"); zeros = [] };
    (* W4-G G2 removed the boundary inputs trace, frame (hw/README.md 16.11): no "input const0" row since 2026-11-21 *)
    internal =
      List.map
        (fun n ->
           ( sp "prog_sram_%d_standin_mem" n,
             sp "program SRAM array: not an export item, observable through port.%d.* and core%d.DOUT (u08 section 2.1)" n n ))
        cores
      @ List.map
          (fun n ->
             ( sp "core%d_stalling" n,
               sp "stall state of rd RD-01, not an export item (README H.5 rule 10): seen through mon.%d.issue (= NOT it in every execute row) and mon.%d.stall, both compared every row" n n ))
          cores }

let src_to_string = function
  | Node n -> "node " ^ n
  | Signed n -> "signed " ^ n
  | Cpl (n, i) -> sp "cpl %s 0x%X" n i
  | Acc_as_r n -> "acc_as_r " ^ n
  | Fifo (m, r) -> sp "fifo %s %s" m r
  | Const0 -> "const0 -"
  | Derive l -> "derive " ^ String.concat " " (List.map (fun (i, v) -> sp "%s=%d" i v) l)

let row_to_string (item, src) = item ^ " " ^ src_to_string src

let to_string t =
  let b = Buffer.create 16384 in
  let line s = Buffer.add_string b s; Buffer.add_char b '\n' in
  line "# lockstep mapping (tools/lockstep/MAPPING.md section 3): ITEM KIND ARGS, input ..., internal NAME REASON";
  Option.iter (fun n -> line ("input rst_sync_n " ^ n)) t.inputs.rst_sync_n;
  Option.iter (fun n -> line ("input M " ^ n)) t.inputs.m;
  Option.iter (fun (v, ty, a, d) -> line (sp "input OP %s %s %s %s" v ty a d)) t.inputs.op;
  if t.inputs.zeros <> [] then line ("input const0 " ^ String.concat " " t.inputs.zeros);
  List.iter (fun r -> line (row_to_string r)) t.rows;
  List.iter (fun (n, r) -> line (sp "internal %s %s" n r)) t.internal;
  Buffer.contents b

let tokens l = List.filter (( <> ) "") (String.split_on_char ' ' (String.map (fun c -> if c = '\t' then ' ' else c) l))

let number s =
  match int_of_string_opt s with
  | Some x when x >= 0 && s <> "" && (s.[0] >= '0' && s.[0] <= '9') -> Some x
  | _ -> None

let of_string text =
  let rows = ref [] and internal = ref [] in
  let rst = ref None and m = ref None and op = ref None and zeros = ref None in
  List.iteri
    (fun i raw ->
       let ln = i + 1 in
       let fail fmt = Printf.ksprintf (fun msg -> failwith (sp "mapping line %d: %s" ln msg)) fmt in
       let l = String.trim raw in
       if l = "" || l.[0] = '#' then ()
       else
         let toks = tokens l in
         let fifo_mem = match toks with [ _; "fifo"; mem; _ ] -> Some mem | _ -> None in
         let names = match toks with "internal" :: n :: _ -> [ n ] | _ -> toks in
         List.iteri
           (fun j tok ->
              if has_sub tok "<k>" then
                match fifo_mem with
                | Some mem when j = 2 && reg_array mem <> None -> ()
                | _ -> fail "%S: <k> may appear only once, as the suffix _<k> of the MEM of a fifo row (MAPPING.md section 3)" tok)
           names;
         let once r v what = if !r <> None then fail "%s given twice" what; r := Some v in
         match tokens l with
         | [ "input"; "rst_sync_n"; n ] -> once rst n "input rst_sync_n"
         | [ "input"; "M"; n ] -> once m n "input M"
         | [ "input"; "OP"; v; t; a; d ] -> once op (v, t, a, d) "input OP"
         | "input" :: "const0" :: (_ :: _ as ns) -> once zeros ns "input const0"
         | "input" :: _ -> fail "bad input row %S" l
         | "internal" :: n :: (_ :: _ as reason) ->
           let r = String.concat " " reason in
           if String.length r < 15 then fail "internal %s: the reason must have at least 15 characters (got %S)" n r;
           internal := (n, r) :: !internal
         | "internal" :: _ -> fail "internal NAME REASON...: %S" l
         | [ item; "node"; n ] -> rows := (item, Node n) :: !rows
         | [ item; "signed"; n ] -> rows := (item, Signed n) :: !rows
         | [ item; "acc_as_r"; n ] -> rows := (item, Acc_as_r n) :: !rows
         | [ item; "cpl"; n; init ] ->
           (match number init with Some x -> rows := (item, Cpl (n, x)) :: !rows | None -> fail "cpl INIT %S is not a number" init)
         | [ item; "fifo"; mem; rd ] -> rows := (item, Fifo (mem, rd)) :: !rows
         | [ item; "const0"; "-" ] -> rows := (item, Const0) :: !rows
         | item :: "derive" :: terms ->
           if terms = [] then fail "derive: no term (ITEM derive NAME=VALUE...)";
           let term t =
             match String.split_on_char '=' t with
             | [ n; v ] when n <> "" -> (match number v with Some x -> (n, x) | None -> fail "derive term %S: VALUE is not a number" t)
             | _ -> fail "derive term %S is not NAME=VALUE" t
           in
           let ts = List.map term terms in
           if List.length (List.sort_uniq compare (List.map fst ts)) <> List.length ts then fail "derive: a term name given twice in %S" l;
           rows := (item, Derive ts) :: !rows
         | _ -> fail "cannot read %S (kinds: node signed cpl acc_as_r fifo const0 derive, input, internal)" l)
    (String.split_on_char '\n' text);
  { rows = List.rev !rows;
    inputs = { rst_sync_n = !rst; m = !m; op = !op; zeros = Option.value ~default:[] !zeros };
    internal = List.rev !internal }

let read path = of_string (In_channel.with_open_bin path In_channel.input_all)
let find t item = List.assoc_opt item t.rows

let nodes = function
  | Node n | Signed n | Cpl (n, _) | Acc_as_r n -> [ n ]
  | Fifo (m, r) -> [ m; r ]
  | Const0 | Derive _ -> []

let nodes_d ~depth = function
  | Fifo (m, r) when reg_array m <> None -> List.init depth (reg_array_name m) @ [ r ]
  | s -> nodes s

let swap t a b =
  match find t a, find t b with
  | Some sa, Some sb ->
    { t with rows = List.map (fun (n, s) -> if n = a then (n, sb) else if n = b then (n, sa) else (n, s)) t.rows }
  | _ -> failwith (sp "map-swap: %s or %s has no mapping row" a b)

let drop t a = { t with rows = List.filter (fun (n, _) -> n <> a) t.rows }

(* W7-R4M: the problems of a derive row (MAPPING.md section 3): it is a pre item's row, and every term names a post item
   of the fixed list whose row is node, signed, cpl or const0. [left_out]: the items a scope run leaves out (README
   H.10); such a term reads 0 and needs no row *)
let derive_problems ?(left_out = fun _ -> false) t item = function
  | Derive terms ->
    (if List.mem item pre_items then [] else [ "a derive row is allowed only for a pre item (section 1)" ])
    @ List.concat_map
        (fun (n, _) ->
           if not (List.mem n post_items) || List.mem (local n) [ "TXF"; "RXF" ] then [ sp "term %s is not a scalar post item" n ]
           else if left_out n then []
           else
             match find t n with
             | None -> [ sp "term %s has no mapping row" n ]
             | Some (Node _ | Signed _ | Cpl _ | Const0) -> []
             | Some s -> [ sp "term %s: a %s row cannot be read as a value" n (List.hd (String.split_on_char ' ' (src_to_string s))) ])
        terms
  | _ -> []

(* the RTL names a derive row reads through its terms' rows *)
let derive_nodes ?(left_out = fun _ -> false) t = function
  | Derive terms -> List.concat_map (fun (n, _) -> if left_out n then [] else match find t n with Some s -> nodes s | None -> []) terms
  | _ -> []


(* README H.11 "Bit select" (W4-J fix round, 2026-11-22) *)
let bit_select name =
  let n = String.length name in
  match String.index_opt name '[' with
  | Some k when k > 0 && n >= k + 3 && name.[n - 1] = ']' ->
    let p = String.sub name 0 k and ix = String.sub name (k + 1) (n - k - 2) in
    if String.length ix <= 9 && String.for_all (fun c -> c >= '0' && c <= '9') ix then Some (p, int_of_string ix) else None
  | _ -> None
