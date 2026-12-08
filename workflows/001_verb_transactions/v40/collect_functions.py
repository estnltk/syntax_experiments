import sys
import sqlite3
from data_helpers.utils import ListUtils
from data_helpers.syntax_graph import SyntaxGraph
from html import escape


class DbMethods:
    """
    Class for creating and storing data in sqlite database
    """

    _cursor = None
    _connection = None

    _DB_NAME = None
    _TABLE1_NAME = None
    _TABLE2_NAME = None

    def __init__(self, db_file_name, table1_name, table2_name):
        self._TABLE1_NAME = table1_name
        self._TABLE2_NAME = table2_name
        self._DB_NAME = db_file_name
        self._connection = sqlite3.connect(db_file_name)  #
        self._cursor = self._connection.cursor()

    """
     functions to save script specific data to sqlite data tables
    """

    def prep_coll_db(self, do_truncate=True):
        self._cursor.execute(
            "CREATE TABLE IF NOT EXISTS collections_processed"
            " (tablename text, lastcollection integer);"
        )

        self._cursor.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS collections_processed_uniq"
            " ON collections_processed(tablename);"
        )

        # tsv failist lugemise korral loome tabeli alati nullist
        self._cursor.execute(
            "INSERT INTO collections_processed VALUES (?,?)"
            " ON CONFLICT(tablename) DO UPDATE SET lastcollection=?;",
            (
                self._TABLE1_NAME,
                0,
                0,
            ),
        )

        self._cursor.execute(
            "CREATE TABLE IF NOT EXISTS transaction_head"
            " (`id` INTEGER PRIMARY KEY AUTOINCREMENT,"
            " `sentence_id` int,"
            " `text_id` int,"
            " `sent_idx` int,"
            " `loc` int,"
            " `verb` text,"
            " `verb_compound` text,"
            " `form` text,"
            " `deprel` text,"
            " `feats` text,"
            " `phrase` text,"
            "`polarity` text,"
            "`voice` text,"
            "`mood` text,"
            "`time` text,"
            "`morphosyntax_agreement` int);"
        )
        self._cursor.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS transaction_head_uniq"
            " ON transaction_head(sentence_id, loc);"
        )

        self._cursor.execute(
            "CREATE TABLE IF NOT EXISTS `transaction_row`"
            " (`id` INTEGER PRIMARY KEY AUTOINCREMENT,"
            " `head_id` int,"
            " `loc` int,"
            " `loc_rel` int,"
            " `deprel` text,"
            " `form` text,"
            " `lemma` text,"
            " `adposition` text,"
            " `adposition_type` text,"
            " `adposition_loc` int,"
            " `feats` text,"
            " `parent_loc` int,"
            " `pos` text);"
        )

        if do_truncate:
            self._cursor.execute("DELETE FROM `transaction_head` WHERE 1;")
            self._cursor.execute("DELETE FROM `transaction_row` WHERE 1;")

        self._connection.commit()

    def save_coll_to_db(self, data, lastcollection):

        transaction_heads = []
        transactions = []
        for head in data:
            transaction_heads.append(
                (
                    head["sentence_id"],
                    head["text_id"],
                    head["sent_idx"],
                    head["loc"],
                    head["verb"],
                    head["verb_compound"],
                    head["form"],
                    head["deprel"],
                    head["feats"], # feats
                    head["phrase"],
                    head["polarity"],
                    head["voice"],
                    head["mood"],
                    head["time"],
                    head["morphosyntax_agreement"],
                )
            )
            for tr in head["members"]:
                transactions.append(
                    (
                        head["sentence_id"],
                        head["loc"],
                        tr["loc"],
                        tr["loc_rel"],
                        tr["deprel"],
                        tr["form"],
                        tr["lemma"],
                        tr["adposition"],
                        tr["adposition_type"],
                        tr["adposition_loc"],
                        tr["pos"],
                        tr["feats"],
                        tr["parent_loc"],
                    )
                )

        self._cursor.executemany(
            "INSERT INTO `transaction_head` ("
            " sentence_id,"
            " text_id,"
            " sent_idx,"
            " loc,"
            " verb,"
            " verb_compound,"
            " form,"
            " deprel,"
            " feats,"
            " phrase,"
            " polarity,"
            " voice,"
            " mood,"
            " time,"
            " morphosyntax_agreement"
            ")"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?,?,?,?,?,?);",
            transaction_heads,
        )

        self._cursor.executemany(
            "INSERT INTO `transaction_row` ("
            " head_id,"
            " loc,"
            " loc_rel,"
            " deprel,"
            " form,"
            " lemma,"
            " adposition,"
            " adposition_type,"
            " adposition_loc,"
            " pos,"
            " feats,"
            " parent_loc"
            ")"
            "VALUES ("
            "(SELECT `id` FROM `transaction_head`  WHERE"
            " `sentence_id` = ? AND `loc` = ?),"
            "?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
            transactions,
        )

        self._connection.commit()
        eprint(
            "andmebaasi salvestatud kollokatsioonid kollektsioonidest:"
            f" 0 - {lastcollection}"
        )

    def index_fields(self):
        indexesQ = []
        for field in ("verb", "verb_compound", "feats", "deprel"): # feats oli extended feats asemel
            direction = "ASC" if field not in ["count"] else "DESC"
            indexesQ.append(
                f'CREATE INDEX IF NOT EXISTS "`transaction_head_{field}`"'
                f' ON transaction_head("`{field}`" {direction});'
            )
        for q in indexesQ:
            self._cursor.execute(q)

        for field in ("head_id", "deprel"):
            direction = "ASC" if field not in ["count"] else "DESC"
            indexesQ.append(
                f'CREATE INDEX IF NOT EXISTS "`transaction_{field}`"'
                f' ON `transaction_row`("`{field}`" {direction});'
            )
        for q in indexesQ:
            self._cursor.execute(q)

        self._connection.commit()


