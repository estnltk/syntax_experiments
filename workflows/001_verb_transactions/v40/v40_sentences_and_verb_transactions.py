#!/usr/bin/env python
# coding: utf-8

# Kokku on pandud sentences ja transactions tegemise kood. Ei eksiteeri ühte sentences kollekstiooni, mida itereerida, vaid on tekstid. 
# 
# Seetõttu tekkis probleem:  
# Sentences tabeli puhul on välja jäetud laused, kus ei esine verbe. Transaktsioonide tabelite puhul seda kontrolli ei esinenud ja seetõttu võivad lausete id-d paigast minna. Samuti oli lausete tabelis vähem lauseid kui transaction tabelis nind transaction_head tabeli sentence_id võis olla "liiga suur" ning ei esinenud sentences tabelis. 
# 
# Selle parandamiseks on andmebaasi tekstid itereeritud üks kord ja sentences tabel on tehtud samal ajal kui transaktsioonid ja transaktsioonid on tehtud ainult juhul kui lauses oli verb.

# # Verbide ja verbi alluvate kogumine koondkorpusest

# # v40 transaktsioonid
# 
# v33 ja v40 vahel: uued väljad transaction_head.polarity, transaction_head.voice, transaction_head.mood, transaction_head.time, transaction_head.morphosyntax_agreement, transaction_row.adposition, transaction_row.adposition_type, transaction_row.adposition_loc.
# 
# Verbide salvestamisel tabelisse jäeti välja verbid, millel:
# 
# * verbil polnud ühtegi alluvat, mida kirjutada transaction_row tabelisse.
#   
# Verbi alluvate korral ei salvestatud verbi vahetuid alluvaid, mille deprel oli: 
#   * punct
#   * conj
#   * mark
#   * cc
#   * parataxis
#   * discourse
#   * vocative
#   * cop
#   * cc:preconj
#   * goeswith
#   * list
#   * dep
# 
# Lisaks verbi vahetutele alluvatele salvestati ka verbile alluva obl'i alluva depreliga case.
# Sellistel ridades on transaction_row.parent_loc <> 0 
# 
# 
# ### Tabelid
# 
# ### TABEL1 transaction_head
# 
# | väli | tüüp  |  kirjeldus | näide | märkus |
# | --- | --- | --- | --- | --- |
# | id | int | rea <br/>unikaalne ID| *56* | |
# | sentence_id | int | lause id lausete andmebaasis| 1053 | |
# | text_id | int | teksti id (index) kollektsioonis| 3 | |
# | sent_idx | int | lause index tekstis| 0 | |
# | loc | int | verbi asukoht lauses | | |
# | verb | text |verbi lemma | *olema*| |
# | verb_compound | text | verbi afiksaaladverbid| alla,peale| eraldajaks koma |
# | form | text | verb sellises vormis, nagu see lauses esines| *oli* | |
# | deprel | text | verbi deprel | | |
# | feats | text | verbi morf kategooriad alfabeetilises järjekorras | aux,ps3||
# | phrase | text | puhastatud fraas (ainult need alluvad, mis on transactiosn tabelisse salvestatud) | ||
# |polarity| text | verbi polaarsus |af | saab olla jaatav (af) või eitav (neg) |
# |voice| text | verbi tegumood | imps | saab olla isikuline (ps) või umbisikuline (imps)|
# |mood| text | verbi teguviis ehk kõneviis | indic | kindel (indic), tingiv (cond), käskiv (imper), kaudne (quot)|
# |time| text | verbi aeg | past | past/impf/pres|
# |morphosyntax_agreement| int | verbi morpho ja syntaxi kooskõla | 0 | 0 - kooskõla, 1 - pole kooskõlas|
# 
# 
# ### TABEL2 transaction_row
# 
# | väli | tüüp  |  kirjeldus | näide | märkus |
# | --- | --- | --- | --- | --- |
# | id | int | rea <br/>unikaalne ID| *56* | |
# | head_id | int| rea transaction_head.id  | | |
# | loc | int | sõna asukoht lauses | | |
# | loc_rel | int | sõna asukoht verbi suhtes  | | |
# | deprel | text | sõna deprel | | |
# | form | text | sõna vorm  | maja | |
# | lemma |  text | sõna lemma | | |
# | adposition |  text | kaassõna lemma | taga | sama, mis form |
# | adposition_type |  text | kaassõna tüüp | post | feats väärtus, saab olla 'post' või 'pre'|
# | adposition_loc |  int | kaassõna loc transaction_row tabelis | | |
# | pos | text | sõna sõnaliik | | |
# | feats | text|  sõna morf kategooriad alfabeetilises järjekorras |  add,sg| |
# | parent_loc | int | vanema tipu loc, juhul kui tegemist on <code>obl</obl> alluvaga  case|  2| |
# 
# 
# 
# # v40 lause tekstide kogumine
# 
# Salvestati laused, mis sisaldasid verbe.
# 
# 
# ### Tabelid
# 
# ### TABEL1 sentences
# 
# | väli | tüüp | kirjeldus            |
# | ---- | ---- | -------------------- |
# | id   | int  | lause id andmebaasis |
# | text_id | int | teksti id algandmetes        |
# | sent_idx | int | lause id tekstis         |
# | text | text | lause tekst          |
# 

