(* Consistency check between the two front ends (brief 06 §2.4 last bullet): Contract F applied to
   the write log of a run must equal Contract P's actions of the same run projected to order.

   Matching rule: P's actions (in issue-cycle order, each tagged with frame and MOSI byte position)
   and F's entries are walked together. A Logged F entry must equal the next P action (frame, pos,
   action). An Unconfirmed or Unknown F entry either equals the next P action or corresponds to a P
   refusal recorded at the same (frame, pos) (MARK refused at its action point; ARM or RECCLOSE
   refused when MISO byte 1 was not clocked). Every P action must be matched, F must report no
   warning, and P must have dropped no action. *)

open Types

type p_item = { cycle : int; frame : int; pos : int; action : action }

let project (events : (int * Chip.event) list) =
  List.filter_map
    (function
      | cycle, Chip.Action { frame; pos; action } -> Some { cycle; frame; pos; action }
      | _ -> None)
    events

let refusals events =
  List.filter_map
    (function _, Chip.Refused { frame; pos; _ } -> Some (frame, pos) | _ -> None)
    events

let check ~(p_events : (int * Chip.event) list) ~(f : Frames.result) : (int, string) result =
  let refused = refusals p_events in
  let show_p (p : p_item) = Printf.sprintf "P[c=%d f=%d pos=%d %s]" p.cycle p.frame p.pos (string_of_action p.action) in
  let rec go n (ps : p_item list) (es : Frames.entry list) =
    match ps, es with
    | [], [] -> Ok n
    | p :: _, [] -> Error ("P action not in F: " ^ show_p p)
    | ps, e :: es' ->
      let same p = p.frame = e.frame && p.pos = e.pos && p.action = e.action in
      (match ps with
       | p :: ps' when same p -> go (n + 1) ps' es'
       | _ when e.basis <> Frames.Logged && List.mem (e.frame, e.pos) refused -> go n ps es'
       | p :: _ -> Error (Printf.sprintf "F entry %s does not match %s" (Frames.string_of_entry e) (show_p p))
       | [] -> Error ("F entry not in P: " ^ Frames.string_of_entry e))
  in
  let dropped = List.filter (function _, Chip.Dropped _ -> true | _ -> false) p_events in
  match f.warnings, dropped with
  | (fr, w) :: _, _ -> Error (Printf.sprintf "F warning in frame %d: %s" fr w)
  | [], (c, e) :: _ -> Error (Printf.sprintf "P dropped an action at cycle %d: %s" c (Chip.string_of_event e))
  | [], [] -> go 0 (project p_events) f.entries

(* Drive the items through Contract P, convert the resulting write log with Contract F, compare. *)
let run_and_check ?timing build ~status items =
  let r = Drive.run ?timing build ~status items in
  let f = Frames.convert build (Drive.log_of r) in
  (r, f, check ~p_events:r.events ~f)
