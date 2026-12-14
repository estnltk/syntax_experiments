"""
Make CoNLL files from the non-conflicting databases with the SAME verbs in the
SAME quantities as in the conflicting files made by make_conllu_samples.py:

    conflicting_01/el_comp_obl_xcomp.conllu + el_obl_xcomp.db -> non_conflicting_01/el_obl_xcomp.conllu
    conflicting_01/el_comp_obl_obl.conllu   + el_obl_obl.db   -> non_conflicting_01/el_obl_obl.conllu
    conflicting_01/el_comp_obl_obj.conllu   + el_obl_obj.db   -> non_conflicting_01/el_obl_obj.conllu
    conflicting_01/el_comp_obl_nsubj.conllu + el_obl_nsubj.db -> non_conflicting_01/el_obl_nsubj.conllu

How it works, for each pattern:
  1. The sent_ids of the conflicting file are looked up in el_comp.db to get the
     verb (+ verb compound) that the pattern members depend on, and the number
     of sentences per verb is counted (e.g. jääma 27, pidama 12, ...).
  2. For every verb, that many random sentences are taken from the
     non-conflicting database, from occurrences of the same verb + compound.
     Sentences that are in any conflicting_01 file are not used, nor sentences
     in which the pattern occurs with two different verbs.
  3. Each sentence is parsed with Stanza and written in the same format as the
     conflicting files (last column CHECK for the pattern members).
If a verb has too few sentences in the non-conflicting database, it gets as
many as there are; the shortfall is reported. With --fill the file is topped
up to the same number of sentences with random sentences of verbs that are NOT
in the conflicting file (so the counts of the matched verbs stay exact).

Next to each .conllu file a <name>_verbs.csv lists, per verb, the number of
sentences in the conflicting and in the new file.

Requires make_conllu_samples.py in the same folder (parsing and CoNLL output
are taken from there), and the same packages: estnltk, estnltk_neural, conllu.

Run, in the folder with the databases:
    python make_conllu_matched.py
    python make_conllu_matched.py --fill         # top up to the same size
    python make_conllu_matched.py --seed 42      # the same random sentences every time
"""
import argparse, csv, os, random, re, sqlite3, time
from collections import Counter, defaultdict

from make_conllu_samples import (make_tagger, parse, layer_to_custom_conll, locate,
                                 STANZA_LAYER, TARGET_VALUE, OUT_DIR as CONFLICTING_DIR)

# ---------------------------------------------------------------------------
# pattern name -> (conflicting file, non-conflicting database, member2_deprel)
PATTERNS = {
    "el_obl_xcomp": ("el_comp_obl_xcomp.conllu", "el_obl_xcomp.db", "xcomp"),
    "el_obl_obl":   ("el_comp_obl_obl.conllu",   "el_obl_obl.db",   "obl"),
    "el_obl_obj":   ("el_comp_obl_obj.conllu",   "el_obl_obj.db",   "obj"),
    "el_obl_nsubj": ("el_comp_obl_nsubj.conllu", "el_obl_nsubj.db", "nsubj"),
}
CONFLICT_DB = "el_comp.db"
OUT_DIR = "non_conflicting_01"
# ---------------------------------------------------------------------------

HERE = os.path.dirname(os.path.abspath(__file__))


def verb_label(verb, compound):
    return f"{compound} {verb}" if compound else verb


def sent_ids_in(path):
    with open(path, encoding="utf-8") as f:
        return [int(x) for x in re.findall(r"^# sent_id = (\d+)\s*$", f.read(), re.M)]


def occurrences_by_sentence(con, member2_deprel=None):
    """sentence_id -> list of (member1, member2, member1_loc, verb label), and
    sentence_id -> sentence text."""
    sql = """SELECT o.sentence_id, o.member1, o.member2, o.member1_loc, c.verb,
                    COALESCE(c.verb_compound, ''), o.sentence
             FROM occurrences o JOIN combinations c USING (combination_id)
             WHERE c.member1_deprel = 'obl' AND c.member1_case = 'el'"""
    params = ()
    if member2_deprel:
        sql += " AND c.member2_deprel = ?"
        params = (member2_deprel,)
    by_sentence, texts = defaultdict(list), {}
    for sid, m1, m2, l1, verb, comp, sent in con.execute(sql + " ORDER BY o.sentence_id, o.member1_loc", params):
        by_sentence[sid].append((m1, m2, l1, verb_label(verb, comp)))
        texts[sid] = sent
    return by_sentence, texts


