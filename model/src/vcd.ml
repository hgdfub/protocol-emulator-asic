(* 1-bit scalar VCD export of named pins (BRIEF "Interface"). One sample per model step; time advances by
   period_ns per sample (20 ns: 50 MHz). Only value changes are written after the initial $dumpvars.
   A pin function returns 0 or 1, or a negative value for x (unknown): the model's outputs are written as x
   while the model marks them invalid, after a host error until the next chip reset (isa 1.1, 6.2.3). *)

type t = {
  period_ns : int;
  pins : (string * (int -> Model.outputs -> int)) list;
  ids : string array;
  mutable last : int array option;
  mutable n : int;
  buf : Buffer.t;   (* value-change section *)
}

let bit v i = (v lsr i) land 1

(* the 13 synchronized inputs, named after the model's input V (v_...) or M (m_...), not after the pads: the
   model's inputs are 2 cycles after the pads (isa 1.5); and the R1 pad set under the pad names *)
let input_pins prefix : (string * (int -> Model.outputs -> int)) list =
  List.init 5 (fun i -> (Printf.sprintf "%s_ui_in_%d" prefix i, fun v _ -> bit v i))
  @ List.init 8 (fun j -> (Printf.sprintf "%s_uio_in_%d" prefix j, fun v _ -> bit v (5 + j)))

let out f = fun _ (o : Model.outputs) -> if o.valid then f o else -1

let output_pins : (string * (int -> Model.outputs -> int)) list =
  List.init 7 (fun k -> (Printf.sprintf "uo_out_%d" k, out (fun o -> bit o.uo_out k)))
  @ List.init 8 (fun j -> (Printf.sprintf "uio_out_%d" j, out (fun o -> bit o.uio_out j)))
  @ List.init 8 (fun j -> (Printf.sprintf "uio_oe_%d" j, out (fun o -> bit o.uio_oe j)))

let default_pins = input_pins "v" @ output_pins

(* identifier codes from the printable range '!' .. '~' *)
let ident k =
  let rec go k acc = let acc = String.make 1 (Char.chr (33 + (k mod 94))) ^ acc in if k < 94 then acc else go ((k / 94) - 1) acc in
  go k ""

(* inputs: `V (default) or `M, the name of what the caller passes as v to [sample] *)
let create ?(period_ns = 20) ?(inputs : [ `V | `M ] = `V) ?pins () =
  let pins =
    match pins with Some p -> p | None -> input_pins (match inputs with `V -> "v" | `M -> "m") @ output_pins
  in
  { period_ns; pins; ids = Array.of_list (List.mapi (fun k _ -> ident k) pins); last = None; n = 0;
    buf = Buffer.create 4096 }

let sample t ~v (o : Model.outputs) =
  let vals = Array.of_list (List.map (fun (_, f) -> let x = f v o in if x < 0 then -1 else x land 1) t.pins) in
  let str x = if x < 0 then "x" else string_of_int x in
  (match t.last with
   | None ->
     Buffer.add_string t.buf "#0\n$dumpvars\n";
     Array.iteri (fun k x -> Buffer.add_string t.buf (Printf.sprintf "%s%s\n" (str x) t.ids.(k))) vals;
     Buffer.add_string t.buf "$end\n"
   | Some prev ->
     let changes = ref [] in
     Array.iteri (fun k x -> if x <> prev.(k) then changes := Printf.sprintf "%s%s\n" (str x) t.ids.(k) :: !changes) vals;
     if !changes <> [] then begin
       Buffer.add_string t.buf (Printf.sprintf "#%d\n" (t.n * t.period_ns));
       List.iter (Buffer.add_string t.buf) (List.rev !changes)
     end);
  t.last <- Some vals;
  t.n <- t.n + 1

let contents t =
  let h = Buffer.create 1024 in
  Buffer.add_string h "$version protoemu reference model (WP7) $end\n";
  Buffer.add_string h "$timescale 1ns $end\n$scope module protoemu $end\n";
  List.iteri (fun k (name, _) -> Buffer.add_string h (Printf.sprintf "$var wire 1 %s %s $end\n" t.ids.(k) name)) t.pins;
  Buffer.add_string h "$upscope $end\n$enddefinitions $end\n";
  Buffer.add_buffer h t.buf;
  Buffer.contents h
