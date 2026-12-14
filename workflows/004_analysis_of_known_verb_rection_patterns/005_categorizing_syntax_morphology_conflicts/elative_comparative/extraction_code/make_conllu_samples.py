"""
Take random example sentences from el_comp.db for each pattern

    obl (elative) + xcomp   -> conflicting_01/el_comp_obl_xcomp.conllu
    obl (elative) + obl     -> conflicting_01/el_comp_obl_obl.conllu
    obl (elative) + obj     -> conflicting_01/el_comp_obl_obj.conllu
    obl (elative) + nsubj   -> conflicting_01/el_comp_obl_nsubj.conllu
    (the subfolder conflicting_01 is created next to this script if needed)

parse each sentence with EstNLTK's StanzaSyntaxTagger and write the parses in
the custom CoNLL format of layer_to_custom_conll():

    # sent_id = <sentence_id from the verb database>
    # text = <sentence>
    id  form  upostag  feats  head  deprel  CHECK/_

The last column is CHECK for the pattern members (member1 and member2 of every
occurrence of that pattern in the sentence) and _ for all other words.

Each database sentence is parsed as ONE sentence (EstNLTK's sentence splitter
is not used), so ids and heads run through the whole sentence. The pattern
members are found by their word forms (member1 directly followed by member2),
choosing the place nearest to the position stored in el_comp.db. A sentence in
which they cannot be found is reported and replaced by another random sentence.

Requires: estnltk, estnltk_neural (with its Stanza models) and conllu - the
same packages as layer_to_custom_conll().

Run, in the folder with el_comp.db:
    python make_conllu_samples.py
    python make_conllu_samples.py --seed 42      # the same random sentences every time
    python make_conllu_samples.py --n 50         # 50 sentences per file
"""
import argparse, os, random, sqlite3, time
from collections import defaultdict

# ---------------------------------------------------------------------------
# pattern name -> (member1_deprel, member1_case, member2_deprel)
PATTERNS = {
    "obl_xcomp": ("obl", "el", "xcomp"),
    "obl_obl":   ("obl", "el", "obl"),
    "obl_obj":   ("obl", "el", "obj"),
    "obl_nsubj": ("obl", "el", "nsubj"),
}
N_SENTENCES = 100
TARGET_VALUE = "CHECK"
STANZA_LAYER = "stanza_syntax"
OUT_DIR = "conflicting_01"   # subfolder (next to this script) for the .conllu files
# ---------------------------------------------------------------------------

HERE = os.path.dirname(os.path.abspath(__file__))


# --- EstNLTK -----------------------------------------------------------------

def make_tagger():
    from estnltk_neural.taggers import StanzaSyntaxTagger
    return StanzaSyntaxTagger(output_layer=STANZA_LAYER,
                              input_type="morph_analysis",
                              input_morph_layer="morph_analysis")


def parse(sentence_text, tagger):
    """EstNLTK Text with words, one sentence spanning all words, morph_extended
    and the Stanza syntax layer."""
    from estnltk import Text, Layer
    text = Text(sentence_text)
    text.tag_layer(["words"])
    sentences = Layer(name="sentences", attributes=(), text_object=text,
                      enveloping="words", ambiguous=False)
    sentences.add_annotation([w.base_span for w in text["words"]])
    text.add_layer(sentences)
    text.tag_layer(["morph_analysis"])
    tagger.tag(text)
    return text


def layer_to_custom_conll(text, layer, sentence_id, target_spans, target_value,
                          sentences_layer="sentences"):
    """layer_to_custom_conll() with several target words: every word whose
    (start, end) is in target_spans gets target_value in the last column."""
    from conllu.serializer import serialize_field

    CONLL_ATTRIBUTES = ["id", "form", "upostag", "feats", "head", "deprel"]

    convertable_layer = text[layer]
    layer_has_form = "form" in convertable_layer.attributes

    output = [f"# sent_id = {sentence_id}", f"# text = {text.text}"]

    # There is exactly one sentence
    sentence = text[sentences_layer][0]
    for word in sentence:
        annotation = convertable_layer.get(word.base_span).annotations[0]
        values = []
        for attr in CONLL_ATTRIBUTES:
            if attr == "form" and not layer_has_form:
                value = word.text
            else:
                value = annotation[attr]
            values.append(serialize_field(value))
        error = target_value if (word.start, word.end) in target_spans else "_"
        values.append(serialize_field(error))
        output.append("\t".join(values))

    # Empty line after sentence
    output.append("")
    return "\n".join(output)