def to_conll(sid, text_str, occs, tagger):
    """CoNLL block for a sentence, or None if the members cannot be found."""
    if not text_str:
        return None
    text = parse(text_str, tagger)
    words = list(text["sentences"][0])
    forms = [w.text for w in words]
    spans = set()
    for m1, m2, l1, _ in occs:
        i = locate(forms, m1, m2, l1)
        if i is None:
            return None
        spans.add((words[i].start, words[i].end))
        spans.add((words[i + 1].start, words[i + 1].end))
    return layer_to_custom_conll(text, STANZA_LAYER, sid, spans, TARGET_VALUE)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fill", action="store_true",
                    help="top up to the size of the conflicting file with other verbs")
    ap.add_argument("--seed", type=int, help="random seed (to get the same sentences again)")
    ap.add_argument("--patterns", nargs="+", choices=list(PATTERNS), default=list(PATTERNS))
    args = ap.parse_args()
    seed = args.seed if args.seed is not None else random.randrange(1_000_000)
    rng = random.Random(seed)
    t0 = time.time()

    conf_dir = os.path.join(HERE, CONFLICTING_DIR)
    out_dir = os.path.join(HERE, OUT_DIR)
    os.makedirs(out_dir, exist_ok=True)

    # sentences used in any conflicting file are not used again
    all_conf_sids = set()
    for conf_file, _, _ in PATTERNS.values():
        p = os.path.join(conf_dir, conf_file)
        if os.path.exists(p):
            all_conf_sids.update(sent_ids_in(p))

    conflict_con = sqlite3.connect(os.path.join(HERE, CONFLICT_DB))
    print("Loading the Stanza syntax tagger ...", flush=True)
    tagger = make_tagger()

    for name in args.patterns:
        conf_file, db_file, d2 = PATTERNS[name]
        conf_path = os.path.join(conf_dir, conf_file)
        if not os.path.exists(conf_path):
            print(f"{name}: {CONFLICTING_DIR}/{conf_file} not found, skipped")
            continue

        # 1) verb quotas from the conflicting file
        conf_occ, _ = occurrences_by_sentence(conflict_con, d2)
        quota = Counter()
        conf_sids = sent_ids_in(conf_path)
        for sid in conf_sids:
            if sid in conf_occ:
                quota[conf_occ[sid][0][3]] += 1     # verb of the first occurrence
            else:
                print(f"   WARNING: sent_id {sid} of {conf_file} not found in {CONFLICT_DB}")
        print(f"{name}: {len(conf_sids)} sentences, {len(quota)} verbs in {conf_file}", flush=True)

        # 2) candidate sentences per verb in the non-conflicting database
        con = sqlite3.connect(os.path.join(HERE, db_file))
        occ, texts = occurrences_by_sentence(con)
        con.close()
        # only sentences whose pattern occurrences all belong to ONE verb, so
        # that every sentence counts for exactly one verb
        by_verb = defaultdict(list)
        for sid, items in occ.items():
            verbs = {it[3] for it in items}
            if sid not in all_conf_sids and len(verbs) == 1:
                by_verb[verbs.pop()].append(sid)
        for v in by_verb:
            by_verb[v].sort()
            rng.shuffle(by_verb[v])

        chosen = {}           # sid -> (verb, conll block)
        got = Counter()

        def take(verb, k):
            for sid in by_verb.get(verb, []):
                if got[verb] >= k:
                    break
                if sid in chosen:
                    continue
                block = to_conll(sid, texts[sid], occ[sid], tagger)
                if block is None:
                    print(f"   skipped sentence {sid}: members not found")
                    continue
                chosen[sid] = (verb, block)
                got[verb] += 1
                if len(chosen) % 10 == 0:
                    print(f"   {len(chosen)} sentences ({time.time()-t0:.0f} s)", flush=True)

        # 3) same verbs, same counts
        for verb, k in sorted(quota.items(), key=lambda x: (-x[1], x[0])):
            take(verb, k)
        short = {v: (k, got[v]) for v, k in quota.items() if got[v] < k}
        missing = sum(k - g for k, g in short.values())

        # optional top-up with verbs that are not in the conflicting file
        if args.fill and missing:
            others = sorted(v for v in by_verb if v not in quota)
            pool = [(sid, v) for v in others for sid in by_verb[v]]
            rng.shuffle(pool)
            filled = 0
            for sid, v in pool:
                if filled == missing:
                    break
                if sid in chosen:
                    continue
                block = to_conll(sid, texts[sid], occ[sid], tagger)
                if block is None:
                    continue
                chosen[sid] = (v, block)
                got[v] += 1
                filled += 1

        # 4) write (sentences in random order) and the verb table
        blocks = [b for _, b in chosen.values()]
        rng.shuffle(blocks)
        out_path = os.path.join(out_dir, f"{name}.conllu")
        with open(out_path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(blocks) + ("\n" if blocks else ""))
        csv_path = os.path.join(out_dir, f"{name}_verbs.csv")
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["verb", "conflicting", "non_conflicting"])
            for v in sorted(set(quota) | set(got), key=lambda v: (-quota[v], -got[v], v)):
                w.writerow([v, quota[v], got[v]])

        for v, (k, g) in sorted(short.items()):
            print(f"   {v}: wanted {k}, available {g}")
        print(f"   {len(blocks)} sentences written to {OUT_DIR}/{name}.conllu"
              + (f" ({missing} short of {len(conf_sids)}"
                 + (", topped up with other verbs)" if args.fill else "; use --fill to top up)")
                 if missing else ""), flush=True)

    conflict_con.close()
    print(f"Done ({time.time()-t0:.0f} s). Random seed {seed}; "
          f"use --seed {seed} to get the same sentences.")


if __name__ == "__main__":
    main()
