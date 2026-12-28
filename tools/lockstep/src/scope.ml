(* Named scopes of a lockstep run (README H.10; W4-C scope step, 2026-11-19, main-session ruling 12). Scope D: the
   closed lists of docs/plans/w4-d-v2/README.md section 2.3 as README H.10 states them. Only the left-out list is
   written here; every other item (MAPPING.md sections 1-2) is compared. *)
let sp = Printf.sprintf

type t = { name : string; left_out : string list }

(* README H.10 "The left-out list L_D": 3 pre items, 39 chip names (every chip name except EVT), 42 per core *)
let d_left_out_pre = [ "pad.uo_out"; "pad.uio_out"; "pad.uio_oe" ]

let d_left_out_chip =
  [ "CYCLE"; "VIS_PREV"; "RBV1"; "RBV2"; "RBE1"; "RBE2"; "LATCH.KIND"; "LATCH.CYCLE"; "LATCH.CORE"; "LATCH.PC"; "LATCH.VPIN";
    "LATCH.EXPECTED"; "LATCH.OBSERVED"; "LATCH.ERR"; "LATCH.CODE"; "DIVCNT"; "TP0"; "TP1"; "OP_REJ"; "LISTEN_EN"; "SCRUB.ACTIVE";
    "SCRUB.ADDR"; "PARAM"; "PARAM2" ]
  @ List.init 7 (sp "OSEL_UO.%d") @ List.init 8 (sp "OSEL_UIO.%d")

let d_left_out_core =
  [ (* W4-E *) "ACC"; "TICKP"; "INIT_HOLD"; "INIT_HOLD.O"; "INIT_HOLD.P"; "INIT_HOLD.V"; "INIT_HOLD.TR0";
    (* W4-F *) "TXHOLD.VALID"; "TXHOLD.VALUE"; "TXHOLD.IDLE"; "TXHOLD.F"; "REQ.CRC_INIT"; "REQ.BE_RESET"; "REQ.PKT_TX_START";
    "REQ.PKT_TX_END"; "REQ.OUTCRC"; "CRC_OK"; "STUFF_ERR"; "PKT_EOP"; "BARE_EOP"; "NRZI_ST"; "STUFF_CNT"; "CRC_R"; "TX_PH"; "SLOT_CNT";
    "CRC_P"; "END_P"; "RXBIT"; "TXCLS"; "SYNC_Z"; "PIDREG"; "RX_BITS"; "HB"; "CRC_BB"; "STF_PEND"; "STF_STK"; "ACC_L"; "SE0_CNT";
    "EOPQ"; "RX_PH"; "LAST_JK";
    (* W4-G / W6 *) "MODE" ]

let d =
  let set = Hashtbl.create 256 in
  List.iter (fun i -> Hashtbl.replace set i ())
    (d_left_out_pre @ d_left_out_chip @ List.concat_map (fun n -> List.map (sp "core%d.%s" n) d_left_out_core) [ 0; 1; 2 ]);
  { name = "D"; left_out = List.filter (Hashtbl.mem set) (Mapping.pre_items @ Mapping.post_items) }

let all = [ d ]

let of_string s = match List.find_opt (fun t -> t.name = s) all with Some t -> t | None -> failwith (sp "--scope must be D (got %s)" s)

let left_out_set t =
  let h = Hashtbl.create 256 in
  List.iter (fun i -> Hashtbl.replace h i ()) t.left_out;
  h

let d_set = left_out_set d
let compared t item = not (Hashtbl.mem (if t == d then d_set else left_out_set t) item)
