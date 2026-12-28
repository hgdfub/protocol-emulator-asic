(* Instruction decoder generated from the single-source encoding module hw/isa (isa §5.2, §5.7, §5.9;
   W4 plan 定9; hw/README.md section 11.1). No bit position of the instruction word is written here:
   every row matcher, predicate and field slice comes from [Encoding.layout] through the gate
   interpreter [Encoding.Gates].

   [create ?layout ~tw d]:
     used     for each row of kind Used, in layout order: (class name, Gates.member row d)
     illegal  NOT (OR of every used signal): the illegal-word detector of isa §5.7 (reserved rows,
              predicate failures and words in no row are all illegal)
     field    [field name f] = Gates.field row f d for a used row
   [layout] defaults to [Encoding.layout ~tw]; any other layout is a test input (planted defects in
   test/rtl/decoder). [circuit] wraps [create] in the combinational circuit protoemu_decoder: input d,
   outputs illegal, used_<row> and f_<row>_<letter> (<row> = [port_name] of the class name). *)

open! Base
open Hardcaml
open Signal
module E = Protoemu_isa.Encoding
module G = E.Gates (Signal)

type t =
  { illegal : Signal.t
  ; used : (string * Signal.t) list
  ; field : string -> char -> Signal.t
  }

let is_used (r : E.row) =
  match r.cls.kind with
  | E.Used -> true
  | E.Reserved -> false
;;

let create ?layout ~tw d =
  if width d <> 16 then Stdlib.invalid_arg (Printf.sprintf "Decoder.create: d of width %d, not 16" (width d));
  let layout = Option.value layout ~default:(E.layout ~tw) in
  let rows = List.filter layout ~f:is_used in
  if List.is_empty rows then Stdlib.invalid_arg "Decoder.create: no used row";
  let used = List.map rows ~f:(fun (r : E.row) -> r.cls.name, G.member r d) in
  let illegal = ~:(reduce ~f:( |: ) (List.map used ~f:snd)) in
  let field name f =
    match List.find rows ~f:(fun (r : E.row) -> String.equal r.cls.name name) with
    | Some r -> G.field r f d
    | None -> Stdlib.invalid_arg ("Decoder.field: no used row " ^ name)
  in
  { illegal; used; field }
;;

(* port name of a row: the class name in lower case, any character other than a-z, 0-9 replaced by '_' *)
let port_name name =
  String.map (String.lowercase name) ~f:(fun ch -> if Char.is_alphanum ch then ch else '_')
;;

let circuit ?layout ~tw () =
  let d = input "d" 16 in
  let t = create ?layout ~tw d in
  let layout = Option.value layout ~default:(E.layout ~tw) in
  let fields =
    List.concat_map (List.filter layout ~f:is_used) ~f:(fun (r : E.row) ->
      List.map r.field_pos ~f:(fun (f, _) ->
        output (Printf.sprintf "f_%s_%c" (port_name r.cls.name) f) (t.field r.cls.name f)))
  in
  Circuit.create_exn
    ~name:"protoemu_decoder"
    ((output "illegal" t.illegal :: List.map t.used ~f:(fun (n, s) -> output ("used_" ^ port_name n) s))
     @ fields)
;;
