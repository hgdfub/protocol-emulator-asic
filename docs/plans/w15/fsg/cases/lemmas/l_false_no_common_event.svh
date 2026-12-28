// Case 2026-12-28: a false lemma. "Two checked pins never have a model event in the same cycle": SETV, SETD and SETX
// take a mask of vpins, so one instruction changes two pins at once.
always @(*) if (chk_q[0] && chk_q[1]) assert (!(ev[0] && ev[1]));
