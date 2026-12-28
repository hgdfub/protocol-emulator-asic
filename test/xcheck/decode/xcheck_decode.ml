(* W4-B check (role 乙, harness side), 2026-11-19. Exhaustive cross-check of the instruction decoder against the
   reference model (W4 plan §4 W4-B row; contract docs/plans/w4-b-check/README.md section 2).
   For TW = 8 and 7, every one of the 65,536 words, three views:
     R  Cyclesim of Protoemu_rtl.Decoder.circuit ~tw () (the generated decoder): illegal, used_<row>, f_<row>_<letter>
     E  Protoemu_isa.Encoding.decode ~tw (a Used row is legal; a Reserved row or no row is illegal)
     M  the reference model's Decode.decode (model/src/decode.ml, linked as modelrun_model), TW = 8 only (decode.ml
        line 2); at TW = 7 plus isa §5.1 "Bits [7:TW] of every target field are MBZ" (JMP or DJNZ with t[7] = 1 is
        illegal)
   compared pairwise (R-M, E-M, R-E) on legality (L), class (H) and every raw field value (F).
   usage: xcheck_decode.exe [good|plant_l|plant_h|plant_f|plant_m]   (plant_* = stated bad implementations, must FAIL)
   exit 0 PASS, 1 FAIL, 2 usage; an exception at start-up ends the program without a RESULT line (a crash, not a pass). *)
open Hardcaml
module E = Protoemu_isa.Encoding
module Dec = Protoemu_rtl.Decoder
module M = Modelrun_model.Decode

let failures = ref 0
let checks = ref 0

let check ok fmt =
  Printf.ksprintf
    (fun msg ->
      incr checks;
      if not ok
      then (
        incr failures;
        Printf.printf "ASSERT FAIL: %s\n%!" msg))
    fmt

let guard what f =
  match f () with
  | () -> ()
  | exception e -> check false "%s: exception %s" what (Printexc.to_string e)

(* one view of a word: legal, class ("" for an illegal word, unless the RTL raised used_* outputs on it), fields sorted *)
type view =
  { legal : bool
  ; cls : string
  ; fields : (char * int) list
  }

let illegal_view = { legal = false; cls = ""; fields = [] }
let legal_view cls fields = { legal = true; cls; fields = List.sort compare fields }

let show v =
  if (not v.legal) && v.cls = ""
  then "illegal"
  else
    Printf.sprintf "%s%s %s" (if v.legal then "" else "illegal, ") v.cls
      (String.concat " " (List.map (fun (c, x) -> Printf.sprintf "%c=%d" c x) v.fields))

