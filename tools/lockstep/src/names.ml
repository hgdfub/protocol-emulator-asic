(* The fixed V2 export list (model delivery 7; isa L240-243; tools/lockstep/MAPPING.md section 2). *)
open Modelrun_model

let chip =
  [ "EVT"; "CYCLE"; "VIS_PREV"; "RBV1"; "RBV2"; "RBE1"; "RBE2"; "LATCH.KIND"; "LATCH.CYCLE"; "LATCH.CORE"; "LATCH.PC"; "LATCH.VPIN"; "LATCH.EXPECTED"; "LATCH.OBSERVED"; "LATCH.ERR"; "LATCH.CODE"; "DIVCNT"; "TP0"; "TP1"; "OP_REJ"; "LISTEN_EN"; "SCRUB.ACTIVE"; "SCRUB.ADDR"; "PARAM"; "PARAM2"; "OSEL_UO.0"; "OSEL_UO.1"; "OSEL_UO.2"; "OSEL_UO.3"; "OSEL_UO.4"; "OSEL_UO.5"; "OSEL_UO.6"; "OSEL_UIO.0"; "OSEL_UIO.1"; "OSEL_UIO.2"; "OSEL_UIO.3"; "OSEL_UIO.4"; "OSEL_UIO.5"; "OSEL_UIO.6"; "OSEL_UIO.7"
  ]

let core_local =
  [ "PC"; "RUN"; "STEP"; "RAN"; "DOUT"; "X"; "Y"; "ISR"; "ISR_CNT"; "BITC"; "OSR"; "OSR_CNT"; "T"; "PS"; "TR"; "TOUT"; "ACC"; "TICKP"; "TXHOLD.VALID"; "TXHOLD.VALUE"; "TXHOLD.IDLE"; "TXHOLD.F"; "REQ.CRC_INIT"; "REQ.BE_RESET"; "REQ.PKT_TX_START"; "REQ.PKT_TX_END"; "REQ.OUTCRC"; "CRC_OK"; "STUFF_ERR"; "PKT_EOP"; "BARE_EOP"; "OUT"; "OE"; "UNDERRUN"; "OVERRUN"; "ILL"; "MODE"; "INIT_HOLD"; "INIT_HOLD.O"; "INIT_HOLD.P"; "INIT_HOLD.V"; "INIT_HOLD.TR0"; "TXF.COUNT"; "RXF.COUNT"; "CFG.0x00"; "CFG.0x01"; "CFG.0x02"; "CFG.0x03"; "CFG.0x04"; "CFG.0x05"; "CFG.0x06"; "CFG.0x08"; "CFG.0x09"; "CFG.0x0A"; "CFG.0x0B"; "CFG.0x0C"; "CFG.0x0D"; "CFG.0x0E"; "CFG.0x10"; "CFG.0x11"; "CFG.0x12"; "CFG.0x13"; "CFG.0x14"; "CFG.0x15"; "CFG.0x18"; "CFG.0x19"; "NRZI_ST"; "STUFF_CNT"; "CRC_R"; "TX_PH"; "SLOT_CNT"; "CRC_P"; "END_P"; "RXBIT"; "TXCLS"; "SYNC_Z"; "PIDREG"; "RX_BITS"; "HB"; "CRC_BB"; "STF_PEND"; "STF_STK"; "ACC_L"; "SE0_CNT"; "EOPQ"; "RX_PH"; "LAST_JK"; "SHD.0.K"; "SHD.0.Y"; "SHD.0.A"; "SHD.1.K"; "SHD.1.Y"; "SHD.1.A"; "SHD.2.K"; "SHD.2.Y"; "SHD.2.A"; "SHD.3.K"; "SHD.3.Y"; "SHD.3.A"; "LEARN.LVL"; "LEARN.VALID"; "LEARN.REQ"
  ]

let core n = List.map (fun s -> Printf.sprintf "core%d.%s" n s) core_local
let fixed = chip @ core 0 @ core 1 @ core 2

let fixed_set =
  let h = Hashtbl.create 512 in
  List.iter (fun n -> Hashtbl.replace h n ()) fixed;
  h

(* "core<n>.TXF.<k>" / "core<n>.RXF.<k>" with k a decimal number: Some (core prefix, "TXF"|"RXF", k) *)
let parse_entry s =
  match String.split_on_char '.' s with
  | [ c; f; k ] when String.length c = 5 && String.sub c 0 4 = "core" && (f = "TXF" || f = "RXF") && k <> ""
                     && String.for_all (fun ch -> ch >= '0' && ch <= '9') k && String.length k <= 4 ->
    Some (c, f, int_of_string k)
  | _ -> None

let fifo_entry s = parse_entry s <> None

let check_export (ex : (string * Model.field) list) =
  let probs = ref [] in
  let add fmt = Printf.ksprintf (fun m -> probs := m :: !probs) fmt in
  let seen = Hashtbl.create 512 in
  List.iter
    (fun (n, _) ->
       if Hashtbl.mem seen n then add "duplicate name %s in the model's export" n;
       Hashtbl.replace seen n ();
       if (not (Hashtbl.mem fixed_set n)) && not (fifo_entry n) then add "extra name %s in the model's export" n)
    ex;
  List.iter (fun n -> if not (Hashtbl.mem seen n) then add "missing name %s in the model's export" n) fixed;
  (* FIFO entries: exactly <f>.0 .. <f>.<COUNT-1> for every core and FIFO *)
  List.iter
    (fun c ->
       List.iter
         (fun f ->
            let cn = Printf.sprintf "core%d.%s.COUNT" c f in
            let count = match List.assoc_opt cn ex with Some (Model.V x) -> Some x | _ -> None in
            let present =
              List.filter_map
                (fun (n, _) -> match parse_entry n with Some (cc, ff, k) when cc = Printf.sprintf "core%d" c && ff = f -> Some k | _ -> None)
                ex
            in
            match count with
            | None -> if present <> [] then add "FIFO entries of core%d.%s without a numeric %s" c f cn
            | Some cnt ->
              List.iter (fun k -> if k >= cnt then add "entry core%d.%s.%d beyond %s = %d" c f k cn cnt) present;
              for k = 0 to cnt - 1 do
                if not (List.mem k present) then add "entry core%d.%s.%d missing (%s = %d)" c f k cn cnt
              done)
         [ "TXF"; "RXF" ])
    [ 0; 1; 2 ];
  List.rev !probs