def eprint(*args, **kwargs):
    print(*args, file=sys.stdout, **kwargs)


def extract_something(sent_tuple, collection_id, text_id,sentence_id, data, draw_tree=False, display_trees=False, layer="morphosyntax"):
    """
    Collects custom data from text layers
    One sentence per text.
    # text should contain following layers:
    * v172_stanza_syntax  - Stanza märgendus
    * morph_analysis
    """

    deprels_to_ignore = [
        "punct",
        "conj",
        "mark",
        "cc",
        "parataxis",
        "discourse",
        "vocative",
        "cop",
        "cc:preconj",
        "goeswith",
        "list",
        "dep",
    ]

    # 1. make stanza syntax graph
    text = sent_tuple[0]
    #graph = SyntaxGraph(text[layer])
    graph = SyntaxGraph(getattr(text, layer))

    # matrix for node distances
    dpath = graph.get_distances_matrix()

    # ---
    # 2. collect verbs, compounds node ids

    # verb nodes
    verb_nodes = graph.get_nodes_by_attributes(attrname="pos", attrvalue="V")
    #print ('verb_nodes', len(verb_nodes))

    # compound:prt
    compound_nodes = graph.get_nodes_by_attributes(
        attrname="deprel", attrvalue="compound:prt"
    )

    # iteratsioon üle verbide
    # kogume kokku compound järjestatud
    # itereerime üle verbide
    highlight = []
    for verb in verb_nodes:
        # do skip collocation if verb is "unusual"
        #if not graph.is_verb_normal(verb):
        #    continue

        # childnodes
        kids = [k for k in dpath[verb] if dpath[verb][k] == 1]
        verb_lemma = graph.nodes[verb]["lemma"]

        # compound children
        n_compounds = ListUtils.list_intersection(kids, compound_nodes)
        if not len(n_compounds):
            verb_compound = ""
            n_compounds.append(None)
        else:
            verb_compound = ", ".join(
                [graph.nodes[n]["lemma"] for n in sorted(n_compounds) if n]
            )

        #print(graph.nodes[verb], "\n")
        polarity = ""
        if "af" in graph.nodes[verb]["extended_feats"].split(" "):
            polarity = "af"
        elif "neg" in graph.nodes[verb]["extended_feats"].split(" "):
            polarity = "neg"

        voice = ""
        if "imps" in graph.nodes[verb]["extended_feats"].split(" "):
            voice = "imps"
        elif "ps" in graph.nodes[verb]["extended_feats"].split(" "): ### pole õige "per"
            voice = "ps"

        time = ""
        if "past" in graph.nodes[verb]["extended_feats"].split(" "):
            time = "past"
        elif "impf" in graph.nodes[verb]["extended_feats"].split(" "):
            time = "impf"
        elif "pres" in graph.nodes[verb]["extended_feats"].split(" "):
            time = "pres"

        mood = ""
        if "indic" in graph.nodes[verb]["extended_feats"].split(" "):
            mood = "indic"
        elif "cond" in graph.nodes[verb]["extended_feats"].split(" "):
            mood = "cond"
        elif "imper" in graph.nodes[verb]["extended_feats"].split(" "):
            mood = "imper"
        elif "quot" in graph.nodes[verb]["extended_feats"].split(" "):
            mood = "quot"


        transaction_head = {
            "sentence_id": collection_id,
            "text_id": text_id, 
            "sent_idx": sentence_id, 
            "loc": verb,
            "verb": verb_lemma,
            "verb_compound": verb_compound,
            "feats": ",".join(sorted(graph.nodes[verb]["feats"].split(" "))), # feats # ",".join(sorted(graph.nodes[verb]["feats"])),
            "phrase": "",  # will be filled later in code
            "form": graph.nodes[verb]["form"],
            "deprel": graph.nodes[verb]["deprel"],
            "polarity": polarity,  # jaatav/eitav
            "voice": voice, # tegumood, isikuline/umbisikuline
            "mood": mood,  # will be filled later in code
            "time": time, # 
            "morphosyntax_agreement": None, 
            "members": [],
        }

        # remove irrelevant nodes
        # kids_unfiltered = kids
        kids = [m for m in kids if graph.nodes[m]["deprel"] not in deprels_to_ignore]

        # verb -> obl -> case
        # add obl kids case
        grandkids = {}
        for obl in [m for m in kids if graph.nodes[m]["deprel"] == "obl"]:
            for case in [
                k
                for k in dpath[obl]
                if dpath[obl][k] == 1 and graph.nodes[k]["deprel"] == "case"
            ]:
                kids.append(case)
                grandkids[case] = obl

        # make phrase with grandkids
        transaction_head["phrase"] = " ".join([
            graph.nodes[n]["form"] for n in sorted(list(set(kids + list(grandkids.keys()) + [verb])))
            ])

        child_pos = {node: num for num, node in enumerate(sorted(kids + [verb]))}

        # potential adpositions 
        adpositions = {}
        for obl in [m for m in kids if graph.nodes[m]["deprel"] == "obl"]:
            cases = [k for k in dpath[obl] if dpath[obl][k] == 1 and graph.nodes[k]["deprel"] == "case"]
            for case in cases:
                adpositions[obl] = case
        #print("adpositions:", adpositions)


        for m in sorted(kids): # m on siin obl 

            adp = adpositions[m] if m in adpositions else None
            adpos = graph.nodes[adp] if adp is not None else None
            adpos_type = adpos["extended_feats"] if adpos is not None else None
            if adpos is not None:
                if adpos["lemma"] != adpos["form"] or ("post" not in adpos["extended_feats"] and "pre" not in adpos["extended_feats"]):
                    adpos = None
                    adpos_type = None 
                # Kui adpos on olemas, siis siin määrata head ja vanema head põhjal kas on post või pre 
                if adpos is not None:
                    if m < adp:
                        adpos_type = "post" 
                    elif adp < m: 
                        adpos_type = "pre"
            #print(graph.nodes[m]["form"], adpos)

            member = {
                "loc": m,
                "loc_rel": child_pos[m] - child_pos[verb],
                "deprel": graph.nodes[m]["deprel"],
                "morf": "morf",
                "form": graph.nodes[m]["form"],
                "lemma": graph.nodes[m]["lemma"],
                "adposition": adpos["lemma"] if adpos is not None else None,
                "adposition_type": adpos_type, # adpos["extended_feats"] if adpos is not None else None,
                "adposition_loc": adp if adpos is not None else None,
                "pos": graph.nodes[m]["pos"],
                "feats": ",".join(sorted(graph.nodes[m]["feats"].split(" "))),
                "parent_loc": grandkids[m] if m in grandkids else None,
            }
            transaction_head["members"].append(member)

        data.append(transaction_head)
        highlight.append(verb)

    if draw_tree:
        graph.draw_graph2(
            filename=f"sentences/{collection_id}.png",
            highlight=highlight,
            display=display_trees,
        )
        #print("tuple[1] text ", sent_tuple[1].text)
        open(f"sentences/{collection_id}.txt", "w").write(sent_tuple[1].text)
        open(f"sentences/{collection_id}.html", "w").write(
            """<html>
            <head>
            <link rel="stylesheet" href="styles.css">
            </head>
            <body><h1>%s</h1>
            <img src="%s">%s</body></html>"""
            % (
                escape(sent_tuple[1].text),
                f"{collection_id}.png",
                getattr(text, layer)._repr_html_(),  # getattr(text, layer) asemel oli text[layer]
            )
        )

    return (data,)
