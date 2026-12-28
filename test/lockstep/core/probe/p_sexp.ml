(* Core.Variant.sexp_of_t alone *)
let name v = Base.Sexp.to_string (Protoemu_rtl.Core.Variant.sexp_of_t v)