# --- finding the pattern members ---------------------------------------------

def locate(words, member1, member2, member1_loc):
    """Index of member1 in words such that member2 follows it directly; if the
    pair occurs more than once, the one nearest to member1_loc (1-based) wins.
    None if not found."""
    cand = [i for i in range(len(words) - 1) if words[i] == member1 and words[i + 1] == member2]
    if not cand:
        return None
    return min(cand, key=lambda i: abs(i - (member1_loc - 1)))


# --- main --------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(HERE, "el_comp.db"))
    ap.add_argument("--n", type=int, default=N_SENTENCES, help="sentences per file")
    ap.add_argument("--seed", type=int, help="random seed (to get the same sentences again)")
    ap.add_argument("--patterns", nargs="+", choices=list(PATTERNS), default=list(PATTERNS))
    args = ap.parse_args()
    seed = args.seed if args.seed is not None else random.randrange(1_000_000)
    rng = random.Random(seed)
    t0 = time.time()

    out_dir = os.path.join(HERE, OUT_DIR)
    os.makedirs(out_dir, exist_ok=True)
    con = sqlite3.connect(args.db)
    print("Loading the Stanza syntax tagger ...", flush=True)
    tagger = make_tagger()

    for name in args.patterns:
        d1, c1, d2 = PATTERNS[name]
        # all occurrences of the pattern, grouped by sentence
        by_sentence = defaultdict(list)
        texts = {}
        for sid, m1, m2, l1, sent in con.execute("""
                SELECT o.sentence_id, o.member1, o.member2, o.member1_loc, o.sentence
                FROM occurrences o JOIN combinations c USING (combination_id)
                WHERE c.member1_deprel = ? AND c.member1_case = ? AND c.member2_deprel = ?
                ORDER BY o.sentence_id, o.member1_loc""", (d1, c1, d2)):
            by_sentence[sid].append((m1, m2, l1))
            texts[sid] = sent
        sids = sorted(by_sentence)
        rng.shuffle(sids)
        print(f"{name}: {len(sids)} sentences with the pattern", flush=True)

        blocks, skipped = [], []
        for sid in sids:
            if len(blocks) == args.n:
                break
            if not texts[sid]:
                skipped.append((sid, "no sentence text"))
                continue
            text = parse(texts[sid], tagger)
            words = list(text["sentences"][0])
            forms = [w.text for w in words]
            spans, missing = set(), []
            for m1, m2, l1 in by_sentence[sid]:
                i = locate(forms, m1, m2, l1)
                if i is None:
                    missing.append(f"{m1} {m2}")
                else:
                    spans.add((words[i].start, words[i].end))
                    spans.add((words[i + 1].start, words[i + 1].end))
            if missing:
                skipped.append((sid, "members not found: " + "; ".join(missing)))
                continue
            blocks.append(layer_to_custom_conll(text, STANZA_LAYER, sid, spans, TARGET_VALUE))
            if len(blocks) % 10 == 0:
                print(f"   {len(blocks)}/{args.n} sentences ({time.time()-t0:.0f} s)", flush=True)

        out_path = os.path.join(out_dir, f"el_comp_{name}.conllu")
        with open(out_path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(blocks) + ("\n" if blocks else ""))
        for sid, why in skipped:
            print(f"   skipped sentence {sid}: {why}")
        if len(blocks) < args.n:
            print(f"   NOTE: only {len(blocks)} usable sentences for {name}")
        print(f"   {len(blocks)} sentences written to {OUT_DIR}/{os.path.basename(out_path)}", flush=True)

    con.close()
    print(f"Done ({time.time()-t0:.0f} s). Random seed {seed}; "
          f"use --seed {seed} to get the same sentences.")


if __name__ == "__main__":
    main()
