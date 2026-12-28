(* Tape corruptions for the red cases of WP8a (author's minimum examples, chosen by the author, not by the
   design v1 6.2 seed): each returns a new word array, the input is not changed.
   - flip_cp_bit w t ~k ~bit: MISR[bit] of the k-th checkpoint of tape t (tape order, the forced one included;
     MISR[31:16] is word 1 of the record, MISR[15:0] word 2, tape.md 5.6)
   - drop_record w t ~widx: removes the whole record that starts at word widx
   - move_op w t ~k ~by: the k-th HOST_OP of tape t moves by [by] cycles: its interval changes by [by] and the
     interval of the next timed record changes by -by, so every later record keeps its cycle; a scheduled
     CHECKPOINT (no interval) before the next timed record ends the compensation. *)

let flip_cp_bit (w : int array) (t : Tape.tape) ~(k : int) ~(bit : int) : int array =
  if bit < 0 || bit > 31 then invalid_arg "Corrupt.flip_cp_bit: bit 0-31";
  let cp = List.nth t.Tape.cps k in
  let w' = Array.copy w in
  let i = if bit >= 16 then cp.Tape.widx + 1 else cp.Tape.widx + 2 in
  w'.(i) <- w'.(i) lxor (1 lsl (bit land 15));
  w'

let drop_record (w : int array) (t : Tape.tape) ~(widx : int) : int array =
  match List.find_opt (fun (r : Tape.recinfo) -> r.Tape.r_widx = widx) t.Tape.recs with
  | None -> invalid_arg (Printf.sprintf "Corrupt.drop_record: no record starts at word %d" widx)
  | Some r -> Array.append (Array.sub w 0 widx) (Array.sub w (widx + r.Tape.r_len) (Array.length w - widx - r.Tape.r_len))

(* the word that holds a timed record's interval, and the interval's width in bits *)
let interval_word (r : Tape.recinfo) =
  match r.Tape.r_kind with
  | "SHORT_PIN" -> Some (r.Tape.r_widx, 11)
  | "LONG_PIN" | "PAIR" | "OVERFLOW" | "TAPE_END" -> Some (r.Tape.r_widx + 1, 16)
  | "HOST_OP" | "MARK" -> Some (r.Tape.r_widx + 2, 16)
  | _ -> None

let add_interval w (i, width) d =
  let mask = (1 lsl width) - 1 in
  let iv = (w.(i) land mask) + d in
  if iv < 0 || iv > mask then invalid_arg "Corrupt.move_op: interval out of range";
  w.(i) <- (w.(i) land lnot mask) lor iv

let move_op (w : int array) (t : Tape.tape) ~(k : int) ~(by : int) : int array =
  let hosts = List.filter (fun (r : Tape.recinfo) -> r.Tape.r_kind = "HOST_OP") t.Tape.recs in
  let h = List.nth hosts k in
  let w' = Array.copy w in
  (match interval_word h with Some iw -> add_interval w' iw by | None -> ());
  let rec next = function
    | [] -> ()
    | (r : Tape.recinfo) :: rest ->
      if r.Tape.r_widx <= h.Tape.r_widx then next rest
      else if r.Tape.r_kind = "CHECKPOINT" then ()
      else (match interval_word r with Some iw -> add_interval w' iw (-by) | None -> next rest)
  in
  next t.Tape.recs;
  w'