#%%time
#%load_ext autoreload
#%autoreload 2

import os 
import shutil 
from estnltk.storage.postgres import LayerQuery
from estnltk_core.layer_operations import split_by_sentences
from datetime import datetime
# functions for creating database and collecting collocations
from collect_functions import *
from read_config import read_config

from data_helpers.db_reader import DbReader
from estnltk.storage.postgres import PostgresStorage, create_schema, BlockQuery

import sqlite3
from data_helpers.syntax_graph import SyntaxGraph

# make sentences dir 
os.makedirs("./sentences", exist_ok=True)
# delete all files in sentences dir 
for filename in os.listdir("./sentences"):
    path = os.path.join("./sentences", filename)
    if os.path.isdir(path):
        shutil.rmtree(path)
    else:
        os.remove(path)
# Copy styles.css into ./sentences
shutil.copy("./styles.css", "./sentences/")




TABLE_SQL = """
CREATE TABLE IF NOT EXISTS sentences (
    id INTEGER PRIMARY KEY, -- unikaalne ID
    text_id INTEGER NOT NULL, -- teksti ID
    sent_idx INTEGER NOT NULL, -- lause number tekstis
    text TEXT NOT NULL -- lause terviktekst
);
"""

INSERT_SQL = """
INSERT INTO sentences(id, text_id, sent_idx, text) VALUES(?,?,?,?)
"""

def save_batch(conn, data):
    conn.executemany(INSERT_SQL, data)
    conn.commit()


BATCH_SIZE = 5000
TYPE = 'verb_pattern_obl'
TABLENAME = f'{TYPE}'
layer = "morphosyntax_v2026_12_07"
LAYERS = ["sentences", layer]
collection_name = 'balanced_and_reference_corpus'

pgpass_file = ''
schema = ''
role = ''
conf_file = "database_conf.ini"

date_time = datetime.now().strftime("%Y%m%d-%H%M%S")
db_file_name = f"v40_{collection_name}_{TYPE}_{date_time}.db"
my_sqlite_db = DbMethods(db_file_name=db_file_name, table1_name=TYPE, table2_name=TYPE+'_examples')
my_sqlite_db.prep_coll_db()


db_file_name_sent = f"v40_{collection_name}_sentences_{date_time}.db"
conn = sqlite3.connect(db_file_name_sent)
cursor = conn.cursor()

# Create table if not exists
cursor.execute(TABLE_SQL)
conn.commit()

my_db_reader = DbReader(pgpass_file=conf_file,\
                          schema=schema,\
                          role=role,\
                          temporary=False,\
                          collection_name=collection_name)

my_db_reader.set_layers(["sentences", layer])


draw_trees = 50
display_trees = False
data = []
count = 0
unique_counter = 0
sent_data = []
missed = 0

for text_id, text_obj in my_db_reader.get_collections(shuffle=False, progressbar='ascii'):

    sentences1 = text_obj["sentences"] # laused, kust saab kätte syntaxi kihi 
    sentences2 = split_by_sentences(text_obj) # laused, kust saab kätte korrektselt lause teksti 

    assert len(sentences1) == len(sentences2)

    for sent_idx, sent1 in enumerate(sentences1):
        sent2 = sentences2[sent_idx] 

        # make stanza syntax graph
        graph = SyntaxGraph(getattr(sent1, layer)) #getattr(text, layer)
        # matrix for node distances
        #dpath = graph.get_distances_matrix()
        verb_nodes = graph.get_nodes_by_attributes(attrname="pos", attrvalue="V")
        if len(verb_nodes)==0:
            missed += 1

        add = 0
        for verb in verb_nodes:
            # do skip collocation if verb is "unusual"
            if not graph.is_verb_normal(verb):
                continue
            add = 1

        if add:
            sent_data.append((unique_counter, text_id, sent_idx, sent2.text))

            # process only sentences that have verbs
            count += 1
            data, = extract_something(sent_tuple=(sent1, sent2), collection_id=unique_counter, text_id=text_id, sentence_id=sent_idx, data=data, layer=layer, draw_tree=(count<=draw_trees), display_trees=display_trees)

            unique_counter += 1
            if not count == 0 and not count % BATCH_SIZE:
                my_sqlite_db.save_coll_to_db(data, unique_counter)
                data = []


        if len(sent_data) and len(sent_data) % BATCH_SIZE == 0:
            print('saving', text_id)
            save_batch(conn, sent_data)
            conn.commit()
            sent_data = []


# save last sentences batch
if len(sent_data):
    print('saving last batch ---', text_id)
    save_batch(conn, sent_data)
    conn.commit()
    sent_data = []

conn.close()

print("saved total", unique_counter, "sentences. Skipped", missed, "sentences that didn't have verbs.")

# saving last transactions batch
my_sqlite_db.save_coll_to_db(data, unique_counter)
my_sqlite_db.index_fields()

print('done.')






