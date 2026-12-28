(* Regenerates the two tables of isa §5.2 (bitmap table and bit grid) from the encoding module at TW = 8
   (hw/README.md section 12 (a)). Prints them to stdout, one empty line between; exit 0. *)
module E = Protoemu_isa.Encoding

let () =
  let tw = 8 in
  let layout = E.layout ~tw in
  let n = List.length layout in
  let words = Array.make n 0 and lo = Array.make n (-1) and hi = Array.make n (-1) in
  let index = Hashtbl.create 64 in
  List.iteri (fun k (r : E.row) -> Hashtbl.replace index r.E.cls.E.name k) layout;
  for w = 0 to 0xFFFF do
    match E.decode ~tw w with
    | None -> ()
    | Some (c, _) ->
      let k = Hashtbl.find index c.E.name in
      words.(k) <- words.(k) + 1;
      if lo.(k) < 0 then lo.(k) <- w;
      hi.(k) <- w
  done;
  print_endline
    "| # | Class | Kind | Pattern (bit 15 … bit 0) | Predicate (§5.7) | Words | Share | Legal words |";
  print_endline "|---|---|---|---|---|---|---|---|";
  List.iteri
    (fun k (r : E.row) ->
      let width f = snd (E.field_pos r f) in
      let reserved = r.E.cls.E.kind = E.Reserved in
      let range =
        if words.(k) = 0 then "none"
        else if lo.(k) = hi.(k) then Printf.sprintf "0x%04X" lo.(k)
        else Printf.sprintf "0x%04X–0x%04X" lo.(k) hi.(k)
      in
      Printf.printf "| %d | %s | %s | `%s` | %s | %d | %.4f%% | %s |\n" (k + 1) r.E.cls.E.name
        (if reserved then "reserved" else "used")
        r.E.cls.E.pattern
        (E.render ~width r.E.pred)
        words.(k)
        (100. *. float_of_int words.(k) /. 65536.)
        (if reserved then "(" ^ range ^ ")" else range))
    layout;
  print_endline "";
  print_string "| # | Class |";
  for b = 15 downto 0 do Printf.printf " %d |" b done;
  print_newline ();
  print_string "|---|---|";
  for _ = 15 downto 0 do print_string "---|" done;
  print_newline ();
  List.iteri
    (fun k (r : E.row) ->
      Printf.printf "| %d | %s |" (k + 1) r.E.cls.E.name;
      String.iter (fun ch -> Printf.printf " %c |" ch) r.E.cls.E.pattern;
      print_newline ())
    layout