(* M: the model's decode with its fields under the isa 5.2 pattern letters; info = the model's label of an illegal word *)
let model_view ~tw ~plant w =
  let instr = M.decode w in
  let bi b = if b then 1 else 0 in
  let v, info =
    match instr with
    | M.Jmp { inv; c; t } -> legal_view "JMP" [ 'i', bi inv; 'c', c; 't', t ], ""
    | M.Wait { inv; c; m; a; o } -> legal_view "WAIT" [ 'i', bi inv; 'c', c; 'm', m; 'a', bi a; 'o', o ], ""
    | M.Inbc { inv; c; e; s } -> legal_view "INBC" [ 'i', bi inv; 'c', c; 'e', bi e; 's', s ], ""
    | M.Assert { inv; c; k } -> legal_view "ASSERT" [ 'i', bi inv; 'c', c; 'k', k ], ""
    | M.Ldi { r; n } -> legal_view "LDI" [ 'r', r; 'n', n ], ""
    | M.Alu { p; g; n } -> legal_view "ALU" [ 'p', p; 'g', g; 'n', n ], ""
    | M.Djnz { t } -> legal_view "DJNZ" [ 't', t ], ""
    | M.Outb { v; e; s } -> legal_view "OUTB" [ 'v', v; 'e', bi e; 's', s ], ""
    | M.Inb { v; e; s } -> legal_view "INB" [ 'v', v; 'e', bi e; 's', s ], ""
    | M.Pull { r; e; s } -> legal_view "PULLPUSH" [ 'd', 0; 'r', r; 'e', bi e; 's', s ], ""
    | M.Push { r; e; s } -> legal_view "PULLPUSH" [ 'd', 1; 'r', r; 'e', bi e; 's', s ], ""
    | M.Evtw { m } -> legal_view "EVTW" [ 'm', m ], ""
    | M.Evts { m } -> legal_view "EVTS" [ 'm', m ], ""
    | M.Evtc { m } -> legal_view "EVTC" [ 'm', m ], ""
    | M.Set { kind; m; v } ->
      let cls =
        match kind with
        | 0 -> "SETV"
        | 1 -> "SETD"
        | 2 -> "SETX"
        | k -> Printf.sprintf "SET(kind %d)" k
      in
      legal_view cls [ 'm', m; 'v', v ], ""
    | M.Ext { g; n } -> legal_view "EXT" [ 'g', g; 'n', n ], ""
    | M.Mov { d; s } -> legal_view "MOV" [ 'd', d; 's', s ], ""
    | M.Cfgw { g; a } -> legal_view "CFGW" [ 'g', g; 'a', a ], ""
    | M.Ctl { b; s } -> legal_view "CTL" [ 'b', b; 's', s ], ""
    | M.Outcrc { n } -> legal_view "OUTCRC" [ 'n', n ], ""
    | M.Init { o; p; v } -> legal_view "INIT" [ 'o', bi o; 'p', p; 'v', v ], ""
    | M.Illegal { row } -> illegal_view, row
  in
  (* harness self-check: the class of this mapping is the model's own class name *)
  let selfok = (not v.legal) || v.cls = M.class_name instr in
  let v =
    if plant = "plant_m" && v.cls = "INIT"
    then { v with fields = List.map (fun (c, x) -> if c = 'p' then c, 1 - x else c, x) v.fields }
    else v
  in
  let v, info =
    if tw = 7 && v.legal && (v.cls = "JMP" || v.cls = "DJNZ") && List.assoc 't' v.fields land 0x80 <> 0
    then illegal_view, "t7=1@TW7(isa5.1)"
    else v, info
  in
  v, info, selfok

(* E: Encoding.decode; info = the reserved row of an illegal word, or "-" for a word in no row *)
let enc_view ~tw w =
  match E.decode ~tw w with
  | Some ({ E.kind = E.Used; name; _ }, f) -> legal_view name f, ""
  | Some ({ E.kind = E.Reserved; name; _ }, _) -> illegal_view, name
  | None -> illegal_view, "-"

(* R: Cyclesim of the generated decoder; [layout] = None for the default (the product circuit) *)
let rtl_view ~tw layout =
  let sim = Cyclesim.create (Dec.circuit ?layout ~tw ()) in
  let d = Cyclesim.in_port sim "d" in
  let outs = Cyclesim.outputs sim in
  let port n = List.assoc_opt n outs in
  let illegal =
    match port "illegal" with
    | Some p -> p
    | None -> failwith "no output port illegal"
  in
  let pfx = "used_" in
  let lp = String.length pfx in
  let used =
    List.filter_map
      (fun (n, p) ->
        if String.length n > lp && String.sub n 0 lp = pfx then Some (String.sub n lp (String.length n - lp), p) else None)
      outs
  in
  (* used_<port> -> class name and its field ports, from the default layout (the product's names) *)
  let classes =
    List.filter_map
      (fun (r : E.row) ->
        if r.E.cls.E.kind = E.Used
        then (
          let pn = Dec.port_name r.E.cls.E.name in
          Some (pn, (r.E.cls.E.name, List.map (fun (f, _) -> f, port (Printf.sprintf "f_%s_%c" pn f)) r.E.field_pos)))
        else None)
      (E.layout ~tw)
  in
  fun w ->
    d := Bits.of_int ~width:16 w;
    Cyclesim.cycle sim;
    let ill = Bits.to_int !illegal in
    let hot = List.filter_map (fun (pn, p) -> if Bits.to_int !p <> 0 then Some pn else None) used in
    match ill, hot with
    | 0, [ pn ] ->
      (match List.assoc_opt pn classes with
       | Some (name, fps) ->
         legal_view name
           (List.map
              (fun (f, p) ->
                ( f
                , match p with
                  | Some p -> Bits.to_int !p
                  | None -> -1 ))
              fps)
       | None -> { legal = true; cls = "used_" ^ pn ^ "(unknown)"; fields = [] })
    | 0, _ -> { legal = true; cls = "used_*=[" ^ String.concat "," hot ^ "]"; fields = [] }
    | _, [] -> illegal_view
    | _, _ -> { legal = false; cls = "used_*=[" ^ String.concat "," hot ^ "]"; fields = [] }

(* planted differences on the RTL side: layouts given to Decoder.circuit (README section 2) *)
let plant_layout plant ~tw =
  let l = E.layout ~tw in
  let on name f = List.map (fun (r : E.row) -> if r.E.cls.E.name = name then f r else r) l in
  let rename (r : E.row) n = { r with E.cls = { r.E.cls with E.name = n } } in
  match plant with
  | "plant_l" -> Some (on "SETD" (fun r -> { r with E.pred = E.True }))
  | "plant_h" ->
    Some
      (List.map
         (fun (r : E.row) ->
           match r.E.cls.E.name with
           | "EVTS" -> rename r "EVTC"
           | "EVTC" -> rename r "EVTS"
           | _ -> r)
         l)
  | "plant_f" ->
    Some
      (on "ALU" (fun r ->
         { r with E.field_pos = List.map (fun (c, p) -> if c = 'g' then c, (9, 1) else c, p) r.E.field_pos }))
  | _ -> None

type tally =
  { mutable n : int
  ; mutable l : int
  ; mutable h : int
  ; mutable f : int
  ; mutable first : int
  ; mutable detail : string
  }

let tally () = { n = 0; l = 0; h = 0; f = 0; first = -1; detail = "" }

let kind a b =
  if a.legal <> b.legal
  then Some 'L'
  else if a.cls <> b.cls
  then Some 'H'
  else if a.fields <> b.fields
  then Some 'F'
  else None

let note t w a b na nb =
  match kind a b with
  | None -> ()
  | Some k ->
    t.n <- t.n + 1;
    (match k with
     | 'L' -> t.l <- t.l + 1
     | 'H' -> t.h <- t.h + 1
     | _ -> t.f <- t.f + 1);
    if t.first < 0
    then (
      t.first <- w;
      t.detail <- Printf.sprintf "%s {%s} vs %s {%s}" na (show a) nb (show b))

let hex w = if w < 0 then "-" else Printf.sprintf "0x%04X" w
let bump tbl k = Hashtbl.replace tbl k (1 + Option.value ~default:0 (Hashtbl.find_opt tbl k))

let run plant tw =
  let rtl = rtl_view ~tw (plant_layout plant ~tw) in
  let rm = tally ()
  and em = tally ()
  and re = tally () in
  let n_m = ref 0
  and n_e = ref 0
  and n_r = ref 0 in
  let selfbad = ref 0
  and selffirst = ref (-1) in
  let agree = Hashtbl.create 32 in
  let info = Hashtbl.create 64 in
  for w = 0 to 0xFFFF do
    let m, minfo, selfok = model_view ~tw ~plant w in
    let e, einfo = enc_view ~tw w in
    let r = rtl w in
    if not selfok
    then (
      incr selfbad;
      if !selffirst < 0 then selffirst := w);
    if m.legal then incr n_m;
    if e.legal then incr n_e;
    if r.legal then incr n_r;
    note rm w r m "rtl" "model";
    note em w e m "enc" "model";
    note re w r e "rtl" "enc";
    if m.legal && kind r m = None && kind e m = None then bump agree m.cls;
    if (not m.legal) && not e.legal then bump info (einfo, minfo)
  done;
  Printf.printf "XCHECK tw%d legal words: model %d, enc %d, rtl %d (of 65536)\n%!" tw !n_m !n_e !n_r;
  List.iter
    (fun (name, t) ->
      Printf.printf "XCHECK tw%d %s words=%d L=%d H=%d F=%d first=%s\n" tw name t.n t.l t.h t.f (hex t.first);
      if t.first >= 0 then Printf.printf "XCHECK tw%d %s first-detail %s: %s\n" tw name (hex t.first) t.detail;
      check (t.n = 0) "tw%d %s: %d words differ (L %d, H %d, F %d), first %s %s" tw name t.n t.l t.h t.f (hex t.first)
        t.detail)
    [ "rtl-model", rm; "enc-model", em; "rtl-enc", re ];
  check (!selfbad = 0) "tw%d harness: the model class mapping differs from Decode.class_name on %d words (first %s)" tw
    !selfbad (hex !selffirst);
  List.iter
    (fun (r : E.row) ->
      if r.E.cls.E.kind = E.Used
      then (
        let n = Option.value ~default:0 (Hashtbl.find_opt agree r.E.cls.E.name) in
        Printf.printf "   cover tw%d %-10s %d words where R, E and M agree\n" tw r.E.cls.E.name n;
        check (n > 0) "tw%d coverage: no word of %s where all three views agree" tw r.E.cls.E.name))
    (E.layout ~tw);
  check (!n_m < 65536) "tw%d coverage: the model calls no word illegal" tw;
  List.iter
    (fun ((ei, mi), n) -> Printf.printf "XCHECK tw%d info illegal enc=%s model=%s words=%d\n" tw ei mi n)
    (List.sort compare (Hashtbl.fold (fun k v acc -> (k, v) :: acc) info []))

let () =
  let plant =
    match Sys.argv with
    | [| _ |] | [| _; "good" |] -> "good"
    | [| _; (("plant_l" | "plant_h" | "plant_f" | "plant_m") as p) |] -> p
    | _ ->
      prerr_endline "usage: xcheck_decode.exe [good|plant_l|plant_h|plant_f|plant_m]";
      exit 2
  in
  Printf.printf "== xcheck_decode %s\n%!" plant;
  List.iter (fun tw -> guard (Printf.sprintf "tw%d" tw) (fun () -> run plant tw)) [ 8; 7 ];
  Printf.printf "RESULT xcheck_decode %s: checks=%d failures=%d %s\n%!" plant !checks !failures
    (if !failures = 0 then "PASS" else "FAIL");
  exit (if !failures = 0 then 0 else 1)
