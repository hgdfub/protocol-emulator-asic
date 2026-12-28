(** Variant_policy (W7-HDX, role 乙, 2026-12-12; docs/plans/w4-i/diff/README.md section 9): which members of
    [Protoemu_rtl.Host_if.Variant.planted] are not planted defects. The bench runs them but does not count them as
    mutants: each must be SAME on the set (a reference form equal to the good build), and every other member must be
    killed. Kept out of [Hifdiff] so that the stated stub and the earlier implementations, which replace
    hifdiff.ml and stims.ml in the red steps, build unchanged. *)

(** (name, reason) of every planted variant that is not a defect *)
val excluded : (string * string) list

val is_excluded : string -> bool

(** [defects names] = [names] without the excluded ones, order kept *)
val defects : string list -> string list
